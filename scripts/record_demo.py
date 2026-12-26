"""로컬 합성 자료 UI의 실제 브라우저 흐름을 약 50초 영상으로 기록한다.

사전 조건: 로컬 서버 실행, REVIEW_TOKEN 설정, Playwright와 Chromium 설치.
실제 API·외부 데이터는 사용하지 않는다.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="합성 fixture 검토 흐름 데모 녹화")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--output", type=Path, default=Path("artifacts/phase5-demo.webm"))
    args = parser.parse_args(argv)
    token = os.getenv("REVIEW_TOKEN", "")
    if not token:
        print("REVIEW_TOKEN이 필요합니다.", file=sys.stderr)
        return 2
    if args.base_url != "http://127.0.0.1:8000":
        print("데모는 로컬 127.0.0.1:8000에서만 실행합니다.", file=sys.stderr)
        return 2
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={"width": 1280, "height": 720},
            record_video_dir=str(args.output.parent),
            record_video_size={"width": 1280, "height": 720},
        )
        page = context.new_page()
        video = page.video
        started = time.monotonic()
        try:
            page.goto(args.base_url, wait_until="networkidle")
            assert page.get_by_role("heading", name="합성 질문 목록").is_visible()
            time.sleep(4)
            page.get_by_role("link", name="Q-01", exact=True).first.click()
            assert page.get_by_role("heading", name="검색 후보 문서").is_visible()
            time.sleep(5)
            page.get_by_role("button", name="새 제안 생성").click()
            assert page.get_by_role("heading", name="답변 문장과 출처").is_visible()
            time.sleep(5)
            page.locator(".sentence-card").first.scroll_into_view_if_needed()
            time.sleep(6)
            page.locator(".review-form").scroll_into_view_if_needed()
            page.locator('input[name="reviewer_alias"]').fill("demo-reviewer")
            page.locator('textarea[name="reason"]').fill(
                "합성 문서의 주변 문단과 버전을 확인했습니다."
            )
            page.locator('input[name="review_token"]').fill(token)
            time.sleep(4)
            page.get_by_role("button", name="판정 기록").click()
            assert page.get_by_text("승인", exact=True).count() > 0
            time.sleep(5)
            page.goto(f"{args.base_url}/ui/questions/Q-24", wait_until="networkidle")
            time.sleep(3)
            page.get_by_role("button", name="새 제안 생성").click()
            assert page.locator(".doc-head .status-HOLD").is_visible()
            time.sleep(5)
            page.goto(f"{args.base_url}/evaluation", wait_until="networkidle")
            time.sleep(4)
            elapsed = time.monotonic() - started
            if elapsed < 50:
                time.sleep(50 - elapsed)
        finally:
            context.close()
            browser.close()
        os.replace(video.path(), args.output)
    print(f"video={args.output} elapsed_seconds={time.monotonic() - started:.1f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
