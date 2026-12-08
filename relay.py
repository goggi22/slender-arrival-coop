"""Forward co-op player, chapter objectives, and enemy state over a private IPv4 network."""

import argparse
import ipaddress
import re
import socket
import threading
import time
from pathlib import Path
from typing import Callable


MAX_PACKET_BYTES = 256
MAX_LAYOUT_BYTES = 1024
POLL_SECONDS = 0.025
LAYOUT_RESEND_SECONDS = 0.5
EVENT_RESEND_SECONDS = 0.5
EVENT_CHANNELS = frozenset(("caught", "restart"))
HELLO = b"SACH0\n"
HELLO_ACK = b"SACH1\n"
MAP = re.compile(rb"/Game/Maps/Slender/[A-Za-z0-9_]+")
LAYOUT_HEADER = re.compile(rb"(PGR2|PGL2|PGT2)\t[0-9]{1,24}\t[0-9]{1,24}\t([0-9]{1,3})")
PRIVATE_NETWORKS = tuple(map(ipaddress.IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))


def private_ipv4(value: str) -> str:
    try:
        address = ipaddress.IPv4Address(value)
    except ipaddress.AddressValueError as error:
        raise argparse.ArgumentTypeError("expected an IPv4 address") from error
    if not (address.is_loopback or any(address in network for network in PRIVATE_NETWORKS)):
        raise argparse.ArgumentTypeError("use a private managed IPv4 address or loopback")
    return str(address)


def is_pose(packet: bytes) -> bool:
    if not 0 < len(packet) <= MAX_PACKET_BYTES or not packet.endswith(b"\n"):
        return False
    fields = packet[:-1].split(b"\t")
    if len(fields) in (8, 10) and fields[0] == b"SAC2":
        yaw, active = fields[6:8]
        try:
            if not -360 <= float(yaw) <= 360 or active not in (b"0", b"1"):
                return False
            if len(fields) == 10:
                capsule_half_height, crouched = fields[8:]
                if not 1 <= float(capsule_half_height) <= 1000 or crouched not in (b"0", b"1"):
                    return False
        except ValueError:
            return False
        fields = fields[:6]
    elif len(fields) != 6 or fields[0] != b"SAC1":
        return False
    _, sequence, map_path, *position = fields
    if not sequence.isdigit() or not MAP.fullmatch(map_path):
        return False
    try:
        return all(-1e7 <= float(value) <= 1e7 for value in position)
    except ValueError:
        return False


def is_layout(packet: bytes) -> bool:
    if not 0 < len(packet) <= MAX_LAYOUT_BYTES or not packet.endswith(b"\n"):
        return False
    header, *rows = packet[:-1].split(b"\n")
    match = LAYOUT_HEADER.fullmatch(header)
    if not match or int(match[2]) > 255:
        return False
    if match[1] == b"PGR2":
        return not rows
    if len(rows) != 8:
        return False
    try:
        for row in rows:
            values = [float(field) for field in row.split(b",")]
            if len(values) != 6 or not all(
                -limit <= value <= limit for value, limit in zip(values, (1e7, 1e7, 1e7, 360, 360, 360))
            ):
                return False
    except ValueError:
        return False
    return True


def is_slender(packet: bytes) -> bool:
    if not 0 < len(packet) <= MAX_PACKET_BYTES or not packet.endswith(b"\n"):
        return False
    if b"\n" in packet[:-1] or b"\r" in packet:
        return False
    fields = packet[:-1].split(b"\t")
    if len(fields) not in (4, 10):
        return False
    version, round_id, sequence, state, *transform = fields
    if version != b"SLD1" or not (round_id.isdigit() and len(round_id) <= 24):
        return False
    if not (sequence.isdigit() and len(sequence) <= 12 and int(sequence) > 0):
        return False
    if state == b"0":
        return not transform
    if state not in (b"1", b"2") or len(transform) != 6:
        return False
    try:
        return all(
            -limit <= float(value) <= limit
            for value, limit in zip(transform, (1e7, 1e7, 1e7, 360, 360, 360))
        )
    except ValueError:
        return False


def is_abyss(packet: bytes) -> bool:
    if not 0 < len(packet) <= MAX_LAYOUT_BYTES or not packet.endswith(b"\n") or b"\r" in packet:
        return False
    header, *rows = packet[:-1].split(b"\n")
    fields = header.split(b"\t")
    if len(fields) not in (7, 9):
        return False
    kind, request, round_id, sequence, mask, phase, caught, *counts = fields
    if not all(value.isdigit() and 0 < len(value) <= 24 for value in (request, round_id)):
        return False
    if int(request) == 0 or not (sequence.isdigit() and 0 < len(sequence) <= 12 and int(sequence) > 0):
        return False
    if not (mask.isdigit() and len(mask) <= 3 and int(mask) <= 255):
        return False
    if phase not in (b"0", b"1", b"2") or caught not in (b"0", b"1"):
        return False
    if kind == b"ABR1":
        return len(fields) == 7 and not rows
    if kind != b"ABH1" or len(counts) != 2 or int(round_id) == 0:
        return False
    if not all(len(value) == 1 and b"1" <= value <= b"8" for value in counts):
        return False
    count, goal = map(int, counts)
    if len(rows) != count or goal > count or int(mask) >= 1 << count:
        return False
    if phase != b"0" and (int(mask).bit_count() < goal or caught == b"1"):
        return False
    try:
        for row in rows:
            values = [float(field) for field in row.split(b",")]
            if len(values) != 6 or not all(
                -limit <= value <= limit for value, limit in zip(values, (1e7, 1e7, 1e7, 360, 360, 360))
            ):
                return False
    except ValueError:
        return False
    return True


def is_caught(packet: bytes) -> bool:
    if not 0 < len(packet) <= MAX_PACKET_BYTES or not packet.endswith(b"\n"):
        return False
    if b"\n" in packet[:-1] or b"\r" in packet:
        return False
    fields = packet[:-1].split(b"\t")
    if len(fields) != 4:
        return False
    version, round_id, sequence, state = fields
    return (
        version == b"SLK1"
        and round_id.isdigit()
        and 0 < len(round_id) <= 24
        and sequence.isdigit()
        and 0 < len(sequence) <= 12
        and int(sequence) > 0
        and state == b"1"
    )


def is_restart(packet: bytes) -> bool:
    if not 0 < len(packet) <= MAX_PACKET_BYTES or not packet.endswith(b"\n"):
        return False
    if b"\n" in packet[:-1] or b"\r" in packet:
        return False
    fields = packet[:-1].split(b"\t")
    if len(fields) != 3:
        return False
    version, sequence, state = fields
    return (
        version in (b"SLR1", b"SLR2")
        and sequence.isdigit()
        and 0 < len(sequence) <= 12
        and int(sequence) > 0
        and (state == b"1" if version == b"SLR1" else MAP.fullmatch(state) is not None)
    )


def read_packet(path: Path, maximum: int) -> bytes:
    with path.open("rb") as stream:
        return stream.read(maximum + 1)


def relay(
    directory: Path, local_port: int, peer_port: int, bind_ip: str, peer_ip: str,
    *, channel: socket.socket | None = None, stop: threading.Event | None = None,
    on_status: Callable[[str], None] | None = None,
) -> None:
    stop = stop if stop is not None else threading.Event()
    live_channels = {"pose": is_pose, "slender": is_slender, "caught": is_caught, "restart": is_restart}
    outgoing_live = {kind: directory / f"out.{kind}" for kind in live_channels}
    snapshot_channels = {"pages": is_layout, "abyss": is_abyss}
    outgoing_snapshots = {kind: directory / f"out.{kind}" for kind in snapshot_channels}
    incoming = {kind: directory / f"in.{kind}" for kind in (*live_channels, *snapshot_channels)}
    ready = directory / "peer.ready"
    last_live = {}
    next_event_send = {}
    pending_incoming = {}
    last_snapshot = {}
    next_resend = {}
    next_hello = 0.0
    supplied = channel is not None
    with channel if supplied else socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as channel:
        if not supplied:
            channel.bind((bind_ip, local_port))
            channel.connect((peer_ip, peer_port))
        channel.setblocking(False)
        for path in incoming.values():
            path.unlink(missing_ok=True)
        ready.unlink(missing_ok=True)
        print(f"Co-op UDP {bind_ip}:{local_port} <-> {peer_ip}:{peer_port}", flush=True)
        peer_seen = False
        peer_ready = False
        last_peer = time.monotonic()
        while not stop.is_set():
            now = time.monotonic()
            for kind, validator in live_channels.items():
                try:
                    packet = read_packet(outgoing_live[kind], MAX_PACKET_BYTES)
                    retry_event = kind in EVENT_CHANNELS and now >= next_event_send.get(kind, 0.0)
                    if (packet != last_live.get(kind) or retry_event) and validator(packet):
                        channel.send(packet)
                        last_live[kind] = packet
                        if kind in EVENT_CHANNELS:
                            next_event_send[kind] = now + EVENT_RESEND_SECONDS
                except (FileNotFoundError, PermissionError, BlockingIOError, ConnectionError):
                    pass

            if now >= next_hello:
                try:
                    channel.send(HELLO_ACK if peer_seen else HELLO)
                except (BlockingIOError, ConnectionError):
                    pass
                next_hello = now + LAYOUT_RESEND_SECONDS
            for kind, validator in snapshot_channels.items():
                try:
                    packet = read_packet(outgoing_snapshots[kind], MAX_LAYOUT_BYTES)
                    if (packet != last_snapshot.get(kind) or now >= next_resend.get(kind, 0.0)) and validator(packet):
                        channel.send(packet)
                        last_snapshot[kind] = packet
                        next_resend[kind] = now + LAYOUT_RESEND_SECONDS
                except (FileNotFoundError, PermissionError, BlockingIOError, ConnectionError):
                    pass

            for _ in range(16):
                try:
                    packet = channel.recv(65535)
                except (BlockingIOError, ConnectionError):
                    break
                if packet in (HELLO, HELLO_ACK):
                    last_peer = now
                    peer_seen = True
                    if packet == HELLO_ACK and not peer_ready:
                        ready.touch()
                        peer_ready = True
                        last_live.clear()
                        if on_status:
                            on_status("connected")
                        print(f"Co-op connection confirmed: {peer_ip}:{peer_port}.", flush=True)
                elif is_pose(packet):
                    pending_incoming["pose"] = packet
                elif is_layout(packet):
                    pending_incoming["pages"] = packet
                elif is_slender(packet):
                    pending_incoming["slender"] = packet
                elif is_caught(packet):
                    pending_incoming["caught"] = packet
                elif is_restart(packet):
                    pending_incoming["restart"] = packet
                elif is_abyss(packet):
                    pending_incoming["abyss"] = packet
            for kind, packet in tuple(pending_incoming.items()):
                path = incoming[kind]
                temp = path.with_suffix(f".{kind}.tmp")
                try:
                    temp.write_bytes(packet)
                    temp.replace(path)
                    del pending_incoming[kind]
                except PermissionError:
                    # Keep one pending packet per channel until Windows releases the mailbox.
                    pass
            if peer_seen and now - last_peer >= 4.0:
                peer_seen = False
                peer_ready = False
                ready.unlink(missing_ok=True)
                last_live.clear()
                if on_status:
                    on_status("disconnected")
            stop.wait(POLL_SECONDS)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="the existing directory in SLENDER_COOP_DIR")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--peer-port", type=int, required=True)
    parser.add_argument("--bind", type=private_ipv4, default="127.0.0.1")
    parser.add_argument("--peer", type=private_ipv4, default="127.0.0.1")
    arguments = parser.parse_args()
    if not arguments.directory.is_dir():
        parser.error("directory must already exist")
    if not all(1 <= port <= 65535 for port in (arguments.port, arguments.peer_port)):
        parser.error("ports must be between 1 and 65535")
    if (arguments.bind, arguments.port) == (arguments.peer, arguments.peer_port):
        parser.error("local and peer endpoints must be different")
    try:
        relay(arguments.directory, arguments.port, arguments.peer_port, arguments.bind, arguments.peer)
    except KeyboardInterrupt:
        pass
    except OSError as failure:
        parser.exit(1, f"Co-op UDP could not start or was disconnected: {failure}\n")


if __name__ == "__main__":
    main()
