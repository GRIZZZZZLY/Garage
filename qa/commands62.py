"""Воспроизводимая проверка разрешённых запросов. Из корня через qa.offline."""

from pathlib import Path
import ast
import subprocess
import sys
from unittest.mock import patch
from garage import engine, __version__, adapter_check, usb


def main():
    assert getattr(sys, "_garage_offline", False)
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
    import test_adapter61 as previous
    from test_first62 import First62

    ref = "737bc3aa7f3e15219704d3e6246a7bee963c1e58"
    print("Garage Lab", __version__, "vs", ref)
    for name in "usb engine pids obd diagnostics identity series transports".split():
        f = "garage/" + name + ".py"

        def normalized(s):
            t = ast.parse(s)
            nodes = []
            for n in t.body:
                if name == "usb" and getattr(n, "name", "") == "_once":
                    assert not any(
                        isinstance(c, ast.Attribute) and c.attr == "write"
                        for c in ast.walk(n)
                    )
                    continue
                if name == "engine":
                    if getattr(n, "name", "") == "_run":
                        continue
                    for c in ast.walk(n):
                        if (
                            isinstance(c, ast.Call)
                            and getattr(c.func, "attr", "") == "announce"
                        ):
                            c.args = []
                        if (
                            isinstance(c, ast.Assign)
                            and getattr(c.targets[0], "id", "") == "phase"
                        ):
                            c.value = ast.Constant("")
                nodes.append(ast.dump(n))
            return nodes

        base = subprocess.check_output(["git", "show", ref + ":" + f]).decode()
        assert normalized(base) == normalized(Path(f).read_text(encoding="utf-8")), f
        print(name, "OK")
    print("Engine command map:", list(engine._WIRE))
    print("CR", all(v == k.encode() + b"\r" for k, v in engine._WIRE.items()))

    for kind in ("clean", "saved", "gap", "many"):
        case = First62()
        try:
            case.setUp()
            item = case.scan(kind)
            print(kind, item.status, case.dev.bytes)
            assert all(
                data == b"ATI\r" or data in engine._WIRE.values()
                for data in case.dev.bytes
            )
        finally:
            case.doCleanups()
    for buffered in (False, True):
        pair = previous.Checks()
        try:
            pair.setUp()
            pair.dev.buffered = buffered
            pair.dev.responses["010C"] = previous.RPM11
            s = pair.monitor()
            m = adapter_check.metrics(pair.c)
            print(
                "мониторинг",
                pair.dev.bytes,
                [p["t"] for p in s.trace],
                m["median"],
                m["pause"],
                m["points"],
            )
            assert m["pause"] == 250 * m["pauses"]
        finally:
            pair.doCleanups()
    for issue, error in (
        ("access", PermissionError(13, "model")),
        ("occupied", OSError()),
        ("speed", ValueError("baud")),
        ("open", OSError()),
    ):
        if issue == "occupied":
            error.winerror = 32
        case = previous.Checks()
        try:
            case.setUp()
            with patch.object(case.dev, "open", side_effect=error):
                with case.assertRaises(usb.UsbError):
                    case.info()
            assert case.c.issue == issue and not case.dev.bytes
            print("Не открыто", issue, case.dev.bytes)
        finally:
            case.doCleanups()


if __name__ == "__main__":
    main()
