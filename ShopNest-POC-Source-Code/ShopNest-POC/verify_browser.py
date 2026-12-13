"""Run with uv run --with playwright python -B verify_browser.py after installing Playwright Chromium."""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import sync_playwright, expect

from shopnest import ShopNest, http_server


def check_startup(browser, url):
    with browser.new_context() as context:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        # A running pre-corrections server can serve a newly built React bundle.
        page.route("**/v1/finance/ledger", lambda route: route.fulfill(json={"entries": [], "settlements": []}))
        page.add_init_script("sessionStorage.setItem('account', 'fin-1')")
        page.goto(url)
        expect(page.get_by_text("Verified payments will create seller balances here.")).to_be_visible()
        expect(page.get_by_text("Request a correction")).to_have_count(0)
        assert not errors, errors
    with browser.new_context() as context:
        page = context.new_page()
        page.add_init_script("""Object.defineProperty(window, 'sessionStorage', {
            get() { throw new DOMException('Storage denied', 'SecurityError') }
        })""")
        page.goto(url)
        expect(page.get_by_role("article")).to_have_count(6)
        page.get_by_role("button", name="Finance", exact=True).click()
        expect(page.get_by_role("heading", name="Commission corrections")).to_be_visible()


def check_storefront(browser, url):
    with browser.new_context(viewport={"width": 320, "height": 800}, color_scheme="dark") as context:
        page = context.new_page()
        page.goto(url)
        expect(page.get_by_role("article")).to_have_count(6)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        search = page.get_by_role("searchbox")
        search.fill("Habi")
        expect(page.get_by_role("article")).to_have_count(3)
        page.get_by_role("button", name="Footwear").click()
        expect(page.get_by_role("article")).to_have_count(1)
        search.fill("Kape")
        page.get_by_role("button", name="Clear filters").click()
        item = page.get_by_role("article").filter(has_text="Davao Tablea")
        item.get_by_role("combobox").select_option("2")
        expect(item.get_by_text("₱900.00", exact=True)).to_be_visible()
        expect(item.get_by_text("₱450.00 each")).to_be_visible()
        buy = item.get_by_role("button", name="Buy now")
        buy.click()
        expect(page.get_by_role("dialog").get_by_text("₱900.00", exact=True)).to_be_visible()
        page.keyboard.press("Escape")
        expect(buy).to_be_focused()


if __name__ == "__main__":
    with TemporaryDirectory() as temp, sync_playwright() as playwright:
        app = ShopNest(Path(temp) / "test.sqlite3")
        with http_server(app, b"browser-test-only", 0) as server:
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                with playwright.chromium.launch() as browser:
                    check_startup(browser, f"http://127.0.0.1:{server.server_port}")
                    check_storefront(browser, f"http://127.0.0.1:{server.server_port}")
                print("PASS mobile search, quantity total, checkout and focus restoration")
                print("PASS saved Finance session with legacy response and storage-denied navigation")
            finally:
                server.shutdown()
                worker.join()
