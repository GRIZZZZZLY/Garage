"""Автономные отчёты для телефона и печати. Внешних ресурсов и сценариев нет."""

from html import escape
from pathlib import Path

from . import PROFILES, __version__
from .branding import logo_uri
from .display import NAMES
from .json_file import check_local
from .report import (
    AUDIENCES,
    Report,
    change_text,
    conclusion,
    delta,
    discussion,
    response,
    result,
)
from .workshop import clock

STYLE = """
*{box-sizing:border-box}
body{margin:0;background:#eff4f5;color:#142f3e;font:16px/1.45 "Segoe UI",Arial,sans-serif}
main{max-width:920px;margin:26px auto;background:#fff;padding:34px 46px;border-top:6px solid #08786d}
header,footer,.pair{display:flex;align-items:center;justify-content:space-between;gap:12px}
header{padding-bottom:18px;border-bottom:1px solid #d5e0e2}
.brand{display:inline-flex;align-items:center;gap:8px;font-size:23px;font-weight:750;letter-spacing:-.7px;color:#fff;background:#1d252f;border-radius:8px;padding:4px 10px;white-space:nowrap;print-color-adjust:exact}
.brand b{color:#ffbe52}
.brand::before{content:"";width:40px;height:20px;background:center/contain no-repeat url("LOGO_URI")}
.badge{background:#dff5ee;color:#07584e;padding:5px 12px;border-radius:4px;font-size:13px;font-weight:bold}
h1,h2,p{margin:0}h1{font-size:32px;line-height:1.2;letter-spacing:-.6px}
h2{font-size:19px;margin-bottom:8px;line-height:1.28}
article,section{margin-top:22px}
p+p{margin-top:5px}
.sub,footer{font-size:14px;color:#49626e}.mobile-delta{display:none}
.nowrap{white-space:nowrap}
.sub{margin:5px 0 12px}
.pair{justify-content:flex-start;flex-wrap:wrap;font-size:15px}
.pair b{font-variant-numeric:tabular-nums}
.summary{background:#eff7f5;border-left:4px solid #08786d;padding:15px 19px}
.summary strong{font-size:18px}
.alert{background:#fff5e7;border-color:#bc6309}
ul{padding:0 0 0 18px;margin:6px 0 0}
li+li{margin-top:3px}
code{font:600 .92em Consolas,monospace;white-space:normal;overflow-wrap:anywhere}
table{width:100%;table-layout:fixed;border-collapse:collapse;font-variant-numeric:tabular-nums}
th,td{text-align:left;padding:7px 10px 7px 0;vertical-align:top;overflow-wrap:anywhere;border-bottom:1px solid #dce5e7}
th{color:#48616b;font-size:13px}
td:first-child{font-weight:600}
.details{font-size:14px}
.details th:first-child{width:28%}
.details code{display:block;color:#365b62;font-weight:400}
footer{padding-top:13px;border-top:1px solid #cfdddf;margin-top:24px;align-items:flex-start}
footer b{white-space:nowrap}
@media screen and (max-width:650px){
 body{font-size:15px;background:white}main{margin:0;padding:19px 16px}
 h1{font-size:25px}h2{font-size:18px}.brand{font-size:20px}.badge{font-size:12px}
 .summary{padding:12px}.summary strong{font-size:16px}
 header,.pair,footer{gap:7px;flex-wrap:wrap}
 th,td{font-size:13px;padding:7px 5px 7px 0}
 th:last-child,td:last-child{padding-right:0}
 .metrics th:last-child,.metrics td:last-child{display:none}
 .mobile-delta{display:block;color:#49626e;font-size:12px}
 .metrics th:first-child{width:38%}
 .details th:first-child{width:29%}
}
@page{size:A4;margin:13mm 15mm}
@media print{
 body{font:10.5pt/1.32 Arial,sans-serif;background:white}
 main{margin:0;max-width:none;padding:0;border-top:none}
 header{padding-bottom:8px}.brand{font-size:17pt}.badge{border:1px solid #37746e}
 h1{font-size:21pt}h2{font-size:13pt;margin-bottom:5px}
 article,section{margin-top:13px} .sub{margin:3px 0 6px}
 .sub,footer,.pair{font-size:10pt}.summary{padding:8px 12px}
 .summary strong{font-size:12pt}.details{font-size:10pt}
 th,td{padding:4px 8px 4px 0}th{font-size:9pt}
 tr,.summary,footer,.short{break-inside:avoid}
 h2{break-after:avoid}footer{margin-top:13px;padding-top:8px}
 .owner{font-size:11.5pt;line-height:1.42}
 .owner section{margin-top:18px}
 .owner th,.owner td{padding:7px 8px 7px 0}
 .owner h2{font-size:14pt}
}
"""


def _table(headers, rows, css=""):
    head = "".join(f'<th scope="col">{escape(h)}</th>' for h in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows
    )
    return f'<table class="{css}"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'


def _reading(item, technical):
    info = escape(result(item))
    if technical:
        info += f"<code>{escape(item.status)} · {escape(response(item))}</code>"
    return info


def render_html(report: Report, audience: str) -> str:
    if audience not in AUDIENCES:
        raise ValueError("Выберите вариант отчёта для владельца или сервиса.")
    service = audience == "service"
    a, b = report.before, report.after
    title = "Диагностика двигателя" if service else "Что изменилось в показаниях"
    vehicle = PROFILES[a.profile]
    note = "Две отметки одной поездки" if report.same_trip else "Два сеанса"
    parts = [
        f"""<!doctype html>
<html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Garage Lab · {vehicle} · {AUDIENCES[audience]}</title><style>{STYLE.replace("LOGO_URI", logo_uri())}</style></head>
<body><main class="{audience}"><header><span class="brand"><span>Garage <b>Lab</b></span></span>
<span class="badge">Симулятор · Учебные данные</span></header>
<article><h1>{title}</h1>
<p class="sub">{vehicle} · {AUDIENCES[audience]} · Блок двигателя{' <span class="nowrap">(test-engine)</span>' if service else ""}</p>
<div class="pair"><b>А · {clock(a.frame.seconds)}</b><span>→</span>
<b>Б · {clock(b.frame.seconds)}</b><span>{note} · время от начала поездки</span></div>
<p class="sub">Сравниваются только выбранные отметки. Успешные запросы в А — {6 - len(a.missing)} из 6, в Б — {6 - len(b.missing)} из 6.</p></article>"""
    ]

    accent = " alert" if report.unavailable else ""
    parts.append(
        f'<section class="summary{accent}"><strong>{escape(conclusion(report))}</strong>'
    )
    if report.changes:
        parts.append("<ul>")
        for change in report.changes:
            parts.append(
                f"<li><code>{escape(change.code)}</code> · {escape(change_text(change))}</li>"
            )
        parts.append("</ul>")
    parts.append("</section>")

    pairs = list(zip(a.frame.readings, b.frame.readings, strict=True))
    parts.append("<section><h2>Показания двигателя</h2>")
    parts.append(
        _table(
            ["Параметр", "А", "Б", "Изменение"],
            [
                (
                    escape(NAMES[x.q]),
                    escape(result(x)),
                    escape(result(y))
                    + f'<span class="mobile-delta">Разница<br>{escape(delta(x, y))}</span>',
                    escape(delta(x, y)),
                )
                for x, y in pairs[:3]
            ],
            "metrics",
        )
    )
    parts.append("</section>")
    if service:
        parts.append("<section><h2>Запросы и ответы блока</h2>")
        parts.append(
            _table(
                ["Запрос", "А · результат и ответ", "Б · результат и ответ"],
                [
                    (
                        f"<code>{x.q}</code>{escape(NAMES[x.q])}",
                        _reading(x, True),
                        _reading(y, True),
                    )
                    for x, y in pairs
                ],
                "details",
            )
        )
        parts.append("</section>")
        frames = [
            f"{side} · {escape(obs.freeze)}"
            for side, obs in (("А", a), ("Б", b))
            if obs.freeze
        ]
        if frames:
            parts.append(
                '<section class="short"><h2>Учебный стоп-кадр</h2><p>'
                + "</p><p>".join(frames)
                + "</p></section>"
            )
    else:
        parts.append("<section><h2>Коды по группам</h2>")
        parts.append(
            _table(
                ["Группа", "А", "Б"],
                [
                    (escape(NAMES[x.q]), _reading(x, False), _reading(y, False))
                    for x, y in pairs[3:]
                ],
            )
        )
        parts.append("</section>")

    if report.unavailable:
        parts.append("<section><h2>Что не удалось проверить</h2>")
        for side, obs in (("А", a), ("Б", b)):
            if not obs.missing:
                continue
            if len(obs.missing) == 6 and all(
                item.status == "timeout" for item in obs.missing
            ):
                details = "Обрыв связи по всем шести запросам."
            else:
                details = " · ".join(
                    f"{NAMES[item.q]} — {result(item).lower()}" for item in obs.missing
                )
            parts.append(f"<p><b>{side}</b> · {escape(details)}</p>")
        parts.append("</section>")

    parts.append(f"""<section class="short"><h2>Что обсудить с мастером</h2>
<p>{escape(discussion(report))}</p></section>
<section class="short"><h2>Ближайшее обслуживание</h2>
<p>{escape(report.maintenance)}</p></section>
<footer><span>Только учебный блок двигателя. Код сам по себе не устанавливает причину неисправности.</span>
<b>Garage Lab {__version__}</b></footer></main></body></html>""")
    return "\n".join(parts)


def save_report(report: Report, audience: str, path: Path) -> None:
    check_local(path)
    if path.suffix.lower() not in (".html", ".htm"):
        raise ValueError("Сохраните отчёт с расширением .html.")
    data = render_html(report, audience)
    with path.open("x", encoding="utf-8") as file:
        file.write(data)
