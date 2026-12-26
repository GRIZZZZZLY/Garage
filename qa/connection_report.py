"""Выпуск локальной галереи с численными результатами compare.py."""

import json
from PIL import Image
from qa.connection_views import OUT, SCENES
from qa.overview_report import gallery, read, PLAN


def main():
    report = read(OUT / "diff" / "summary.json")
    measurements = read(OUT / "qt" / "measurements.json")["measurements"]
    refs = read(OUT / "ref" / "measurements.json")["measurements"]
    result = {}
    for scene in SCENES:
        key = f"1366x768/{scene}"
        row = report[key]
        hint = "В Garage Lab сохранены утверждённые контурные машины. В эталоне исходные иллюстрации."
        if "modal" in refs[key]["elements"]:
            hint = "Окно Qt и его фон сняты раздельно и совмещены по координатам окна. Размытие подложки в Qt и браузере отличается."
            dialog = OUT / "qt" / f"{key}.dialog.png"
            assert dialog.is_file()
        if scene == "settings":
            hint = "Garage Lab хранит настройки на компьютере. Сеансы демо живут до закрытия окна. Доступны сведения о программе и лицензиях."
        for folder in ("ref", "qt"):
            assert (OUT / folder / f"{key}.png").is_file()
        assert measurements[key]["inner"] == refs[key]["inner"]
        result[key] = dict(row, folder="diff", reference="ref", hint=hint)
    links = {
        "entry.png": "Вход",
        "connected.png": "Сведения о связи",
        "reset.png": "Сброс демо",
        "day/settings.png": "Дневная",
        "night/settings.png": "Ночная трасса",
        "scale-125/1093x614/adapter.png": "125 %",
        "scale-150/911x512/adapter.png": "150 %",
        "qt/390x844/adapter.png": "Узкий экран",
        "qt/measurements.json": "Размеры Qt",
        "../index.html": "Обзор этапа 01",
    }
    for href in links:
        assert (OUT / href).is_file(), href
    colors = read(PLAN / "assets" / "tokens.json")["themes"]
    for theme, file in (("dark", "qt/1366x768"), ("day", "day"), ("night", "night")):
        with Image.open(OUT / file / "settings.png") as screen:
            for tone, point in {
                "bg": (240, 114),
                "rail": (5, 44),
                "card": (300, 215),
                "field": (401, 475),
            }.items():
                assert (
                    bytes(screen.getpixel(point)[:3]).hex() == colors[theme][tone][1:]
                ), (theme, tone)
    data = json.dumps(result, ensure_ascii=False, indent=2)
    (OUT / "overview.json").write_text(data, encoding="utf-8")
    (OUT / "index.html").write_text(
        gallery(
            data,
            stage="02",
            title="Подключение и настройки",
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
