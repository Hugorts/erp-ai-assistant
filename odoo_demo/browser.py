"""Opt-in browser proof of every distinct card and list. No session is saved."""

import argparse
import json
import os
import re
import stat
import subprocess
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:18069"
ROOT = Path(__file__).resolve().parents[1]


def verify(test, message):
    if not test:
        raise RuntimeError(message)


def viewer_key():
    key = ROOT.parent / "internal" / "odoo19" / "viewer.key"
    st = key.lstat()
    verify(
        key.resolve() == key
        and stat.S_ISREG(st.st_mode)
        and not st.st_mode & 0o077
        and st.st_uid == os.getuid()
        and st.st_nlink == 1
        and st.st_size == 64,
        "Expected a private demo viewer file.",
    )
    return key.read_text()


def card(page, row):
    record = row["record"]
    url = record["url"]
    verify(page.url.split("?")[0] == url, f"Unexpected URL for {record['name']}")
    sheet = page.locator(".o_form_view .o_form_sheet").first
    sheet.wait_for()
    body = sheet.inner_text()
    verify(not page.locator(".o_form_button_edit, .o_form_button_create").count(), "Editable form")
    if record["model"] == "stock.quant":
        location = {"Основной": "MAIN", "Северный": "NORTH"}[row["warehouse"]]
        verify(row["sku"] in body and location in body, "Wrong warehouse or item")
        field = sheet.locator("[name=available_quantity]").first.inner_text()
        verify(float(field.replace(",", ".")) == row["on_hand"] - row["reserved"], "Free quantity")
    else:
        verify(record["name"] in body, f"Wrong form for {record['name']}")
        if record["model"] == "res.partner":
            verify(row["customer_code"] in body and row["city"] in body, "Wrong customer")
        if record["model"] == "stock.picking":
            verify(row["sku"] in body, "Wrong movement")
        if record["model"] == "sale.order":
            verify(row["customer"] in body, "Wrong order customer")
            for line in row["lines"]:
                verify(line["sku"] in body, "Wrong order line")
            value = sheet.locator("[name=amount_total]").first.inner_text()
            actual = re.sub(r"\D", "", value)
            verify(actual == str(round(row["amount"] * 100)), "Wrong order amount")


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--reader-python",
        default=sys.executable,
        help="Backend interpreter when Playwright is installed in a separate venv",
    )
    args = parser.parse_args()
    t0 = time.monotonic()
    # Authenticating the signed endpoint first also detects a wrong port.
    data = json.loads(
        subprocess.check_output(
            [
                str(Path(args.reader_python).absolute()),
                "-B",
                "-c",
                "import json;from database.odoo_reader import read_snapshot;print(json.dumps(read_snapshot()))",
            ],
            cwd=ROOT,
            timeout=15,
        )
    )
    records = {}
    lists = {}
    for key in ["orders", "customers", "stock", "moves", "sales"]:
        for row in data[key]:
            url = row["record"]["url"]
            records.setdefault(url, row)
            lists.setdefault(url.rsplit("/", 1)[0], set()).add(url)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            context = browser.new_context(service_workers="block", locale="ru-RU")
            context.route(
                "**/*",
                lambda route: (
                    route.continue_() if route.request.url.startswith(BASE + "/") else route.abort()
                ),
            )
            page = context.new_page()
            page.set_default_timeout(20000)
            target = next(iter(records))
            page.goto(target)
            verify(page.url.startswith(BASE + "/web/login"), "Anonymous access did not require a login")
            page.locator("input[name=login]").fill("analyst")
            try:
                page.locator("input[name=password]").fill(viewer_key())
                page.locator(".oe_login_buttons button[type=submit]").first.click()
                page.locator(".o_main_navbar").wait_for(timeout=50000)
            except Exception:
                raise RuntimeError("Demo viewer login failed") from None
            page.locator(".o_form_view .o_form_sheet").first.wait_for()
            card(page, records[target])
            print("Authenticated deep link restored after login.")
            for url, row in records.items():
                page.goto(url)
                page.locator(".o_form_view .o_form_sheet").first.wait_for()
                card(page, row)
            for url, expected in lists.items():
                page.goto(url)
                rows = page.locator(".o_list_renderer .o_data_row")
                rows.first.wait_for()
                verify(rows.count() == len(expected), f"Unexpected list size: {url}")
                rows.first.locator("td.o_data_cell").first.click()
                page.locator(".o_form_view .o_form_sheet").first.wait_for()
                opened = page.url.split("?")[0]
                verify(opened in expected, f"Unexpected list drill-down: {url}")
                card(page, records[opened])
                print(url.rsplit("/", 1)[1], len(expected), "cards, list and row click: OK")
            print(f"{len(records)} unique cards and {len(lists)} lists in {time.monotonic() - t0:.1f}s")
        finally:
            browser.close()


if __name__ == "__main__":
    run()
