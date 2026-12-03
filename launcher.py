"""Desktop launcher for Slender: The Arrival co-op. Requires only Python 3.10+ and Tk."""

from datetime import datetime
import os
from pathlib import Path
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from launcher_core import (
    CHAPTERS, DATA_DIR, SETTINGS_PATH, Session, SessionOptions, Settings,
    load_settings, local_addresses, save_settings, validate_game,
)
from lobby import DEFAULT_PORT, Invitation


BG = "#14171c"
PANEL = "#1d222a"
TEXT = "#e9edf2"
MUTED = "#a8b4c4"
ACCENT = "#8ee5bc"


class Launcher:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.events = queue.Queue()
        self.session = None
        self.session_path = None
        self.closing = False
        self.addresses = {}
        settings = load_settings()
        self.game = tk.StringVar(value=settings.game)
        self.role = tk.StringVar(value=settings.role)
        self.bind = tk.StringVar(value=settings.bind)
        self.guest_bind = tk.StringVar(value="Автоматически")
        self.port = tk.StringVar(value=str(settings.port))
        self.chapter = tk.StringVar(value=CHAPTERS[settings.chapter])
        self.windowed = tk.BooleanVar(value=settings.windowed)
        self.code = tk.StringVar()
        self.invitation = tk.StringVar()
        self.status = tk.StringVar(value="Выберите игру и создайте комнату или подключитесь к другу.")
        self.network = tk.StringVar(value="Связь: не установлена")
        self._build()
        self._mode_changed()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(75, self._drain)
        self.refresh_addresses()

    def _build(self) -> None:
        self.root.title("Slender: The Arrival — Co-op Launcher")
        self.root.geometry("820x790")
        self.root.minsize(760, 750)
        self.root.configure(bg=BG)
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(".", font=("Segoe UI", 10), background=BG, foreground=TEXT)
        style.configure("TFrame", background=BG)
        style.configure("TLabel", background=BG)
        style.configure("Muted.TLabel", foreground=MUTED)
        style.configure("Title.TLabel", font=("Segoe UI", 23, "bold"))
        style.configure("Section.TLabel", font=("Segoe UI", 11, "bold"))
        style.configure("TButton", padding=(12, 7), background=PANEL, foreground=TEXT)
        style.map("TButton", background=[("active", "#344154"), ("disabled", PANEL)], foreground=[("disabled", "#748193")])
        style.configure("Accent.TButton", background=ACCENT, foreground="#10231c", font=("Segoe UI", 11, "bold"))
        style.map("Accent.TButton", background=[("active", "#b0f5d3"), ("disabled", "#35443e")], foreground=[("disabled", "#8a9c93")])
        style.configure("TEntry", fieldbackground=PANEL, foreground=TEXT, insertcolor=TEXT, padding=6)
        style.map("TEntry", fieldbackground=[("readonly", PANEL), ("disabled", "#20252c")], foreground=[("readonly", TEXT)])
        style.configure("TCombobox", fieldbackground=PANEL, background=PANEL, foreground=TEXT, padding=5, arrowsize=16)
        style.map("TCombobox", fieldbackground=[("readonly", PANEL)], foreground=[("readonly", TEXT)])
        style.configure("TRadiobutton", background=BG, foreground=TEXT, padding=(0, 7))
        style.map("TRadiobutton", background=[("active", BG)])
        style.configure("TCheckbutton", background=BG, foreground=TEXT)
        style.map("TCheckbutton", background=[("active", BG)])
        frame = ttk.Frame(self.root, padding=(28, 20))
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(0, weight=1)
        ttk.Label(frame, text="SLENDER / CO-OP", style="Title.TLabel").grid(row=0, sticky="w")
        ttk.Label(frame, text="THE ARRIVAL  ·  2 ИГРОКА  ·  UE4SS", style="Muted.TLabel").grid(row=1, sticky="w", pady=(0, 16))
        ttk.Label(frame, text="1. Игра", style="Section.TLabel").grid(row=2, sticky="w")
        game_row = ttk.Frame(frame)
        game_row.grid(row=3, sticky="ew", pady=(6, 3))
        game_row.columnconfigure(0, weight=1)
        self.game_entry = ttk.Entry(game_row, textvariable=self.game)
        self.game_entry.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        self.browse_button = ttk.Button(game_row, text="Выбрать…", command=self.browse)
        self.browse_button.grid(row=0, column=1)
        self.check_button = ttk.Button(game_row, text="Проверить", command=self.check_game)
        self.check_button.grid(row=0, column=2, padx=(8, 0))
        ttk.Label(frame, text="Папка с SlenderTheArrival.exe. UE4SS 4.0.0 должен быть установлен.", style="Muted.TLabel").grid(row=4, sticky="w")
        ttk.Label(frame, text="2. Сетевая игра", style="Section.TLabel").grid(row=5, sticky="w", pady=(16, 0))
        roles = ttk.Frame(frame)
        roles.grid(row=6, sticky="ew")
        self.host_radio = ttk.Radiobutton(roles, text="Создать комнату (хост)", variable=self.role, value="host", command=self._mode_changed)
        self.host_radio.pack(side="left", padx=(0, 30))
        self.guest_radio = ttk.Radiobutton(roles, text="Подключиться к другу", variable=self.role, value="guest", command=self._mode_changed)
        self.guest_radio.pack(side="left")
        self.host_panel = ttk.Frame(frame)
        self.host_panel.grid(row=7, sticky="ew", pady=(0, 8))
        self.host_panel.columnconfigure(0, weight=1)
        ttk.Label(self.host_panel, text="Мой IPv4 / интерфейс", style="Muted.TLabel").grid(row=0, sticky="w")
        self.bind_box = ttk.Combobox(self.host_panel, textvariable=self.bind)
        self.bind_box.grid(row=1, column=0, sticky="ew", padx=(0, 8), pady=(4, 6))
        self.refresh_button = ttk.Button(self.host_panel, text="Обновить", command=self.refresh_addresses)
        self.refresh_button.grid(row=1, column=1, pady=(4, 6))
        ttk.Label(self.host_panel, text="Код для второго игрока появится после создания комнаты.", style="Muted.TLabel").grid(row=2, columnspan=2, sticky="w")
        invite_row = ttk.Frame(self.host_panel)
        invite_row.grid(row=3, columnspan=2, sticky="ew", pady=(5, 0))
        invite_row.columnconfigure(0, weight=1)
        self.invite_entry = ttk.Entry(invite_row, textvariable=self.invitation, state="readonly", font=("Consolas", 10))
        self.invite_entry.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        self.copy_button = ttk.Button(invite_row, text="Копировать код", command=self.copy_code, state="disabled")
        self.copy_button.grid(row=0, column=1)
        self.guest_panel = ttk.Frame(frame)
        self.guest_panel.grid(row=7, sticky="ew", pady=(0, 8))
        self.guest_panel.columnconfigure(0, weight=1)
        ttk.Label(self.guest_panel, text="Код приглашения от хоста", style="Muted.TLabel").grid(row=0, sticky="w")
        self.code_entry = ttk.Entry(self.guest_panel, textvariable=self.code, font=("Consolas", 10))
        self.code_entry.grid(row=1, column=0, sticky="ew", padx=(0, 8), pady=(4, 6))
        self.paste_button = ttk.Button(self.guest_panel, text="Вставить", command=self.paste_code)
        self.paste_button.grid(row=1, column=1, pady=(4, 6))
        ttk.Label(self.guest_panel, text="Мой интерфейс (обычно определяется автоматически)", style="Muted.TLabel").grid(row=2, columnspan=2, sticky="w")
        self.guest_bind_box = ttk.Combobox(self.guest_panel, textvariable=self.guest_bind)
        self.guest_bind_box.grid(row=3, columnspan=2, sticky="ew", pady=(5, 0))
        info = "На обоих ПК подключитесь к одной сети ZeroTier или LAN. Код приглашения работает внутри этой сети."
        ttk.Label(frame, text=info, wraplength=740, style="Muted.TLabel").grid(row=8, sticky="w", pady=(2, 12))
        options = ttk.Frame(frame)
        options.grid(row=9, sticky="ew", pady=(0, 14))
        ttk.Label(options, text="Глава:").pack(side="left", padx=(0, 8))
        self.chapter_box = ttk.Combobox(options, textvariable=self.chapter, values=list(CHAPTERS.values()), state="readonly", width=20)
        self.chapter_box.pack(side="left")
        ttk.Label(options, text="UDP хоста:").pack(side="left", padx=(16, 7))
        self.port_entry = ttk.Entry(options, textvariable=self.port, width=7)
        self.port_entry.pack(side="left")
        self.window_check = ttk.Checkbutton(options, text="В окне", variable=self.windowed)
        self.window_check.pack(side="left", padx=(16, 0))
        ttk.Label(frame, text="Главу выбирает хост; у гостя она определяется из кода приглашения.", style="Muted.TLabel").grid(row=10, sticky="w", pady=(0, 14))
        buttons = ttk.Frame(frame)
        buttons.grid(row=11, sticky="ew")
        buttons.columnconfigure(0, weight=1)
        self.start_button = ttk.Button(buttons, text="Создать комнату", command=self.start, style="Accent.TButton")
        self.start_button.grid(row=0, column=0, sticky="ew", padx=(0, 10))
        self.stop_button = ttk.Button(buttons, text="Остановить", command=self.stop, state="disabled")
        self.stop_button.grid(row=0, column=1)
        ttk.Label(frame, textvariable=self.status, wraplength=740, style="Section.TLabel").grid(row=12, sticky="w", pady=(16, 3))
        ttk.Label(frame, textvariable=self.network, style="Muted.TLabel").grid(row=13, sticky="w", pady=(0, 8))
        self.log = tk.Text(frame, height=5, bg=PANEL, fg=MUTED, relief="flat", font=("Consolas", 9), wrap="word", state="disabled", padx=10, pady=8)
        self.log.grid(row=14, sticky="nsew")
        frame.rowconfigure(14, weight=1)
        footer = ttk.Frame(frame)
        footer.grid(row=15, sticky="ew", pady=(10, 0))
        ttk.Button(footer, text="Открыть логи", command=self.open_logs).pack(side="left")
        ttk.Button(footer, text="Как подключиться", command=self.help).pack(side="left", padx=(8, 0))
        ttk.Label(footer, text="Настройки сохраняются автоматически", style="Muted.TLabel").pack(side="right")
        self.inputs = [
            self.game_entry, self.browse_button, self.check_button, self.host_radio,
            self.guest_radio, self.bind_box, self.refresh_button, self.code_entry,
            self.paste_button, self.guest_bind_box, self.port_entry, self.window_check,
        ]

    def _mode_changed(self) -> None:
        host = self.role.get() == "host"
        self.host_panel.grid() if host else self.host_panel.grid_remove()
        self.guest_panel.grid_remove() if host else self.guest_panel.grid()
        self.start_button.configure(text="Создать комнату" if host else "Подключиться")
        self.port_entry.configure(state="normal" if host else "disabled")
        self.chapter_box.configure(state="readonly" if host else "disabled")

    def browse(self) -> None:
        path = filedialog.askopenfilename(
            parent=self.root, title="Выберите SlenderTheArrival.exe",
            filetypes=[("Slender: The Arrival", "SlenderTheArrival.exe"), ("Приложения", "*.exe")],
        )
        if path:
            self.game.set(str(Path(path).parent))
            self.check_game()

    def check_game(self) -> None:
        try:
            game = validate_game(self.game.get())
            self.game.set(str(game))
            self.status.set("Игра и UE4SS найдены. Можно запускать кооператив.")
        except (OSError, ValueError) as error:
            messagebox.showerror("Проверка игры", str(error), parent=self.root)

    def refresh_addresses(self) -> None:
        self.refresh_button.configure(state="disabled")

        def discover() -> None:
            try:
                self.events.put(("addresses", local_addresses()))
            except Exception as error:
                self.events.put(("log", f"Не удалось получить интерфейсы: {error}"))
                self.events.put(("addresses", [("127.0.0.1", "Только этот компьютер")]))

        threading.Thread(target=discover, daemon=True).start()

    def _selected_address(self, value: str) -> str:
        value = value.strip()
        return self.addresses.get(value, value)

    def start(self) -> None:
        if self.session:
            return
        try:
            game = validate_game(self.game.get())
            role = self.role.get()
            try:
                port = int(self.port.get())
            except ValueError:
                if role == "host":
                    raise ValueError("Введите числовой UDP-порт хоста от 1 до 65535.") from None
                port = DEFAULT_PORT
            if role == "guest" and not 1 <= port <= 65535:
                port = DEFAULT_PORT
            if not 1 <= port <= 65535:
                raise ValueError("UDP-порт должен быть от 1 до 65535.")
            bind = self._selected_address(self.bind.get()) if role == "host" else self._selected_address(self.guest_bind.get())
            if bind == "Автоматически":
                bind = ""
            if role == "guest":
                invitation = Invitation.decode(self.code.get())
                self.chapter.set(CHAPTERS[invitation.chapter])
            chapter = next(key for key, name in CHAPTERS.items() if name == self.chapter.get())
            settings = Settings(str(game), self._selected_address(self.bind.get()), port, role, chapter, self.windowed.get())
            save_settings(settings)
            options = SessionOptions(game, role, bind, port, self.code.get().strip(), chapter, self.windowed.get())
        except (OSError, ValueError) as error:
            messagebox.showerror("Запуск кооператива", str(error), parent=self.root)
            return
        self.invitation.set("")
        self.network.set("Связь: ожидание")
        self.session_path = None
        self.session = Session(options, lambda kind, value: self.events.put((kind, value)))
        self._set_busy(True)
        self.session.start()

    def _set_busy(self, busy: bool) -> None:
        for widget in self.inputs:
            widget.configure(state="disabled" if busy else "normal")
        self.chapter_box.configure(state="disabled" if busy else "readonly")
        self.start_button.configure(state="disabled" if busy else "normal")
        self.stop_button.configure(state="normal" if busy else "disabled")
        if not busy:
            self.copy_button.configure(state="disabled")
            self._mode_changed()

    def stop(self) -> None:
        if self.session:
            self.status.set("Завершение сессии…")
            self.stop_button.configure(state="disabled")
            self.session.cancel()

    def copy_code(self) -> None:
        if self.invitation.get():
            self.root.clipboard_clear()
            self.root.clipboard_append(self.invitation.get())
            self._append_log("Код приглашения скопирован.")

    def paste_code(self) -> None:
        try:
            self.code.set(self.root.clipboard_get().strip())
        except tk.TclError:
            messagebox.showinfo("Код приглашения", "В буфере обмена нет текста.", parent=self.root)

    def open_logs(self) -> None:
        path = Path(self.session_path) if self.session_path else DATA_DIR / "sessions"
        try:
            path.mkdir(parents=True, exist_ok=True)
            os.startfile(path)
        except OSError as error:
            messagebox.showerror("Логи", str(error), parent=self.root)

    def help(self) -> None:
        messagebox.showinfo(
            "Подключение на двоих",
            "1. На обоих ПК установите одну сборку ремастера и UE4SS 4.0.0.\n"
            "2. Подключите оба ПК к одной сети ZeroTier или LAN.\n"
            "3. Хост выбирает свой IPv4 этой сети и нажимает «Создать комнату».\n"
            "4. Хост копирует код и отправляет другу.\n"
            "5. Друг выбирает «Подключиться к другу», вставляет код и нажимает «Подключиться».\n\n"
            "Гость использует свободный локальный порт; вводить его IP на хосте не нужно. "
            "Игра запускается у обоих после проверки связи.\n\n"
            "Разрешите Python и UDP-порт хоста в брандмауэре. Если связи нет, проверьте "
            "авторизацию обоих ПК в ZeroTier. 127.0.0.1 подходит только для двух окон на одном ПК.\n\n"
            "«Остановить» и закрытие лаунчера завершают запущенную им игру. "
            "Логи сохраняются в папке сессии, профиль игры — между запусками.\n\n"
            f"Настройки: {SETTINGS_PATH}", parent=self.root,
        )

    def _append_log(self, message: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", f"{datetime.now():%H:%M:%S}  {message}\n")
        if int(self.log.index("end-1c").split(".")[0]) > 250:
            self.log.delete("1.0", "51.0")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _drain(self) -> None:
        try:
            while True:
                kind, value = self.events.get_nowait()
                self._handle_event(kind, value)
        except queue.Empty:
            pass
        if self.closing and self.session is None:
            self.root.destroy()
            return
        self.root.after(75, self._drain)

    def _handle_event(self, kind: str, value: object) -> None:
        if kind == "state":
            if not self.closing and (self.session is None or not self.session.stop.is_set()):
                self.status.set(value)
            self._append_log(str(value))
        elif kind == "log":
            self._append_log(str(value))
        elif kind == "session":
            self.session_path = str(value)
            self._append_log(f"Логи: {value}")
        elif kind == "invitation":
            if self.session and not self.session.stop.is_set():
                self.invitation.set(value)
                self.copy_button.configure(state="normal")
        elif kind == "network":
            if self.session and self.session.stop.is_set():
                return
            connected = value == "connected"
            self.network.set("Связь: установлена" if connected else "Связь потеряна — ожидание напарника")
            self._append_log(self.network.get())
            if not connected:
                self.status.set("Напарник пропал. Игра продолжает работать, ожидаем восстановление связи.")
            elif self.session and self.session_path:
                self.status.set("Связь с напарником установлена.")
        elif kind == "error":
            self.status.set("Сессия завершена с ошибкой. Подробности в журнале.")
            self._append_log(str(value))
            if not self.closing:
                messagebox.showerror("Кооператив", str(value), parent=self.root)
        elif kind == "finished":
            self.session = None
            self.invitation.set("")
            self.network.set("Связь: не установлена")
            self._set_busy(False)
            if not value:
                self.status.set("Сессия завершена. Можно создать новую комнату или подключиться.")
        elif kind == "addresses":
            current = self._selected_address(self.bind.get())
            self.addresses = {f"{address}  —  {name}": address for address, name in value}
            labels = list(self.addresses)
            self.bind_box.configure(values=labels)
            self.guest_bind_box.configure(values=["Автоматически", *labels])
            matching = next((label for label, address in self.addresses.items() if address == current), None)
            if matching:
                self.bind.set(matching)
            elif not current:
                self.bind.set(labels[0])
            if self.session is None:
                self.refresh_button.configure(state="normal")

    def close(self) -> None:
        try:
            try:
                port = int(self.port.get())
            except ValueError:
                port = DEFAULT_PORT
            chapter = next(key for key, name in CHAPTERS.items() if name == self.chapter.get())
            save_settings(Settings(
                self.game.get(), self._selected_address(self.bind.get()),
                port if 1 <= port <= 65535 else DEFAULT_PORT,
                self.role.get(), chapter, self.windowed.get(),
            ))
        except OSError as error:
            self._append_log(f"Не удалось сохранить настройки: {error}")
        self.closing = True
        if self.session:
            self.stop()
        else:
            self.root.destroy()


def main() -> None:
    if os.name == "nt":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("SlenderArrivalCoop.Launcher")
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
    root = tk.Tk()
    Launcher(root)
    root.mainloop()


if __name__ == "__main__":
    main()
