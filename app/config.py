"""환경 변수 기반 설정. 기본 경로는 외부 LLM·네트워크·비밀키가 필요 없다."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "evidence_answer_lab.db"
DEFAULT_FIXTURES_DIR = PROJECT_ROOT / "fixtures"
DEFAULT_ARTIFACTS_DIR = PROJECT_ROOT / "artifacts"
DEFAULT_ALLOWED_REMOTE_MODELS = ("gpt-4.1-mini", "gpt-4o-mini")


def _env_path(name: str, default: Path) -> Path:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    path = Path(raw).expanduser()
    return path if path.is_absolute() else (PROJECT_ROOT / path)


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_list(name: str, default: tuple[str, ...]) -> tuple[str, ...]:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return tuple(part.strip() for part in raw.split(",") if part.strip())


@dataclass(frozen=True)
class Settings:
    db_path: Path = DEFAULT_DB_PATH
    fixtures_dir: Path = DEFAULT_FIXTURES_DIR
    artifacts_dir: Path = DEFAULT_ARTIFACTS_DIR
    review_token: str = ""
    allow_remote_llm: bool = False
    remote_api_key: str = ""
    remote_model: str = ""
    remote_allowed_models: tuple[str, ...] = field(
        default_factory=lambda: DEFAULT_ALLOWED_REMOTE_MODELS
    )
    remote_api_base: str = "https://api.openai.com/v1"
    remote_max_requests: int = 0
    remote_max_tokens_per_request: int = 0
    remote_max_input_bytes: int = 0
    remote_max_concurrent_requests: int = 0
    remote_max_estimated_cost_usd: float = 0.0
    remote_timeout_seconds: float = 20.0
    remote_price_input_per_million_usd: float = 0.0
    remote_price_output_per_million_usd: float = 0.0
    remote_run_id: str = "default"

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            db_path=_env_path("DATABASE_PATH", DEFAULT_DB_PATH),
            fixtures_dir=_env_path("FIXTURES_DIR", DEFAULT_FIXTURES_DIR),
            artifacts_dir=_env_path("ARTIFACTS_DIR", DEFAULT_ARTIFACTS_DIR),
            review_token=os.getenv("REVIEW_TOKEN", "").strip(),
            allow_remote_llm=_env_bool("ALLOW_REMOTE_LLM", False),
            remote_api_key=os.getenv("REMOTE_LLM_API_KEY", "").strip(),
            remote_model=os.getenv("REMOTE_LLM_MODEL", "").strip(),
            remote_allowed_models=_env_list("REMOTE_ALLOWED_MODELS", DEFAULT_ALLOWED_REMOTE_MODELS),
            remote_api_base=os.getenv("REMOTE_API_BASE", "https://api.openai.com/v1").strip()
            or "https://api.openai.com/v1",
            remote_max_requests=_env_int("REMOTE_MAX_REQUESTS_PER_RUN", 0),
            remote_max_tokens_per_request=_env_int("REMOTE_MAX_TOKENS_PER_REQUEST", 0),
            remote_max_input_bytes=_env_int("REMOTE_MAX_INPUT_BYTES", 0),
            remote_max_concurrent_requests=_env_int("REMOTE_MAX_CONCURRENT_REQUESTS", 0),
            remote_max_estimated_cost_usd=_env_float("REMOTE_MAX_ESTIMATED_COST_USD", 0.0),
            remote_timeout_seconds=_env_float("REMOTE_TIMEOUT_SECONDS", 20.0),
            remote_price_input_per_million_usd=_env_float("REMOTE_PRICE_INPUT_USD_PER_M", 0.0),
            remote_price_output_per_million_usd=_env_float("REMOTE_PRICE_OUTPUT_USD_PER_M", 0.0),
            remote_run_id=os.getenv("REMOTE_RUN_ID", "default").strip() or "default",
        )

    def ensure_dirs(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)
