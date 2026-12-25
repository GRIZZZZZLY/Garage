"""Дополнительная проверка HTML в установленном Chromium без сетевого доступа."""

import os
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

from garage.library import ROOT, read_trip
from garage.report import compare_sessions, observe
from garage.report_html import save_report
from garage.workshop import WORK_TYPES


def check():
    with tempfile.TemporaryDirectory(dir=ROOT) as folder, sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=os.environ.get("CHROMIUM_PATH") or None, headless=True
        )
        context = browser.new_context(offline=True, java_script_enabled=False)
        page = context.new_page()
        requests = []
        page.on(
            "request",
            lambda r: requests.append(r.url) if not r.url.startswith("file:") else None,
        )
        widths = (320, 375, 390, 430, 768, 1200)
        pairs = (
            ("pending", "stored"),
            ("stored", "timeout"),
            ("broken", "nodata"),
            ("unsupported", "ok"),
        )
        count = 0
        for profile in ("logan", "kalina"):
            for first, second in pairs:
                a = observe(
                    read_trip(ROOT / "examples" / f"{profile}-{first}.json"), 290
                )
                b = observe(
                    read_trip(ROOT / "examples" / f"{profile}-{second}.json"), 300
                )
                report = compare_sessions(a, b, reminders={WORK_TYPES[0]: 97500})
                for audience in ("owner", "service"):
                    path = Path(folder) / f"{count}.html"
                    save_report(report, audience, path)
                    page.goto(path.as_uri())
                    body = page.locator("body").inner_text()
                    assert "Учебные данные" in body and "97 500 км" in body
                    assert page.locator("script,img,iframe,link,form").count() == 0
                    for width in widths:
                        page.set_viewport_size({"width": width, "height": 844})
                        assert page.evaluate(
                            "document.documentElement.scrollWidth <= innerWidth"
                        ), (path, width)
                        assert page.evaluate(
                            "Array.from(document.querySelectorAll('td,th')).every(c=>c.scrollWidth<=c.clientWidth+1)"
                        ), (path, width)
                    pdf = page.pdf(
                        format="A4", prefer_css_page_size=True, print_background=True
                    )
                    assert pdf.startswith(b"%PDF")
                    count += 1
        browser.close()
        assert not requests, requests
        print(
            f"HTML: {count}, viewport checks: {count * len(widths)}, A4 renders: {count}, network requests: {len(requests)}"
        )


if __name__ == "__main__":
    check()
