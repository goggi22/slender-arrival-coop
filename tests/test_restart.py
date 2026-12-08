from pathlib import Path
import unittest

try:
    from lupa.lua54 import LuaRuntime
except ImportError:
    LuaRuntime = None


SCRIPTS = Path(__file__).resolve().parents[1] / "Mods/SlenderArrivalCoop/Scripts"


@unittest.skipUnless(LuaRuntime, "install requirements-test.txt for Lua restart tests")
class RestartTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.globals().scripts = SCRIPTS.as_posix()
        self.h = self.lua.execute('''
package.path = scripts .. "/?.lua;" .. package.path
local h = { files = {}, travels = {}, address = 1, map = "Level02_TheEightPages", logs = {} }
local world = {
    IsValid = function() return true end,
    GetAddress = function() return h.address end,
    GetFullName = function() return "World /Game/Maps/Slender/" .. h.map .. "." .. h.map end,
}
package.loaded.UEHelpers = {
    GetWorld = function() return world end,
    GetGameplayStatics = function() return { OpenLevel = function(_, _, map) h.travels[#h.travels + 1] = map end } end,
}
FName = function(value) return value end
LoopInGameThreadWithDelay = function(_, tick) h.tick = tick; return 1 end
CancelDelayedAction = function() h.cancelled = true end
os.remove = function(path) h.files[path] = nil end
io.open = function(path, mode)
    if mode == "rb" then
        if not h.files[path] then return end
        return { read = function() return h.files[path] end, close = function() return true end }
    end
    return { write = function(_, data) h.files[path] = data; return true end, close = function() return true end }
end
require("restart").start("/mailbox", function(message) h.logs[#h.logs + 1] = message end)
return h
''')
        self.h.tick()

    def tearDown(self):
        self.assertFalse(self.h.cancelled)

    def test_local_reload_announces_the_actual_chapter(self):
        self.h.map, self.h.address = "Level03_IntoTheAbyss", 2
        self.h.tick()
        self.h.address = 3
        self.h.tick()
        self.assertEqual(self.h.files["/mailbox/out.restart"], "SLR2\t1\t/Game/Maps/Slender/Level03_IntoTheAbyss\n")

    def test_delayed_previous_chapter_restart_does_not_reload_the_next_chapter(self):
        self.h.map, self.h.address = "Level03_IntoTheAbyss", 2
        self.h.files["/mailbox/in.restart"] = "SLR2\t4\t/Game/Maps/Slender/Level02_TheEightPages\n"
        for _ in range(30):
            self.h.tick()
        self.assertEqual(len(self.h.travels), 0)
        self.h.map, self.h.address = "Level02_TheEightPages", 3
        self.h.tick()
        self.assertEqual(len(self.h.travels), 0, "discarded cross-chapter restart must stay discarded on revisit")
        self.h.map, self.h.address = "Level03_IntoTheAbyss", 4
        self.h.files["/mailbox/in.restart"] = "SLR2\t5\t/Game/Maps/Slender/Level03_IntoTheAbyss\n"
        self.h.tick()
        self.assertEqual(list(self.h.travels.values()), ["/Game/Maps/Slender/Level03_IntoTheAbyss"])

    def test_duplicate_request_reloads_only_once(self):
        self.h.files["/mailbox/in.restart"] = "SLR2\t1\t/Game/Maps/Slender/Level02_TheEightPages\n"
        for _ in range(40):
            self.h.tick()
        self.assertEqual(len(self.h.travels), 1)

    def test_leaving_chapter_stops_its_restart_burst(self):
        self.h.address = 2
        self.h.tick()
        previous = self.h.files["/mailbox/out.restart"]
        self.h.map, self.h.address = "SlenderMainMenu", 3
        for _ in range(30):
            self.h.tick()
        self.assertEqual(self.h.files["/mailbox/out.restart"], previous)
