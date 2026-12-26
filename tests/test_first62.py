"""Проверки Garage 6.2. Только модель с записью байтов и временный журнал."""

from dataclasses import replace
from unittest.mock import patch
from garage import (
    brief,
    conclusion,
    diagnostic_log,
    engine,
    engine_log,
    history,
    log_schema,
    review,
    review_demo,
    usb,
    service,
    adapter_store,
)
from garage_qt.demo_data import build, fixture

if __package__:
    from . import test_engine as previous, test_adapter61
else:
    import test_engine as previous
    import test_adapter61


class First62(previous.Base):
    def setUp(self):
        super().setUp()
        self.dev = test_adapter61.Wire()
        self.driver.device.return_value = self.dev

    def scan(self, kind="clean"):
        data, _ = build(kind)
        d = self.dev
        d.responses["0100"] = "\r".join(data["support"]).encode()
        d.responses.update(
            {
                row["request"]: "\r".join(row["reply"]).encode()
                for row in data["responses"]
            }
        )
        engine.read_vehicle(
            "COM12",
            38400,
            confirmed=True,
            vehicle_confirmed=True,
            basic_confirmed=True,
            remember=False,
        )
        return history.catalog()[1][0]

    def model(self, kind):
        r = fixture(kind)
        return replace(review_demo.sample("complete"), result=r, status=r.status)

    def test_G62_04_bytes(self):
        r = self.scan()
        c = conclusion.make(r)
        self.assertEqual(
            (c.connection, c.partial, c.read, c.issues), ("vehicle", False, 6, ())
        )
        self.assertEqual(c.action, "first")
        self.assertIn("В прочитанных группах кодов нет", c.title)
        self.assertEqual(
            self.dev.bytes,
            [
                q.encode() + b"\r"
                for q in "ATI ATD ATM0 ATS1 ATH1 ATCAF1 ATSP0 0100 ATDPN 010C 0105 010D 03 07 0A 020000 020200 ATPC".split()
            ],
        )

    def test_G62_05_saved(self):
        c = conclusion.make(self.scan("saved"))
        self.assertEqual(
            [(i.code, i.request, i.address) for i in c.issues], [("P0301", "03", "7E8")]
        )
        self.assertTrue(c.issues[0].freeze)
        self.assertEqual(c.action, "shop")
        self.assertFalse(conclusion.make(self.scan("noframe")).issues[0].freeze)

    def test_G62_06_waiting(self):
        c = conclusion.make(self.scan("waiting"))
        self.assertEqual(
            [(i.code, i.request, i.freeze) for i in c.issues], [("P0301", "07", "")]
        )
        self.assertIn("не подтверждена", conclusion.MEANING["07"])

    def test_G62_07_permanent(self):
        c = conclusion.make(self.scan("permanent"))
        self.assertEqual([(i.code, i.request) for i in c.issues], [("P0420", "0A")])
        self.assertIn("после ремонта", conclusion.MEANING["0A"])

    def test_G62_08_distinct(self):
        r = self.scan("saved")
        from garage.results import Field

        b = r.result.blocks[0]
        for q in ("07", "0A"):
            b.fields[q] = Field("ok", ("P0301",))
        items = conclusion.make(r).issues
        self.assertEqual([i.request for i in items], ["03", "07", "0A"])
        self.assertEqual([bool(i.freeze) for i in items], [True, False, False])
        self.assertEqual(len(r.codes), 1)

    def test_G62_09_addresses(self):
        r = self.scan("gap")
        c = conclusion.make(r)
        self.assertEqual(
            [(b.address, b.read) for b in c.blocks], [("7E8", 3), ("7E9", 2)]
        )
        self.assertIn("7E9", next(x for x in c.gaps if "Ожидающие" in x))

    def test_G62_10_partial(self):
        r = self.scan("gap")
        c = conclusion.make(r)
        self.assertTrue(c.partial)
        self.assertEqual(c.read, 5)
        self.assertEqual(c.title, "Получена часть данных")
        self.assertEqual(c.action, "gaps")
        self.assertIn("Нет ответа блока", " ".join(c.gaps))
        self.assertIn("Не поддерживается", " ".join(c.gaps))

    def test_G62_17_no_vin(self):
        r = self.scan()
        self.assertIsNone(r.vehicle_id)
        self.assertFalse(any(q.startswith("09") for q in self.dev.sent))
        history.save_first(r, km=0, memo="Без машины")
        updated = history.catalog()[1][0]
        self.assertEqual(
            (updated.vehicle_id, updated.km, updated.memo), (None, 0, "Без машины")
        )
        self.assertFalse(history.catalog()[0])

    def test_G62_18_binding(self):
        r = self.scan()
        key = history.save_card(name="Kalina", km=150)
        history.save_first(r, vehicle_id=key)
        updated = history.catalog()[1][0]
        self.assertEqual(
            (updated.vehicle_id, updated.binding, updated.km), (key, "manual", None)
        )

    def test_G62_20_repeat(self):
        r = self.scan()
        history.save_first(r, new={"name": "A"})
        with self.assertRaises(usb.UsbError):
            history.save_first(r, new={"name": "A"})
        r = history.catalog()[1][0]
        history.save_first(r, vehicle_id=r.vehicle_id, memo="Ещё")
        self.assertEqual([len(x) for x in history.catalog()], [1, 1])

    def test_G62_21_names(self):
        a, b = [history.save_card(name="Одинаковые") for _ in range(2)]
        self.assertNotEqual(a, b)
        history.save_first(self.scan(), vehicle_id=b)
        self.assertEqual(history.catalog()[1][0].vehicle_id, b)

    def test_G62_22_aba(self):
        a, b = [history.save_card(name=name) for name in ("А", "Б")]
        for key in (a, b, a):
            r = self.scan()
            self.assertIsNone(r.vehicle_id)
            history.save_first(r, vehicle_id=key)
        self.assertEqual([x.vehicle_id for x in history.catalog()[1]], [a, b, a])
        self.assertEqual(self.dev.opened, ["COM12"] * 3)

    def test_G62_23_km(self):
        r = self.scan()
        for bad in (-1, 10_000_000, True, 0.5, "1"):
            with self.assertRaises(usb.UsbError):
                history.save_first(r, km=bad, new={"name": "Машина"})
        key = history.save_first(r, km=100, new={"name": "Машина"})
        other = self.scan()
        with self.assertRaisesRegex(usb.UsbError, "противоречит"):
            history.save_first(other, km=0, vehicle_id=key)
        history.save_first(other, km=0, vehicle_id=key, confirm=True)
        self.assertEqual([x.km for x in history.catalog()[1]], [0, 100])
        history.save_first(history.catalog()[1][0], vehicle_id=key, km=110)
        self.assertEqual([x.km for x in history.catalog()[1]], [110, 100])

    def test_G62_24_memo(self):
        r = self.scan()
        for bad in ("A" * 801, "А\x00Б", "VF123456789012345"):
            with self.assertRaises(usb.UsbError):
                history.save_first(r, memo=bad, new={"name": "Машина"})
        self.assertFalse(history.catalog()[0])
        history.save_first(r, memo="Без VIN\nДо поездки")
        self.assertEqual(history.catalog()[1][0].memo, "Без VIN\nДо поездки")

    def test_G62_26_no_service(self):
        key = history.save_first(self.scan(), new={"name": "Машина"})
        for _ in range(2):
            conclusion.make(history.catalog()[1][0])
            self.assertFalse(service.Book().entries(key))

    def test_G62_31_privacy(self):
        r = self.scan()
        history.save_first(
            r,
            km=654321,
            memo="Личное",
            new={"name": "Фамилия", "make": "Секрет", "model": "Частное"},
        )
        r = history.catalog()[1][0]
        text = diagnostic_log.render([diagnostic_log.load(r)]).text
        self.assertIn(conclusion.make(r).title, text)
        for word in (
            "654321",
            "Личное",
            "Фамилия",
            "Секрет",
            "Частное",
            "COM12",
            "SECRET-ID",
        ):
            self.assertNotIn(word, text)
        self.assertIn("654321", brief.short_report(r))
        self.assertNotIn("Фамилия", brief.short_report(r))

    def test_G62_35_monitor(self):
        r = replace(self.model("saved"), kind="monitor", result=None)
        c = conclusion.make(r)
        self.assertEqual(c.explanation, conclusion.MONITOR)
        self.assertFalse(c.issues)
        with self.assertRaises(usb.UsbError):
            brief.short_report(r)

    def test_G62_36_restore(self):
        from qa import previous_data

        old = "737bc3aa7f3e15219704d3e6246a7bee963c1e58"
        script = previous_data.SCRIPT.replace('=="2.9"', '=="6.1"').replace(
            "    test.scan()",
            """    from garage import history, adapter_check, adapter_store, service, review_store, review
    c=adapter_check.Check("basic",38400,"model")
    adapter_store.record(c,test.scan)
    r=history.catalog()[1][0]
    key=history.bind(r.session_id,new={"name":"Прежняя","km":543})
    history.save_memo(r.session_id,"До обновления")
    service.Book().save(key,service.Job("Работа","2025-01-01",500,"ТО",12345))""",
        )
        with (
            patch.object(previous_data, "BASE", old),
            patch.object(previous_data, "SCRIPT", script),
        ):
            previous_data.prepare(self.dir)
        before = self.log.read_bytes()
        original = history.catalog()[1][0]
        self.assertEqual(before, self.log.read_bytes())
        self.scan()
        restored = self.dir / "recover.db"
        log_schema.recover(self.log, restored)
        with patch.object(engine_log, "DATABASE", restored):
            r = history.catalog()[1][-1]
            self.assertEqual(r, original)
            self.assertEqual((r.name, r.km, r.memo), ("Прежняя", 543, "До обновления"))
            self.assertEqual(engine_log.exact_session(r.session_id)["version"], "6.1")
            self.assertEqual(len(service.Book().entries(r.vehicle_id)), 1)
            self.assertTrue(adapter_store.history("model"))

    def test_G62_38_bad_database(self):
        self.log.write_bytes(b"damaged")
        with self.assertRaises(usb.UsbError):
            history.catalog()
        self.assertEqual(self.log.read_bytes(), b"damaged")
        self.assertTrue(conclusion.make(self.model("clean")).blocks)
        self.assertFalse(self.dev.bytes)

    def test_D62_09_unknown(self):
        i = conclusion.make(self.model("unknown")).issues[0]
        self.assertEqual(conclusion.description(i), conclusion.UNKNOWN)

    def test_D62_16_17_repair(self):
        for key in ("cold", "warm"):
            b, a, c = review_demo.example(key)
            value = review.analyse(b, c, a)
            if key == "cold":
                self.assertIn("P0301 не получен", " ".join(value.changes))
                self.assertFalse(value.reason)
            else:
                self.assertTrue(value.reason)
                self.assertFalse(value.changes)

    def test_D62_18_pending(self):
        c = conclusion.make(self.model("readiness"))
        self.assertIs(c.blocks[0].lamp, False)
        self.assertIn("Не завершён", dict(c.blocks[0].tests).values())
        self.assertIsNone(c.blocks[1].lamp)
        self.assertFalse(c.issues)
        self.assertFalse(c.partial)
