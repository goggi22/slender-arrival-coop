"""Check a co-op invitation and UDP path without starting the game."""

import argparse
from dataclasses import dataclass
import math
import secrets
import select
import socket
import statistics
import sys
import threading
import time

from lobby import DEFAULT_PORT, Invitation, join_host, open_channel, route_address, wait_for_guest
from relay import private_ipv4


PROBE_INTERVAL = 1.0
PROBE_HEADER = b"SACD1"


@dataclass(frozen=True)
class ProbeStats:
    sent: int
    received: int
    latencies_ms: tuple[float, ...]

    @property
    def loss_percent(self) -> float:
        return 100.0 * (self.sent - self.received) / self.sent if self.sent else 100.0


def _probe_packet(token: str, kind: bytes, sequence: int) -> bytes:
    return b"\t".join((PROBE_HEADER, token.encode("ascii"), kind, str(sequence).encode("ascii"))) + b"\n"


def _parse_probe(packet: bytes, token: str) -> tuple[bytes, int] | None:
    if len(packet) > 128 or not packet.endswith(b"\n") or b"\r" in packet:
        return None
    fields = packet[:-1].split(b"\t")
    if len(fields) != 4 or fields[0] != PROBE_HEADER or fields[1] != token.encode("ascii"):
        return None
    if fields[2] not in (b"PING", b"PONG") or not fields[3].isdigit() or len(fields[3]) > 12:
        return None
    sequence = int(fields[3])
    return (fields[2], sequence) if sequence > 0 else None


def run_probe(
    channel: socket.socket,
    token: str,
    duration: float,
    *,
    interval: float = PROBE_INTERVAL,
) -> ProbeStats:
    """Exchange UDP probes tagged with the shared invitation key."""
    if not math.isfinite(duration) or not 0 < duration <= 3600:
        raise ValueError("Длительность проверки должна быть больше 0 и не больше 3600 секунд.")
    if not math.isfinite(interval) or interval <= 0:
        raise ValueError("Интервал проверки должен быть больше нуля.")
    if not isinstance(token, str) or len(token) != 32 or any(c not in "0123456789abcdef" for c in token):
        raise ValueError("Некорректный ключ приглашения.")

    channel.setblocking(False)
    started = time.monotonic()
    deadline = started + duration
    next_send = started
    sequence = 0
    pending: dict[int, float] = {}
    latencies = []
    sent = received = 0

    while True:
        now = time.monotonic()
        if now >= deadline:
            break
        if now >= next_send:
            sequence += 1
            channel.send(_probe_packet(token, b"PING", sequence))
            pending[sequence] = now
            sent += 1
            next_send += interval
            if next_send <= now:
                next_send = now + interval

        timeout = max(0.0, min(deadline, next_send) - time.monotonic())
        readable, _, _ = select.select([channel], [], [], timeout)
        if not readable:
            continue
        try:
            packet = channel.recv(128)
        except (BlockingIOError, ConnectionError):
            continue
        parsed = _parse_probe(packet, token)
        if parsed is None:
            continue
        kind, received_sequence = parsed
        if kind == b"PING":
            try:
                channel.send(_probe_packet(token, b"PONG", received_sequence))
            except (BlockingIOError, ConnectionError):
                pass
        elif received_sequence in pending:
            latency = (time.monotonic() - pending.pop(received_sequence)) * 1000
            latencies.append(latency)
            received += 1

    return ProbeStats(sent, received, tuple(latencies))


def format_stats(stats: ProbeStats) -> str:
    result = [
        f"Отправлено: {stats.sent}; ответов: {stats.received}; потери: {stats.loss_percent:.1f}%"
    ]
    if stats.latencies_ms:
        values = stats.latencies_ms
        result.append(
            "RTT, мс: "
            f"мин. {min(values):.1f}; медиана {statistics.median(values):.1f}; "
            f"макс. {max(values):.1f}"
        )
    else:
        result.append("RTT не измерен: ни одного ответа от второго ПК.")
    return "\n".join(result)


def _positive_duration(value: str) -> float:
    try:
        duration = float(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("укажите длительность в секундах") from error
    if not math.isfinite(duration) or not 0 < duration <= 3600:
        raise argparse.ArgumentTypeError("длительность должна быть больше 0 и не больше 3600 секунд")
    return duration


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Проверка UDP-соединения по коду комнаты без запуска игры и UE4SS."
    )
    commands = parser.add_subparsers(dest="role", required=True)
    host = commands.add_parser("host", help="создать проверочную комнату")
    host.add_argument("--bind", required=True, type=private_ipv4, help="IPv4 этого ПК в LAN/ZeroTier")
    host.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"UDP-порт (по умолчанию {DEFAULT_PORT})")
    host.add_argument("--duration", type=_positive_duration, default=30.0, help="длительность измерений в секундах")
    guest = commands.add_parser("guest", help="подключиться по коду хоста")
    guest.add_argument("--code", required=True, help="код приглашения SAC1 от хоста")
    guest.add_argument("--bind", type=private_ipv4, help="локальный IPv4; по умолчанию выбирается маршрут к хосту")
    guest.add_argument("--duration", type=_positive_duration, default=30.0, help="длительность измерений в секундах")
    return parser


def _run_host(arguments: argparse.Namespace) -> int:
    if not 1 <= arguments.port <= 65535:
        raise ValueError("UDP-порт должен быть от 1 до 65535.")
    channel = open_channel(arguments.bind, arguments.port)
    try:
        bind, port = channel.getsockname()
        invitation = Invitation(bind, port, secrets.token_hex(16))
        print(f"Код приглашения: {invitation.encode()}", flush=True)
        print("Ожидание гостя. Нажмите Ctrl+C для отмены.", flush=True)
        peer = wait_for_guest(channel, invitation, threading.Event())
        print(f"Рукопожатие успешно: {peer[0]}:{peer[1]}", flush=True)
        stats = run_probe(channel, invitation.token, arguments.duration)
        print(format_stats(stats), flush=True)
        return 0 if stats.received else 1
    finally:
        channel.close()


def _run_guest(arguments: argparse.Namespace) -> int:
    invitation = Invitation.decode(arguments.code)
    bind = arguments.bind or route_address(invitation.address)
    channel = open_channel(bind, 0)
    try:
        print(f"Подключение к {invitation.address}:{invitation.port}…", flush=True)
        peer = join_host(channel, invitation, threading.Event())
        print(f"Рукопожатие успешно: {peer[0]}:{peer[1]}", flush=True)
        stats = run_probe(channel, invitation.token, arguments.duration)
        print(format_stats(stats), flush=True)
        return 0 if stats.received else 1
    finally:
        channel.close()


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = build_parser()
    arguments = parser.parse_args()
    try:
        if arguments.role == "host":
            return _run_host(arguments)
        return _run_guest(arguments)
    except KeyboardInterrupt:
        print("Проверка отменена.", flush=True)
        return 130
    except (OSError, TimeoutError, ValueError) as error:
        parser.exit(1, f"Ошибка проверки сети: {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
