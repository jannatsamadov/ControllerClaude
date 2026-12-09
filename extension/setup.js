// ControllerClaude — setup without a clone (plain Node, no vscode API, so it can be tested on its own).
// The extension carries a copy of the engine (plain Python + SDL3.dll). It lays it out in ~/.controller-claude
// like a clone:  engine/  hooks/  .venv/ (a venv of any Python 3.8+, no packages: a path that stays the same)
// so the engine runs from a path that stays the same across extension updates, and profiles.json and
// engine.log stay there too. Not under AppData: Microsoft Store Python quietly redirects AppData writes.
const fs = require('fs');
const os = require('os');
const path = require('path');
const { execFile } = require('child_process');

const DATA = path.join(os.homedir(), '.controller-claude');
const PY_MIN = 8;   // Python 3.8 or newer

function run(cmd, args, timeout = 10000) {
  return new Promise(resolve => execFile(cmd, args, { timeout, windowsHide: true, maxBuffer: 4 << 20 },
    (err, stdout, stderr) => resolve({ ok: !err, out: String(stdout || ''), err: String(stderr || (err && err.message) || '') })));
}
const tail = s => s.trim().split(/\r?\n/).slice(-3).join(' ');

// every Python we can find: the py launcher's list (its paths can be stale), the usual install folders, PATH
async function candidates() {
  const list = [];
  const r = await run('py', ['-0p']);
  if (r.ok) for (const m of r.out.matchAll(/([A-Za-z]:\\[^\r\n*]*?python\.exe)/gi)) list.push(m[1].trim());
  const roots = [path.join(process.env.LOCALAPPDATA || '', 'Programs', 'Python'), process.env.ProgramFiles || 'C:\\Program Files'];
  for (const root of roots) {
    try { for (const d of fs.readdirSync(root)) if (/^Python3\d+/i.test(d)) list.push(path.join(root, d, 'python.exe')); } catch { /* no folder */ }
  }
  list.push('python', 'python3');
  return [...new Set(list)];
}

// the newest Python 3.8+ that really runs: { exe, version } or null
async function findPython() {
  let best = null;
  for (const exe of await candidates()) {
    if (path.isAbsolute(exe) && !fs.existsSync(exe)) continue;
    const r = await run(exe, ['-c', 'import sys; print(sys.version_info[0], sys.version_info[1])']);
    if (!r.ok) continue;   // e.g. the Microsoft Store "python" stub when no Python is installed
    const [maj, min] = r.out.trim().split(/\s+/).map(Number);
    if (maj === 3 && min >= PY_MIN && (!best || min > best.min)) best = { exe, min, version: `3.${min}` };
  }
  return best;
}

// the newest Python through winget (Windows 10 / 11); false when winget is missing or the install failed
async function installPython() {
  const found = await run('winget', ['search', '--id', 'Python.Python.3', '--source', 'winget', '--accept-source-agreements'], 60000);
  const minors = [...found.out.matchAll(/Python\.Python\.3\.(\d+)/g)].map(m => Number(m[1]));
  const id = `Python.Python.3.${minors.length ? Math.max(...minors) : 15}`;
  const r = await run('winget', ['install', '--id', id, '-e', '--source', 'winget',
    '--accept-package-agreements', '--accept-source-agreements', '--disable-interactivity'], 15 * 60 * 1000);
  return r.ok;
}

// copies the extension's engine and hook into DATA when the extension version changed
function copyEngine(extDir, version) {
  const src = path.join(extDir, 'engine'), mark = path.join(DATA, 'engine', '.version');
  if (!fs.existsSync(path.join(src, 'engine.py'))) return false;
  let have = '';
  try { have = fs.readFileSync(mark, 'utf8').trim(); } catch { /* first time */ }
  if (have !== version) {
    fs.cpSync(src, path.join(DATA, 'engine'), { recursive: true, force: true });
    fs.cpSync(path.join(extDir, 'hooks'), path.join(DATA, 'hooks'), { recursive: true, force: true });
    fs.writeFileSync(mark, version);
  }
  return true;
}

const venvPy = (home, gui) => path.join(home, '.venv', 'Scripts', gui ? 'pythonw.exe' : 'python.exe');
const readyMark = () => path.join(DATA, '.venv', '.ready');
const venvReady = () => fs.existsSync(venvPy(DATA, true)) && fs.existsSync(readyMark());
const forgetVenv = () => fs.rmSync(readyMark(), { force: true });   // the next start sets it up again
const venvWorks = async () => (await run(venvPy(DATA), ['-c', 'import ctypes'])).ok;

// DATA\.venv (no packages: the engine needs only the standard library); throws with the last lines on failure
async function makeVenv(py) {
  const r = await run(py.exe, ['-m', 'venv', '--clear', '--without-pip', path.join(DATA, '.venv')], 3 * 60 * 1000);
  if (!r.ok) throw new Error(tail(r.err));
  fs.writeFileSync(readyMark(), py.version);
}

// one setup at a time across editor windows
async function withLock(fn) {
  fs.mkdirSync(DATA, { recursive: true });
  const lock = path.join(DATA, 'setup.lock');
  for (let i = 0; i < 900; i++) {
    try { fs.writeFileSync(lock, String(process.pid), { flag: 'wx' }); break; } catch { /* another window sets up */ }
    try { if (Date.now() - fs.statSync(lock).mtimeMs > 20 * 60 * 1000) fs.rmSync(lock, { force: true }); } catch { /* gone */ }
    await new Promise(r => setTimeout(r, 1000));
  }
  try { return await fn(); } finally { fs.rmSync(lock, { force: true }); }
}

// ---- Claude Code hook in settings.json ----
const claudeSettings = () => path.join(process.env.CLAUDE_CONFIG_DIR || path.join(os.homedir(), '.claude'), 'settings.json');

function hasHook(file = claudeSettings()) {
  try { return fs.readFileSync(file, 'utf8').includes('menu-signal'); } catch { return false; }
}

const fwd = p => p.replace(/\\/g, '/');
const hookCommand = home => `"${fwd(venvPy(home))}" "${fwd(path.join(home, 'hooks', 'menu-signal.py'))}"`;

// adds the six hook entries (README, Quick start) to settings.json; keeps a copy of the file as it was
function addHook(command, file = claudeSettings()) {
  let cfg = {};
  if (fs.existsSync(file)) {
    const text = fs.readFileSync(file, 'utf8');
    cfg = text.trim() ? JSON.parse(text) : {};
    fs.writeFileSync(file + '.before-controller-claude', text);
  }
  const h = { type: 'command', command, timeout: 5, async: true };
  const add = (event, matcher) => {
    cfg.hooks = cfg.hooks || {};
    cfg.hooks[event] = cfg.hooks[event] || [];
    cfg.hooks[event].push(matcher ? { matcher, hooks: [h] } : { hooks: [h] });
  };
  add('PermissionRequest');
  add('Notification', 'permission_prompt');
  add('PreToolUse', 'AskUserQuestion');
  add('PostToolUse', 'AskUserQuestion');
  add('Stop');
  add('UserPromptSubmit');
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, JSON.stringify(cfg, null, 2) + '\n');
  return file;
}

module.exports = { DATA, findPython, installPython, copyEngine, venvReady, venvWorks, forgetVenv, makeVenv, withLock,
  claudeSettings, hasHook, hookCommand, addHook };
