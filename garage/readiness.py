"""SAE J1979, режим 01, PID 01 и 03. Битовые поля не являются числовыми рядами."""

from dataclasses import dataclass

from .obd import _require

COMMON = ("Пропуски воспламенения", "Топливная система", "Компоненты двигателя")
SPARK = (
    "Катализатор",
    "Подогрев катализатора",
    "Улавливание паров топлива",
    "Вторичный воздух",
    "Бензиновый сажевый фильтр",
    "Датчик кислорода",
    "Подогрев датчика кислорода",
    "Рециркуляция газов / фазы ГРМ",
)
DIESEL = (
    "Катализатор NMHC",
    "Оксиды азота / SCR",
    None,
    "Давление наддува",
    None,
    "Датчик выхлопных газов",
    "Сажевый фильтр",
    "Рециркуляция газов / фазы ГРМ",
)
DONE = "Завершён"
PENDING = "Не завершён"
UNSUPPORTED = "Не поддерживается"
UNKNOWN = "Не проверен"


@dataclass(frozen=True)
class Readiness:
    lamp: bool
    count: int
    ignition: str
    tests: tuple

    def __str__(self):
        return self.summary

    @property
    def progress(self):
        supported = [status for _, status in self.tests if status != UNSUPPORTED]
        if not supported:
            return "Нет заявленных самотестов"
        return f"Завершено {supported.count(DONE)} из {len(supported)}"

    @property
    def summary(self):
        state = "включена" if self.lamp else "выключена"
        return f"Лампа неисправности {state} · Кодов по счётчику {self.count} · {self.progress}"


def decode(value):
    """1 в признаке готовности означает, что соответствующий тест ещё НЕ завершён."""
    _require(type(value) is int and 0 <= value <= 0xFFFFFFFF)
    a, b, c, d = value.to_bytes(4, "big")
    diesel = bool(b & 8)
    tests = []
    for names, available, incomplete in (
        (COMMON, b, b >> 4),
        (DIESEL if diesel else SPARK, c, d),
    ):
        for i, name in enumerate(names):
            if name is None:
                continue
            mask = 1 << i
            state = (
                UNSUPPORTED
                if not available & mask
                else PENDING
                if incomplete & mask
                else DONE
            )
            tests.append((name, state))
    return Readiness(
        bool(a & 128),
        a & 127,
        "Воспламенение от сжатия" if diesel else "Искровое зажигание",
        tuple(tests),
    )


FUEL = {
    0: "Нет активного регулирования",
    1: "Без обратной связи · прогрев",
    2: "По датчику кислорода",
    4: "Без обратной связи · нагрузка или отсечка",
    8: "Без обратной связи · неисправность",
    16: "Обратная связь с неисправностью",
}


def fuel(value):
    _require(type(value) is int and 0 <= value <= 65535)
    first, second = divmod(value, 256)
    _require(first in FUEL and second in FUEL)
    return f"1 · {FUEL[first]}" + (
        f" / 2 · {FUEL[second]}" if second else " / 2 · нет сведений"
    )
