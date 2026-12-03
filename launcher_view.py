"""Tk presentation for the launcher; session behavior belongs to the controller."""

import random
import tkinter as tk
from tkinter import ttk

from launcher_core import CHAPTERS


BG = "#101716"
PANEL = "#192321"
TEXT = "#edf3ee"
MUTED = "#a3b5ad"
ACCENT = "#a3e8bd"
FIELD = "#111a18"
BORDER = "#31413a"


def _configure_styles(root):
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", font=("Segoe UI", 10), background=BG, foreground=TEXT)
    style.configure("TFrame", background=BG)
    style.configure("Card.TFrame", background=PANEL, bordercolor=BORDER,
                    lightcolor=BORDER, darkcolor=BORDER, relief="solid", borderwidth=1)
    style.configure("TLabel", background=BG, foreground=TEXT)
    style.configure("Muted.TLabel", foreground=MUTED, font=("Segoe UI", 9))
    style.configure("Title.TLabel", font=("Segoe UI", 21, "bold"))
    style.configure("Card.TLabel", background=PANEL)
    style.configure("Caption.TLabel", background=PANEL, foreground=MUTED,
                    font=("Segoe UI", 9))
    style.configure("Section.TLabel", background=PANEL, font=("Segoe UI", 11, "bold"))
    style.configure("Status.TLabel", font=("Segoe UI", 10, "bold"))
    style.configure("TButton", background="#25352e", foreground=TEXT,
                    padding=(12, 6), bordercolor=BORDER, lightcolor=BORDER,
                    darkcolor=BORDER, focuscolor=ACCENT, focusthickness=1)
    style.map("TButton", background=[("disabled", "#202b26"), ("pressed", "#364e40"),
                                    ("active", "#304638")],
              foreground=[("disabled", "#899b90")],
              bordercolor=[("focus", ACCENT)])
    style.configure("Accent.TButton", background=ACCENT, foreground="#102319",
                    font=("Segoe UI", 11, "bold"), padding=(16, 10),
                    bordercolor=ACCENT, lightcolor=ACCENT, darkcolor=ACCENT,
                    focuscolor="#174c30", focusthickness=2)
    style.map("Accent.TButton", background=[("disabled", "#354d40"),
                                           ("pressed", "#7cc99a"), ("active", "#c0f4d2")],
              foreground=[("disabled", "#a6bcad")])
    style.configure("Quiet.TButton", background=BG, foreground=MUTED,
                    padding=(8, 5), borderwidth=0)
    style.map("Quiet.TButton", background=[("active", PANEL)],
              foreground=[("active", TEXT)])
    style.configure("TEntry", fieldbackground=FIELD, foreground=TEXT,
                    insertcolor=TEXT, padding=(9, 6), bordercolor=BORDER,
                    lightcolor=BORDER, darkcolor=BORDER, selectbackground="#3b624c",
                    selectforeground=TEXT)
    style.map("TEntry", bordercolor=[("focus", ACCENT)],
              fieldbackground=[("disabled", "#202a25"), ("readonly", FIELD)],
              foreground=[("disabled", "#9aaa9f"), ("readonly", TEXT)])
    style.configure("TCombobox", fieldbackground=FIELD, background="#25352e",
                    foreground=TEXT, arrowcolor=ACCENT, padding=(9, 5), arrowsize=14,
                    bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER,
                    selectbackground=FIELD, selectforeground=TEXT)
    style.map("TCombobox", fieldbackground=[("disabled", "#202a25"), ("readonly", FIELD)],
              foreground=[("disabled", "#9aaa9f"), ("readonly", TEXT)],
              selectbackground=[("readonly", FIELD)], selectforeground=[("readonly", TEXT)],
              bordercolor=[("focus", ACCENT)], background=[("active", "#304638")],
              arrowcolor=[("disabled", "#899b90")])
    style.layout("Segment.TRadiobutton", style.layout("TButton"))
    style.configure("Segment.TRadiobutton", font=("Segoe UI", 10, "bold"),
                    background=FIELD, foreground=MUTED, padding=(12, 6),
                    bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER,
                    focuscolor=ACCENT, focusthickness=1, anchor="center")
    style.map("Segment.TRadiobutton",
              background=[("disabled", "#202a25"), ("selected", "#304b39"),
                          ("active", "#24392d")],
              foreground=[("disabled", "#899b90"), ("selected", "#c9f5d8"),
                          ("active", TEXT)],
              bordercolor=[("focus", ACCENT), ("selected", "#5c8c69")])
    style.configure("TCheckbutton", background=PANEL, foreground=TEXT,
                    focuscolor=ACCENT, padding=(4, 4), indicatormargin=(0, 0, 7, 0))
    style.map("TCheckbutton", background=[("active", PANEL)],
              foreground=[("disabled", "#9aaa9f")],
              indicatorbackground=[("disabled", "#2d3d32"), ("selected", ACCENT),
                                   ("!selected", FIELD)],
              indicatorforeground=[("selected", "#102319")])
    for name, color, background in (
        ("Neutral", MUTED, "#23312a"),
        ("Success", ACCENT, "#243d2d"),
        ("Waiting", "#edce91", "#3a3424"),
        ("Error", "#f1aaa0", "#402c29"),
    ):
        style.configure(f"{name}.Badge.TLabel", background=background,
                        foreground=color, font=("Segoe UI", 8, "bold"), padding=(9, 5))
    style.configure("Vertical.TScrollbar", background="#34483b", troughcolor=FIELD,
                    bordercolor=FIELD, arrowcolor=MUTED, arrowsize=10)
    root.option_add("*TCombobox*Listbox.background", FIELD)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", "#3b624c")
    root.option_add("*TCombobox*Listbox.selectForeground", TEXT)
    root.option_add("*TCombobox*Listbox.font", ("Segoe UI", 10))


class _Forest(tk.Canvas):
    """Deterministic, resolution independent artwork with no file dependencies."""

    def __init__(self, parent):
        super().__init__(parent, bg="#0b1511", highlightthickness=0, width=254)
        self.bind("<Configure>", self._draw)

    def _draw(self, event):
        width, height = event.width, event.height
        self.delete("all")
        scale = width / 254
        rng = random.Random(41)
        for y in range(0, height, 4):
            glow = max(0, 1 - abs(y / height - .34) * 2.4)
            color = "#%02x%02x%02x" % (int(11 + 12 * glow), int(21 + 18 * glow),
                                       int(17 + 12 * glow))
            self.create_rectangle(0, y, width, y + 4, fill=color, outline="")
        moon_x, moon_y = width * .69, height * .34
        for radius, color in ((44, "#223a2b"), (35, "#304835"), (25, "#536c4b"),
                              (21, "#c3d2a0")):
            radius *= scale
            self.create_oval(moon_x - radius, moon_y - radius, moon_x + radius,
                             moon_y + radius, fill=color, outline="")
        for _ in range(28):
            x, y = rng.uniform(16, width - 16), rng.uniform(height * .2, height * .52)
            self.create_oval(x, y, x + 1, y + 1, fill="#70826a", outline="")
        for layer, color in ((0, "#24392a"), (1, "#172c20"), (2, "#0c1e15"),
                              (3, "#09150f")):
            for index in range(9):
                x = (index / 8 * width) + rng.uniform(-20, 20) * scale
                top = height * rng.uniform(.39 + layer * .018, .64)
                base = height * (.82 + layer * .065)
                tree_width = rng.uniform(16, 33) * scale * (1 + layer * .16)
                self._tree(x, top, base, tree_width, color)
        for band in range(3):
            y = height * (.73 + band * .075)
            self.create_polygon(0, y + 9, width * .25, y - 8, width * .55, y + 15,
                                width, y - 12, width, y + 45, 0, y + 45,
                                smooth=True, fill=("#17291d", "#112218", "#0b1911")[band])
        self.create_polygon(width * .51, height, width * .67, height * .76,
                            width * .61, height * .76, width * .26, height,
                            fill="#213024", smooth=True)
        self.create_line(24 * scale, 44, 49 * scale, 44, fill=ACCENT, width=2)
        self.create_text(24 * scale, 73, anchor="nw", text="SLENDER", fill=TEXT,
                         font=("Segoe UI", -round(37 * scale), "bold"))
        self.create_text(27 * scale, 121, anchor="nw", text="T H E   A R R I V A L",
                          fill="#b1c3ad", font=("Segoe UI", -round(12 * scale)))
        self.create_text(26 * scale, 153, anchor="nw", text="К О О П Е Р А Т И В",
                          fill=ACCENT, font=("Segoe UI", -round(11 * scale), "bold"))
        self.create_text(24 * scale, height - 149, anchor="nw", text="Вместе\nв темноту.",
                          fill=TEXT, font=("Segoe UI", -round(31 * scale), "bold"))
        self.create_text(26 * scale, height - 57, anchor="nw", text="ДВА ИГРОКА. ОДНА ИСТОРИЯ.",
                          fill="#9bb19c", font=("Segoe UI", -round(11 * scale)))

    def _tree(self, x, top, base, width, color):
        self.create_rectangle(x - width * .045, top, x + width * .045, base,
                              fill=color, outline="")
        for branch in range(7):
            fraction = branch / 7
            y = top + (base - top) * fraction * .8
            spread = width * (.14 + fraction)
            self.create_polygon(x, y, x - spread, y + (base - top) * .21,
                                x - spread * .36, y + (base - top) * .18,
                                x, y + (base - top) * .26,
                                x + spread * .36, y + (base - top) * .18,
                                x + spread, y + (base - top) * .21,
                                fill=color, outline="")


def _card(parent, row):
    card = ttk.Frame(parent, style="Card.TFrame", padding=(14, 8))
    card.grid(row=row, column=0, sticky="ew", pady=(0, 8))
    card.columnconfigure(0, weight=1)
    return card


def build_launcher(app):
    """Build the widget contract used by Launcher without starting any work."""
    root = app.root
    root.title("Slender: The Arrival — Co-op Launcher")
    width = max(760, min(1060, root.winfo_screenwidth() - 80))
    height = max(560, min(820, root.winfo_screenheight() - 100))
    root.geometry(f"{width}x{height}")
    root.minsize(760, 560)
    root.configure(background=BG)
    _configure_styles(root)
    root.columnconfigure(1, weight=1)
    root.rowconfigure(0, weight=1)

    sidebar = _Forest(root)
    sidebar.grid(row=0, column=0, sticky="ns")
    viewport = ttk.Frame(root)
    viewport.grid(row=0, column=1, sticky="nsew")
    viewport.columnconfigure(0, weight=1)
    viewport.rowconfigure(0, weight=1)
    app.content_canvas = tk.Canvas(viewport, background=BG, highlightthickness=0,
                                   width=700, height=700, takefocus=False)
    app.content_canvas.grid(row=0, column=0, sticky="nsew")
    content_scroll = ttk.Scrollbar(viewport, orient="vertical", command=app.content_canvas.yview)
    content_scroll.grid(row=0, column=1, sticky="ns")
    app.content_canvas.configure(yscrollcommand=content_scroll.set)
    content = ttk.Frame(app.content_canvas, padding=(24, 17, 24, 13))
    content_window = app.content_canvas.create_window(0, 0, window=content, anchor="nw")
    content.columnconfigure(0, weight=1)
    content.rowconfigure(7, weight=1)

    def fit_content(_event=None):
        width = app.content_canvas.winfo_width()
        height = app.content_canvas.winfo_height()
        needed = content.winfo_reqheight()
        app.content_canvas.itemconfigure(content_window, width=width, height=max(height, needed))
        app.content_canvas.configure(scrollregion=(0, 0, width, max(height, needed)))
        if needed > height:
            content_scroll.grid()
        else:
            content_scroll.grid_remove()
            app.content_canvas.yview_moveto(0)

    content.bind("<Configure>", fit_content, add="+")
    app.content_canvas.bind("<Configure>", fit_content, add="+")

    def scroll_content(event):
        if content.winfo_reqheight() <= app.content_canvas.winfo_height():
            return
        if event.widget.winfo_class() in ("Text", "TCombobox"):
            return
        app.content_canvas.yview_scroll(-int(event.delta / 120), "units")
        return "break"

    def reveal_focus(event):
        widget = event.widget
        if not str(widget).startswith(str(content) + "."):
            return
        top = widget.winfo_rooty() - app.content_canvas.winfo_rooty()
        bottom = top + widget.winfo_height()
        visible = app.content_canvas.winfo_height()
        total = max(visible, content.winfo_height())
        current = app.content_canvas.yview()[0] * total
        if top < 0:
            app.content_canvas.yview_moveto(max(0, current + top - 8) / total)
        elif bottom > visible:
            app.content_canvas.yview_moveto((current + bottom - visible + 8) / total)

    root.bind("<MouseWheel>", scroll_content, add="+")
    root.bind("<FocusIn>", reveal_focus, add="+")

    header = ttk.Frame(content)
    header.grid(row=0, sticky="ew", pady=(0, 9))
    header.columnconfigure(0, weight=1)
    ttk.Label(header, text="Ночь лучше делить на двоих", style="Muted.TLabel").grid(row=0, sticky="w")
    ttk.Label(header, text="Кооператив", style="Title.TLabel").grid(row=1, sticky="w")
    app.connection_badge = ttk.Label(header, textvariable=app.connection_label,
                                      style="Neutral.Badge.TLabel")
    app.connection_badge.grid(row=1, column=1, sticky="e", padx=(12, 0))

    installation = _card(content, 1)
    ttk.Label(installation, text="01  /  Игра", style="Section.TLabel").grid(row=0, sticky="w")
    app.game_badge = ttk.Label(installation, textvariable=app.game_state,
                               style="Neutral.Badge.TLabel")
    app.game_badge.grid(row=0, column=1, sticky="e", pady=(0, 5))
    game_row = ttk.Frame(installation, style="Card.TFrame", borderwidth=0)
    game_row.grid(row=1, columnspan=2, sticky="ew")
    game_row.columnconfigure(0, weight=1)
    app.game_entry = ttk.Entry(game_row, textvariable=app.game, width=20)
    app.game_entry.grid(row=0, column=0, sticky="ew", padx=(0, 8))
    app.browse_button = ttk.Button(game_row, text="Выбрать…", command=app.browse)
    app.browse_button.grid(row=0, column=1)
    app.check_button = ttk.Button(game_row, text="Проверить", command=app.check_game)
    app.check_button.grid(row=0, column=2, padx=(8, 0))
    game_hint = ttk.Label(installation, text="Укажите SlenderTheArrival.exe или папку игры с UE4SS 4.0.0.",
                          style="Caption.TLabel")
    game_hint.grid(row=2, columnspan=2, sticky="w", pady=(5, 0))

    network = _card(content, 2)
    ttk.Label(network, text="02  /  Ваша комната", style="Section.TLabel").grid(row=0, sticky="w", pady=(0, 7))
    roles = ttk.Frame(network, style="Card.TFrame", borderwidth=0)
    roles.grid(row=1, sticky="ew", pady=(0, 8))
    roles.columnconfigure((0, 1), weight=1, uniform="roles")
    app.host_radio = ttk.Radiobutton(roles, text="Создать комнату", variable=app.role,
                                     value="host", command=app._mode_changed,
                                     style="Segment.TRadiobutton")
    app.host_radio.grid(row=0, column=0, sticky="ew", padx=(0, 3))
    app.guest_radio = ttk.Radiobutton(roles, text="Подключиться к другу", variable=app.role,
                                      value="guest", command=app._mode_changed,
                                      style="Segment.TRadiobutton")
    app.guest_radio.grid(row=0, column=1, sticky="ew", padx=(3, 0))

    app.host_panel = ttk.Frame(network, style="Card.TFrame", borderwidth=0)
    app.host_panel.grid(row=2, column=0, sticky="ew")
    app.host_panel.columnconfigure(0, weight=1)
    ttk.Label(app.host_panel, text="Ваш адрес в общей сети", style="Caption.TLabel").grid(row=0, sticky="w")
    app.bind_box = ttk.Combobox(app.host_panel, textvariable=app.bind, width=20)
    app.bind_box.grid(row=1, column=0, sticky="ew", padx=(0, 8), pady=(3, 6))
    app.refresh_button = ttk.Button(app.host_panel, text="Обновить", command=app.refresh_addresses)
    app.refresh_button.grid(row=1, column=1, pady=(3, 6), sticky="ew")
    ttk.Label(app.host_panel, text="Код приглашения · появится после создания комнаты",
              style="Caption.TLabel").grid(row=2, columnspan=2, sticky="w")
    app.invite_entry = ttk.Entry(app.host_panel, textvariable=app.invitation, state="readonly",
                                 font=("Consolas", 10), width=20)
    app.invite_entry.grid(row=3, column=0, sticky="ew", padx=(0, 8), pady=(3, 0))
    app.copy_button = ttk.Button(app.host_panel, text="Копировать код", command=app.copy_code, state="disabled")
    app.copy_button.grid(row=3, column=1, sticky="ew", pady=(3, 0))

    app.guest_panel = ttk.Frame(network, style="Card.TFrame", borderwidth=0)
    app.guest_panel.grid(row=2, column=0, sticky="ew")
    app.guest_panel.columnconfigure(0, weight=1)
    ttk.Label(app.guest_panel, text="Код приглашения от друга", style="Caption.TLabel").grid(row=0, sticky="w")
    app.code_entry = ttk.Entry(app.guest_panel, textvariable=app.code, font=("Consolas", 10), width=20)
    app.code_entry.grid(row=1, column=0, sticky="ew", padx=(0, 8), pady=(3, 6))
    app.paste_button = ttk.Button(app.guest_panel, text="Вставить", command=app.paste_code)
    app.paste_button.grid(row=1, column=1, pady=(3, 6), sticky="ew")
    ttk.Label(app.guest_panel, text="Ваш адрес · обычно определяется автоматически",
              style="Caption.TLabel").grid(row=2, columnspan=2, sticky="w")
    app.guest_bind_box = ttk.Combobox(app.guest_panel, textvariable=app.guest_bind, width=20)
    app.guest_bind_box.grid(row=3, columnspan=2, sticky="ew", pady=(3, 0))
    network_hint = ttk.Label(network, text="Оба игрока должны быть в одной сети ZeroTier или LAN.",
                             style="Caption.TLabel")
    network_hint.grid(row=3, sticky="w", pady=(8, 0))

    options = _card(content, 3)
    options.columnconfigure(0, weight=1)
    ttk.Label(options, text="Глава", style="Caption.TLabel").grid(row=0, column=0, sticky="w")
    ttk.Label(options, text="Порт комнаты", style="Caption.TLabel").grid(row=0, column=1, sticky="w", padx=(14, 0))
    app.chapter_box = ttk.Combobox(options, textvariable=app.chapter, values=list(CHAPTERS.values()),
                                  state="readonly", width=20)
    app.chapter_box.grid(row=1, column=0, sticky="ew", pady=(3, 0))
    app.port_entry = ttk.Entry(options, textvariable=app.port, width=7)
    app.port_entry.grid(row=1, column=1, sticky="ew", padx=(14, 0), pady=(3, 0))
    app.window_check = ttk.Checkbutton(options, text="В окне", variable=app.windowed)
    app.window_check.grid(row=1, column=2, padx=(14, 0), pady=(3, 0))

    actions = ttk.Frame(content)
    actions.grid(row=4, sticky="ew", pady=(0, 9))
    actions.columnconfigure(0, weight=1)
    app.start_button = ttk.Button(actions, text="Создать комнату", command=app.start, style="Accent.TButton")
    app.start_button.grid(row=0, column=0, sticky="ew", padx=(0, 9))
    app.stop_button = ttk.Button(actions, text="Остановить", command=app.stop, state="disabled")
    app.stop_button.grid(row=0, column=1, sticky="ns")

    status_label = ttk.Label(content, textvariable=app.status, style="Status.TLabel", wraplength=680)
    status_label.grid(row=5, sticky="w", pady=(0, 2))
    network_label = ttk.Label(content, textvariable=app.network, style="Muted.TLabel", wraplength=680)
    network_label.grid(row=6, sticky="w", pady=(0, 7))
    journal = ttk.Frame(content)
    journal.grid(row=7, sticky="nsew")
    journal.columnconfigure(0, weight=1)
    journal.rowconfigure(1, weight=1)
    ttk.Label(journal, text="ЖУРНАЛ СОБЫТИЙ", style="Muted.TLabel").grid(row=0, sticky="w", pady=(0, 5))
    app.log = tk.Text(journal, height=3, width=20, bg=FIELD, fg=MUTED, insertbackground=TEXT,
                      relief="flat", font=("Consolas", 9), wrap="word", state="disabled",
                      padx=10, pady=7, highlightthickness=1, highlightbackground=BORDER,
                      highlightcolor=ACCENT, selectbackground="#3b624c", selectforeground=TEXT)
    app.log.grid(row=1, column=0, sticky="nsew")
    scroll = ttk.Scrollbar(journal, orient="vertical", command=app.log.yview)
    scroll.grid(row=1, column=1, sticky="ns")
    app.log.configure(yscrollcommand=scroll.set)

    app.footer = ttk.Frame(content)
    app.footer.grid(row=8, sticky="ew", pady=(7, 0))
    app.footer.columnconfigure(2, weight=1)
    ttk.Button(app.footer, text="Открыть логи", command=app.open_logs, style="Quiet.TButton").grid(row=0, column=0, sticky="w")
    ttk.Button(app.footer, text="Как подключиться", command=app.help, style="Quiet.TButton").grid(row=0, column=1, sticky="w", padx=(4, 0))
    saved_label = ttk.Label(app.footer, text="Настройки сохраняются", style="Muted.TLabel")
    saved_label.grid(row=0, column=2, sticky="e", padx=(8, 0))
    app.inputs = [
        app.game_entry, app.browse_button, app.check_button, app.host_radio,
        app.guest_radio, app.bind_box, app.refresh_button, app.code_entry,
        app.paste_button, app.guest_bind_box, app.port_entry, app.window_check,
    ]

    if app.role.get() == "host":
        app.guest_panel.grid_remove()
    else:
        app.host_panel.grid_remove()
    wrapped = (game_hint, network_hint, status_label, network_label)
    previous_width = [None]

    def resize(event):
        if event.widget is not root or event.width == previous_width[0]:
            return
        previous_width[0] = event.width
        if event.width < 980:
            sidebar.grid_remove()
        else:
            sidebar.grid()
        available = event.width - (254 if event.width >= 980 else 0) - 48
        for label in wrapped:
            label.configure(wraplength=max(300, available - 30))
        footer_needed = saved_label.winfo_reqwidth() + 24 + sum(
            widget.winfo_reqwidth() for widget in app.footer.winfo_children()
            if widget is not saved_label
        )
        if available < footer_needed + 16:
            saved_label.grid_remove()
        else:
            saved_label.grid()

    root.bind("<Configure>", resize, add="+")
