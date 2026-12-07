"""Headless Chromium QA of the single-file report over file://.

    python -m playwright install chromium   # once
    python qa/browser_qa.py                 # writes qa/screenshots/*.png, exits 1 on any failure

Checks: zero console errors and page errors, no network requests, the reality switch
sorts H5/H8/H13 under 'other cause', the analysis drawer opens with charts, Ctrl+K search finds a belief
by its Ref, hash deep links work, and the three views render on desktop and mobile.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["PYTHONUTF8"] = "1"
from playwright.sync_api import expect, sync_playwright  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
HTML = ROOT / "MacGregor-Quote-Audit.html"
SHOTS = ROOT / "qa" / "screenshots"
FLIPS = ("H5", "H8", "H13")


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    url = HTML.as_uri()
    problems: list[str] = []
    console: list[str] = []
    external: list[str] = []

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        page = ctx.new_page()
        page.on("console", lambda m: console.append(f"{m.type}: {m.text}") if m.type in ("error", "warning") else None)
        page.on("pageerror", lambda e: problems.append(f"pageerror: {e}"))
        page.on("request", lambda r: external.append(r.url) if not r.url.startswith(("file:", "data:", "blob:")) else None)

        page.goto(url)
        expect(page.get_by_test_id("belief-H1")).to_be_attached()
        page.wait_for_timeout(500)
        if page.get_by_test_id("splash").count() != 1:
            problems.append("splash: not shown on load")
        expect(page.get_by_test_id("splash")).to_have_count(0, timeout=4000)
        page.wait_for_timeout(300)
        page.screenshot(path=SHOTS / "00-hero.png", full_page=False)

        # --- overview: hero counts, 100 quotes, charts, belief panel, try it ------------
        expect(page.get_by_test_id("stat-driver")).to_contain_text("8")
        expect(page.get_by_test_id("stat-myth")).to_contain_text("3")
        expect(page.get_by_test_id("stat-cannot")).to_contain_text("4")
        page.get_by_test_id("nav-outcomes").click()
        page.wait_for_timeout(900)
        if page.get_by_test_id("waffle").locator(".dot-cell").count() != 100:
            problems.append("waffle: expected 100 dots")
        box = page.get_by_test_id("waffle").bounding_box()
        page.mouse.move(box["x"] + box["width"] * 0.45, box["y"] + box["height"] * 0.55)
        page.wait_for_timeout(400)
        moved = page.get_by_test_id("waffle").locator(".dot-cell").evaluate_all("els => els.filter(e => e.style.transform).length")
        if moved < 3:
            problems.append(f"waffle: dots did not react to the mouse ({moved} moved)")
        page.screenshot(path=SHOTS / "01a-dots-mouse.png", full_page=False)
        page.get_by_test_id("outcome-2").hover()
        page.wait_for_timeout(300)
        page.screenshot(path=SHOTS / "01-outcomes.png", full_page=False)
        page.get_by_test_id("nav-charts").click()
        page.wait_for_timeout(900)
        page.screenshot(path=SHOTS / "02-charts.png", full_page=False)
        for hid in FLIPS:
            expect(page.get_by_test_id(f"fair-{hid}")).to_contain_text("no real gap")
        page.get_by_test_id("mode-first").click()
        expect(page.get_by_test_id("fair-H8")).to_contain_text("pts")
        page.get_by_test_id("mode-fair").click()
        for cid in ("chart-days", "chart-reasons", "chart-offices", "chart-time"):
            if page.get_by_test_id(cid).locator("svg, li").count() == 0:
                problems.append(f"{cid}: empty")
        page.get_by_test_id("chart-reasons").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=SHOTS / "03-charts-lower.png", full_page=False)
        page.get_by_test_id("stat-myth").click()
        page.wait_for_timeout(900)
        expect(page.get_by_test_id("belief-panel")).to_contain_text("wrong cause")
        page.get_by_test_id("belief-H1").click()
        expect(page.get_by_test_id("belief-quote")).to_contain_text("price is too high")
        page.wait_for_timeout(300)
        page.screenshot(path=SHOTS / "04-beliefs.png", full_page=False)
        page.get_by_test_id("nav-try").click()
        page.wait_for_timeout(900)
        expect(page.get_by_test_id("ring-rate")).to_have_text("40%")
        page.get_by_test_id("try-days-0").click()
        page.get_by_test_id("try-lines-0").click()
        fast = page.get_by_test_id("ring-rate").inner_text()
        page.get_by_test_id("try-days-3").click()
        page.get_by_test_id("try-lines-2").click()
        slow = page.get_by_test_id("ring-rate").inner_text()
        if not (fast.endswith("%") and slow.endswith("%") and int(fast[:-1]) > int(slow[:-1])):
            problems.append(f"try it: fast short quote ({fast}) should beat slow long one ({slow})")
        page.wait_for_timeout(700)
        page.screenshot(path=SHOTS / "04b-try-it.png", full_page=False)
        page.get_by_test_id("nav-trust").click()
        page.wait_for_timeout(900)
        page.screenshot(path=SHOTS / "04c-trust.png", full_page=False)
        page.evaluate("window.scrollTo(0, 0)")
        page.wait_for_timeout(300)
        page.screenshot(path=SHOTS / "01-overview-full.png", full_page=True)

        # --- drawer -------------------------------------------------------------------
        page.get_by_test_id("belief-H5").click()
        page.get_by_test_id("belief-full").click()
        drawer = page.get_by_test_id("belief-drawer")
        expect(drawer).to_be_visible()
        expect(drawer).to_contain_text("Easy-to-copy parts")
        page.wait_for_timeout(700)
        bars = drawer.locator(".recharts-bar-rectangle").count()
        if bars < 10:
            problems.append(f"drawer H5: expected bar marks, found {bars}")
        if "#findings-H5" not in page.url:
            problems.append(f"drawer did not set hash: {page.url}")
        page.screenshot(path=SHOTS / "05-drawer-H5.png", full_page=False)
        drawer.get_by_test_id("analyst-details").locator("summary").click()
        drawer.locator("[data-vaul-no-drag]").evaluate("el => el.scrollTo(0, el.scrollHeight)")
        page.wait_for_timeout(300)
        page.screenshot(path=SHOTS / "06-drawer-H5-stats.png", full_page=False)
        page.keyboard.press("Escape")
        expect(drawer).to_be_hidden()

        # --- Ctrl+K -------------------------------------------------------------------
        page.keyboard.press("Control+k")
        menu = page.get_by_test_id("command-menu")
        expect(menu).to_be_visible()
        page.keyboard.type("H8")
        page.wait_for_timeout(250)
        first = menu.locator("[cmdk-item]").first
        expect(first).to_contain_text("Do large quotes win less")
        page.screenshot(path=SHOTS / "07-command-menu.png", full_page=False)
        page.keyboard.press("Enter")
        expect(menu).to_be_hidden()
        expect(page.get_by_test_id("belief-drawer")).to_contain_text("Large quotes")
        page.wait_for_timeout(500)
        page.screenshot(path=SHOTS / "08-drawer-H8.png", full_page=False)
        page.keyboard.press("Escape")

        # --- other views ------------------------------------------------------------
        page.get_by_role("button", name="See all 6 actions").click()
        expect(page.get_by_test_id("playbook")).to_be_visible()
        page.wait_for_timeout(300)
        page.screenshot(path=SHOTS / "09-playbook.png", full_page=True)
        page.get_by_test_id("home").click()
        page.get_by_test_id("trust-more").click()
        expect(page.get_by_test_id("data-traps")).to_be_visible()
        page.wait_for_timeout(300)
        page.screenshot(path=SHOTS / "10-data-trust.png", full_page=True)

        # --- deep link ----------------------------------------------------------------
        page.goto(url + "#playbook-H11")
        expect(page.get_by_test_id("belief-drawer")).to_contain_text("Weak product lines")
        expect(page.get_by_test_id("playbook")).to_be_attached()
        page.keyboard.press("Escape")

        # --- Ask the audit on file://: no server, so it explains how to start one (and makes no request) ---
        page.goto(url + "#ask")
        expect(page.get_by_test_id("ask-offline")).to_contain_text("--serve")
        page.screenshot(path=SHOTS / "16-ask-offline.png")

        # --- Explore dashboard: click-to-filter, typed filter, heat map, accounts -------
        page.goto(url + "#explore")
        expect(page.get_by_test_id("kpi-rate")).to_have_attribute("data-value", "40.2%")
        page.wait_for_timeout(300)
        page.screenshot(path=SHOTS / "15-explore.png", full_page=True)
        page.get_by_test_id("chart-product").get_by_role("button", name="Compressors").click()
        expect(page.get_by_test_id("kpi-rate")).not_to_have_attribute("data-value", "40.2%")
        assert "#explore-b3" in page.url, page.url  # the filter is in the address
        expect(page.get_by_test_id("filter-bar")).to_contain_text("Product")
        page.screenshot(path=SHOTS / "16-explore-compressors.png", full_page=False)
        page.get_by_test_id("clear-all").click()
        expect(page.get_by_test_id("kpi-rate")).to_have_attribute("data-value", "40.2%")
        page.get_by_test_id("ask-input").fill("compressors in the Americas 2025")
        page.get_by_test_id("ask-input").press("Enter")
        expect(page.get_by_test_id("filter-bar")).to_contain_text("Americas")
        expect(page.get_by_test_id("filter-bar")).to_contain_text("2025")
        page.wait_for_timeout(300)
        page.screenshot(path=SHOTS / "17-explore-typed.png", full_page=False)
        page.get_by_test_id("ask-input").fill("compressor parts in Europe")
        page.get_by_test_id("ask-input").press("Enter")
        expect(page.get_by_test_id("filter-bar")).to_contain_text("Europe North")  # a region, not customer names
        expect(page.get_by_test_id("filter-bar")).not_to_contain_text("Account")
        expect(page.get_by_test_id("filter-bar")).not_to_contain_text("Spare Parts")
        page.get_by_test_id("clear-all").click()
        expect(page.get_by_test_id("ask-input")).to_have_value("")
        page.get_by_test_id("ask-input").fill("compressors in the Americas 2025")
        page.get_by_test_id("ask-input").press("Enter")
        page.get_by_test_id("chart-price").get_by_role("button", name="Open the tested answer").click()
        expect(page.get_by_test_id("belief-drawer")).to_contain_text("price")
        page.keyboard.press("Escape")
        expect(page.get_by_test_id("filter-bar")).to_contain_text("Americas")  # filters survive the drawer

        # --- mobile -------------------------------------------------------------------
        mob = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
        mp = mob.new_page()
        mp.on("console", lambda m: console.append(f"mobile {m.type}: {m.text}") if m.type in ("error", "warning") else None)
        mp.on("pageerror", lambda e: problems.append(f"mobile pageerror: {e}"))
        mp.goto(url)
        expect(mp.get_by_test_id("belief-H1")).to_be_attached()
        mp.wait_for_timeout(500)
        overflow = mp.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        if overflow > 1:
            problems.append(f"mobile horizontal overflow: {overflow}px")
        mp.screenshot(path=SHOTS / "11-mobile.png", full_page=False)
        mp.screenshot(path=SHOTS / "11b-mobile-full.png", full_page=True)
        mp.goto(url + "#H1")
        expect(mp.get_by_test_id("belief-drawer")).to_be_visible()
        mp.wait_for_timeout(500)
        mp.screenshot(path=SHOTS / "12-mobile-drawer.png", full_page=False)
        mp.get_by_test_id("chart-controlled").scroll_into_view_if_needed()
        mp.wait_for_timeout(300)
        mp.screenshot(path=SHOTS / "13-mobile-chart.png", full_page=False)
        narrow = browser.new_context(viewport={"width": 700, "height": 900})
        npg = narrow.new_page()
        npg.goto(url)
        expect(npg.get_by_test_id("belief-H1")).to_be_attached()
        npg.wait_for_timeout(400)
        over = npg.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        if over > 1:
            problems.append(f"700px horizontal overflow: {over}px")
        npg.screenshot(path=SHOTS / "14-window-700.png", full_page=False)
        for pg, label in ((npg, "700px"), (mp, "mobile")):
            pg.goto(url + "#explore")
            expect(pg.get_by_test_id("heatmap")).to_be_visible()
            pg.wait_for_timeout(300)
            o2 = pg.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
            if o2 > 1:
                problems.append(f"{label} Explore horizontal overflow: {o2}px")
        mp.screenshot(path=SHOTS / "18-mobile-explore.png", full_page=True)
        browser.close()

    errors = [c for c in console if c.startswith(("error", "mobile error"))]
    problems += errors
    if external:
        problems.append(f"network requests: {sorted(set(external))[:5]}")
    warnings = [c for c in console if "warning" in c]
    print(f"console warnings: {len(warnings)}")
    for w in warnings:
        print("  ", w[:300])
    print(f"screenshots: {SHOTS}")
    if problems:
        print("FAILED")
        for p in problems:
            print("  -", p[:400])
        return 1
    print("PASSED: no console errors, no page errors, no network requests; overview, Explore filters, drawer, Ctrl+K, deep link and mobile OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
