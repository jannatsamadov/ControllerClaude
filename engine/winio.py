"""Windows output: mouse, keyboard, text typing and foreground window title via SendInput (ctypes only)."""
import ctypes
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)

ULONG_PTR = ctypes.c_size_t
INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP = 0x0002, 0x0004
MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP = 0x0008, 0x0010
MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP = 0x0020, 0x0040
MOUSEEVENTF_WHEEL = 0x0800
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


def _send(*inputs):
    arr = (INPUT * len(inputs))(*inputs)
    user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))


def _mouse(flags, dx=0, dy=0, data=0):
    i = INPUT(type=INPUT_MOUSE)
    i.u.mi = MOUSEINPUT(dx, dy, ctypes.c_uint32(data).value, flags, 0, 0)
    return i


def _key(vk, flags=0, scan=0):
    i = INPUT(type=INPUT_KEYBOARD)
    i.u.ki = KEYBDINPUT(vk, scan, flags, 0, 0)
    return i


# ---- mouse ----
def move_relative(dx, dy):
    if dx or dy:
        _send(_mouse(MOUSEEVENTF_MOVE, int(dx), int(dy)))


def wheel(amount):
    """Positive = up, negative = down (in WHEEL_DELTA units, 120 = one notch)."""
    if amount:
        _send(_mouse(MOUSEEVENTF_WHEEL, data=int(amount)))


def hwheel(amount):
    """Positive = right, negative = left."""
    if amount:
        _send(_mouse(0x01000, data=int(amount)))


BUTTON_FLAGS = {
    "left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
    "right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
    "middle": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
}


def mouse_button(name, down):
    d, u = BUTTON_FLAGS[name]
    _send(_mouse(d if down else u))


# ---- keyboard ----
VK = {
    "ctrl": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "enter": 0x0D, "esc": 0x1B,
    "tab": 0x09, "space": 0x20, "backspace": 0x08, "delete": 0x2E, "home": 0x24, "end": 0x23,
    "pgup": 0x21, "pgdn": 0x22, "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
    "insert": 0x2D, "menu": 0x5D, "`": 0xC0, "-": 0xBD, "=": 0xBB, "[": 0xDB, "]": 0xDD,
    ";": 0xBA, "'": 0xDE, ",": 0xBC, ".": 0xBE, "/": 0xBF, "\\": 0xDC,
    "volup": 0xAF, "voldown": 0xAE, "mute": 0xAD, "play": 0xB3,
}
for n in range(1, 13):
    VK[f"f{n}"] = 0x70 + n - 1
for c in "abcdefghijklmnopqrstuvwxyz0123456789":
    VK[c] = ord(c.upper())
# more keys the panel can take from the keyboard
for n in range(13, 25):
    VK[f"f{n}"] = 0x70 + n - 1
for n in range(10):
    VK[f"num{n}"] = 0x60 + n
VK.update({"num*": 0x6A, "num+": 0x6B, "num-": 0x6D, "num.": 0x6E, "num/": 0x6F,
           "capslock": 0x14, "printscreen": 0x2C, "scrolllock": 0x91, "pause": 0x13, "numlock": 0x90,
           "next": 0xB0, "prev": 0xB1, "stop": 0xB2, "browserback": 0xA6, "browserforward": 0xA7})

EXTENDED = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2E}


def key_down(name):
    vk = VK[name]
    _send(_key(vk, KEYEVENTF_EXTENDEDKEY if vk in EXTENDED else 0))


def key_up(name):
    vk = VK[name]
    _send(_key(vk, KEYEVENTF_KEYUP | (KEYEVENTF_EXTENDEDKEY if vk in EXTENDED else 0)))


def combo(spec):
    """'ctrl+shift+tab' -> press all in order, release in reverse."""
    keys = [k.strip().lower() for k in spec.split("+") if k.strip()]
    for k in keys:
        key_down(k)
    for k in reversed(keys):
        key_up(k)


def type_text(text, enter=False):
    """Type unicode text into the focused window, optionally press Enter."""
    inputs = []
    for ch in text:
        inputs.append(_key(0, KEYEVENTF_UNICODE, ord(ch)))
        inputs.append(_key(0, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, ord(ch)))
    if inputs:
        _send(*inputs)
    if enter:
        key_down("enter")
        key_up("enter")


# ---- window ----
def foreground_title():
    hwnd = user32.GetForegroundWindow()
    length = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value


class RECT(ctypes.Structure):
    _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG), ("right", wintypes.LONG), ("bottom", wintypes.LONG)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", RECT), ("rcWork", RECT), ("dwFlags", wintypes.DWORD)]


user32.GetForegroundWindow.restype = wintypes.HWND
user32.MonitorFromWindow.restype = wintypes.HANDLE
user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MONITORINFO)]
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(RECT)]
user32.IsZoomed.argtypes = [wintypes.HWND]
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
SHELL_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"}


def foreground_fullscreen():
    """The foreground window covers its whole monitor and is not just maximized: a game, a full-screen video.
    The desktop and the taskbar don't count."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd or user32.IsZoomed(hwnd):
        return False
    cls = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(hwnd, cls, 64)
    if cls.value in SHELL_CLASSES:
        return False
    r, mi = RECT(), MONITORINFO()
    mi.cbSize = ctypes.sizeof(MONITORINFO)
    mon = user32.MonitorFromWindow(hwnd, 2)       # MONITOR_DEFAULTTONEAREST
    if not user32.GetWindowRect(hwnd, ctypes.byref(r)) or not user32.GetMonitorInfoW(mon, ctypes.byref(mi)):
        return False
    m = mi.rcMonitor
    return r.left <= m.left and r.top <= m.top and r.right >= m.right and r.bottom >= m.bottom
