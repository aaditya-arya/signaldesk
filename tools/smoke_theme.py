"""Check theme persistence, motion preferences and responsive research screens.

Requires Playwright; uses installed Edge on Windows. Only reads running services.
"""
import argparse
import json
import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def no_overflow(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), page.url


def cards_fit(page):
    assert page.locator(".research-bento").evaluate("""b => [...b.children].every(card => {
      const bounds = card.getBoundingClientRect();
      return [...card.children].filter(c => c.getAttribute('aria-hidden') !== 'true').every(c => {
        const rect = c.getBoundingClientRect();
        return rect.bottom <= bounds.bottom + 1 && rect.top >= bounds.top - 1;
      });
    })"""), "Clipped bento card content"


def settle(page):
    # Await finite CSS entrance animations; continuous ambient motion stays active.
    page.evaluate("""async () => {
      await Promise.all(document.getAnimations().filter(a =>
        a.effect.getTiming().iterations !== Infinity).map(a => a.finished.catch(() => {})))
    }""")


def capture(page, target, name):
    page.evaluate("window.scrollTo({top: 0, behavior: 'instant'})")
    settle(page)
    page.screenshot(path=str(target / f"{name}.png"))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:3000")
    parser.add_argument("--fixture", default="http://127.0.0.1:3001")
    parser.add_argument("--demo", help="Optional populated eight-event demo URL for Canvas chart checks")
    args = parser.parse_args()
    target = Path("runtime/ui-check")
    target.mkdir(parents=True, exist_ok=True)
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, channel="msedge" if os.name == "nt" else None)
        context = browser.new_context(viewport={"width": 1440, "height": 1100})
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(args.base + "/#engine")
        expect(page.locator(".research-bento")).to_be_visible()
        expect(page.locator(".engine-chart .price-line")).to_be_visible()
        switch = page.get_by_role("switch", name="Dark mode")
        expect(switch).to_have_attribute("aria-checked", "false")
        assert page.locator("html").get_attribute("data-theme") == "light"
        capture(page, target, "theme-light-desktop")
        # Every value and explanatory caption must fit its gradient card.
        cards_fit(page)
        switch.focus()
        page.keyboard.press("Space")
        expect(switch).to_have_attribute("aria-checked", "true")
        assert page.evaluate("localStorage.getItem('signaldesk-theme')") == "dark"
        capture(page, target, "theme-dark-desktop")
        page.reload()
        expect(page.locator(".research-bento")).to_be_visible()
        expect(switch).to_have_attribute("aria-checked", "true")
        for route, title in [("overview", "Market intelligence"), ("events", "Event explorer"),
                             ("outcomes", "Outcome tracker"), ("simulator", "Alert simulator"),
                             ("project", "Inside SignalDesk")]:
            page.goto(args.base + "/#" + route)
            expect(page.get_by_role("heading", name=title, exact=True)).to_be_visible()
            expect(switch).to_have_attribute("aria-checked", "true")
            no_overflow(page)
        expect(page.get_by_role("heading", name="The technology stack")).to_be_visible()
        capture(page, target, "project-guide-dark")
        page.get_by_role("button", name="Read methodology").click()
        expect(page.get_by_role("dialog", name="Methodology")).to_be_visible()
        page.keyboard.press("Escape")
        expect(page.get_by_role("dialog", name="Methodology")).not_to_be_visible()
        # Another tab's choice is applied without a reload.
        other = context.new_page()
        other.goto(args.base + "/#project")
        other.get_by_role("switch", name="Dark mode").click()
        expect(switch).to_have_attribute("aria-checked", "false")
        other.close()
        for width in [1100, 820, 590, 390, 320]:
            page.set_viewport_size({"width": width, "height": 900})
            page.goto(args.base + "/#engine")
            expect(page.locator(".research-bento")).to_be_visible()
            settle(page)
            no_overflow(page)
            cards_fit(page)
            page.get_by_role("button", name="Open navigation").click()
            expect(page.get_by_role("navigation", name="Workspace")).to_be_visible()
            page.get_by_role("navigation", name="Workspace").get_by_role("link", name="Project guide").click()
            expect(page.get_by_role("heading", name="Inside SignalDesk")).to_be_visible()
            expect(page.get_by_role("navigation", name="Workspace")).not_to_be_visible()
            no_overflow(page)
            if width == 390:
                page.goto(args.base + "/#engine")
                expect(page.locator(".research-bento")).to_be_visible()
                capture(page, target, "theme-light-mobile")
                switch.click()
                capture(page, target, "theme-dark-mobile")
        # Reduced motion must stop both ambient and entrance animations.
        page.emulate_media(reduced_motion="reduce")
        page.goto(args.base + "/#engine")
        expect(page.locator(".research-bento")).to_be_visible()
        assert page.evaluate("document.getAnimations().length") == 0
        # The paper fixture has no comparables: preserve its honest empty chart.
        page.set_viewport_size({"width": 1440, "height": 1100})
        page.goto(args.fixture + "/#overview")
        expect(page.locator(".reaction-chart .chart-empty")).to_be_visible()
        for theme in ["light", "dark"]:
            if page.locator("html").get_attribute("data-theme") != theme:
                switch.click()
            expect(page.locator("html")).to_have_attribute("data-theme", theme)
            no_overflow(page)
            capture(page, target, f"fixture-{theme}-desktop")
        page.get_by_role("button", name="Preview alert", exact=True).click()
        expect(page.get_by_role("dialog", name="Telegram alert preview")).to_be_visible()
        assert "Fictional sample data." in page.get_by_role("textbox", name="Telegram alert text").input_value()
        page.keyboard.press("Escape")
        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(args.fixture + "/#events")
        expect(page.locator(".reaction-chart .chart-empty")).to_be_visible()
        no_overflow(page)
        if args.demo:
            page.set_viewport_size({"width": 1440, "height": 1100})
            page.goto(args.demo + "/#overview")
            chart = page.locator(".reaction-chart canvas")
            expect(chart).to_be_visible()
            before = chart.evaluate("c => c.toDataURL()")
            switch.click()
            page.wait_for_function("before => document.querySelector('.reaction-chart canvas').toDataURL() !== before", arg=before)
            chart.focus()
            page.keyboard.press("ArrowRight")
            capture(page, target, "demo-chart-themed")
        browser.close()
    assert not errors, errors
    print(json.dumps({"browser_errors": errors, "themes": ["light", "dark"],
                      "widths": [1440, 1100, 820, 590, 390, 320], "routes": 6,
                      "persistence": True, "cross_tab_sync": True, "reduced_motion": True,
                      "fixture_empty_chart_and_preview": True, "canvas_chart": bool(args.demo),
                      "screenshots": str(target)}))


if __name__ == "__main__":
    main()
