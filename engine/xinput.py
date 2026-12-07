"""Minimal XInput reader using only the Windows system DLL (no third-party packages)."""
import ctypes
from ctypes import wintypes

class XINPUT_GAMEPAD(ctypes.Structure):
    _fields_ = [
        ("wButtons", wintypes.WORD),
        ("bLeftTrigger", ctypes.c_ubyte),
        ("bRightTrigger", ctypes.c_ubyte),
        ("sThumbLX", ctypes.c_short),
        ("sThumbLY", ctypes.c_short),
        ("sThumbRX", ctypes.c_short),
        ("sThumbRY", ctypes.c_short),
    ]

class XINPUT_STATE(ctypes.Structure):
    _fields_ = [("dwPacketNumber", wintypes.DWORD), ("Gamepad", XINPUT_GAMEPAD)]

BUTTONS = {
    0x0001: "DPAD_UP", 0x0002: "DPAD_DOWN", 0x0004: "DPAD_LEFT", 0x0008: "DPAD_RIGHT",
    0x0010: "START", 0x0020: "BACK", 0x0040: "L3", 0x0080: "R3",
    0x0100: "LB", 0x0200: "RB", 0x1000: "A", 0x2000: "B", 0x4000: "X", 0x8000: "Y",
}

_dll = ctypes.WinDLL("xinput1_4.dll")
_dll.XInputGetState.argtypes = [wintypes.DWORD, ctypes.POINTER(XINPUT_STATE)]


def get_state(index=0):
    """Return XINPUT_STATE for pad `index` or None if disconnected."""
    st = XINPUT_STATE()
    if _dll.XInputGetState(index, ctypes.byref(st)) != 0:
        return None
    return st


def pressed_names(gp):
    return {name for bit, name in BUTTONS.items() if gp.wButtons & bit}
