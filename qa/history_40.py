"""Читаем журнал и каталог, созданные прежним кодом исключительно на модели."""

from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch
from zipfile import ZipFile

from garage import catalog, engine_log, history, log_schema, review_store
from qa.previous_data import ROOT, SCRIPT

VERSION_40 = "faee1bb265804e232517cf4e069dfe36fafc43b7"


def main():
    with tempfile.TemporaryDirectory(dir=ROOT / "tmp") as name:
        work = Path(name)
        base = work / "original"
        source = work / "previous.zip"
        subprocess.run(
            [
                "git",
                "archive",
                "-o",
                str(source),
                VERSION_40,
                "garage",
                "garage_usb.py",
                "examples",
                "config-examples",
                "tests",
                "qa/obd-sample.json",
            ],
            cwd=ROOT,
            check=True,
        )
        with ZipFile(source) as archive:
            archive.extractall(base)
        script = SCRIPT.replace('=="2.9"', '=="4.0"').replace(
            "    test.scan()",
            """
    from garage import history,review,review_store,catalog
    test.scan()
    record = history.catalog()[1][0]
    review_store.save(record,review.Context(goal='symptom',symptom='idle',recorded='01.01.2026 10:00'))
    catalog.Library(target/"catalog.sqlite3").install(catalog.bundled())""",
        )
        subprocess.run(
            [sys.executable, "-I", "-B", "-c", script, str(base)], cwd=ROOT, check=True
        )
        original = work / "engine.sqlite3"
        package = work / "catalog.sqlite3"
        snapshot = (original.read_bytes(), package.read_bytes())
        backup = work / "restored.sqlite3"
        log_schema.recover(original, backup)
        for db in (original, backup):
            with patch.object(engine_log, "DATABASE", db):
                record = history.catalog()[1][0]
                assert engine_log.exact_session(record.session_id)["version"] == "4.0"
                assert record.codes and review_store.load(record).symptom == "idle"
        assert catalog.Library(package).current() == catalog.parse(catalog.bundled())
        assert snapshot == (original.read_bytes(), package.read_bytes())
        print(
            "Garage 4.0 · исходная и восстановленная проверки, условия и установленный каталог Б прочитаны. Исходные байты сохранены."
        )


if __name__ == "__main__":
    main()
