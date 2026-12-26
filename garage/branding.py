"""Общий знак в автономных отчётах. Не требует Qt, сети или внешних ссылок."""

from base64 import b64encode
from functools import lru_cache
from html import escape
from pathlib import Path

from . import __version__


@lru_cache(maxsize=1)
def logo_uri():
    raw = Path(__file__).with_name("brand.png").read_bytes()
    encoded = b64encode(raw).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def logo_html():
    return (
        '<img width="40" height="20" alt="" style="vertical-align:middle" '
        f'src="{logo_uri()}" />'
    )


def banner(label, logo=""):
    """Шапка для QTextDocument и браузера с текстовым названием программы."""
    return (
        '<table width="100%" bgcolor="#1D252F" cellspacing="0" cellpadding="10">'
        '<tr><td valign="middle"><font color="#ffffff">'
        f'{logo or logo_html()} &nbsp;<b>Garage <font color="#FFBE52">Lab</font></b>'
        f' &nbsp;{__version__}</font></td><td align="right" valign="middle">'
        f'<font color="#ffffff"><b>{escape(label)}</b></font></td></tr></table>'
    )
