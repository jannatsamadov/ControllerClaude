"""Universal controller input.

Main backend: SDL3's gamepad API through ctypes (Xbox, 8BitDo in any mode, DualSense/DualShock with
touchpad + mic button, Switch Pro, most others). SDL3.dll sits next to this file (zlib licence,
SDL3-LICENSE.txt), so no Python package is needed and any Python 3.8+ works.
Fallback: Windows XInput (Xbox-type pads only).
Every backend returns the same state: button names, axes in -1..1 (sticks, Y up = +) / 0..1 (triggers),
touchpad fingers, and "has" = the buttons this controller really sends. Raw buttons outside the standard
layout (extra buttons of some pads) come as J<index>.
"""
import ctypes
import os
import re

SDL_DLL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "SDL3.dll")
# SDL gamepad button index -> our name (SDL_GamepadButton order; 16-19 are the paddles)
SDL_BUTTONS = ["A", "B", "X", "Y", "BACK", "GUIDE", "START", "L3", "R3", "LB", "RB",
               "UP", "DOWN", "LEFT", "RIGHT", "MISC", "P1", "P2", "P3", "P4", "TOUCH",
               "MISC2", "MISC3", "MISC4", "MISC5", "MISC6"]
SDL_INIT_GAMEPAD = 0x2000
TRIGGER_ON = 0.5


def empty_state():
    return {"connected": False, "name": "", "backend": "", "buttons": set(), "has": [],
            "axes": {"LX": 0.0, "LY": 0.0, "RX": 0.0, "RY": 0.0, "LT": 0.0, "RT": 0.0},
            "touch": {}, "touch_seen": False}


class SdlPad:
    backend = "SDL"

    def __init__(self):
        sdl = ctypes.CDLL(SDL_DLL)
        P, B, I = ctypes.c_void_p, ctypes.c_bool, ctypes.c_int
        F = ctypes.POINTER(ctypes.c_float)

        def fn(name, res, *args):
            f = getattr(sdl, name)
            f.restype, f.argtypes = res, list(args)
            return f

        hint = fn("SDL_SetHint", B, ctypes.c_char_p, ctypes.c_char_p)
        hint(b"SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", b"1")   # read input while other windows have focus
        hint(b"SDL_JOYSTICK_THREAD", b"1")                    # raw input messages on SDL's own thread: we pump no window
        hint(b"SDL_JOYSTICK_RAWINPUT", b"1")                  # Xbox-type pads by raw input: their real name, not "XInput Controller #1"
        if not fn("SDL_Init", B, ctypes.c_uint32)(SDL_INIT_GAMEPAD):
            raise OSError(fn("SDL_GetError", ctypes.c_char_p)())
        fn("SDL_SetJoystickEventsEnabled", None, B)(False)    # no event queue: SDL_UpdateGamepads, then read the state
        fn("SDL_SetGamepadEventsEnabled", None, B)(False)
        self.update = fn("SDL_UpdateGamepads", None)
        self.list_pads = fn("SDL_GetGamepads", ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(I))
        self.free = fn("SDL_free", None, P)
        self.open = fn("SDL_OpenGamepad", P, ctypes.c_uint32)
        self.close = fn("SDL_CloseGamepad", None, P)
        self.connected = fn("SDL_GamepadConnected", B, P)
        self.name = fn("SDL_GetGamepadName", ctypes.c_char_p, P)
        self.mapping = fn("SDL_GetGamepadMapping", P, P)
        self.has_button = fn("SDL_GamepadHasButton", B, P, I)
        self.has_axis = fn("SDL_GamepadHasAxis", B, P, I)
        self.button = fn("SDL_GetGamepadButton", B, P, I)
        self.axis = fn("SDL_GetGamepadAxis", ctypes.c_int16, P, I)
        self.joystick = fn("SDL_GetGamepadJoystick", P, P)
        self.num_raw = fn("SDL_GetNumJoystickButtons", I, P)
        self.raw = fn("SDL_GetJoystickButton", B, P, I)
        self.num_pads = fn("SDL_GetNumGamepadTouchpads", I, P)
        self.num_fingers = fn("SDL_GetNumGamepadTouchpadFingers", I, P, I)
        self.finger = fn("SDL_GetGamepadTouchpadFinger", B, P, I, I, ctypes.POINTER(B), F, F, F)
        self.rumble_ = fn("SDL_RumbleGamepad", B, P, ctypes.c_uint16, ctypes.c_uint16, ctypes.c_uint32)
        self.sdl = sdl   # keeps the DLL loaded
        self.g = None
        self.j = None
        self.has, self.extra = [], []
        self.touch = {}
        self.touch_seen = False
        self._retry = 0

    def _open_any(self):
        n = ctypes.c_int(0)
        ids = self.list_pads(ctypes.byref(n))
        found = [ids[i] for i in range(n.value)] if ids else []
        if ids:
            self.free(ids)
        for jid in found:
            g = self.open(jid)
            if g:
                self.g = g
                self.touch, self.touch_seen = {}, False
                self._layout()
                return

    def _layout(self):
        """Which buttons the pad has and which raw buttons its SDL mapping leaves out."""
        g = self.g
        self.has = [name for i, name in enumerate(SDL_BUTTONS) if self.has_button(g, i)]
        self.has += [name for name, i in (("LT", 4), ("RT", 5)) if self.has_axis(g, i)]
        m = self.mapping(g)
        text = ctypes.cast(m, ctypes.c_char_p).value.decode("utf-8", "replace") if m else ""
        if m:
            self.free(m)
        used = set(re.findall(r":(b\d+)(?=,|$)", text))
        self.j = self.joystick(g)
        n = self.num_raw(self.j) if self.j else 0
        self.extra = [i for i in range(n) if f"b{i}" not in used] if text else []

    def poll(self):
        self.update()
        if self.g is not None and not self.connected(self.g):
            self.close(self.g)
            self.g = None
        if self.g is None:
            self._retry += 1
            if self._retry % 60 == 1:   # about twice a second
                self._open_any()
            if self.g is None:
                return empty_state()
        g = self.g
        buttons = {name for i, name in enumerate(SDL_BUTTONS) if self.button(g, i)}
        buttons |= {f"J{i}" for i in self.extra if self.raw(self.j, i)}
        ax = lambda i: self.axis(g, i) / 32767.0   # noqa: E731
        axes = {"LX": ax(0), "LY": -ax(1), "RX": ax(2), "RY": -ax(3),
                "LT": max(0.0, ax(4)), "RT": max(0.0, ax(5))}
        axes = {k: max(-1.0, min(1.0, v)) for k, v in axes.items()}
        if axes["LT"] >= TRIGGER_ON:
            buttons.add("LT")
        if axes["RT"] >= TRIGGER_ON:
            buttons.add("RT")
        touch = {}
        down, x, y, pressure = ctypes.c_bool(), ctypes.c_float(), ctypes.c_float(), ctypes.c_float()
        for tp in range(self.num_pads(g)):
            for f in range(self.num_fingers(g, tp)):
                if self.finger(g, tp, f, ctypes.byref(down), ctypes.byref(x), ctypes.byref(y), ctypes.byref(pressure)) \
                        and down.value:
                    touch[f] = (x.value, y.value)
        if touch:
            self.touch_seen = True
        self.touch = touch
        name = (self.name(g) or b"").decode("utf-8", "replace").strip("() ")
        return {"connected": True, "name": name, "backend": self.backend, "buttons": buttons,
                "has": self.has + [f"J{i}" for i in self.extra],
                "axes": axes, "touch": dict(touch), "touch_seen": self.touch_seen}

    def rumble(self, strength=0.4, ms=120):
        try:
            if self.g is not None:
                level = int(max(0.0, min(1.0, strength)) * 65535)
                self.rumble_(self.g, level, level, int(ms))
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
