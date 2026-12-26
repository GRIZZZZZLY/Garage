"""G01–G24. Запуск через qa.offline с изолированным журналом и моделью порта."""

from contextlib import closing
from itertools import count
import json
import os
from pathlib import Path
import sqlite3
import time
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from qa.qt_tests import ROOT, C, W, QTest, flush
from qa.overview_tests import WindowCase
from garage import brief, engine_log, history, identity, virtual_config, log_schema
from garage.capabilities import capabilities, described, Definition, metadata
from garage.results import Field
from garage.usb import BAUDS, UsbError
from garage_qt.first import present
from garage_qt.section import page
from garage_qt.shell import PAGES, source
from garage_qt.virtual import Switch
from test_basic import START, READS
from test_identify import A, B, packets
import test_capabilities


def texts(parent):
    return "\n".join(
        x.text()
        for typ in (W.QLabel, W.QAbstractButton)
        for x in parent.findChildren(typ)
        if x.isVisible()
    )


class WizardCase(WindowCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch("garage_qt.adapter.confirm", return_value=True))
        self.warn = self.enterContext(patch.object(W.QMessageBox, "warning"))
        self.w.resize(1280, 800)
        flush()

    def wait(self, condition):
        for _ in range(400):
            QTest.qWait(5)
            time.sleep(0.008)
            if self.errors:
                raise self.errors[0]
            if condition():
                flush()
                return
        self.fail("Не завершилась операция " + self.w.selection.stage)

    def settle(self):
        self.assertTrue(C.QThreadPool.globalInstance().waitForDone(4000))
        flush()
        self.assertFalse(self.errors, self.errors)

    def shot(self, name, widget=None):
        if os.getenv("GARAGE_FIRST_SHOTS"):
            flush()
            self.assertTrue(
                (widget or self.w)
                .grab()
                .save(str(ROOT / "qa" / ("3.0-" + name + ".png")))
            )

    def probe(self):
        w = self.w
        w.open_usb()
        d = w.adapter
        self.assertIsNone(d.selection())
        d.scan_button.click()
        self.wait(lambda: not d.busy)
        self.assertEqual(d.port.currentIndex(), 0)
        d.baud.setCurrentIndex(BAUDS.index(38400))
        d.probe_button.click()
        self.wait(lambda: not d.busy)
        self.assertTrue(d.verified)
        return d

    def vin(self, value):
        self.dev.responses["0900"] = b"7E8 06 49 00 40 00 00 00"
        self.dev.responses["0902"] = (
            b"NO DATA" if value is None else "\r".join(packets(value)).encode()
        )

    def partial(self):
        self.dev.responses.update(
            {
                "03": b"7E8 04 43 01 04 20\r7E9 02 43 00",
                "07": b"7E8 02 47 00",
                "020200": b"7E8 05 42 02 00 04 20\r7E9 05 42 02 00 00 00",
            }
        )

    def poll(self, remember=False, offer=None, kind="basic"):
        d = self.probe()
        if remember:
            d.remember.setChecked(True)
        getattr(d, kind).click()
        self.wait(lambda: not d.busy)
        if offer is not None:
            self.assertEqual(self.w.selection.stage, "identity")
            d.findChild(W.QLineEdit, "newName").setText(offer)
            label = "Привязать к карточке" if offer else "Сохранить без привязки"
            next(b for b in d.findChildren(W.QPushButton) if b.text() == label).click()
            self.wait(lambda: not d.busy)
        if self.w.adapter:
            self.fail(d.result.toPlainText())
        self.settle()
        self.warn.assert_not_called()
        self.assertFalse(self.dev.is_open)
        sid = self.sessions()[-1]["id"]
        self.assertEqual(self.w.selection.sid, sid)
        self.assertEqual(self.w.active.session_id, sid)
        return history.catalog()[1][0]


class First(WizardCase):
    def test_G01(self):
        """Десять разделов, нет имён машин, значений или обращений к портам."""
        self.shot("start")
        for key in PAGES:
            self.w.navigate(key)
            self.settle()
            self.assertNotRegex(
                texts(self.w.active), "Logan|Kalina|P0301|4821|1526|об/мин"
            )
            self.assertIsNone(self.w.selection.sid)
            self.assertFalse(self.w.library_page or self.w.in_demo)
        self.load.assert_not_called()
        self.assertFalse(self.log.exists())

    def test_G02(self):
        """Обе основные кнопки открывают один мастер. Esc сохраняет исходную страницу."""
        for key in ("home", "diag"):
            self.w.navigate(key)
            self.click("primary")
            d = self.w.adapter
            self.assertEqual(d.scan_button.text(), "Найти адаптер")
            QTest.keyClick(d, C.Qt.Key_Escape)
            self.assertIsNone(self.w.adapter)
            self.assertEqual(self.w.page, key)
        self.load.assert_not_called()

    def test_G03(self):
        """При двух портах выбора нет. Смена и исчезновение снимают подтверждение."""
        ports = self.driver.ports.return_value
        ports.append(SimpleNamespace(device="COM2", vid=14, pid=25))
        self.w.open_usb()
        d = self.w.adapter
        d.scan()
        self.wait(lambda: not d.busy)
        self.assertEqual(d.port.currentIndex(), -1)
        d.baud.setCurrentIndex(0)
        self.assertFalse(d.probe_button.isEnabled() or self.dev.opened)
        d.port.setCurrentIndex(1)
        d.probe()
        self.wait(lambda: not d.busy)
        self.assertTrue(d.verified)
        d.port.setCurrentIndex(0)
        self.assertIsNone(d.verified)
        ports.pop()
        d.probe()
        self.wait(lambda: not d.busy)
        self.assertIn("отсутствует", d.result.toPlainText())
        self.assertEqual(self.dev.sent, ["ATI"])

    def test_G04(self):
        """Один ATI, один вызов закрытия, нет записи двигателя."""
        d = self.probe()
        self.assertIn("ещё не проверен", d.note.text())
        self.assertIn("ELM327", d.result.toPlainText())
        self.shot("wizard", d)
        self.assertEqual(self.dev.sent, ["ATI"])
        self.assertEqual(self.dev.closed, 1)
        self.assertFalse(self.log.exists())

    def test_G05(self):
        """Адаптер доступен, на первую карту нет ответа автомобиля. Коды не заявлены."""
        d = self.probe()
        self.dev.responses["0100"] = b"UNABLE TO CONNECT"
        d.basic.click()
        self.wait(lambda: not d.busy)
        self.assertIn("Автомобиль не ответил", d.result.toPlainText())
        self.assertNotIn("Кодов нет", d.result.toPlainText())
        self.assertTrue(d.retry.isVisible() and d.modify.isVisible())
        self.assertIsNone(self.w.selection.sid)
        self.assertFalse(self.dev.is_open)

        d.reject()
        self.dev.responses["0100"] = (
            b"7E8 06 41 00 08 18 00 01 00\r7E9 06 41 00 00 08 00 00 00"
        )
        self.dev.responses["07"] = None
        item = self.poll()
        self.assertEqual(item.status, "error")
        self.assertEqual(item.result.failure, "timeout")
        self.assertIn("P0301", item.codes)
        self.assertEqual(self.dev.sent[-1], "07")

    def test_G06(self):
        """Автоматически открыт частичный сеанс. P0420 и кадр у 7E8, пропуск 07 у 7E9."""
        self.scan()
        self.partial()
        item = self.poll()
        w = self.w
        self.assertEqual((w.page, w.active.tab), ("diag", "codes"))
        self.assertEqual(item.status, "partial")
        self.assertEqual(item.codes, ("P0420",))
        self.assertTrue(item.result.at("7E8").issues[0].freeze)
        self.assertFalse(item.result.at("7E9").issues)
        self.assertEqual(item.result.at("7E9").get("07").status, "missing")
        self.assertIn("Частичные данные", texts(w.active))
        self.assertIn("катализатора", texts(w.active))
        self.assertNotRegex(texts(w.active), "Logan|Kalina|P0301")
        self.shot("partial")
        self.click("features")
        self.settle()
        self.assertIn("Доступность настроек неизвестна", texts(w.active))
        self.shot("features")
        for key in ("reports", "assistant", "monitor", "history", "diag"):
            w.navigate(key)
            self.settle()
            self.assertEqual(w.selection.sid, item.session_id)
        self.assertEqual(w.active.session_id, item.session_id)

    def test_G07(self):
        """Новый VIN, отказ от имени, результат доступен отдельно без подстановки модели."""
        self.vin(A)
        item = self.poll(True, "")
        self.assertIsNone(item.vehicle_id)
        self.assertFalse(history.catalog()[0])
        self.assertNotRegex(texts(self.w.active), "Logan|Kalina")
        self.assertIn("не подтверждены", texts(self.w.active))
        card = history.save_card(name="Прежняя карточка", model="Указано владельцем")
        d = self.probe()
        d.remember.setChecked(True)
        d.basic.click()
        self.wait(lambda: not d.busy)
        d.binding.findChild(W.QComboBox).setCurrentIndex(1)
        next(
            b
            for b in d.binding.findChildren(W.QPushButton)
            if b.text() == "Привязать к карточке"
        ).click()
        self.wait(lambda: not d.busy)
        self.settle()
        self.assertEqual(self.w.selection.vehicle, card)
        self.assertEqual(identity.lookup(A).vehicle, card)
        self.assertIsNone(history.catalog()[1][-1].vehicle_id)

    def test_G08(self):
        """Две одноимённые карточки. После смены порта повтор A открыт под первым номером."""
        ids = []
        for i, value in enumerate((A, B, A)):
            self.vin(value)
            if i == 2:
                self.driver.ports.return_value[0].device = "COM2"
            ids.append(
                self.poll(True, "Семейный автомобиль" if i < 2 else None).vehicle_id
            )
        self.assertEqual(ids[0], ids[2])
        self.assertNotEqual(ids[0], ids[1])
        self.assertEqual(len(history.catalog()[0]), 2)
        self.assertIn("Распознано по VIN", texts(self.w.active))
        self.shot("recognized")

    def test_G09(self):
        """Без поддержки нет 0902. При NO DATA идентификация не мешает чтению двигателя."""
        self.dev.responses["0900"] = b"7E8 06 49 00 00 00 00 00"
        self.assertIn("P0301", self.poll(True).codes)
        self.assertNotIn("0902", self.dev.sent)
        self.vin(None)
        self.assertIn("P0301", self.poll(True).codes)
        self.assertIn("0902", self.dev.sent)
        self.assertIsNone(self.w.selection.vehicle)

    def test_G10(self):
        """Разные VIN и неполные кадры различаются. Ни одна запись не связана автоматически."""
        self.vin(A)
        self.dev.responses["0900"] += b"\r7E9 06 49 00 40 00 00 00"
        for data, word in (
            (packets(A) + packets(B, "7E9"), "разные VIN"),
            (packets(A)[:1], "Неполный"),
        ):
            self.dev.responses["0902"] = "\r".join(data).encode()
            self.assertIsNone(self.poll(True).vehicle_id)
            self.assertIn(word, texts(self.w.active))

    def test_G11(self):
        """Приватность исключает 09 и привязку. Токен, VIN и кадры не попали в журнал и отчёты."""
        self.vin(A)
        self.poll(True, "Машина")
        token = identity.lookup(A).token.hex()
        self.dev.sent.clear()
        self.w.set_private(True)
        self.assertIsNone(self.poll().vehicle_id)
        self.assertFalse(set(self.dev.sent) & {"0900", "0902"})
        for record in history.catalog()[1]:
            row = engine_log.exact_session(record.session_id)
            for text in (
                row["details"],
                row["summary"],
                brief.report(record),
                brief.report(record, True),
                texts(self.w.active),
            ):
                for value in (A.decode(), token, "49 02 01", '"0902"', '"0900"'):
                    self.assertNotIn(value.upper(), text.upper())

    def test_G12(self):
        """Утрата и подмена ключа блокируют узнавание. Забывание сохраняет прежнюю историю."""
        self.vin(A)
        car = self.poll(True, "Машина").vehicle_id
        key = self.dir / "garage-vin.key"
        original = key.read_bytes()
        key.unlink()
        for _ in range(2):
            self.assertIsNone(self.poll(True).vehicle_id)
            self.assertIn("недоступна", texts(self.w.active))
            key.write_bytes(b"x" * len(original))
        key.write_bytes(original)
        identity.forget(car)
        self.assertIsNone(self.poll(True, "").vehicle_id)
        self.assertEqual(history.catalog()[1][-1].vehicle_id, car)

    def interrupt(self, late):
        a = self.scan()["id"]
        c = self.scan("kalina")["id"]
        w = self.w
        w.open_session(a)
        self.settle()
        d = self.probe()
        hold, entered = Event(), Event()

        def delay():
            if self.dev.sent[-1] == "0100":
                entered.set()
                hold.wait(3)

        self.dev.on_read = delay
        d.basic.click()
        d.basic.click()
        self.assertTrue(entered.wait(2))
        d.reject()
        self.assertTrue(d.busy)
        if late:
            w.open_session(c)
            self.settle()
        hold.set()
        self.wait(lambda: w.adapter is None)
        self.settle()
        self.assertEqual(len(self.sessions()), 3)
        self.assertEqual(self.sessions()[-1]["status"], "cancelled")
        self.assertEqual(len(self.dev.opened), self.dev.closed)
        self.assertEqual(self.dev.closed, 4)
        self.assertEqual(w.selection.sid, c if late else None)
        if late:
            self.assertEqual(w.active.session_id, c)
        else:
            self.assertNotIn("P0301", texts(w.active))

    def test_G13(self):
        """Запоздалый ответ отменённого B не изменил открытый C. Все три записи на месте."""
        self.interrupt(True)

    def test_G14(self):
        """Демо без модели требует явного выбора панели. При выходе восстановлены возможности владельца."""
        sid = self.poll().session_id
        w = self.w
        w.navigate("tune")
        w.example("fresh")
        w.sheet.reject()
        w.navigate("tune")
        self.assertFalse(w.active.findChildren(Switch))
        self.assertFalse(w.training_config)
        self.click("panel:kalina")
        self.assertTrue(w.active.findChildren(Switch))
        w.leave_demo()
        self.assertEqual((w.page, w.active.session_id), ("tune", sid))
        self.assertFalse(w.active.findChildren(Switch))

    def test_G15(self):
        """Карты раздельны, продолжение неизвестно, неизвестный номер без выдуманного названия."""
        self.dev.responses["0100"] = (
            b"7E8 06 41 00 08 18 04 01\r7E9 06 41 00 00 08 00 00"
        )
        rows = {(r.address, r.key): r for r in capabilities(self.poll().result)}
        self.assertEqual(rows["7E8", "0120"].state, "Не проверено")
        self.assertEqual(rows["7E9", "PID 0C"].state, "Не заявлено этим блоком")
        self.assertEqual(rows["7E8", "PID 16"].title, "")
        self.assertEqual(rows["7E8", "PID 16"].state, "Заявлено блоком")

    def test_G16(self):
        """Ноль, пустая группа, NO DATA, пропуск и отрицательный ответ различимы."""
        self.dev.responses.update(
            {"07": b"7E8 02 47 00", "0A": b"NO DATA", "0105": b"7E8 03 7F 01 12"}
        )
        r = self.poll().result
        a, b = r.blocks
        self.assertFalse(r.clean)
        self.assertEqual(a.get("010D").text, "0 км/ч")
        self.assertEqual(
            [x.status for x in (a.get("07"), a.get("0A"), b.get("07"), a.get("0105"))],
            ["empty", "nodata", "missing", "rejected"],
        )

    def test_G17(self):
        """Проверены точное, частичное и неоднозначное совпадения. Реальных правил ноль."""
        test_capabilities.Rules().test_exact_partial_ambiguous()

    def test_G18(self):
        """Восьмая строка отображена с доказательством и статусом. Лишнее поле копии отклонено."""
        root = page(self.w, "Проверка", "Модель")
        defs = [
            Definition("6", "7E8", "S1", str(n), "Параметр", "Описание А")
            for n in range(8)
        ]
        answers = {str(n): Field("ok", 0 if n != 7 else False) for n in range(8)}
        self.assertFalse(described("6", "7E8", "S2", defs, answers))
        rows = described("6", "7E8", "S1", defs, answers)
        self.assertEqual(rows[7].value, "Выключено")
        present(self.w, root, rows)
        self.assertIsNotNone(root.findChild(W.QLabel, "feature:7E8:7"))
        root.findChild(W.QAbstractButton, "proof:7E8:7").click()
        self.assertEqual(
            len(
                [
                    v
                    for v in root.findChildren(W.QLabel)
                    if "Описание А" in v.text() and not v.isHidden()
                ]
            ),
            1,
        )
        self.assertEqual(
            len([v for v in root.findChildren(W.QLabel) if "Прочитано" in v.text()]), 8
        )
        doc = dict(
            profile="logan",
            format="garage.config.v2",
            source="simulator",
            settings=virtual_config.defaults("logan") | {"extra": False},
        )
        self.assertRaises(UsbError, virtual_config.parse, doc, "logan")
        root.deleteLater()

    def test_G19(self):
        """В обоих отчётах и ответах помощника совпадают описания трёх кодов. Для P1337 нет догадки."""
        for code in ("P0301", "P0133", "P0420", "P1337"):
            self.dev.responses["03"] = (
                f"7E8 04 43 01 {code[1:3]} {code[3:]}\r7E9 02 43 00".encode()
            )
            item = self.poll()
            issue = item.result.issues[0]
            self.assertEqual(issue.code, code)
            self.assertEqual(bool(issue.reference), code != "P1337")
            self.assertEqual("Нет проверенной" in issue.title, code == "P1337")
            for doc in (
                brief.answer(item, code),
                brief.report(item),
                brief.report(item, True),
            ):
                self.assertIn(issue.title, doc)
                self.assertIn(issue.reference, doc)
                self.assertIn(code, doc)

    def test_G20(self):
        """Снимок, карта и ряд открыты по разным номерам. Данные не наследуются."""
        self.poll()
        self.dev.responses["0120"] = b"7E8 06 41 20 00 00 00 00"
        self.assertIsNone(self.poll(kind="maps").result)
        self.assertEqual(self.w.selection.kind, "supported")
        self.assertFalse(
            any(c.value for c in capabilities(record=self.w.selection.record))
        )
        with patch("garage.series.monotonic", side_effect=count(0, 12)):
            self.assertIsNone(self.poll(kind="capture").result)
        self.assertEqual(self.w.selection.kind, "monitor")
        self.assertEqual(self.w.page, "monitor")
        self.assertIn("График записи", texts(self.w.active))
        self.assertNotIn("P0301", texts(self.w.active))
        self.assertTrue(
            any(c.value for c in capabilities(record=self.w.selection.record))
        )

    def test_G21(self):
        """Журнал 2.9, возврат копии, 14 поездок и обе схемы. Сбой сохранения виден в мастере."""
        from qa.previous_data import prepare

        prepare(self.dir)
        from garage.library import Library

        with closing(Library(self.dir / "old.sqlite3")) as lib:
            for profile in ("logan", "kalina"):
                car = lib.car(profile)
                self.assertEqual(len(car.trips()), 7)
                self.assertEqual(car.copy(car.backups()[0]["id"]), car.config())
                state = virtual_config.PanelState(
                    self.dir / "old-panel.sqlite3", profile
                )
                self.assertEqual(state.copies[0][3], state.current)
        self.assertEqual(self.sessions()[0]["version"], "2.9")
        self.assertNotIn("catalog", metadata(self.sessions()[0]))
        log_schema.recover(self.log, self.dir / "backup.sqlite3")
        vehicle = history.save_card(
            name="Своя", model="Модель владельца", trim="Неизвестно"
        )
        car = history.catalog()[0][vehicle]
        self.assertEqual(car.model, "Модель владельца")
        self.assertIn("model", dict(car.edits))
        self.assertEqual(self.poll().session_id, 2)
        with closing(sqlite3.connect(self.log)) as db:
            db.execute(
                "CREATE TRIGGER broken BEFORE UPDATE OF details ON sessions BEGIN SELECT RAISE(ABORT,'test'); END"
            )
        d = self.probe()
        d.basic.click()
        self.wait(lambda: not d.busy)
        self.assertIn("Не удалось сохранить", d.result.toPlainText())
        self.assertIsNone(self.w.selection.sid)
        self.assertEqual(self.sessions()[-1]["status"], "interrupted")
        log_schema.recover(self.dir / "backup.sqlite3", self.dir / "return.sqlite3")
        with patch("garage.engine_log.DATABASE", self.dir / "return.sqlite3"):
            self.assertEqual(len(history.catalog()[1]), 1)
            self.assertIn("P0301", history.catalog()[1][0].codes)

    def test_G22(self):
        """Проверены широкое, компактное и узкое окна, длинное имя, Tab, Enter и Esc."""
        w = self.w
        b = w.active.findChild(W.QAbstractButton, "primary")
        b.setFocus()
        QTest.keyClick(b, C.Qt.Key_Return)
        d = w.adapter
        QTest.keyClick(d, C.Qt.Key_Tab)
        self.assertIsNotNone(d.focusWidget())
        QTest.keyClick(d, C.Qt.Key_Escape)
        self.partial()
        self.vin(A)
        sid = self.poll(True, "Очень длинное название автомобиля для теста").session_id
        for size in ((1366, 768), (1280, 800), (911, 512), (390, 844)):
            w.resize(*size)
            for key in ("diag", "tune", "monitor"):
                w.navigate(key)
                self.settle()
                self.assertLessEqual(
                    w.active.minimumSizeHint().width(), w.scroll.width(), (key, size)
                )
                self.assertEqual(w.selection.sid, sid)
                if key == "diag":
                    self.assertIn("Частичные данные", texts(w.active))
            w.open_usb()
            d = w.adapter
            flush()
            self.assertEqual(
                d.findChild(W.QScrollArea).horizontalScrollBar().maximum(), 0
            )
            d.reject()

    def test_G23(self):
        """Импорт, история, отчёт и смена описаний без опроса. Трасса USB совпала с разрешённым порядком."""
        w = self.w
        with patch.object(
            W.QFileDialog,
            "getOpenFileName",
            return_value=(str(ROOT / "qa/obd-sample.json"), ""),
        ):
            w.open_file()
            self.settle()
        self.assertEqual(source(w)[0], "Из файла")
        sid = w.selection.sid
        for key in ("reports", "history", "tune", "diag"):
            w.navigate(key)
            self.settle()
            self.assertEqual(w.selection.sid, sid)
        test_capabilities.Rules().test_exact_partial_ambiguous()
        self.load.assert_not_called()
        item = self.poll()
        brief.report(item)
        self.assertEqual(self.dev.sent, ["ATI", *START, *READS, "ATPC"])

    def test_G24(self):
        """Двойное подтверждение и отмена дали одно чтение, старые коды скрыты, число закрытий совпало."""
        self.interrupt(False)


def main():
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(First)
    cases = list(suite)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    errors = dict(result.failures + result.errors)
    skipped = dict(result.skipped)
    rows = []
    for case in cases:
        state = (
            "failed" if case in errors else "skipped" if case in skipped else "passed"
        )
        rows.append(
            dict(
                id=case._testMethodName[-3:],
                status=state,
                test="qa/first_tests.py · " + case._testMethodName,
                observed=errors.get(case, skipped.get(case, case.shortDescription())),
            )
        )
    path = Path("tmp/garage-3.0-results.json")
    path.parent.mkdir(exist_ok=True)
    path.write_text(
        json.dumps(
            dict(format="garage.next.results.v1", results=rows),
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    raise SystemExit(int(not result.wasSuccessful() or bool(skipped)))


if __name__ == "__main__":
    main()
