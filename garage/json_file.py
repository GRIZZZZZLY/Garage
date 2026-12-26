"""Общие правила чтения локальных файлов Garage Lab."""

import json
import os
import re
from pathlib import Path, PureWindowsPath


def _unique_fields(pairs: list[tuple[str, object]]) -> dict:
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"повтор поля {key!r} в JSON")
        obj[key] = value
    return obj


def _invalid_constant(token: str) -> None:
    raise ValueError(f"недопустимое число {token} в JSON")


def _integer(token: str) -> int:
    try:
        return int(token)
    except ValueError:
        raise ValueError("слишком длинное целое число в JSON") from None


def check_local(path: Path) -> None:
    """Отсекаем сетевые пути и имена устройств Windows до обращения к файлу."""
    windows = PureWindowsPath(path)
    name = str(path).replace("\\", "/")
    if name.startswith("//") or re.match(r"^[A-Za-z][A-Za-z0-9+.-]+:", name):
        raise ValueError("Укажите локальный путь на этом компьютере.")
    # Дополняем проверку Windows для COM10 и выше. Те же имена отклоняем
    # при переносе примеров на другую ОС. Никаких попыток открыть устройство.
    if name.startswith("/dev/") or any(
        re.fullmatch(r"(?:COM|LPT)[0-9¹²³]+", part.split(".")[0].rstrip().upper())
        for part in windows.parts
    ):
        raise ValueError("Имя устройства недопустимо. Выберите локальный файл.")
    if os.name == "nt":
        reserved = (
            os.path.isreserved(path)
            if hasattr(os.path, "isreserved")
            else any(PureWindowsPath(part).is_reserved() for part in windows.parts)
        )
        if reserved:
            raise ValueError("Имя устройства недопустимо. Выберите локальный файл.")


def read_json(path: Path, *, max_bytes: int | None = None) -> dict:
    """Читает не более лимита плюс один байт для обнаружения превышения."""
    check_local(path)
    if not path.is_file():
        raise ValueError("укажите существующий локальный файл JSON")
    with path.open("rb") as stream:
        data = stream.read() if max_bytes is None else stream.read(max_bytes + 1)
    if max_bytes is not None and len(data) > max_bytes:
        raise ValueError(f"размер файла превышает {max_bytes} байт")
    try:
        doc = json.loads(
            data.decode("utf-8-sig"),
            object_pairs_hook=_unique_fields,
            parse_constant=_invalid_constant,
            parse_int=_integer,
        )
    except UnicodeDecodeError:
        raise ValueError("файл должен быть в кодировке UTF-8") from None
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"повреждён JSON, строка {exc.lineno}, столбец {exc.colno}"
        ) from None
    except RecursionError:
        raise ValueError("слишком много уровней вложенности в JSON") from None
    if not isinstance(doc, dict):
        raise ValueError("ожидался объект JSON")
    return doc
