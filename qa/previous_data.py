"""Воспроизводимая копия данных из исходников v2.9.0. Только локальный Git."""

import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = "7a7bec8675bca806350304c2269b77377146c015"

SCRIPT = """
import sys
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
from qa.offline import install
install()
base=Path(sys.argv[1])
sys.path[:0]=[str(base),str(base/"tests")]
from garage import __version__, engine_log, virtual_config
from garage.library import Library
from test_inspection import Base
from contextlib import closing
assert __version__=="2.9"
target=base.parent
with closing(Library(target/"old.sqlite3")) as lib:
    for profile in ("logan","kalina"):
        lib.car(profile).backup()
        virtual_config.PanelState(target/"old-panel.sqlite3",profile).save("Копия",copy=True)
test=Base()
try:
    test.setUp()
    engine_log.DATABASE=target/"engine.sqlite3"
    test.scan()
    assert test.dev.closed==1
finally:
    test.doCleanups()
"""


def prepare(directory):
    archive = directory / "previous.zip"
    subprocess.run(
        [
            "git",
            "archive",
            "-o",
            str(archive),
            BASE,
            "garage",
            "tests",
            "examples",
            "config-examples",
            "qa/obd-sample.json",
        ],
        cwd=ROOT,
        check=True,
    )
    old = directory / "previous"
    with zipfile.ZipFile(archive) as source:
        source.extractall(old)
    subprocess.run(
        [sys.executable, "-I", "-B", "-c", SCRIPT, str(old)], cwd=ROOT, check=True
    )
