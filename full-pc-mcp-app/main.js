// Full PC MCP desktop app: window, tray, overlay and global hotkey. The assistant itself is the Python engine
// (jarvis_engine.py), started as a child process and spoken to with JSON lines over stdin/stdout.
const { app, BrowserWindow, Tray, Menu, globalShortcut, ipcMain, nativeImage, net, screen, safeStorage, shell } = require('electron');
const { spawn, execFileSync } = require('child_process');
const crypto = require('crypto');
const os = require('os');
const path = require('path');
const fs = require('fs');
const readline = require('readline');
const update = require('./update.js');

const IS_WIN = process.platform === 'win32', IS_MAC = process.platform === 'darwin', IS_LINUX = process.platform === 'linux';
if (process.env.JARVIS_USER_DATA) app.setPath('userData', process.env.JARVIS_USER_DATA); // tests: never touch real settings
const USER = app.getPath('userData'); // Windows %APPDATA%\Jarvis, macOS ~/Library/Application Support/Jarvis, Linux ~/.config/Jarvis
const PACKAGED = app.isPackaged;
// Installers ship the engine and a standalone Python in resources/. The first run copies both into the user folder and
// runs from there: an AppImage's mount path changes every launch, the macOS app bundle must stay unmodified, and
// Claude Desktop / Claude Code need a server.py path that stays put.
const ENGINE_SRC = PACKAGED ? path.join(process.resourcesPath, 'engine') : path.join(__dirname, '..', 'pc-mcp-engine');
const ENGINE_DIR = PACKAGED ? path.join(USER, 'engine') : ENGINE_SRC;
const ENGINE = path.join(ENGINE_DIR, 'jarvis_engine.py');
// packaged only: private Python that Full PC MCP's packages go into (several GB, so on Windows in Local, not Roaming, AppData)
const RUNTIME = IS_WIN && !process.env.JARVIS_USER_DATA && process.env.LOCALAPPDATA
  ? path.join(process.env.LOCALAPPDATA, 'Jarvis', 'runtime', 'python') : path.join(USER, 'runtime', 'python');
const TOOLS = path.join(USER, 'tools'); // programs setup downloads (ffmpeg on Windows)
const CONFIG = path.join(USER, 'config.json');
const DATA = path.join(USER, 'data');
const STANDBY_ID = path.join(DATA, 'standby.id'); // names the phone helper that may run; without it none does
// API keys, encrypted with the OS keychain via safeStorage (DPAPI / Keychain / libsecret); never written to config.json
const SECRETS = { anthropic: path.join(USER, 'anthropic.key'), api: path.join(USER, 'api.key'), search: path.join(USER, 'search.key'),
  telegram: path.join(USER, 'telegram.key'), calendar: path.join(USER, 'calendar.key'), mail: path.join(USER, 'mail.key') };
const LOG = path.join(USER, 'engine.log');
const ICON = path.join(__dirname, 'icon.png');
const UPDATES = path.join(USER, 'updates'); // a downloaded installer
const AUTOSTART = path.join(os.homedir(), '.config', 'autostart', 'jarvis.desktop'); // Linux
const MENU_ENTRY = path.join(os.homedir(), '.local', 'share', 'applications', 'jarvis.desktop'); // Linux

let win = null, overlay = null, labels = null, tray = null, engine = null, engineReady = false, quitting = false, recovered = false;
let lastFocus = null, lastReady = null, lastStatus = { state: 'loading', text: 'Starting...' }, brain = null, muted = false;

const STANDBY_ONLY = process.argv.includes('--standby'); // at login: start only the phone helper, then end
const SECOND = !STANDBY_ONLY && !app.requestSingleInstanceLock(); // Jarvis is already open
if (SECOND) app.quit();
app.on('second-instance', (_, argv) => {
  if (!argv.includes('--from-phone')) return showWindow();
  // the app was open, but its engine had stopped or failed to start
  if (!(engine && engineReady) && !quitting && config() && !packagesStale()) openJarvis();
});

// ---------- environment ----------
// Apps started from the Dock or a desktop launcher don't get the login shell's PATH, so claude / ollama / brew
// would not be found. Read it once from the shell, and add the usual install folders as a fallback.
function fixPath() {
  const home = os.homedir();
  const extra = [path.join(home, '.local', 'bin')]; // Claude Code's native installer, on every OS
  let shellPath = '';
  if (!IS_WIN) {
    extra.push('/opt/homebrew/bin', '/usr/local/bin', path.join(home, '.claude', 'local'), path.join(home, '.npm-global', 'bin'),
      path.join(home, '.bun', 'bin'), '/usr/bin', '/bin');
    try {
      const out = execFileSync(process.env.SHELL || (IS_MAC ? '/bin/zsh' : '/bin/bash'), ['-ilc', 'printf "@@J@@%s@@J@@" "$PATH"'],
        { encoding: 'utf8', timeout: 5000, stdio: ['ignore', 'pipe', 'ignore'] });
      shellPath = (out.match(/@@J@@(.*)@@J@@/) || [])[1] || '';
    } catch { /* a slow or broken shell profile: the fallback list still applies */ }
  }
  const key = Object.keys(process.env).find(k => k.toUpperCase() === 'PATH') || 'PATH';
  const parts = [...shellPath.split(path.delimiter), ...(process.env[key] || '').split(path.delimiter), ...extra];
  process.env[key] = [...new Set(parts.filter(Boolean))].join(path.delimiter);
}
fixPath();

const readText = p => { try { return fs.readFileSync(p, 'utf8').trim(); } catch { return ''; } };
const sha = file => { try { return crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex').slice(0, 16); } catch { return ''; } };
const runtimePython = () => path.join(RUNTIME, IS_WIN ? 'python.exe' : path.join('bin', 'python3'));
// packaged: a new app version may need new packages; setup installs them before the engine starts
const packagesStale = () => PACKAGED && readText(path.join(RUNTIME, 'JARVIS_REQUIREMENTS')) !== sha(path.join(ENGINE_DIR, 'requirements.txt'));
// Packaged app: copy the engine on every version change, and the bundled Python when its build changes
// (packages installed into it are kept otherwise).
function syncRuntime() {
  if (!PACKAGED) return;
  const stamp = path.join(ENGINE_DIR, '.app-version');
  if (readText(stamp) !== app.getVersion()) {
    fs.mkdirSync(ENGINE_DIR, { recursive: true });
    for (const f of fs.readdirSync(ENGINE_SRC)) fs.copyFileSync(path.join(ENGINE_SRC, f), path.join(ENGINE_DIR, f));
    fs.writeFileSync(stamp, app.getVersion());
  }
  const bundled = path.join(process.resourcesPath, 'python');
  const want = readText(path.join(bundled, 'JARVIS_PYTHON_BUILD')) || 'unknown';
  if (readText(path.join(RUNTIME, 'JARVIS_PYTHON_BUILD')) === want && fs.existsSync(runtimePython())) return;
  if (fs.existsSync(STANDBY_ID)) { // the phone helper runs from the old one: it ends within a second or two
    stopStandby();
    Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 3000);
  }
  const tmp = `${RUNTIME}.new`;
  fs.rmSync(tmp, { recursive: true, force: true });
  fs.cpSync(bundled, tmp, { recursive: true, verbatimSymlinks: true }); // bin/python3 -> python3.12 stays relative
  // macOS copies the download's quarantine flag along; Gatekeeper would then block the copied python3
  if (IS_MAC) try { execFileSync('/usr/bin/xattr', ['-dr', 'com.apple.quarantine', tmp], { stdio: 'ignore' }); } catch { }
  fs.rmSync(RUNTIME, { recursive: true, force: true });
  fs.renameSync(tmp, RUNTIME);
}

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
  if (name === 'telegram') {
    value = value.replace(/[\s\u200b]/g, '');
    if (!/^\d+:[\w-]{30,}$/.test(value)) throw new Error('that is not a Telegram bot key. Go back to Voice & phone and paste the key @BotFather sent you.');
  }
  if (name === 'mail') value = value.replace(/\s/g, ''); // Google shows app passwords in groups of four
  if (name === 'calendar' && !/^(https|webcals?):\/\/\S+$/i.test(value.trim())) throw new Error('the calendar address must start with https://. Go back to Voice & phone and paste the secret address in iCal format.');
  if (!safeStorage.isEncryptionAvailable()) throw new Error('No system keychain is available to store the key safely.');
  // Linux without a keyring falls back to a fixed password ("basic_text"): that is not protection, so refuse
  if (IS_LINUX && safeStorage.getSelectedStorageBackend?.() === 'basic_text') {
    throw new Error('No keyring (GNOME Keyring or KWallet) is running, so the key cannot be stored safely. Start one and try again.');
  }
  fs.mkdirSync(USER, { recursive: true });
  fs.writeFileSync(SECRETS[name], safeStorage.encryptString(value.trim()));
}
function pythonPath() {
  if (process.env.JARVIS_PYTHON) return process.env.JARVIS_PYTHON;
  if (PACKAGED) return runtimePython();
  const venv = path.join(__dirname, '..', '.venv', IS_WIN ? 'Scripts' : 'bin', IS_WIN ? 'python.exe' : 'python3'); // install.ps1 / install.sh
  if (fs.existsSync(venv)) return venv;
  const c = config();
  if (c && c.python && fs.existsSync(c.python)) return c.python;
  if (!IS_WIN) return 'python3';
  try { // the py launcher knows the real interpreter even when "python" is only the Store alias
    return execFileSync('py', ['-3', '-c', 'import sys; print(sys.executable)'], { encoding: 'utf8', windowsHide: true }).trim();
  } catch { return 'python'; }
}
function childEnv() {
  const env = { ...process.env, PYTHONIOENCODING: 'utf-8' };
  if (PACKAGED) env.PYTHONNOUSERSITE = '1'; // the private runtime must not pick up packages from the user's own Python
  const key = Object.keys(env).find(k => k.toUpperCase() === 'PATH') || 'PATH'; // "Path" on Windows: never add a second key
  if (fs.existsSync(path.join(TOOLS, 'ffmpeg'))) env[key] = path.join(TOOLS, 'ffmpeg') + path.delimiter + env[key];
  return env;
}
function engineEnv() {
  const env = childEnv();
  delete env.ANTHROPIC_API_KEY;
  delete env.JARVIS_API_KEY;
  delete env.JARVIS_SEARCH_KEY;
  for (const k of ['JARVIS_TELEGRAM_KEY', 'PC_CALENDAR_URL', 'PC_MAIL_PASSWORD']) delete env[k]; // only the running engine gets them (startEngine), not setup's helpers
  const c = config() || {};
  if (c.claude_auth === 'api_key' && !c.local_only) { const k = secret('anthropic'); if (k) env.ANTHROPIC_API_KEY = k; }
  const k = secret('api');
  if (k) env.JARVIS_API_KEY = k;
  const s = secret('search'); // web_search for the local and API brains (Claude has its own)
  if (s) env.JARVIS_SEARCH_KEY = s;
  return env;
}

// ---------- python processes ----------
function runPython(args, onEvent, extraEnv = {}) {
  fs.mkdirSync(DATA, { recursive: true });
  const child = spawn(pythonPath(), ['-u', ENGINE, ...args, '--config', CONFIG, '--data', DATA],
    { cwd: ENGINE_DIR, env: { ...engineEnv(), ...extraEnv }, windowsHide: true });
  readline.createInterface({ input: child.stdout }).on('line', line => {
    try { onEvent(JSON.parse(line)); } catch { /* not a protocol line */ }
  });
  const log = fs.createWriteStream(LOG, { flags: 'a' });
  child.stderr.pipe(log);
  child.on('error', err => onEvent({ type: 'done', ok: false, error: `Could not start Python: ${err.message}` }));
  return child;
}
const detect = () => new Promise(resolve => {
  let result = null;
  const child = runPython(['--detect'], ev => { if (ev.type === 'detect') result = ev; });
  child.on('exit', () => resolve(result || { error: `Hardware check failed. See ${LOG}` }));
  child.on('error', () => resolve({ error: `Python could not start (${pythonPath()}). See ${LOG}` }));
});

function startEngine() {
  stopEngine();
  try { if (fs.statSync(LOG).size > 5e6) fs.rmSync(LOG); } catch { }
  const started = Date.now();
  // only the running engine gets these, never on a command line
  const keys = Object.fromEntries([['JARVIS_TELEGRAM_KEY', 'telegram'], ['PC_CALENDAR_URL', 'calendar'], ['PC_MAIL_PASSWORD', 'mail']]
    .map(([env, name]) => [env, secret(name)]).filter(([, value]) => value));
  engineReady = false;
  const child = runPython(process.argv.includes('--from-phone') ? ['--from-phone'] : [], ev => {
    if (ev.type === 'ready') { lastReady = ev; brain = ev.brain; engineReady = true; }
    if (ev.type === 'brain') {
      brain = ev.brain;
      if (ev.saved) { const c = config(); if (c && c.brain !== ev.brain) { c.brain = ev.brain; saveConfig(c); } } // switched from the phone
    }
    if (ev.type === 'muted') muted = ev.value;
    if (ev.type === 'focus') lastFocus = ev;
    if (ev.type === 'status') lastStatus = ev;
    if (ev.type !== 'level' && ev.type !== 'panels') updateTray();
    if (ev.type === 'leave') return leave(ev.restart);
    if (ev.type === 'panels') showPanels(ev);
    else if (ev.type === 'labels') showLabels(ev.items);
    else broadcast(ev);
  }, keys);
  child.on('exit', async code => {
    if (engine !== child) return;
    engine = null;
    showLabels([]);
    if (quitting) return;
    showPanels({ panels: [] });
    // an update that needs new Python packages crashes the engine at once: open setup, which installs them
    if (code && Date.now() - started < 20000 && !recovered) {
      recovered = true;
      const hw = await detect();
      if (hw && !hw.error && hw.python_missing.length) { openSetup(); return; }
    }
    broadcast({ type: 'engine_exit', code, log: LOG });
  });
  engine = child;
  startStandby(true);
}
// The helper that answers the phone while Jarvis is off (standby.py). It outlives this app; a newer one ends the one before.
const stopStandby = () => fs.rmSync(STANDBY_ID, { force: true });
function startStandby(starting) {
  const c = config() || {}, wanted = (!c.local_only || c.phone_with_local_only) && c.standby !== false && fs.existsSync(SECRETS.telegram);
  try { setStandbyLogin(wanted && !startsAtLogin()); } catch (err) { fs.appendFileSync(LOG, `phone helper at login: ${err.message}\n`); }
  if (!wanted) return stopStandby();
  const key = secret('telegram');
  if (!key) return fs.appendFileSync(LOG, 'phone helper: the bot key could not be read (is the keychain locked?)\n');
  const id = crypto.randomUUID();
  fs.mkdirSync(DATA, { recursive: true });
  fs.writeFileSync(STANDBY_ID, id);
  // a venv's python.exe starts another one, which would open a window; pythonw.exe never does
  const quiet = pythonPath().replace(/python\.exe$/i, 'pythonw.exe');
  const child = spawn(fs.existsSync(quiet) ? quiet : pythonPath(), [path.join(ENGINE_DIR, 'standby.py'), '--data', DATA, '--id', id, '--name', c.name || 'Jarvis',
    '--starting', starting ? '1' : '0', '--', ...launchCommand(), '--hidden', '--from-phone'],
  { cwd: DATA, detached: true, stdio: 'ignore', windowsHide: true, env: { ...childEnv(), JARVIS_TELEGRAM_KEY: key } });
  child.on('error', err => fs.appendFileSync(LOG, `phone helper: ${err.message}\n`));
  child.unref();
}
function stopEngine() {
  if (!engine) return;
  const old = engine;
  engine = null;
  try { old.stdin.write('{"cmd":"quit"}\n'); } catch { }
  setTimeout(() => { try { old.kill(); } catch { } }, 1500);
}
// The user told Jarvis to close or restart itself. The old engine must be gone first: two don't fit on a small graphics card.
function leave(restart) {
  const child = engine;
  quitting = true;
  let gone = false;
  const go = () => { if (gone) return; gone = true; if (restart) app.relaunch(); app.quit(); };
  if (!child) return go();
  child.once('exit', go);
  setTimeout(go, 5000);
  stopEngine();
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
    backgroundColor: '#0a0e14',
    // macOS keeps its traffic lights (inset into the title bar); Windows and Linux draw their buttons over it
    ...(IS_MAC ? { titleBarStyle: 'hiddenInset' }
      : { titleBarStyle: 'hidden', titleBarOverlay: { color: '#0a0e14', symbolColor: '#8fa3b8', height: 40 } }),
    webPreferences: { preload: path.join(__dirname, 'preload.js') },
  });
  win.loadFile(page);
  const hidden = process.argv.includes('--hidden') || (IS_MAC && app.getLoginItemSettings().wasOpenedAtLogin);
  win.once('ready-to-show', () => { if (!hidden) win.show(); });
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
  if (IS_MAC) overlay.setVisibleOnAllWorkspaces(true, { visibleOnFullScreen: true });
  overlay.loadFile('overlay.html');
  overlay.once('ready-to-show', () => overlay.showInactive());
}

// Numbers over everything clickable, on the monitor the window is on. Click-through, like the overlay.
function showLabels(items) {
  if (!items.length || quitting) { if (labels) labels.hide(); return; }
  // screen pixels -> CSS pixels; a Mac already counts in those, and has no screenToDipPoint
  const dip = items.map(i => ({ n: i.n, ...(IS_MAC ? { x: i.left, y: i.top } : screen.screenToDipPoint({ x: i.left, y: i.top })) }));
  const { bounds } = screen.getDisplayNearestPoint(dip[0]);
  const draw = () => {
    labels.setBounds(bounds);
    if (IS_MAC) labels.showInactive(); // shown first: that is when macOS moves it down, below the menu bar
    const at = IS_MAC ? labels.getBounds() : bounds;
    labels.webContents.send('engine', { type: 'labels', items: dip.map(({ n, x, y }) => ({ n, x: x - at.x, y: y - at.y })) });
    labels.showInactive();
  };
  if (labels) return labels.webContents.isLoading() ? labels.webContents.once('did-finish-load', draw) : draw();
  labels = new BrowserWindow({
    ...bounds, transparent: true, frame: false, resizable: false, movable: false, focusable: false, skipTaskbar: true,
    hasShadow: false, alwaysOnTop: true, show: false, title: 'Jarvis labels',
    webPreferences: { preload: path.join(__dirname, 'preload.js') },
  });
  labels.setIgnoreMouseEvents(true);
  labels.setAlwaysOnTop(true, 'screen-saver');
  labels.webContents.once('did-finish-load', draw);
  labels.loadFile('labels.html');
}

// The live panels: one window per monitor that has any. Click-through like the overlay, so only Jarvis can move them.
const panelWins = new Map(); // display id -> window
let panelData = null;
function panelDisplays() { // counted as in the engine: the main one, then left to right
  const main = screen.getPrimaryDisplay();
  return [main, ...screen.getAllDisplays().filter(d => d.id !== main.id).sort((a, b) => a.bounds.x - b.bounds.x || a.bounds.y - b.bounds.y)];
}
function showPanels({ panels, data }) {
  if (quitting) return;
  panelData = panels.length ? data || panelData : null;
  const displays = panelDisplays(), on = new Map(displays.map(d => [d.id, []]));
  for (const p of panels) on.get((displays[p.monitor - 1] || displays[0]).id).push(p); // unplugged: back to the main one
  for (const [id, w] of panelWins) if (!on.has(id)) { w.destroy(); panelWins.delete(id); }
  for (const d of displays) {
    const mine = on.get(d.id);
    let w = panelWins.get(d.id);
    if (!w && !mine.length) continue;
    const msg = { type: 'panels', panels: mine, data: panelData, fresh: !!data };
    const draw = () => {
      if (w.isDestroyed()) return;
      w.setBounds(d.workArea);
      w.webContents.send('engine', msg);
      if (mine.length) w.showInactive(); else w.hide();
    };
    if (w) { if (w.webContents.isLoading()) w.webContents.once('did-finish-load', draw); else draw(); continue; }
    w = new BrowserWindow({
      ...d.workArea, transparent: true, frame: false, resizable: false, movable: false, focusable: false, skipTaskbar: true,
      hasShadow: false, alwaysOnTop: true, show: false, title: 'Jarvis panel',
      webPreferences: { preload: path.join(__dirname, 'preload.js') },
    });
    panelWins.set(d.id, w);
    w.setIgnoreMouseEvents(true);
    w.setAlwaysOnTop(true, 'screen-saver');
    w.webContents.once('did-finish-load', draw);
    w.loadFile('panel.html');
  }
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
    { label: 'Link another PC...', click: () => { showWindow(); send({ cmd: 'text', text: 'link another PC' }); } },
    { label: newVersion ? `Update to ${newVersion}...` : 'Settings / setup...', click: openSetup },
    { label: 'Restart engine', click: startEngine },
    { label: 'Quit Jarvis', click: () => { quitting = true; app.quit(); } },
  ]));
}
function setBrain(name) {
  send({ cmd: 'brain', value: name });
  const c = config();
  if (c) { c.brain = name; saveConfig(c); }
}
function openJarvis() {
  win.loadFile('index.html');
  startEngine();
  createOverlay();
}
function openSetup() {
  stopEngine();
  if (overlay) { overlay.destroy(); overlay = null; }
  if (labels) { labels.destroy(); labels = null; }
  for (const w of panelWins.values()) w.destroy();
  panelWins.clear();
  win.loadFile('setup.html');
  showWindow();
}

// ---------- installs (setup wizard) ----------
const ps = script => ['powershell', ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command',
  '$ErrorActionPreference = "Stop"; $ProgressPreference = "SilentlyContinue"; ' +
  '[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12; ' +
  `try { ${script} } catch { $_ | Out-String; exit 1 }`]];
const sh = (script, env) => ['/bin/bash', ['-c', `set -euo pipefail\n${script}`], env];
// A step can also be a function. Fresh Ubuntu has no curl, so install scripts are downloaded here.
const download = (url, file) => async out => {
  out(`Downloading ${url}\n`);
  const res = await fetch(url, { signal: AbortSignal.timeout(120000) });
  if (!res.ok) { out(`Download failed: ${res.status} ${res.statusText}\n`); return 1; }
  fs.writeFileSync(file, Buffer.from(await res.arrayBuffer()));
  return 0;
};
const tmpFile = name => path.join(os.tmpdir(), `jarvis-${process.pid}-${name}`);

const INSTALLS = {
  // Python packages: the PyTorch build the hardware report picked (CUDA 12.8 / 12.6 / CPU / macOS), then the rest
  python: async () => {
    stopStandby(); // Windows can't replace packages that are in use; startEngine starts it again
    const hw = await detect();
    if (!hw || hw.error) throw new Error(hw ? hw.error : 'Python did not answer');
    const py = pythonPath(), t = hw.torch;
    const pip = (...a) => [py, ['-m', 'pip', 'install', '--disable-pip-version-check', '--no-warn-script-location', ...a]];
    const torchOk = t.build === 'pypi' ? !!t.installed : t.installed === t.build;
    const steps = [];
    if (!torchOk && t.installed && t.build !== 'pypi') steps.push([py, ['-m', 'pip', 'uninstall', '-y', 'torch', 'torchaudio']]);
    if (!torchOk) steps.push(pip('torch', 'torchaudio', ...(t.index_url ? ['--index-url', t.index_url] : [])));
    steps.push(pip('-r', path.join(ENGINE_DIR, 'requirements.txt')));
    // pynput's Linux dependency evdev has no wheels (fresh Ubuntu has no compiler); its X11 backend never uses it
    if (IS_LINUX) steps.push(pip('--no-deps', 'pynput==1.8.2'));
    // faster-whisper's CTranslate2 is a CUDA 12 build: CUDA 13 torch doesn't bring the cuBLAS 12 it loads
    if (t.build === 'cu132' && !(IS_LINUX && process.arch === 'arm64')) steps.push(pip('nvidia-cublas-cu12'));
    return steps;
  },
  ffmpeg: async () => (IS_WIN ? [ps(
    '$z = "$env:TEMP\\jarvis-ffmpeg.zip"; $d = "$env:TEMP\\jarvis-ffmpeg"; "Downloading ffmpeg..."; ' +
    'Invoke-WebRequest https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip -OutFile $z -UseBasicParsing; ' +
    'Remove-Item $d -Recurse -Force -ErrorAction SilentlyContinue; New-Item -ItemType Directory $d | Out-Null; ' +
    'tar.exe -xf $z -C $d; if ($LASTEXITCODE) { throw "Could not unpack ffmpeg" }; ' +
    '$exe = Get-ChildItem $d -Recurse -Filter ffmpeg.exe | Select-Object -First 1; if (-not $exe) { throw "ffmpeg.exe not in the download" }; ' +
    '$to = Join-Path $env:JARVIS_TOOLS "ffmpeg"; New-Item -ItemType Directory -Force $to | Out-Null; Copy-Item $exe.FullName (Join-Path $to "ffmpeg.exe") -Force; ' +
    'Remove-Item $z, $d -Recurse -Force -ErrorAction SilentlyContinue; "ffmpeg is ready"')] : []),
  // PyTorch needs it on a fresh Windows; asks for administrator permission once
  vcredist: async () => (IS_WIN ? [ps(
    '$f = "$env:TEMP\\vc_redist.x64.exe"; "Downloading the Visual C++ runtime..."; ' +
    'Invoke-WebRequest https://aka.ms/vs/17/release/vc_redist.x64.exe -OutFile $f -UseBasicParsing; ' +
    '"Installing (Windows asks for permission)..."; $p = Start-Process $f -ArgumentList "/install","/quiet","/norestart" -Verb RunAs -PassThru; ' +
    '$null = $p.Handle; $p.WaitForExit(); if (@(0, 1638, 1641, 3010) -notcontains $p.ExitCode) { "Setup exit code $($p.ExitCode)"; exit 1 }; "Done"')] : []),
  portaudio: async () => (IS_LINUX ? [sh(
    'if ! command -v pkexec >/dev/null; then echo "Run this in a terminal, then press Check again: sudo apt install libportaudio2"; exit 1; fi\n' +
    'pkexec sh -c "if command -v apt-get >/dev/null; then apt-get install -y libportaudio2; ' +
    'elif command -v dnf >/dev/null; then dnf install -y portaudio; elif command -v pacman >/dev/null; then pacman -S --noconfirm portaudio; ' +
    'elif command -v zypper >/dev/null; then zypper --non-interactive install libportaudio2; else exit 3; fi"')] : []),
  // winget if the PC has it and it works, otherwise the official installer straight from ollama.com.
  // Waits for the installer only (not the Ollama app it starts), and a failed download exits non-zero.
  ollama: async () => [IS_WIN ? ps(
    'if (Get-Command winget -ErrorAction SilentlyContinue) { ' +
    'winget install --id Ollama.Ollama -e --silent --accept-source-agreements --accept-package-agreements ' +
    '--disable-interactivity; if ($LASTEXITCODE -eq 0) { exit 0 }; "winget failed ($LASTEXITCODE), downloading from ollama.com instead" }; ' +
    '$f = "$env:TEMP\\OllamaSetup.exe"; Remove-Item $f -Force -ErrorAction SilentlyContinue; "Downloading Ollama..."; ' +
    'Invoke-WebRequest https://ollama.com/download/OllamaSetup.exe -OutFile $f -UseBasicParsing; ' +
    '$p = Start-Process $f -ArgumentList "/VERYSILENT /NORESTART" -PassThru; $null = $p.Handle; $p.WaitForExit(); exit $p.ExitCode')
    : IS_MAC ? sh(
      'z="$(mktemp -d)/Ollama.zip"; echo "Downloading Ollama..."; curl -fsSL -o "$z" https://ollama.com/download/Ollama-darwin.zip\n' +
      'dest=/Applications; [ -w "$dest" ] || { dest="$HOME/Applications"; mkdir -p "$dest"; }\n' +
      'ditto -xk "$z" "$dest" && rm -f "$z" && open -a "$dest/Ollama.app" --args hidden && echo "Ollama is installed in $dest"')
      : null].filter(Boolean).concat(IS_LINUX ? linuxOllama() : []),
  // Anthropic's native installer (no Node.js needed); signing in happens once in a terminal afterwards
  claude: async () => {
    if (IS_WIN) return [ps('irm https://claude.ai/install.ps1 | iex')];
    const f = tmpFile('claude-install.sh');
    return [download('https://claude.ai/install.sh', f), ['/bin/bash', [f]]];
  },
};
// The official script needs root, curl and zstd (fresh Ubuntu has neither): one admin prompt installs all three
function linuxOllama() {
  const f = tmpFile('ollama-install.sh');
  return [download('https://ollama.com/install.sh', f), sh(
    'if ! command -v pkexec >/dev/null; then echo "Run this in a terminal, then press Check again:"; ' +
    'echo "  sudo apt install -y curl zstd && curl -fsSL https://ollama.com/install.sh | sh"; exit 1; fi\n' +
    'set +e; pkexec env PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin sh -c \'' +
    'need=""; for p in curl zstd; do command -v $p >/dev/null || need="$need $p"; done\n' +
    'if [ -n "$need" ]; then if command -v apt-get >/dev/null; then apt-get install -y $need; ' +
    'elif command -v dnf >/dev/null; then dnf install -y $need; elif command -v pacman >/dev/null; then pacman -S --noconfirm $need; ' +
    'elif command -v zypper >/dev/null; then zypper --non-interactive install $need; fi; fi\n' +
    'sh "$1"\' sh "$JARVIS_SCRIPT"; rc=$?; rm -f "$JARVIS_SCRIPT"\n' +
    'if [ $rc = 126 ]; then echo "Cancelled at the password prompt."; fi; exit $rc', { JARVIS_SCRIPT: f })];
}

function runStep(step, out) {
  if (typeof step === 'function') return step(out).catch(err => { out(`${err.message}\n`); return -1; });
  const [cmd, args, extraEnv] = step;
  return new Promise(resolve => {
    const child = spawn(cmd, args, { windowsHide: true, env: { ...childEnv(), JARVIS_TOOLS: TOOLS, ...extraEnv } });
    child.stdout.on('data', d => out(d));
    child.stderr.on('data', d => out(d));
    child.on('error', err => { out(`${err.message}\n`); resolve(-1); });
    child.on('exit', code => resolve(code ?? -1));
  });
}
ipcMain.handle('install', async (e, what) => {
  jobs++;
  try {
    return await install(what, d => { if (!e.sender.isDestroyed()) e.sender.send('install-output', String(d).replace(/\r\n?/g, '\n')); });
  } finally { jobs--; }
});
async function install(what, out) {
  if (!INSTALLS[what]) return -1;
  try {
    for (const step of await INSTALLS[what]()) {
      const code = await runStep(step, out);
      if (code !== 0) return code;
    }
    if (what === 'python' && PACKAGED) fs.writeFileSync(path.join(RUNTIME, 'JARVIS_REQUIREMENTS'), sha(path.join(ENGINE_DIR, 'requirements.txt')));
    return 0;
  } catch (err) { out(`${err.message}\n`); return -1; }
}

// pc-control in Claude Desktop and Claude Code, pointing at this install's Python and server.py
function addToClaudeDesktop(file, entry) {
  let cfg = {};
  if (fs.existsSync(file)) {
    const text = fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, '');
    if (text.trim()) cfg = JSON.parse(text); // throws: a file we can't read is never overwritten
    if (!cfg || typeof cfg !== 'object' || Array.isArray(cfg)) throw new Error('it is not a JSON object');
    if (!fs.existsSync(`${file}.before-jarvis`)) fs.copyFileSync(file, `${file}.before-jarvis`);
  }
  cfg.mcpServers = { ...(cfg.mcpServers || {}), 'pc-control': entry };
  fs.writeFileSync(`${file}.tmp`, JSON.stringify(cfg, null, 2));
  fs.renameSync(`${file}.tmp`, file);
}
ipcMain.handle('register-mcp', async (_, { desktopFiles = [], code = false } = {}) => {
  const py = pythonPath(), server = path.join(ENGINE_DIR, 'server.py'), results = [];
  const mic = (config() || {}).mic;
  const entry = { command: py, args: [server], ...(mic ? { env: { PC_MIC: mic } } : {}) };
  for (const file of desktopFiles) {
    if (path.basename(file) !== 'claude_desktop_config.json') continue;
    try { addToClaudeDesktop(file, entry); results.push({ ok: true, text: 'Added to Claude Desktop (restart it to see pc-control)' }); }
    catch (err) { results.push({ ok: false, text: `Claude Desktop config not changed: ${err.message} (${file})` }); }
  }
  if (code) {
    const out = [];
    await runStep(['claude', ['mcp', 'remove', 'pc-control', '-s', 'user']], d => out.push(d)); // fine if it wasn't there
    out.length = 0;
    const rc = await runStep(['claude', ['mcp', 'add', '-s', 'user', 'pc-control', '--', py, server]], d => out.push(d));
    results.push(rc === 0 ? { ok: true, text: 'Added to Claude Code (all your projects)' }
      : { ok: false, text: `Claude Code: ${out.join('').trim().slice(-300) || `exit code ${rc}`}` });
  }
  return results;
});
// Claude Code signs in once in a terminal (browser login); open one running it
ipcMain.handle('claude-sign-in', () => {
  const opts = { detached: true, stdio: 'ignore', env: childEnv() };
  if (IS_WIN) spawn('cmd.exe', ['/c', 'start', '"Claude sign-in"', 'cmd', '/k', 'claude'], { ...opts, windowsHide: false }).unref();
  else if (IS_MAC) spawn('osascript', ['-e', 'tell application "Terminal" to do script "claude"', '-e', 'tell application "Terminal" to activate'], opts).unref();
  else {
    for (const [t, ...a] of [['x-terminal-emulator', '-e', 'claude'], ['gnome-terminal', '--', 'claude'], ['konsole', '-e', 'claude'], ['xterm', '-e', 'claude']]) {
      try { execFileSync('which', [t], { stdio: 'ignore' }); spawn(t, a, opts).unref(); return true; } catch { }
    }
    return false;
  }
  return true;
});

// ---------- start at login, shortcuts ----------
function launchCommand() { // how a launcher or login item starts this app
  if (process.env.APPIMAGE) return [process.env.APPIMAGE];
  return PACKAGED ? [process.execPath] : [process.execPath, __dirname];
}
function desktopEntry(extraArgs = '') {
  const q = s => `"${String(s).replace(/(["`$\\])/g, '\\$1')}"`;
  const icon = path.join(os.homedir(), '.local', 'share', 'icons', 'jarvis.png');
  fs.mkdirSync(path.dirname(icon), { recursive: true });
  fs.copyFileSync(ICON, icon);
  return `[Desktop Entry]\nType=Application\nName=Jarvis\nComment=Voice assistant that controls your computer\n` +
    `Exec=${launchCommand().map(q).join(' ')}${extraArgs}\nIcon=${icon}\nTerminal=false\nCategories=Utility;\nStartupWMClass=Jarvis\n`;
}
function loginItem() {
  if (IS_LINUX) return fs.existsSync(AUTOSTART);
  const [exe, ...args] = launchCommand();
  return app.getLoginItemSettings({ path: exe, args: [...args, '--hidden'] }).openAtLogin; // Windows compares the whole command
}
// ... and is not switched off in Task Manager (Windows)
function startsAtLogin() {
  if (!IS_WIN) return loginItem();
  const [exe, ...args] = launchCommand();
  return loginItem() && app.getLoginItemSettings({ path: exe, args }).launchItems.some(i => i.name !== STANDBY_LOGIN && i.enabled);
}
const STANDBY_LOGIN = 'Jarvis standby';
// Without Jarvis itself starting at login, only the phone helper does.
function setStandbyLogin(on) {
  if (process.env.JARVIS_USER_DATA) return; // tests
  const [exe, ...args] = [...launchCommand(), '--standby'];
  if (IS_WIN) {
    const off = app.getLoginItemSettings({ path: exe, args }).launchItems.some(i => i.name === STANDBY_LOGIN && !i.enabled);
    if (on && off) return; // switched off in Task Manager: writing it again would switch it on
    return app.setLoginItemSettings({ openAtLogin: on, path: exe, args, name: STANDBY_LOGIN });
  }
  const file = IS_LINUX ? path.join(path.dirname(AUTOSTART), 'jarvis-standby.desktop')
    : path.join(os.homedir(), 'Library', 'LaunchAgents', 'io.github.kffod.jarvis.standby.plist');
  if (!on) return fs.rmSync(file, { force: true });
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const xml = s => `<string>${s.replace(/&/g, '&amp;').replace(/</g, '&lt;')}</string>`;
  fs.writeFileSync(file, IS_LINUX ? desktopEntry(' --standby') : '<?xml version="1.0" encoding="UTF-8"?>\n<plist version="1.0"><dict>' +
    `<key>Label</key>${xml(path.basename(file, '.plist'))}<key>ProgramArguments</key><array>${[exe, ...args].map(xml).join('')}</array>` +
    '<key>RunAtLoad</key><true/></dict></plist>\n');
}
function setLoginItem(on) {
  if (IS_LINUX) {
    if (!on) { fs.rmSync(AUTOSTART, { force: true }); return; }
    fs.mkdirSync(path.dirname(AUTOSTART), { recursive: true });
    fs.writeFileSync(AUTOSTART, desktopEntry(' --hidden'));
    return;
  }
  const [exe, ...args] = launchCommand();
  app.setLoginItemSettings({ openAtLogin: on, path: exe, args: [...args, '--hidden'] });
}

// ---------- updates ----------
let newVersion = '', updating = null; // the newer version that is out; { percent } while it is being installed
let jobs = 0; // running steps of the setup page: an update must not cut one off
const webGet = (url, o) => net.fetch(url, o); // knows the system's proxy, unlike Node's
async function checkUpdate() {
  const found = await update.check(app.getVersion(), webGet), before = newVersion;
  newVersion = found.newer ? found.version : '';
  if (newVersion !== before) {
    updateTray();
    if (newVersion) broadcast({ type: 'update', version: newVersion });
  }
  return found;
}
// Jarvis looks by itself too, a minute after it starts and then every 6 hours. Never with Local only on.
function watchUpdates() {
  try { fs.rmSync(UPDATES, { recursive: true, force: true }); } catch { } // the last installer; it may still be closing
  const look = () => { if (PACKAGED && !(config() || {}).local_only) checkUpdate().catch(() => { }); };
  setTimeout(look, 60 * 1000);
  setInterval(look, 6 * 3600 * 1000);
}
ipcMain.handle('check-update', async () => {
  try {
    const found = await checkUpdate();
    return { current: app.getVersion(), version: found.version, newer: found.newer, canInstall: PACKAGED && !!found.file };
  } catch (err) { return { error: err.name === 'TimeoutError' || /^net::/.test(err.message) ? 'GitHub did not answer. Check the internet connection.' : err.message }; }
});
ipcMain.handle('install-update', async () => {
  if (updating) return;
  const show = u => { updating = u.error ? null : u; broadcast({ type: 'updating', ...u }); };
  const idle = () => { if (jobs) throw new Error('wait until the installation below is done.'); };
  show({ percent: 0 });
  try {
    idle();
    const { file, newer } = await checkUpdate();
    if (!PACKAGED || !newer || !file) throw new Error('there is nothing to install.');
    let last = -1;
    const installer = await update.download(file, UPDATES, p => { if (p !== last && p < 100) show({ percent: last = p }); }, webGet);
    idle();
    show({ percent: 100 });
    await update.install(installer, file.sha256);
    leave(false);
  } catch (err) {
    show({ error: err.message });
    fs.appendFileSync(LOG, `update: ${err.message}\n`);
  }
});
ipcMain.on('open-releases', () => shell.openExternal(update.PAGE));

// ---------- IPC (renderer -> main) ----------
ipcMain.on('cmd', (_, c) => {
  if (c && c.cmd === 'brain') return setBrain(c.value);
  if (c && c.cmd === 'restart') return startEngine();
  send(c);
});
ipcMain.handle('state', () => ({ update: newVersion, ready: lastReady, status: lastStatus, focus: lastFocus, brain, muted }));
ipcMain.handle('detect', () => detect());
// Claude Code records the signed-in account in ~/.claude.json (the token itself is in the keychain or ~/.claude)
const claudeSignedIn = () => !!(readJSON(path.join(process.env.CLAUDE_CONFIG_DIR || os.homedir(), '.claude.json'), null) || {}).oauthAccount;
ipcMain.handle('get-setup', () => ({ version: app.getVersion(), update: newVersion, updating, config: config(), python: pythonPath(), loginItem: loginItem(), platform: process.platform,
  packaged: PACKAGED, log: LOG, stale: packagesStale(), claudeSignedIn: claudeSignedIn(),
  hasKeys: { anthropic: !!secret('anthropic'), api: !!secret('api'), search: !!secret('search'), telegram: !!secret('telegram'),
    calendar: !!secret('calendar'), mail: !!secret('mail') } }));
ipcMain.handle('save-setup', (_, { config: c, keys = {} }) => {
  saveConfig(c);
  try { for (const [name, value] of Object.entries(keys)) setSecret(name, value); } catch (err) { return { error: err.message }; }
  if (!secret('telegram') || (c.local_only && !c.phone_with_local_only) || c.standby === false) startStandby(); // ends it now, not only at Finish
  return true;
});
// "Load" in setup: ask an OpenAI-compatible endpoint which models it serves (works for cloud APIs and vLLM/NIM/LM Studio)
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
// "Test" in setup: can this server and model answer, and use tools? (probe_brain in the engine; a key typed but not
// saved yet goes in the environment, never on the command line)
ipcMain.handle('test-brain', (_, { kind, url, model, key }) => new Promise(resolve => {
  let result = null;
  const child = runPython(['--probe', JSON.stringify({ kind, url, model })], ev => { if (ev.type === 'probe') result = ev; },
    key ? { JARVIS_PROBE_KEY: key } : {});
  child.on('exit', () => resolve(result || { ok: false, tools: null, text: `The test could not run. See ${LOG}` }));
}));
ipcMain.on('prepare', e => {
  jobs++;
  const child = runPython(['--prepare'], ev => e.sender.send('prepare-event', ev));
  child.once('close', () => { jobs--; }); // also when it could not start
  child.on('exit', code => e.sender.send('prepare-event', { type: 'exit', code }));
});
ipcMain.on('finish-setup', (_, opts = {}) => {
  try {
    if (opts.desktopShortcut && IS_WIN && !PACKAGED) { // the Setup.exe makes its own
      shell.writeShortcutLink(path.join(app.getPath('desktop'), 'Jarvis.lnk'), {
        target: process.execPath, args: PACKAGED ? '' : `"${__dirname}"`,
        icon: path.join(__dirname, 'icon.ico'), iconIndex: 0, description: 'Jarvis voice assistant',
      });
    }
    if (opts.desktopShortcut && IS_LINUX && !fs.existsSync('/usr/share/applications/jarvis.desktop')) { // the .deb has its own
      fs.mkdirSync(path.dirname(MENU_ENTRY), { recursive: true });
      fs.writeFileSync(MENU_ENTRY, desktopEntry());
    }
    if (opts.startAtLogin !== undefined) setLoginItem(!!opts.startAtLogin);
  } catch (err) { fs.appendFileSync(LOG, `shortcut / login item: ${err.message}\n`); } // never block finishing setup
  openJarvis();
});
ipcMain.on('open-setup', openSetup);
ipcMain.on('open-path', (_, p) => shell.openPath(p));

// ---------- lifecycle ----------
// CI / support check of a fresh install, no window: copy the runtime, install the Python packages, then run the
// hardware report and the quick self-test with them. Exit code 0 only if every step worked.
async function selfInstallTest() {
  const logFile = path.join(USER, 'self-install-test.log'); // Windows GUI apps have no console: CI reads this file
  fs.mkdirSync(USER, { recursive: true });
  const say = d => { process.stdout.write(String(d)); fs.appendFileSync(logFile, String(d)); };
  let code = 1;
  try {
    syncRuntime();
    say(`python: ${pythonPath()}\nengine: ${ENGINE_DIR}\n`);
    if (await install('python', say) !== 0) throw new Error('package install failed');
    const hw = await detect();
    say(`detect: ${JSON.stringify(hw)}\n`);
    if (!hw || hw.error || hw.python_missing.length) throw new Error(`packages still missing: ${hw && (hw.error || hw.python_missing)}`);
    code = await new Promise(resolve => {
      const child = spawn(pythonPath(), ['-u', ENGINE, '--selftest', '--quick', '--data', path.join(USER, 'selftest')],
        { cwd: ENGINE_DIR, env: childEnv(), windowsHide: true });
      child.stdout.on('data', say);
      child.stderr.on('data', say);
      child.on('error', err => { say(`${err.message}\n`); resolve(1); });
      child.on('exit', c => resolve(c ?? 1));
    });
  } catch (err) { say(`SELF-INSTALL TEST FAILED: ${err.message}\n`); }
  say(code === 0 ? 'SELF-INSTALL TEST OK\n' : `SELF-INSTALL TEST FAILED (exit ${code})\n`);
  app.exit(code);
}

app.whenReady().then(() => {
  if (SECOND) return; // quitting takes a moment: touch nothing of the one that runs
  if (process.argv.includes('--self-install-test')) return selfInstallTest();
  if (STANDBY_ONLY) {
    if (IS_MAC) app.dock.hide();
    startStandby(false);
    return setTimeout(() => app.quit(), 1000);
  }
  try { syncRuntime(); } catch (err) { fs.mkdirSync(USER, { recursive: true }); fs.appendFileSync(LOG, `runtime copy failed: ${err.stack}\n`); }
  const configured = !!config() && !packagesStale();
  createWindow(configured ? 'index.html' : 'setup.html');
  // macOS menu bar: a black + alpha template image (trayTemplate@2x.png loads by itself), tinted by the system
  const trayIcon = nativeImage.createFromPath(path.join(__dirname, IS_MAC ? 'trayTemplate.png' : 'tray.png'));
  if (IS_MAC) trayIcon.setTemplateImage(true);
  tray = new Tray(trayIcon);
  tray.on('click', showWindow);
  updateTray();
  globalShortcut.register('Control+Alt+V', () => send({ cmd: 'hotkey' })); // interrupt, or start listening
  if (configured) { startEngine(); createOverlay(); }
  watchUpdates();
});
app.on('window-all-closed', () => { /* stay in the tray */ });
app.on('activate', showWindow); // macOS: clicking the Dock icon
app.on('before-quit', () => { quitting = true; globalShortcut.unregisterAll(); stopEngine(); });
