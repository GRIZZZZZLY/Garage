"""Виртуальные блоки привязаны к сеансу. Для журнала показываем только доказанное."""

import json
from .section import session_title, page, panel, save_file
from .widgets import Button
from .dialogs import paragraph, select
from .diagnostic_widgets import table
from .overview import Entry

UNITS = {
    "ECM": "Двигатель",
    "ABS": "Антиблокировочная система",
    "SRS": "Подушки безопасности",
    "BCM": "Кузовная электроника",
    "EPS": "Усилитель руля",
}


def units(win, item):
    demo = item.origin == "demo"
    extended = demo and item.session_id in win.lab.extended
    rows = {}
    for i, (code, name) in enumerate(UNITS.items()):
        status = "Не проверено"
        data = {}
        if demo and code == "ECM":
            status = (
                "Частично"
                if item.status != "ok"
                else "Кодов нет"
                if item.result.clean
                else "Коды · " + ", ".join(item.codes)
            )
        elif extended:
            status = {
                "ABS": "Кодов нет",
                "SRS": "Нет ответа",
                "BCM": "Частично",
                "EPS": "Не поддержан",
            }[code]
        if demo and status not in ("Не проверено", "Нет ответа", "Не поддержан"):
            family = "K" if item.protocol == "5" else "L"
            data = dict(
                identifier=f"DEMO-{family}-{code}",
                hardware=f"{family}.{i + 1}",
                software="" if code == "BCM" else f"1.{i + 2}.0",
            )
        rows[code] = dict(title=name, status=status, **data)
    if not demo and item.result:
        from garage.review import private

        for b in item.result.blocks:
            version = private(dict(item.versions).get(b.address, ""))
            rows[b.address] = dict(
                title="Ответ " + b.address,
                status="Блок ответил",
                identifier=b.address,
                hardware="",
                software=version,
            )
    return rows


def extend(win):
    def done():
        win.lab.extended.add(win.demo.session)
        win.active.change("systems")

    win.show_sheet(
        "Расширенная учебная проверка",
        "Только модель ABS, SRS, BCM и EPS. Устройства и порты не используются.",
        ("doExtended", "Проверить в демо", done),
    )


def systems(win, left, width):
    item = win.lab.check(win.demo.session)
    for i, (key, data) in enumerate(units(win, item).items()):

        def show(key=key, data=data):
            win.show_sheet(
                "Учебный блок · " + key,
                data["title"]
                + " · "
                + data["status"]
                + "\nСтатус относится к учебной проверке. Отсутствие ответа не подтверждает исправность.",
                ("fw", "Сведения о ПО", lambda: win.extra("fw", sid=item.session_id)),
            )

        left.body.addWidget(
            Entry(
                win.metrics,
                width - 2 * left.pad,
                "unit:" + key,
                key + " · " + data["title"],
                data["status"],
                "chip",
                "sky",
                show,
                divider=bool(i),
                top=4,
                bottom=4,
            )
        )
    left.body.addWidget(
        Button("extended", "Расширенная проверка", "scan", lambda: extend(win))
    )


def firmware(win, records, sid):
    choices = {r.session_id: r for r in records if r.result}
    if not choices or (sid is not None and sid not in choices):
        from .workspace import empty

        return empty(win, "fw")
    item = choices.get(sid) or next(iter(choices.values()))
    data = units(win, item)

    def export():
        doc = dict(
            format="garage.versions.v1",
            source="fixture" if demo else item.origin,
            units={
                key: {
                    k: v
                    for k, v in row.items()
                    if k in ("identifier", "hardware", "software")
                }
                for key, row in data.items()
                if row.get("identifier")
            },
        )
        save_file(
            win,
            "versions.json",
            lambda p: p.write_text(
                json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8"
            ),
        )

    demo = item.origin == "demo"
    root = page(
        win,
        "Блоки и версии ПО",
        "Демо · вымышленные значения" if demo else "Только сведения о версиях",
        Button("fwfile", "Сохранить JSON", "save", export),
    )
    choice = select(
        "fwSelect",
        {s: session_title(r) for s, r in choices.items()},
        item.session_id,
        "Проверка",
    )
    choice.currentIndexChanged.connect(
        lambda: win.extra("fw", sid=choice.currentData())
    )
    choice.setFixedHeight(51)
    from .design import column

    selector = column(choice)
    selector.setContentsMargins(0, 4, 0, 4)
    root.body.addLayout(selector)
    from .catalog import launch, owner_info

    root.body.addWidget(launch(win))
    if not demo:
        owner_info(win, root, item, records)
        root.body.addWidget(
            paragraph("Образы не загружаются. Настройки и ПО автомобиля не меняются.")
        )
        root.body.addStretch()
        return root
    body = panel(
        win,
        root,
        "Идентификаторы блоков",
        True,
    )
    body.setSpacing(0)
    for code, fields in data.items():
        if not fields.get("identifier"):
            continue

        def detail(code=code, fields=fields):
            win.show_sheet(
                code + " · " + fields["title"],
                ("Вымышленные значения · " if demo else "Адрес ответа · ")
                + fields["identifier"]
                + "\nАппаратная ревизия · "
                + (fields["hardware"] or "неизвестна")
                + "\nВерсия ПО · "
                + (fields["software"] or "не получена"),
            )

        body.addWidget(
            Entry(
                win.metrics,
                win.metrics.inner - 52,
                "version:" + code,
                fields["title"],
                code
                + " · "
                + fields["identifier"]
                + " · ПО "
                + (fields["software"] or "не получено"),
                "chip",
                "amber",
                detail,
                top=9,
                bottom=9,
            )
        )
    from .reports import pair

    prior, _ = pair(win, item, records)
    body = panel(win, root, "Сравнение версий ПО")
    body.addWidget(
        paragraph(
            f"Текущая проверка · {item.display_date}\nСравнение с {prior.display_date}"
            if prior
            else "Нет предыдущей сопоставимой проверки."
        )
    )
    old = units(win, prior) if prior else {}
    rows = []
    for key, v in data.items():
        sw = v.get("software")
        prev = old.get(key, {}).get("software")
        state = (
            ("Совпадает" if prev == sw else "Отличается")
            if sw and prev
            else {
                "Не проверено": "Не запрашивали" if demo else "Нет сведений",
                "Нет ответа": "Нет ответа",
                "Не поддержан": "Не поддерживается",
            }.get(v["status"], "Версия не прочитана")
            if not sw
            else "Нет ранней проверки"
            if not prior
            else "Нет прежней версии"
        )
        rows.append(
            (
                key,
                v["status"],
                v.get("identifier", "—"),
                v.get("hardware", "—"),
                prev or "—",
                sw or "—",
                state,
            )
        )
    body.addLayout(
        table(
            win.theme,
            (
                "Блок",
                "Статус",
                "Идентификатор",
                "Ревизия",
                "Прежнее ПО",
                "Текущее ПО",
                "Сравнение",
            ),
            rows,
            (9, 17, 18, 11, 12, 13, 20),
            narrow=win.metrics.inner < 810,
        )
    )
    body = panel(win, root, "Границы проверки")
    body.addWidget(
        paragraph("Образы не загружаются. Настройки и ПО автомобиля не меняются.")
    )
    root.body.addStretch()
    return root
