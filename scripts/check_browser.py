"""로컬 합성 fixture UI의 키보드·모바일·오류 화면을 Chromium에서 확인한다."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from playwright.sync_api import sync_playwright


def main() -> int:
    parser = argparse.ArgumentParser(description="로컬 브라우저 화면 점검")
    parser.add_argument("--output-dir", type=Path, default=Path("artifacts/browser-check"))
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    checks = {}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        desktop = browser.new_page(viewport={"width": 1280, "height": 720})
        desktop.goto("http://127.0.0.1:8000/", wait_until="networkidle")
        desktop.keyboard.press("Tab")
        checks["skip_link_first_focus"] = desktop.evaluate(
            'document.activeElement.classList.contains("skip-link")'
        )
        checks["skip_link_visible"] = desktop.locator(".skip-link").is_visible()
        desktop.keyboard.press("Enter")
        checks["skip_link_target"] = desktop.evaluate('location.hash === "#main"')

        desktop.goto("http://127.0.0.1:8000/ui/questions/Q-01", wait_until="networkidle")
        desktop.get_by_role("button", name="새 제안 생성").click()
        checks["positive_proposal_page"] = desktop.locator(".review-form").is_visible()
        desktop.locator('input[name="reviewer_alias"]').fill("browser-check")
        desktop.locator('textarea[name="reason"]').fill("합성 문서 문맥을 확인했습니다.")
        desktop.locator('input[name="review_token"]').fill("invalid-check-token")
        desktop.get_by_role("button", name="판정 기록").click()
        checks["invalid_token_alert"] = desktop.get_by_role("alert").is_visible()
        checks["invalid_token_keeps_review_form"] = desktop.locator(".review-form").is_visible()
        desktop.screenshot(path=str(args.output_dir / "desktop-error.png"), full_page=True)

        desktop.goto("http://127.0.0.1:8000/ui/questions/Q-24", wait_until="networkidle")
        desktop.get_by_role("button", name="새 제안 생성").click()
        checks["hold_without_review_form"] = (
            desktop.locator(".doc-head .status-HOLD").is_visible()
            and desktop.locator(".review-form").count() == 0
        )

        mobile = browser.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=1)
        mobile.goto("http://127.0.0.1:8000/ui/questions/Q-01", wait_until="networkidle")
        checks["mobile_no_page_overflow"] = mobile.evaluate(
            "document.documentElement.scrollWidth <= innerWidth"
        )
        checks["mobile_candidates_visible"] = (
            mobile.get_by_role("table", name="키워드 검색 후보 문서").count() == 1
        )
        checks["mobile_table_scrolls_internally"] = mobile.evaluate(
            'document.querySelector(".data-table").scrollWidth > '
            'document.querySelector(".data-table").clientWidth'
        )
        checks["mobile_first_column_readable"] = mobile.evaluate(
            'document.querySelector(".data-table th").getBoundingClientRect().width >= 95'
        )
        mobile.screenshot(path=str(args.output_dir / "mobile-question.png"), full_page=True)
        browser.close()
    result = {
        "browser": "Playwright Chromium",
        "checks": checks,
        "passed": all(checks.values()),
        "screen_reader_manual_check": "not_performed",
    }
    (args.output_dir / "result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
