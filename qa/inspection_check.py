"""Два учебных испытания и автономная печать отчётов. Реальные порты недоступны."""

import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

from garage.usb_report import replay

ROOT = Path(__file__).resolve().parents[1]


def run():
    sys.path.insert(0, str(ROOT / "tests"))
    from test_inspection import Base

    case = Base()
    try:
        case.setUp()
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                executable_path=os.environ.get("CHROMIUM_PATH") or None, headless=True
            )
            page = browser.new_context(
                offline=True, java_script_enabled=False
            ).new_page()
            external = []
            page.on(
                "request",
                lambda req: (
                    external.append(req.url)
                    if not req.url.startswith("file:")
                    else None
                ),
            )
            for profile in ("logan", "kalina"):
                record = case.scan(profile)
                assert case.verify(record)[0]
                case.export(record)
                (folder,) = case.dir.glob(f"Garage-{profile}-*")
                result = replay(folder / "record.json", profile=profile)
                assert (
                    result.split("Протокол — ")[1]
                    == record["summary"].split("Протокол — ")[1]
                )
                page.goto((folder / "report.html").as_uri())
                body = page.locator("body").inner_text()
                assert all(
                    s in body
                    for s in (
                        "Проверено по эталону",
                        "Ограничения",
                        "P0301",
                        "7E8",
                        "7E9",
                    )
                )
                assert ("Logan" in body) == (profile == "logan")
                assert ("Kalina" in body) == (profile == "kalina")
                assert page.locator("script,img,iframe,link,form").count() == 0
                for width in (320, 375, 390, 430, 768, 1200):
                    page.set_viewport_size({"width": width, "height": 844})
                    assert page.evaluate(
                        "document.documentElement.scrollWidth <= innerWidth"
                    )
                assert page.pdf(format="A4").startswith(b"%PDF")
                print(
                    f"Модель {profile} · запись совпала, отчёт проверен на 6 ширинах и при печати A4."
                )
            assert not external
            assert case.dev.closed == 2
            browser.close()
            print("Внешних запросов и открытий реальных портов нет.")
    finally:
        case.doCleanups()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    run()
