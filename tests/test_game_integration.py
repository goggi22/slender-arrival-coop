"""Opt-in tests for physical bot walking and two-client sync: set SLENDER_COOP_TEST_GAME."""

import os
from pathlib import Path
import queue
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

from game_job import GameJob
from launch_local import prepare_client, start_game, test_loader
from launcher_core import Session, SessionOptions


GAME = os.environ.get("SLENDER_COOP_TEST_GAME")


@unittest.skipUnless(GAME, "set SLENDER_COOP_TEST_GAME to a test copy with UE4SS")
class RealGameTests(unittest.TestCase):
    def test_kate_feet_conform_to_physical_slopes(self):
        fixture = (Path(__file__).parent / "terrain_game_fixture.lua").read_text(encoding="utf-8")
        temporary_root = Path(tempfile.gettempdir()) / "opencode"
        with tempfile.TemporaryDirectory(prefix="slender-terrain-", dir=temporary_root, ignore_cleanup_errors=True) as directory:
            player = Path(directory) / "guest"
            prepare_client(test_loader(Path(GAME)), player, "prologue")
            script_path = player / "ue4ss/Mods/SlenderArrivalCoop/Scripts/main.lua"
            with script_path.open("a", encoding="utf-8") as script:
                script.write("\n" + fixture)
            process, job = None, GameJob()
            try:
                with patch.dict(os.environ, {"SLENDER_COOP_PEER_MODEL": "kate"}):
                    process = start_game(Path(GAME), player, "guest", "prologue",
                                         ["-nullrhi", "-nosound", "-unattended", "-NoCrashDialog"])
                job.assign(process)
                result = ""
                deadline = time.monotonic() + 60
                while time.monotonic() < deadline:
                    try:
                        result = (player / "mailbox/terrain-result.txt").read_text()
                        if result:
                            break
                    except (FileNotFoundError, PermissionError):
                        pass
                    self.assertIsNone(process.poll(), "Terrain game exited before verification")
                    time.sleep(0.1)
                log = (player / "ue4ss/UE4SS.log").read_text(encoding="utf-8", errors="replace")
                self.assertTrue(result.startswith("PASS:"), result or log[-10000:])
                self.assertNotIn("Error executing script", log)
            finally:
                try:
                    if process:
                        try:
                            process.wait(timeout=10)
                        except subprocess.TimeoutExpired:
                            pass
                    job.terminate_and_wait()
                    self.assertEqual(job.active_count(), 0)
                finally:
                    job.close()
                if process:
                    process.wait(timeout=10)

    def test_kate_avatar_stands_walks_crouches_and_restands(self):
        fixture = '''
local avatarUE = require("UEHelpers")
local avatarModule = require("avatar")
local avatarBox = os.getenv("SLENDER_COOP_DIR")
local avatarTimer
avatarTimer = LoopInGameThreadWithDelay(250, function()
    local world, pawn = avatarUE.GetWorld(), avatarUE.GetPlayer()
    if not world:IsValid() or not pawn:IsValid() or not pawn:IsA("/Script/Engine.Character") then return end
    if not world:GetFullName():find("Level01_Prologue", 1, true) then return end
    local model
    local ok, result = pcall(function()
        local p = pawn:K2_GetActorLocation()
        local feet = { X = p.X + 300, Y = p.Y, Z = p.Z - pawn.CapsuleComponent:GetScaledCapsuleHalfHeight() }
        local reason
        model, reason = avatarModule.spawn(world, feet, { Yaw = 25 }, "host", false, print)
        assert(model, reason)
        assert(model.native, model.nativeFailure or "Kate was not selected")
        assert(model.pose, "Kate should use procedural bones without compatible clips")
        model.pose.surface = nil -- This fixture moves on an artificial flat plane; terrain is tested separately.
        assert(model.animations.walk == nil, "incompatible walk was accepted")
        assert(model.animations.idle == nil, "incompatible KateTest1 idle was accepted")
        local scale = model.mesh.RelativeScale3D
        local yaw = model.actor:K2_GetActorRotation().Yaw
        assert(math.abs(scale.X - 3) < 0.001 and math.abs(scale.Y - 3) < 0.001
            and math.abs(scale.Z - 3) < 0.001, "incorrect Kate scale")
        assert(math.abs(yaw - 115) < 0.01, "incorrect initial Kate yaw")
        assert(model.animationKey == "idle", "idle did not start")
        local function height()
            return model.mesh:GetBoneLocationByName(FName("head"), 1).Z
        end
        local standingHeight = height()
        assert(standingHeight > 85, "Kate is not standing upright")
        local function checkMarker()
            local crown = model.mesh:GetBoneLocationByName(FName("HeadTop_End"), 0)
            local marker = avatarModule.markerPosition(model)
            assert(math.abs(marker.X - crown.X) < 0.1 and math.abs(marker.Y - crown.Y) < 0.1
                and math.abs(marker.Z - crown.Z - 24) < 0.1, "marker did not follow Kate's crown")
            return crown.Z - feet.Z
        end
        local crownHeight = checkMarker()
        local eyeHeight = pawn.FirstPersonCameraComponent:K2_GetComponentLocation().Z - (p.Z - pawn.CapsuleComponent:GetScaledCapsuleHalfHeight())
        assert(crownHeight > eyeHeight + 10 and crownHeight < eyeHeight + 40, "Kate height does not match the player's eye level")
        local ranges = { LeftFoot = { math.huge, -math.huge }, RightFoot = { math.huge, -math.huge } }
        for step = 1, 18 do
            feet = { X = feet.X + 12, Y = feet.Y, Z = feet.Z }
            avatarModule.update(model, feet, { Yaw = 45 }, false)
            assert(model.animationKey == "walk", "walk did not start")
            assert(height() > standingHeight - 10, "walk returned to a crouching pose")
            checkMarker()
            for key, range in pairs(ranges) do
                local p = model.mesh:GetBoneLocationByName(FName(key), 1)
                range[1], range[2] = math.min(range[1], p.Y), math.max(range[2], p.Y)
            end
            local left = model.mesh:GetBoneLocationByName(FName("LeftToeBase"), 1)
            local right = model.mesh:GetBoneLocationByName(FName("RightToeBase"), 1)
            assert(math.abs(math.min(left.Z, right.Z) - model.pose.ground) < 0.1, "supporting foot left the ground")
        end
        for key, range in pairs(ranges) do assert(range[2] - range[1] > 10, key .. " is sliding without animation") end
        assert(math.abs(model.actor:K2_GetActorRotation().Yaw - 135) < 0.01, "incorrect updated Kate yaw")
        avatarModule.update(model, feet, { Yaw = 45 }, true)
        assert(model.animationKey == "crouch", "crouch did not start")
        assert(height() < standingHeight - 10, "crouch did not lower the body")
        assert(checkMarker() < crownHeight - 20, "crouch marker did not lower")
        avatarModule.update(model, feet, { Yaw = 45 }, false)
        assert(model.animationKey == "idle", "restand did not return to idle")
        assert(math.abs(height() - standingHeight) < 0.1, "restand did not restore standing height")
        assert(math.abs(checkMarker() - crownHeight) < 0.1, "restand did not restore marker height")
        avatarModule.destroy(model)
        model = nil
        for _, crouch in ipairs({ false, true }) do
            for _, travel in ipairs({ {1,0}, {-1,0}, {0,1}, {0,-1}, {0.70710678,0.70710678} }) do
                feet = { X = p.X + 300, Y = p.Y, Z = p.Z - pawn.CapsuleComponent:GetScaledCapsuleHalfHeight() }
                model, reason = avatarModule.spawn(world, feet, { Yaw = 45 }, "host", crouch)
                assert(model and model.pose, reason or "missing directional Kate")
                model.pose.surface = nil
                local dx = (travel[1] - travel[2]) / math.sqrt(2)
                local dy = (travel[1] + travel[2]) / math.sqrt(2)
                local previous = {}
                for step = 1, 160 do
                    local direction = step > 80 and -1 or 1
                    feet = { X = feet.X + direction * 2 * dx, Y = feet.Y + direction * 2 * dy, Z = feet.Z }
                    avatarModule.update(model, feet, { Yaw = 45 + math.max(0, step - 120) }, crouch, 0.016)
                    for index, side in ipairs({ "Left", "Right" }) do
                        local cycle = (model.pose.phase / (2 * math.pi) + (index - 1) * 0.5) % 1
                        local contact = model.mesh:GetBoneLocationByName(FName(side .. "ToeBase"), 0)
                        assert(contact.Z >= feet.Z + model.pose.ground * 3 - 0.1, "directional foot penetrated floor")
                        local planted = cycle < 0.5 and model.pose.weight == 1
                        if planted and previous[side] then
                            local old = previous[side]
                            local drift = math.sqrt((contact.X-old.X)^2 + (contact.Y-old.Y)^2)
                            assert(drift < 0.05, "support foot slid during directional travel: " .. drift)
                        end
                        previous[side] = planted and { X = contact.X, Y = contact.Y } or nil
                    end
                    checkMarker()
                end
                avatarModule.destroy(model)
                model = nil
            end
        end
        return "PASS: Kate scale/yaw, ground contact, crouch/restand, skeleton rejection; forward/back/strafe/diagonal planted feet and crown marker"
    end)
    if model then pcall(avatarModule.destroy, model) end
    local file = io.open(avatarBox .. "/avatar-result.txt", "w")
    if file then file:write(ok and result or "FAIL: " .. tostring(result)); file:close() end
    CancelDelayedAction(avatarTimer)
    avatarUE.GetKismetSystemLibrary():QuitGame(world, avatarUE.GetPlayerController(), 0, true)
end)
'''
        temporary_root = Path(tempfile.gettempdir()) / "opencode"
        with tempfile.TemporaryDirectory(
            prefix="slender-avatar-", dir=temporary_root if temporary_root.is_dir() else None,
            ignore_cleanup_errors=True,
        ) as directory:
            player = Path(directory) / "guest"
            prepare_client(test_loader(Path(GAME)), player, "prologue")
            mod_script = player / "ue4ss/Mods/SlenderArrivalCoop/Scripts/main.lua"
            with mod_script.open("a", encoding="utf-8") as script:
                script.write("\n" + fixture)
            process = None
            job = GameJob()
            try:
                with patch.dict(os.environ, {
                    "SLENDER_COOP_PEER_MODEL": "kate",
                    "SLENDER_COOP_PEER_MESH": "",
                    "SLENDER_COOP_PEER_IDLE_ANIM": "/Game/Art/Characters/Slender/Kate/KateTest1_Anim.KateTest1_Anim",
                    "SLENDER_COOP_PEER_CROUCH_ANIM": "",
                    "SLENDER_COOP_PEER_WALK_ANIM": "/Game/Art/Characters/Animations/Default/3P/WalkFwdLoop.WalkFwdLoop",
                }):
                    process = start_game(
                        Path(GAME), player, "guest", "prologue",
                        ["-nullrhi", "-nosound", "-unattended", "-NoCrashDialog"],
                    )
                job.assign(process)
                result = ""
                deadline = time.monotonic() + 60
                while time.monotonic() < deadline:
                    try:
                        result = (player / "mailbox/avatar-result.txt").read_text()
                        if result:
                            break
                    except (FileNotFoundError, PermissionError):
                        pass
                    self.assertIsNone(process.poll(), "Avatar game exited before verification")
                    time.sleep(0.1)
                log = (player / "ue4ss/UE4SS.log").read_text(encoding="utf-8", errors="replace")
                self.assertTrue(result.startswith("PASS:"), result or log[-10000:])
                self.assertNotIn("Error executing script", log)
            finally:
                try:
                    if process:
                        try:
                            process.wait(timeout=10)
                        except subprocess.TimeoutExpired:
                            pass
                    job.terminate_and_wait()
                    self.assertEqual(job.active_count(), 0)
                finally:
                    job.close()
                if process:
                    process.wait(timeout=10)

    def test_demo_bot_walks_with_ground_contact_and_bounded_speed(self):
        fixture = '''
local walkUE = require("UEHelpers")
local walkBox = os.getenv("SLENDER_COOP_DIR")
LoopInGameThreadWithDelay(50, function()
    local world, pawn = walkUE.GetWorld(), walkUE.GetPlayer()
    if not world:IsValid() or not pawn:IsValid() or not pawn:IsA("/Script/Engine.Character") then return end
    local quit = io.open(walkBox .. "/quit", "r")
    if quit then
        quit:close()
        walkUE.GetKismetSystemLibrary():QuitGame(world, walkUE.GetPlayerController(), 0, true)
        return
    end
    if not world:GetFullName():find("Level01_Prologue", 1, true) then return end
    local p, movement = pawn:K2_GetActorLocation(), pawn.CharacterMovement
    local velocity = movement.Velocity
    local file = io.open(walkBox .. "/walk.csv", "a")
    if file then
        file:write(string.format("%.6f,%.3f,%.3f,%.3f,%d,%.3f\\n",
            walkUE.GetGameplayStatics():GetRealTimeSeconds(world), p.X, p.Y, p.Z,
            movement:IsMovingOnGround() and 1 or 0,
            math.sqrt(velocity.X * velocity.X + velocity.Y * velocity.Y)))
        file:close()
    end
end)
'''
        temporary_root = Path(tempfile.gettempdir()) / "opencode"
        with tempfile.TemporaryDirectory(
            prefix="slender-walk-", dir=temporary_root if temporary_root.is_dir() else None,
        ) as directory:
            player = Path(directory) / "guest"
            prepare_client(test_loader(Path(GAME)), player, "prologue")
            demo = player / "ue4ss/Mods/LocalCoopDemo/Scripts/main.lua"
            with demo.open("a", encoding="utf-8") as script:
                script.write("\n" + fixture)
            process = None
            job = GameJob()
            try:
                process = start_game(
                    Path(GAME), player, "guest", "prologue",
                    ["-nullrhi", "-nosound", "-unattended", "-NoCrashDialog"], bot=True,
                )
                job.assign(process)
                deadline = time.monotonic() + 60
                samples = []
                while time.monotonic() < deadline:
                    self.assertIsNone(process.poll(), "Bot game exited before walking")
                    try:
                        lines = (player / "mailbox/walk.csv").read_text().splitlines()
                        rows = [list(map(float, line.split(","))) for line in lines if len(line.split(",")) == 6]
                        landed = next((i for i, row in enumerate(rows) if row[4]), None)
                        if landed is not None:
                            samples = rows[landed:]
                            if samples[-1][0] - samples[0][0] >= 8:
                                break
                    except (FileNotFoundError, PermissionError, ValueError):
                        pass
                    time.sleep(0.1)
                log = (player / "ue4ss/UE4SS.log").read_text(encoding="utf-8", errors="replace")
                self.assertNotIn("Error executing script", log)
                self.assertGreater(len(samples), 50, log[-5000:])
                distance = sum(
                    ((b[1] - a[1]) ** 2 + (b[2] - a[2]) ** 2) ** 0.5
                    for a, b in zip(samples, samples[1:])
                )
                self.assertGreater(distance, 300, "Bot did not walk three metres")
                self.assertGreaterEqual(sum(row[4] for row in samples) / len(samples), 0.95)
                self.assertLessEqual(max(row[5] for row in samples), 165)
                self.assertLess(max(abs(b[3] - a[3]) for a, b in zip(samples, samples[1:])), 20)
            finally:
                try:
                    if process is not None and process.poll() is None:
                        (player / "mailbox/quit").write_text("quit\n", encoding="ascii")
                        try:
                            process.wait(timeout=10)
                        except subprocess.TimeoutExpired:
                            pass
                    job.terminate_and_wait()
                finally:
                    job.close()
                if process:
                    process.wait(timeout=10)

    def test_host_guest_launch_sync_pages_and_cancel_both_process_trees(self):
        events = queue.Queue()
        host_events, guest_events = [], []
        clients = []

        def headless(game, player, role, chapter, graphics, **kwargs):
            process = start_game(
                game, player, role, chapter,
                ["-nullrhi", "-nosound", "-unattended", "-NoCrashDialog"], **kwargs,
            )
            clients.append(process)
            return process

        def notify(target, kind, value):
            target.append((kind, value))
            events.put((kind, value))

        temporary_root = Path(tempfile.gettempdir()) / "opencode"
        with tempfile.TemporaryDirectory(
            prefix="slender-launcher-integration-", dir=temporary_root if temporary_root.is_dir() else None,
        ) as directory:
            root = Path(directory)
            host = Session(
                SessionOptions(Path(GAME), "host", "127.0.0.1", 0),
                lambda *event: notify(host_events, *event), data_dir=root / "host-data",
            )
            guest = None
            with patch("launcher_core.start_game", side_effect=headless):
                host.start()
                try:
                    deadline = time.monotonic() + 30
                    code = None
                    while time.monotonic() < deadline and code is None:
                        kind, value = events.get(timeout=15)
                        self.assertNotEqual(kind, "error", value)
                        if kind == "invitation":
                            code = value
                    self.assertIsNotNone(code, host_events)
                    guest = Session(
                        # The host's chapter in the invitation must override this option.
                        SessionOptions(Path(GAME), "guest", code=code, chapter="menu"),
                        lambda *event: notify(guest_events, *event), data_dir=root / "guest-data",
                    )
                    guest.start()
                    deadline = time.monotonic() + 90
                    paired = False
                    while time.monotonic() < deadline:
                        errors = [value for kind, value in host_events + guest_events if kind == "error"]
                        self.assertEqual(errors, [])
                        run_host = next((Path(value) for kind, value in host_events if kind == "session"), None)
                        run_guest = next((Path(value) for kind, value in guest_events if kind == "session"), None)
                        if run_host and run_guest:
                            host_box = run_host / "host/mailbox"
                            guest_box = run_guest / "guest/mailbox"
                            try:
                                host_pose = (host_box / "out.pose").read_bytes()
                                guest_pose = (guest_box / "out.pose").read_bytes()
                                layout = (host_box / "out.pages").read_bytes()
                                received = (guest_box / "in.pages").read_bytes()
                                reply = (guest_box / "out.pages").read_bytes()
                                paired = (
                                    b"Level02_TheEightPages" in host_pose and
                                    b"Level02_TheEightPages" in guest_pose and
                                    layout.startswith(b"PGL2\t") and len(layout.splitlines()) == 9 and
                                    received.startswith(b"PGL2\t") and
                                    reply.startswith(b"PGR2\t") and reply.split(b"\t")[2] != b"0" and
                                    (host_box / "in.pose").exists() and (guest_box / "in.pose").exists()
                                )
                                for run, role in ((run_host, "host"), (run_guest, "guest")):
                                    log = (run / role / "ue4ss/UE4SS.log").read_text(encoding="utf-8", errors="replace")
                                    self.assertNotIn("Presence sync stopped:", log)
                                    self.assertNotIn("Peer avatar unavailable:", log)
                                    paired = paired and "Peer avatar spawned in " in log and "Peer marker spawned in " in log
                            except (FileNotFoundError, PermissionError):
                                pass
                        if paired:
                            break
                        time.sleep(0.2)
                    if not paired:
                        for role, entries in (("host", host_events), ("guest", guest_events)):
                            run = next((Path(value) for kind, value in entries if kind == "session"), None)
                            if run:
                                log = run / role / "ue4ss/UE4SS.log"
                                if log.exists():
                                    print(f"{role} UE4SS tail:\n{log.read_text(encoding='utf-8', errors='replace')[-10000:]}")
                    self.assertTrue(paired, (host_events, guest_events))
                    self.assertEqual(len(clients), 2)
                    self.assertTrue(all(client.poll() is None for client in clients))
                finally:
                    host.cancel()
                    if guest:
                        guest.cancel()
                    host.thread.join(timeout=25)
                    if guest:
                        guest.thread.join(timeout=25)
                self.assertFalse(host.thread.is_alive())
                self.assertTrue(guest is None or not guest.thread.is_alive())
                self.assertTrue(all(client.poll() is not None for client in clients))
                self.assertFalse(any(kind == "error" for kind, _ in host_events + guest_events), (host_events, guest_events))


if __name__ == "__main__":
    unittest.main()
