"""Проверка обновления на синтетической базе из сохранённых локальных исходников 3.1."""

from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch
from zipfile import ZipFile

from garage import brief, engine_log, history, log_schema
from garage.capabilities import metadata
from garage.usb_report import session_data
from qa.previous_data import ROOT, SCRIPT

ORIGINAL = "0098395e93b8cfb8972d0861b727e15e2af0acdced2a5af5cfcb858ee547f076"


def main():
    archive = ROOT / "output" / "Garage-3.1-sources-20261226-154103.zip"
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
        script = SCRIPT.replace('=="2.9"', '=="3.1"').replace(
            "    test.scan()",
            """
    from garage.engine import read_vehicle
    from garage import history
    key=history.save_card(name="Прежняя карточка",model="Владелец",year="2010",engine="Двигатель")
    test.dev.responses["03"]=b"7E8 04 43 01 07 00\\r7E9 02 43 00"
    read_vehicle("COM12",38400,confirmed=True,vehicle_confirmed=True,basic_confirmed=True)
    history.bind(1,key)""",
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
                row = engine_log.exact_session(1)
                assert row["version"] == "3.1" and "explanations" in metadata(row)
                cards, items = history.catalog()
                item = items[0]
                assert cards[item.vehicle_id].model == "Владелец"
                assert not item.owner and not item.automatic
                assert not item.warning and not item.versions
                assert "Паспорт" not in brief.report(item)
                issue = item.result.issues[0]
                assert issue.code == "P0700" and issue.saved
                for text in (
                    brief.answer(item, issue.code),
                    brief.report(item),
                    brief.report(item, True),
                ):
                    assert (
                        "OBDScanner" in text
                        and "не сохранено" not in text
                        and issue.title in text
                    )
                assert "explanations" not in session_data(row)
        assert path.read_bytes() == saved
        with patch.object(engine_log, "DATABASE", restored):
            history.save_card(
                item.vehicle_id,
                name="Прежняя карточка",
                make="Марка",
                year="2010",
                engine="Двигатель",
                model_year="2011",
            )
            cards, items = history.catalog()
            assert (
                cards[item.vehicle_id].model_year == "2011"
                and cards[item.vehicle_id].model == "Владелец"
            )
            assert brief.report(items[0]) == brief.report(item)
        assert path.read_bytes() == saved
        print(
            "Журнал 3.1 и восстановленная копия · P0700, сохранённая справка OBDScanner, старые сведения не изменены."
        )


if __name__ == "__main__":
    main()
