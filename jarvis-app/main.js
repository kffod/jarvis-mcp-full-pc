// Jarvis desktop app: window, tray, overlay and global hotkey. The assistant itself is the Python engine
// (../jarvis_engine.py), started as a child process and spoken to with JSON lines over stdin/stdout.
const { app, BrowserWindow, Tray, Menu, globalShortcut, ipcMain, screen, safeStorage, shell } = require('electron');
const { spawn, execFileSync } = require('child_process');
const path = require('path');
const fs = require('fs');
const readline = require('readline');

const ENGINE = path.join(__dirname, '..', 'jarvis_engine.py');
const USER = app.getPath('userData'); // %APPDATA%\Jarvis
const CONFIG = path.join(USER, 'config.json');
const DATA = path.join(USER, 'data');
// API keys, encrypted with Windows DPAPI via safeStorage; never written to config.json
const SECRETS = { anthropic: path.join(USER, 'anthropic.key'), api: path.join(USER, 'api.key') };
const LOG = path.join(USER, 'engine.log');
const ICON = path.join(__dirname, 'icon.png');

let win = null, overlay = null, tray = null, engine = null, quitting = false;
let lastReady = null, lastStatus = { state: 'loading', text: 'Starting...' }, brain = null, muted = false;

if (!app.requestSingleInstanceLock()) app.quit();
app.on('second-instance', () => showWindow());

// ---------- config & secrets ----------
const readJSON = (p, d) => { try { return JSON.parse(fs.readFileSync(p, 'utf8')); } catch { return d; } };
const config = () => readJSON(CONFIG, null);
function saveConfig(c) {
  fs.mkdirSync(USER, { recursive: true });
  fs.writeFileSync(CONFIG, JSON.stringify(c, null, 1));
}
function secret(name) {
  try { return safeStorage.decryptString(fs.readFileSync(SECRETS[name])); } catch { return null; }
}
function setSecret(name, value) {
  if (value === undefined || !SECRETS[name]) return; // unchanged
  if (!value) { fs.rmSync(SECRETS[name], { force: true }); return; }
  fs.mkdirSync(USER, { recursive: true });
  fs.writeFileSync(SECRETS[name], safeStorage.encryptString(value.trim()));
}
function pythonPath() {
  if (process.env.JARVIS_PYTHON) return process.env.JARVIS_PYTHON;
  const venv = path.join(__dirname, '..', '.venv', 'Scripts', 'python.exe'); // made by install.ps1; beats an older saved choice
  if (fs.existsSync(venv)) return venv;
  const c = config();
  if (c && c.python && fs.existsSync(c.python)) return c.python;
  try { // the py launcher knows the real interpreter even when "python" is only the Store alias
    return execFileSync('py', ['-3', '-c', 'import sys; print(sys.executable)'], { encoding: 'utf8', windowsHide: true }).trim();
  } catch { return 'python'; }
}
function engineEnv() {
  const env = { ...process.env, PYTHONIOENCODING: 'utf-8' };
  delete env.ANTHROPIC_API_KEY;
  delete env.JARVIS_API_KEY;
  const c = config() || {};
  if (c.claude_auth === 'api_key') { const k = secret('anthropic'); if (k) env.ANTHROPIC_API_KEY = k; }
  const k = secret('api');
  if (k) env.JARVIS_API_KEY = k;
  return env;
}

// ---------- python processes ----------
function runPython(args, onEvent) {
  fs.mkdirSync(DATA, { recursive: true });
  const child = spawn(pythonPath(), ['-u', ENGINE, ...args, '--config', CONFIG, '--data', DATA],
    { cwd: path.dirname(ENGINE), env: engineEnv(), windowsHide: true });
  readline.createInterface({ input: child.stdout }).on('line', line => {
    try { onEvent(JSON.parse(line)); } catch { /* not a protocol line */ }
  });
  const log = fs.createWriteStream(LOG, { flags: 'a' });
  child.stderr.pipe(log);
  child.on('error', err => onEvent({ type: 'done', ok: false, error: `Could not start Python: ${err.message}` }));
  return child;
}

function startEngine() {
  stopEngine();
  try { if (fs.statSync(LOG).size > 5e6) fs.rmSync(LOG); } catch { }
  const child = runPython([], ev => {
    if (ev.type === 'ready') { lastReady = ev; brain = ev.brain; }
    if (ev.type === 'brain') brain = ev.brain;
    if (ev.type === 'muted') muted = ev.value;
    if (ev.type === 'status') lastStatus = ev;
    if (ev.type !== 'level') updateTray();
    broadcast(ev);
  });
  child.on('exit', code => {
    if (engine !== child) return;
    engine = null;
    if (!quitting) broadcast({ type: 'engine_exit', code, log: LOG });
  });
  engine = child;
}
function stopEngine() {
  if (!engine) return;
  const old = engine;
  engine = null;
  try { old.stdin.write('{"cmd":"quit"}\n'); } catch { }
  setTimeout(() => { try { old.kill(); } catch { } }, 1500);
}
function send(cmd) {
  if (engine && engine.stdin.writable) engine.stdin.write(JSON.stringify(cmd) + '\n');
}
function broadcast(ev) {
  for (const w of [win, overlay]) if (w && !w.isDestroyed()) w.webContents.send('engine', ev);
}

// ---------- windows ----------
function createWindow(page) {
  win = new BrowserWindow({
    width: 500, height: 800, minWidth: 400, minHeight: 560, show: false, icon: ICON, title: 'Jarvis',
    backgroundColor: '#0a0e14', titleBarStyle: 'hidden',
    titleBarOverlay: { color: '#0a0e14', symbolColor: '#8fa3b8', height: 40 },
    webPreferences: { preload: path.join(__dirname, 'preload.js') },
  });
  win.loadFile(page);
  win.once('ready-to-show', () => { if (!process.argv.includes('--hidden')) win.show(); });
  win.on('close', e => { if (!quitting) { e.preventDefault(); win.hide(); } }); // keep running in the tray
}
function showWindow() {
  if (!win) return;
  if (win.isMinimized()) win.restore();
  win.show();
  win.focus();
}

function createOverlay() {
  if (overlay) return;
  const W = 760, H = 110;
  const { workArea: wa } = screen.getPrimaryDisplay();
  overlay = new BrowserWindow({
    width: W, height: H, x: Math.round(wa.x + (wa.width - W) / 2), y: wa.y + wa.height - H - 16,
    transparent: true, frame: false, resizable: false, movable: false, focusable: false, skipTaskbar: true,
    hasShadow: false, alwaysOnTop: true, show: false,
    webPreferences: { preload: path.join(__dirname, 'preload.js') },
  });
  overlay.setIgnoreMouseEvents(true); // clicks go straight through to whatever is underneath
  overlay.setAlwaysOnTop(true, 'screen-saver');
  overlay.loadFile('overlay.html');
  overlay.once('ready-to-show', () => overlay.showInactive());
}

// ---------- tray ----------
function updateTray() {
  if (!tray) return;
  tray.setToolTip(`Jarvis: ${lastStatus.state}${lastStatus.text ? ' - ' + lastStatus.text : ''}`.slice(0, 120));
  const avail = (lastReady && lastReady.available) || {};
  tray.setContextMenu(Menu.buildFromTemplate([
    { label: 'Show Jarvis', click: showWindow },
    { type: 'separator' },
    { label: 'Brain: Claude', type: 'radio', checked: brain === 'claude', enabled: avail.claude !== false, click: () => setBrain('claude') },
    { label: 'Brain: Local model', type: 'radio', checked: brain === 'local', enabled: avail.local !== false, click: () => setBrain('local') },
    { label: 'Brain: API', type: 'radio', checked: brain === 'api', enabled: avail.api !== false, click: () => setBrain('api') },
    { label: 'Microphone on', type: 'checkbox', checked: !muted, click: m => send({ cmd: 'mute', value: !m.checked }) },
    { type: 'separator' },
    { label: 'Settings / setup...', click: openSetup },
    { label: 'Restart engine', click: startEngine },
    { label: 'Quit Jarvis', click: () => { quitting = true; app.quit(); } },
  ]));
}
function setBrain(name) {
  send({ cmd: 'brain', value: name });
  const c = config();
  if (c) { c.brain = name; saveConfig(c); }
}
function openSetup() {
  stopEngine();
  if (overlay) { overlay.destroy(); overlay = null; }
  win.loadFile('setup.html');
  showWindow();
}

// ---------- IPC (renderer -> main) ----------
ipcMain.on('cmd', (_, c) => {
  if (c && c.cmd === 'brain') return setBrain(c.value);
  if (c && c.cmd === 'restart') return startEngine();
  send(c);
});
ipcMain.handle('state', () => ({ ready: lastReady, status: lastStatus, brain, muted }));
ipcMain.handle('detect', () => new Promise(resolve => {
  let result = null;
  const child = runPython(['--detect'], ev => { if (ev.type === 'detect') result = ev; });
  child.on('exit', () => resolve(result || { error: `Hardware check failed. See ${LOG}` }));
}));
ipcMain.handle('get-setup', () => ({ config: config(), python: pythonPath(), loginItem: app.getLoginItemSettings().openAtLogin,
  hasKeys: { anthropic: !!secret('anthropic'), api: !!secret('api') } }));
ipcMain.handle('save-setup', (_, { config: c, keys = {} }) => {
  saveConfig(c);
  for (const [name, value] of Object.entries(keys)) setSecret(name, value);
  return true;
});
// "Load models" in setup: ask an OpenAI-compatible endpoint which models it serves (works for cloud APIs and vLLM/NIM/LM Studio)
ipcMain.handle('list-models', async (_, { baseUrl, key }) => {
  try {
    const auth = key || secret('api');
    const res = await fetch(`${String(baseUrl).replace(/\/+$/, '')}/models`,
      { headers: auth ? { Authorization: `Bearer ${auth}` } : {}, signal: AbortSignal.timeout(10000) });
    if (!res.ok) return { error: `${res.status} ${res.statusText}` };
    const body = await res.json();
    return { models: (body.data || body.models || []).map(m => m.id || m.name).filter(Boolean).sort() };
  } catch (e) { return { error: e.message }; }
});
ipcMain.on('prepare', e => {
  const child = runPython(['--prepare'], ev => e.sender.send('prepare-event', ev));
  child.on('exit', code => e.sender.send('prepare-event', { type: 'exit', code }));
});
ipcMain.handle('install', (e, what) => new Promise(resolve => {
  const cmds = {
    // winget if the PC has it and it works, otherwise the official installer straight from ollama.com.
    // Waits for the installer only (not the Ollama app it starts), and a failed download exits non-zero.
    ollama: ['powershell', ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command',
      '$ErrorActionPreference = "Stop"; if (Get-Command winget -ErrorAction SilentlyContinue) { ' +
      'winget install --id Ollama.Ollama -e --silent --accept-source-agreements --accept-package-agreements ' +
      '--disable-interactivity; if ($LASTEXITCODE -eq 0) { exit 0 }; "winget failed ($LASTEXITCODE), downloading from ollama.com instead" }; ' +
      '$ProgressPreference = "SilentlyContinue"; $f = "$env:TEMP\\OllamaSetup.exe"; Remove-Item $f -Force -ErrorAction SilentlyContinue; ' +
      '"Downloading Ollama..."; try { Invoke-WebRequest https://ollama.com/download/OllamaSetup.exe -OutFile $f -UseBasicParsing; ' +
      '$p = Start-Process $f -ArgumentList "/VERYSILENT /NORESTART" -PassThru; $null = $p.Handle; $p.WaitForExit(); exit $p.ExitCode } ' +
      'catch { $_ | Out-String; exit 1 }']],
    python: [pythonPath(), ['-m', 'pip', 'install', '-r', path.join(__dirname, '..', 'requirements.txt')]],
  };
  if (!cmds[what]) return resolve(-1);
  const child = spawn(cmds[what][0], cmds[what][1], { windowsHide: true });
  const out = d => e.sender.send('install-output', String(d).replace(/\r/g, '\n'));
  child.stdout.on('data', out);
  child.stderr.on('data', out);
  child.on('error', err => { out(err.message); resolve(-1); });
  child.on('exit', resolve);
}));
ipcMain.on('finish-setup', (_, opts = {}) => {
  if (opts.desktopShortcut) {
    shell.writeShortcutLink(path.join(app.getPath('desktop'), 'Jarvis.lnk'), {
      target: process.execPath, args: app.isPackaged ? '' : `"${__dirname}"`,
      icon: path.join(__dirname, 'icon.ico'), iconIndex: 0, description: 'Jarvis voice assistant',
    });
  }
  if (opts.startWithWindows !== undefined) {
    app.setLoginItemSettings({ openAtLogin: !!opts.startWithWindows, path: process.execPath,
      args: app.isPackaged ? ['--hidden'] : [__dirname, '--hidden'] });
  }
  win.loadFile('index.html');
  startEngine();
  createOverlay();
});
ipcMain.on('open-setup', openSetup);
ipcMain.on('open-path', (_, p) => shell.openPath(p));

// ---------- lifecycle ----------
app.whenReady().then(() => {
  const configured = !!config();
  createWindow(configured ? 'index.html' : 'setup.html');
  tray = new Tray(path.join(__dirname, 'tray.png'));
  tray.on('click', showWindow);
  updateTray();
  globalShortcut.register('Control+Alt+V', () => send({ cmd: 'hotkey' })); // interrupt, or start listening
  if (configured) { startEngine(); createOverlay(); }
});
app.on('window-all-closed', () => { /* stay in the tray */ });
app.on('before-quit', () => { quitting = true; globalShortcut.unregisterAll(); stopEngine(); });
