"""Запуск Garage Lab двойным щелчком. Аргументы запуска не передаются диагностике."""

import sys
from pathlib import Path


def show_error(message):
    if sys.platform == "win32":
        # Если Tk не установлен, это единственное окно, доступное без консоли.
        from ctypes import windll

        windll.user32.MessageBoxW(None, message, "Garage Lab", 0x10)
    else:
        from tkinter import messagebox

        messagebox.showerror("Garage Lab", message)


def main():
    if sys.version_info < (3, 11):
        show_error("Для Garage Lab нужен Python 3.11 или новее с SQLite.")
        return 1
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import sqlite3
        from garage.desktop import run
        from garage.library import DEFAULT_DB
    except ImportError:
        show_error(
            "Распакуйте архив Garage Lab целиком. Проверьте установку Python с SQLite."
        )
        return 1
    try:
        return run(DEFAULT_DB, inspections=True)
    except ImportError:
        show_error(
            "Не удалось загрузить PySide6 или PyQtGraph. Установите пакеты из requirements-qt.txt по инструкции в README."
        )
    except (OSError, sqlite3.Error):
        show_error(
            "Не удалось открыть файлы Garage Lab. Проверьте доступ к папке data и базе SQLite. Не удаляйте базу."
        )
    except ValueError as exc:
        show_error(str(exc))
    except Exception:
        show_error(
            "Не удалось открыть Garage Lab. Проверьте комплектность папки и установку Python."
        )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
