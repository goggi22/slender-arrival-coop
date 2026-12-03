"""Desktop launcher for Slender: The Arrival co-op. Requires only Python 3.10+ and Tk."""

from datetime import datetime
import os
from pathlib import Path
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox

from launcher_core import (
    CHAPTERS, DATA_DIR, SETTINGS_PATH, Session, SessionOptions, Settings,
    load_settings, local_addresses, save_settings, validate_game,
)
from lobby import DEFAULT_PORT, Invitation
from launcher_view import build_launcher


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
        self.connection_label = tk.StringVar(value="НЕ ПОДКЛЮЧЕНО")
        self.game_state = tk.StringVar(value="ВЫБЕРИТЕ ИГРУ")
        self._build()
        self.game.trace_add("write", self._game_changed)
        self._game_changed()
        self._mode_changed()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(75, self._drain)
        self.refresh_addresses()

    def _build(self) -> None:
        build_launcher(self)

    def _connection_state(self, text: str, style: str = "Neutral") -> None:
        self.connection_label.set(text)
        self.connection_badge.configure(style=f"{style}.Badge.TLabel")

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
            self._validated_game()
            self.status.set("Игра и UE4SS найдены. Можно запускать кооператив.")
        except (OSError, ValueError) as error:
            self.status.set("Игра не готова к запуску. Проверьте путь и установку UE4SS.")
            messagebox.showerror("Проверка игры", str(error), parent=self.root)

    def _game_changed(self, *_args) -> None:
        if self.status.get() == "Игра и UE4SS найдены. Можно запускать кооператив.":
            self.status.set("Путь игры изменён. Проверьте игру перед запуском.")
        self.game_state.set("НУЖНА ПРОВЕРКА" if self.game.get().strip() else "ВЫБЕРИТЕ ИГРУ")
        self.game_badge.configure(style="Neutral.Badge.TLabel")

    def _validated_game(self) -> Path:
        try:
            game = validate_game(self.game.get())
        except (OSError, ValueError):
            self.game_state.set("НУЖНА ПРОВЕРКА")
            self.game_badge.configure(style="Error.Badge.TLabel")
            raise
        self.game.set(str(game))
        self.game_state.set("ГОТОВО К ЗАПУСКУ")
        self.game_badge.configure(style="Success.Badge.TLabel")
        return game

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
            game = self._validated_game()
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
        self.status.set("Подготовка комнаты…" if role == "host" else "Подключение к хосту…")
        self._connection_state("СОЗДАНИЕ КОМНАТЫ" if role == "host" else "ПОДКЛЮЧЕНИЕ", "Waiting")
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
            self._connection_state("ЗАВЕРШЕНИЕ", "Waiting")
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
                self._connection_state("ОЖИДАНИЕ НАПАРНИКА", "Waiting")
        elif kind == "network":
            if self.session and self.session.stop.is_set():
                return
            connected = value == "connected"
            self._connection_state("НАПАРНИК НА СВЯЗИ" if connected else "СВЯЗЬ ПОТЕРЯНА",
                                   "Success" if connected else "Error")
            self.network.set("Связь: установлена" if connected else "Связь потеряна — ожидание напарника")
            self._append_log(self.network.get())
            if not connected:
                self.status.set("Напарник пропал. Игра продолжает работать, ожидаем восстановление связи.")
            elif self.session and self.session_path:
                self.status.set("Связь с напарником установлена.")
        elif kind == "error":
            self._connection_state("ОШИБКА СЕССИИ", "Error")
            self.status.set("Сессия завершена с ошибкой. Подробности в журнале.")
            self._append_log(str(value))
            if not self.closing:
                messagebox.showerror("Кооператив", str(value), parent=self.root)
        elif kind == "finished":
            self.session = None
            self.invitation.set("")
            self.network.set("Связь: не установлена")
            self._connection_state("ОШИБКА СЕССИИ" if value else "НЕ ПОДКЛЮЧЕНО",
                                   "Error" if value else "Neutral")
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
