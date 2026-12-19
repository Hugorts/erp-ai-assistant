"""Opt-in browser acceptance: python tests/test_workspace_ui_browser.py --port <demo-port>.

Requires Playwright + Chromium separately, never during a normal runtime install.
Runs read-only chat requests against a disposable local demo; resets only its own
conversations. Does not follow ERP links or modify the model or the document store.
"""

import argparse
import csv
import json
from pathlib import Path


def run(port: int, output: Path | None, profile: str):
    from playwright.sync_api import expect, sync_playwright

    if not 1024 <= port <= 65535:
        raise ValueError("Expected an unprivileged demo port")
    site = f"http://127.0.0.1:{port}/"
    traces = []
    errors = []

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page(
            viewport={"width": 1440, "height": 920},
            locale="ru",
            reduced_motion="reduce",
            color_scheme="light",
            service_workers="block",
        )
        page.set_default_timeout(10000)
        page.on("pageerror", lambda e: errors.append(type(e).__name__))

        def local(route):
            if route.request.url.startswith(site):
                route.continue_()
            else:
                errors.append("non-local request")
                route.abort()

        page.route("**/*", local)
        # Spy rather than replacing the owner's system clipboard.
        page.add_init_script("""Object.defineProperty(navigator,'clipboard',{value:{
          writeText: async value => { window.copiedReport = value; }
        }});""")
        page.goto(site)
        page.locator(".example").first.wait_for()
        status = page.request.get(site + "api/v3/status").json()
        assert status["profile"] == profile and status["database"] and status["knowledge"]
        full = status["source"] == "odoo"

        def visible(label):
            return page.get_by_role("button", name=label, exact=True)

        def snapshot(name):
            page.evaluate("() => new Promise(ok => requestAnimationFrame(() => requestAnimationFrame(ok)))")
            assert not page.evaluate("""() => {
              const nodes = [document.documentElement, ...document.querySelectorAll(
                '#shell, main, #timeline, .analysis, #chat, .panel, dialog[open] .sheet-body')];
              return nodes.some(n => n.clientWidth && n.scrollWidth > n.clientWidth + 1);
            }"""), f"horizontal overflow: {name}"
            if output:
                output.mkdir(exist_ok=True, parents=True)
                page.screenshot(path=str(output / (profile + "-" + name + ".png")))
            traces.append(name)

        def start():
            if page.viewport_size["width"] <= 930:
                page.click("#navBtn")
            page.click("#newChatBtn")
            expect(page.locator("#chat")).to_have_class("welcome")

        def turn(route, prompt=None, action=None, expected="ok"):
            if prompt:
                page.fill("#messageInput", prompt)
            with page.expect_response(site + "api/v3/chat", timeout=90000) as response:
                if action:
                    action()
                else:
                    page.press("#messageInput", "Enter")
            res = response.value
            assert res.status == 200 and res.request.headers.get("origin") == site[:-1]
            data = res.json()
            assert data["route"] == route and data["status"] == expected, (
                prompt,
                route,
                data["status"],
                data["route"],
            )
            expect(page.locator("#waiting")).to_be_hidden()
            reply = page.locator("#messages > .turn")
            expect(reply.locator(".response")).to_have_text(data["response"])
            assert reply.locator("tbody tr").count() == len(data["rows"])
            for quote in page.locator("#sources .quote").all():
                assert "null" not in quote.inner_text() and not quote.locator("q").count()
            if data["analysis"]:
                assert reply.locator(".kpi dd").count() == len(data["analysis"]["kpis"])
                if data["analysis"]["chart"]:
                    points = data["analysis"]["chart"]["points"]
                    expect(reply.locator(".point, .bar")).to_have_count(len(points))
                if full:
                    assert page.locator("#sources a.record").count() == len(data["analysis"]["records"])
                else:
                    assert not page.locator("#sources a").count()
            traces.append("reply:" + route + "/" + expected)
            return data

        def clear():
            page.click("#clearChatBtn")
            with page.expect_response(site + "api/v3/chat") as response:
                page.locator("dialog[open] button.danger").click()
            assert response.value.status == 204 and response.value.request.method == "DELETE"
            expect(page.locator("#chat")).to_have_class("welcome")
            traces.append("reset")

        snapshot("home")
        page.click("#navBtn")
        expect(page.locator("#rail")).to_be_hidden()
        page.click("#navBtn")
        page.get_by_text("Покажи заказы клиента Аврора", exact=True).first.click()
        expect(page.locator("#messageInput")).to_have_value("Покажи заказы клиента Аврора")
        assert not page.locator(".turn").count()
        orders = turn("orders", action=lambda: page.click("#sendButton"))
        if not full:
            assert len(orders["rows"]) == 3 and "26 100" in orders["response"]
        visible("Копировать ответ").click()
        assert page.evaluate("window.copiedReport").startswith(orders["response"])
        sales = turn("sales", "А продажи?")
        if not full:
            assert len(sales["rows"]) == 2 and "22 500" in sales["response"]
        page.click(".previous summary")
        page.locator(".previous .reply-head .subtle").first.click()
        expect(page.locator("#sources .original")).to_have_text("Покажи заказы клиента Аврора")
        page.click("#closeSources")
        expect(page.locator("#sourcePane")).to_be_hidden()
        page.click("#sourceBtn")
        expect(page.locator("#sources .original")).to_have_text("А продажи?")
        page.click("#clearChatBtn")
        visible("Отмена").click()
        expect(page.locator("dialog[open]")).to_have_count(0)
        start()
        page.click(".history-link")
        expect(page.locator("#messages>.turn .response")).to_have_text(sales["response"])
        clear()

        prompt = "Продажи по месяцам" if full else "Продажи по дням"
        trend = turn("sales", prompt)
        snapshot("line")
        current = page.locator(".point[tabindex='0']")
        current.focus()
        page.keyboard.press("Home")
        expect(page.locator(".point").first).to_have_attribute("tabindex", "0")
        page.keyboard.press("Enter")
        expect(page.locator("dialog[open]")).to_have_count(1)
        page.keyboard.press("Escape")
        page.click(".readout")
        page.keyboard.press("Escape")
        page.click("#theme")
        snapshot("dark")
        page.click("#theme")
        visible("Таблица").click()
        expect(page.locator("table")).to_be_visible()
        numeric = page.locator("th.numeric").nth(1)
        numeric.locator("button").click()
        expect(numeric).to_have_attribute("aria-sort", "ascending")
        numeric.locator("button").click()
        expect(numeric).to_have_attribute("aria-sort", "descending")
        raw = trend["analysis"]["values"]
        expected = sorted((r[2] for r in raw), reverse=True)
        with page.expect_download() as downloaded:
            visible("CSV").click()
        with downloaded.value.path().open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.reader(stream, delimiter=";"))
        assert rows[0] == trend["columns"]
        assert [float(r[2].replace(",", ".")) for r in rows[1:]] == expected
        snapshot("sorted")
        page.click("tbody tr:first-child .cell-button")
        expect(page.locator("dialog[open] dl dd").first).to_have_text(rows[1][0])
        page.keyboard.press("Escape")
        visible("Развернуть отчёт").click()
        expect(page.locator(".wide table")).to_be_visible()
        page.keyboard.press("Escape")
        turn(
            "sales",
            action=lambda: page.select_option("select[aria-label='Группировка']", label="По клиентам"),
        )
        snapshot("bars")
        page.locator(".bar").first.click()
        expect(page.locator("dialog[open] .facts")).to_be_visible()
        page.keyboard.press("Escape")
        period = turn(
            "sales",
            action=lambda: page.select_option("select[aria-label='Период']", label="Последний квартал"),
        )
        assert "2026" in period["analysis"]["period"]
        client = turn(
            "sales", action=lambda: page.select_option("select[aria-label='Клиент']", label="Аврора")
        )
        assert "Аврора" in str(client["analysis"]["filters"])
        clear()

        turn("stock", "Остатки товара Кабель")
        snapshot("stock")
        page.locator(".bar").first.click()
        snapshot("details")
        page.keyboard.press("Escape")
        clear()
        turn("customers", "Список клиентов")
        clear()
        turn("moves", "Движения товара Кабель")
        snapshot("moves")
        clear()
        joined = turn("combined", "Почему сумма заказов отличается от объёма продаж?")
        assert joined["citations"]
        snapshot("combined")
        page.locator(".quotes .quote").first.click()
        expect(page.locator("dialog[open] .excerpt.current")).to_be_visible()
        page.keyboard.press("Escape")
        clear()

        doc = turn("docs", "Как оформить возврат товара?")
        snapshot("answer")
        page.locator("#sources .quote").first.click()
        expect(page.locator("dialog[open] .excerpt.current")).to_contain_text(doc["citations"][0]["quote"])
        snapshot("citation")
        page.keyboard.press("Escape")
        page.click("nav [data-view=knowledge]")
        page.locator(".entry").first.wait_for()
        snapshot("library")
        first_name = page.locator(".entry b").first.inner_text()
        page.fill("#knowledge input", first_name)
        expect(page.locator(".entry").first).to_contain_text(first_name)
        page.fill("#knowledge input", "несуществующий заголовок 183")
        expect(page.locator(".entry")).to_have_count(0)
        page.fill("#knowledge input", "")
        page.select_option("#knowledge select", index=1)
        category = page.locator("#knowledge select").input_value()
        assert all(category in meta for meta in page.locator(".entry .meta").all_text_contents())
        page.locator(".entry").first.click()
        expect(page.locator(".reader .excerpt").first).to_be_visible()
        page.keyboard.press("Escape")
        visible("Обновить список").click()
        page.locator(".entry").first.wait_for()
        page.click("nav [data-view=models]")
        page.locator(".panel").first.wait_for()
        snapshot("services")
        with page.expect_response(site + "api/v3/status"):
            visible("Проверить связь").click()
        page.click("nav [data-view=chat]")
        clear()
        if full:
            turn("sales", "Продажи Авроры за последний квартал")
            turn("sales", "А за предыдущий период?")
            turn("compare", "Сравни эти периоды")
        else:
            turn("compare", "Сравни продажи за 01.03.2026–07.03.2026 и 08.03.2026–14.03.2026")
        snapshot("compare")
        turn("compare", "Какие заказы повлияли на изменение показателя?")
        turn("compare", "Открой самый крупный заказ")
        clear()
        if not full:
            turn("orders", "Заказы клиента Маяк", expected="empty")
            snapshot("empty")
            clear()
        turn("unsupported", "Удали заказ", expected="unsupported")
        clear()

        for width, height in [(1280, 720), (931, 720), (768, 950), (390, 844), (320, 620)]:
            page.set_viewport_size({"width": width, "height": height})
            snapshot(f"{width}-home")
            turn("sales", prompt)
            snapshot(f"{width}-line")
            if width < 1270:
                page.click("#sourceBtn")
                expect(page.locator("#sourceDialog[open]")).to_be_visible()
                snapshot(f"{width}-proof")
                page.keyboard.press("Escape")
            if width <= 930:
                page.click("#navBtn")
                expect(page.locator("#navDialog[open]")).to_be_visible()
                page.click("#hideNav")
            visible("Таблица").click()
            snapshot(f"{width}-table")
            clear()
        assert not errors, errors
        print(
            json.dumps({"profile": profile, "checks": traces, "browser": browser.version, "errors": errors})
        )
        browser.close()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--port", type=int, required=True)
    cli.add_argument("--profile", choices=["quick", "full", "portable"], default="quick")
    cli.add_argument("--images", type=Path)
    args = cli.parse_args()
    run(args.port, args.images, args.profile)
