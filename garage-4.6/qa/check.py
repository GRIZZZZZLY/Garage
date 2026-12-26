"""Validate the Garage 4.6 acceptance manifest and an optional result file.
No imports from Garage, no access to the clipboard, devices or network.
"""
import argparse
import json
from pathlib import Path
from collections import Counter

ROOT = Path(__file__).resolve().parent
AREAS = {'mode', 'flow', 'remove', 'copy', 'privacy', 'release'}
STATUSES = {'passed', 'failed', 'skipped'}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def object_pairs(pairs):
    out = {}
    for key, value in pairs:
        require(key not in out, "Повторяющееся поле JSON")
        out[key] = value
    return out


def load(path, key):
    require(path.stat().st_size <= 2_000_000, "Слишком большой отчёт")
    data = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=object_pairs)
    require(isinstance(data, dict) and data.get("format") == f"garage.4.6.{key}.v1",
            "Неверная версия документа")
    items = data.get(key)
    require(isinstance(items, list), "Нет списка " + key)
    rows = {}
    for row in items:
        require(isinstance(row, dict), "Неверный формат строки")
        code = row.get("id")
        require(isinstance(code, str) and code not in rows, "Неизвестный либо повторный ID")
        columns = ("given", "expected") if key == "cases" else ("test", "observed")
        for field in columns:
            require(isinstance(row.get(field), str) and row[field].strip(), code + " • нужно поле " + field)
        if key == "cases":
            require(row.get("area") in AREAS, code + " • неизвестный раздел")
        else:
            require(row.get("status") in STATUSES, code + " • неверный статус")
        rows[code] = row
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path)
    parser.add_argument("--list", action="store_true", dest="listing")
    args = parser.parse_args()
    cases = load(ROOT / "CASES.json", "cases")
    require(list(cases) == [f"V46-{n:02}" for n in range(1, 33)], "Нужны V46-01…V46-32")
    require({x["area"] for x in cases.values()} == AREAS, "Отсутствует область приёмки")
    print("Сценариев в матрице:", len(cases))
    if args.listing:
        for code, item in cases.items():
            print(code, item["given"], "\n   ", item["expected"])
    if not args.results:
        print("Проверен только комплект. Приложение не запускалось.")
        return 0
    rows = load(args.results, "results")
    require(set(rows) == set(cases), "Отличаются ID: " + ", ".join(sorted(set(rows) ^ set(cases))))
    stats = Counter(r["status"] for r in rows.values())
    print("Статусы в представленном отчёте:", dict(stats))
    print("Фактические тесты и доказательства проверяются отдельно.")
    return int(stats["passed"] != len(cases))


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, TypeError, RecursionError) as error:
        raise SystemExit("Ошибка проверки. " + str(error))
