"""원격 LLM 예산 원장. 요청 수·비용을 원자적으로 예약하고 불확실 비용을 보존한다."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from math import ceil

from app.db import Database


class BudgetExceeded(Exception):
    """예약 한도를 넘으면 외부 호출 없이 HOLD한다."""

    def __init__(self, message: str, *, kind: str = "budget_exceeded") -> None:
        super().__init__(message)
        self.kind = kind
        self.actual_cost_micros = 0


@dataclass(frozen=True)
class Reservation:
    run_id: str
    cost_micros: int


class BudgetLedger:
    def __init__(self, db: Database) -> None:
        self.db = db

    def ensure_budget(self, run_id: str, *, max_requests: int, max_cost_micros: int) -> None:
        if max_requests < 0 or max_cost_micros < 0:
            raise ValueError("예산 한도는 음수일 수 없습니다.")
        with self.db.write() as connection:
            connection.execute(
                """
                INSERT OR IGNORE INTO remote_budgets (
                    run_id, max_requests, max_cost_micros
                ) VALUES (?, ?, ?)
                """,
                (run_id, max_requests, max_cost_micros),
            )

    def reserve(
        self, run_id: str, cost_micros: int, *, max_concurrent_requests: int | None = None
    ) -> Reservation:
        if cost_micros < 0:
            raise ValueError("예약 비용은 음수일 수 없습니다.")
        if max_concurrent_requests is not None and max_concurrent_requests <= 0:
            raise ValueError("동시 요청 한도는 양수여야 합니다.")
        with self.db.write() as connection:
            row = self._row(connection, run_id)
            if (
                max_concurrent_requests is not None
                and row["reserved_requests"] >= max_concurrent_requests
            ):
                raise BudgetExceeded(
                    "원격 동시 요청 한도를 초과했습니다.", kind="concurrency_limit"
                )
            used_attempts = (
                row["used_requests"] + row["reserved_requests"] + row["uncertain_requests"]
            )
            if used_attempts + 1 > row["max_requests"]:
                raise BudgetExceeded("원격 요청 횟수 한도를 초과했습니다.")
            spent_cost = (
                row["committed_cost_micros"]
                + row["reserved_cost_micros"]
                + row["uncertain_cost_micros"]
            )
            if spent_cost + cost_micros > row["max_cost_micros"]:
                raise BudgetExceeded("원격 예상 비용 한도를 초과했습니다.")
            connection.execute(
                """
                UPDATE remote_budgets
                SET reserved_requests = reserved_requests + 1,
                    reserved_cost_micros = reserved_cost_micros + ?
                WHERE run_id = ?
                """,
                (cost_micros, run_id),
            )
        return Reservation(run_id=run_id, cost_micros=cost_micros)

    def settle(
        self, reservation: Reservation, *, outcome: str, actual_cost_micros: int = 0
    ) -> None:
        if outcome not in {"committed", "uncertain"}:
            raise ValueError("outcome은 committed 또는 uncertain이어야 합니다.")
        if actual_cost_micros < 0:
            raise ValueError("실제 비용은 음수일 수 없습니다.")
        over_budget = False
        with self.db.write() as connection:
            row = self._row(connection, reservation.run_id)
            if (
                row["reserved_requests"] < 1
                or row["reserved_cost_micros"] < reservation.cost_micros
            ):
                raise RuntimeError("예약 상태가 원장과 일치하지 않습니다.")
            if outcome == "committed":
                spent_after = (
                    row["committed_cost_micros"]
                    + row["uncertain_cost_micros"]
                    + (row["reserved_cost_micros"] - reservation.cost_micros)
                    + actual_cost_micros
                )
                if spent_after > row["max_cost_micros"]:
                    over_budget = True
                else:
                    connection.execute(
                        """
                        UPDATE remote_budgets
                        SET reserved_requests = reserved_requests - 1,
                            reserved_cost_micros = reserved_cost_micros - ?,
                            used_requests = used_requests + 1,
                            committed_cost_micros = committed_cost_micros + ?
                        WHERE run_id = ?
                        """,
                        (reservation.cost_micros, actual_cost_micros, reservation.run_id),
                    )
            if outcome == "uncertain":
                connection.execute(
                    """
                    UPDATE remote_budgets
                    SET reserved_requests = reserved_requests - 1,
                        reserved_cost_micros = reserved_cost_micros - ?,
                        uncertain_requests = uncertain_requests + 1,
                        uncertain_cost_micros = uncertain_cost_micros + ?
                    WHERE run_id = ?
                    """,
                    (reservation.cost_micros, reservation.cost_micros, reservation.run_id),
                )
            elif over_budget:
                # 실제 비용이 한도를 넘은 경우 실제 청구 추정치를 그대로 불확실 비용으로 기록해
                # 비용을 과소 보고하지 않고 이후 예약도 막는다.
                connection.execute(
                    """
                    UPDATE remote_budgets
                    SET reserved_requests = reserved_requests - 1,
                        reserved_cost_micros = reserved_cost_micros - ?,
                        uncertain_requests = uncertain_requests + 1,
                        uncertain_cost_micros = uncertain_cost_micros + ?
                    WHERE run_id = ?
                    """,
                    (reservation.cost_micros, actual_cost_micros, reservation.run_id),
                )
        if over_budget:
            error = BudgetExceeded("실제 비용이 원격 비용 한도를 초과해 결과를 커밋할 수 없습니다.")
            error.actual_cost_micros = actual_cost_micros
            raise error

    def snapshot(self, run_id: str) -> dict | None:
        with self.db.read() as connection:
            row = connection.execute(
                "SELECT * FROM remote_budgets WHERE run_id = ?", (run_id,)
            ).fetchone()
        return dict(row) if row else None

    @staticmethod
    def _row(connection: sqlite3.Connection, run_id: str) -> sqlite3.Row:
        row = connection.execute(
            "SELECT * FROM remote_budgets WHERE run_id = ?", (run_id,)
        ).fetchone()
        if row is None:
            raise BudgetExceeded(f"원격 예산이 초기화되지 않았습니다: {run_id}")
        return row


def estimate_request_cost_micros(
    *,
    max_tokens_per_request: int,
    price_input_per_million_usd: float,
    price_output_per_million_usd: float,
    input_bytes: int = 0,
) -> int:
    """요청 1건의 보수적 최대 추정 비용(마이크로 USD).

    입력은 UTF-8 바이트 수를 토큰 수의 보수적 상한으로 보고, 출력은 max_tokens까지 쓴다고 가정한다.
    """
    if max_tokens_per_request <= 0:
        return 0
    return int(
        ceil(
            max(0, input_bytes) * price_input_per_million_usd
            + max_tokens_per_request * price_output_per_million_usd
        )
    )
