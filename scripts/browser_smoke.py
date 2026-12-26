"""CI-only offline browser smoke. No real model or user data."""
import subprocess
import sys

from playwright.sync_api import sync_playwright


def smoke(url):
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1360, "height": 900})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.set_default_timeout(8000)
        page.on("dialog", lambda dialog: dialog.accept())
        page.goto(url)
        page.get_by_text("离线演示 · 模拟费用").wait_for()
        page.locator("#new").click()
        page.locator("#dq").fill("比较两组用户构成是否引入偏差？")
        page.locator("#branches input").first.check()
        page.locator("#form .primary").click()
        page.locator("#dialog").wait_for(state="hidden")
        page.locator("#content pre").first.wait_for()
        page.locator("#engine").select_option("claude")
        page.locator("#model").fill("opus")
        page.locator("#run").click()
        page.locator("#settle").wait_for()
        page.get_by_text("等待 DS 补证", exact=False).first.wait_for()
        page.locator("#money").fill("1.24")
        page.locator("#settle").click()
        page.get_by_text("已登记 $1.24").wait_for()
        page.locator("#new").click()
        page.locator("#profile").select_option("blind")
        page.locator("#dq").fill("仅从原始材料判断")
        page.locator("#branches input").last.check()
        page.locator("#form .primary").click()
        page.get_by_role("heading", name="仅从原始材料判断").wait_for()
        assert page.locator("#scope").is_disabled()
        assert "pilot.csv" in page.locator("#content pre").first.inner_text()
        page.locator("#project").select_option("graphics")
        page.locator("#follow").click()
        page.locator("#dq").fill("只检查新增证据")
        page.locator("#form .primary").click()
        page.locator("#dialog").wait_for(state="hidden")
        page.locator("#run").wait_for()
        assert page.locator("#scope").is_checked()
        page.locator("#note").fill("补充日志")
        page.locator("#reject").click()
        page.get_by_text("退回原因").wait_for()
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth") <= 390
        assert not errors, errors
        browser.close()


if __name__ == "__main__":
    server = subprocess.Popen(
        [sys.executable, "-m", "caseweave", "demo", "--port", "0"],
        stdout=subprocess.PIPE, text=True,
    )
    try:
        smoke(server.stdout.readline().strip())
    finally:
        server.terminate()
        server.wait()
