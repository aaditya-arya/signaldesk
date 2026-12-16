"""Read-only desktop/mobile smoke check of the running real-data dashboard."""
import json
import os
from pathlib import Path
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright


def main():
    base = "http://127.0.0.1:3000"
    with urlopen(base + "/api/engine/status") as response:
        status = json.load(response)
    assert status["enabled"] and status["paper_mode"]
    assert status["counts"]["candles"] > 0
    assert status["counts"]["filing_leads"] > 0
    target = Path("runtime/ui-check")
    target.mkdir(parents=True, exist_ok=True)
    errors = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, channel="msedge" if os.name == "nt" else None)
        page = browser.new_page(viewport={"width": 1440, "height": 1050})
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(base)
        page.get_by_role("heading", name="Data engine", exact=True).wait_for()
        page.get_by_role("heading", name="Market history", exact=True).wait_for()
        expect(page.locator(".engine-lead")).not_to_have_count(0)
        page.get_by_role("combobox", name="Announcement source").select_option("nse_rss")
        expect(page.locator(".engine-lead")).not_to_have_count(0)
        page.locator(".engine-lead").first.click()
        assert "Company role:" in page.locator(".engine-evidence").first.inner_text()
        expect(page.locator(".engine-chart svg")).to_be_visible()
        page.screenshot(path=str(target / "engine-desktop.png"), full_page=True)
        page.set_viewport_size({"width": 390, "height": 844})
        page.reload()
        page.get_by_role("heading", name="Market history", exact=True).wait_for()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), page.evaluate("Array.from(document.querySelectorAll('body *')).map(e=>({tag:e.tagName,cls:e.className,right:e.getBoundingClientRect().right})).filter(e=>e.right>392).slice(0,15)")
        page.screenshot(path=str(target / "engine-mobile.png"), full_page=True)
        browser.close()
    assert not errors, errors
    print(json.dumps({"browser_errors": errors, "counts": status["counts"], "paper_mode": True, "mobile_width": 390}))


if __name__ == "__main__":
    main()
