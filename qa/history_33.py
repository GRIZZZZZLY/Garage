"""Снимок и ряд из изолированной копии 3.3, открытые в 3.4 и 4.0."""

from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch
from zipfile import ZipFile

from garage import brief, engine_log, history, log_schema, series
from garage.capabilities import metadata
from qa.previous_data import ROOT, SCRIPT

ORIGINAL = "cc5dc09b4e1fe9baa71624f584b5c738c001dab724e10e42f533a03dd386dca2"


def main():
    archive = ROOT / "output" / "Garage-3.3-sources-20261226-163525.zip"
    assert sha256(archive.read_bytes()).hexdigest() == ORIGINAL
    with tempfile.TemporaryDirectory(dir=ROOT / "tmp") as tmp:
        base = Path(tmp) / "original"
        with ZipFile(archive) as source:
            for name in source.namelist():
                if (
                    name.startswith(
                        (
                            "tests/",
                            "garage/",
                            "examples/",
                            "config-examples/",
                            "qa/obd-",
                        )
                    )
                    or name == "garage_usb.py"
                ):
                    source.extract(name, base)
        script = (
            SCRIPT.replace('=="2.9"', '=="3.3"')
            .replace(
                "    test.scan()",
                """
    from garage import history,engine
    from unittest.mock import patch
    from itertools import count
    key=history.save_card(name="Прежняя карточка",model="Модель",year="2010",engine="Двигатель",model_year="2011")
    engine.read_vehicle("COM12",38400,confirmed=True,vehicle_confirmed=True,basic_confirmed=True)
    history.bind(1,key)
    test.dev.responses["0100"]=b"7E8 06 41 00 08 10 00 00"
    with patch("garage.series.monotonic",side_effect=count(0,0.5)),patch("garage.series.sleep"):
        engine.read_monitor("COM12",38400,confirmed=True,vehicle_confirmed=True,monitor_confirmed=True,duration=4)
    """,
            )
            .replace("assert test.dev.closed==1", "assert test.dev.closed==2")
        )
        subprocess.run(
            [sys.executable, "-I", "-B", "-c", script, str(base)], cwd=ROOT, check=True
        )
        path = Path(tmp) / "engine.sqlite3"
        saved = path.read_bytes()
        restored = path.with_name("return.sqlite3")
        log_schema.recover(path, restored)
        for db in (path, restored):
            with patch.object(engine_log, "DATABASE", db):
                cards, (monitor, item) = history.catalog()
                assert (
                    cards[item.vehicle_id].model_year == "2011"
                    and dict(item.owner)["year"] == "2010"
                )
                assert "Паспорт" in brief.report(
                    item
                ) and "Лампа неисправности" not in brief.report(item)
                assert monitor.kind == "monitor"
                row = engine_log.exact_session(monitor.session_id)
                assert row["version"] == "3.3"
                doc = series.trace_document(row["protocol"], metadata(row)["trace"])
                series.check_trace(doc)
                assert {point["pid"] for point in doc["points"]} == {5, 12}
        assert path.read_bytes() == saved
        print(
            "Журнал 3.3 и восстановленная копия · паспорт, снимок и два ряда без подстановки самотестов. Байты исходного файла сохранены."
        )


if __name__ == "__main__":
    main()
