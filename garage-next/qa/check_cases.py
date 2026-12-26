"""Проверка матрицы и полноты отчёта. Никаких обращений к Garage или устройствам."""

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
STAGES = tuple(f"3.{n}" for n in range(10))
TYPES = {"qt", "transport", "flow", "domain", "storage", "privacy"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    if path.stat().st_size > 1_000_000:
        raise ValueError("Слишком большой файл")
    doc = json.loads(path.read_text(encoding="utf-8-sig"))
    require(isinstance(doc, dict), "Ожидается объект JSON")
    return doc


def load_cases():
    doc = read(HERE / "CASES.json")
    require(doc.get("format") == "garage.next.cases.v1", "Неверная версия матрицы")
    items = doc.get("cases")
    require(isinstance(items, list) and len(items) == 41, "Ожидается 41 сценарий")
    for number, item in enumerate(items, 1):
        key = f"G{number:02d}"
        require(isinstance(item, dict) and item.get("id") == key, "Ожидается " + key)
        require(item.get("stage") in STAGES, "Неверный этап " + key)
        require(isinstance(item.get("kind"), str) and item["kind"] in TYPES, "Неверный тип " + key)
        for k in ("given", "expected"):
            require(isinstance(item.get(k), str) and item[k].strip(), f"Нет поля {k} у {key}")
    require(set(i["stage"] for i in items) == set(STAGES), "Отсутствует этап")
    require([i["id"] for i in items if i["stage"] == "3.0"] ==
            [f"G{i:02d}" for i in range(1, 25)], "Изменён состав 3.0")
    return items


def report(path, items):
    doc = read(path)
    require(doc.get("format") == "garage.next.results.v1", "Неверный формат отчёта")
    rows = doc.get("results")
    require(isinstance(rows, list), "Нет таблицы результатов")
    want = {x["id"] for x in items}
    seen = set()
    for r in rows:
        require(isinstance(r, dict), "Требуется объект результата")
        code = r.get("id")
        require(isinstance(code, str) and code in want and code not in seen,
                f"Лишний, повторный или неизвестный сценарий {code}")
        seen.add(code)
        require(r.get("status") in ("passed", "failed", "skipped"), "Нужен статус " + code)
        for k in ("test", "observed"):
            require(isinstance(r.get(k), str) and r[k].strip(), f"Не заполнено {k} у {code}")
    require(want == seen, "Пропущены " + ", ".join(sorted(want - seen)))
    stats = Counter(r["status"] for r in rows)
    print("По предоставленному отчёту", dict(stats))
    print("Содержимое доказательств и соответствие реализации проверяются отдельно.")
    return int(stats["passed"] != len(items))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=STAGES)
    parser.add_argument("--list", action="store_true", help="Вывести выбранные сценарии")
    parser.add_argument("--results", type=Path, help="Сверить состав подготовленного отчёта")
    args = parser.parse_args()
    items = [c for c in load_cases() if not args.stage or c["stage"] == args.stage]
    print(f"Матрица корректна. Выбрано сценариев — {len(items)}. Это не запуск тестов Garage.")
    if args.list:
        for c in items:
            print(f"{c['id']} · {c['stage']} · {c['kind']} · {c['given']}\n    {c['expected']}")
    return report(args.results, items) if args.results else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, RecursionError) as exc:
        sys.exit(f"Проверка не пройдена. {exc}")
