"""Pair one host and one guest before handing their UDP socket to the relay."""

import argparse
from dataclasses import dataclass
import re
import secrets
import socket
import threading
import time

from relay import HELLO, HELLO_ACK, private_ipv4


DEFAULT_PORT = 17777
RETRY_SECONDS = 0.25
JOIN_TIMEOUT = 30.0
PENDING_SECONDS = 3.0
TOKEN = re.compile(r"[0-9a-f]{32}")
NONCE = re.compile(rb"[0-9a-f]{16}")


class Cancelled(Exception):
    """The launcher cancelled an operation it owns."""


@dataclass(frozen=True)
class Invitation:
    address: str
    port: int
    token: str
    chapter: str = "eight-pages"

    def encode(self) -> str:
        return f"SAC1:{self.address}:{self.port}:{self.token}:{self.chapter}"

    @classmethod
    def decode(cls, code: str) -> "Invitation":
        parts = code.strip().split(":")
        if len(parts) != 5 or parts[0] != "SAC1" or not TOKEN.fullmatch(parts[3]):
            raise ValueError("Вставьте полный код SAC1 из окна хоста.")
        if parts[4] not in ("eight-pages", "abyss", "menu"):
            raise ValueError("В коде приглашения неизвестная глава. Обновите мод на обоих ПК.")
        try:
            address = private_ipv4(parts[1])
            port = int(parts[2])
        except (argparse.ArgumentTypeError, ValueError) as error:
            raise ValueError("В коде приглашения неверный IPv4-адрес или порт.") from error
        if not 1 <= port <= 65535:
            raise ValueError("Порт в коде должен быть от 1 до 65535.")
        return cls(address, port, parts[3], parts[4])


def open_channel(address: str, port: int) -> socket.socket:
    channel = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        channel.bind((private_ipv4(address), port))
        channel.settimeout(RETRY_SECONDS)
    except BaseException:
        channel.close()
        raise
    return channel


def send_to(channel: socket.socket, packet: bytes, endpoint: tuple[str, int]) -> None:
    try:
        channel.sendto(packet, endpoint)
    except (BlockingIOError, ConnectionError):
        pass


def receive(channel: socket.socket) -> tuple[bytes, tuple[str, int]] | None:
    try:
        packet, endpoint = channel.recvfrom(129)
        return packet, endpoint
    except (socket.timeout, ConnectionError):
        return None


def wait_for_guest(channel: socket.socket, invitation: Invitation, stop: threading.Event) -> tuple[str, int]:
    prefix = b"SACL1\tJOIN\t" + invitation.token.encode("ascii") + b"\t"
    pending = None
    expires = 0.0
    while not stop.is_set():
        received = receive(channel)
        if received is None:
            continue
        packet, endpoint = received
        now = time.monotonic()
        if pending and now >= expires:
            pending = None
        if packet.startswith(prefix) and packet.endswith(b"\n"):
            nonce = packet[len(prefix):-1]
            if not NONCE.fullmatch(nonce):
                continue
            if pending and pending[:2] != (endpoint, nonce):
                continue
            try:
                private_ipv4(endpoint[0])
            except argparse.ArgumentTypeError:
                continue
            confirmation = b"SACL1\tCONFIRM\t" + invitation.token.encode("ascii") + b"\t" + nonce + b"\n"
            pending = (endpoint, nonce, confirmation)
            expires = now + PENDING_SECONDS
            send_to(channel, confirmation.replace(b"CONFIRM", b"ACCEPT", 1), endpoint)
        elif pending and endpoint == pending[0] and packet in (pending[2], HELLO, HELLO_ACK):
            # Relay heartbeats also finish pairing if the guest's CONFIRM was lost.
            channel.connect(endpoint)
            channel.setblocking(False)
            return endpoint
    raise Cancelled()


def join_host(channel: socket.socket, invitation: Invitation, stop: threading.Event, *, timeout: float = JOIN_TIMEOUT) -> tuple[str, int]:
    endpoint = (invitation.address, invitation.port)
    suffix = invitation.token.encode("ascii") + b"\t" + secrets.token_hex(8).encode("ascii") + b"\n"
    request = b"SACL1\tJOIN\t" + suffix
    accepted = b"SACL1\tACCEPT\t" + suffix
    deadline = time.monotonic() + timeout
    while not stop.is_set():
        if time.monotonic() >= deadline:
            raise TimeoutError("Хост не ответил за 30 секунд. Проверьте код, ZeroTier и входящий UDP у хоста.")
        send_to(channel, request, endpoint)
        received = receive(channel)
        if received == (accepted, endpoint):
            send_to(channel, b"SACL1\tCONFIRM\t" + suffix, endpoint)
            channel.connect(endpoint)
            channel.setblocking(False)
            return endpoint
    raise Cancelled()


def route_address(peer: str) -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as channel:
        channel.connect((peer, DEFAULT_PORT))
        return private_ipv4(channel.getsockname()[0])
