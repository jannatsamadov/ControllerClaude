// Claude Code hook for ControllerClaude (the same as menu-signal.py; kept for settings that run it with node).
// Claude asks (permission prompt, AskUserQuestion) -> the engine vibrates the controller and moves the keyboard
// focus to Claude, so the D-pad + A / B answer it. Claude finished (Stop) -> vibrate.
// Prints nothing, never blocks: if the engine is not running the request just fails within 400 ms.
const PORT = process.env.CONTROLLER_CLAUDE_PORT || 47800;
let input = '';
process.stdin.setEncoding('utf8');
process.stdin.on('data', d => (input += d));
process.stdin.on('end', async () => {
  let ev = {};
  try { ev = JSON.parse(input); } catch { /* no payload */ }
  const name = ev.hook_event_name || '';
  let body = null;
  if (name === 'PermissionRequest') body = { on: true, kind: 'permission' };
  else if (name === 'Notification') {
    // permission_prompt repeats a PermissionRequest ~6 s later (the engine ignores the repeat); idle reminders: nothing
    const t = ev.notification_type || '';
    if (!t || t === 'permission_prompt' || t === 'elicitation_dialog') body = { on: true, kind: 'permission', via: 'notification' };
  }
  else if (name === 'PreToolUse') body = { on: true, kind: 'question' };
  else if (name === 'Stop') body = { on: false, kind: 'done' };
  else if (name === 'PostToolUse' || name === 'UserPromptSubmit') body = { on: false };
  if (!body) return;
  try {
    await fetch(`http://127.0.0.1:${PORT}/api/menu`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Controller-Claude': '1' },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(400),
    });
  } catch { /* engine not running */ }
});
