"""Необязательная проверка HTML. Запускать с установленными Playwright и Chromium."""
from pathlib import Path
import json
import os
from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[1]
source = (root / "Garage-Simulator.html").as_uri()
failures = []


def examine(page):
    page.on("pageerror", lambda e: failures.append(str(e)))
    page.on("request", lambda r: failures.append(r.url)
            if r.url.startswith(("http:", "https:", "ws:", "wss:")) else None)
    page.set_default_timeout(4500)
    page.goto(source)


def tab(name):
    page.click('[data-view="' + name + '"]')


def switch(car):
    page.click('[data-car="' + car + '"]')


def text(name):
    return page.inner_text("#" + name)


def hit(name):
    page.click("#" + name)


def upload(obj):
    file = dict(name="copy.json", mimeType="application/json",
                buffer=json.dumps(obj).encode() if isinstance(obj, dict) else obj)
    page.set_input_files("#fileCFG", file)


def click_ok():
    assert page.is_visible("#confirmBox")
    hit("accept")
    assert not page.is_visible("#confirmBox")


with sync_playwright() as pw:
    executable = os.environ.get("CHROMIUM_PATH")
    browser = pw.chromium.launch(executable_path=executable or None, headless=True)
    for car in ("logan", "kalina"):
        cx = browser.new_context(offline=True, accept_downloads=True)
        page = cx.new_page()
        examine(page)
        switch(car)
        for scenario in ("ok", "pending", "stored", "nodata", "broken", "timeout", "unsupported"):
            page.select_option("#scenario", scenario)
            with page.expect_download() as ev:
                hit("json")
            expected = json.loads((root / "examples" / f"{car}-{scenario}.json").read_bytes())
            assert json.loads(ev.value.path().read_bytes()) == expected
        tab("monitor")
        hit("m1")
        assert "0 из 61" in text("summary")
        page.select_option("#scenario", "timeout")
        assert "30 из 61" in text("summary")
        page.select_option("#scenario", "ok")
        tab("config")
        baseline = page.input_value("#opt-light")
        assert baseline == ("80" if car == "logan" else "60")
        page.select_option("#opt-light", "100")
        page.select_option("#opt-delay", "45")
        for key in ["trip", "temp", "clock"]:
            hit("opt-" + key)
        assert page.locator("#diff .delta").count() == 5
        assert "76 °C" in text("panelData")
        hit("review")
        hit("decline")
        assert text("auditCount") == "· 0"
        tab("monitor")
        assert "76 °C" not in text("monText")
        tab("config")
        hit("cancelDraft")
        assert page.input_value("#opt-light") == baseline
        assert not page.is_checked("#opt-trip")
        hit("opt-temp")
        hit("opt-trip")
        hit("opt-clock")
        page.select_option("#opt-light", "100")
        page.select_option("#opt-delay", "45")
        hit("review")
        click_ok()
        assert text("auditCount") == "· 1"
        hit("backup")
        assert page.locator("#backups .entry").count() == 1
        with page.expect_download() as ev:
            hit("downloadCFG")
        data = json.loads(ev.value.path().read_bytes())
        assert data["profile"] == car and data["settings"]["temp"]
        tab("monitor")
        assert "76 °C" in text("monText") and "05:00" in text("monText")
        tab("firm")
        page.locator("#modules button").nth(2).click()
        assert "100 %" in text("moduleNote")
        assert page.locator("#firm input").count() == 0
        tab("config")
        other = "kalina" if car == "logan" else "logan"
        switch(other)
        assert not page.is_checked("#opt-temp") and text("auditCount") == "· 0"
        assert not text("backups")
        upload(data)
        page.get_by_text("Копия другого автомобиля", exact=False).wait_for()
        assert not page.is_visible("#confirmBox")
        switch(car)
        page.reload()
        switch(car)
        tab("config")
        assert page.is_checked("#opt-temp") and page.input_value("#opt-light") == "100"
        hit("restore")
        hit("decline")
        assert page.is_checked("#opt-temp")
        hit("restore")
        click_ok()
        assert page.input_value("#opt-light") == baseline and not page.is_checked("#opt-temp")
        assert page.input_value("#opt-delay") == ("20" if car == "logan" else "10")
        hit("undo")
        click_ok()
        assert page.is_checked("#opt-temp")
        hit("restore")
        click_ok()
        page.locator("#backups button").first.click()
        click_ok()
        assert page.is_checked("#opt-clock")
        hit("restore")
        click_ok()
        upload(data)
        page.wait_for_selector("#confirmBox")
        click_ok()
        assert page.is_checked("#opt-trip")
        count = text("auditCount")
        for bad in [b"{}", b"{", b"x" * 17000, dict(data, source="usb"),
                    dict(data, settings=dict(data["settings"], light=99)),
                    dict(data, settings=dict(data["settings"], temp="yes")),
                    dict(data, command="04"), dict(data, format="garage.config.v2")]:
            # Выбор файла сбрасывается между проверками.
            page.locator("#copyMsg").evaluate("el => el.textContent = ''")
            upload(bad)
            page.get_by_text("Неверная копия", exact=False).wait_for()
            assert not page.is_visible("#confirmBox") and text("auditCount") == count
        for name, enabled in (("initial", False), ("enabled", True)):
            page.set_input_files("#fileCFG", root / "config-examples" / f"{car}-{name}.json")
            page.wait_for_selector("#confirmBox")
            click_ok()
            assert all(page.is_checked("#opt-" + x) == enabled for x in ("trip","temp","clock"))
            assert page.input_value("#opt-light") == ("100" if enabled else baseline)
        tab("service")
        page.fill("#km", "90000")
        page.fill("#interval", "7500")
        page.locator("#serviceForm button").click()
        assert "97500" in "".join(text("reminders").split())
        switch(other)
        assert "97500" not in "".join(text("reminders").split())
        page.reload()
        switch(car)
        tab("service")
        assert "97500" in "".join(text("reminders").split())
        page.locator("#serviceList button").click()
        click_ok()
        assert page.locator("#serviceList button").count() == 0
        for width in (320, 375, 640, 760, 920, 1200, 1440):
            page.set_viewport_size({"width":width,"height":820})
            for view in ("diag", "monitor", "service", "config", "firm"):
                tab(view)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (view,width)
        cx.close()
        print(car, "OK")
    fallback = browser.new_context(offline=True)
    page = fallback.new_page()
    page.add_init_script("Object.defineProperty(window, 'localStorage', {get(){throw new Error('test')}})")
    examine(page)
    tab("config")
    assert page.is_visible("#storageAlarm")
    hit("opt-temp")
    hit("review")
    click_ok()
    hit("restore")
    click_ok()
    assert not page.is_checked("#opt-temp")
    browser.close()
    assert not failures, failures
    print("Both profiles, 14 JSON exports, recovery, offline fallback, 5 sections, 7 widths OK")
