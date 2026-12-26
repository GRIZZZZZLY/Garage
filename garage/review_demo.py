"""Учебные проверки только для явного показа в деморежиме."""

from .history import Check
from .results import Block, Field, Result
from .readiness import decode
from .review import Context
from . import series

EXAMPLES = {
    "trip": "Перед поездкой · нет ответа 7E9",
    "complete": "Перед поездкой · все группы прочитаны",
    "warm": "После ремонта · разный прогрев",
    "cold": "После ремонта · одинаковые условия",
    "lost": "После ремонта · обрыв связи",
    "sensors": "Симптомы · запись с отметками",
}


def sample(key):
    missing = key == "trip"
    lost = key == "lost"
    blocks = []
    for addr in ("7E8", "7E9") if key in ("trip", "complete") else ("7E8",):
        fields = {q: Field("empty", ()) for q in ("03", "07", "0A")}
        fields["0101"] = Field(
            "ok",
            decode(
                0x00070504
                if addr == "7E8" and key in ("trip", "complete")
                else 0x00070000
            ),
        )
        if key == "before":
            fields["03"] = Field("ok", ("P0301",))
        if missing and addr == "7E9":
            fields["07"] = Field("missing")
        if lost:
            fields = {
                "03": Field("timeout"),
                "07": Field("skipped"),
                "0A": Field("skipped"),
            }
        blocks.append(Block(addr, fields))
    status = "partial" if missing or lost else "ok"
    day = "01" if key == "before" else "08"
    result = Result("logan", "fixture", "6", status, tuple(blocks))
    return Check(
        "training-" + key,
        "training-34",
        "Renault Logan II",
        f"2026-02-{day}T08:30:00",
        "fixture",
        "model",
        "manual",
        status,
        None,
        "",
        "6",
        result,
        "demo",
        "3.4",
    )


def example(key):
    item = sample(key)
    if key in ("trip", "complete"):
        return item, None, Context("trip")
    if key == "sensors":
        return (
            item,
            None,
            Context("symptom", "cold", "start", "start", "На холодную", mark=1.5),
        )
    first = sample("before")
    return (
        item,
        first,
        Context(
            "repair",
            "warm" if key == "warm" else "cold",
            "idle",
            "idle",
            "После запуска",
            first.session_id,
            "cold",
            "idle",
        ),
    )


def recording():
    points = []
    for i in range(12):
        for j, (pid, v) in enumerate(
            (
                (12, (800 + i * 10) * 4),
                (5, 60 + i),
                (66, 13500),
                (4, 40 + i),
                (6, 125),
                (7, 129),
                (3, 512),
                (31, i),
            )
        ):
            data = v.to_bytes(2 if pid in (12, 66, 3, 31) else 1, "big")
            raw = (
                ["NO DATA"]
                if pid == 12 and 3 <= i <= 8
                else [f"7E8 {len(data) + 2:02X} 41 {pid:02X} " + data.hex(" ").upper()]
            )
            points.append(
                dict(
                    t=i + j / 10,
                    pid=pid,
                    raw=raw,
                    values=series.decode(pid, "6", raw, {"7E8"}),
                )
            )
    return series.check_trace(
        dict(
            format="garage.trace.demo.v1",
            source="fixture",
            protocol="6",
            points=points,
            marks=[1.5, 5.1],
        )
    )
