"""Обзор. Геометрия формируется компоновщиками Qt, рисунки остаются отдельными слоями."""

from datetime import date
from functools import lru_cache
from pathlib import Path
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from .widgets import Action, Button, Ink, box, lines, mark, measure, text, tint, widget
from .design import column, row, TOKENS, draw_brand
from .overview_data import METRICS, number
from .vehicle import draw_vehicle
from .simulation import INTERRUPTED
from .dialogs import notice, frame, paragraph
from .design import label

HERO = TOKENS["hero"]


@lru_cache(maxsize=1)
def adapter_image():
    image = G.QImage(str(Path(__file__).with_name("adapter-lab.png")))
    if image.isNull():
        raise ValueError("Недоступна иллюстрация адаптера")
    return image.convertToFormat(G.QImage.Format_ARGB32_Premultiplied)


@lru_cache(maxsize=3)
def scaled_adapter(width):
    return adapter_image().scaledToWidth(width, C.Qt.SmoothTransformation)


class Hero(W.QWidget):
    def __init__(self, win, m):
        super().__init__()
        self.setObjectName("hero")
        d = self.demo = win.demo
        self.m = m
        title = (
            d.name
            if d
            else "Проверка автомобиля"
            if win.expert
            else "Проверим ваш автомобиль"
        )
        self.setAccessibleName(title)
        layout = column(gap=0)
        self.setLayout(layout)
        pad = (
            (15 if m.width <= 380 else 19)
            if m.phone
            else 22
            if m.mobile
            else round(max(23, min(39, m.width * 0.024)))
        )
        top = 156 if d else 174
        vert = 19 if m.compact else 22 if m.mobile else 24
        layout.setContentsMargins(
            pad + 1, top if m.phone else 1, pad + 1, 22 if m.phone else 1
        )
        if not m.phone:
            layout.addStretch()
        size = m.title_size
        limit = m.inner - 2 * pad - 2 if m.phone else round(m.inner * 0.46) - pad
        if d or m.phone:
            while (
                measure(title, size, True, -1 if m.phone else -1.55) > limit
                and size > 20
            ):
                size -= 1
        title_h = round(size * 1.15)
        self.title = Ink(
            title, size, title_h, "#f3f6fa", True, -1 if m.phone else -1.55
        )
        if (d or m.phone) and measure(
            title, size, True, -1 if m.phone else -1.55
        ) > limit:
            self.title = label(title, "", True)
            self.title.setStyleSheet("font-size:20px; font-weight:700;color:#f3f6fa")
            self.title.setFixedWidth(limit)
            self.title.setToolTip(title)
            title_h = max(48, self.title.heightForWidth(limit))
            self.title.setFixedHeight(title_h)
        self.title.setObjectName("heroTitle")
        if d:
            badge = Badge(
                f"Адресов ответа · {len(win.lab.check(d.session).result.blocks)}",
                "chip",
                m.phone,
            )
            info = Button(
                "carEdit", "", "edit", win.car_info, mode="ghost", width=37, height=37
            )
            info.setAccessibleName("Карточка учебной машины")
            info.setToolTip("Карточка учебной машины")
            if not d.linked:
                info.hide()
                info.setFixedHeight(0)
            layout.addLayout(row(badge, info, None, gap=6))
            before = 8 if m.phone else 12 if d.linked else 9
            layout.addSpacing(before)
            layout.addWidget(self.title)
            layout.addSpacing(8)
            mileage = f"   ·  {number(d.km)} км" if d.km is not None else ""
            meta = f"{d.identity}{mileage}   ·  {d.protocol}"
            meta_h = 18 if m.phone else 20
            layout.addWidget(Ink(meta, 12 if m.phone else 13, meta_h, HERO["muted"]))
            gap = 17 if m.phone else 20 if m.compact else 24
            layout.addSpacing(gap)
            actions = row(gap=7 if m.phone else 9)
            for key, name, ic, mode in (
                ("diag", "Диагностика", "diag", "prime"),
                ("monitor", "Мониторинг", "pulse", "dark"),
            ):
                small = m.stacked and not m.mobile
                b = Button(
                    "primary" if key == "diag" else "secondary",
                    name,
                    ic,
                    lambda k=key: win.navigate(k),
                    mode=mode,
                    size=12 if small or m.phone else 13,
                    pad=8
                    if small
                    else (12 if m.mobile else 13 if m.narrow else 15)
                    + (0.5 if key == "diag" else 0),
                )
                if m.phone:
                    b.setMinimumWidth(0)
                    b.setMaximumWidth(16777215)
                actions.addWidget(b, 1 if m.phone else 0)
            if not m.phone:
                actions.addStretch()
            layout.addLayout(actions)
            content = (
                (37 if d.linked else badge.height())
                + before
                + title_h
                + 8
                + meta_h
                + gap
                + 42
            )
            minimum = 212 if m.compact else 274 if m.wide else 231
        else:
            layout.addWidget(
                Ink("ДИАГНОСТИКА OBD-II", 11, 17, HERO["amber"], True, 1.15)
            )
            before, after, space = (9, 5, 18) if m.phone else (20, 14, 26)
            layout.addSpacing(before)
            # Ширина текста ограничена левой частью баннера.
            max_width = (
                m.inner - 2 * pad - 2
                if m.phone
                else min(440, round((m.inner - 2) * 0.58) - 2 * pad)
            )
            while measure(title, size, True, -1.55) > max_width and size > 21:
                size -= 1
            self.title.size_px = size
            self.title.setFixedHeight(
                round(size * 1.15) if isinstance(self.title, Ink) else title_h
            )
            layout.addWidget(self.title)
            layout.addSpacing(after)
            px, lh = (14, 23) if m.phone else (16, 26)
            words = lines(
                "Выберите виртуальный адаптер ELM327. Garage Lab проверит его и запросит согласие на учебное чтение."
                if win.in_demo
                else "Подключите адаптер ELM327 к машине и ноутбуку. Garage Lab сначала проверит сам адаптер."
                if win.expert
                else "Подключите диагностический адаптер, чтобы прочитать доступные данные автомобиля и сохранить результат проверки.",
                max_width,
                px,
            )
            for word in words:
                layout.addWidget(Ink(word, px, lh, HERO["muted"]))
            layout.addSpacing(space)
            connect = Button(
                "primary",
                "Подключиться" if win.in_demo else "Начать диагностику",
                "plug",
                win.connection,
                mode="prime",
                size=13 if m.phone else 14,
                height=47,
                pad=12 if m.phone else 20,
            )
            layout.addLayout(
                row(
                    connect,
                    Ink(
                        "Симулятор" if win.in_demo else "USB · ELM327",
                        13,
                        22,
                        HERO["muted"],
                    ),
                )
            )
            content = (
                17 + before + self.title.height() + after + len(words) * lh + space + 47
            )
            minimum = 345
        if not m.phone:
            layout.addStretch()
        self.setFixedHeight(
            top + content + 22 if m.phone else max(minimum, content + 2 * vert + 2)
        )

    def art_rect(self):
        w, h = self.width() - 2, self.height() - 2
        if self.m.phone:
            return C.QRectF(1, 5 if self.demo else 1, w, 150 if self.demo else 165)
        if not self.demo:
            return C.QRectF(1 + w / 2, 1, w / 2, h)
        ratio, edge = (0.47, 0.015) if self.m.narrow else (0.52, 0.02)
        return C.QRectF(1 + w * (1 - edge - ratio), 1, w * ratio, h * 0.97)

    def paintEvent(self, event):
        with G.QPainter(self) as p:
            p.setRenderHint(G.QPainter.Antialiasing)
            p.setRenderHint(G.QPainter.SmoothPixmapTransform)
            w, h = self.width(), self.height()
            clip = G.QPainterPath()
            clip.addRoundedRect(C.QRectF(self.rect()), 20, 20)
            p.setClipPath(clip)
            bg = G.QLinearGradient(0, 0, w * 0.9, h)
            for v, key in ((0, "bgStart"), (0.6, "bgMiddle"), (1, "bgEnd")):
                bg.setColorAt(v, G.QColor(HERO[key]))
            p.fillRect(self.rect(), bg)
            rect = self.art_rect()
            if self.demo and self.demo.linked:
                draw_vehicle(p, rect, self.demo.profile)
            else:
                self.draw_adapter(p, rect)
            box(p, self.rect(), 20, tint("#000000", 0), "#41464e")

    def draw_adapter(self, p, rect):
        # Верхний край кабеля всегда уходит за границу карточки.
        height = min(rect.height() * 0.94, rect.width() * 0.80)
        cx = rect.center().x()
        dest = C.QRectF(cx - height * 0.75, 0, height * 1.5, height)

        def light(y, rx, ry, color, strength):
            p.save()
            p.translate(cx, y)
            p.scale(rx, ry)
            glow = G.QRadialGradient(0, 0, 1)
            glow.setColorAt(0, tint(color, strength))
            glow.setColorAt(1, tint(color, 0))
            p.fillRect(C.QRectF(-1, -1, 2, 2), glow)
            p.restore()

        light(height * 0.57, height * 0.83, height * 0.73, "#edac50", 0.32)
        light(height * 0.955, height * 0.63, height * 0.09, "#000000", 0.92)
        image = scaled_adapter(round(dest.width() * self.devicePixelRatioF()))
        p.drawImage(dest, image)
        draw_brand(p, cx - height * 0.115, height * 0.413, height * 0.23)


class Badge(W.QWidget):
    def __init__(self, title, symbol, phone):
        super().__init__()
        self.title, self.symbol, self.size_px = title, symbol, 11 if phone else 12
        self.setAccessibleName(title)
        self.setFixedSize(
            round(measure(title, self.size_px, True) + 37), 24 if phone else 26
        )

    def paintEvent(self, event):
        with G.QPainter(self) as p:
            p.setRenderHint(G.QPainter.Antialiasing)
            saved = self.symbol == "clock"
            color = "#abc8ff" if saved else "#dbbdff"
            box(p, self.rect(), 7, "#2b384d" if saved else tint("#673c92", 0.42))
            mark(p, self.symbol, color, 9, self.height() / 2, 14)
            text(p, 29, self.height() / 2, self.title, color, self.size_px, True)


class Metric(Action):
    def __init__(self, win, m, i, height):
        self.m, self.index = m, i
        self.title, self.unit, self.symbol = METRICS[i]
        self.value = number(win.demo.readings[i])
        self.values = [win.demo.sample(t, i) for t in range(259, 300)]
        super().__init__(
            "firstMetric" if not i else f"metric:{i}",
            f"{self.title} · {self.value} {self.unit}",
            lambda: win.open_metric(i),
            height,
        )
        self.setToolTip(
            f"{self.title} · {self.value} {self.unit} · Последний учебный снимок до обрыва"
            if win.demo.partial
            else f"{self.title} · {self.value} {self.unit} в 05:00. Открыть учебный график"
        )

    def draw(self, p, t, w, h):
        m = self.m
        box(p, self.rect(), 17, t.card, t.faint if self.underMouse() else t.rule)
        x = (
            14
            if m.phone
            else 18
            if m.stacked
            else 14
            if m.narrow
            else 22
            if m.wide
            else 20
        )
        top = (
            14
            if m.phone
            else 15
            if m.stacked
            else 16
            if m.narrow
            else 22
            if m.wide
            else 18
        )
        color = t.colors[self.index]
        mark(p, self.symbol, color, x, top + 10, 18)
        size = 12 if m.phone else 13
        while measure(self.title, size) > w - 2 * x - 24 and size > 10:
            size -= 1
        text(p, x + 24, top + 10, self.title, t.sub, size)
        size = (
            max(16, min(21, m.width * 0.047))
            if m.phone
            else 21
            if m.stacked
            else 20
            if m.narrow
            else 23
            if m.height <= 820
            else min(30, m.width * 0.019)
        )
        cy = (h + (18 if m.phone else 19.5) + (7 if m.stacked else 13)) / 2
        unit = 10 if m.phone else 11 if m.narrow else 13
        num_w = text(
            p, x, cy, self.value, t.text, size, True, -0.6 if m.narrow else -0.95
        )
        text(p, x + num_w + 4, cy + (size - unit) * 0.36, self.unit, t.sub, unit)
        space = w - 2 * x - num_w - 10 - measure(self.unit, unit)
        ratio = 0.28 if m.phone else 0.26 if m.narrow and not m.stacked else 0.37
        sw = max(8, min(space, (w - 2 * x) * ratio))
        left = w - x - sw
        lo = min(self.values)
        span = max(0.01, max(self.values) - lo)
        path = G.QPainterPath()
        for j, v in enumerate(self.values):
            pos = C.QPointF(
                left + j * sw / 40, cy - 16 + (29 - 23 * (v - lo) / span) * 32 / 34
            )
            (path.lineTo if j else path.moveTo)(pos)
        area = G.QPainterPath(path)
        area.lineTo(left + sw, cy + 16)
        area.lineTo(left, cy + 16)
        shade = G.QLinearGradient(0, cy - 12, 0, cy + 16)
        shade.setColorAt(0, tint(color, 0.2))
        shade.setColorAt(1, tint(color, 0))
        p.fillPath(area, shade)
        p.setPen(
            G.QPen(G.QColor(color), 1.85, C.Qt.SolidLine, C.Qt.FlatCap, C.Qt.RoundJoin)
        )
        p.setBrush(C.Qt.NoBrush)
        p.drawPath(path)


class Panel(W.QWidget):
    def __init__(self, m, title, *, name="", link=None, badge=None):
        super().__init__()
        self.setObjectName(name)
        self.body = column(gap=0)
        self.body.setContentsMargins(*[m.pad + 1] * 4)
        self.setLayout(self.body)
        self.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Fixed)
        self.badge = badge
        if title is None:
            return
        head = row(Ink(title, 17 if m.phone else 18, 26, "text", True, -0.5))
        if link:
            head.addWidget(Button(*link, mode="link", height=26))
        self.body.addLayout(head)
        self.body.addSpacing(14 if m.phone else 17)
        self.pad = m.pad + 1

    def paintEvent(self, event):
        with G.QPainter(self) as p:
            p.setRenderHint(G.QPainter.Antialiasing)
            t = self.window().theme
            box(p, self.rect(), 17, t.card, t.rule)
            if self.badge:
                title, color = self.badge
                shade = getattr(t, color)
                w = round(measure(title, 12, True) + 18)
                x = self.width() - self.pad - w
                box(p, C.QRectF(x, self.pad, w, 26), 7, tint(shade, 0.10))
                text(p, x + 9, self.pad + 13, title, shade, 12, True)


class Entry(Action):
    """Строка кода, записи или действия с переносом описания."""

    def __init__(
        self,
        m,
        width,
        key,
        title,
        note,
        symbol,
        tone,
        fn,
        *,
        code="",
        top=12,
        bottom=12,
        divider=False,
    ):
        self.m, self.title, self.note, self.symbol, self.tone = (
            m,
            title,
            note,
            symbol,
            tone,
        )
        self.code, self.top, self.divider = code, top, divider
        self.tile = (56 if m.phone else 69) if code else (33 if m.phone else 39)
        self.left = self.tile + (10 if m.phone else 14)
        self.size_px = 13 if m.phone else 14
        available = width - self.left - (48 if m.phone else 52)
        self.names = lines(title, available, self.size_px, True)
        self.notes = lines(note, available, self.size_px - 1)
        self.line = 21
        self.content = (
            self.line * len(self.names)
            + 3
            + round((self.size_px - 1) * 1.65 * len(self.notes))
        )
        super().__init__(
            key,
            " ".join((code, title, note)),
            fn,
            self.content + top + bottom + int(divider),
        )

    def tile_rect(self):
        height = (34 if self.m.phone else 39) if self.code else self.tile
        return C.QRectF(
            0,
            self.top + int(self.divider) + (self.content - height) / 2,
            self.tile,
            height,
        )

    def draw(self, p, t, w, h):
        if self.underMouse():
            box(p, self.rect(), 8, tint(t.sub, 0.07))
        if self.divider:
            p.fillRect(C.QRectF(0, 0, w - 10, 1), G.QColor(t.rule))
        tile = self.tile_rect()
        color = getattr(t, self.tone)
        cy = tile.center().y()
        box(p, tile, 8 if self.code else 11, tint(color, 0.1))
        if self.code:
            text(
                p,
                tile.width() / 2,
                cy,
                self.code,
                color,
                13 if self.m.phone else 15,
                True,
                0.1,
                "center",
            )
        else:
            mark(p, self.symbol, color, (self.tile - 21) / 2, cy, 21)
        y = self.top + int(self.divider)
        for word in self.names:
            text(p, self.left, y + self.line / 2, word, t.text, self.size_px, True)
            y += self.line
        y += 3
        for word in self.notes:
            text(p, self.left, y + self.line / 2, word, t.sub, self.size_px - 1)
            y += (self.size_px - 1) * 1.65
        if self.isChecked():
            mark(p, "ok", t.mint, w - 68, cy, 18)
        mark(p, "right", t.sub, w - 37, cy, 16)


class Reminder(Action):
    def __init__(self, win, key, item, *, book=None, car=None, action=None):
        self.job = item
        self.km = car.km if car else win.lab.cards[win.demo.vehicle_id].km
        self.today = (book or win.lab.book).today
        self.rest, self.soon = item.remaining(self.km, self.today)
        super().__init__(
            "due:" + str(key) if action else "job",
            item.name + " · " + self.rest,
            action or (lambda: win.job(key)),
            95,
        )

    def draw(self, p, t, w, h):
        j = self.job
        text(p, 0, 10.5, j.name, t.text, 14, True, limit=w - 32)
        mark(p, "right", t.amber if self.underMouse() else t.sub, w - 16, 10.5, 16)
        text(
            p,
            0,
            37,
            "План · "
            + (
                " или ".join(
                    filter(
                        None,
                        [
                            f"{number(j.due)} км" if j.due else "",
                            date.fromisoformat(j.next_day).strftime("%d.%m.%Y")
                            if j.next_day
                            else "",
                        ],
                    )
                )
            ),
            t.sub,
            12,
            limit=w,
        )
        box(p, C.QRectF(0, 63, w, 6), 3, t.stroke)
        ratio = (
            min(1, max(0, ((self.km or 0) - j.km) / j.interval)) if j.interval else 0
        )
        if j.next_day:
            start = date.fromisoformat(j.day)
            ratio = max(
                ratio,
                min(
                    1,
                    (self.today - start).days
                    / max(1, (date.fromisoformat(j.next_day) - start).days),
                ),
            )
        box(p, C.QRectF(0, 63, w * ratio, 6), 3, t.amber if self.soon else t.mint)
        text(p, 0, 85, self.rest, t.amber if self.soon else t.sub, 13, limit=w)


class EmptyCodes(Action):
    def __init__(self, win):
        super().__init__("checked", "Что проверено", win.systems, 39, 39)

    def draw(self, p, t, w, h):
        box(p, self.rect(), 11, tint(t.amber, 0.16 if self.underMouse() else 0.10))
        mark(p, "ok", t.amber, 9, 19.5, 21)


def codes(win, m, width):
    d = win.demo
    badge = (
        ("Частичное чтение", "hot")
        if d.partial
        else ("1 код" if len(d.issues) == 1 else "2 кода", "amber")
        if d.issues
        else ("Кодов нет", "mint")
    )
    panel = Panel(
        m,
        "Коды" if d.partial and m.phone else "Коды неисправностей",
        name="firstPanel" if d.linked else "codesPanel",
        badge=badge,
    )
    body = panel.body
    for i, issue in enumerate(d.issues):
        body.addWidget(
            Entry(
                m,
                width,
                "issue:" + issue.code,
                issue.title,
                issue.status,
                "",
                "sky" if i else "amber",
                lambda a=issue: win.issue(a),
                code=issue.code,
                top=17 if i else 7,
                bottom=10 if i or d.partial else 17,
                divider=bool(i),
            )
        )
    if not d.issues:
        empty = column(gap=12)
        empty.addStretch()
        check = EmptyCodes(win)
        empty.addLayout(row(None, check, None))
        empty.addWidget(
            Ink("В прочитанных группах кодов нет", 15, 23, bold=True, align="center")
        )
        message = "Это результат доступных запросов OBD-II. Остальные системы проверяются отдельно."
        description = column(gap=0)
        for line in lines(message, min(450, width), 13):
            description.addWidget(Ink(line, 13, 21, "sub", align="center"))
        empty.addLayout(description)
        empty.addLayout(
            row(
                None,
                Button(
                    "systems",
                    "Что проверено",
                    "right",
                    win.systems,
                    mode="link",
                    height=24,
                ),
                None,
            )
        )
        empty.addStretch()
        block = widget(empty)
        block.setFixedHeight(227)
        body.addWidget(block)
    body.addSpacing(16)
    divider = W.QFrame()
    divider.setObjectName("rule")
    divider.setFixedHeight(1)
    body.addWidget(divider)
    body.addSpacing(16)
    results = Button(
        "codes",
        "Все результаты",
        "right",
        lambda: win.navigate("diag"),
        mode="link",
        height=24,
    )
    from .codebook import lookup_button

    lookup = lookup_button(win, win.lab.check(win.demo.session).result)
    body.addLayout(
        row(results, None, lookup) if width >= 350 else column(results, lookup)
    )
    return panel


def columns(win, m):
    stacked = m.stacked
    gap = 12 if m.phone else 16
    ratio = 145 if m.narrow else 156
    left = m.inner if stacked else round((m.inner - gap) * ratio / (100 + ratio))
    right = m.inner if stacked else m.inner - gap - left
    inner = left - 2 * (m.pad + 1)
    main = codes(win, m, inner)
    changes = Panel(
        m, "Изменения", link=("compare", "Сравнить проверки", "right", win.compare)
    )
    for i, line in enumerate(win.lab.changes(win.demo.session)[:2]):
        if i:
            changes.body.addSpacing(7)
        if measure(line, 13) + 29 > right - 2 * (m.pad + 1):
            changes.body.addWidget(label(line, "", True))
        else:
            changes.body.addWidget(Change(line))
    service = Panel(
        m,
        "Обслуживание",
        link=("care", "Журнал", "right", lambda: win.navigate("care")),
    )
    vehicle = win.demo.vehicle_id
    scheduled = (
        win.lab.book.scheduled(vehicle, win.lab.cards[vehicle].km)
        if vehicle in win.lab.cards
        else []
    )
    if scheduled:
        service.body.addWidget(Reminder(win, *scheduled[0]))
    else:
        service.body.addWidget(Ink("Нет запланированных работ.", 14, 25, "sub"))
    quick = Panel(m, "Быстрые действия")
    for i, (name, subtitle, ic, color, fn) in enumerate(
        (
            (
                "Проверить системы",
                "Готовность и дополнительные блоки",
                "chip",
                "sky",
                win.systems,
            ),
            (
                "Открыть отчёт",
                "Для владельца или автосервиса",
                "file",
                "mint",
                lambda: win.extra("reports", sid=win.demo.session),
            ),
        )
    ):
        quick.body.addWidget(
            Entry(
                m,
                right - 2 * (m.pad + 1),
                "systems" if not i else "report",
                name,
                subtitle,
                ic,
                color,
                fn,
                top=12,
                bottom=6 if i else 12,
                divider=bool(i),
            )
        )
    sections = []
    for name, a, b in (
        ("firstColumn", main, changes),
        ("secondColumn", service, quick),
    ):
        group = column(a, b, gap=m.gap)
        group.addStretch()
        sections.append(widget(group, name))
    if stacked:
        return column(*sections, gap=gap)
    return row((sections[0], ratio), (sections[1], 100), gap=gap)


class Change(Ink):
    def __init__(self, line):
        super().__init__(line, 13, 20)

    def paintEvent(self, event):
        with G.QPainter(self) as p:
            t = self.window().theme
            mark(p, "compare", t.amber, 0, 10, 17)
            text(p, 27, 10, self.value, t.text, 12 if self.width() < 320 else 13)


def landing(win, m):
    record = next(reversed(win.lab.records.values()), None) if win.in_demo else win.last
    active = (
        win.selection.record
        if not win.in_demo and win.selection.kind == "basic"
        else None
    )
    side = not win.in_demo and m.inner >= 855 and not win.owner_reminders
    width = ((m.inner - m.gap) // 2 if side else m.inner) - 2 * (m.pad + 1)
    history = Panel(
        m,
        "Активный автомобиль" if active else "Последняя проверка",
        name="firstPanel",
        link=("allHistory", "Вся история", "right", lambda: win.navigate("history")),
    )
    if win.in_demo:
        entry = Entry(
            m,
            width,
            "last" if record else "empty",
            record.name if record else "Учебных проверок пока нет",
            record.stamp + " · Снимок · Учебные данные"
            if record
            else "Пройдите подключение в демо-режиме.",
            "car",
            "sub",
            lambda: win.open_demo_record(record.session) if record else win.wizard(),
        )
    elif active:
        from garage.capabilities import metadata
        from garage.engine_log import session_name
        from garage.passport import title
        from .passport import show

        info = metadata(active)
        sid = active["id"]
        owner = (
            info.get("passport_owner")
            if info.get("passport_vehicle") == active["vehicle_id"]
            else None
        )
        name = title(info, owner) or "Модель не определена"
        entry = Entry(
            m,
            width,
            "last",
            session_name(active),
            f"{name} · № {sid} · Открыть паспорт",
            "car",
            "sub",
            lambda: show(win, sid),
        )
    elif win.loading:
        entry = Entry(
            m,
            width,
            "waiting",
            "Открываем журнал",
            "Читаем последнюю запись с диска.",
            "clock",
            "sub",
            lambda: None,
        )
        entry.setEnabled(False)
    elif record:
        title = "Открыть последнюю проверку"
        note = f"{record.name} · {record.stamp} · USB · {record.state}"
        entry = Entry(
            m,
            width,
            "last",
            title,
            note,
            "car",
            "amber",
            lambda: win.open_record(record),
        )
    else:
        title = "Журнал недоступен" if win.log_error else "Проверок пока нет"
        note = win.log_error or "Здесь появится результат первой проверки автомобиля."
        entry = Entry(
            m,
            width,
            "empty",
            title,
            note,
            "car",
            "sub",
            lambda: win.navigate("history"),
        )
    entry.top += max(0, (118 - entry.height()) // 2)
    entry.setFixedHeight(max(118, entry.height()))
    history.body.addWidget(entry)
    if side:
        history.body.addStretch()
    start = Panel(m, "Начало работы")
    for i, (name, sub, ic, color, fn) in enumerate(
        (
            (
                "Открыть файл",
                "Запись OBD-II без подключения.",
                "folder",
                "sub",
                win.open_file,
            ),
            (
                "Попробовать демо",
                "Учебная проверка без доступа к машине.",
                "flask",
                "mint",
                win.scenarios,
            ),
            (
                "Учебная библиотека",
                "Поездки, снимки и примеры из прежних версий.",
                "folder",
                "amber",
                lambda: win.library("diag"),
            ),
        )
    ):
        start.body.addWidget(
            Entry(
                m,
                width,
                f"start:{i}",
                name,
                sub,
                ic,
                color,
                fn,
                top=9 if side else 17,
                bottom=10 if side or i == 2 else 17,
                divider=bool(i),
            )
        )
    if side:
        history.setMinimumHeight(start.sizeHint().height())
        return row((history, 1), (start, 1), gap=m.gap)
    rows = [history, start]
    if win.in_demo:
        start.hide()
    if not win.in_demo and win.owner_reminders:
        panel = Panel(m, "Ближайшее обслуживание")
        for i, (_, vehicle, title, caption) in enumerate(win.owner_reminders):
            panel.body.addWidget(
                Entry(
                    m,
                    width,
                    "reminder:" + str(i),
                    title,
                    caption,
                    "cal",
                    "amber",
                    lambda v=vehicle: win.extra("care", vehicle=v),
                    divider=bool(i),
                )
            )
        rows.insert(1, panel)
    return column(*rows, gap=m.gap)


class Overview(W.QWidget):
    def paintEvent(self, event):
        with G.QPainter(self) as painter:
            painter.fillRect(self.rect(), G.QColor(self.window().theme.bg))

    def __init__(self, win):
        super().__init__()
        m = win.metrics
        d = win.demo
        self.setObjectName("overview")
        self.session_id = d.session if d else None
        body = column(gap=0)
        self.setLayout(body)
        body.setContentsMargins(
            m.gutter, 21 if m.mobile else 20 if m.compact else 27, m.gutter, 38
        )
        heading = "Обзор проверки" if win.archive else "Обзор"
        if d:
            action = Button(
                ("returnLive" if win.lab.live else "connect")
                if win.archive
                else "scan",
                ("К симулятору" if win.lab.live else "Подключиться")
                if win.archive
                else "Повторить проверку",
                "plug" if win.archive else "scan",
                (win.return_live if win.lab.live else win.wizard)
                if win.archive
                else win.repeat,
                mode="prime" if win.archive else "plain",
                height=39 if m.phone else 42,
                size=12 if m.phone else 13,
                pad=11 if m.phone else 13 if m.narrow else 15,
            )
        else:
            action = Button(
                "case",
                "Выбрать сценарий",
                "flask",
                win.choose_demo,
                mode="ghost",
                size=12,
                height=39 if m.phone else 35,
                pad=11,
            )
        body.addLayout(
            row(Ink(heading, 24 if m.phone else 27, 34, "text", True, -1.1), action)
        )
        body.addSpacing(17 if m.compact or m.phone else 21)
        self.hero = Hero(win, m)
        returning = not win.in_demo and bool(win.last) and win.selection.kind != "basic"
        if returning:
            body.addLayout(landing(win, m))
            body.addSpacing(m.gap)
        body.addWidget(self.hero)
        if d:
            if not d.linked:
                body.addSpacing(m.gap)
                prompt = paragraph(d.warning, height=35)
                items = [prompt]
                if d.binding != "private":
                    fresh = d.binding == "fresh"
                    items.append(
                        Button(
                            "recognize" if fresh else "assign",
                            "Сохранить имя" if fresh else "Привязать вручную",
                            "link",
                            win.car_info,
                            height=35,
                            size=12,
                            pad=11,
                        )
                    )
                panel = frame((column if m.phone else row)(*items), "firstPanel", m.pad)
                panel.setStyleSheet(
                    f"QFrame#firstPanel{{border-radius:17px;border:1px solid {win.theme.rule};background:{win.theme.card}}}"
                )
                body.addWidget(panel)
            if d.partial:
                body.addSpacing(m.gap)
                body.addWidget(notice(win.theme, INTERRUPTED, "hot", "warn", 51))
            body.addSpacing(m.gap + 7)
            header = Ink(
                "До обрыва связи" if d.partial else "Показания при проверке",
                16 if m.width <= 380 else 17 if m.phone else 18,
                22 if m.phone else 23,
                "text",
                True,
                -0.5,
            )
            stamp = Ink(d.stamp, 12, 19, "sub", align="right")
            stamp.setFixedWidth(119)
            body.addLayout(
                row(header, stamp, gap=4)
                if m.inner >= 330
                else column(header, stamp, gap=3)
            )
            body.addSpacing(m.gap - 3)
            grid = W.QGridLayout()
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setSpacing(9 if m.phone else 12 if m.narrow else 16)
            height = (
                85
                if m.phone
                else 88.5
                if m.stacked
                else 96.5
                if m.narrow
                else 113.7
                if m.wide
                else 100.5
                if m.height <= 820
                else max(100.5, 68.5 + m.width * 0.019 * 1.24)
            )
            for i in range(4):
                r, c = divmod(i, 2 if m.stacked else 4)
                grid.addWidget(
                    Metric(win, m, i, round((r + 1) * height) - round(r * height)), r, c
                )
                grid.setColumnStretch(c, 1)
            body.addWidget(widget(grid, "metrics"))
            body.addSpacing(m.gap)
            body.addLayout(columns(win, m))
        elif not returning:
            body.addSpacing(m.gap)
            body.addLayout(landing(win, m))
        body.addSpacing(28)
        a = Ink(
            "Демо · Без доступа к автомобилю" if d else "Без подключения к автомобилю",
            12,
            18,
            "faint",
        )
        b = Ink("Данные хранятся на этом компьютере", 12, 18, "faint", align="right")
        body.addLayout(column(a, b) if m.phone else row(a, b))
        body.addStretch()
