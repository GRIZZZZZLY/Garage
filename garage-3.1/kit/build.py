"""Rebuild the reference catalog offline from three pinned Git checkouts.
Requires PyYAML for the two CC0 data files. Querying the shipped DB does not.
"""
from pathlib import Path
import argparse
import csv
import hashlib
import io
import json
import re
import sqlite3

HERE = Path(__file__).resolve().parent
SCANNER = "parhipov/OBDScanner"
VIN = "opencars/vin-decoder-api"
DEX = "foerbsnavi/OBDex"
DDL = """
PRAGMA user_version = 1;
PRAGMA foreign_keys = ON;
CREATE TABLE source (
  source_id TEXT PRIMARY KEY, repository TEXT NOT NULL, revision TEXT NOT NULL,
  path TEXT NOT NULL, sha256 TEXT NOT NULL, license_note TEXT NOT NULL
) WITHOUT ROWID;
CREATE TABLE dtc (
  code TEXT PRIMARY KEY, title_ru TEXT NOT NULL, title_en TEXT NOT NULL,
  source_id TEXT NOT NULL REFERENCES source
) WITHOUT ROWID;
CREATE TABLE wmi (
  prefix TEXT PRIMARY KEY, manufacturer_hint TEXT NOT NULL,
  source_id TEXT NOT NULL REFERENCES source
) WITHOUT ROWID;
CREATE TABLE vehicle_hint (
  id INTEGER PRIMARY KEY, make TEXT NOT NULL, model TEXT NOT NULL,
  generation TEXT NOT NULL, year_from INTEGER NOT NULL, year_to INTEGER NOT NULL,
  engine_codes TEXT NOT NULL, upstream_verified INTEGER NOT NULL CHECK(upstream_verified IN (0,1)),
  source_id TEXT NOT NULL REFERENCES source,
  UNIQUE (make, model, generation, year_from, year_to)
);
CREATE INDEX vehicle_model ON vehicle_hint(model COLLATE NOCASE);
CREATE TABLE pid_ref (
  mode TEXT NOT NULL, pid TEXT NOT NULL, title_en TEXT NOT NULL,
  unit TEXT, formula_text TEXT, source_id TEXT NOT NULL REFERENCES source,
  PRIMARY KEY(mode,pid)
) WITHOUT ROWID;
CREATE TABLE notice(name TEXT PRIMARY KEY, body TEXT NOT NULL) WITHOUT ROWID;
"""
EXPECTED = {"dtc": 9533, "vehicle_hint": 273, "wmi": 920, "pid_ref": 132}


def inputs(checkouts):
    entries = json.loads((HERE / "sources.lock.json").read_text(encoding="utf-8"))
    data = {}
    for entry in entries:
        repo, name = entry["repo"], entry["path"]
        if repo not in (SCANNER, VIN, DEX):
            raise ValueError("Unexpected repository")
        path = (checkouts / repo / name).resolve()
        if not path.is_relative_to((checkouts / repo).resolve()):
            raise ValueError("Invalid input path")
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != entry["sha256"]:
            raise ValueError(f"Different content or line endings: {repo}/{name}")
        data[repo, name] = (entry, raw.decode("utf-8"))
    return data


def populate(db, data):
    import yaml
    db.executescript(DDL)
    for (repo, name), (meta, body) in sorted(data.items()):
        if name in ("LICENSE", "LICENSE-DATA"):
            db.execute("INSERT INTO notice VALUES (?, ?)", (repo, body))
            continue
        if name.endswith("licenses/licenses.json"):
            continue
        source = repo + "/" + name
        label = "MIT"
        if repo == DEX:
            label = "CC0-1.0"
        if name.endswith("generic.json"):
            label = "OBDScanner RU MIT / OBDex EN CC0-1.0"
        db.execute("INSERT INTO source VALUES (?,?,?,?,?,?)",
                   (source, repo, meta["commit"], name, meta["sha256"], label))
        if repo == SCANNER and name == "core/data/dtc/generic.json":
            document = json.loads(body)
            if document["set"] != "generic":
                raise ValueError(name)
            for key, row in sorted(document["codes"].items()):
                if not re.fullmatch(r"[PBCU][0-3][0-9A-F]{3}", key) or not row["ru"].strip() or not row["en"].strip():
                    raise ValueError(key)
                db.execute("INSERT INTO dtc VALUES (?,?,?,?)", (key, row["ru"], row["en"], source))
        elif repo == SCANNER and re.fullmatch(r"core/data/cars/[a-z]+\.json", name):
            for m in json.loads(body)["models"]:
                # Store identity hints only. Never copy commands, probes, modules or features.
                codes = sorted({e["code"] for e in m.get("engines", []) if e.get("code")})
                db.execute("""INSERT INTO vehicle_hint(make, model, generation, year_from, year_to,
                              engine_codes, upstream_verified, source_id) VALUES (?,?,?,?,?,?,?,?)""",
                           (m["brand"], m["model"], m["gen"], *m["years"], ", ".join(codes),
                            int(m["verified"]), source))
        elif repo == VIN and name == "manufacturers.csv":
            for item in csv.DictReader(io.StringIO(body), delimiter=";"):
                prefix, manufacturer = item["wmi"], item["name"].strip()
                if re.fullmatch("[A-HJ-NPR-Z0-9]{3}", prefix) and manufacturer:
                    db.execute("INSERT INTO wmi VALUES (?,?,?)", (prefix, manufacturer, source))
        elif repo == DEX and name in ("data/pids/mode01.yaml", "data/pids/mode09.yaml"):
            for pid in yaml.safe_load(body):
                if pid["mode"] not in ("01", "09") or not re.fullmatch("[A-F0-9]{2}", pid["pid"]):
                    raise ValueError(name)
                # Documentation only. Never evaluate text or send anything to an adapter.
                db.execute("INSERT INTO pid_ref VALUES (?,?,?,?,?,?)", (
                    pid["mode"], pid["pid"], pid["name"]["en"], pid.get("unit"),
                    pid.get("formula"), source))
        else:
            raise ValueError(source)
    for table, count in EXPECTED.items():
        if db.execute("SELECT COUNT(*) FROM " + table).fetchone()[0] != count:
            raise ValueError("Unexpected number of rows in " + table)
    if db.execute("PRAGMA foreign_key_check").fetchall() or db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise ValueError("Invalid database")


def build(checkouts, output):
    data = inputs(checkouts)
    # Build and validate in memory. Exclusive creation protects existing files.
    db = sqlite3.connect(":memory:")
    try:
        with db:
            populate(db, data)
        payload = db.serialize()
    finally:
        db.close()
    with output.open("xb") as dest:
        dest.write(payload)
    print(output.name, hashlib.sha256(payload).hexdigest())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("checkouts", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    build(args.checkouts, args.output)
