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
const setup = require('./setup');
const VERSION = require('./package.json').version;

let statusItem, pollTimer, retryTimer, testTimer, sseReq, panel, extPath, stopped = false, testOn = false, lang = 'en';
const STR = {
  en: {
    pick: 'Claude — D-pad: choose · A: run · B: close',
    missing: 'ControllerClaude: engine not found. Run setup.cmd once, or set "controllerClaude.home".',
    noStart: 'ControllerClaude: the engine did not start. Log:',
    choice: 'choice', test: 'test', paused: 'paused', profile: 'Profile', sticks: 'Sticks',
    click: 'Click: panel', noPad: 'No controller. Click: panel', down: 'Engine is off. Click: start',
    needPy: 'ControllerClaude needs Python 3 (3.8 or newer).', install: 'Install',
    pyInstalling: 'ControllerClaude: installing Python…', setting: 'ControllerClaude: one-time setup…',
    setupFail: 'ControllerClaude: setup failed: ',
    hookAsk: 'ControllerClaude: add the Claude Code hook? Then the controller vibrates when Claude asks or finishes.',
    add: 'Add', no: 'No', hookDone: 'ControllerClaude: hook added to ',
    hookFail: 'ControllerClaude: settings.json could not be read. Add the hook by hand (README).',
  },
  az: {
    pick: 'Claude — D-pad: seç · A: işlət · B: bağla',
    missing: 'ControllerClaude: engine tapılmadı. setup.cmd-i bir dəfə işlət və ya "controllerClaude.home" yaz.',
    noStart: 'ControllerClaude: engine başlamadı. Log:',
    choice: 'seçim', test: 'test', paused: 'dayanıb', profile: 'Profil', sticks: 'Sticklər',
    click: 'Klik: panel', noPad: 'Controller qoşulmayıb. Klik: panel', down: 'Engine işləmir. Klik: başlat',
    needPy: 'ControllerClaude üçün Python 3 lazımdır (3.8 və ya yenisi).', install: 'Quraşdır',
    pyInstalling: 'ControllerClaude: Python quraşdırılır…', setting: 'ControllerClaude: bir dəfəlik quraşdırma…',
    setupFail: 'ControllerClaude: quraşdırma alınmadı: ',
    hookAsk: 'ControllerClaude: Claude Code hook-u əlavə edilsin? Claude soruşanda və işi bitirəndə pult titrəyəcək.',
    add: 'Əlavə et', no: 'Yox', hookDone: 'ControllerClaude: hook əlavə olundu: ',
    hookFail: 'ControllerClaude: settings.json oxunmadı. Hook-u əl ilə əlavə et (README).',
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
    return fs.readFileSync(path.join(os.homedir(), '.controller-claude', 'home.txt'), 'utf8').trim();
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

const samePath = (a, b) => path.resolve(a).toLowerCase() === path.resolve(b).toLowerCase();

// No clone: the extension's own engine copy in ~/.controller-claude, run by a venv of any Python 3.8+.
// true = ready; 'missing' = this build has no engine copy; false = no Python yet or the setup failed (already said)
let preparing = null;
function prepareOwn() {
  if (!preparing) preparing = doPrepareOwn().finally(() => { preparing = null; });
  return preparing;
}
async function doPrepareOwn() {
  try {
    if (!setup.copyEngine(extPath, VERSION)) return 'missing';
    if (setup.venvReady()) return true;
    let py = await setup.findPython();
    if (!py) {
      const install = S('install'), site = 'python.org';
      const pick = await vscode.window.showWarningMessage(S('needPy'), install, site);
      if (pick === install) {
        await vscode.window.withProgress({ location: vscode.ProgressLocation.Notification, title: S('pyInstalling') },
          () => setup.installPython());
        py = await setup.findPython();
      }
      if (!py) {   // no winget, or its install failed: the download page
        if (pick) vscode.env.openExternal(vscode.Uri.parse('https://www.python.org/downloads/windows/'));
        return false;
      }
    }
    return await setup.withLock(async () => {
      if (setup.venvReady()) return true;   // another editor window did it meanwhile
      await vscode.window.withProgress({ location: vscode.ProgressLocation.Notification, title: S('setting') },
        () => setup.makeVenv(py));
      return true;
    });
  } catch (e) {
    vscode.window.showErrorMessage(S('setupFail') + (e.message || e));
    return false;
  }
}

async function startEngine(showErrors) {
  if (await engineAlive()) return true;
  let h = home();
  const clone = !!h && !samePath(h, setup.DATA) && fs.existsSync(path.join(h, 'engine', 'engine.py'));
  if (!clone) {
    const ready = await prepareOwn();
    if (ready !== true) {
      if (ready === 'missing' && showErrors) vscode.window.showErrorMessage(S('missing'));
      return false;
    }
    h = setup.DATA;
  }
  const py = path.join(h, '.venv', 'Scripts', 'pythonw.exe'), script = path.join(h, 'engine', 'engine.py');
  if (!fs.existsSync(py) || !fs.existsSync(script)) {
    if (showErrors) vscode.window.showErrorMessage(S('missing'));
    return false;
  }
  const child = spawn(py, [script], { cwd: h, detached: true, stdio: 'ignore', windowsHide: true });
  child.unref();
  for (let i = 0; i < 20; i++) { await sleep(250); if (await engineAlive()) return true; }
  if (!clone && !(await setup.venvWorks())) setup.forgetVenv();   // its Python is gone: set it up again next time
  if (showErrors) vscode.window.showErrorMessage(`${S('noStart')} ${path.join(h, 'engine', 'engine.log')}`);
  return false;
}

// once per editor: offer to add the Claude Code hook when settings.json has none
async function offerHook(context) {
  const h = home();   // the engine has just written where it runs from
  if (!h || setup.hasHook() || context.globalState.get('hookAsked')) return;
  if (!fs.existsSync(path.join(h, 'hooks', 'menu-signal.py'))) return;
  await context.globalState.update('hookAsked', true);
  const add = S('add'), done = S('hookDone'), fail = S('hookFail');
  if (await vscode.window.showInformationMessage(S('hookAsk'), add, S('no')) !== add) return;
  try { vscode.window.showInformationMessage(done + setup.addHook(setup.hookCommand(h))); }
  catch { vscode.window.showErrorMessage(fail); }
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

// ---- test mode: while the panel is the active tab of the focused window, the controller's buttons only light up
// there (the cursor and clicks still work). Not the page's own keyboard focus: a click on the panel's tab or border
// takes that away, and RB would switch tabs again. ----
function reportTest() {
  const on = !!panel && panel.active && vscode.window.state.focused;
  if (on || testOn) request('POST', '/api/test', { on }).catch(() => {});
  testOn = on;
}

// ---- panel: the engine's page in a webview; keyboard focus goes into it ----
function openPanel() {
  if (panel) { panel.reveal(); return; }
  panel = vscode.window.createWebviewPanel('controllerClaude', 'Controller', vscode.ViewColumn.Active,
    { enableScripts: true, retainContextWhenHidden: true });
  const p = port(), nonce = crypto.randomBytes(16).toString('base64');
  panel.webview.html = `<!DOCTYPE html><html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; frame-src http://127.0.0.1:${p}; style-src 'unsafe-inline'; script-src 'nonce-${nonce}';">
<style>html,body,iframe{margin:0;padding:0;border:0;width:100%;height:100%;overflow:hidden}</style></head>
<body><iframe id="f" src="http://127.0.0.1:${p}/?embed=1"></iframe>
<script nonce="${nonce}">
  const f = document.getElementById('f');
  const give = () => { if (document.hasFocus()) f.focus(); };
  window.addEventListener('focus', give);
  window.addEventListener('message', e => { if (e.data === 'focus') f.focus(); });
  f.addEventListener('load', give);
</script></body></html>`;
  panel.onDidChangeViewState(e => { if (e.webviewPanel.active) e.webviewPanel.webview.postMessage('focus'); reportTest(); });
  panel.onDidDispose(() => { panel = undefined; reportTest(); });
  reportTest();
}

async function activate(context) {
  extPath = context.extensionPath;
  lang = (vscode.env.language || '').startsWith('az') ? 'az' : 'en';
  statusItem = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right, 100);
  statusItem.command = 'controllerClaude.openPanel';
  statusItem.text = '🎮 …';
  statusItem.show();
  context.subscriptions.push(
    statusItem,
    vscode.commands.registerCommand('controllerClaude.openPanel', async () => {
      if (await startEngine(true)) offerHook(context);
      openPanel();
    }),
    vscode.commands.registerCommand('controllerClaude.claudeMenu', claudeMenu),
    vscode.commands.registerCommand('controllerClaude.startEngine', () => startEngine(true)),
    vscode.commands.registerCommand('controllerClaude.openInBrowser', async () => {
      await startEngine(true);
      vscode.env.openExternal(vscode.Uri.parse(`http://127.0.0.1:${port()}/`));
    }),
    vscode.window.onDidChangeWindowState(reportTest),
    { dispose: () => { stopped = true; clearInterval(pollTimer); clearInterval(testTimer); clearTimeout(retryTimer); if (sseReq) sseReq.destroy(); } },
  );
  if (await startEngine(false)) offerHook(context);
  connectEvents();
  poll();
  pollTimer = setInterval(poll, 2000);
  testTimer = setInterval(reportTest, 700);   // the engine ends test mode by itself 2 s after the last renewal
}

function deactivate() { stopped = true; }

module.exports = { activate, deactivate };
