"""Вкладки одной проверки. Выбор адреса меняет только представление данных."""

from PySide6 import QtCore as C
from PySide6 import QtWidgets as W

from garage import PROFILES
from garage.obd import CODES, LIVE, REQUESTS
from garage.pids import PROTOCOLS
from garage.results import STATES

from .demo_data import PARAMETERS
from .design import column, row
from .diagnostic_widgets import freeze_table, issue_dialog, table
from .dialogs import fields_style, frame, notice, pairs, paragraph, select, separator
from .history_forms import actions_for_owner, memo
from .overview import Entry, Panel
from .overview_data import METRICS
from .widgets import Action, Button, Ink, box, mark, measure, text, tint, widget

TABS = (
    ("codes", "Ошибки", 81),
    ("values", "Параметры", 105),
    ("systems", "Системы и тесты", 141),
    ("log", "Журнал", 82),
)
TONES = ("amber", "mint", "sky", "violet", "hot", "mint", "amber", "sky")


class Parameter(Action):
    def __init__(self, win, block, index, chart):
        q = PARAMETERS[index]
        self.title, _, self.icon = METRICS[index]
        self.sub = f"PID {q[2:]} · {block.address}"
        self.value = (
            "Не заявлено" if block.get(q).status == "unsupported" else block.get(q).text
        )
        self.chart = chart
        self.tone = TONES[index] if block.get(q).status == "ok" else "sub"
        self.small = win.metrics.phone or len(self.value) > 15
        title = f"{self.title} · {self.sub} · {self.value}"
        super().__init__(
            "pid:" + q,
            title,
            lambda: chart and win.open_metric(index),
            82 if self.small else 59,
        )
        self.setToolTip(title)
        if not chart:
            self.setFocusPolicy(C.Qt.NoFocus)
            self.setCursor(C.Qt.ArrowCursor)
            self.setAttribute(C.Qt.WA_TransparentForMouseEvents)

    def draw(self, p, t, w, h):
        box(p, self.rect(), 12, t.soft, t.faint if self.underMouse() else t.stroke)
        color = getattr(t, self.tone)
        box(p, C.QRectF(14, 10, 39, 39), 11, tint(color, 0.10))
        mark(p, self.icon, color, 23, 29.5, 21)
        end = w - (39 if self.chart else 15)
        limit = end - 63 - (0 if self.small else measure(self.value, 13, True) + 8)
        text(p, 63, 20, self.title, t.text, 13, True, limit=limit)
        text(p, 63, 39, self.sub, t.sub, 12, limit=limit)
        text(
            p,
            63 if self.small else end,
            62 if self.small else 29.5,
            self.value,
            color,
            13,
            True,
            align="left" if self.small else "right",
            limit=end - 62,
        )
        if self.chart:
            mark(p, "right", t.text, w - 29, h / 2, 15)


def count_text(block):
    keys = [q for q in PARAMETERS if block.get(q).status == "ok"]
    if keys == ["010D"]:
        return "Только скорость"
    if len(keys) == 8:
        return "8 показателей"
    return f"Получено {len(keys)} из {sum(q in block.fields for q in PARAMETERS)}"


class Diagnosis(W.QWidget):
    def __init__(self, win):
        super().__init__()
        self.setObjectName("base")
        self.setAttribute(C.Qt.WA_StyledBackground)
        self.win, self.m, self.t = win, win.metrics, win.theme
        self.study, self.tab, address = win.diagnosis
        self.session_id = self.study.session
        self.result = self.study.result
        self.block = self.result.at(address)
        self.demo = self.study.origin == "demo"
        self.setStyleSheet(fields_style(self.t))
        m = self.m
        self.body = column(gap=m.gap)
        self.body.setContentsMargins(m.gutter, 20 if m.compact else 24, m.gutter, 38)
        self.setLayout(self.body)
        if win.details_only:
            self.body.addWidget(
                Button(
                    "backSimple",
                    "К простому результату",
                    "list",
                    lambda: win.show_details(False),
                    mode="link",
                )
            )
        self.header()
        if self.result.status != "ok" and self.study.origin != "journal":
            message = STATES[self.result.status]
            if self.result.failure:
                message = "Чтение прервано. " + STATES[self.result.failure]
            self.body.addWidget(
                notice(
                    self.t,
                    message + ". Выводы возможны только по полученным ответам.",
                    "hot",
                    "warn",
                    51,
                )
            )
        self.details = W.QWidget()
        self.body.addWidget(self.details)
        self.render_details()
        if self.demo:
            self.body.addLayout(
                row(
                    Button(
                        "toHome",
                        "К обзору",
                        "overview",
                        lambda: win.navigate("home"),
                        mode="link",
                    ),
                    Button(
                        "oldDiag",
                        "Учебная библиотека",
                        "folder",
                        lambda: win.library("diag"),
                        mode="link",
                    ),
                    None,
                )
            )
        self.body.addStretch()

    def render_details(self):
        layout = self.body
        self.body = column(gap=self.m.gap)
        self.details.setLayout(self.body)
        {
            "codes": self.codes,
            "values": self.values,
            "log": self.log,
            "systems": self.systems,
        }[self.tab]()
        self.body = layout

    def change(self, key, address=None):
        if address and key == self.tab and hasattr(self, "address"):
            self.block = self.result.at(address)
            self.win.diagnosis = (self.study, key, address)
            self.address.setCurrentIndex(self.address.findData(address))
            old, self.details = self.details, W.QWidget()
            self.render_details()
            self.body.replaceWidget(old, self.details)
            old.hide()
            old.setParent(None)
            old.deleteLater()
            self.address.setFocus()
            return
        self.win.diagnose(self.study, key, address or self.block.address)

    def header(self):
        m, win = self.m, self.win
        name = (
            win.demo.name
            if self.demo
            else self.study.owner
            or PROFILES.get(self.result.profile, "Без указания машины")
        )
        title = column(
            Ink("Диагностика", 27, 34, "text", True, -1.1),
            paragraph(name + " · " + self.study.caption, 13, height=21),
            gap=5,
        )
        if self.demo:
            buttons = row(
                Button(
                    "memo",
                    "Заметка",
                    "edit",
                    lambda: memo(win, win.lab.check(self.session_id), win.lab.cards),
                ),
                Button(
                    "report",
                    "Отчёт",
                    "file",
                    lambda: win.extra("reports", sid=self.session_id),
                    mode="prime",
                ),
            )
        else:
            title_back = {
                "journal": "Сверка и экспорт",
                "trip": "К поездке",
                "file": "К записи",
            }[self.study.origin]
            buttons = row(
                Button("return", title_back, "back", win.return_to_record, mode="plain")
            )
        self.body.addLayout(
            column(title, buttons) if m.inner < 650 else row(title, buttons)
        )
        tabs = W.QGridLayout()
        tabs.setSpacing(5)
        for i, (key, name, width) in enumerate(TABS):
            b = Button(
                "tab:" + key,
                name,
                "",
                lambda k=key: self.change(k),
                mode="plain" if self.tab == key else "ghost",
                width=width if m.inner >= 434 else None,
                height=37,
            )
            b.setCheckable(True)
            b.setChecked(self.tab == key)
            tabs.addWidget(b, *divmod(i, 4 if m.inner >= 434 else 2))
        box_tabs = frame(tabs, "tabs", 4)
        box_tabs.setStyleSheet(
            f"QFrame#tabs{{background:{self.t.field};border:1px solid {self.t.stroke};border-radius:12px;}}"
        )
        if m.inner >= 434:
            box_tabs.setFixedWidth(434)
        controls = row(box_tabs, None) if m.inner >= 660 else column(box_tabs)
        if self.tab == "codes":
            from .codebook import lookup_button

            controls.addWidget(lookup_button(win, self.result))
        if len(self.result.blocks) > 1 and self.tab in ("values", "log"):
            options = {b.address: "Ответ " + b.address for b in self.result.blocks}
            self.address = select(
                "address", options, self.block.address, "Адрес ответа"
            )
            self.address.setMinimumWidth(192)
            self.address.activated.connect(
                lambda _: self.change(self.tab, self.address.currentData())
            )
            controls.addWidget(self.address)
        self.body.addLayout(controls)
        from .review import toolbar

        self.body.addLayout(toolbar(win, self.session_id, self.study))
        from .log_preview import button, item_for

        self.body.addLayout(row(button(win, lambda: item_for(win, self.study)), None))
        if self.study.origin == "journal":
            from .adapter_card import shortcut

            self.body.addWidget(shortcut(win))
            self.summary()

    def summary(self):
        from garage.capabilities import metadata

        from .section import buttons

        win, sid, record = self.win, self.session_id, self.study.record
        data = metadata(record)
        state = self.result.status
        rows = self.result.blocks
        n = len(rows)
        count = (
            "Ответил 1 блок"
            if n == 1
            else f"Ответили {n} блока"
            if n < 5
            else f"Ответили {n} блоков"
        )
        from .log_preview import item_for
        from garage.conclusion import make

        conclusion = make(item_for(win, self.study))
        line = conclusion.title + ". " + count + " OBD-II."
        stored = [a.code for a in self.result.issues if a.request == "03"]
        if stored:
            line += (
                " Сохранён " + stored[0] + "."
                if len(stored) == 1
                else " Сохранённые коды · " + ", ".join(stored) + "."
            )
        for q in CODES:
            missing = [
                b.address for b in rows if b.get(q).status not in ("ok", "empty")
            ]
            if missing:
                line += (
                    " Не удалось прочитать "
                    + {
                        "03": "сохранённые коды",
                        "07": "ожидающие коды",
                        "0A": "постоянные коды",
                    }[q]
                    + " · "
                    + ", ".join(missing)
                    + "."
                )
        line += " ABS и подушки безопасности не проверялись."
        if self.result.issues:
            line += " Откройте код для подробностей."
        status = {"ok": "Проверка завершена", "partial": "Частичные данные"}.get(
            state, STATES.get(state, "Проверка прервана")
        )
        if state in ("ok", "partial"):
            status += " · Порт закрыт"
        if self.result.failure:
            status = (
                "Частичные данные · "
                + STATES[self.result.failure]
                + ". Дальнейший опрос остановлен."
            )
        self.body.addWidget(
            notice(
                self.t,
                status + "\n" + line,
                "amber" if state != "ok" else "sky",
                "info",
            )
        )
        method = record["method"] if "method" in record.keys() else "legacy"
        identity = data.get("identity") or "Нет сведений о распознавании."
        if method == "vin":
            action = (
                "Распознано по VIN"
                if identity == "Совпадение с карточкой."
                else "Связано с VIN по вашему выбору"
            )
            identity = f"Карточка № {record['vehicle_id']} · {action}."
        elif record["vehicle_id"] is not None or method == "legacy":
            identity = "Привязка выбрана вручную."
        else:
            identity = (
                "Автомобиль не определён. "
                + identity
                + (
                    " Проверка сохранена без привязки."
                    if state in ("ok", "partial")
                    else ""
                )
            )
        from garage.history import check_from_row
        from garage.passport import title

        from .passport import show

        check = check_from_row(record)
        name = title(data, dict(check.owner))
        self.body.addWidget(
            paragraph(
                identity
                + (
                    " " + name + " · на момент проверки."
                    if name
                    else " Модель и комплектация не подтверждены."
                )
            )
        )
        if check.warning:
            self.body.addWidget(notice(win.theme, check.warning, "amber", "info"))
        self.body.addLayout(
            buttons(
                win,
                Button(
                    "report",
                    "Отчёт",
                    "file",
                    lambda: win.extra("reports", sid=sid),
                    mode="prime",
                ),
                Button("passport", "Паспорт автомобиля", "car", lambda: show(win, sid)),
                Button(
                    "features", "Возможности", "sliders", lambda: win.navigate("tune")
                ),
                Button("repeat", "Повторить", "scan", win.open_usb),
                None,
                limit=655,
            )
        )
        self.body.addLayout(
            buttons(
                win,
                Button(
                    "assign",
                    "Привязка",
                    "link",
                    lambda: actions_for_owner(win, sid, "assign"),
                    mode="link",
                    height=32,
                ),
                Button(
                    "memo",
                    "Заметка",
                    "edit",
                    lambda: actions_for_owner(win, sid, "memo"),
                    mode="link",
                    height=26,
                ),
                Button(
                    "compare",
                    "Сравнить",
                    "compare",
                    lambda: actions_for_owner(win, sid, "compare", self.block.address),
                    mode="link",
                    height=26,
                ),
                None,
                limit=380,
            )
        )

    def panel(self, title, **kwargs):
        panel = Panel(self.m, title, **kwargs)
        self.body.addWidget(panel)
        return panel.body

    def codes(self):
        issues = self.result.issues
        count = len(issues)
        badge = (
            ("Частично", "hot")
            if self.result.status != "ok"
            else (
                ("Кодов нет", "mint")
                if self.result.clean
                else (
                    "1 код"
                    if count == 1
                    else f"{count} кода"
                    if count in (2, 3, 4)
                    else f"Кодов · {count}",
                    "amber",
                )
            )
        )
        body = self.panel(
            "Коды" if self.m.phone else "Коды неисправностей",
            name="firstPanel",
            badge=badge,
        )
        if not issues:
            body.addWidget(
                paragraph(
                    "В ответах трёх групп кодов нет. Остальные системы проверяются отдельно."
                    if self.result.clean
                    else "Данных недостаточно для вывода об отсутствии ошибок.",
                    14,
                    height=45,
                )
            )
        from garage.codes import catalog

        if catalog().warning:
            body.addWidget(paragraph(catalog().warning))
        used = set()
        for i, a in enumerate(issues):
            key = "issue:" + a.code
            if key in used:
                key += ":" + a.address + ":" + a.request
            used.add(key)
            body.addWidget(
                Entry(
                    self.m,
                    self.m.inner - 2 * (self.m.pad + 1),
                    key,
                    a.title,
                    a.status,
                    "",
                    "sky" if a.request == "07" else "amber",
                    lambda a=a: issue_dialog(self.win, self.study, a),
                    code=a.code,
                    top=17 if i else 7,
                    bottom=10 if i == count - 1 else 17,
                    divider=bool(i),
                )
            )
        body = self.panel(
            "Что проверено",
            link=("systems", "Все системы", "right", lambda: self.change("systems")),
        )
        blocks = self.result.blocks
        step = 2 if self.m.inner >= 660 else 1
        for start in range(0, len(blocks), step):
            group = blocks[start : start + step]
            headings = ("Запрос", *("Ответ " + b.address for b in group))
            rows = [("Параметры", *(count_text(b) for b in group))]
            for q, name in CODES.items():
                rows.append(
                    (
                        q + " · " + name.split()[0],
                        *(
                            "0 кодов"
                            if self.result.status != "ok" and b.get(q).status == "empty"
                            else b.get(q).text
                            for b in group
                        ),
                    )
                )
            rows.append(("Стоп-кадр № 0", *(b.cause.text for b in group)))
            if start:
                body.addSpacing(15)
            body.addLayout(
                table(self.t, headings, rows, (36, 30, 34), narrow=self.m.inner < 430)
            )
        body.addSpacing(15)
        body.addWidget(
            paragraph(
                "Адрес ответа не определяет назначение блока."
                if self.study.origin != "trip"
                else "В этой поездке указан учебный идентификатор. Физический адрес неизвестен."
            )
        )

    def values(self):
        b = self.block
        charts = self.demo and b is self.result.blocks[0]
        link = (
            ("graphs", "К графикам", "right", lambda: self.win.open_metric(0))
            if charts
            else None
        )
        body = self.panel(
            "Параметры" if self.m.phone else "Снимок параметров",
            name="firstPanel",
            link=link,
        )
        grid = W.QGridLayout()
        grid.setSpacing(16)
        grid.setContentsMargins(0, 0, 0, 0)
        for i, q in enumerate(PARAMETERS):
            if q in b.fields:
                grid.addWidget(
                    Parameter(self.win, b, i, charts and b.get(q).status == "ok"),
                    *divmod(i, 1 if self.m.inner < 780 else 2),
                )
        body.addLayout(grid)
        a = next((a for a in b.issues if a.freeze), None)
        link = (
            (
                "frameIssue",
                "Об ошибке",
                "right",
                lambda: issue_dialog(self.win, self.study, a),
            )
            if a
            else None
        )
        title = (
            "Стоп-кадр " + b.cause.text if b.cause.status == "ok" else "Стоп-кадр № 0"
        )
        body = self.panel(title, link=link)
        if b.cause.status == "ok":
            body.addLayout(freeze_table(self.t, b, self.m.inner < 535))
        else:
            body.addWidget(
                paragraph(b.cause.text + " · Ответ " + b.address, 14, height=26)
            )

        if self.demo:
            self.body.addLayout(
                row(
                    Button(
                        "compare",
                        "Сравнить проверки",
                        "compare",
                        lambda: self.win.compare(b.address),
                        mode="link",
                    ),
                    None,
                )
            )

    def systems(self):
        from .catalog import launch

        self.body.addWidget(launch(self.win))
        t, m = self.t, self.m
        message = "Адрес ответа не определяет назначение блока. "
        message += (
            "Самотесты смоделированы. Поддержку систем на конкретной машине нужно проверять отдельно."
            if self.demo
            else "Доступны только сведения из этой записи."
        )
        self.body.addWidget(
            notice(t, message, "sky", "flask" if self.demo else "info", 51)
        )
        left = Panel(m, "Блоки управления", name="firstPanel")
        right = Panel(m, "Готовность самотестов", name="secondColumn")
        side = m.inner >= 935
        width = round((m.inner - 16) * 156 / 256) if side else m.inner
        versions = {}
        if self.study.origin == "journal":
            from garage.capabilities import metadata
            from garage.passport import versions as known_versions

            versions = dict(known_versions(metadata(self.study.record), self.result))
        for i, b in enumerate(self.result.blocks):
            left.body.addWidget(
                Entry(
                    m,
                    width - 2 * left.pad,
                    "block:" + b.address,
                    ("Ответ " if self.study.origin != "trip" else "Метка ") + b.address,
                    count_text(b)
                    + (f" · ПО {versions[b.address]}" if b.address in versions else "")
                    + " · "
                    + (", ".join(a.code for a in b.issues) or "Посмотреть параметры"),
                    "chip",
                    "sky",
                    lambda b=b: self.change("values", b.address),
                    top=17 if i else 8,
                    bottom=17,
                    divider=bool(i),
                )
            )
        if self.demo:
            from .systems import systems

            systems(self.win, left, width)
        else:
            for name in (
                "Антиблокировочная система",
                "Подушки безопасности",
                "Кузовная электроника",
                "Усилитель руля",
            ):
                left.body.addWidget(separator())
                state = Ink("Не проверено", 12, 60, "sub", True, align="right")
                state.setFixedWidth(95)
                left.body.addLayout(row((paragraph(name, 14, "text", 60), 1), state))
            left.body.addWidget(separator())
            left.body.addSpacing(16)
            left.body.addWidget(
                paragraph(
                    "Показаны только ответы OBD-II. Назначение блоков нужно подтвердить.",
                    height=42,
                )
            )

        body = right.body
        if self.demo and self.result.status == "ok":
            done = 6 if self.win.demo.kind == "ok" else 5
            body.addLayout(
                row(
                    (paragraph("Завершено среди поддержанных", 13, height=21), 4),
                    (Ink(f"{done} из 6", 13, 21, bold=True, align="right"), 1),
                )
            )
            bar = W.QProgressBar()
            bar.setRange(0, 6)
            bar.setValue(done)
            bar.setTextVisible(False)
            bar.setFixedHeight(6)
            bar.setStyleSheet(
                f"QProgressBar{{background:{t.stroke};border-radius:3px;}}QProgressBar::chunk{{background:{t.mint};border-radius:3px;}}"
            )
            body.addSpacing(15)
            body.addWidget(bar)
            body.addSpacing(15)
            for i, name in enumerate(
                (
                    "Пропуски воспламенения",
                    "Топливная система",
                    "Компоненты двигателя",
                    "Катализатор",
                    "Датчик кислорода",
                    "Подогрев датчика",
                    "Улавливание паров",
                )
            ):
                if i:
                    body.addWidget(separator())
                value, tone = (
                    ("Не поддержан", "sub")
                    if i == 6
                    else ("Не завершён", "amber")
                    if i == 3 and done == 5
                    else ("Завершён", "mint")
                )
                body.addLayout(
                    row(
                        (paragraph(name, 13, height=41), 3),
                        (Ink(value, 13, 41, tone, True, align="right"), 2),
                        gap=4,
                    )
                )
        elif self.study.origin == "journal" and any(
            "0101" in b.fields for b in self.result.blocks
        ):
            from .telemetry import readiness_rows

            for b in self.result.blocks:
                check = b.get("0101")
                readiness_rows(
                    body,
                    t,
                    b.address,
                    check.value,
                    check.text
                    if check.status == "unsupported"
                    else "Не проверен · " + check.text,
                )
        else:
            body.addWidget(
                paragraph(
                    "В этой проверке нет сведений о поддержке и завершении самотестов.",
                    14,
                    height=65,
                )
            )
        body.addSpacing(16)
        body.addWidget(
            notice(
                t,
                "Готовность показывает, выполнил ли блок проверку. Она не доказывает исправность системы.",
                "sub",
                "info",
                86,
            )
        )
        if side:
            height = max(549, left.sizeHint().height(), right.sizeHint().height())
            for panel in (left, right):
                panel.body.addStretch()
                panel.setMinimumHeight(height)
            self.body.addLayout(
                row((widget(column(left), "firstColumn"), 156), (right, 100), gap=16)
            )
        else:
            self.body.addWidget(left)
            self.body.addWidget(right)

    def log(self):
        b = self.block
        body = self.panel("Журнал обмена", name="firstPanel")
        body.addSpacing(8)
        protocol = PROTOCOLS.get(self.result.protocol, "Учебная запись 0.1")
        source = "Симулятор" if self.result.source != "usb" else "Запись USB"
        line = column if self.m.inner < 800 else row
        body.addLayout(
            line(
                pairs(
                    [("Источник", source), ("Интерфейс", self.study.method)],
                    self.m.phone,
                ),
                pairs(
                    [("Протокол", protocol), ("Ответ", b.address)],
                    self.m.inner < 970 or len(protocol) > 38,
                ),
                gap=16,
            )
        )
        body.addSpacing(16)
        rows = []
        for q in ("0100", "0101", *REQUESTS):
            if q not in b.fields:
                continue
            field = b.get(q)
            if self.study.origin == "trip" and q not in (*LIVE, *CODES):
                continue
            answer = "\n".join(field.raw) or field.text
            if field.raw and field.status not in ("ok", "empty", "no_frame"):
                answer += " · " + field.text
            rows.append((q, answer))

        def copy_answers():
            lines = [source + " · " + protocol + " · " + b.address]
            lines.extend(q + " → " + reply for q, reply in rows)
            W.QApplication.clipboard().setText("\n".join(lines))
            self.win.notify("Скопированы ответы блока " + b.address)

        body.addWidget(
            Button("copyAnswers", "Копировать ответы", "clip", copy_answers, height=37)
        )
        body.addSpacing(10)
        body.addLayout(
            table(
                self.t,
                ("Запрос", "Ответ блока или состояние"),
                rows,
                (31, 69),
                technical=True,
                narrow=self.m.inner < 480,
            )
        )
        body.addSpacing(16)
        message = (
            "Дополнительные показатели и самотесты заданы в демо отдельно от ответов блока."
            if self.demo
            else "Показаны только данные выбранной записи."
        )
        body.addWidget(notice(self.t, message, "sub", "info", 69))
