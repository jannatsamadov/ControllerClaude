# Changes

Newest first. One line per change, in plain words: what is different for the person holding the controller.
Anything removed is named here too, with the reason.

## 2026-12-09

- **Hold is back.** B short = Esc, B held = Backspace (whole words after 1.5 s); the panel's Hold column works again.
  It was deleted by mistake on 2026-12-08 (commit 28a0ceb): a second chat copied an old engine.py, panel and defaults.json over the newer ones.
- **Feature tests.** `tests/test_features.py` checks every button and stick feature; a commit that breaks or deletes one is refused (`.githooks/pre-commit`).
- **START menu starts with Reload Window** (START, then X).
- **Right stick: arrow mode ends when you switch windows.** R3 turns the right stick into arrow keys; it no longer stays on in the editor, where ↑ recalls old prompts in Claude.
- Panel colours taken from the controller: mint body, orange-red buttons, cream back.

## 2026-12-08

- Focusing Claude by itself is an option in the panel, off by default; no button has it (with several Claude chats open it could pick the wrong one).
- Hold action per button: B short = Esc, B held = delete.
- BACK pressed alone types /compact; slash commands are typed, not sent; record keys from the keyboard; pick a button by pressing it; profile "Control Code".
- X = Enter, A = left click (hold A to select).
- One vibration per question (the repeated permission notification is ignored); no idle reminders.
- The engine's location is kept in the user folder (Microsoft Store Python redirects AppData).
- First version: engine, panel, editor extension, Claude Code hook.
