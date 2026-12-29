"""CI-only offline browser smoke. No real model or user data."""
import json
from pathlib import Path
import secrets
import subprocess
import threading
import sys

from playwright.sync_api import sync_playwright


def check_delivery(page):
    # A separate local ledger with a rejected revision and an already recorded answer.
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root / "tests"), str(root)]
    from test_assessment import Assessment, revision
    from caseweave.web import ThreadingHTTPServer, handler

    case = Assessment()
    case.setUp()
    try:
        ticket = case.finish()
        case.submit(4, dict(revision(ticket), report="<img>draft", gaps=""), False)
        token = secrets.token_urlsafe(32)
        with ThreadingHTTPServer(("127.0.0.1", 0), handler(case.b, token, True)) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                page.goto(f"http://127.0.0.1:{server.server_port}/#{token}")
                page.locator(f'#list [data-id="{case.key}"]').click()
                page.get_by_text("交付 · 已复审，修订未验收", exact=True).wait_for()
                page.locator("#detail summary").filter(has_text="未验收，仅供核对").click()
                assert page.locator("#detail img").count() == 0
                with page.expect_download() as download:
                    page.locator("#deliveryExport").click()
                data = json.loads(download.value.path().read_bytes())
                page.get_by_text("逐题对账", exact=True).wait_for()
                assert data["reconciliation"][0]["status"] == "review_only"
                assert data["reconciliation"][0]["candidate"]["accepted"] is False
                assert data["draft"]["report"] == "<img>draft"
                assert not data["draft_accepted"] and data["review"]
                from caseweave import corrections, routing
                case.submit(4, revision(ticket))
                cfg = dict(project="p", root=str(case.root), session="offline-smoke")
                with case.b.tx() as c:
                    routing.binding(c, cfg, case.key)
                cards = []
                result = corrections.handle(case.b, cfg, dict(revision=5, changes=[
                    dict(id=1, previous="accept", decision="reject")]),
                    lambda: dict(nonce=cards[0]["nonce"], choice="correct"), cards.append)
                assert result["status"] == "corrected"
                page.reload()
                page.locator(f'#list [data-id="{case.key}"]').click()
                page.get_by_text("已由本人更正一次", exact=False).first.wait_for()
                page.get_by_text("原命题成立 (accept) → 原命题不成立 (reject)", exact=False).first.wait_for()
                assert len(case.b.detail(ticket)["attempts"]) == 1
            finally:
                server.shutdown()
                thread.join()
    finally:
        case.doCleanups()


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
        # Exercise the D2 audit panel with untrusted path and reply text.
        panel = page.evaluate("""() => {
            const box = document.createElement('div')
            box.innerHTML = audit({inputs:'[]', prompt:'x', followups:[], packet:{
                kind:'d2', investigation:'test', snapshots:1, pivot_count:1,
                selection:{local_sources:2, source_ids:[1], local_checks:1, check_ids:[1],
                    material_coverage:[{path:'<img>', status:'unsent'}]},
                fact_repairs:[{id:'F1', original:'12', result:12}],
            }})
            return [box.textContent, box.querySelectorAll('img').length]
        }""")
        assert "<img> · 已取证但未送审" in panel[0] and "复审引用格式修正" in panel[0] and not panel[1]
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
        check_delivery(page)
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
