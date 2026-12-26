"""Оконная точка входа для Garage Lab.exe. Произвольные параметры не передаются в Garage Lab."""

import sys
import sqlite3
from ctypes import windll
from multiprocessing import freeze_support


def error(text):
    windll.user32.MessageBoxW(None, text, "Garage Lab", 0x10)
    return 1


def main():
    freeze_support()
    windll.shell32.SetCurrentProcessExplicitAppUserModelID("GarageLab.Desktop")
    if sys.argv[1:] == ["--self-check"]:
        from windows.self_check import check

        return check()
    try:
        from garage.library import DEFAULT_DB
        from garage_qt.main import run

        return run(DEFAULT_DB, inspections=True)
    except (OSError, sqlite3.Error):
        return error(
            "Не удалось открыть файлы Garage Lab. Скопируйте Garage Lab.exe в локальную папку "
            "с правом записи. Если рядом есть папка data, сохраните её вместе с программой."
        )
    except ValueError as exc:
        return error(str(exc))
    except Exception:
        return error(
            "Не удалось запустить Garage Lab. Проверьте копию программы и доступ к папке data."
        )


if __name__ == "__main__":
    raise SystemExit(main())
