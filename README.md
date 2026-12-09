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

## Quick start

1. Install [Python 3](https://www.python.org/downloads/) and [Node.js](https://nodejs.org/) (Node runs the Claude Code hook).
2. Clone this repo and run `setup.cmd`. It makes a Python venv with pygame and installs the editor extension into Antigravity and / or VS Code.
3. Add the hook to `~/.claude/settings.json` (merge it with your own hooks; use your clone's path):

   ```json
   {
     "hooks": {
       "PermissionRequest": [{ "hooks": [{ "type": "command", "command": "node \"C:/path/to/ControllerClaude/hooks/menu-signal.mjs\"", "timeout": 5, "async": true }] }],
       "Notification": [{ "matcher": "permission_prompt", "hooks": [{ "type": "command", "command": "node \"C:/path/to/ControllerClaude/hooks/menu-signal.mjs\"", "timeout": 5, "async": true }] }],
       "PreToolUse": [{ "matcher": "AskUserQuestion", "hooks": [{ "type": "command", "command": "node \"C:/path/to/ControllerClaude/hooks/menu-signal.mjs\"", "timeout": 5, "async": true }] }],
       "PostToolUse": [{ "matcher": "AskUserQuestion", "hooks": [{ "type": "command", "command": "node \"C:/path/to/ControllerClaude/hooks/menu-signal.mjs\"", "timeout": 5, "async": true }] }],
       "Stop": [{ "hooks": [{ "type": "command", "command": "node \"C:/path/to/ControllerClaude/hooks/menu-signal.mjs\"", "timeout": 5, "async": true }] }],
       "UserPromptSubmit": [{ "hooks": [{ "type": "command", "command": "node \"C:/path/to/ControllerClaude/hooks/menu-signal.mjs\"", "timeout": 5, "async": true }] }]
     }
   }
   ```

4. Reload the editor and click 🎮 in the status bar for the panel.

No editor? `start.cmd` starts the engine and opens the panel in the browser.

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
├─ hooks/menu-signal.mjs  Claude Code hook: Claude asks → buzz; Claude finished → buzz
├─ controller-claude-0.2.0.vsix  the extension, ready to install
├─ tests/test_features.py  one test per feature; .githooks/pre-commit refuses a commit that breaks one
├─ CHANGES.md           what changed, newest first, in plain words
├─ CONTRIBUTING.md      how to change the repo without undoing someone else's work
├─ setup.cmd            one-time setup (again after a Windows reinstall)
└─ start.cmd            engine + panel in the browser, without an editor
```

**Safety.** The engine listens only on 127.0.0.1. Every POST needs the `X-Controller-Claude: 1` header and a local Origin / Host, so a web page cannot type through your controller.

## License

MIT
