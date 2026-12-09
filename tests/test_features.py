"""Every controller feature has a test here, run against the default profiles (engine/defaults.json).

A commit that breaks or deletes a feature is refused: .githooks/pre-commit runs this file.
Run it by hand:  .venv\\Scripts\\python.exe -m unittest discover -s tests -v
A new feature gets a new test here in the same commit; changing what a button does means changing its test.
"""
import json
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "engine"))

import engine as E  # noqa: E402

EDITOR = "Projects - Antigravity IDE"
BROWSER = "Google - Chrome"


class FakePad:
    def __init__(self):
        self.buttons = set()
        self.axes = {"LX": 0.0, "LY": 0.0, "RX": 0.0, "RY": 0.0, "LT": 0.0, "RT": 0.0}

    def poll(self):
        return {"connected": True, "name": "test pad", "backend": "test", "buttons": set(self.buttons),
                "has": [], "axes": dict(self.axes), "touch": {}, "touch_seen": False}

    def rumble(self, *args):
        pass


class Rig(unittest.TestCase):
    """The engine with a fake controller, a fake clock and every keyboard / mouse output recorded."""

    def setUp(self):
        self.t = 100.0
        self.title = EDITOR
        self.out = []
        self.pad = FakePad()
        rec = lambda name: (lambda *a, **k: self.out.append((name,) + a))  # noqa: E731
        patches = [
            mock.patch.object(E, "PROFILES", os.path.join(ROOT, "tests", "no-profiles.json")),
            mock.patch.object(E.padmod, "open_pad", lambda: self.pad),
            mock.patch.object(E.time, "perf_counter", lambda: self.t),
            mock.patch.object(E.winio, "foreground_title", lambda: self.title),
            mock.patch.object(E.winio, "foreground_fullscreen", lambda: False),
            mock.patch.object(E.winio, "wheel", lambda n: n and self.out.append(("wheel", n))),
            mock.patch.object(E.winio, "hwheel", lambda n: n and self.out.append(("hwheel", n))),
            mock.patch.object(E.winio, "move_relative", lambda x, y: (x or y) and self.out.append(("move", x, y))),
        ]
        for name in ("combo", "type_text", "key_down", "key_up", "mouse_button"):
            patches.append(mock.patch.object(E.winio, name, rec(name)))
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.eng = E.Engine()
        self.run_for(0.05)

    # ---- helpers ----
    def run_for(self, secs):
        end = self.t + secs
        while self.t < end:
            self.t += 0.008
            self.eng.step()

    def down(self, *buttons):
        self.pad.buttons.update(buttons)
        self.run_for(0.02)

    def up(self, *buttons):
        self.pad.buttons.difference_update(buttons)
        self.run_for(0.02)

    def tap(self, b, secs=0.1):
        self.down(b)
        self.run_for(secs)
        self.up(b)

    def keys(self):
        return [o[1] for o in self.out if o[0] == "combo"]


class Buttons(Rig):
    def test_x_is_enter(self):
        self.tap("X")
        self.assertEqual(self.keys(), ["enter"])

    def test_b_short_is_esc(self):
        self.tap("B", 0.1)
        self.assertEqual(self.keys(), ["esc"])

    def test_b_held_is_backspace_not_esc(self):
        self.tap("B", 0.6)
        self.assertIn("backspace", self.keys())
        self.assertNotIn("esc", self.keys())

    def test_back_alone_types_compact(self):
        self.tap("BACK", 0.1)
        self.assertIn(("type_text", "/compact"), [o[:2] for o in self.out])

    def test_back_plus_x_is_shift_tab(self):
        self.down("BACK")
        self.tap("X")
        self.up("BACK")
        self.assertEqual(self.keys(), ["shift+tab"])

    def test_back_plus_start_pauses_and_resumes(self):
        self.down("BACK")
        self.tap("START")
        self.up("BACK")
        self.assertEqual(self.eng.paused(), "manual")
        self.tap("X")
        self.assertEqual(self.keys(), [], "paused: buttons send nothing")
        self.down("BACK")
        self.tap("START")
        self.up("BACK")
        self.assertEqual(self.eng.paused(), "")


class Sticks(Rig):
    def push_right_stick_up(self):
        self.pad.axes["RY"] = 1.0
        self.run_for(0.3)
        self.pad.axes["RY"] = 0.0
        self.run_for(0.05)

    def test_right_stick_scrolls(self):
        self.push_right_stick_up()
        self.assertTrue(any(o[0] == "wheel" for o in self.out))
        self.assertEqual(self.keys(), [], "scrolling must not press arrow keys (Up recalls old prompts in Claude)")

    def test_r3_turns_right_stick_into_arrow_keys(self):
        self.tap("R3")
        self.assertTrue(self.eng.manual_arrows)
        self.push_right_stick_up()
        self.assertIn("up", self.keys())

    def test_arrow_mode_ends_when_the_window_changes(self):
        self.tap("R3")
        self.title = BROWSER
        self.run_for(0.4)
        self.assertFalse(self.eng.manual_arrows)
        self.title = EDITOR
        self.run_for(0.4)
        self.out.clear()
        self.push_right_stick_up()
        self.assertEqual(self.keys(), [])
        self.assertTrue(any(o[0] == "wheel" for o in self.out))


class Defaults(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(ROOT, "engine", "defaults.json"), encoding="utf-8") as f:
            self.d = json.load(f)

    def test_start_menu_starts_with_reload_window(self):
        self.assertEqual(self.d["templates"][0]["action"], "vscode:workbench.action.reloadWindow")

    def test_focus_claude_is_an_option_not_a_button(self):
        self.assertFalse(self.d["settings"]["focus_on_ask"])
        for p in self.d["profiles"]:
            for col in ("map", "layer", "hold"):
                self.assertNotIn("vscode:claude-vscode.focus", p.get(col, {}).values(), f"{p['name']} {col}")

    def test_every_profile_has_a_hold_column(self):
        for p in self.d["profiles"]:
            self.assertTrue(p.get("hold"), p["name"])


if __name__ == "__main__":
    unittest.main()
