"""Real-browser regressions for an interrupted return and for non-overlapping controls."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import os
import sys
import threading

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import expect, sync_playwright
from folioferry.__main__ import sample
from folioferry import ledger
from folioferry.localui import server

ROOT = Path(__file__).resolve().parents[1]
SHOTS = Path(os.environ.get("FOLIO_SCREENSHOTS", ROOT / "docs" / "screens"))

def confirm_selected(page, names):
    for name in names:
        page.get_by_role("checkbox", name="Select " + name, exact=True).check()
    page.get_by_role("button", name="Review moves").click()
    page.get_by_role("button", name="Move selected files").click()
    expect(page.get_by_role("heading", name="Batch receipt")).to_be_visible()

def assert_both_returned(desk, names, original):
    for name in names:
        assert (desk.root / name).read_bytes() == original[name]
        assert not any(p.is_file() for p in (desk.root / "Billing").rglob(name))

def regression():
    SHOTS.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        desk = sample(Path(tmp).resolve())
        server_http, url = server(desk)
        thread = threading.Thread(target=server_http.serve_forever, daemon=True)
        thread.start()
        try:
            browser = pw.chromium.launch(executable_path=os.environ.get("FOLIO_TEST_CHROMIUM") or None)
            page = browser.new_page(viewport={"width": 1280, "height": 850})
            page.set_default_timeout(3000)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(url)
            expect(page.locator("#rows tr")).to_have_count(7)
            names = ["invoice-1048.pdf", "receipt-cafe.pdf"]
            original = {name: (desk.root / name).read_bytes() for name in names}
            confirm_selected(page, names)
            before = desk.history()[0]
            assert (before["moved"], before["undone"]) == (2, 0)
            real_rename = ledger.noreplace
            calls = []
            def fail_second_return(src, dst):
                calls.append((src.name, dst.name))
                if len(calls) == 2:
                    raise OSError("simulated transient busy destination")
                real_rename(src, dst)
            with patch("folioferry.ledger.noreplace", fail_second_return):
                page.get_by_role("button", name="Undo confirmed moves").click()
                expect(page.locator("dialog li")).to_have_count(2)
                page.get_by_role("button", name="Return files", exact=True).click()
                expect(page.locator("#notice")).to_contain_text("simulated transient busy destination", timeout=3000)
            after = desk.history()[0]
            assert (after["moved"], after["undone"]) == (1, 1)
            assert calls == [("receipt-cafe.pdf", "receipt-cafe.pdf"), ("invoice-1048.pdf", "invoice-1048.pdf")]
            assert (desk.root / names[1]).read_bytes() == original[names[1]]
            assert not (desk.root / names[0]).exists()
            expect(page.locator("#notice")).to_have_class("bad")
            expect(page.locator("#batches .batch").first).to_contain_text("1 moved · 1 returned", timeout=3000)
            expect(page.locator("#receipt .receiptline").filter(has_text=names[0])).to_contain_text("· moved")
            expect(page.locator("#receipt .receiptline").filter(has_text=names[1])).to_contain_text("· undone")
            page.screenshot(path=str(SHOTS / "04-interrupted-return.png"), full_page=True)
            page.get_by_role("button", name="Intake", exact=True).click()
            expect(page.get_by_role("row").filter(has_text=names[0])).to_have_count(0)
            expect(page.get_by_role("row").filter(has_text=names[1])).to_have_count(1)
            page.get_by_role("button", name="Move history", exact=True).click()
            page.locator("#batches .batch").first.get_by_role("button", name="Open receipt").click()
            expect(page.locator("#receipt .receiptline").filter(has_text=names[0])).to_contain_text("· moved")

            # Remaining work is exactly the one failed path, not replaying both.
            page.get_by_role("button", name="Undo confirmed moves").click()
            expect(page.locator("dialog li")).to_have_count(1)
            expect(page.locator("dialog li")).to_contain_text(names[0])
            page.get_by_role("button", name="Return files", exact=True).click()
            expect(page.locator("#batches .batch").first).to_contain_text("0 moved · 2 returned")
            assert_both_returned(desk, names, original)

            # Refresh failure after actual mutation must never leave an actionable stale receipt.
            page.get_by_role("button", name="Intake", exact=True).click()
            confirm_selected(page, names)
            page.get_by_role("button", name="Undo confirmed moves").click()
            page.route("**/api/desk", lambda route: route.fulfill(status=503, json={"error":"simulated refresh outage"}), times=1)
            page.get_by_role("button", name="Return files", exact=True).click()
            expect(page.locator("#notice")).to_contain_text("simulated refresh outage")
            expect(page.get_by_role("button", name="Refresh receipt")).to_be_visible()
            expect(page.get_by_role("button", name="Undo confirmed moves")).to_have_count(0)
            page.get_by_role("button", name="Refresh receipt").click()
            expect(page.locator("#receipt .receiptline")).to_have_count(2)
            expect(page.locator("#batches .batch").first).to_contain_text("0 moved · 2 returned")
            expect(page.get_by_role("button", name="Undo confirmed moves")).to_have_count(0)
            assert_both_returned(desk, names, original)

            # If the operation and subsequent refresh fail, preserve BOTH
            # errors, suppress the stale receipt, then refresh without mutation.
            page.get_by_role("button", name="Intake", exact=True).click()
            confirm_selected(page, names)
            page.get_by_role("button", name="Undo confirmed moves").click()
            calls.clear()
            page.route("**/api/desk", lambda route: route.fulfill(status=503, json={"error":"simulated refresh outage"}), times=1)
            with patch("folioferry.ledger.noreplace", fail_second_return):
                page.get_by_role("button", name="Return files", exact=True).click()
                expect(page.locator("#notice")).to_contain_text("simulated transient busy destination")
                expect(page.locator("#notice")).to_contain_text("simulated refresh outage")
            expect(page.get_by_role("button", name="Undo confirmed moves")).to_have_count(0)
            page.get_by_role("button", name="Refresh receipt").click()
            expect(page.locator("#batches .batch").first).to_contain_text("1 moved · 1 returned")
            expect(page.locator("#notice")).to_contain_text("simulated transient busy destination")
            assert "simulated refresh outage" not in page.locator("#notice").inner_text()
            page.get_by_role("button", name="Undo confirmed moves").click()
            expect(page.locator("dialog li")).to_have_count(1)
            page.get_by_role("button", name="Return files", exact=True).click()
            expect(page.locator("#batches .batch").first).to_contain_text("0 moved · 2 returned")
            assert_both_returned(desk, names, original)

            page.get_by_role("button", name="Intake", exact=True).click()
            for i in range(60):
                (desk.root / f"fixture-{i:02d}.pdf").write_bytes(b"demo")
            page.get_by_role("button", name="Refresh preview").click()
            expect(page.locator("#rows tr")).to_have_count(50)
            for width, height in [(1280,850),(768,850),(390,844),(320,680)]:
                page.set_viewport_size({"width":width,"height":height})
                for target in ("#next", "#review"):
                    page.locator(target).scroll_into_view_if_needed()
                    assert page.evaluate("""() => {
                      const a=document.querySelector('.action').getBoundingClientRect();
                      const p=document.querySelector('.more').getBoundingClientRect();
                      return a.top >= p.bottom - 1;
                    }"""), (width, height, target, "selection action overlaps pagination")
                page.locator("#next").click()
                expect(page.locator("#page")).to_have_text("Page 2 / 2")
                page.locator("#prev").click()
                expect(page.locator("#page")).to_have_text("Page 1 / 2")
            assert not errors, errors
            print("PASS: partial undo reports actual disk/journal state, retry returns only remainder; failed post-mutation reload disables stale receipt; pagination and action never overlap at 4 widths.")
            browser.close()
        finally:
            server_http.shutdown()
            thread.join()
            server_http.server_close()

if __name__ == "__main__":
    regression()
