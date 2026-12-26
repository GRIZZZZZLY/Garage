"""Вкладки этапа 03 на локальных данных. USB-драйвер в этих проверках подменён."""

import json
from unittest.mock import patch

from garage.engine import _WIRE
from garage.results import from_document
from garage_qt.demo_data import PARAMETERS, fixture, measurements
from garage_qt.diagnosis import Diagnosis, Parameter
from garage_qt.study import Study
from qa.offline import install
from qa.overview_tests import WindowCase
from qa.qt_tests import C, W, ROOT, THEMES, QTest, flush


def setUpModule():
    install()


def texts(widget):
    return "\n".join(label.text() for label in widget.findChildren(W.QLabel))


class DiagnosisTests(WindowCase):
    def test_select_block_and_keep_on_theme_and_resize(self):
        w = self.w
        self.click("demo")
        self.click("nav:diag")
        self.assertIsInstance(w.active, Diagnosis)
        self.click("tab:values")
        self.assertEqual(w.active.block.address, "7E8")
        self.assertTrue(w.active.findChild(W.QAbstractButton, "frameIssue"))
        combo = w.active.address
        combo.setCurrentIndex(1)
        combo.activated.emit(1)
        flush()
        self.assertFalse(w.active.findChild(W.QAbstractButton, "frameIssue"))
        self.assertEqual(w.active.block.address, "7E9")
        self.assertEqual(
            [x.value for x in w.active.findChildren(Parameter)],
            ["Не поддерживается", "Не поддерживается", "0 км/ч"],
        )
        self.assertFalse(any(x.chart for x in w.active.findChildren(Parameter)))
        self.click("tab:log")
        w.resize(1093, 614)
        w.change_theme(THEMES[1])
        flush()
        self.assertEqual((w.active.block.address, w.active.tab), ("7E9", "log"))
        self.assertNotIn("7E8", texts(w.active))
        self.assertIn("7E9 03 41 0D 00", texts(w.active))
        self.click("tab:systems")
        self.click("block:7E8")
        self.assertEqual((w.active.tab, w.active.block.address), ("values", "7E8"))
        self.load.assert_not_called()

    def test_demo_measurements_graphs_and_restricted_requests(self):
        w = self.w
        w.example("log")
        expected = (1500, 76, 0, 14.2, 3.1, 1.6, 28, 34)
        self.assertEqual(measurements("log"), expected)
        self.assertIn("0104", PARAMETERS)
        for key in ("04", "0104", "0106", "0107", "0142", "010F"):
            self.assertNotIn(key, _WIRE)
        self.assertNotIn("04", PARAMETERS)
        for i, q in enumerate(PARAMETERS):
            w.navigate("diag")
            self.click("tab:values")
            self.click("pid:" + q)
            self.assertEqual(w.page, "monitor")
            self.assertEqual(w.active.chart.values[30], expected[i])
            self.assertEqual(w.active.chart.metric_index, i)
        self.load.assert_not_called()
        self.assertFalse(self.log.exists())

    def test_kalina_repair_and_partial_are_distinct(self):
        w = self.w
        w.enter_demo("kalina")
        w.navigate("diag")
        self.assertEqual(w.active.result.protocol, "5")
        self.assertEqual(w.active.block.address, "10")
        self.assertTrue(w.active.result.clean)
        self.assertEqual(w.active.block.get("0107").status, "nodata")
        self.click("tab:log")
        self.assertIn("F1 10", texts(w.active))
        self.assertNotIn("7E8", texts(w.active))
        w.example("repair")
        w.navigate("diag")
        self.assertTrue(w.active.result.clean)
        self.assertEqual(w.active.block.cause.status, "no_frame")
        w.example("partial")
        w.navigate("diag")
        self.assertNotIn("Кодов нет", texts(w.active))
        self.assertIn("Тайм-аут", texts(w.active))
        self.assertIn("Не проверено", texts(w.active))
        self.click("issue:P0301")
        self.assertNotIn("2 000", texts(w.sheet))
        self.assertIn("прервалась", texts(w.sheet))
        self.click("back")
        self.assertEqual(w.active.tab, "log")
        self.assertNotIn("7E8 03 41 05 82", texts(w.active))
        self.assertNotIn("42 0C", texts(w.active))

    def test_history_selected_session_prior_only_and_no_private_link(self):
        w = self.w
        w.example("log")
        first = w.demo.session
        w.example("log")
        second = w.demo.session
        w.example("ok")
        live = w.demo.session
        w.open_demo_record(second)
        w.navigate("diag")
        self.assertEqual(w.active.session_id, second)
        self.assertEqual(w.lab.live, live)
        self.click("issue:P0301")
        self.assertIn("18 дек.", texts(w.sheet))
        self.assertIn("№ 1", texts(w.sheet))
        w.sheet.reject()
        w.open_demo_record(first)
        self.click("issue:P0301")
        self.assertNotIn("№ 2", texts(w.sheet))
        w.sheet.reject()
        w.set_private(True)
        w.example("log")
        w.navigate("diag")
        self.click("issue:P0301")
        self.assertNotIn("18 дек.", texts(w.sheet))
        self.assertIn("история недоступна", texts(w.sheet))
        self.load.assert_not_called()

    def test_legacy_trip_current_time_and_back(self):
        w = self.w
        w.navigate("diag")
        trip = next(row for row in w.car.trips() if row["scenario"] == "stored")
        w.choose(trip["id"], 300)
        self.click("byAddress")
        self.assertEqual(w.active.study.origin, "trip")
        self.assertEqual(w.active.block.address, w.trip.record.ecu)
        self.assertNotIn("7E8", texts(w.active))
        self.click("issue:P0301")
        self.assertTrue(w.active.result.issues[0].freeze)
        self.click("diag")
        self.click("return")
        self.assertEqual((w.trip.id, w.seconds), (trip["id"], 300))
        self.assertEqual(w.active.readings.rowCount(), 6)
        self.load.assert_not_called()

    def test_base_examples_file_return_and_bad_file(self):
        w = self.w
        w.navigate("history")
        for key in ("logan", "kalina"):
            w.switch(key)
            w.active.example()
            old = w.active.result.toPlainText()
            self.click("byAddress")
            self.assertEqual(
                (w.active.result.profile, w.active.result.protocol), (key, "6")
            )
            self.click("tab:values")
            self.assertEqual(len(w.active.findChildren(Parameter)), 3)
            self.assertFalse(any(p.chart for p in w.active.findChildren(Parameter)))
            self.click("return")
            self.assertEqual(w.active.result.toPlainText(), old)
            self.assertFalse(w.active.save.isEnabled())
        with patch.object(
            W.QFileDialog,
            "getOpenFileName",
            return_value=(str(ROOT / "qa" / "obd-sample.json"), ""),
        ):
            w.active.open_record()
        self.assertFalse(w.active.by_address.isEnabled())
        self.assertIsNone(w.active.study)
        self.load.assert_not_called()
        self.assertFalse(self.log.exists())

    def test_same_code_at_two_addresses_opens_exact_card(self):
        doc = json.loads((ROOT / "qa" / "obd-sample.json").read_text(encoding="utf-8"))
        doc["responses"][3]["reply"][1] = "7E9 04 43 01 03 01"
        w = self.w
        w.diagnose(Study.file(doc, "Тест", "Тест"))
        self.click("issue:P0301:7E9:03")
        self.assertIn("Блок 7E9", texts(w.sheet))
        self.assertIn("Кадр не сохранён", texts(w.sheet))
        self.assertNotIn("2 000", texts(w.sheet))
        self.click("back")
        self.assertEqual(w.active.block.address, "7E9")
        self.assertEqual(w.active.result, from_document(doc))
        self.load.assert_not_called()

    def test_selected_usb_session_survives_demo_and_returns_to_verification(self):
        w = self.w
        first = self.scan()
        self.scan("kalina")
        second = self.scan()
        self.scan()
        sent = list(self.dev.sent)
        w.navigate("history")
        w.active.refresh(second["id"])
        self.click("byAddress")
        study = w.active.study
        self.assertEqual(study.session, second["id"])
        prior = list(study.earlier(w, study.result.issues[0]))
        self.assertEqual(len(prior), 1)
        self.assertIn(f"№ {first['id']}", prior[0])
        self.click("issue:P0301")
        self.assertTrue(C.QThreadPool.globalInstance().waitForDone(3000))
        flush()
        self.assertIn(prior[0], texts(w.sheet))
        w.sheet.reject()
        flush()
        self.click("tab:log")
        self.assertNotIn("COM12", texts(w.active))
        w.enter_demo("kalina")
        w.navigate("diag")
        w.leave_demo()
        self.assertEqual((w.active.session_id, w.active.tab), (second["id"], "log"))
        self.click("return")
        self.assertEqual(w.active.selected["id"], second["id"])
        self.assertTrue(w.active.verify.isEnabled() and w.active.save.isEnabled())
        self.assertEqual(self.dev.sent, sent)

    def test_keyboard_and_scroll_across_sizes(self):
        w = self.w
        w.enter_demo("logan")
        w.navigate("diag")
        for size in ((1366, 768), (1093, 614), (911, 512), (390, 844), (360, 360)):
            w.resize(*size)
            flush()
            for tab in ("systems", "codes", "values", "log"):
                key = w.active.findChild(W.QAbstractButton, "tab:" + tab)
                key.setFocus()
                QTest.keyClick(key, C.Qt.Key_Return)
                flush()
                self.assertEqual(w.active.tab, tab)
                self.assertEqual(w.scroll.horizontalScrollBar().maximum(), 0)
                self.assertLessEqual(w.active.width(), w.scroll.viewport().width())
            QTest.keyClick(w, C.Qt.Key_PageDown)
            self.assertGreater(w.scroll.verticalScrollBar().value(), 0)
        self.assertEqual(fixture("log").profile, "logan")
        self.load.assert_not_called()
