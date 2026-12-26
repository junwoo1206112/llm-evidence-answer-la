"""원격 LLM 예산 원장. 요청 수·비용을 원자적으로 예약하고 불확실 비용을 보존한다."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from math import ceil

from app.db import Database


class BudgetExceeded(Exception):
    """예약 한도를 넘으면 외부 호출 없이 HOLD한다."""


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

    def reserve(self, run_id: str, cost_micros: int) -> Reservation:
        if cost_micros < 0:
            raise ValueError("예약 비용은 음수일 수 없습니다.")
        with self.db.write() as connection:
            row = self._row(connection, run_id)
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
            if outcome == "uncertain" or over_budget:
                # 한도 초과 정산은 결과를 커밋하지 않고 예약 비용을 불확실 비용으로 보존한다.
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
        if over_budget:
            raise BudgetExceeded("실제 비용이 원격 비용 한도를 초과해 결과를 커밋할 수 없습니다.")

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
) -> int:
    """요청 1건의 보수적 최대 추정 비용(마이크로 USD).

    입력·출력 양쪽에 각각 max_tokens가 쓰인다고 가정해 예약한다(과대 추정 허용).
    토큰 수 × 백만분율 가격 = 마이크로 USD.
    """
    if max_tokens_per_request <= 0:
        return 0
    return int(
        ceil(max_tokens_per_request * (price_input_per_million_usd + price_output_per_million_usd))
    )
