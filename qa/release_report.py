"""Галерея полного прогона. Никогда не изменяет измерения или эталоны комплекта."""

import json
from html import escape
from pathlib import Path
from qa.overview_report import gallery

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "tmp" / "garage-ui" / "13"
SCENES = dict(
    home="Обзор Logan",
    unplugged="Без подключения",
    scenarios="Сценарии",
    adapter="Подключение USB",
    bluetooth="Bluetooth Classic",
    ble="Bluetooth LE",
    consent="Согласие",
    kalina="Kalina",
    repaired="После ремонта",
    unknown="Новая машина",
    **{
        "no-vin": "Без VIN",
        "no-ecu": "Нет ответа ЭБУ",
        "no-adapter": "Нет адаптера",
        "new-job": "Новая работа",
    },
    assign="Привязка",
    conflict="Разные VIN",
    partial="Обрыв",
    codes="Коды",
    freeze="Стоп-кадр",
    pending="Ожидающий код",
    values="Показания",
    systems="Системы",
    extended="Расширенная проверка",
    log="Журнал обмена",
    monitor="Мониторинг",
    overlay="Две шкалы",
    gap="Разрыв на графике",
    mark="Событие",
    history="История",
    compare="Сравнение",
    note="Заметка",
    profile="Автомобиль",
    service="Обслуживание",
    owner="Владелец",
    workshop="Сервис",
    config="Конфигурация",
    cluster="Панель",
    preview="Подтверждение",
    backups="Копии",
    versions="Журнал настроек",
    firmware="Сведения о ПО",
    assistant="Помощник",
    answer="Ответ",
    settings="Настройки",
    help="Справка",
    alerts="Уведомления",
    day="Светлая тема",
    night="Ночная тема",
)


def hint(key):
    if key in ("owner", "workshop"):
        return "Высота HTML зависит от состава ответов по адресам и переноса в Qt. Дальше сверить интервалы абзацев и таблиц без обрезки текста."
    if key in ("config", "cluster", "preview", "backups", "versions"):
        return "Длина списка и карточки действующих значений меняется с черновиком. Дальше сверить интервалы между строками и высоту колонок."
    if key in ("service", "new-job"):
        return "Форма Qt содержит явный формат даты и подсказку о пробеге. Дальше уточнить высоту полей и отступ до кнопки сохранения."
    if key in ("overlay", "monitor", "gap", "mark"):
        return "Встроенные шкалы PyQtGraph и подписи осей. Проверить перенос строки статистики и поля графика."
    if key == "unplugged":
        return "У прототипа есть вымышленная запись, при первом запуске Garage история пуста."
    return "Проверка расположения основных элементов. Эталон сохраняет исходный рисунок, в приложении утверждённый контур. При расхождении сверить перенос текста и отступы."


def main():
    data = json.loads((OUT / "diff" / "summary.json").read_text(encoding="utf-8"))
    assert set(data) == {"1366x768/" + key for key in SCENES} and len(data) == 48
    grids = {
        "100 %": "qt/1366x768/",
        "125 %": "scale-125/1093x614/",
        "150 %": "scale-150/911x512/",
    }
    links = []
    for name, row in data.items():
        key = name.split("/")[1]
        row.update(folder="diff", reference="ref", hint=hint(key))
        paths = {s: path + key + ".png" for s, path in grids.items()}
        for p in (
            f"diff/{name}.pair.png",
            f"diff/{name}.diff.png",
            f"ref/{name}.png",
            *paths.values(),
        ):
            assert (OUT / p).is_file()
        files = " · ".join(f'<a href="{p}">{s}</a>' for s, p in paths.items())
        issues = escape(" · ".join(row["issues"]))
        links.append(
            f'<tr><td><a href="diff/{name}.pair.png">{SCENES[key]}</a></td><td>{files}</td><td>{issues + "<br>" + hint(key) if issues else "В допуске"}</td></tr>'
        )
    failures = sum(bool(row["issues"]) for row in data.values())
    (OUT / "sizes.html").write_text(
        '<!doctype html><meta charset="utf-8"><title>Масштабы Garage</title><style>body{font:15px/1.5 Segoe UI;background:#12161a;color:#ecf0f3;margin:32px}a{color:#ffc453}td{padding:9px 18px;border-bottom:1px solid #334}td:nth-child(2){white-space:nowrap}</style><a href="index.html">К сравнению</a><h1>Garage · 48 состояний</h1><p>Положение элементов проверяется при 100 %. За пределами допуска в '
        + str(failures)
        + " состояниях. Отклонения указаны в пикселях относительно прототипа.</p><table>"
        + "".join(links)
        + "</table>",
        encoding="utf-8",
    )
    (OUT / "overview.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    page = gallery(
        json.dumps(data, ensure_ascii=False),
        stage="13",
        title="Garage · 48 состояний",
        scenes=SCENES,
        links={"sizes.html": "Масштабы и расхождения", "tests.txt": "Проверки"},
    )
    (OUT / "index.html").write_text(page, encoding="utf-8")
    print(
        f"Геометрия в допуске — {48 - failures} из 48. Вне допуска — {failures}. Проверены пути к 144 снимкам Qt, 48 эталонам, 48 парам и 48 картам различий."
    )


if __name__ == "__main__":
    main()
