"""Проверка ПК и локальных путей без обращения к оборудованию."""

import ast
import io
import sqlite3
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from garage.__main__ import main
from garage.json_file import check_local, read_json
from garage.library import Library, ROOT
from garage.preflight import check_computer
from garage.virtual_elm import VirtualELM327


class PreflightTest(unittest.TestCase):
    def test_check_only_uses_memory(self):
        output = io.StringIO()
        with (
            patch("garage.preflight._check_tk", return_value=(True, "Tk")),
            patch("sqlite3.connect", wraps=sqlite3.connect) as connect,
            patch.object(VirtualELM327, "exchange") as exchange,
            redirect_stdout(output),
        ):
            self.assertEqual(main(["check"]), 0)
            connect.assert_called_once_with(":memory:")
            exchange.assert_not_called()
        for line in ("14", "копий настроек — 4", "USB ELM327 отключён", "SQLite"):
            self.assertIn(line, output.getvalue())

    def test_missing_sqlite_or_tk_has_clear_error(self):
        with patch.dict(sys.modules, {"sqlite3": None, "tkinter": None}):
            output = io.StringIO()
            with redirect_stdout(output):
                self.assertEqual(main(["check"]), 1)
        self.assertIn("SQLite недоступна", output.getvalue())
        self.assertIn("Tkinter", output.getvalue())
        self.assertNotIn("Можно запускать", output.getvalue())

    def test_corrupt_or_swapped_examples_and_missing_files(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as folder:
            root = Path(folder)
            (root / "examples").mkdir()
            (root / "config-examples").mkdir()
            (root / "examples/logan-ok.json").write_bytes(
                (ROOT / "examples/kalina-ok.json").read_bytes()
            )
            (root / "examples/kalina-stored.json").write_bytes(b"{}")
            (root / "config-examples/kalina-enabled.json").write_bytes(
                (ROOT / "config-examples/logan-enabled.json").read_bytes()
            )
            with (
                patch("garage.library.ROOT", root),
                patch("garage.preflight._check_tk", return_value=(True, "Tk")),
            ):
                ready, message = check_computer()
            self.assertFalse(ready)
            for name in (
                "logan-ok.json",
                "kalina-stored.json",
                "kalina-enabled.json",
                "logan-timeout.json",
            ):
                self.assertIn(name, message)
            self.assertFalse((root / "data").exists())

    def test_no_port_options_or_free_commands(self):
        with (
            patch.object(VirtualELM327, "exchange") as exchange,
            redirect_stderr(io.StringIO()),
        ):
            for args in (
                ["check", "--port", "COM12"],
                ["app", "--auto-connect"],
                ["usb"],
                ["elm327", "examples/logan-ok.json", "--port", "COM12"],
                ["elm327", "examples/logan-ok.json", "--command", "04"],
                ["elm327", "examples/logan-ok.json", "--source", "usb"],
            ):
                with self.subTest(args=args), self.assertRaises(SystemExit) as exc:
                    main(args)
                self.assertEqual(exc.exception.code, 2)
            exchange.assert_not_called()

    def test_reject_device_names_before_file_io(self):
        # Имена передаём только функциям с подменённым доступом к диску.
        with (
            patch.object(Path, "is_file") as stat,
            patch.object(Path, "open") as file,
            patch.object(Path, "mkdir") as mkdir,
            patch("sqlite3.connect") as connect,
        ):
            for name in (
                "COM1",
                "com0.json",
                "COM124",
                "COM¹",
                "Com9 .json",
                "data/COM12.sqlite3",
                r"\\.\COM10",
                r"\\?\COM16",
                "//server/test.json",
                "/dev/ttyUSB0",
                "socket://host:42",
                "loop://",
                "rfc2217://host:42",
            ):
                with self.subTest(name=name):
                    with self.assertRaises(ValueError):
                        read_json(Path(name))
                    with self.assertRaises(ValueError):
                        Library(Path(name))
            for mock in (stat, file, mkdir, connect):
                mock.assert_not_called()
        for valid in (
            "data/garage.sqlite3",
            "компьютер.json",
            "car-com12.json",
            "comfort.html",
        ):
            check_local(Path(valid))

    def test_files_and_reports_do_not_talk_to_adapter(self):
        with (
            tempfile.TemporaryDirectory(dir=ROOT) as folder,
            patch.object(VirtualELM327, "exchange") as exchange,
            patch("garage.elm.ElmClient.initialize") as initialize,
            redirect_stdout(io.StringIO()),
        ):
            first = str(ROOT / "examples/logan-ok.json")
            second = str(ROOT / "examples/logan-stored.json")
            original = str(ROOT / "config-examples/logan-initial.json")
            updated = str(ROOT / "config-examples/logan-enabled.json")
            for args in (
                ["replay", first],
                ["config", "validate", original],
                ["config", "diff", original, updated],
                [
                    "report",
                    first,
                    second,
                    "--for",
                    "service",
                    "--output",
                    str(Path(folder) / "report.html"),
                ],
            ):
                self.assertEqual(main(args), 0)
            initialize.assert_not_called()
            exchange.assert_not_called()

    def test_application_imports_only_standard_library(self):
        for file in (ROOT / "garage").rglob("*.py"):
            tree = ast.parse(file.read_text(encoding="utf-8"))
            modules = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    modules.update(n.name.split(".")[0] for n in node.names)
                if isinstance(node, ast.ImportFrom) and node.level == 0:
                    modules.add(node.module.split(".")[0])
            with self.subTest(file=file.name):
                self.assertFalse(modules - sys.stdlib_module_names - {"garage"})
                self.assertFalse(
                    modules
                    & {
                        "socket",
                        "ctypes",
                        "subprocess",
                        "serial",
                        "usb",
                        "winreg",
                        "termios",
                    }
                )
