"""Русские описания общих кодов. Область применения и права см. SOURCES.md."""

import hashlib
import re
import sqlite3
from contextlib import closing
from dataclasses import asdict, dataclass
from functools import lru_cache
from itertools import chain, islice
from pathlib import Path

from .obd import CODES

MEANINGS = {
    "P0300": "Зарегистрированы пропуски воспламенения",
    **{f"P030{i}": f"Пропуски воспламенения в цилиндре {i}" for i in range(1, 5)},
    "P0133": "Медленный отклик датчика кислорода",
    "P0171": "Слишком бедная смесь в первом ряду цилиндров",
    "P0420": "Эффективность катализатора первого ряда ниже порога",
}
SOURCES = {
    **{f"P030{i}": "GM 19-NA-219 · с. 1" for i in range(5)},
    "P0133": "Ford OBDSM1201 · с. 42",
    "P0171": "Hyundai 16-FL-005 · с. 1",
    "P0420": "Hyundai 16-FL-005 · с. 1",
}

MESSAGES = {
    "P0301": (
        "Блок зарегистрировал пропуски воспламенения в первом цилиндре.",
        "Стоит проверить зажигание, подачу топлива и герметичность цилиндра. Один код не указывает, какую деталь менять.",
        "При каких оборотах и температуре возникала вибрация? Как проверить, что пропуски повторяются именно в первом цилиндре?",
    ),
    "P0133": (
        "Сигнал первого кислородного датчика в ряду 1 менялся медленнее ожидаемого.",
        "Стоит проверить проводку, состав смеси и герметичность выпуска.",
        "Как меняется сигнал при прогреве двигателя? Есть ли другие коды, связанные с составом смеси?",
    ),
}
for code, title in MEANINGS.items():
    MESSAGES.setdefault(
        code,
        (
            title + ".",
            "По одному коду нельзя выбрать деталь для замены. Сверьте условия регистрации и сопутствующие коды.",
            "При каких условиях блок снова регистрирует код? Как подтвердить причину на этом автомобиле?",
        ),
    )

ADVICE = {
    "P0301": "Гипотезы для проверки в сервисе — зажигание, подача топлива или компрессия в первом цилиндре.",
    "P0133": "Попросите проверить динамику сигнала датчика кислорода, его цепь и герметичность выпуска. Причина пока неизвестна.",
}

REFERENCE = Path(__file__).with_name("reference") / "garage-reference.sqlite3"
SHA256 = "0828b6017cdb2c49b20c229574526f3b7a79eea7dfad135377bc7bf355cd3b05"
CODE = re.compile(r"[PBCU][0-3][0-9A-F]{3}")
UNAVAILABLE = "Справочник недоступен. Остались восемь встроенных пояснений Garage Lab."
LIMIT = "Название не устанавливает причину поломки. Сверьте код, версию блока и условия регистрации в сервисе."
UNKNOWN = "Нет проверенной расшифровки"
SCOPE = "Общий код OBD-II"
RESERVED = "Резервное обозначение. Само по себе не указывает на неисправность."


@dataclass(frozen=True)
class Definition:
    code: str
    title: str
    source: str = ""
    revision: str = ""
    scope: str = SCOPE
    kind: str = "general"
    language: str = "ru"
    detail: str = ""
    checks: str = LIMIT
    question: str = (
        "Как уточнить значение для этого блока и проверить условия регистрации?"
    )
    advice: str = ""
    alternative: str = ""

    @property
    def reference(self):
        if not self.source:
            return ""
        return f"{self.scope} · {self.source} · {self.revision}"

    @property
    def summary(self):
        return " · ".join(filter(None, (self.title, self.reference)))

    def snapshot(self):
        # Только применённая справка. Запрошенные в поиске коды сюда не попадают.
        return asdict(self)


@dataclass(frozen=True)
class Profile:
    family: str
    controller: str
    software: str
    confirmed: bool = False


def code_token(text):
    return re.sub(r"(?<!\w)[Рр](?=[0-3][a-fA-F0-9]{3}(?!\w))", "P", text)


def normalize(text):
    return " ".join(code_token(text).casefold().replace("ё", "е").split())


def _builtin(code, alternate=""):
    detail, checks, question = MESSAGES[code]
    return Definition(
        code,
        MEANINGS[code],
        SOURCES[code],
        "Garage 3.0",
        detail=detail if code in ADVICE else "",
        checks=checks,
        question=question,
        advice=ADVICE.get(code, ""),
        alternative=alternate,
    )


@dataclass(frozen=True)
class Catalog:
    entries: dict
    index: tuple
    exact_titles: dict
    warning: str = ""

    def resolve(self, code, *, profile=None, rules=None):
        code = code_token(code.strip()).upper()
        # Марочные описания передаются только при доказанном совпадении всей версии.
        if (
            rules
            and isinstance(profile, Profile)
            and profile.confirmed is True
            and all((profile.family, profile.controller, profile.software))
        ):
            exact = rules.get((profile, code))
            if exact and exact.code == code and exact.kind == "manufacturer":
                return exact
        if code in self.entries:
            return self.entries[code]
        if code == "P0000":
            return Definition(
                code, RESERVED, kind="reserved", scope="Резерв", checks=RESERVED
            )
        return Definition(
            code,
            UNKNOWN,
            scope="Применимость неизвестна",
            kind="unknown",
            detail="Без подтверждённого описания блока и версии ПО фирменное значение неизвестно.",
            checks="Сохраните исходный код и уточните его по документации производителя.",
        )

    def search(self, text, limit=20, offset=0):
        needle = normalize(text)
        if not (1 <= limit <= 100 and offset >= 0):
            raise ValueError("Размер страницы от 1 до 100, смещение от нуля.")
        if not 2 <= len(needle) <= 150:
            return ()
        if CODE.fullmatch(needle.upper()):
            return () if offset else (self.resolve(needle),)
        exact = self.exact_titles.get(needle, {})
        matches = (
            entry
            for entry, line in self.index
            if entry.code not in exact and needle in line
        )
        return tuple(islice(chain(exact.values(), matches), offset, offset + limit))


def _catalog(entries, aliases, warning=""):
    index, exact = [], {}
    for code, entry in sorted(entries.items()):
        names = (entry.title, *aliases.get(code, ()))
        for title in names:
            exact.setdefault(normalize(title), {})[code] = entry
        index.append((entry, normalize(" ".join((code, entry.detail, *names)))))
    return Catalog(entries, tuple(index), exact, warning)


def _read(path, digest):
    # Ресурс поставки неизменяем. Не обращаться к журналам SQLite в каталоге данных.
    if (
        path.stat().st_size != 2420736
        or hashlib.sha256(path.read_bytes()).hexdigest() != digest
    ):
        raise ValueError("Изменена контрольная сумма")
    uri = path.absolute().as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True, timeout=0)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        if db.execute("PRAGMA user_version").fetchone() != (1,):
            raise ValueError("Другая схема")
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("Повреждение базы")
        if not db.execute(
            "SELECT body FROM notice WHERE name='parhipov/OBDScanner'"
        ).fetchone():
            raise ValueError("Нет уведомления об авторстве")
        entries, aliases = {}, {}
        for code, ru, en, repo, revision in db.execute(
            """SELECT d.code,d.title_ru,d.title_en,s.repository,s.revision
               FROM dtc AS d JOIN source AS s ON d.source_id=s.source_id ORDER BY d.code"""
        ):
            if (
                not CODE.fullmatch(code)
                or not ru.strip()
                or not en.strip()
                or not revision
            ):
                raise ValueError("Неполная запись")
            aliases[code] = (ru, en)
            source, rev = repo.split("/")[-1], revision[:10]
            if code in MEANINGS:
                entries[code] = _builtin(code, f"{source} · {rev} — {ru}")
            elif "reserved" in en.lower():
                entries[code] = Definition(
                    code,
                    RESERVED,
                    source,
                    rev,
                    "Резерв",
                    "reserved",
                    checks="Проверьте исходный ответ и описание протокола.",
                )
            else:
                entries[code] = Definition(code, ru, source, rev)
        if len(entries) != 9533 or not MEANINGS.keys() <= entries.keys():
            raise ValueError("Неполный комплект")
    return _catalog(entries, aliases)


@lru_cache(maxsize=3)
def _load(path, digest, stamp):
    try:
        if stamp is not None:
            return _read(path, digest)
    except (OSError, sqlite3.Error, ValueError, TypeError):
        pass
    return _catalog({code: _builtin(code) for code in MEANINGS}, {}, UNAVAILABLE)


def catalog():
    try:
        stat = REFERENCE.stat()
        stamp = stat.st_size, stat.st_mtime_ns, stat.st_ino
    except OSError:
        stamp = None
    return _load(REFERENCE, SHA256, stamp)


def saved_definitions(snapshot):
    """Отдельная часть локального журнала. Охват диктуют проверенные ответы."""
    if not snapshot:
        return {}
    book = catalog()
    return {
        addr: {
            q: {code: book.resolve(code).snapshot() for code in row["value"]}
            for q in CODES
            if (row := snapshot.results.get(q, {}).get(addr))
            and row["status"] == "ok"
            and row.get("value")
        }
        for addr in (p.address for p in snapshot.pages)
    }


def saved_text(saved, request, code):
    if not isinstance(saved, dict) or not isinstance(saved.get(request), dict):
        return ""
    fields = saved[request].get(code)
    if not isinstance(fields, dict) or fields.get("code") != code:
        return ""
    if not all(
        isinstance(v, str) and len(v) <= 512 and v.isprintable()
        for v in fields.values()
    ):
        return ""
    try:
        return Definition(**fields).summary
    except TypeError:
        return ""
