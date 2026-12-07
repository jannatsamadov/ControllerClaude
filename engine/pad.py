"""Universal controller input.

Main backend: SDL2 GameController through pygame (Xbox, 8BitDo in any mode, DualSense/DualShock with
touchpad + mic button, Switch Pro, most others). Fallback: Windows XInput (Xbox-type pads only).
Every backend returns the same state: button names, axes in -1..1 (sticks, Y up = +) / 0..1 (triggers),
touchpad fingers, and "has" = the buttons this controller really sends. Raw buttons outside the standard
layout (extra buttons of some pads) come as J<index>.
"""
import os
import re

os.environ.setdefault("SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "1")  # read input while other windows have focus
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

# SDL GameController button index -> our name (SDL_GameControllerButton order)
SDL_BUTTONS = ["A", "B", "X", "Y", "BACK", "GUIDE", "START", "L3", "R3", "LB", "RB",
               "UP", "DOWN", "LEFT", "RIGHT", "MISC", "P1", "P2", "P3", "P4", "TOUCH"]
# SDL mapping-string names -> our names
MAPPED = {"a": "A", "b": "B", "x": "X", "y": "Y", "back": "BACK", "guide": "GUIDE", "start": "START",
          "leftstick": "L3", "rightstick": "R3", "leftshoulder": "LB", "rightshoulder": "RB",
          "dpup": "UP", "dpdown": "DOWN", "dpleft": "LEFT", "dpright": "RIGHT", "misc1": "MISC",
          "paddle1": "P1", "paddle2": "P2", "paddle3": "P3", "paddle4": "P4", "touchpad": "TOUCH",
          "lefttrigger": "LT", "righttrigger": "RT"}
TRIGGER_ON = 0.5


def empty_state():
    return {"connected": False, "name": "", "backend": "", "buttons": set(), "has": [],
            "axes": {"LX": 0.0, "LY": 0.0, "RX": 0.0, "RY": 0.0, "LT": 0.0, "RT": 0.0},
            "touch": {}, "touch_seen": False}


class SdlPad:
    backend = "SDL"

    def __init__(self):
        import pygame
        from pygame._sdl2 import controller
        self.pg, self.ctl = pygame, controller
        pygame.init()
        controller.init()
        self.c = None
        self.j = None
        self.has, self.extra = [], []
        self.touch = {}
        self.touch_seen = False
        self._retry = 0

    def _open_any(self):
        self.pg.event.pump()
        for i in range(self.ctl.get_count()):
            if self.ctl.is_controller(i):
                try:
                    self.c = self.ctl.Controller(i)
                    self.touch, self.touch_seen = {}, False
                    self._layout()
                    return
                except Exception:
                    pass

    def _layout(self):
        """Which buttons the pad has (from its SDL mapping) and which raw buttons the mapping leaves out."""
        try:
            m = self.c.get_mapping() or {}
        except Exception:
            m = {}
        self.has = [n for n in SDL_BUTTONS + ["LT", "RT"] if n in {MAPPED[k] for k in m if k in MAPPED}] \
            if m else SDL_BUTTONS + ["LT", "RT"]
        used = {v for v in m.values() if isinstance(v, str) and re.fullmatch(r"b\d+", v)}
        try:
            self.j = self.c.as_joystick()
            n = self.j.get_numbuttons()
        except Exception:
            self.j, n = None, 0
        self.extra = [i for i in range(n) if f"b{i}" not in used] if m else []

    def poll(self):
        pg = self.pg
        for e in pg.event.get():
            if e.type == pg.CONTROLLERDEVICEREMOVED and self.c is not None and not self.c.attached():
                self.c = None
            elif e.type in (pg.CONTROLLERTOUCHPADDOWN, pg.CONTROLLERTOUCHPADMOTION):
                self.touch[e.finger] = (e.x, e.y)
                self.touch_seen = True
            elif e.type == pg.CONTROLLERTOUCHPADUP:
                self.touch.pop(e.finger, None)
        if self.c is None or not self.c.attached():
            self.c = None
            self._retry += 1
            if self._retry % 60 == 1:   # about twice a second
                self._open_any()
            if self.c is None:
                return empty_state()
        c = self.c
        buttons = set()
        for i, name in enumerate(SDL_BUTTONS):
            try:
                if c.get_button(i):
                    buttons.add(name)
            except Exception:
                break
        for i in self.extra:
            try:
                if self.j.get_button(i):
                    buttons.add(f"J{i}")
            except Exception:
                break
        ax = lambda i: c.get_axis(i) / 32767.0
        axes = {"LX": ax(0), "LY": -ax(1), "RX": ax(2), "RY": -ax(3),
                "LT": max(0.0, ax(4)), "RT": max(0.0, ax(5))}
        axes = {k: max(-1.0, min(1.0, v)) for k, v in axes.items()}
        if axes["LT"] >= TRIGGER_ON:
            buttons.add("LT")
        if axes["RT"] >= TRIGGER_ON:
            buttons.add("RT")
        return {"connected": True, "name": str(c.name).strip("() "), "backend": self.backend, "buttons": buttons,
                "has": self.has + [f"J{i}" for i in self.extra],
                "axes": axes, "touch": dict(self.touch), "touch_seen": self.touch_seen}

    def rumble(self, strength=0.4, ms=120):
        try:
            if self.c is not None:
                self.c.rumble(strength, strength, ms)
        except Exception:
            pass


XINPUT_HAS = ["A", "B", "X", "Y", "BACK", "START", "L3", "R3", "LB", "RB", "UP", "DOWN", "LEFT", "RIGHT", "LT", "RT"]


class XInputPad:
    backend = "XInput"

    def __init__(self):
        import xinput
        self.x = xinput

    def poll(self):
        st = self.x.get_state(0)
        if st is None:
            return empty_state()
        gp = st.Gamepad
        names = {"DPAD_UP": "UP", "DPAD_DOWN": "DOWN", "DPAD_LEFT": "LEFT", "DPAD_RIGHT": "RIGHT"}
        buttons = {names.get(n, n) for n in self.x.pressed_names(gp)}
        axes = {"LX": gp.sThumbLX / 32767, "LY": gp.sThumbLY / 32767,
                "RX": gp.sThumbRX / 32767, "RY": gp.sThumbRY / 32767,
                "LT": gp.bLeftTrigger / 255, "RT": gp.bRightTrigger / 255}
        axes = {k: max(-1.0, min(1.0, v)) for k, v in axes.items()}
        if axes["LT"] >= TRIGGER_ON:
            buttons.add("LT")
        if axes["RT"] >= TRIGGER_ON:
            buttons.add("RT")
        return {"connected": True, "name": "XInput controller", "backend": self.backend,
                "buttons": buttons, "has": XINPUT_HAS, "axes": axes, "touch": {}, "touch_seen": False}

    def rumble(self, strength=0.4, ms=120):
        pass


def open_pad():
    try:
        return SdlPad()
    except Exception:
        return XInputPad()
