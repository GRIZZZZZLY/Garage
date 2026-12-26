"""Интерфейс 3.3, модель адаптера, отдельная история. Запуск через qa.offline."""

from itertools import count
from unittest.mock import patch
import os
import json

from garage import series
from qa.first_tests import WizardCase, texts
from qa.qt_tests import ROOT, W, flush
from garage_qt.monitor import view_trace
from garage_qt.telemetry import example


class Monitor(WizardCase):
    def capture(self, name, widget):
        if os.getenv("GARAGE_MONITOR_SHOTS"):
            flush()
            self.assertTrue(
                widget.grab().save(str(ROOT / "qa" / ("3.3-" + name + ".png")))
            )

    def test_graph(self):
        import pyqtgraph as pg

        doc = example()
        view_trace(self.w, doc, "Учебные данные · два датчика, пропуски и метка")
        dlg = self.w.sheet
        flush()
        plots = dlg.findChildren(pg.PlotWidget)
        self.assertEqual(len(plots), 2)
        self.assertEqual(plots[0].viewRange()[0], plots[1].viewRange()[0])
        self.assertIn("Пропусков 3", texts(dlg))
        self.capture("plots", dlg)
        dlg.findChild(W.QDoubleSpinBox, "interval00").setValue(2)
        dlg.findChild(W.QDoubleSpinBox, "interval01").setValue(18)
        dlg.findChild(W.QComboBox, "ranges").setCurrentIndex(2)
        path = self.dir / "участок.json"
        with patch.object(
            W.QFileDialog, "getSaveFileName", return_value=(str(path), "")
        ):
            dlg.findChild(W.QAbstractButton, "save:json").click()
        part = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(part, series.segment(doc, 2, 18))
        self.assertEqual(part["marks"], [17.5])
        dlg.area.verticalScrollBar().setValue(dlg.area.verticalScrollBar().maximum())
        self.capture("compare", dlg)
        self.click("close")
        self.w.navigate("monitor")
        with patch.object(
            W.QFileDialog, "getOpenFileName", return_value=(str(path), "")
        ):
            self.click("importTrace")
        self.assertIn("Из файла · учебные данные", texts(self.w.sheet))
        self.load.assert_not_called()

    def test_selection(self):
        self.dev.responses["0100"] = b"7E8 06 41 00 80 30 00 00"
        self.dev.responses["010B"] = b"7E8 03 41 0B 5A"
        self.dev.responses["0101"] = b"7E8 06 41 01 81 07 05 04"
        d = self.probe()
        d.duration.setValue(20)
        d.tests.setChecked(True)
        d.sensors.click()
        for pid, c in d.params.items():
            c.setChecked(pid in (12, 11, 16))
        d.findChild(W.QScrollArea).ensureWidgetVisible(d.options)
        self.capture("selection", d)
        with patch("garage.series.monotonic", side_effect=count(0, 1.5)):
            d.capture.click()
            self.wait(lambda: not d.busy)
        self.settle()
        self.assertEqual(self.w.page, "monitor")
        self.assertIn("Давление во впуске", texts(self.w.active))
        self.assertNotIn("0110", self.dev.sent)
        self.assertEqual(self.dev.sent.count("0101"), 1)
        self.assertEqual(json.loads(self.sessions()[0]["details"])["duration"], 20)
        self.click("trace")
        self.assertIn("Пропусков", texts(self.w.sheet))
        self.assertFalse(self.dev.is_open)

    def test_readiness(self):
        self.dev.responses["0100"] = (
            b"7E8 06 41 00 88 18 00 01\r7E9 06 41 00 80 08 00 00"
        )
        self.dev.responses["0101"] = (
            b"7E8 06 41 01 82 17 05 04\r7E9 06 41 01 00 0B 5E 4A"
        )
        d = self.probe()
        d.tests.setChecked(True)
        d.basic.click()
        self.wait(lambda: not d.busy)
        self.settle()
        self.click("tab:systems")
        text = texts(self.w.active)
        self.assertIn("Завершено 3 из 5", text)
        self.assertIn("Завершено 2 из 5", text)
        self.assertNotIn("5 из 6", text)
        self.assertIn("Давление наддува", text)
        self.w.scroll.verticalScrollBar().setValue(460)
        self.capture("readiness", self.w)
        self.click("tab:log")
        self.assertIn("0101", texts(self.w.active))
        self.assertFalse(self.dev.is_open)
