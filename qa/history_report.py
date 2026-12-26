"""Сопоставление истории с локальным эталоном. Изображения создаёт compare.py."""

import json
from PIL import Image
from qa.history_views import OUT, SCENES
from qa.overview_report import PLAN, gallery, read

NOTES = {
    "history": "Даты, пробег и группы кодов показаны для конкретных проверок. В демо доступны сценарии. Работа с файлами сохранена в обычном режиме.",
    "compare": "Все значения из ответов выбранного блока. Выбор более ранней записи пересчитывает сравнение.",
    "note": "Заметка относится только к одной проверке, до 800 знаков.",
    "assign": "Привязка одной проверки не влияет на следующие. Можно добавить карточку или снять привязку.",
    "profile": "Изменение пробега в карточке не меняет снимки.",
    "unknown": "Учебная имитация нового VIN. Сведения остаются в памяти окна. Размытие подложки в Qt отличается от браузера.",
}


def main():
    report = read(OUT / "diff" / "summary.json")
    result = {}
    for scene in SCENES:
        key = f"1366x768/{scene}"
        row = report[key]
        for folder in ("ref", "qt"):
            assert (OUT / folder / f"{key}.png").is_file()
        result[key] = dict(row, folder="diff", reference="ref", hint=NOTES[scene])
    links = {
        "qt/1366x768/filtered.png": "Фильтр",
        "qt/1366x768/partial.png": "Неполное чтение",
        "qt/1366x768/empty.png": "Пустой поиск",
        "day/history.png": "Дневная",
        "night/compare.png": "Ночная трасса",
        "scale-125/1093x614/history.png": "125 %",
        "scale-150/911x512/profile.png": "150 %",
        "qt/390x844/history.png": "Узкий экран",
        "qt/measurements.json": "Размеры Qt",
        "diff/summary.json": "Сравнение",
    }
    for href in links:
        assert (OUT / href).is_file(), href
    colors = read(PLAN / "assets" / "tokens.json")["themes"]
    for theme, file in (("dark", "qt/1366x768"), ("day", "day"), ("night", "night")):
        with Image.open(OUT / file / "history.png") as screen:
            for tone, point in {
                "bg": (240, 114),
                "rail": (5, 44),
                "card": (300, 215),
                "field": (704, 240),
            }.items():
                assert (
                    bytes(screen.getpixel(point)[:3]).hex() == colors[theme][tone][1:]
                ), (theme, tone)
    data = json.dumps(result, ensure_ascii=False, indent=2)
    (OUT / "overview.json").write_text(data, encoding="utf-8")
    (OUT / "index.html").write_text(
        gallery(
            data,
            stage="04",
            title="История, карточки и сравнение",
            scenes=SCENES,
            links=links,
        ),
        encoding="utf-8",
    )
    print(
        len(result),
        "пар, 12 цветовых проб,",
        sum(bool(v["issues"]) for v in result.values()),
        "сцен вне допуска",
    )


if __name__ == "__main__":
    main()
