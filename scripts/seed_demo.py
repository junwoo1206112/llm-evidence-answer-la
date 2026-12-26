"""데모용 합성 문서·질문을 SQLite에 적재한다. 외부 요청 없음.

사용:
    python scripts/seed_demo.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.config import Settings  # noqa: E402
from app.db import Database  # noqa: E402
from app.services.review import ReviewService  # noqa: E402


def main() -> int:
    settings = Settings.from_env()
    settings.ensure_dirs()
    db = Database(settings.db_path)
    db.initialize()
    service = ReviewService(settings, db)
    counts = service.seed_fixtures()
    print(json.dumps(counts, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
