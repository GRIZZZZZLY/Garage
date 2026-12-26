"""Сопоставление диагностики с локальным эталоном. Изображения создаёт compare.py."""

import json
from PIL import Image
from qa.diagnosis_views import OUT, SCENES
from qa.overview_report import PLAN, gallery, read

NOTES = {
    "codes": "Ответы сгруппированы по адресам. Вместо ещё не реализованной заметки доступен возврат к обзору.",
    "values": "Список справа меняет адрес ответа. Данные и стоп-кадр относятся к выбранному адресу.",
    "systems": "Показаны фактические адреса из примера. Назначение блоков неизвестно. Самотесты в демо учебные.",
    "log": "Видны исходные строки с заголовками выбранного адреса. Команды, которых в записи нет, не добавлены.",
    "freeze": "Стоп-кадр у P0301. Доступны переходы к результатам и журналу блока. Фон под окном Qt размыт иначе.",
    "pending": "Код P0133 без собственного кадра. Подложка и текст пояснений отличаются от прототипа.",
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
        "qt/1366x768/second.png": "Ответ 7E9",
        "qt/1366x768/partial.png": "Обрыв",
        "qt/1366x768/kalina.png": "Kalina",
        "day/values.png": "Дневная",
        "night/codes.png": "Ночная трасса",
        "scale-125/1093x614/values.png": "125 %",
        "scale-150/911x512/codes.png": "150 %",
        "qt/390x844/values.png": "Узкий экран",
        "qt/measurements.json": "Размеры Qt",
        "diff/summary.json": "Сравнение",
    }
    for href in links:
        assert (OUT / href).is_file(), href
    colors = read(PLAN / "assets" / "tokens.json")["themes"]
    for theme, file in (("dark", "qt/1366x768"), ("day", "day"), ("night", "night")):
        with Image.open(OUT / file / "values.png") as screen:
            for tone, point in {
                "bg": (240, 114),
                "rail": (5, 44),
                "card": (300, 355),
                "soft": (480, 307),
            }.items():
                assert (
                    bytes(screen.getpixel(point)[:3]).hex() == colors[theme][tone][1:]
                ), (theme, tone)
    data = json.dumps(result, ensure_ascii=False, indent=2)
    (OUT / "overview.json").write_text(data, encoding="utf-8")
    (OUT / "index.html").write_text(
        gallery(
            data,
            stage="03",
            title="Диагностика по адресу блока",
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
