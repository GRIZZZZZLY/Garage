"""Локальный поиск в справочнике. Только стандартная библиотека Python."""
import argparse
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path

CATALOG = Path(__file__).with_name("garage-reference.sqlite3")


@contextmanager
def open_catalog(path=CATALOG):
    con = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    try:
        con.execute("PRAGMA query_only=ON")
        con.execute("PRAGMA trusted_schema=OFF")
        if con.execute("PRAGMA user_version").fetchone()[0] != 1:
            raise ValueError("Неизвестная версия справочника")
        con.row_factory = sqlite3.Row
        yield con
    finally:
        con.close()


def dtc(db, code):
    code = code.strip().upper()
    if not re.fullmatch(r"[PBCU][0-3][0-9A-F]{3}", code):
        raise ValueError("Ожидается код вида P0301")
    return db.execute("SELECT * FROM dtc WHERE code=?", (code,)).fetchone()


def search(db, text, limit=20):
    """Поиск по локальным названиям с поддержкой кириллицы. Список для справки."""
    needle = text.strip().casefold().replace("ё", "е")
    if len(needle) < 2 or not (1 <= limit <= 100):
        raise ValueError("Введите от двух символов. Лимит выдачи от 1 до 100.")
    result = []
    for row in db.execute("SELECT code, title_ru, title_en FROM dtc ORDER BY code"):
        line = " ".join(row).casefold().replace("ё", "е")
        if needle in line:
            result.append(row)
            if len(result) == limit:
                break
    return result


def manufacturer(db, prefix):
    prefix = prefix.strip().upper()
    if not re.fullmatch(r"[A-HJ-NPR-Z0-9]{3}", prefix):
        raise ValueError("Введите только три символа WMI. Полный VIN не нужен.")
    return db.execute("SELECT * FROM wmi WHERE prefix=?", (prefix,)).fetchone()


def vehicles(db, model):
    alias = {"калина": "kalina", "логан": "logan"}
    name = model.strip().casefold()
    return db.execute("""SELECT * FROM vehicle_hint WHERE model=? COLLATE NOCASE
                         ORDER BY make, year_from, generation""", (alias.get(name, name),)).fetchall()


def parameter(db, mode, pid):
    return db.execute("SELECT * FROM pid_ref WHERE mode=? AND pid=?",
                      (mode.strip(), pid.strip().upper())).fetchone()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    subs = cli.add_subparsers(dest="action", required=True)
    for action in ("code", "model", "wmi", "find"):
        subs.add_parser(action).add_argument("key")
    pid = subs.add_parser("pid")
    pid.add_argument("mode", choices=["01", "09"])
    pid.add_argument("pid")
    args = cli.parse_args()
    with open_catalog() as db:
        try:
            if args.action == "code":
                r = dtc(db, args.key)
                if r:
                    print(r["code"], "·", r["title_ru"])
                    print("Общий справочник OBDScanner / OBDex. Причина требует проверки.")
                else:
                    print("Общей расшифровки нет. Сохраните исходный код и данные блока.")
            elif args.action == "find":
                found = search(db, args.key)
                for r in found:
                    print(r["code"], "·", r["title_ru"])
                print("До 20 совпадений. Результаты поиска по справочнику." if found else "Совпадений нет")
            elif args.action == "model":
                matches = vehicles(db, args.key)
                for r in matches:
                    print(r["make"], r["model"], r["generation"], f'· {r["year_from"]}–{r["year_to"]}',
                          "·", r["engine_codes"] or "двигатель не указан")
                print("Только варианты из каталога. Блоки и функции не проверялись."
                      if matches else "Совпадений нет. Доступна проверка стандартного OBD при наличии связи.")
            elif args.action == "wmi":
                r = manufacturer(db, args.key)
                print("Возможный изготовитель · " + r["manufacturer_hint"] if r else "WMI не найден")
            else:
                r = parameter(db, args.mode, args.pid)
                if r:
                    print(r["title_en"], "·", r["unit"] or "—", "·", r["formula_text"] or "—")
                    print("Справка OBDex. Поддержка автомобилем не проверялась.")
                else:
                    print("Параметр отсутствует в справочнике")
        except ValueError as exc:
            cli.error(str(exc))


if __name__ == "__main__":
    main()
