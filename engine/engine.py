"""ControllerClaude engine.

Reads any game controller (pad.py), turns it into mouse / keyboard / text / editor commands per profile,
and serves the panel (ui/index.html) plus a small API on http://127.0.0.1:47800 for the editor extension
and the Claude Code hook. Run: .venv\\Scripts\\pythonw.exe engine\\engine.py
"""
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import pad as padmod  # noqa: E402
import winio  # noqa: E402

PORT = int(os.environ.get("CONTROLLER_CLAUDE_PORT", "47800"))
DEFAULTS = os.path.join(HERE, "defaults.json")
PROFILES = os.path.join(HERE, "profiles.json")
LOGFILE = os.path.join(HERE, "engine.log")
# not under AppData: Microsoft Store Python quietly redirects AppData writes into its own package folder
HOME_FILE = os.path.join(os.path.expanduser("~"), ".controller-claude", "home.txt")
FRAME = 1 / 125
EDITOR_FG = re.compile(r"Visual Studio Code|Antigravity|Cursor|Windsurf", re.I)
REPEAT_KEYS = {"up", "down", "left", "right", "pgup", "pgdn", "tab", "shift+tab", "backspace", "delete",
               "ctrl+pgup", "ctrl+pgdn"}
VOICE_HOLD = 0.45          # held longer = push-to-talk (stops on release); shorter = toggle (stays on)
MENU_TIMEOUT = 600         # a Claude choice counts as open at most this long
TAP_TIME = 0.45            # BACK let go within this, alone = BACK's own action (its cell in the BACK + column)
HOLD_TIME = 0.4            # a button with a Hold action: let go sooner = its Press action, held longer = Hold
WORD_AFTER = 1.5           # Backspace / Delete held this long: whole words (Ctrl+Backspace / Ctrl+Delete)
LATE_NOTICE = 30.0        # Notification(permission_prompt) repeats a PermissionRequest ~6 s later
TEST_TTL = 2.0             # the focused panel renews test mode every ~0.7 s; it ends by itself when the panel goes
NOTIFY_GAP = 1.5           # at most one "Claude finished / asks" vibration per this many seconds
MIC_PATTERN = re.compile(r"controller|dualsense|dualshock|8bitdo|gamepad|xbox|wireless controller", re.I)


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_config():
    defaults = load_json(DEFAULTS)
    cfg = load_json(PROFILES) if os.path.exists(PROFILES) else json.loads(json.dumps(defaults))
    for key in ("settings", "templates", "profiles"):
        cfg.setdefault(key, defaults[key])
    for k, v in defaults["settings"].items():
        cfg["settings"].setdefault(k, v)
    return cfg


def write_log(msg):
    try:
        if os.path.exists(LOGFILE) and os.path.getsize(LOGFILE) > 200_000:
            os.replace(LOGFILE, LOGFILE + ".1")
        with open(LOGFILE, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except OSError:
        pass


def keys_of(combo):
    return [k.strip().lower() for k in combo.split("+") if k.strip()]


def window_matches(pattern, title):
    try:
        return bool(re.search(pattern or ".*", title, re.I))
    except re.error:
        return False


class Engine:
    def __init__(self):
        self.pad = padmod.open_pad()
        self.cfg = load_config()
        self.state = padmod.empty_state()
        self.title = ""
        self.fullscreen = False     # the foreground window covers its monitor: a game, a full-screen video
        self.fs_allowed = ""        # a full-screen window un-paused by hand (BACK + START)
        self.profile = self.cfg["profiles"][-1]
        self.layer_on = False
        self._tap = {}                 # layer button (BACK) -> when it went down, while no other button joined it
        self._pending = {}             # button with a Hold action -> when it went down, not decided yet
        self.roles = {"left": "cursor", "right": "scroll"}
        self.active = {}            # button -> {"spec", "t", "next", "voice"}
        self.prev = set()
        self.manual_arrows = False  # R3: the scroll stick gives arrow keys
        self.manual_pause = False   # BACK + START: the controller sends nothing
        self._was_paused = ""
        self.menu_until = 0.0       # Claude shows a choice (hook) or the START menu is open
        self.menu_kind = ""
        self._menu_t = 0.0
        self.test_until = 0.0       # the panel is in front: presses only show there
        self._was_test = False
        self.last = None            # last pressed button, for the panel
        self._seq = 0
        self.frac = {"cx": 0.0, "cy": 0.0, "sv": 0.0, "sh": 0.0}
        self.stick_dir = {"left": None, "right": None}
        self.touch_last = None
        self.log = deque(maxlen=14)
        self.clients = []
        self.lock = threading.Lock()
        self.mic = None
        self._notify_t = 0.0
        self._title_t = 0.0
        self._last = time.perf_counter()
        self._pad_name = ""
        self._rumble = None

    def rumble(self, strength, ms):
        self._rumble = (strength, ms)   # done by the main loop: SDL is not thread-safe

    # ---------- helpers ----------
    def _log(self, what, **kw):
        """Log entries are data; the panel shows them in its own language."""
        kw.update(k=what, t=time.strftime("%H:%M:%S"))
        self.log.appendleft(kw)

    def editor_fg(self):
        return bool(EDITOR_FG.search(self.title))

    def menu_active(self, now=None):
        return self.menu_until > (now or time.perf_counter())

    def test_active(self, now=None):
        return self.test_until > (now or time.perf_counter())

    def set_test(self, on):
        self.test_until = time.perf_counter() + TEST_TTL if on else 0.0

    def paused(self):
        """'manual' (BACK + START), 'game' (a full-screen app has the screen) or ''."""
        if self.manual_pause:
            return "manual"
        if self.fullscreen and self.cfg["settings"].get("pause_fullscreen", True) and self.title != self.fs_allowed:
            return "game"
        return ""

    def toggle_pause(self):
        if self.paused() == "game":
            self.fs_allowed = self.title     # use the controller in this full-screen window after all
        else:
            self.manual_pause = not self.manual_pause
        self.rumble(0.5 if self.paused() else 0.25, 150)

    def send_vscode(self, msg):
        with self.lock:
            for q in self.clients:
                q.put(msg)
            return len(self.clients)

    def notify(self):
        """Claude finished or asks something: one strong vibration (setting notify_rumble). Not while paused."""
        now = time.perf_counter()
        if (not self.cfg["settings"].get("notify_rumble", True) or self.paused()
                or now - self._notify_t < NOTIFY_GAP):
            return
        self._notify_t = now
        self.rumble(0.8, 400)

    def set_menu(self, on, kind="", via=""):
        """Claude shows a choice (hook: permission / question) or the START menu opened (kind 'menu').
        A new choice vibrates and moves the keyboard focus to Claude, so the D-pad + A / B answer it.
        kind 'done' (hook: Stop) = Claude finished: vibrate."""
        now = time.perf_counter()
        if on:
            kind = kind or "menu"
            if via == "notification" and self.menu_kind == "permission" and now - self._menu_t < LATE_NOTICE:
                # the same prompt again: keep it open if still open, never vibrate twice; answered = ignore
                if self.menu_until > now:
                    self.menu_until = now + MENU_TIMEOUT
                return
            self.menu_until, self.menu_kind, self._menu_t = now + MENU_TIMEOUT, kind, now
            if kind == "menu":
                self.rumble(0.35, 90)
            else:
                self.notify()
                if self.cfg["settings"].get("focus_on_ask", False) and not self.paused():
                    # only the editor window that has focus runs it (extension side)
                    self.send_vscode({"type": "command", "command": "claude-vscode.focus"})
            self._log("menu_on", kind=kind)
            return
        if self.menu_until:
            self.menu_until = 0.0
            self._log("menu_off")
        if kind == "done":
            self.notify()
            self._log("done")

    def set_config(self, cfg):
        if not isinstance(cfg, dict) or not cfg.get("profiles"):
            raise ValueError("profiles missing")
        with open(PROFILES, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        self._release_all()
        self.cfg = load_config()
        self._title_t = 0.0

    def _find_mic(self):
        """Look for an audio input that belongs to a controller (DualSense, Xbox headset jack, ...)."""
        try:
            out = subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 "Get-PnpDevice -PresentOnly -Class AudioEndpoint | ForEach-Object FriendlyName"],
                capture_output=True, text=True, timeout=20, creationflags=0x08000000).stdout
            mics = [l.strip() for l in out.splitlines() if l.strip() and MIC_PATTERN.search(l)]
            self.mic = ", ".join(mics) if mics else ""
        except Exception as e:  # noqa: BLE001
            self.mic = ""
            write_log(f"mic check failed: {e}")

    def snapshot(self):
        st = self.state
        now = time.perf_counter()
        s = self.cfg["settings"]
        return {
            "connected": st["connected"], "name": st["name"], "backend": st["backend"],
            "buttons": sorted(st["buttons"]), "has": st.get("has", []),
            "axes": {k: round(v, 3) for k, v in st["axes"].items()},
            "touch": [list(v) for v in st["touch"].values()], "touch_seen": st["touch_seen"],
            "mic": self.mic, "profile": self.profile.get("name", ""), "title": self.title,
            "layer": self.layer_on, "roles": self.roles,
            "menu": self.menu_kind if self.menu_active(now) else "", "manual_arrows": self.manual_arrows,
            "test": self.test_active(now), "paused": self.paused(), "last": self.last,
            "lang": s.get("lang", "en"), "notify": s.get("notify_rumble", True),
            "pause_fullscreen": s.get("pause_fullscreen", True),
            "vscode_clients": len(self.clients), "log": list(self.log),
        }

    # ---------- main loop ----------
    def run(self):
        while True:
            t0 = time.perf_counter()
            try:
                self.step()
            except Exception as e:  # noqa: BLE001
                write_log(f"step error: {e!r}")
                self._log("error", msg=str(e))
                time.sleep(0.2)
            rest = FRAME - (time.perf_counter() - t0)
            if rest > 0:
                time.sleep(rest)

    def step(self):
        now = time.perf_counter()
        dt = min(0.05, now - self._last)
        self._last = now
        st = self.pad.poll()
        self.state = st
        if self._rumble:
            self.pad.rumble(*self._rumble)
            self._rumble = None
        if st["name"] != self._pad_name:
            self._pad_name = st["name"]
            if st["connected"]:
                self._log("connect", name=st["name"])
                threading.Thread(target=self._find_mic, daemon=True).start()
        if not st["connected"]:
            self._release_all()
            self.prev = set()
            time.sleep(0.1)
            return
        if now - self._title_t > 0.3:
            self._title_t = now
            self.title = winio.foreground_title()
            self.fullscreen = winio.foreground_fullscreen() and not self.editor_fg()
            for p in self.cfg["profiles"]:
                if window_matches(p.get("match"), self.title):
                    if p.get("name") != self.profile.get("name") and self.manual_arrows:
                        self.manual_arrows = False   # arrow mode stays in the window it was turned on in
                        self._log("stick", role="scroll")
                    self.profile = p
                    break
        paused = self.paused()
        if paused != self._was_paused:      # a game / BACK + START: let go of everything held
            self._release_all()
            if paused:
                self._log("pause", why=paused)
            else:
                self._log("resume")
            self._was_paused = paused
        test = self.test_active(now)
        if test and not self._was_test:     # the panel got focus: let go of held keys, voice, ...
            for b in [b for b, e in self.active.items() if not e["spec"].startswith("mouse:")]:
                self._release(b, now)
        self._was_test = test
        prof = self.profile
        base, layer, hold = prof.get("map", {}), prof.get("layer", {}), prof.get("hold", {})
        layer_btns = {b for b, s in base.items() if s == "layer"}
        pressed = st["buttons"]
        self.layer_on = bool(pressed & layer_btns)
        for b in sorted(pressed - self.prev):
            on_layer = self.layer_on and b not in layer_btns
            spec = "layer" if b in layer_btns else (layer if on_layer else base).get(b, "")
            if paused and spec != "pause":
                continue                     # a game / another app has the controller
            if b in layer_btns:
                self._tap[b] = now           # maybe a short press of BACK alone
            elif on_layer:
                self._tap.clear()            # BACK + another button: not a tap
            elif hold.get(b):
                self._pending[b] = now       # two jobs: let go soon = its Press action, held = its Hold action
                continue
            self._seq += 1
            self.last = {"b": b, "spec": spec, "layer": on_layer, "test": test, "n": self._seq}
            self._log("press", b=b, spec=spec, layer=on_layer, test=test)
            if b in layer_btns or not spec:
                continue
            if test and not spec.startswith("mouse:"):
                continue                     # the panel is in front: only the cursor and clicks work
            self._press(b, spec, now)
        for b in self.prev - pressed:
            t0 = self._tap.pop(b, None)
            if t0 is not None and now - t0 < TAP_TIME and not paused:
                self._fire(b, layer.get(b, ""), now, test, layer=True)
            if self._pending.pop(b, None) is not None and not paused:
                self._fire(b, base.get(b, ""), now, test)       # short press: its Press action
            self._release(b, now)
        self.prev = set(pressed)
        if paused:
            self.stick_dir = {"left": None, "right": None}
            self.touch_last = None
            return
        for b, t0 in list(self._pending.items()):
            if now - t0 >= HOLD_TIME:
                del self._pending[b]
                self._fire(b, hold.get(b, ""), now, test, held=True)
        self._repeat(now)
        self._sticks(st["axes"], dt, now, test)
        self._touchpad(st, test)

    # ---------- buttons ----------
    def _fire(self, b, spec, now, test, layer=False, held=False):
        """A press decided later: BACK alone and short (its cell in the BACK + column, default: type /compact),
        or a button with a Hold action (short = its Press action, held = its Hold action)."""
        self._seq += 1
        self.last = {"b": b, "spec": spec, "layer": layer, "hold": held, "test": test, "n": self._seq}
        self._log("press", b=b, spec=spec, layer=layer, hold=held, test=test)
        if spec and (not test or spec.startswith("mouse:")):
            self._press(b, spec, now)        # a short press: the caller's _release lets it go
            entry = self.active.get(b)
            if held and entry and entry["next"]:
                entry["next"] = now + 0.15   # already held: repeat soon

    def _press(self, b, spec, now):
        kind, _, arg = spec.partition(":")
        entry = {"spec": spec, "t": now, "next": None, "voice": ""}
        self.active[b] = entry
        if kind == "mouse":
            winio.mouse_button(arg, True)
        elif kind == "key":
            winio.combo(arg)
            if arg.lower() in REPEAT_KEYS:
                entry["next"] = now + 0.35
        elif kind == "holdkey":
            for k in keys_of(arg):
                winio.key_down(k)
        elif kind in ("text", "type"):
            winio.type_text(arg, enter=(kind == "text"))
        elif kind == "vscode":
            if not self.send_vscode({"type": "command", "command": arg}):
                self._log("noext")
        elif kind == "voice":
            entry["voice"] = self._voice_start()
        elif kind == "claudemenu":
            if self.editor_fg() and self.send_vscode({"type": "menu"}):
                self.set_menu(True, "menu")
        elif kind == "stickmode":
            self.manual_arrows = not self.manual_arrows
            self.rumble(0.5 if self.manual_arrows else 0.25, 120)
            self._log("stick", role="arrows" if self.manual_arrows else "scroll")
        elif kind == "pause":
            self.toggle_pause()
        # a Claude choice / the START menu is answered with Enter or Esc
        if self.menu_until and spec in ("key:enter", "key:esc"):
            self.set_menu(False)

    def _release(self, b, now):
        entry = self.active.pop(b, None)
        if not entry:
            return
        kind, _, arg = entry["spec"].partition(":")
        if kind == "mouse":
            winio.mouse_button(arg, False)
        elif kind == "holdkey":
            for k in reversed(keys_of(arg)):
                winio.key_up(k)
        elif kind == "voice":
            self._voice_stop(entry["voice"], now - entry["t"] >= VOICE_HOLD)

    def _release_all(self):
        now = time.perf_counter()
        self._pending.clear()
        for b in list(self.active):
            self._release(b, now)

    def _repeat(self, now):
        for entry in self.active.values():
            if entry["next"] and now >= entry["next"]:
                keys = entry["spec"].partition(":")[2]
                if keys.lower() in ("backspace", "delete") and now - entry["t"] >= WORD_AFTER:
                    winio.combo("ctrl+" + keys)     # held long: whole words
                    entry["next"] = now + 0.1
                else:
                    winio.combo(keys)
                    entry["next"] = now + 0.06

    # ---------- voice ----------
    def _voice_start(self):
        """Claude Code in the editor: its own dictation; elsewhere: Windows voice typing (Win+H)."""
        if self.editor_fg():
            if self.send_vscode({"type": "command", "command": "claude-vscode.toggleDictation"}):
                return "vscode"
            winio.key_down("ctrl")      # no extension: the Claude panel's own hold-Ctrl+D shortcut
            winio.key_down("d")
            return "keys"
        winio.combo("win+h")
        return "winh"

    def _voice_stop(self, how, long_hold):
        if how == "keys":
            winio.key_up("d")
            winio.key_up("ctrl")
        elif long_hold and how == "vscode":
            self.send_vscode({"type": "command", "command": "claude-vscode.toggleDictation"})
        elif long_hold and how == "winh":
            winio.combo("win+h")

    # ---------- sticks + touchpad ----------
    def _shape(self, x, y):
        dz = float(self.cfg["settings"].get("deadzone", 0.15))
        mag = (x * x + y * y) ** 0.5
        if mag < dz:
            return 0.0, 0.0
        m = min(1.0, (mag - dz) / (1 - dz))
        k = (m * m) / mag      # quadratic: small tilt = fine control
        return x * k, y * k

    def _sticks(self, axes, dt, now, test=False):
        s = self.cfg["settings"]
        roles = dict(self.profile.get("sticks") or {"left": "cursor", "right": "scroll"})
        if self.manual_arrows:                       # R3: the scroll stick gives arrow keys
            for side, role in roles.items():
                if role == "scroll":
                    roles[side] = "arrows"
        if "cursor" not in roles.values() and any(e["spec"] == "mouse:left" for e in self.active.values()):
            for side, role in roles.items():         # X held: drag / select with a stick
                if role in ("scroll", "arrows"):
                    roles[side] = "cursor"
                    break
        self.roles = roles
        cx = cy = sv = sh = 0.0
        for side in ("left", "right"):
            role = roles.get(side, "none")
            x, y = (axes["LX"], axes["LY"]) if side == "left" else (axes["RX"], axes["RY"])
            if role != "arrows" or test:
                self.stick_dir[side] = None
            if test and role != "cursor":
                continue                             # the panel is in front: no arrow keys, no scrolling
            if role == "arrows":
                self._arrows(side, x, y, now)
                continue
            fx, fy = self._shape(x, y)
            if role == "cursor":
                cx += fx * s["cursor_speed"] * dt
                cy -= fy * s["cursor_speed"] * dt
            elif role == "scroll":
                if abs(fy) >= abs(fx):
                    sv += fy * s["scroll_speed"] * dt
                else:
                    sh += fx * s["scroll_speed"] * dt
        self._emit_move(cx, cy)
        self._emit_scroll(sv, sh)

    def _emit_move(self, dx, dy):
        f = self.frac
        if dx == 0 and dy == 0:
            f["cx"] = f["cy"] = 0.0
            return
        f["cx"] += dx
        f["cy"] += dy
        ix, iy = int(f["cx"]), int(f["cy"])
        f["cx"] -= ix
        f["cy"] -= iy
        winio.move_relative(ix, iy)

    def _emit_scroll(self, v, h):
        f = self.frac
        f["sv"] = f["sv"] + v if v else 0.0
        f["sh"] = f["sh"] + h if h else 0.0
        iv, ih = int(f["sv"]), int(f["sh"])
        f["sv"] -= iv
        f["sh"] -= ih
        winio.wheel(iv)
        winio.hwheel(ih)

    def _arrows(self, side, x, y, now):
        cur = self.stick_dir[side]
        mag = max(abs(x), abs(y))
        if cur is None:
            if mag >= 0.6:
                key = ("right" if x > 0 else "left") if abs(x) > abs(y) else ("up" if y > 0 else "down")
                winio.combo(key)
                self.stick_dir[side] = [key, now + 0.4]
        elif mag < 0.35:
            self.stick_dir[side] = None
        elif now >= cur[1]:
            winio.combo(cur[0])
            cur[1] = now + (0.1 if mag > 0.95 else 0.2)

    def _touchpad(self, st, test=False):
        fingers = st["touch"]
        if not fingers:
            self.touch_last = None
            return
        pts = [fingers[k] for k in sorted(fingers)]
        x, y = pts[0]
        speed = self.cfg["settings"].get("touchpad_speed", 1600)
        if self.touch_last is not None:
            lx, ly, n = self.touch_last
            if n == len(pts):
                if len(pts) == 1:
                    winio.move_relative(int((x - lx) * speed), int((y - ly) * speed * 0.6))
                elif not test:   # two fingers = scroll
                    winio.wheel(int((ly - y) * speed * 2))
        self.touch_last = (x, y, len(pts))

    # ---------- one-shot actions (from the extension / panel) ----------
    def do(self, spec):
        kind, _, arg = spec.partition(":")
        self._log("do", spec=spec)
        if kind == "mouse":
            winio.mouse_button(arg, True)
            winio.mouse_button(arg, False)
        elif kind in ("key", "holdkey"):
            winio.combo(arg)
        elif kind in ("text", "type"):
            winio.type_text(arg, enter=(kind == "text"))
        elif kind == "vscode":
            self.send_vscode({"type": "command", "command": arg})


ENGINE = None
UI_FILE = os.path.join(HERE, "ui", "index.html")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def _host_ok(self):
        # blocks DNS-rebinding and foreign web pages: only our own origin / non-browser clients
        host = (self.headers.get("Host") or "").lower()
        if host not in (f"127.0.0.1:{PORT}", f"localhost:{PORT}"):
            return False
        origin = self.headers.get("Origin")
        return origin in (None, "null", f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}")

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if not self._host_ok():
            return self._send(403, {"error": "forbidden"})
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            with open(UI_FILE, "rb") as f:
                return self._send(200, f.read(), "text/html; charset=utf-8")
        if path == "/api/state":
            return self._send(200, ENGINE.snapshot())
        if path == "/api/config":
            return self._send(200, ENGINE.cfg)
        if path == "/api/defaults":
            return self._send(200, load_json(DEFAULTS))
        if path == "/api/events":
            return self._events()
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        # custom header = browsers must preflight, which we never allow cross-origin
        if not self._host_ok() or self.headers.get("X-Controller-Claude") != "1":
            return self._send(403, {"error": "forbidden"})
        path = self.path.split("?")[0]
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}")
            if path == "/api/config":
                ENGINE.set_config(body)
            elif path == "/api/menu":
                ENGINE.set_menu(bool(body.get("on")), body.get("kind", ""), body.get("via", ""))
            elif path == "/api/do":
                ENGINE.do(str(body.get("action", "")))
            elif path == "/api/rumble":
                ENGINE.rumble(0.7, 350)
            elif path == "/api/stickmode":
                ENGINE.manual_arrows = bool(body.get("arrows"))
            elif path == "/api/test":
                ENGINE.set_test(bool(body.get("on")))
            else:
                return self._send(404, {"error": "not found"})
            return self._send(200, {"ok": True})
        except Exception as e:  # noqa: BLE001
            return self._send(400, {"error": str(e)})

    def _events(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Connection", "close")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        q = queue.Queue()
        with ENGINE.lock:
            ENGINE.clients.append(q)
        try:
            self.wfile.write(b": hello\n\n")
            self.wfile.flush()
            while True:
                try:
                    msg = "data: " + json.dumps(q.get(timeout=15)) + "\n\n"
                except queue.Empty:
                    msg = ": ping\n\n"
                self.wfile.write(msg.encode("utf-8"))
                self.wfile.flush()
        except OSError:
            pass
        finally:
            with ENGINE.lock:
                if q in ENGINE.clients:
                    ENGINE.clients.remove(q)
            self.close_connection = True


class ExclusiveServer(ThreadingHTTPServer):
    # Windows SO_REUSEADDR lets a second engine bind the same port; we want exactly one engine.
    allow_reuse_address = False

    def server_bind(self):
        import socket
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def main():
    global ENGINE
    try:
        server = ExclusiveServer(("127.0.0.1", PORT), Handler)
    except OSError:
        print(f"Engine already running on port {PORT}.")
        return
    server.daemon_threads = True
    try:   # tells the editor extension where the engine lives, so it can start it next time
        os.makedirs(os.path.dirname(HOME_FILE), exist_ok=True)
        with open(HOME_FILE, "w", encoding="utf-8") as f:
            f.write(os.path.dirname(HERE))
    except OSError:
        pass
    ENGINE = Engine()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    write_log(f"engine started, backend {ENGINE.pad.backend}, port {PORT}")
    print(f"ControllerClaude engine: http://127.0.0.1:{PORT}  ({ENGINE.pad.backend})")
    ENGINE.run()


if __name__ == "__main__":
    main()
