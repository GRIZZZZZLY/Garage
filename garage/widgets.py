"""Оформление рабочего окна Garage Lab и общие элементы Tk."""

import tkinter as tk
from tkinter import ttk

BG = "#f2f5f7"
PAPER = "#ffffff"
INK = "#162c39"
MUTED = "#546b79"
LINE = "#dde5e9"
TEAL = "#006c61"
MINT = "#57e0bd"
PALE = "#def5ec"
WARN = "#9c480b"
NAV = "#102733"
FONT = "Segoe UI"


def font(size=14, bold=False):
    return (FONT, -size, "bold" if bold else "normal")


def style(root):
    root.option_add("*Font", font())
    root.option_add("*TCombobox*Listbox.font", font())
    root.option_add("*TCombobox*Listbox.selectBackground", TEAL)
    s = ttk.Style(root)
    s.theme_use("clam")
    s.configure(".", font=font(), foreground=INK, background=BG)
    for name in ("TCombobox", "TEntry"):
        s.configure(
            name,
            padding=7,
            bordercolor=LINE,
            lightcolor=PAPER,
            darkcolor=PAPER,
            fieldbackground=PAPER,
            arrowcolor=TEAL,
        )
        s.map(
            name,
            fieldbackground=[("readonly", PAPER)],
            bordercolor=[("focus", TEAL)],
            selectbackground=[("readonly", PAPER)],
            selectforeground=[("readonly", INK)],
        )
    s.configure(
        "Treeview",
        rowheight=34,
        fieldbackground=PAPER,
        background=PAPER,
        borderwidth=0,
        font=font(14),
    )
    s.configure(
        "Treeview.Heading",
        font=font(13, True),
        padding=(6, 7),
        background=BG,
        foreground=MUTED,
        relief="flat",
    )
    s.map("Treeview", background=[("selected", PALE)], foreground=[("selected", TEAL)])
    s.configure(
        "TScrollbar", arrowsize=12, borderwidth=0, background=LINE, troughcolor=BG
    )


def box(parent, bg=None, **kw):
    return tk.Frame(parent, bg=bg or parent["bg"], **kw)


def row(parent, **kw):
    f = box(parent)
    f.pack(fill="x", **kw)
    return f


def panel(parent, *, side="top", grow=False, **kw):
    f = box(
        parent, PAPER, highlightthickness=1, highlightbackground=LINE, padx=19, pady=16
    )
    f.pack(side=side, fill="both", expand=grow, **kw)
    return f


def label(parent, text="", size=14, color=INK, bold=False, **kw):
    return tk.Label(
        parent,
        text=text,
        fg=color,
        bg=parent["bg"],
        font=font(size, bold),
        anchor="w",
        justify="left",
        padx=0,
        pady=0,
        **kw,
    )


def button(parent, text, command, *, primary=False, danger=False):
    bg, fg = (TEAL, PAPER) if primary else ("#e6eef1", WARN if danger else INK)
    hot = "#005448" if primary else "#d7e6ea"
    b = tk.Button(
        parent,
        text=text,
        command=command,
        bg=bg,
        fg=fg,
        activebackground=hot,
        activeforeground=fg,
        padx=13,
        pady=7,
        borderwidth=0,
        highlightthickness=0,
        relief="flat",
        cursor="hand2",
        font=font(13, True),
    )
    b.bind("<Enter>", lambda _: b.configure(bg=hot))
    b.bind("<Leave>", lambda _: b.configure(bg=bg))
    return b


def combo(parent, values, index=0, width=19, on_select=None):
    c = ttk.Combobox(
        parent, values=values, state="readonly", width=width, font=font(14)
    )
    if values:
        c.current(index)
    else:
        c.configure(state="disabled")
    if on_select:
        c.bind("<<ComboboxSelected>>", lambda _: on_select(c.current()))
    return c


def table(parent, columns, height):
    area = row(parent)
    tree = ttk.Treeview(
        area,
        columns=list(range(len(columns))),
        show="headings",
        height=height,
        selectmode="browse",
    )
    for i, (name, width) in enumerate(columns):
        tree.heading(i, text=name, anchor="w")
        tree.column(i, width=width, minwidth=38)
    scroll = ttk.Scrollbar(area, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    tree.pack(fill="x", expand=True)
    return tree


def text_window(root, title, content):
    win = tk.Toplevel(root)
    win.title("Garage Lab  ·  " + title)
    win.geometry("910x530")
    win.transient(root)
    win.configure(bg=BG)
    scroll = ttk.Scrollbar(win)
    scroll.pack(side="right", fill="y")
    body = tk.Text(
        win,
        bg=PAPER,
        fg=INK,
        font=("Consolas", -14),
        relief="flat",
        padx=20,
        pady=18,
        wrap="word",
        yscrollcommand=scroll.set,
    )
    body.pack(fill="both", expand=True)
    scroll.configure(command=body.yview)
    body.insert("1.0", content)
    body.configure(state="disabled")
    win.bind("<Escape>", lambda _: win.destroy())


def nav_icon(parent, index, fg):
    c = tk.Canvas(parent, width=24, height=24, bg=parent["bg"], highlightthickness=0)

    def line(*points):
        c.create_line(*points, fill=fg, width=2, capstyle="round", joinstyle="round")

    if index == 0:
        c.create_arc(
            3, 4, 21, 22, start=-30, extent=240, outline=fg, width=2, style="arc"
        )
        line(12, 14, 16, 9)
        line(8, 19, 16, 19)
    elif index == 1:
        line(2, 13, 7, 13, 10, 5, 14, 19, 17, 11, 22, 11)
    elif index == 2:
        line(
            14,
            4,
            18,
            4,
            15,
            8,
            17,
            10,
            21,
            6,
            21,
            11,
            18,
            14,
            14,
            14,
            7,
            21,
            3,
            17,
            10,
            10,
            10,
            7,
            14,
            4,
        )
    elif index == 3:
        for x, y in ((8, 6), (16, 12), (10, 18)):
            line(3, y, 21, y)
            c.create_oval(
                x - 2, y - 2, x + 2, y + 2, fill=parent["bg"], outline=fg, width=2
            )
    elif index == 6:
        c.create_oval(2, 2, 22, 22, outline=fg, width=2)
        line(7, 12, 11, 16, 17, 8)
    elif index == 5:
        line(5, 3, 15, 3, 20, 8, 20, 21, 5, 21, 5, 3)
        line(14, 4, 14, 9, 19, 9)
        line(9, 13, 16, 13)
        line(9, 17, 14, 17)
    else:
        c.create_rectangle(6, 6, 18, 18, outline=fg, width=2)
        for i in (9, 15):
            for a, b in ((3, 6), (18, 21)):
                line(i, a, i, b)
                line(a, i, b, i)
    return c
