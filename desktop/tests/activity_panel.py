"""Run with Python Playwright and Chromium after building desktop/dist. No backend required."""

from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

DIST = Path(__file__).resolve().parents[1] / "dist"
TODAY = "2026-12-12"


def respond(route):
    url = urlsplit(route.request.url)
    if url.hostname != "demo.invalid" or route.request.method != "GET":
        return route.abort()
    if url.path == "/workspace":
        return route.fulfill(path=DIST / "index.html")
    if url.path.startswith("/desktop/assets/"):
        return route.fulfill(path=DIST / "assets" / Path(url.path).name)
    if url.path == "/desktop/paper-whip.svg":
        return route.fulfill(path=DIST / "paper-whip.svg", content_type="image/svg+xml")
    if url.path == "/api/plan":
        return route.fulfill(content_type="application/json", body="null")
    if url.path == "/api/settings":
        return route.fulfill(json={})
    if url.path == "/api/dashboard":
        return route.fulfill(json={"date": TODAY, "goal": {}, "stats": {"sections": []}})
    if url.path == "/api/progress/history":
        return route.fulfill(json={"days": []})
    if url.path == "/api/activity/history":
        # Today's supervision also includes 10 minutes without captured activity.
        return route.fulfill(json={"available": True, "days": [
            {"date": "2026-12-11", "supervised_seconds": 3600, "seconds": {"afk": 3600}},
            {"date": TODAY, "supervised_seconds": 6000,
             "seconds": {"writing": 1200, "unknown": 600, "afk": 3600}},
        ]})
    return route.abort()


def check_panel(page):
    page.route("**/*", respond)
    page.route_web_socket("**/*", lambda ws: None)
    page.goto("https://demo.invalid/workspace#progress")
    panel = page.locator(".activity-history")
    switch = panel.get_by_role("switch", name="隐藏离开时间")
    scale = panel.locator(".activity-axis span").first
    legend = panel.locator(".activity-legend")
    detail = panel.locator(".chart-detail")
    bars = panel.locator(".activity-day")
    expect(switch).not_to_be_checked()
    expect(detail).to_contain_text("监督 1 小时 40 分")
    expect(legend).to_contain_text("离开")
    expect(scale).to_have_text("1 小时 30 分")

    switch.press("Space")
    expect(detail).to_contain_text("活动合计 30 分")
    expect(detail).to_contain_text("其他")
    expect(detail).not_to_contain_text("离开")
    expect(legend).not_to_contain_text("离开")
    expect(scale).to_have_text("30 分")
    expect(bars.locator("rect")).to_have_count(2)
    expect(bars.first.locator("rect")).to_have_count(0)
    expect(panel.locator('[aria-label*="离开"], [title*="离开"]')).to_have_count(0)

    page.reload()
    expect(switch).to_be_checked()
    bars.first.click()
    expect(detail).to_contain_text("活动合计 0 分")
    switch.click()
    expect(detail).to_contain_text("2026-12-11")
    expect(detail).to_contain_text("监督 1 小时")
    expect(legend).to_contain_text("离开")
    expect(bars.locator("rect")).to_have_count(4)


if __name__ == "__main__":
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            check_panel(browser.new_page(viewport={"width": 780, "height": 570}, locale="zh-CN"))
        finally:
            browser.close()
