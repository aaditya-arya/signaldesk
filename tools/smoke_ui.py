"""Optional headless browser check; needs Playwright and its Chromium browser."""
import json
import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def main():
    target = Path("runtime/ui-check")
    target.mkdir(parents=True, exist_ok=True)
    errors = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, channel="msedge" if os.name == "nt" else None)
        page = browser.new_page(viewport={"width": 1440, "height": 1050}, device_scale_factor=1)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto("http://127.0.0.1:3000")
        page.get_by_role("heading", name="Market intelligence", exact=True).wait_for()
        expect(page.locator(".feed-row")).to_have_count(6)
        page.get_by_role("link", name="Event explorer", exact=True).click()
        page.get_by_role("heading", name="Event explorer", exact=True).wait_for()
        expect(page.locator(".feed-row")).to_have_count(8)
        page.goto("http://127.0.0.1:3001")
        page.get_by_role("heading", name="Filing to outcome", exact=True).wait_for()
        assert "fictional paper fixture" in page.locator(".data-pill").inner_text().lower()
        assert "+2.5%" in page.locator(".paper-trace").inner_text()
        assert page.locator(".paper-trace .paper-table").first.locator("tbody tr").count() == 7
        page.locator(".paper-trace").screenshot(path=str(target / "paper-trace.png"))
        page.get_by_role("button", name="Preview alert", exact=True).click()
        page.get_by_role("dialog", name="Telegram alert preview").wait_for()
        assert "Fictional sample data." in page.get_by_role("textbox", name="Telegram alert text").input_value()
        page.get_by_role("button", name="Close dialog", exact=True).click()
        page.get_by_role("link", name="Outcome tracker", exact=True).click()
        page.get_by_role("heading", name="Outcome tracker", exact=True).wait_for()
        assert "+2.5%" in page.locator("main").inner_text()
        page.set_viewport_size({"width": 390, "height": 844})
        page.goto("http://127.0.0.1:3001/#events")
        page.get_by_role("heading", name="Filing to outcome", exact=True).wait_for()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), page.evaluate("Array.from(document.querySelectorAll('body *')).map(e => ({tag:e.tagName, cls:e.className, width:e.getBoundingClientRect().width, right:e.getBoundingClientRect().right})).filter(e => e.right > 392).slice(0, 20)")
        page.screenshot(path=str(target / "paper-mobile.png"), full_page=True)
        browser.close()
    if errors:
        raise AssertionError(errors)
    print(json.dumps({"browser_errors": errors, "demo_events": 8, "fixture_excess_pct": 2.5,
                      "horizons": 7, "mobile_width": 390, "screenshots": str(target)}))


if __name__ == "__main__":
    main()
