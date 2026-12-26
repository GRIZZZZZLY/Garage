"""Название продукта, значок и экспорт в настоящих окнах с временной библиотекой."""

from dataclasses import replace
import os

from qa.overview_tests import WindowCase, ROOT, flush
from garage import APP_NAME, __version__, brief, review_demo
from garage_qt.demo_data import fixture
from garage_qt.design import brand_image
from garage_qt.overview import adapter_image
from garage_qt.reports import short_document, to_pdf


class Identity(WindowCase):
    def test_windows(self):
        self.assertEqual(APP_NAME, "Garage Lab")
        self.assertIn(f"{APP_NAME} {__version__}", self.w.windowTitle())
        self.assertFalse(self.w.windowIcon().isNull())
        self.assertEqual(brand_image().width(), 2 * brand_image().height())
        self.assertTrue(adapter_image().hasAlphaChannel())
        for expert in (False, True):
            self.w.set_mode(expert)
            for width in (1366, 901, 800, 671, 390):
                self.w.resize(width, 768)
                flush()
                bar = self.w.shell
                mark = bar.small_logo if self.w.metrics.mobile else bar.brand
                self.assertEqual(mark.accessibleName(), APP_NAME)
                self.assertEqual(mark.isVisible(), width > 670)
                self.assertLessEqual(bar.top.width(), width)
                if width > 670:
                    self.assertLessEqual(mark.width(), width)
                self.assertFalse(self.errors, self.errors)
                if os.getenv("GARAGE_LAB_SHOTS"):
                    mode = "expert" if expert else "home"
                    path = ROOT / "tmp" / "garage-ui" / "lab" / f"{mode}-{width}.png"
                    path.parent.mkdir(parents=True, exist_ok=True)
                    self.assertTrue(self.w.grab().save(str(path)))

    def test_reports(self):
        result = fixture("saved")
        check = replace(
            review_demo.sample("complete"),
            result=result,
            status=result.status,
            name="Renault Logan II",
            memo="Моя заметка",
        )
        for name, html in (
            ("short", short_document(check)),
            ("owner", brief.report(check)),
            ("service", brief.report(check, shop=True)),
        ):
            self.assertIn(f"{APP_NAME} {__version__}", html)
            self.assertEqual(html.count("data:image/png;base64,"), 1)
            self.assertIn("ДЕМО · УЧЕБНЫЕ ДАННЫЕ", html)
            self.assertNotIn("Моя заметка", html)
            self.assertIn("P0301", html)
            folder = self.dir
            if os.getenv("GARAGE_LAB_SHOTS"):
                folder = ROOT / "tmp" / "garage-ui" / "lab"
                folder.mkdir(parents=True, exist_ok=True)
            to_pdf(folder / f"{name}.pdf", html)
