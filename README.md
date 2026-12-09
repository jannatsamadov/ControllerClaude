# ControllerClaude

**Claude Code for lazy persons.** Lean back and drive [Claude Code](https://claude.com/claude-code) with a game controller: talk to it, read, scroll, answer its questions and accept its changes without touching the keyboard.

Windows. Any controller SDL knows: Xbox, 8BitDo, DualSense / DualShock (touchpad, mic button), Switch Pro and most others.

## What it does

- **Voice first.** Hold Y and talk: Claude's own dictation in the editor, Windows voice typing everywhere else.
- **Answer Claude from the couch.** When Claude asks for permission or asks a question, the controller buzzes: D-pad to choose, X (Enter) to confirm, B to cancel. Moving the focus to Claude by itself is an option in the panel (off: with several Claude chats open it can pick the wrong one).
- **Buzz when it's done.** The controller vibrates when Claude finishes, so you can look away.
- **START menu.** /compact, /model, /context … are typed into Claude's box and you press Enter; new session, accept change … run at once.
- **The whole desktop.** Outside the editor the same controller is a mouse and keyboard.
- **Games stay yours.** A full-screen app (a game) pauses the controller by itself; BACK + START pauses and resumes it by hand. Editor commands only reach the editor window you are looking at.
- **A panel** to test the controller live and remap any button: drag one action onto another to swap them, or press ⇄ and then a controller button. Or press 🎮 above the table, then the controller button, then keys on the keyboard: they become that button's action. While the panel has focus, presses only show there and never reach Claude.

## Install

**Just the extension.** Download [controller-claude-0.3.0.vsix](controller-claude-0.3.0.vsix) and install it in VS Code or Antigravity: Extensions → ⋯ → *Install from VSIX…*. On the first start it:

1. looks for Python 3.8–3.13 (pygame has no build for newer Python yet); with none it offers to install Python 3.13 (winget) or opens python.org;
2. sets up its own Python environment with pygame in `%USERPROFILE%\.controller-claude` (one time, about a minute);
3. offers to add the Claude Code hook to `~/.claude/settings.json` (it keeps a copy of the file as it was).

Then click 🎮 in the status bar for the panel.

**From a clone** (to change the code):

1. Install [Python 3.8–3.13](https://www.python.org/downloads/windows/).
2. Clone this repo and run `setup.cmd`. It makes a Python venv with pygame and installs the editor extension into Antigravity and / or VS Code.
3. Reload the editor: it offers to add the Claude Code hook. By hand: merge this into `~/.claude/settings.json` (use your clone's path):

   ```json
   {
     "hooks": {
       "PermissionRequest": [{ "hooks": [{ "type": "command", "command": "\"C:/path/to/ControllerClaude/.venv/Scripts/python.exe\" \"C:/path/to/ControllerClaude/hooks/menu-signal.py\"", "timeout": 5, "async": true }] }],
       "Notification": [{ "matcher": "permission_prompt", "hooks": [{ "type": "command", "command": "\"C:/path/to/ControllerClaude/.venv/Scripts/python.exe\" \"C:/path/to/ControllerClaude/hooks/menu-signal.py\"", "timeout": 5, "async": true }] }],
       "PreToolUse": [{ "matcher": "AskUserQuestion", "hooks": [{ "type": "command", "command": "\"C:/path/to/ControllerClaude/.venv/Scripts/python.exe\" \"C:/path/to/ControllerClaude/hooks/menu-signal.py\"", "timeout": 5, "async": true }] }],
       "PostToolUse": [{ "matcher": "AskUserQuestion", "hooks": [{ "type": "command", "command": "\"C:/path/to/ControllerClaude/.venv/Scripts/python.exe\" \"C:/path/to/ControllerClaude/hooks/menu-signal.py\"", "timeout": 5, "async": true }] }],
       "Stop": [{ "hooks": [{ "type": "command", "command": "\"C:/path/to/ControllerClaude/.venv/Scripts/python.exe\" \"C:/path/to/ControllerClaude/hooks/menu-signal.py\"", "timeout": 5, "async": true }] }],
       "UserPromptSubmit": [{ "hooks": [{ "type": "command", "command": "\"C:/path/to/ControllerClaude/.venv/Scripts/python.exe\" \"C:/path/to/ControllerClaude/hooks/menu-signal.py\"", "timeout": 5, "async": true }] }]
     }
   }
   ```

4. Click 🎮 in the status bar for the panel.

No editor? `start.cmd` starts the engine and opens the panel in the browser.

`extension\build.cmd` builds the .vsix (needs Node.js): the extension plus a copy of `engine\` and the hook.

## Default buttons (Control Code profile)

| Button | Does |
|---|---|
| Left stick | Mouse cursor |
| Right stick | Scroll |
| A | Left click. Hold A and move the left stick to select text |
| L3 | Right click |
| R3 | Right stick: scroll ↔ arrow keys |
| X | Enter |
| B | Esc. Hold B to delete text (after 1.5 s word by word) |
| Y | Voice: hold to talk, tap to switch on / off |
| D-pad | Arrow keys: choose in Claude's questions and menus |
| LB / RB | Previous / next tab |
| LT / RT | Copy / paste |
| START | Claude menu |
| BACK (short, alone) | Types /compact; Enter runs it |
| BACK + ↑ ↓ ← → | Type /compact · /context · /model · new session |
| BACK + X / Y / B | Shift+Tab (mode) · accept change · undo |
| BACK + LT / RT | Cut · select all |
| BACK + START | Pause / resume the controller |

Outside the editor (Desktop profile) the sticks, clicks, X / B and voice stay the same; START = Alt+Tab, ⌂ = Windows key, BACK + ← / → = back / forward.

> **⌂ opens Xbox Game Bar?** Windows takes that button by default: Settings → Gaming → Game Bar → turn off *Allow your controller to open Game Bar*.

## How it fits together

```
ControllerClaude/
├─ engine/
│  ├─ engine.py         reads the controller, turns presses into mouse / keys / text / editor commands,
│  │                    serves the panel and a small API on 127.0.0.1:47800
│  ├─ pad.py            controller input: SDL (pygame), XInput as the fallback
│  ├─ winio.py          Windows SendInput: mouse, keys, Unicode text; full-screen check
│  ├─ xinput.py         XInput reader for the fallback
│  ├─ defaults.json     default profiles and START menu (your changes are saved to profiles.json)
│  └─ ui/index.html     the panel: Check · Buttons · Menu, English / Azerbaijani
├─ extension/           editor extension: starts the engine, 🎮 status item, runs Claude commands
│  ├─ setup.js          without a clone: finds Python, sets up the engine copy in ~/.controller-claude, adds the hook
│  └─ build.cmd         builds the .vsix with a copy of the engine and the hook
├─ hooks/menu-signal.py   Claude Code hook: Claude asks → buzz; Claude finished → buzz (menu-signal.mjs: the same for node)
├─ controller-claude-0.3.0.vsix  the extension, ready to install
├─ tests/               one test per feature (and the hook); .githooks/pre-commit refuses a commit that breaks one
├─ setup.cmd            one-time setup (again after a Windows reinstall)
└─ start.cmd            engine + panel in the browser, without an editor
```

**Safety.** The engine listens only on 127.0.0.1. Every POST needs the `X-Controller-Claude: 1` header and a local Origin / Host, so a web page cannot type through your controller.

## License

MIT
