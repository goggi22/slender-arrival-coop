"""Opt-in two-process chapter check; profiles and evidence stay under TEMP/opencode."""

import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import threading
import time
import unittest

from game_job import GameJob
from launch_local import prepare_client, start_game, test_loader
from relay import relay


GAME = os.environ.get("SLENDER_COOP_TEST_GAME")


@unittest.skipUnless(GAME, "set SLENDER_COOP_TEST_GAME to a test copy with UE4SS")
class AbyssGameTests(unittest.TestCase):
    def test_generators_duplicate_catch_restart_lift_and_native_exit(self):
        root = Path(tempfile.mkdtemp(prefix="slender-abyss-integration-", dir=Path(tempfile.gettempdir()) / "opencode"))
        print(f"Abyss evidence: {root}", flush=True)
        clients, workers, channels, failures = {}, [], [], []
        stop = threading.Event()
        report = {"checks": [], "directory": str(root)}
        command_serial = 0

        def text(path):
            try:
                return path.read_text(encoding="utf-8", errors="replace")
            except (FileNotFoundError, PermissionError):
                return ""

        def state(role):
            rows = text(clients[role]["box"] / "test-state").splitlines()
            if not rows:
                return {}
            fields = rows[0].split("\t")
            if len(fields) != 10:
                return {}
            try:
                return {"world": fields[0], "address": int(fields[1]), "score": int(fields[2]),
                        "functional": fields[3] == "1", "caught": fields[4] == "1", "lift_z": float(fields[5]),
                        "paused": fields[6] == "1", "position": list(map(float, fields[7:])),
                        "generators": [row.split("\t") for row in rows[1:]]}
            except ValueError:
                return {}

        def wait(predicate, label, timeout=30):
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                self.assertEqual(failures, [])
                for role, client in clients.items():
                    self.assertIsNone(client["process"].poll(), f"{role} exited; {root}")
                    self.assertEqual(text(client["box"] / "test-error"), "", str(root))
                    log = text(client["player"] / "ue4ss/UE4SS.log")
                    for error in ("sync stopped:", "Error executing script", "[Lua::call_function]"):
                        self.assertNotIn(error, log, f"{role}: {root}")
                if predicate():
                    report["checks"].append({"check": label, "host": state("host"), "guest": state("guest")})
                    print("PASS:", label, flush=True)
                    return
                stop.wait(0.1)
            self.fail(f"Timed out: {label}; host={state('host')}; guest={state('guest')}; evidence={root}")

        def command(role, action):
            nonlocal command_serial
            command_serial += 1
            target = clients[role]["box"] / "test-action"
            temporary = target.with_suffix(".tmp")
            value = f"{command_serial} {action}"
            temporary.write_text(value + "\n", encoding="ascii")
            temporary.replace(target)
            wait(lambda: text(clients[role]["box"] / "test-action-done").strip() == value,
                 f"{role} accepted {action}")

        def paired_score(count):
            return all(state(role).get("score") == count for role in clients)

        def run_relay(channel, directory):
            try:
                local, peer = channel.getsockname(), channel.getpeername()
                relay(directory, local[1], peer[1], local[0], peer[0], channel=channel, stop=stop)
            except Exception as error:
                failures.append(str(error))

        try:
            fixture = (Path(__file__).parent / "abyss_game_fixture.lua").read_text(encoding="utf-8")
            for role in ("host", "guest"):
                player = root / role
                prepare_client(test_loader(Path(GAME)), player, "abyss")
                script = player / "ue4ss/Mods/SlenderArrivalCoop/Scripts/main.lua"
                with script.open("a", encoding="utf-8") as stream:
                    stream.write("\n" + fixture)
                clients[role] = {"player": player, "box": player / "mailbox", "job": GameJob()}
                channel = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                channel.bind(("127.0.0.1", 0))
                channels.append(channel)
            channels[0].connect(channels[1].getsockname())
            channels[1].connect(channels[0].getsockname())
            for (role, client), channel in zip(clients.items(), channels):
                worker = threading.Thread(target=run_relay, args=(channel, client["box"]))
                workers.append(worker)
                worker.start()
                client["process"] = start_game(Path(GAME), client["player"], role, "abyss", [
                    "-WINDOWED", "-ResX=800", "-ResY=450", f"-WinX={20 if role == 'host' else 840}",
                    "-WinY=50", "-nosound", "-unattended", "-NoCrashDialog",
                ])
                client["job"].assign(client["process"])
            wait(lambda: all("IntoTheAbyss" in state(role).get("world", "") and not state(role).get("paused", True)
                             for role in clients), "both clients running Into the Abyss", 75)
            wait(lambda: "Applied the host generator layout" in text(root / "guest/ue4ss/UE4SS.log"), "generator handshake")
            def same_layout():
                a, b = state("host").get("generators", []), state("guest").get("generators", [])
                return len(a) >= 6 and len(a) == len(b) and all(
                    all(abs(float(x) - float(y)) < 0.1 for x, y in zip(row_a[1:4], row_b[1:4]))
                    and abs((float(row_a[4]) - float(row_b[4]) + 180) % 360 - 180) < 0.1
                    for row_a, row_b in zip(a, b)
                ) and any(float(row[3]) > -1000 for row in a)

            wait(same_layout, "initial generator layout agreed")
            command("host", "select 6")
            wait(lambda: paired_score(1), "host generator credited on both clients")
            wait(lambda: same_layout() and all(float(row[3]) > -1000
                 for row in state("host").get("generators", [])), "native generator layout placed after entry")
            command("guest", "select 2")
            wait(lambda: paired_score(2), "guest generator credited on both clients")
            command("host", "repeat 6")
            command("guest", "repeat 6")
            wait(lambda: paired_score(2), "duplicate selection keeps score at two")
            command("guest", "catch")
            wait(lambda: all(state(role).get("caught") for role in clients), "guest catch shared with host")
            wait(lambda: all(text(clients[role]["box"] / "test-game-over").startswith("1\t") for role in clients),
                 "both native game-over screens ready", 30)
            addresses = {role: state(role)["address"] for role in clients}
            command("guest", "restart")
            wait(lambda: all(state(role).get("address", addresses[role]) != addresses[role] for role in clients)
                 and paired_score(0), "guest restart reloads both worlds and clears score", 60)
            wait(lambda: text(root / "guest/ue4ss/UE4SS.log").count("Applied the host generator layout") >= 2,
                 "fresh generator handshake after restart", 45)
            wait(same_layout, "layout agreed after restart")
            for count, index in enumerate((6, 1, 2, 3, 4, 5), 1):
                command("host" if count % 2 else "guest", f"select {index}")
                wait(lambda count=count: paired_score(count), f"shared generator {count}/6")
            wait(lambda: all(state(role).get("functional") for role in clients), "both native elevator panels powered")
            command("guest", "select 0")
            wait(lambda: all(state(role).get("lift_z", 0) > 1000 for role in clients), "both native lifts ascending", 20)
            wait(lambda: all(state(role).get("lift_z", 0) > 20900 for role in clients), "both native lifts reached upper floor", 40)
            command("host", "exit")
            wait(lambda: all("Level04_Flashback" in state(role).get("world", "") for role in clients),
                 "native chapter exit takes both players to Flashback", 75)
            report["result"] = "PASS"
        finally:
            for client in clients.values():
                (client["box"] / "test-quit").write_text("quit\n")
            stop.set()
            for worker in workers:
                worker.join(timeout=5)
            for channel in channels:
                channel.close()
            for client in clients.values():
                process = client.get("process")
                if process:
                    try:
                        process.wait(timeout=8)
                    except subprocess.TimeoutExpired:
                        pass
                client["job"].terminate_and_wait()
                self.assertEqual(client["job"].active_count(), 0)
                client["job"].close()
                if process:
                    process.wait(timeout=10)
            report.setdefault("result", "FAIL")
            (root / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    unittest.main()
