"""Запуск из папки Garage через python -m garage."""

import argparse
import sys
from contextlib import closing
from pathlib import Path

from . import PROFILES, __version__
from .config_display import render_diff, render_validation
from .config_source import compare_files, load_config
from .display import render
from .elm_display import render_session
from .source import check_time, load_recording
from .usb import BAUDS, UsbError, available_ports, check_adapter
from .virtual_elm import FAULTS, simulate

HELP = f"""Garage Lab {__version__} · учебные данные и возможности OBD-II

python -m garage --version
python -m garage app [--db ФАЙЛ.sqlite3] [--tk]
python -m garage check
python -m garage usb list
python -m garage usb check --port ПОРТ --baud СКОРОСТЬ --confirm
python -m garage usb supported --profile logan|kalina --port ПОРТ --baud СКОРОСТЬ
    --confirm --confirm-vehicle
python -m garage usb read --profile logan|kalina --port ПОРТ --baud СКОРОСТЬ
    --confirm --confirm-vehicle --confirm-read
python -m garage usb last --profile logan|kalina
python -m garage usb export --profile logan|kalina --output ПАПКА
python -m garage usb replay ЗАПИСЬ.json
python -m garage history list [--find ТЕКСТ] [--vehicle НОМЕР | --unbound]
python -m garage history view НОМЕР
python -m garage history compare ДО ПОСЛЕ --address АДРЕС
python -m garage history export НОМЕР --output ПАПКА
python -m garage history migrate
python -m garage history recover КОПИЯ.sqlite3 --output НОВЫЙ_ФАЙЛ.sqlite3
python -m garage report А.json Б.json --for owner|service --output ОТЧЁТ.html
    [--at-a СЕКУНДЫ] [--at-b СЕКУНДЫ] [--db ФАЙЛ.sqlite3]
python -m garage replay ФАЙЛ.json [--at СЕКУНДЫ]
python -m garage elm327 ФАЙЛ.json [--at СЕКУНДЫ] [--steps ЧИСЛО] [--trace]
    [--chunk-size БАЙТЫ] [--delay-ms МС] [--fault unable|no-prompt]
python -m garage config validate КОПИЯ.json
python -m garage config diff ИСХОДНАЯ.json НОВАЯ.json

check проверяет только Python, SQLite, Tk и учебные файлы.
usb list показывает локальные USB-порты без открытия. Для USB нужен pySerial 3.5.
usb check с --confirm открывает выбранный порт один раз, отправляет только ATI
и закрывает порт. Выберите скорость по инструкции адаптера из {", ".join(map(str, BAUDS))} бит/с.
Только usb supported и usb read передают запросы автомобилю. Проводите проверку
на стоящей машине с согласия владельца. --confirm-vehicle разрешает обращение
к машине. В usb read дополнительно подтвердите чтение показаний, трёх групп
кодов и стоп-кадра ключом --confirm-read. В usb supported доступен только список.
usb last, usb export и usb replay работают без подключения к автомобилю.
Для поездки укажите время от 0 до 600 секунд с шагом 10.
Без --at используется отметка selected_s из записи.
В отчёте А — первый сеанс, Б — второй. Вариант owner предназначен для владельца,
service — для сервиса. С --db берётся ближайшее напоминание выбранного профиля.
Виртуальный ELM327 работает в памяти. Один шаг соответствует 10 с поездки.
--trace показывает команды, части ответов и время ожидания.
--chunk-size задаёт размер части ответа, --delay-ms — задержку первого байта.
--fault имитирует отказ соединения (unable) или пропажу приглашения (no-prompt).
Для сравнения нужны две копии настроек одного автомобиля.
Проверка и сравнение ничего не применяют.

Примеры запуска
  python -m garage app
  python -m garage check
  python -m garage report examples/logan-pending.json examples/logan-stored.json --for owner --output owner.html
  python -m garage replay examples/logan-ok.json --at 300
  python -m garage elm327 examples/logan-ok.json --at 300 --trace
  python -m garage config validate config-examples/kalina-enabled.json
  python -m garage config diff config-examples/logan-initial.json config-examples/logan-enabled.json
"""


class Parser(argparse.ArgumentParser):
    def format_help(self) -> str:
        return HELP

    def error(self, message: str) -> None:
        self.exit(2, "Ошибка в аргументах команды.\n" + HELP)


def _parse_time(values: list[str] | None, flag: str = "--at") -> int | None:
    if values is None:
        return None
    if len(values) != 1:
        raise ValueError(f"укажите {flag} только один раз")
    text = values[0]
    if not text.isdecimal():
        raise ValueError(f"для {flag} нужно целое число от 0 до 600 с шагом 10")
    try:
        seconds = int(text)
    except ValueError:
        raise ValueError(f"слишком большое значение {flag}") from None
    check_time(seconds, flag)
    return seconds


def _arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = Parser(allow_abbrev=False)
    parser.add_argument(
        "--version", action="version", version=f"Garage Lab {__version__}"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    desktop = commands.add_parser("app", allow_abbrev=False)
    desktop.add_argument("--db", type=Path)
    desktop.add_argument("--tk", action="store_true")
    commands.add_parser("check", allow_abbrev=False)
    commands.add_parser("codes", allow_abbrev=False).add_argument("query")
    archive = commands.add_parser("history", allow_abbrev=False)
    history = archive.add_subparsers(dest="action", required=True)
    listing = history.add_parser("list", allow_abbrev=False)
    listing.add_argument("--find", default="")
    by = listing.add_mutually_exclusive_group()
    by.add_argument("--vehicle", type=int)
    by.add_argument("--unbound", action="store_true")
    history.add_parser("view", allow_abbrev=False).add_argument("number", type=int)
    compare = history.add_parser("compare", allow_abbrev=False)
    compare.add_argument("before", type=int)
    compare.add_argument("after", type=int)
    compare.add_argument("--address", required=True)
    history.add_parser("migrate", allow_abbrev=False)
    recovery = history.add_parser("recover", allow_abbrev=False)
    recovery.add_argument("backup", type=Path)
    recovery.add_argument("--output", type=Path, required=True)
    export = history.add_parser("export", allow_abbrev=False)
    export.add_argument("number", type=int)
    export.add_argument("--output", type=Path, required=True)
    usb = commands.add_parser("usb", allow_abbrev=False)
    usb_actions = usb.add_subparsers(dest="action", required=True)
    usb_actions.add_parser("list", allow_abbrev=False)
    usb_actions.add_parser("replay", allow_abbrev=False).add_argument("path", type=Path)
    for action in ("check", "supported", "read", "last", "export"):
        probe = usb_actions.add_parser(action, allow_abbrev=False)
        if action != "check":
            group = probe.add_mutually_exclusive_group(required=True)
            group.add_argument("--profile", choices=tuple(PROFILES), action="append")
            if action in ("supported", "read"):
                group.add_argument(
                    "--unbound", action="store_true", help="Без выбора машины, без VIN"
                )
        if action in ("check", "supported", "read"):
            probe.add_argument("--port", action="append", required=True)
            probe.add_argument(
                "--baud", action="append", choices=tuple(map(str, BAUDS)), required=True
            )
            probe.add_argument("--confirm", action="count", required=True)
        if action in ("supported", "read"):
            probe.add_argument("--confirm-vehicle", action="count", required=True)
        if action == "read":
            probe.add_argument("--confirm-read", action="count", required=True)
        if action == "export":
            probe.add_argument("--output", type=Path, action="append", required=True)
    report = commands.add_parser("report", allow_abbrev=False)
    report.add_argument("first", type=Path)
    report.add_argument("second", type=Path)
    report.add_argument(
        "--for", dest="audience", choices=("owner", "service"), required=True
    )
    report.add_argument("--output", type=Path, required=True)
    report.add_argument("--at-a", action="append")
    report.add_argument("--at-b", action="append")
    report.add_argument("--db", type=Path)
    replay = commands.add_parser("replay", allow_abbrev=False)
    replay.add_argument("path")
    replay.add_argument("--at", action="append")

    elm = commands.add_parser("elm327", allow_abbrev=False)
    elm.add_argument("path")
    elm.add_argument("--at", action="append")
    elm.add_argument("--steps", type=int, default=1)
    elm.add_argument("--trace", action="store_true")
    elm.add_argument("--chunk-size", type=int, default=8)
    elm.add_argument("--delay-ms", type=int, default=0)
    elm.add_argument("--fault", choices=FAULTS)

    config = commands.add_parser("config")
    actions = config.add_subparsers(dest="action", required=True)
    actions.add_parser("validate").add_argument("path")
    diff = actions.add_parser("diff")
    diff.add_argument("before")
    diff.add_argument("after")
    args = parser.parse_args(argv)
    if args.command == "usb":
        for key in (
            "profile",
            "port",
            "baud",
            "confirm",
            "confirm_vehicle",
            "confirm_read",
            "output",
        ):
            value = getattr(args, key, None)
            if (
                value is not None
                and (len(value) if isinstance(value, list) else value) != 1
            ):
                parser.error("Нужно по одному значению каждого параметра.")
    return args


def _report(args: argparse.Namespace) -> str:
    from .library import Library, read_trip
    from .report import AUDIENCES, compare_sessions, observe
    from .report_html import save_report

    a = observe(read_trip(args.first), _parse_time(args.at_a, "--at-a"))
    b = observe(read_trip(args.second), _parse_time(args.at_b, "--at-b"))
    reminders = None
    if args.db:
        with closing(Library(args.db, readonly=True)) as db:
            reminders = db.car(a.profile).reminders()
    report = compare_sessions(
        a, b, same_trip=args.first.samefile(args.second), reminders=reminders
    )
    save_report(report, args.audience, args.output)
    return f"Учебный отчёт сохранён · {AUDIENCES[args.audience]} · {args.output.name}"


def _history(args):
    from . import engine_log, history, log_schema
    from .usb_report import export_session

    if args.action == "migrate":
        path = engine_log.migrate()
        return (
            "Журнал уже обновлён."
            if path is None
            else f"Журнал обновлён. Проверенная копия — {path.name}"
        )
    if args.action == "recover":
        log_schema.recover(args.backup, args.output)
        return "Восстановленная копия проверена. Оригинал сохранён."
    if args.action == "list":
        records = history.catalog()[1]
        vehicle = (
            None
            if args.unbound
            else args.vehicle
            if args.vehicle is not None
            else "all"
        )
        return (
            "\n".join(
                f"№ {r.session_id} · {r.date} · {r.name} · карточка {r.vehicle_id or '—'} · {r.summary} · {', '.join(r.codes)}"
                for r in history.filtered(records, args.find, vehicle)
            )
            or "Записей не найдено."
        )
    if args.action == "compare":
        return history.comparison_text(
            history.check_from_row(engine_log.exact_session(args.before)),
            history.check_from_row(engine_log.exact_session(args.after)),
            args.address.upper(),
        )
    row = engine_log.exact_session(args.number)
    if args.action == "export":
        return export_session(row["profile"], args.output, args.number)
    return history.record_text(row)


def main(argv: list[str] | None = None) -> int:
    args = _arguments(argv)
    if args.command == "codes":
        from .codes import catalog

        book = catalog()
        print("Справка · без подключения к автомобилю")
        if book.warning:
            print(book.warning)
        found = book.search(args.query)
        for entry in found:
            print(entry.code, "·", entry.summary)
        if len(found) == 1:
            print(found[0].checks)
        elif not found:
            print("Совпадений нет. Введите код или не менее двух символов.")
        else:
            print("Показано до 20 совпадений.")
        return 0
    if args.command == "history":
        try:
            print(_history(args))
            return 0
        except (UsbError, ImportError) as exc:
            print(str(exc), file=sys.stderr)
            return 1
    if args.command == "check":
        from .preflight import check_computer

        ready, summary = check_computer()
        print(summary)
        return 0 if ready else 1

    if args.command == "usb":
        try:
            if args.action == "list":
                ports = available_ports()
                if not ports:
                    print(
                        "Подходящие USB-порты не найдены. Проверьте драйвер и кабель."
                    )
                for port in ports:
                    print(port.name)
            elif args.action == "last":
                from .engine_log import last_session

                print(last_session(args.profile[0]))
            elif args.action == "export":
                from .usb_report import export_last

                print(export_last(args.profile[0], args.output[0]))
            elif args.action == "replay":
                from .usb_report import replay

                print(replay(args.path))
            elif args.action in ("supported", "read"):
                from .engine import read_basic, read_supported

                read = read_basic if args.action == "read" else read_supported
                extra = (
                    {"basic_confirmed": args.confirm_read == 1}
                    if args.action == "read"
                    else {}
                )
                print(
                    read(
                        args.port[0],
                        int(args.baud[0]),
                        args.profile[0] if args.profile else None,
                        confirmed=args.confirm == 1,
                        vehicle_confirmed=args.confirm_vehicle == 1,
                        **extra,
                    )
                )
            elif args.action == "check":
                print(
                    check_adapter(
                        args.port[0], int(args.baud[0]), confirmed=args.confirm == 1
                    )
                )
        except UsbError as exc:
            print(f"USB ELM327 · {exc}", file=sys.stderr)
            return 1
        except KeyboardInterrupt:
            print("Проверка прервана.", file=sys.stderr)
            return 130
        return 0

    try:
        import sqlite3
    except ImportError:
        print("Для запуска установите Python с SQLite.", file=sys.stderr)
        return 1

    code = 0
    try:
        if args.command == "app":
            from .library import DEFAULT_DB

            try:
                from .desktop import run

                return run(args.db or DEFAULT_DB, classic=args.tk)
            except ImportError as exc:
                print(
                    "Для рабочего окна установите зависимости из requirements-qt.txt или используйте Python с Tkinter. Недоступен модуль",
                    exc.name,
                    file=sys.stderr,
                )
                return 1
        if args.command == "report":
            output = _report(args)
        elif args.command == "replay":
            seconds = _parse_time(args.at)
            output = render(load_recording(args.path), seconds)
        elif args.command == "elm327":
            recording = load_recording(args.path)
            session = simulate(
                recording,
                _parse_time(args.at),
                steps=args.steps,
                chunk_size=args.chunk_size,
                delay_ms=args.delay_ms,
                fault=args.fault,
            )
            output = render_session(session, trace=args.trace)
            if session.error is not None:
                code = 1
        elif args.action == "validate":
            output = render_validation(load_config(args.path))
        else:
            output = render_diff(compare_files(args.before, args.after))
    except sqlite3.Error:
        print(
            "Не удалось открыть базу Garage Lab. Проверьте путь, формат и доступ к файлу.",
            file=sys.stderr,
        )
        return 1
    except FileExistsError:
        print("Файл уже существует. Выберите другое имя.", file=sys.stderr)
        return 1
    except OSError:
        print(
            "Не удалось прочитать файл. Проверьте путь и права доступа.",
            file=sys.stderr,
        )
        return 1
    except ValueError as exc:
        print(f"Ошибка проверки — {exc}", file=sys.stderr)
        return 1
    print(output)
    return code


if __name__ == "__main__":
    # В Windows при перенаправлении вывода Python может выбрать кодировку cp1251.
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
