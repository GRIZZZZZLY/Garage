"""Одинаковые, ограниченные наблюдения для окна и обезличенного журнала."""

from .adapter_check import ISSUES, MODES, RESULT, SETUP, SOURCE, metrics
from .adapter_store import validate
from .pids import PROTOCOLS


def owner(c):
    hints = {
        "access": "Порт недоступен. Система отказала в доступе. Проверьте права и закройте другие программы диагностики.",
        "occupied": "Порт занят другой программой. Освободите его перед повторной проверкой.",
        "speed": "Драйвер отклонил скорость. Сверьте её с инструкцией адаптера.",
        "open": "Не удалось открыть порт. Сверьте устройство и проверьте доступ.",
        "busy": "Порт недоступен. Закройте другие программы диагностики и проверьте права доступа.",
        "lock": "Адаптер уже используется. Дождитесь окончания другой проверки.",
        "close": "Закрытие порта не подтверждено. Прекратите проверку и закройте Garage Lab.",
        "changed": "Порт пропал или устройство изменилось. Повторите поиск и сверьте выбранное устройство.",
        "driver": "Драйвер недоступен. Проверьте устройство в диспетчере устройств Windows.",
        "cancelled": "Проверка отменена. Для новой проверки потребуется ваше согласие.",
        "journal": "Не удалось сохранить проверку. Журнал недоступен. Проверьте свободное место и права на папку данных.",
    }
    if c.issue in hints:
        return hints[c.issue]
    if not c.event("ATI") or c.event("ATI").status != "ok":
        if c.issue in ("timeout", "prompt"):
            return "Нет полного ответа адаптера. Проверьте питание и скорость по инструкции."
        if c.issue == "format":
            return "Некорректный ответ адаптера. Сверьте скорость по инструкции."
        return "Адаптер не подтвердил связь. Сверьте скорость и питание. Некоторым адаптерам нужно питание от разъёма автомобиля."
    if c.mode in ("probe", "info"):
        return "Адаптер ответил. Автомобиль ещё не проверяли." + (
            " Получены не все сведения адаптера." if c.outcome != "ok" else ""
        )
    if not c.event("0100"):
        return "Проверка остановилась на настройке адаптера. Garage Lab ещё не отправляла запрос автомобилю. Откройте подробности."
    if c.event("0100").status != "ok":
        return "Адаптер ответил. Ответ автомобиля не подтверждён. Автомобиль не ответил или ответ не удалось разобрать. Проверьте питание и зажигание по инструкции."
    if not c.protocol:
        return "Получена карта параметров. Адрес блока или протокол не подтверждён. Проверьте подробности."
    if c.outcome == "partial" or any(
        e.status != "ok" for e in c.events if not e.command.startswith("AT")
    ):
        return "Получены данные двигателя. Часть запросов осталась без ответа или не прошла проверку."
    if c.outcome == "error":
        return "Автомобиль передал данные. Проверка прервалась. Доступны только полученные ответы."
    return "Автомобиль передал данные. Проверка завершена."


def groups(c):
    names = {}
    for e in c.events:
        q = e.command
        if q.startswith("AT"):
            continue
        label = (
            "Поддержка параметров"
            if len(q) == 4 and q.startswith("01") and int(q[2:], 16) % 32 == 0
            else "Самотесты"
            if q == "0101"
            else "Показания"
            if q.startswith("01")
            else "Стоп-кадр"
            if q.startswith("02")
            else "Коды ошибок"
        )
        counts = names.setdefault(label, [0, 0])
        counts[0] += int(
            any(v in ("ok", "empty", "no_frame") for v in e.blocks.values())
        )
        counts[1] += int(e.status != "ok")
    return [
        f"{k} · с ответом {ok} · с пропусками {miss}" for k, (ok, miss) in names.items()
    ]


def evidence(c):
    text = []
    if e := c.event("ATI"):
        text.append(
            "Адаптер сообщил " + e.value if e.value else "Версия не подтверждена."
        )
    if c.mode == "info":
        if (e := c.event("ATRV")) and e.value:
            text.append(
                "На входе адаптера около "
                + e.value[:-1].replace(".", ",")
                + " В. Это оценка адаптера, состояние аккумулятора неизвестно."
            )
        if (e := c.event("ATDPN")) and e.value:
            text.append(
                e.value
                + " · "
                + (
                    "автоматический поиск, протокол не установлен."
                    if e.value in ("A0", "0")
                    else "настройка или предыдущий выбор. Обмена с автомобилем не было."
                )
            )
    if c.mode not in ("info", "probe"):
        if c.addresses:
            text.append("В ответе 41 00 видны заголовки · " + ", ".join(c.addresses))
        text.append(
            (
                "Обмен подтверждён в этом сеансе · "
                + ("K-Line · " if c.protocol in ("3", "4", "5") else "")
                + PROTOCOLS[c.protocol]
            )
            if c.protocol
            else "Линия обмена не подтверждена."
        )
        if c.protocol in ("3", "4", "5"):
            text.append("Контрольная сумма ответа K-Line проверена.")
        text.append(
            "Многокадровый приём ISO-TP · "
            + ("подтверждён" if c.isotp else "не проверено")
        )
    return text


def number(value, unit):
    if value is None:
        return "Недостаточно данных"
    return f"{value:.2f}".replace(".", ",") + " " + unit


def speed(c):
    m = metrics(c)
    lines = [
        f"Запросы · завершено {m['complete']} из {m['attempts']} · тайм-ауты {m['timeouts']}",
        "Длительность ряда · "
        + number(m["duration"], "с")
        + " · медиана обмена "
        + number(m["median"], "мс"),
        f"Паузы программы между запросами · {m['pauses']} · всего "
        + number(m["pause"], "мс"),
        f"Заданная пауза · {c.interval} мс. Поиск и настройка не учитываются.",
    ]
    for (q, a), (n, missing, hz) in m["points"].items():
        lines.append(
            f"{q} · {a} · значений {n} · пропусков {missing} · " + number(hz, "Гц")
        )
    if not m["points"]:
        lines.append("Недостаточно данных.")
    return lines


def event_line(e):
    step = (
        "Запись"
        if e.sample
        else "Поиск"
        if e.command == "0100"
        else "Закрытие"
        if e.command == "ATPC"
        else "Настройка"
        if e.command in SETUP
        else "Проверка протокола"
        if e.command == "ATDPN"
        else "Адаптер"
        if e.command.startswith("AT")
        else "Чтение"
    )
    parts = [f"+{e.start:.3f} с", step, e.command, e.value or RESULT[e.status]]
    parts.extend(a + " " + RESULT[v] for a, v in e.blocks.items())
    parts.append(number(e.ms, "мс") if e.ms is not None else "нет завершения")
    if e.interrupted_at is not None:
        parts.append(f"остановка +{e.interrupted_at:.3f} с")
    if e.pause is not None:
        parts.append("пауза перед запросом " + number(e.pause, "мс"))
    return "  ·  ".join(parts)


def events(c):
    lines = [event_line(e) for e in c.events]
    required = (
        ()
        if c.mode == "probe"
        else ("ATRV", "ATDPN")
        if c.mode == "info"
        else (*SETUP, "ATPC")
    )
    for q in required:
        if not c.event(q):
            lines.append(q + " · не отправлялась, проверка остановилась раньше")
    return lines


def export(c):
    validate(c)
    lines = [
        SOURCE[c.source] + " · " + MODES[c.mode] + f" · {c.baud} бит/с · 8N1",
        *evidence(c),
        *groups(c),
    ]
    if c.issue:
        lines.append("Остановка · " + ISSUES[c.issue])
    if c.mode == "monitor":
        lines.extend(speed(c))
    return lines + events(c)
