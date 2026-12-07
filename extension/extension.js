// ControllerClaude — editor side (Antigravity / VS Code / Cursor / Windsurf).
// Starts the engine, shows the controller in the status bar, opens the panel, and runs the editor commands
// the engine asks for (Claude dictation, focus, new session, START menu) — only in the window that has focus.
const vscode = require('vscode');
const http = require('http');
const fs = require('fs');
const os = require('os');
const path = require('path');
const crypto = require('crypto');
const { spawn } = require('child_process');

let statusItem, pollTimer, retryTimer, sseReq, panel, stopped = false, lang = 'en';
const STR = {
  en: {
    pick: 'Claude — D-pad: choose · A: run · B: close',
    missing: 'ControllerClaude: engine not found. Run setup.cmd once, or set "controllerClaude.home".',
    noStart: 'ControllerClaude: the engine did not start (see engine\\engine.log).',
    choice: 'choice', test: 'test', paused: 'paused', profile: 'Profile', sticks: 'Sticks',
    click: 'Click: panel', noPad: 'No controller. Click: panel', down: 'Engine is off. Click: start',
  },
  az: {
    pick: 'Claude — D-pad: seç · A: işlət · B: bağla',
    missing: 'ControllerClaude: engine tapılmadı. setup.cmd-i bir dəfə işlət və ya "controllerClaude.home" yaz.',
    noStart: 'ControllerClaude: engine başlamadı (engine\\engine.log-a bax).',
    choice: 'seçim', test: 'test', paused: 'dayanıb', profile: 'Profil', sticks: 'Sticklər',
    click: 'Klik: panel', noPad: 'Controller qoşulmayıb. Klik: panel', down: 'Engine işləmir. Klik: başlat',
  },
};
const S = k => (STR[lang] || STR.en)[k];
const conf = () => vscode.workspace.getConfiguration('controllerClaude');
const port = () => conf().get('port', 47800);
const sleep = ms => new Promise(r => setTimeout(r, ms));

// where the engine lives: the setting, else the file that the engine (and setup.cmd) write
function home() {
  const set = conf().get('home');
  if (set) return set;
  try {
    return fs.readFileSync(path.join(process.env.LOCALAPPDATA || os.homedir(), 'ControllerClaude', 'home.txt'), 'utf8').trim();
  } catch { return ''; }
}

function request(method, p, body) {
  return new Promise((resolve, reject) => {
    const data = method === 'POST' ? JSON.stringify(body || {}) : null;
    const headers = data ? { 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(data), 'X-Controller-Claude': '1' } : {};
    const req = http.request({ host: '127.0.0.1', port: port(), path: p, method, headers, timeout: 1500 }, res => {
      let out = '';
      res.setEncoding('utf8');
      res.on('data', d => (out += d));
      res.on('end', () => { try { resolve(JSON.parse(out)); } catch { resolve(out); } });
    });
    req.on('timeout', () => req.destroy(new Error('timeout')));
    req.on('error', reject);
    if (data) req.write(data);
    req.end();
  });
}

async function engineAlive() {
  try { await request('GET', '/api/state'); return true; } catch { return false; }
}

async function startEngine(showErrors) {
  if (await engineAlive()) return true;
  const h = home();
  const py = path.join(h, '.venv', 'Scripts', 'pythonw.exe'), script = path.join(h, 'engine', 'engine.py');
  if (!h || !fs.existsSync(py) || !fs.existsSync(script)) {
    if (showErrors) vscode.window.showErrorMessage(S('missing'));
    return false;
  }
  const child = spawn(py, [script], { cwd: h, detached: true, stdio: 'ignore', windowsHide: true });
  child.unref();
  for (let i = 0; i < 20; i++) { await sleep(250); if (await engineAlive()) return true; }
  if (showErrors) vscode.window.showErrorMessage(S('noStart'));
  return false;
}

// ---- events from the engine (Server-Sent Events) ----
function connectEvents() {
  if (stopped) return;
  sseReq = http.get({ host: '127.0.0.1', port: port(), path: '/api/events' }, res => {
    let buf = '';
    res.setEncoding('utf8');
    res.on('data', chunk => {
      buf += chunk;
      let i;
      while ((i = buf.indexOf('\n\n')) >= 0) {
        const block = buf.slice(0, i); buf = buf.slice(i + 2);
        for (const line of block.split('\n')) {
          if (line.startsWith('data: ')) { try { handle(JSON.parse(line.slice(6))); } catch { /* ignore */ } }
        }
      }
    });
    res.on('end', retry);
    res.on('error', retry);
  });
  sseReq.on('error', retry);
}
function retry() {
  if (stopped || retryTimer) return;
  retryTimer = setTimeout(() => { retryTimer = null; connectEvents(); }, 2000);
}

function handle(msg) {
  if (!vscode.window.state.focused) return;   // only the window you are looking at reacts
  if (msg.type === 'command') {
    vscode.commands.executeCommand(msg.command).then(undefined, err =>
      vscode.window.setStatusBarMessage(`🎮 ${msg.command}: ${err.message || err}`, 4000));
  } else if (msg.type === 'menu') {
    claudeMenu();
  }
}

// ---- START menu: Claude templates ----
let menuOpen = false;
async function claudeMenu() {
  if (menuOpen) return;
  menuOpen = true;
  try {
    let templates = [];
    try { templates = (await request('GET', '/api/config')).templates || []; } catch { /* engine down */ }
    const pick = await vscode.window.showQuickPick(
      templates.map(t => ({ label: t.label, description: t.action })),
      { placeHolder: S('pick') });
    request('POST', '/api/menu', { on: false }).catch(() => {});
    if (pick) await runTemplate(pick.description);
  } finally { menuOpen = false; }
}

async function runTemplate(action) {
  if (action.startsWith('vscode:')) return vscode.commands.executeCommand(action.slice(7));
  try { await vscode.commands.executeCommand('claude-vscode.focus'); } catch { /* Claude panel may be closed */ }
  await sleep(250);
  return request('POST', '/api/do', { action }).catch(() => {});
}

// ---- status bar ----
async function poll() {
  try {
    const s = await request('GET', '/api/state');
    lang = s.lang || 'en';
    const r = s.roles || {};
    statusItem.text = s.connected
      ? `🎮 ${s.paused ? S('paused') : s.test ? S('test') : s.menu ? S('choice') : s.profile}` : '🎮 —';
    statusItem.tooltip = s.connected
      ? `${s.name}\n${S('profile')}: ${s.profile}\n${S('sticks')}: L ${r.left || '-'} · R ${r.right || '-'}${s.mic ? '\nMic: ' + s.mic : ''}\n${S('click')}`
      : S('noPad');
  } catch {
    statusItem.text = '🎮 ✕';
    statusItem.tooltip = S('down');
  }
}

// ---- panel: the engine's page in a webview; keyboard focus goes into it, so the page knows it has focus ----
function openPanel() {
  if (panel) { panel.reveal(); return; }
  panel = vscode.window.createWebviewPanel('controllerClaude', 'Controller', vscode.ViewColumn.Active,
    { enableScripts: true, retainContextWhenHidden: true });
  const p = port(), nonce = crypto.randomBytes(16).toString('base64');
  panel.webview.html = `<!DOCTYPE html><html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; frame-src http://127.0.0.1:${p}; style-src 'unsafe-inline'; script-src 'nonce-${nonce}';">
<style>html,body,iframe{margin:0;padding:0;border:0;width:100%;height:100%;overflow:hidden}</style></head>
<body><iframe id="f" src="http://127.0.0.1:${p}/"></iframe>
<script nonce="${nonce}">
  const f = document.getElementById('f');
  const give = () => { if (document.hasFocus()) f.focus(); };
  window.addEventListener('focus', give);
  window.addEventListener('message', e => { if (e.data === 'focus') f.focus(); });
  f.addEventListener('load', give);
</script></body></html>`;
  panel.onDidChangeViewState(e => { if (e.webviewPanel.active) e.webviewPanel.webview.postMessage('focus'); });
  panel.onDidDispose(() => (panel = undefined));
}

async function activate(context) {
  statusItem = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right, 100);
  statusItem.command = 'controllerClaude.openPanel';
  statusItem.text = '🎮 …';
  statusItem.show();
  context.subscriptions.push(
    statusItem,
    vscode.commands.registerCommand('controllerClaude.openPanel', async () => { await startEngine(true); openPanel(); }),
    vscode.commands.registerCommand('controllerClaude.claudeMenu', claudeMenu),
    vscode.commands.registerCommand('controllerClaude.startEngine', () => startEngine(true)),
    vscode.commands.registerCommand('controllerClaude.openInBrowser', async () => {
      await startEngine(true);
      vscode.env.openExternal(vscode.Uri.parse(`http://127.0.0.1:${port()}/`));
    }),
    { dispose: () => { stopped = true; clearInterval(pollTimer); clearTimeout(retryTimer); if (sseReq) sseReq.destroy(); } },
  );
  await startEngine(false);
  connectEvents();
  poll();
  pollTimer = setInterval(poll, 2000);
}

function deactivate() { stopped = true; }

module.exports = { activate, deactivate };
