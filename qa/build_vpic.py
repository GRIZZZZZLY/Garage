"""Получить ограниченную выборку открытых фактов vPIC из локального ZIP NHTSA.

Файл SQL читается как текст. Ни одна команда из него не исполняется.
"""

import collections
import hashlib
from pathlib import Path
import re
import sqlite3
import sys
import zipfile
from contextlib import closing

SHA256 = "53ddb895add3fa4224db580c34dc7163197b44ccadaefc7d22cd539d74ddb2ef"
OUTPUT = Path(__file__).resolve().parents[1] / "garage/reference/vpic.sqlite3"


def rows(stream):
    for line in stream:
        if not line.startswith(b"COPY vpic."):
            continue
        name = line.split()[1][5:].decode()
        if name not in (
            "wmi",
            "wmi_vinschema",
            "vinschema",
            "make",
            "manufacturer",
            "model",
            "make_model",
            "pattern",
            "wmi_make",
        ):
            continue
        for line in stream:
            if line.startswith(b"\\."):
                break
            yield name, line.rstrip(b"\r\n").decode().split("\t")


def mask(key):
    # Позиционные маски, без регулярных выражений из базы и без формул.
    tokens = re.findall(r"\[[A-Z0-9-]+\]|[A-Z0-9*|]", key)
    if "".join(tokens) != key or len(tokens) > 14 or not key or "#" in key:
        return None
    if len(tokens) > 5 and tokens[5] != "|":
        return None
    if not any(t != "*" for t in tokens[:5]):
        return None
    slots = []
    for token in tokens:
        if token == "|":
            continue
        if not token.startswith("["):
            slots.append(token)
            continue
        choices = token[1:-1]
        for a, b in re.findall("([A-Z0-9])-([A-Z0-9])", choices):
            choices = choices.replace(
                a + "-" + b, "".join(map(chr, range(ord(a), ord(b) + 1)))
            )
        if "-" in choices or not choices:
            return None
        slots.append(choices)
    return ".".join(slots)


def build(stream, db):
    table = collections.defaultdict(list)
    for name, row in rows(stream):
        if name == "pattern":
            if row[3] not in ("28", "18", "38", "13", "9"):
                continue
            key = mask(row[2].upper())
            if (
                key
                and row[4]
                and row[4] != r"\N"
                and len(row[4]) <= 100
                and row[4].isprintable()
            ):
                table[name].append(
                    (int(row[1]), key, int(row[3]), row[4].strip(), int(row[0]))
                )
        else:
            table[name].append(row)

    def titles(key):
        return {r[0]: r[1].strip() for r in table[key] if r[1].isprintable()}

    makes, models, companies = map(titles, ("make", "model", "manufacturer"))
    brands = collections.defaultdict(set)
    for _, make, model, *_ in table["make_model"]:
        if make in makes:
            brands[model].add(makes[make])
    marques = collections.defaultdict(set)
    for wmi, make in table["wmi_make"]:
        if make in makes:
            marques[wmi].add(makes[make])
    schema = {int(r[0]) for r in table["vinschema"] if r[-1] in ("f", r"\N")}
    prefixes = {}
    for r in table["wmi"]:
        if (
            r[8][:10] > "2026-12-12"
            or "t" in r[-2:]
            or r[4] not in ("2", "3", "7")
            or not re.fullmatch("[A-HJ-NPR-Z0-9]{3}(?:[A-HJ-NPR-Z0-9]{3})?", r[1])
        ):
            continue
        if r[3] in makes:
            marques[r[0]].add(makes[r[3]])
        prefixes[r[0]] = (
            r[1],
            companies.get(r[2], ""),
            int(r[4]),
            "|".join(sorted(marques[r[0]])),
        )
    links = [
        (*prefixes[r[1]], int(r[2]), int(r[3]), 2027 if r[4] == r"\N" else int(r[4]))
        for r in table["wmi_vinschema"]
        if r[1] in prefixes and int(r[2]) in schema and r[3].isdigit()
    ]
    active = {r[4] for r in links}
    facts = []
    for key, pattern, kind, value, pid in table["pattern"]:
        if key not in active:
            continue
        brand = ""
        if kind == 28:
            if value not in models:
                continue
            brand = "|".join(sorted(brands[value]))
            value = models[value]
        facts.append((key, pattern, kind, value, brand, pid))
    db.executescript("""
        PRAGMA user_version=1;
        CREATE TABLE link(prefix TEXT, manufacturer TEXT, type INTEGER, makes TEXT, schema_id INTEGER, first INTEGER, last INTEGER);
        CREATE TABLE fact(schema_id INTEGER, mask TEXT, kind INTEGER, value TEXT, makes TEXT, rule INTEGER);
    """)
    db.executemany("INSERT INTO link VALUES(?,?,?,?,?,?,?)", sorted(set(links)))
    db.executemany("INSERT INTO fact VALUES(?,?,?,?,?,?)", sorted(facts))
    db.executescript(
        "CREATE INDEX prefix ON link(prefix); CREATE INDEX rules ON fact(schema_id);"
    )
    print(
        db.execute(
            "select count(distinct prefix), count(distinct schema_id) from link"
        ).fetchone()
    )
    print(
        db.execute(
            "select kind,count(*),count(distinct value) from fact group by kind"
        ).fetchall()
    )


def main(archive, target):
    if hashlib.sha256(archive.read_bytes()).hexdigest() != SHA256:
        raise ValueError("Нужен оригинальный ZIP vPIC Lite за декабрь 2026 г.")
    with target.open("xb"):
        pass
    with (
        zipfile.ZipFile(archive) as source,
        source.open("vPICList_lite_2026_12.sql") as stream,
        closing(sqlite3.connect(target)) as db,
    ):
        build(stream, db)
    print(hashlib.sha256(target.read_bytes()).hexdigest())


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv) > 2 else OUTPUT)
