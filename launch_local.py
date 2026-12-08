"""Launch Slender: The Arrival co-op locally or across a private network."""

import argparse
from contextlib import ExitStack
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time

from relay import private_ipv4


PROJECT = Path(__file__).resolve().parent
LOADER_PATH = Path("SlenderTheArrival/Binaries/Win64/ue4ss")
DEFAULT_PORT = 17777
PEER_WAIT_SECONDS = 90


def local_ports() -> tuple[int, int]:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as first, socket.socket(
        socket.AF_INET, socket.SOCK_DGRAM
    ) as second:
        first.bind(("127.0.0.1", 0))
        second.bind(("127.0.0.1", 0))
        return first.getsockname()[1], second.getsockname()[1]


def stop_relay(process: subprocess.Popen) -> None:
    if process.poll() is None:
        process.terminate()
        process.wait()


def test_loader(game: Path) -> Path:
    loader = game / LOADER_PATH
    for needed in (game / "SlenderTheArrival.exe", loader / "UE4SS.dll", loader.parent / "dwmapi.dll"):
        if not needed.is_file():
            raise FileNotFoundError(f"Missing {needed}; use the test copy with UE4SS installed.")
    if not (loader / "Mods/shared/UEHelpers").is_dir():
        raise FileNotFoundError(f"Missing {loader / 'Mods/shared/UEHelpers'}; install the complete UE4SS archive.")
    return loader


def prepare_client(loader: Path, player: Path, chapter: str | None) -> None:
    (player / "mailbox").mkdir(parents=True)
    copied_loader = player / "ue4ss"
    shutil.copytree(loader, copied_loader, ignore=shutil.ignore_patterns("Mods", "*.log"))
    mods = copied_loader / "Mods"
    shutil.copytree(loader / "Mods/shared", mods / "shared")
    shutil.copytree(PROJECT / "Mods/SlenderArrivalCoop", mods / "SlenderArrivalCoop")
    mod_list = "SlenderArrivalCoop : 1\n"
    if chapter:
        demo_script = mods / "LocalCoopDemo/Scripts/main.lua"
        demo_script.parent.mkdir(parents=True)
        shutil.copyfile(PROJECT / "local_demo.lua", demo_script)
        mod_list += "LocalCoopDemo : 1\n"
    (mods / "mods.txt").write_text(mod_list, encoding="ascii")


def start_relay(session: ExitStack, player: Path, local: tuple[str, int], peer: tuple[str, int]) -> subprocess.Popen:
    relay = subprocess.Popen([
        sys.executable, str(PROJECT / "relay.py"), str(player / "mailbox"),
        "--bind", local[0], "--port", str(local[1]), "--peer", peer[0], "--peer-port", str(peer[1]),
    ])
    session.callback(stop_relay, relay)
    return relay


def start_game(
    game: Path, player: Path, role: str, chapter: str | None, graphics: list[str],
    *, bot: bool = False, profile: Path | None = None, output=None,
) -> subprocess.Popen:
    environment = dict(
        os.environ,
        SLENDER_COOP_DIR=str(player / "mailbox"),
        SLENDER_COOP_ROLE=role,
        SLENDER_COOP_DEMO_BOT="1" if bot else "0",
        SLENDER_COOP_DEMO_CHAPTER=chapter or "",
    )
    return subprocess.Popen([
        str(game / "SlenderTheArrival.exe"), f"-UserDir={profile or player / 'profile'}",
        "--ue4ss-path", str(player / "ue4ss/UE4SS.dll"), *graphics,
    ], cwd=game, env=environment, stdout=output, stderr=subprocess.STDOUT if output else None)


def launch_local(game: Path, with_bot: bool = False, *, eight_pages: bool = False, chapter: str | None = None) -> None:
    with_bot = with_bot or eight_pages
    loader = test_loader(game)
    chapter = chapter or ("eight-pages" if eight_pages else "prologue" if with_bot else None)

    run = Path(tempfile.mkdtemp(prefix="local-coop-", dir=game.parent))
    print(f"Local session: {run}", flush=True)
    ports = local_ports()
    players = [run / f"player-{number}" for number in (1, 2)]
    for player in players:
        prepare_client(loader, player, chapter)

    with ExitStack() as session:
        relays, games = [], []
        for index, player in enumerate(players):
            relays.append(start_relay(session, player, ("127.0.0.1", ports[index]), ("127.0.0.1", ports[1 - index])))
            is_bot = with_bot and index == 1
            if is_bot:
                graphics = ["-nullrhi", "-nosound", "-unattended", "-NoCrashDialog"]
            elif with_bot:
                graphics = ["-WINDOWED", "-ResX=1280", "-ResY=720"]
            else:
                graphics = ["-WINDOWED", "-ResX=800", "-ResY=450", f"-WinX={20 + index * 820}", "-WinY=50"]
            games.append(start_game(game, player, "host" if index == 0 else "guest", chapter, graphics, bot=is_bot))

        try:
            if chapter == "abyss":
                print("Opening Into the Abyss. Start the generators together and use the lift.", flush=True)
            elif eight_pages:
                print("Opening The Eight Pages. The automated player will pick up one shared page.", flush=True)
            elif with_bot:
                print("Opening the Prologue with an automated second player.", flush=True)
            else:
                print("Open the same chapter in both windows. Close both games to end the test.", flush=True)
            while games[0].poll() is None or (not with_bot and games[1].poll() is None):
                if any(relay.poll() is not None for relay in relays):
                    raise RuntimeError(f"A local relay stopped. Session files: {run}")
                if with_bot and games[1].poll() is not None:
                    raise RuntimeError(f"The automated client stopped. Session files: {run}")
                time.sleep(0.25)
            if any(client.returncode not in (None, 0) for client in games):
                raise RuntimeError(f"A game client exited with an error. Session files: {run}")
        finally:
            if with_bot and games[1].poll() is None:
                # The wrapper waits on the game executable it starts. Stop both for this test profile.
                subprocess.run(["taskkill.exe", "/PID", str(games[1].pid), "/T", "/F"], check=False, capture_output=True)


def launch_peer(game: Path, role: str, local: tuple[str, int], peer: tuple[str, int], chapter: str = "eight-pages") -> None:
    loader = test_loader(game)
    run = Path(tempfile.mkdtemp(prefix="peer-coop-", dir=game.parent))
    player = run / role
    prepare_client(loader, player, chapter)
    print(f"Session: {run}. Waiting for {peer[0]}:{peer[1]} (Ctrl+C cancels).", flush=True)
    with ExitStack() as session:
        relay = start_relay(session, player, local, peer)
        deadline = time.monotonic() + PEER_WAIT_SECONDS
        while not (player / "mailbox/peer.ready").exists():
            if relay.poll() is not None:
                raise RuntimeError("The co-op relay could not start. Check the local address and port above.")
            if time.monotonic() >= deadline:
                raise RuntimeError("Peer did not answer. Check both ZeroTier addresses and the UDP firewall rule.")
            time.sleep(0.25)
        print(f"Opening {chapter} with your peer.", flush=True)
        client = start_game(game, player, role, chapter, ["-WINDOWED", "-ResX=1280", "-ResY=720"])
        while client.poll() is None:
            if relay.poll() is not None:
                raise RuntimeError(f"The co-op relay stopped. Session files: {run}")
            time.sleep(0.25)
        if client.returncode != 0:
            raise RuntimeError(f"The game exited with an error. Session files: {run}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("test_game", type=Path, help="game test copy with UE4SS installed")
    parser.add_argument("--bot", action="store_true", help="one window and an automated second client")
    parser.add_argument("--eight-pages", action="store_true", help="open The Eight Pages and demonstrate one shared pickup")
    parser.add_argument("--chapter", choices=("prologue", "eight-pages", "abyss"), help="open a chapter directly in both clients")
    parser.add_argument("--role", choices=("host", "guest"), help="start one player over ZeroTier or a private LAN")
    parser.add_argument("--bind", type=private_ipv4, help="your managed IPv4 address")
    parser.add_argument("--peer", type=private_ipv4, help="the other player's managed IPv4 address")
    parser.add_argument("--port", type=int, help=f"your UDP port (default {DEFAULT_PORT})")
    parser.add_argument("--peer-port", type=int, help="the other player's UDP port (defaults to your port)")
    arguments = parser.parse_args()
    network_options = (arguments.bind, arguments.peer, arguments.port, arguments.peer_port)
    try:
        game = arguments.test_game.resolve()
        if arguments.eight_pages and arguments.chapter:
            parser.error("use --eight-pages or --chapter, not both")
        if arguments.role:
            if arguments.bot or arguments.eight_pages or not arguments.bind or not arguments.peer:
                parser.error("--role requires --bind and --peer and cannot be combined with a bot test")
            port = arguments.port if arguments.port is not None else DEFAULT_PORT
            peer_port = arguments.peer_port if arguments.peer_port is not None else port
            local, peer = (arguments.bind, port), (arguments.peer, peer_port)
            if not (1 <= port <= 65535 and 1 <= peer_port <= 65535) or local == peer:
                parser.error("use two different endpoints with ports between 1 and 65535")
            launch_peer(game, arguments.role, local, peer, arguments.chapter or "eight-pages")
        else:
            if any(option is not None for option in network_options):
                parser.error("network options require --role host or --role guest")
            launch_local(game, arguments.bot, eight_pages=arguments.eight_pages, chapter=arguments.chapter)
    except KeyboardInterrupt:
        pass
    except (OSError, RuntimeError) as failure:
        parser.exit(1, f"{failure}\n")


if __name__ == "__main__":
    main()
