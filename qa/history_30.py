"""Проверка обновления на синтетической базе из сохранённых локальных исходников 3.0."""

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

ORIGINAL = "2db2e90bb4ad4a5d90cea292b79d4e856e6d35642c301526988aec83bef6577d"


def main():
    archive = ROOT / "output" / "Garage-3.0-sources-20261226-151647.zip"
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
        script = SCRIPT.replace('=="2.9"', '=="3.0"').replace(
            "    test.scan()",
            """
    from garage.engine import read_vehicle
    test.dev.responses["03"]=b"7E8 04 43 01 07 00\\r7E9 02 43 00"
    read_vehicle("COM12",38400,confirmed=True,vehicle_confirmed=True,basic_confirmed=True)""",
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
                assert row["version"] == "3.0" and "explanations" not in metadata(row)
                item = history.catalog()[1][0]
                issue = item.result.issues[0]
                assert issue.code == "P0700" and not issue.saved
                for text in (
                    brief.answer(item, issue.code),
                    brief.report(item),
                    brief.report(item, True),
                ):
                    assert (
                        "OBDScanner" in text
                        and "не сохранено" in text
                        and issue.title in text
                    )
                assert "explanations" not in session_data(row)
        assert path.read_bytes() == saved
        print(
            "Журнал 3.0 и восстановленная копия · P0700, текущая справка OBDScanner, старые сведения не изменены."
        )


if __name__ == "__main__":
    main()
