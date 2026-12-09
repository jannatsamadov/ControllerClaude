"""Claude Code hook for ControllerClaude (the same as menu-signal.mjs, without Node).

Claude asks (permission prompt, AskUserQuestion) -> the engine vibrates the controller and moves the keyboard
focus to Claude, so the D-pad + A / B answer it. Claude finished (Stop) -> vibrate.
Prints nothing, never blocks: if the engine is not running the request just fails within 400 ms.
"""
import json
import os
import sys
import urllib.request

PORT = os.environ.get("CONTROLLER_CLAUDE_PORT", "47800")


def body_for(ev):
    name = ev.get("hook_event_name", "")
    if name == "PermissionRequest":
        return {"on": True, "kind": "permission"}
    if name == "Notification":
        # permission_prompt repeats a PermissionRequest ~6 s later (the engine ignores the repeat); idle reminders: nothing
        t = ev.get("notification_type", "")
        if not t or t in ("permission_prompt", "elicitation_dialog"):
            return {"on": True, "kind": "permission", "via": "notification"}
        return None
    if name == "PreToolUse":
        return {"on": True, "kind": "question"}
    if name == "Stop":
        return {"on": False, "kind": "done"}
    if name in ("PostToolUse", "UserPromptSubmit"):
        return {"on": False}
    return None


def main():
    try:
        ev = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace") or "{}")
    except (ValueError, OSError, AttributeError):
        ev = {}
    body = body_for(ev if isinstance(ev, dict) else {})
    if body is None:
        return
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/menu", data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-Controller-Claude": "1"})
    try:   # no proxy: a system proxy must not get 127.0.0.1
        urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=0.4).close()
    except OSError:
        pass   # engine not running


if __name__ == "__main__":
    main()
