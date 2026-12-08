"""Settings and cancellable game sessions shared by the desktop launcher and tests."""

import argparse
import configparser
from dataclasses import dataclass
from datetime import datetime
import json
import os
from pathlib import Path
import queue
import secrets
import socket
import subprocess
import tempfile
import threading
import time
import traceback
from typing import Callable

from game_job import GameJob
from launch_local import prepare_client, start_game, test_loader
from lobby import Cancelled, DEFAULT_PORT, Invitation, join_host, open_channel, route_address, wait_for_guest
from relay import private_ipv4, relay


DATA_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "SlenderArrivalCoop"
SETTINGS_PATH = DATA_DIR / "coop.ini"
CHAPTERS = {"eight-pages": "The Eight Pages", "abyss": "Into the Abyss", "menu": "Главное меню"}


@dataclass(frozen=True)
class Settings:
    game: str = ""
    bind: str = ""
    port: int = DEFAULT_PORT
    role: str = "host"
    chapter: str = "eight-pages"
    windowed: bool = True


def load_settings(path: Path = SETTINGS_PATH) -> Settings:
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read(path, encoding="utf-8")
        section = parser["launcher"]
        port = section.getint("port", DEFAULT_PORT)
        role = section.get("role", "host")
        chapter = section.get("chapter", "eight-pages")
        return Settings(
            game=section.get("game", ""), bind=section.get("bind", ""),
            port=port if 1 <= port <= 65535 else DEFAULT_PORT,
            role=role if role in ("host", "guest") else "host",
            chapter=chapter if chapter in CHAPTERS else "eight-pages",
            windowed=section.getboolean("windowed", True),
        )
    except (OSError, UnicodeError, configparser.Error, KeyError, ValueError):
        return Settings()


def save_settings(settings: Settings, path: Path = SETTINGS_PATH) -> None:
    parser = configparser.ConfigParser(interpolation=None)
    parser["launcher"] = {key: str(value) for key, value in vars(settings).items()}
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(_settings_text(parser), encoding="utf-8")
    temporary.replace(path)


def _settings_text(parser: configparser.ConfigParser) -> str:
    from io import StringIO
    stream = StringIO()
    parser.write(stream)
    return stream.getvalue()


def game_root(value: str) -> Path:
    if not value.strip():
        raise ValueError("Выберите папку игры или SlenderTheArrival.exe.")
    path = Path(value.strip().strip('"')).expanduser().resolve()
    if path.is_file():
        path = path.parent
    for candidate in (path, *list(path.parents)[:4]):
        if (candidate / "SlenderTheArrival.exe").is_file():
            return candidate
    raise ValueError("В выбранной папке нет SlenderTheArrival.exe. Нужен ремастер на Unreal Engine.")


def validate_game(value: str) -> Path:
    game = game_root(value)
    try:
        test_loader(game)
    except FileNotFoundError as error:
        raise ValueError(
            "Игра найдена, но UE4SS установлен не полностью. В Binaries\\Win64 нужны "
            "dwmapi.dll, ue4ss\\UE4SS.dll и ue4ss\\Mods\\shared\\UEHelpers. "
            "Распакуйте UE4SS 4.0.0 целиком.\n" + str(error)
        ) from error
    return game


def local_addresses() -> list[tuple[str, str]]:
    addresses = {}
    if os.name == "nt":
        command = (
            "[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new(); "
            "Get-NetIPAddress -AddressFamily IPv4 -ErrorAction Stop | "
            "Select-Object IPAddress,InterfaceAlias | ConvertTo-Json -Compress"
        )
        try:
            result = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                capture_output=True, encoding="utf-8", timeout=12,
                creationflags=subprocess.CREATE_NO_WINDOW, check=True,
            )
            rows = json.loads(result.stdout)
            for row in rows if isinstance(rows, list) else [rows]:
                try:
                    addresses[private_ipv4(row["IPAddress"])] = row["InterfaceAlias"]
                except argparse.ArgumentTypeError:
                    continue
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, argparse.ArgumentTypeError):
            pass
    try:
        for result in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET, socket.SOCK_DGRAM):
            try:
                addresses.setdefault(private_ipv4(result[4][0]), "Локальная сеть")
            except argparse.ArgumentTypeError:
                pass
    except OSError:
        pass
    addresses.setdefault("127.0.0.1", "Только этот компьютер")
    return sorted(addresses.items(), key=lambda item: (
        item[0].startswith("127."), "zerotier" not in item[1].lower(), item[1], item[0],
    ))


@dataclass(frozen=True)
class SessionOptions:
    game: Path
    role: str
    bind: str = ""
    port: int = DEFAULT_PORT
    code: str = ""
    chapter: str = "eight-pages"
    windowed: bool = True


def stop_game(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    if os.name == "nt":
        result = subprocess.run(
            ["taskkill.exe", "/PID", str(process.pid), "/T", "/F"],
            capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW, timeout=15,
        )
        if result.returncode and process.poll() is None:
            raise RuntimeError("Windows не смог закрыть процесс игры. Закройте окно игры вручную.")
    else:
        process.terminate()
    process.wait(timeout=10)


class Session:
    def __init__(self, options: SessionOptions, notify: Callable[[str, object], None], *, data_dir: Path = DATA_DIR):
        self.options = options
        self.notify = notify
        self.data_dir = data_dir
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._run, name="coop-session", daemon=False)

    def start(self) -> None:
        self.thread.start()

    def cancel(self) -> None:
        self.stop.set()

    def _emit(self, kind: str, value: object) -> None:
        self.notify(kind, value)

    def _run(self) -> None:
        client = None
        channel = None
        relay_thread = None
        log_stream = None
        game_job = None
        failed = False
        relay_errors = queue.Queue()
        try:
            options = self.options
            self._emit("state", "Подготовка игры и мода…")
            game = validate_game(str(options.game))
            invitation = Invitation.decode(options.code) if options.role == "guest" else None
            bind = options.bind or (route_address(invitation.address) if invitation else "")
            if not bind:
                raise ValueError("Выберите IPv4-адрес своего компьютера для хоста.")
            channel = open_channel(bind, options.port if options.role == "host" else 0)
            if invitation is None:
                invitation = Invitation(bind, channel.getsockname()[1], secrets.token_hex(16), options.chapter)
            sessions = self.data_dir / "sessions"
            sessions.mkdir(parents=True, exist_ok=True)
            run = Path(tempfile.mkdtemp(prefix=f"{options.role}-", dir=sessions))
            player = run / options.role
            log_stream = (run / "launcher.log").open("a", encoding="utf-8", buffering=1)
            self._emit("session", str(run))

            def log(message: str) -> None:
                log_stream.write(f"{datetime.now():%H:%M:%S} {message}\n")
                self._emit("log", message)

            chapter_name = invitation.chapter
            chapter = None if chapter_name == "menu" else chapter_name
            prepare_client(test_loader(game), player, chapter)
            if self.stop.is_set():
                raise Cancelled()
            if options.role == "host":
                self._emit("invitation", invitation.encode())
                self._emit("state", "Комната создана. Ожидание второго игрока…")
                log(f"Host listening on {bind}:{invitation.port}")
                peer = wait_for_guest(channel, invitation, self.stop)
            else:
                self._emit("state", "Подключение к хосту…")
                log(f"Connecting to {invitation.address}:{invitation.port}")
                peer = join_host(channel, invitation, self.stop)
            log(f"Peer paired: {peer[0]}:{peer[1]}")
            self._emit("state", "Игрок найден. Проверка двусторонней связи…")
            local = channel.getsockname()

            def run_relay() -> None:
                try:
                    relay(
                        player / "mailbox", local[1], peer[1], local[0], peer[0],
                        channel=channel, stop=self.stop,
                        on_status=lambda status: self._emit("network", status),
                    )
                except Exception as error:
                    relay_errors.put(error)

            relay_thread = threading.Thread(target=run_relay, name="coop-relay", daemon=False)
            relay_thread.start()
            deadline = time.monotonic() + 15
            while not (player / "mailbox/peer.ready").exists():
                self._check_relay(relay_errors, relay_thread)
                if time.monotonic() >= deadline:
                    raise TimeoutError("Рукопожатие не завершено. Проверьте разрешение UDP в брандмауэре обоих ПК.")
                if self.stop.wait(0.1):
                    raise Cancelled()
            if self.stop.is_set():
                raise Cancelled()
            self._emit("state", "Связь установлена. Запуск игры…")
            profile = self.data_dir / "profiles" / options.role
            profile.mkdir(parents=True, exist_ok=True)
            graphics = ["-WINDOWED", "-ResX=1280", "-ResY=720"] if options.windowed else ["-FULLSCREEN"]
            with (run / "game.log").open("w", encoding="utf-8") as output:
                if os.name == "nt":
                    game_job = GameJob()
                client = start_game(game, player, options.role, chapter, graphics, profile=profile, output=output)
                if game_job:
                    game_job.assign(client)
                log(f"Game started (PID {client.pid}), chapter={chapter_name}")
                self._emit("state", "Игра запущена — связь установлена")
                while client.poll() is None or (game_job is not None and game_job.active_count()):
                    self._check_relay(relay_errors, relay_thread)
                    if self.stop.wait(0.2):
                        raise Cancelled()
            if client.returncode:
                raise RuntimeError(f"Игра завершилась с кодом {client.returncode}. Логи: {run}")
            log("Game closed normally.")
        except Cancelled:
            self._emit("log", "Сессия остановлена.")
        except Exception as error:
            failed = True
            message = friendly_error(error)
            if log_stream:
                traceback.print_exc(file=log_stream)
            self._emit("error", message)
        finally:
            self.stop.set()
            if game_job is not None:
                try:
                    game_job.terminate_and_wait()
                except OSError as error:
                    failed = True
                    self._emit("error", str(error))
                finally:
                    game_job.close()
            if client is not None:
                try:
                    stop_game(client)
                except (OSError, RuntimeError, subprocess.SubprocessError) as error:
                    failed = True
                    self._emit("error", str(error))
            if relay_thread is not None:
                relay_thread.join(timeout=5)
            if channel is not None:
                channel.close()
            if log_stream:
                log_stream.write("Session cleanup complete.\n")
                log_stream.close()
            self._emit("finished", failed)

    def _check_relay(self, errors: queue.Queue, worker: threading.Thread) -> None:
        if self.stop.is_set():
            raise Cancelled()
        try:
            failure = errors.get_nowait()
        except queue.Empty:
            failure = None
        if failure is not None:
            raise RuntimeError(f"Сетевой ретранслятор остановился: {failure}") from failure
        if not worker.is_alive():
            raise RuntimeError("Сетевой ретранслятор остановился.")


def friendly_error(error: Exception) -> str:
    code = getattr(error, "winerror", None)
    if code == 10048:
        return "UDP-порт уже занят. Закройте другую сессию или выберите другой порт в параметрах хоста."
    if code == 10049:
        return "Выбранный IPv4 больше не принадлежит этому ПК. Обновите список адресов и проверьте ZeroTier."
    if code == 10013:
        return "Windows запретила сетевое соединение. Проверьте брандмауэр и разрешения Python."
    return str(error)
