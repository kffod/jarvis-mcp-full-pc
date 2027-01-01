// Setup wizard: detects the hardware, installs the system parts and Python packages Full PC MCP needs, offers presets,
// lets the user pick GPU / models / memory limits / Claude access, then sets up everything the choices need.
// Writes config.json in the Full PC MCP user folder (API keys are stored separately, encrypted).
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const opt = (value, label, selected) => `<option value="${esc(value)}"${selected ? ' selected' : ''}>${esc(label)}</option>`;
const PLATFORM = window.jarvis.platform;
const SYS_VOICE = { win32: 'Windows voice', darwin: 'macOS voice' }[PLATFORM] || 'System voice';
const STEPS = ['Your computer', 'Performance', 'Brain', 'Voice & phone', 'Install'];
const PRESET_TEXT = {
  light: `Speech recognition and voice run on the processor. ${SYS_VOICE}, small 1.5B local model. Works on any computer.`,
  balanced: 'Accurate speech recognition and the natural neural voice on the graphics card, 3B local model. Best for 6 to 8 GB cards.',
  performance: 'Most accurate speech recognition and a smarter 7B local model. Needs 10 GB or more of video memory.',
  apple: 'Made for M-series Macs: accurate speech recognition, the macOS voice, and a 3B local model on the Mac\'s graphics chip.',
};
// Same numbers as gpu_estimate_gb in jarvis_engine.py (detect() sends them as hw.estimate), so the meter and the
// recommended preset agree
const localGb = () => (parseFloat((cfg.local_model.match(/(\d+(?:\.\d+)?)b/i) || [])[1] || 3) * hw.estimate.gb_per_billion
  + hw.estimate.runtime_gb + cfg.local_ctx / 8192 * hw.estimate.gb_per_8k_ctx);

let hw = null, cfg = null, step = 0, shownStep = -1, hasKeys = {}, newKeys = {}, prepared = false, info = {};
const isLocalHost = h => /\/\/(localhost|127\.0\.0\.1|\[::1\])(:|\/|$)/.test(h || 'http://localhost');
// "Local only" allows this computer and the user's own network. The engine decides (on_own_network in
// jarvis_engine.py); this copy only drives the hints and buttons here.
function onOwnNetwork(url) {
  url = String(url || '').trim();
  if (!url || /[\\@]/.test(url.split(/[/?#]/, 3).slice(0, 3).join('/'))) return false; // user@host, backslashes: refused
  let host;
  try { host = new URL(/:\/\//.test(url) ? url : `http://${url}`).hostname.toLowerCase().replace(/^\[|\]$/g, '').replace(/\.$/, ''); } catch { return false; }
  if (!host) return false;
  const mapped = host.match(/^::ffff:([0-9a-f]{1,4}):([0-9a-f]{1,4})$/); // [::ffff:192.168.1.5] -> 192.168.1.5
  if (mapped) { const [x, y] = [parseInt(mapped[1], 16), parseInt(mapped[2], 16)]; host = `${x >> 8}.${x & 255}.${y >> 8}.${y & 255}`; }
  const v4 = host.match(/^(\d+)\.(\d+)\.\d+\.\d+$/);
  if (v4) {
    const [a, b] = [Number(v4[1]), Number(v4[2])];
    return host === '0.0.0.0' || a === 10 || a === 127 || (a === 100 && b >= 64 && b < 128) || (a === 169 && b === 254) || (a === 172 && b >= 16 && b < 32) || (a === 192 && b === 168);
  }
  if (host.includes(':')) return host === '::1' || /^f[cd]|^fe[89ab]/.test(host);
  return host === 'localhost' || !host.includes('.') || /\.(localhost|local|lan|home\.arpa|internal)$/.test(host);
}
// Ollama "cloud" models (gpt-oss:120b-cloud, ...) run on ollama.com, so Local only refuses them (CLOUD_MODEL in the engine)
const isCloudModel = m => /[-:]cloud$/i.test(String(m || '').trim());
const brainBlocked = b => cfg.local_only && (b === 'claude'
  || (b === 'api' && (!onOwnNetwork(cfg.api_base_url) || isCloudModel(cfg.api_model)))
  || (b === 'local' && (!onOwnNetwork(cfg.ollama_host) || isCloudModel(cfg.local_model))));
// a brain Local only allows that is also set up
const usable = b => !brainBlocked(b) && (b === 'local' ? cfg.local_enabled : b === 'api' ? !!(cfg.api_base_url && cfg.api_model) : true);
// OpenAI-compatible endpoints: cloud APIs, or a model server on your own hardware (DGX Spark, GPU box)
const PROVIDERS = [
  ['OpenAI', 'https://api.openai.com/v1'], ['Google Gemini', 'https://generativelanguage.googleapis.com/v1beta/openai'],
  ['OpenRouter', 'https://openrouter.ai/api/v1'], ['Groq', 'https://api.groq.com/openai/v1'],
  ['Mistral', 'https://api.mistral.ai/v1'], ['DeepSeek', 'https://api.deepseek.com/v1'], ['xAI', 'https://api.x.ai/v1'],
  ['Together AI', 'https://api.together.xyz/v1'],
  // no base URL: the user types their server's address (the third value is only the box's example text)
  ['Own server: vLLM / NVIDIA NIM / SGLang (DGX Spark, GPU box)', '', 'http://YOUR-SERVER:8000/v1'],
  ['LM Studio', 'http://localhost:1234/v1'], ['llama.cpp server', 'http://localhost:8080/v1'],
  ['Ollama (OpenAI mode)', 'http://localhost:11434/v1'], ['Other OpenAI-compatible endpoint', ''],
];
// Brains: the default answers; the ticked backups are asked in BRAIN_ORDER when it can't (fallback_order in the engine)
const BRAIN_ORDER = ['claude', 'local', 'api'];
const BRAIN_NAMES = { claude: 'Claude', local: 'Local model (Ollama)', api: 'API or model server' };
const BRAIN_BLURBS = {
  claude: "Anthropic's Claude through Claude Code: the most capable, and it can see the screen.",
  local: 'A model running in Ollama: private, and it works offline.',
  api: 'Any OpenAI-compatible endpoint: cloud providers, or models you host yourself (LM Studio, llama.cpp, vLLM, NVIDIA NIM, SGLang).',
};
const tests = {}; // the Test buttons' last verdicts, kept across re-renders
const openCards = new Set(); // backup brains whose settings are unfolded, kept across re-renders
// Settings > Permissions: the tools people most often want to limit. "auto" keeps the tool's own checks (rules.py in the engine).
const PERMISSIONS = [
  ['run_command', 'Run commands'], ['write_file', 'Write files'], ['delete_path', 'Delete files'], ['move_path', 'Move and rename files'],
  ['kill_process', 'Close programs'], ['apps_update', 'Update apps'], ['startup_apps', 'Change startup apps'], ['mail', 'Email'],
  ['camera', 'Webcam'], ['screenshot', 'Screenshots'], ['send_to_phone', 'Send files to the phone'], ['other_pc', 'Other linked PCs'],
  ['type_text', 'Type into apps'], ['mouse_click', 'Click with the mouse'], ['web_fetch', 'Read web pages'], ['lan_scan', 'Scan the network'],
];
const RULE_NAMES = { auto: 'As usual', ask: 'Ask every time', never: 'Never' };
const permissionsCard = () => {
  const rules = cfg.tool_rules || {};
  const changed = PERMISSIONS.filter(([t]) => rules[t] === 'ask' || rules[t] === 'never').length;
  return `<div class="card"><b>Permissions</b> <span class="small muted">${changed ? `${changed} changed` : 'optional'}</span>
    <p class="small muted" style="margin:4px 0 10px">What Jarvis may do, for every brain and from the phone. “As usual” keeps the normal checks: anything risky already asks first. “Never” is refused by the tool itself. A command can do almost anything, so for the most control set Run commands to “Ask every time”.</p>
    <details class="fold"${changed ? ' open' : ''}><summary>Choose per tool</summary>
      <div class="grid2">${PERMISSIONS.map(([t, label]) => `<label class="field">${esc(label)}<select data-rule="${t}">${
        Object.entries(RULE_NAMES).map(([v, l]) => opt(v, l, (rules[t] || 'auto') === v)).join('')}</select></label>`).join('')}</div>
      <label class="field" style="margin-top:10px">Always ask before commands that contain
        <input id="shellAsk" maxlength="600" value="${esc((cfg.shell_ask || []).join(', '))}" placeholder="e.g. git push, npm publish, docker"></label>
      <p class="small muted" style="margin:6px 0 0">Separate with commas. Say “undo that” to put back the last file Jarvis changed.</p>
    </details></div>`;
};
// the one line a folded backup shows: which model it would use
const brainSummary = b => b === 'claude' ? `Claude · ${cfg.claude_model || 'default model'}`
  : b === 'local' ? `Ollama · ${cfg.local_model || 'no model set'}`
  : cfg.api_model ? `${cfg.api_model}${cfg.api_base_url ? ` · ${(() => { try { return new URL(cfg.api_base_url).host; } catch { return cfg.api_base_url; } })()}` : ''}` : 'Not set up yet';
// backups start folded; one that still needs settings (an API without address or model) stays open
const unfolded = b => b === cfg.brain || openCards.has(b) || (b === 'api' && !(cfg.api_base_url && cfg.api_model));
let apiModels = []; // models the API server listed (Load, or a server found running on this computer)
const inChain = b => cfg.brain === b || cfg.backups.includes(b);
// the local model is used when it is the default or a backup: Ollama's install, the download and the GPU estimate follow
const syncLocal = () => { cfg.local_enabled = inChain('local'); };
const setBackup = (b, on) => { cfg.backups = BRAIN_ORDER.filter(x => (x === b ? on : cfg.backups.includes(x))); syncLocal(); };
// configs from before backups existed: what was set up then (a Claude not installed was skipped anyway)
const initialBackups = () => BRAIN_ORDER.filter(b => (b === 'claude' ? hw.claude_cli : b === 'local' ? cfg.local_enabled : !!(cfg.api_base_url && cfg.api_model)));
const opts = { desktopShortcut: false, startAtLogin: false };
const mcpOpts = { desktop: true, code: true };
// Windows: the Setup.exe makes the shortcut; a source install has none. Linux: an app-menu entry (the .deb has its own).
const showShortcut = () => (PLATFORM === 'win32' && !info.packaged) || PLATFORM === 'linux';
// The neural voice (coqui-tts) has no Linux arm64 build that installs without a compiler
const noXtts = () => hw.platform === 'linux' && /arm64|aarch64/.test(hw.arch);

// ---------- helpers ----------
function presetKeys() {
  return Object.keys(hw.presets); // the engine sends only the presets that fit this computer (preset_names), in order
}
function applyPreset(name) {
  const { label, ...values } = hw.presets[name];
  const gpu = cfg.gpu_index;
  Object.assign(cfg, values, { preset: name });
  if (values.gpu_index !== null && hw.gpus.length) cfg.gpu_index = hw.gpus.some(g => g.index === gpu) ? gpu : hw.gpus[0].index;
  if (noXtts()) cfg.tts_engine = 'system';
  fixVoice();
}
function fixVoice() {
  const voices = cfg.tts_engine === 'xtts' ? hw.xtts_voices : hw.system_voices;
  if (!voices.some(v => v.toLowerCase().includes(String(cfg.voice).toLowerCase())) && voices.length) cfg.voice = voices[0];
}
function vram() {
  const gpu = hw.gpus.find(g => g.index === cfg.gpu_index);
  if (!gpu) return null;
  const parts = [];
  if (cfg.stt_device === 'cuda') parts.push(['speech recognition', hw.estimate.stt_gb[cfg.stt_model] || 1]);
  if (cfg.tts_engine === 'xtts' && cfg.tts_device === 'cuda') parts.push(['neural voice', hw.estimate.xtts_gb]);
  if (cfg.local_enabled && cfg.local_gpu_layers !== 0 && isLocalHost(cfg.ollama_host)) parts.push(['local model', localGb()]);
  const used = parts.reduce((s, [, gb]) => s + gb, 0);
  return { used, total: gpu.vram_mb / 1024, parts };
}
function renderMeter() {
  const box = $('meterBox');
  if (!box) return;
  const v = vram();
  if (!v) { box.innerHTML = '<span class="small muted">Everything runs on the processor. Slower, but needs no graphics card.</span>'; return; }
  const pct = Math.min(100, v.used / v.total * 100);
  const over = v.used > v.total * hw.estimate.fit;
  box.innerHTML = `<span class="small muted">Estimated video memory use</span>
    <div class="meter"><i style="width:${pct}%;background:${over ? 'var(--amber)' : 'var(--green)'}"></i></div>
    <span class="small ${over ? 'warn' : 'muted'}">${v.used.toFixed(1)} of ${v.total.toFixed(0)} GB: ${v.parts.map(([n, gb]) => `${n} ${gb.toFixed(1)}`).join(', ') || 'nothing on the GPU'}.
    ${over ? 'More than fits on the card: part of the local model will run on the processor, so local answers get slower.' : ''}</span>
    ${over ? `<div class="actions">${meterFixes(v).map(([id, label]) => `<button type="button" data-fix="${id}">${label}</button>`).join('')}</div>` : ''}`;
  box.onclick = e => {
    const fix = METER_FIXES[e.target.closest('[data-fix]')?.dataset.fix];
    if (!fix) return;
    fix.apply();
    cfg.preset = 'custom';
    fixVoice();
    render();
  };
}
// One-click ways out of an over-budget card, for whatever is on the GPU now
const LOCAL_MODELS = ['qwen2.5:1.5b', 'qwen2.5:3b', 'qwen2.5:7b', 'qwen2.5:14b', 'qwen2.5:32b'];
const METER_FIXES = {
  voice: { label: 'Use the system voice', apply: () => { cfg.tts_engine = 'system'; } },
  smaller: { label: 'Smaller local model', apply: () => { cfg.local_model = LOCAL_MODELS[LOCAL_MODELS.indexOf(cfg.local_model) - 1]; } },
  cpu: { label: 'Local model on the processor', apply: () => { cfg.local_gpu_layers = 0; } },
};
const meterFixes = v => Object.entries(METER_FIXES).filter(([id]) => ({
  voice: v.parts.some(([n]) => n === 'neural voice'),
  smaller: v.parts.some(([n]) => n === 'local model') && LOCAL_MODELS.indexOf(cfg.local_model) > 0,
  cpu: v.parts.some(([n]) => n === 'local model'),
})[id]).map(([id, f]) => [id, f.label]);
function notice(text) {
  $('notice').textContent = text;
  $('notice').style.display = text ? 'block' : 'none';
}
// Install output goes into the task's log box (kept in the task, so a re-render doesn't lose it)
function appendLog(task, text) {
  task.log = (task.log + text).slice(-20000);
  const el = $(task.logId);
  if (el) { el.hidden = false; el.textContent = task.log; el.scrollTop = el.scrollHeight; }
}
async function runInstall(what, task) {
  task.log = '';
  window.jarvis.onInstallOutput(t => appendLog(task, t));
  return window.jarvis.invoke('install', what);
}
const detect = async () => { hw = await window.jarvis.invoke('detect'); return hw && !hw.error; };

// ---------- first page: system parts and Python packages, installed automatically ----------
const PRE = { running: false, current: '', error: '', log: '', logId: 'preLog', started: false };
const preLabel = id => id === 'python' ? 'Python packages (1 to 3 GB: this can take 10 to 30 minutes)'
  : (hw.needs.find(n => n.id === id) || {}).text || id;
const prereqs = () => [...hw.needs.filter(n => n.auto).map(n => n.id), ...(hw.python_missing.length || info.stale ? ['python'] : [])];

async function getReady() {
  if (PRE.running) return;
  Object.assign(PRE, { running: true, started: true, error: '', log: '' });
  render();
  if (!(await detect())) { Object.assign(PRE, { running: false, error: hw?.error || 'The hardware check failed.' }); render(); return; }
  for (const what of prereqs()) {
    PRE.current = what;
    render();
    const code = await runInstall(what, PRE);
    if (code !== 0) {
      Object.assign(PRE, { running: false, error: `Installing ${preLabel(what)} failed (exit code ${code}). The details are in the box below.` });
      render();
      return;
    }
  }
  info = await window.jarvis.invoke('get-setup');
  const ok = await detect();
  const left = ok ? prereqs() : [];
  PRE.running = false;
  if (!ok) PRE.error = hw?.error || 'The hardware check failed.';
  else if (left.length) PRE.error = `Installed, but still missing: ${left.map(preLabel).join(', ')}. Restart the computer and press Try again.`;
  render();
}
function prereqCard() {
  if (!PRE.running && !PRE.error && !prereqs().length) {
    return PRE.started ? '<p class="small ok">Everything Jarvis needs on this computer is installed.</p>' : '';
  }
  const title = PRE.running ? `Installing ${preLabel(PRE.current)}…` : PRE.error ? 'Something could not be installed' : 'Getting this computer ready…';
  return `<div class="card"><b>${esc(title)}</b>
    ${PRE.running ? '<div class="progress busy"><i></i></div>' : ''}
    ${PRE.error ? `<p class="small err">${esc(PRE.error)}</p><button type="button" id="preRetry">Try again</button>` : ''}
    <pre class="log" id="preLog"${PRE.log ? '' : ' hidden'}>${esc(PRE.log)}</pre></div>`;
}

// ---------- last page: one automatic sequence ----------
let seq = null; // { tasks, running, started, claudeInstalled, signIn }
const STATUS = { waiting: ['muted', 'Waiting'], running: ['muted', 'Working…'], done: ['ok', 'Done'], failed: ['err', 'Failed'], skipped: ['muted', 'Skipped'] };
const showDesktopMcp = () => hw.claude_desktop.length > 0;
const showCodeMcp = () => hw.claude_cli || seq.tasks.some(t => t.id === 'claude');
function planTasks() {
  const tasks = [];
  if (cfg.local_enabled && isLocalHost(cfg.ollama_host) && !hw.ollama.installed) tasks.push({ id: 'ollama', label: 'Ollama (runs the local model)' });
  if (inChain('claude') && !cfg.local_only && !hw.claude_cli) tasks.push({ id: 'claude', label: 'Claude Code (lets Jarvis use Claude)' });
  tasks.push({ id: 'models', label: 'Speech recognition, voice and local model' });
  if (!cfg.local_only && (hw.claude_desktop.length || hw.claude_cli || tasks.some(t => t.id === 'claude'))) tasks.push({ id: 'mcp', label: 'Let Claude control this computer (pc-control)' });
  return tasks.map(t => ({ ...t, status: 'waiting', error: '', log: '', logId: `log_${t.id}`, progress: {} }));
}
const RUNNERS = {
  ollama: async task => {
    const code = await runInstall('ollama', task);
    if (code !== 0) return `The Ollama installer failed (exit code ${code}). The details are below.`;
    if (!(await detect())) return hw?.error || 'The hardware check failed.';
    return hw.ollama.installed ? '' : 'The installer finished, but Jarvis cannot find Ollama yet. Restart the computer and press Try again.';
  },
  claude: async task => {
    const code = await runInstall('claude', task);
    if (code !== 0) return `The Claude Code installer failed (exit code ${code}). The details are below.`;
    if (!(await detect())) return hw?.error || 'The hardware check failed.';
    if (!hw.claude_cli) return 'The installer finished, but Jarvis cannot find the claude command yet. Restart Jarvis and press Try again.';
    seq.claudeInstalled = true;
    return '';
  },
  models: task => new Promise(resolve => {
    let finished = false;
    task.progress = {};
    window.jarvis.prepare(ev => {
      if (ev.type === 'progress') {
        task.progress[ev.step] = ev;
        const bar = $(`p_${ev.step}`);
        if (!bar) return;
        bar.className = ev.pct == null ? 'progress busy' : 'progress';
        bar.firstElementChild.style.width = `${ev.pct ?? 0}%`;
        $(`t_${ev.step}`).textContent = ev.text;
      } else if (ev.type === 'done') {
        finished = true;
        resolve(ev.ok ? '' : ev.error || 'Setup failed.');
      } else if (ev.type === 'exit' && !finished) {
        resolve(`Setup stopped unexpectedly (code ${ev.code}). The engine log is ${info.log}`);
      }
    });
  }),
  mcp: async task => {
    const desktopFiles = mcpOpts.desktop && showDesktopMcp() ? hw.claude_desktop : [];
    const code = mcpOpts.code && hw.claude_cli; // not when the Claude Code step was skipped
    if (!desktopFiles.length && !code) { task.skip = true; return ''; }
    task.results = await window.jarvis.invoke('register-mcp', { desktopFiles, code });
    const bad = task.results.filter(r => !r.ok);
    return bad.length ? bad.map(r => r.text).join(' ') : '';
  },
};
async function runTasks(from = 0) {
  if (!(await save())) return;
  Object.assign(seq, { running: true, started: true });
  for (let i = from; i < seq.tasks.length; i++) {
    const task = seq.tasks[i];
    if (task.status === 'done' || task.status === 'skipped') continue;
    Object.assign(task, { status: 'running', error: '', skip: false });
    render();
    let error;
    try { error = await RUNNERS[task.id](task); } catch (err) { error = err.message; }
    task.status = error ? 'failed' : task.skip ? 'skipped' : 'done';
    task.error = error;
    if (error) { seq.running = false; render(); return; }
  }
  seq.running = false;
  prepared = true;
  render();
}
function taskHtml(task, i) {
  const [cls, text] = STATUS[task.status];
  const row = (k, label) => {
    const p = task.progress[k];
    return `<div><div class="row"><span>${label}</span><span class="small muted" id="t_${k}">${esc(p ? p.text : 'Waiting')}</span></div>
      <div class="progress${task.status === 'running' && (!p || p.pct == null) ? ' busy' : ''}" id="p_${k}"><i style="width:${p?.pct ?? 0}%"></i></div></div>`;
  };
  let body = '';
  if (task.id === 'models') {
    body = row('stt', `Speech recognition (${esc(cfg.stt_model)})`) +
      row('tts', cfg.tts_engine === 'xtts' ? 'Neural voice (XTTS-v2)' : SYS_VOICE) +
      row('local', cfg.local_enabled ? `Local model (${esc(cfg.local_model)}${isLocalHost(cfg.ollama_host) ? '' : ' on ' + esc(cfg.ollama_host)})` : 'Local model (turned off)');
  }
  if (task.id === 'mcp') {
    const lock = seq.running || task.status === 'done' ? ' disabled' : '';
    body = (showDesktopMcp() ? `<label class="check"><input type="checkbox" id="mcpDesktop"${mcpOpts.desktop ? ' checked' : ''}${lock}> Add pc-control to Claude Desktop</label>` : '') +
      (showCodeMcp() ? `<label class="check"><input type="checkbox" id="mcpCode"${mcpOpts.code ? ' checked' : ''}${lock}> Add pc-control to Claude Code</label>` : '') +
      (task.results ? `<ul class="results">${task.results.map(r => `<li class="${r.ok ? 'ok' : 'err'}">${esc(r.text)}</li>`).join('')}</ul>` : '');
  }
  return `<div class="stepitem">
    <div class="row"><b>${esc(task.label)}</b><span class="small ${cls}">${text}</span></div>
    ${body}
    ${task.error ? `<p class="small err">${esc(task.error)}</p>
      <div class="actions"><button type="button" data-retry="${i}">Try again</button><button type="button" class="ghost" data-skip="${i}">Skip</button></div>` : ''}
    <pre class="log" id="${task.logId}"${task.log ? '' : ' hidden'}>${esc(task.log)}</pre></div>`;
}
function signInCard() {
  if (!inChain('claude') || cfg.local_only || cfg.claude_auth !== 'subscription' || !hw.claude_cli) return '';
  if (!seq.claudeInstalled && info.claudeSignedIn) return '';
  return `<div class="card"><b>Sign in to Claude</b>
    <p class="small muted">Claude Code needs a one-time sign-in with your Claude account. A terminal window opens; follow the steps there, then come back.</p>
    <button type="button" id="signIn">Sign in to Claude</button> <span class="small" id="signInMsg">${esc(seq.signIn || '')}</span></div>`;
}

// ---------- pages ----------
const keyBox = (name, label, placeholder) => `<label class="field">${label}
  <span style="display:flex;gap:8px"><input type="password" id="key_${name}" style="flex:1" autocomplete="off"
    placeholder="${hasKeys[name] && newKeys[name] !== '' ? 'A key is saved. Type to replace it.' : placeholder}">
  ${hasKeys[name] && newKeys[name] !== '' ? `<button type="button" class="danger" data-forget="${name}">Remove</button>` : ''}</span></label>`;
function bindKeys(names) {
  for (const name of names) if ($(`key_${name}`)) $(`key_${name}`).oninput = e => { newKeys[name] = e.target.value.trim() || undefined; };
  for (const b of document.querySelectorAll('[data-forget]')) b.onclick = () => { newKeys[b.dataset.forget] = ''; render(); };
}
const pages = [
  () => {
    const m = hw.python_missing;
    const gpus = hw.gpus.length ? hw.gpus.map(g => `${esc(g.name)} (${(g.vram_mb / 1024).toFixed(0)} GB, ${(g.free_mb / 1024).toFixed(1)} GB free)`).join('<br>')
      : PLATFORM === 'darwin' ? 'Apple graphics (the local model uses it)' : '<span class="warn">No NVIDIA graphics card found: Jarvis will run on the processor</span>';
    const ol = hw.ollama;
    return `<h1>Welcome to Jarvis</h1>
      <p class="lead">Jarvis listens for its name, controls this computer and answers out loud. Here is what this computer has; the next steps pick settings that fit it.</p>
      <div class="card"><dl class="hw">
        <dt>Graphics</dt><dd>${gpus}</dd>
        <dt>Memory</dt><dd>${hw.ram_gb} GB RAM, ${hw.cpu_cores} CPU threads</dd>
        <dt>Microphones</dt><dd>${hw.mics.length ? `${hw.mics.length} found` : '<span class="err">None found</span>'}</dd>
        <dt>Claude</dt><dd>${hw.claude_cli ? '<span class="ok">Claude Code found</span>' : '<span class="muted">Claude Code not installed yet: setup installs it if you choose Claude</span>'}</dd>
        <dt>Local models</dt><dd>${ol.installed ? (ol.running ? `<span class="ok">Ollama running</span> ${ol.models.length ? '· ' + esc(ol.models.join(', ')) : ''}` : '<span class="warn">Ollama installed but not running</span>') : '<span class="muted">Ollama not installed yet: setup installs it if you use the local model</span>'}</dd>
        <dt>System</dt><dd>${hw.needs.length ? hw.needs.map(n => `<span class="warn">Missing: ${esc(n.text)}</span>`).join('<br>') : '<span class="ok">Everything needed is installed</span>'}</dd>
        <dt>Python</dt><dd>${m.length ? `<span class="warn">Missing: ${esc(m.join(', '))}</span>` : info.stale ? '<span class="warn">Updates needed for this version</span>' : '<span class="ok">All packages installed</span>'}</dd>
      </dl></div>
      ${prereqCard()}
      <p class="muted">Recommended for this computer: <b>${esc(hw.presets[hw.recommended].label)}</b></p>`;
  },
  () => `<h1>Performance</h1>
      <p class="lead">Pick a preset. Fine-tune it under Advanced, or change it any time from Settings.</p>
      ${presetKeys().map(k => `<button type="button" class="preset${cfg.preset === k ? ' on' : ''}" data-preset="${k}">
        <b>${esc(hw.presets[k].label)}</b>${k === hw.recommended ? '<span class="badge">Recommended</span>' : ''}<small>${esc(PRESET_TEXT[k] || '')}</small></button>`).join('')}
      <div class="card">
        <label class="field">Graphics card to use
          <select id="gpu">${hw.gpus.map(g => opt(g.index, `${g.name} (${(g.vram_mb / 1024).toFixed(0)} GB)`, cfg.gpu_index === g.index)).join('')}${opt('', 'None: run everything on the processor', cfg.gpu_index == null)}</select>
        </label>
        <div id="meterBox" style="margin-top:12px"></div>
      </div>
      <details${cfg.preset === 'custom' ? ' open' : ''}><summary>Advanced: models, devices and memory</summary>
        <div class="card grid2">
          <label class="field">Speech recognition model<select data-k="stt_model">${[['tiny', 'Tiny (fastest)'], ['base', 'Base'], ['small', 'Small (good)'], ['medium', 'Medium (accurate)'], ['large-v3', 'Large v3 (best, heavy)']].map(([v, l]) => opt(v, l, cfg.stt_model === v)).join('')}</select></label>
          <label class="field">Speech recognition runs on<select data-k="stt_device">${opt('cuda', 'Graphics card', cfg.stt_device === 'cuda')}${opt('cpu', 'Processor', cfg.stt_device === 'cpu')}</select></label>
          <label class="field">Voice<select data-k="tts_engine">${noXtts() ? '' : opt('xtts', 'Neural voice (natural, GPU)', cfg.tts_engine === 'xtts')}${opt('system', `${SYS_VOICE} (instant, built in)`, cfg.tts_engine === 'system')}</select></label>
          <label class="field">Neural voice runs on<select data-k="tts_device">${opt('cuda', 'Graphics card', cfg.tts_device === 'cuda')}${opt('cpu', 'Processor (very slow)', cfg.tts_device === 'cpu')}</select></label>
          <label class="field">Local model (Ollama name)<input data-k="local_model" list="models" value="${esc(cfg.local_model)}">
            <datalist id="models">${[...LOCAL_MODELS, 'llama3.2:3b', 'llama3.3:70b'].map(m => `<option value="${m}">`).join('')}</datalist></label>
          <label class="field">Local model memory (context)<select data-k="local_ctx" data-num>${[[4096, '4K tokens (least memory)'], [8192, '8K tokens'], [16384, '16K tokens (big GPU / DGX Spark)'], [32768, '32K tokens (big GPU / DGX Spark)']].map(([v, l]) => opt(v, l, cfg.local_ctx === v)).join('')}</select></label>
          <label class="field">Local model on the graphics card<select data-k="local_gpu_layers" data-num>${opt('', 'Automatic (as much as fits)', cfg.local_gpu_layers == null)}${opt(0, 'No, processor only (frees video memory)', cfg.local_gpu_layers === 0)}${opt(999, 'All of it (fastest, most memory)', cfg.local_gpu_layers === 999)}</select></label>
          <label class="field">Keep local model loaded for<select data-k="local_keep_alive_min" data-num>${[[1, '1 minute (frees memory soon)'], [5, '5 minutes'], [30, '30 minutes'], [60, '1 hour (fastest replies)']].map(([v, l]) => opt(v, l, cfg.local_keep_alive_min === v)).join('')}</select></label>
        </div>
      </details>`,
  () => {
    const remote = !isLocalHost(cfg.ollama_host);
    const testRow = kind => `<div style="display:flex;gap:10px;align-items:center;margin-top:10px">
      <button type="button" data-test="${kind}">Test</button><span class="small ${tests[kind]?.cls || 'muted'}" id="test_${kind}">${esc(tests[kind]?.text || '')}</span></div>`;
    const body = {
      claude: () => `${hw.claude_cli ? '' : '<p class="small muted">Claude Code is not installed yet: setup installs it on the last step.</p>'}
        <label class="radio${cfg.claude_auth === 'subscription' ? ' on' : ''}" style="margin-top:10px"><input type="radio" name="auth" value="subscription"${cfg.claude_auth === 'subscription' ? ' checked' : ''}>
          <span><b>Claude subscription</b><small>Uses the Claude Code sign-in on this computer. Usage counts toward your plan.</small></span></label>
        <label class="radio${cfg.claude_auth === 'api_key' ? ' on' : ''}"><input type="radio" name="auth" value="api_key"${cfg.claude_auth === 'api_key' ? ' checked' : ''}>
          <span><b>Anthropic API key</b><small>Pay per request with your own key. Stored encrypted on this computer, never in the config file.</small></span></label>
        ${cfg.claude_auth === 'api_key' ? `<div style="margin:0 0 10px">${keyBox('anthropic', 'Anthropic API key', 'Key from console.anthropic.com')}</div>` : ''}
        <label class="field">Claude model<select id="claudeModel">${[['sonnet', 'Sonnet: balanced (recommended)'], ['haiku', 'Haiku: fastest and cheapest'], ['opus', 'Opus: smartest, slower']].map(([v, l]) => opt(v, l, cfg.claude_model === v)).join('')}</select></label>`,
      local: () => `<div class="grid2" style="margin-top:10px">
          <label class="field">Runs on<select id="olWhere">${opt('pc', 'This computer', !remote)}${opt('remote', 'Another machine (DGX Spark, GPU server...)', remote)}</select></label>
          <label class="field">Ollama address<input id="olHost" value="${esc(cfg.ollama_host)}" placeholder="http://spark.local:11434"${remote ? '' : ' disabled'}></label>
        </div>
        ${remote ? '<p class="small muted">On that machine, start Ollama with OLLAMA_HOST=0.0.0.0 so this computer can reach it. The model is downloaded there, and its memory settings apply there. A 128 GB DGX Spark can run 70B-class models.</p>' : ''}
        <p class="small muted" style="margin:8px 0 0">Model: <b>${esc(cfg.local_model)}</b>. Pick another under Performance, Advanced.</p>
        ${testRow('local')}`,
      api: () => `<div class="grid2" style="margin-top:10px">
          <label class="field">Provider<select id="provider">${opt('', 'Choose…', !cfg.api_provider)}${PROVIDERS.map(([n]) => opt(n, n, cfg.api_provider === n)).join('')}</select></label>
          <label class="field">Base URL<input id="apiBase" value="${esc(cfg.api_base_url)}" placeholder="${esc(PROVIDERS.find(([n]) => n === cfg.api_provider)?.[2] || 'https://.../v1')}"></label>
          <label class="field">Model
            <span style="display:flex;gap:8px"><input id="apiModel" list="apiModels" style="flex:1" value="${esc(cfg.api_model)}" placeholder="model id"><button type="button" id="loadModels">Load</button></span>
            <datalist id="apiModels">${apiModels.map(m => `<option value="${esc(m)}">`).join('')}</datalist><span class="small" id="modelMsg"></span></label>
          ${keyBox('api', 'API key (blank for most own servers)', 'Provider API key')}
        </div>
        ${testRow('api')}`,
    };
    // model servers already running here (LM Studio, llama.cpp, vLLM): one click fills in the API settings
    const found = hw.servers?.length ? `<p class="small" style="margin:8px 0 0">Running on this computer:
      ${hw.servers.map((s, i) => `<button type="button" data-server="${i}" style="margin:4px 6px 0 0">${esc(s.name)} · ${s.models.length} model${s.models.length === 1 ? '' : 's'}</button>`).join('')}</p>` : '';
    const card = b => `<div class="card">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px"><b>${BRAIN_NAMES[b]}</b>
        ${cfg.brain === b ? '<span class="badge">Default</span>'
          : `<label class="check" style="margin:0"><input type="checkbox" data-backup="${b}"${cfg.backups.includes(b) ? ' checked' : ''}${brainBlocked(b) ? ' disabled' : ''}> Backup</label>`}</div>
      <p class="small muted" style="margin:4px 0 0">${BRAIN_BLURBS[b]}</p>
      ${b === 'api' ? found : ''}
      ${!inChain(b) ? '' : b === cfg.brain ? body[b]() : `<details class="fold" data-fold="${b}"${unfolded(b) ? ' open' : ''}>
        <summary>Settings · ${esc(brainSummary(b))}</summary>${body[b]()}</details>`}</div>`;
    const shown = [cfg.brain, ...BRAIN_ORDER.filter(b => b !== cfg.brain)].filter(b => !(cfg.local_only && b === 'claude'));
    return `<h1>Brain</h1>
      <p class="lead">Who answers your requests. If the default can't, Jarvis asks the backups you tick, in the order shown.</p>
      <label class="radio${cfg.local_only ? ' on' : ''}" style="margin-bottom:18px"><input type="checkbox" id="localOnly"${cfg.local_only ? ' checked' : ''}>
        <span><b>Local only</b><small>Jarvis never uses Claude or a cloud API, not even as a backup. Only the local model and model servers on this computer or your own network answer. Setup still downloads the models once.</small></span></label>
      ${PLATFORM === 'win32' && !cfg.local_only ? `<label class="radio${cfg.screen_context_cloud ? ' on' : ''}" style="margin-bottom:18px"><input type="checkbox" id="screenCloud"${cfg.screen_context_cloud ? ' checked' : ''}>
        <span><b>Tell Claude and cloud models what's on screen</b><small>Sends the active window's title, the text you have selected and the titles of other open windows with every request, so “fix this” just works. Never password fields, password managers or private browsing. Models on your own network always get it.</small></span></label>` : ''}
      <h3>Default</h3>
      <div class="seg" id="brainSeg" style="margin-bottom:${cfg.local_only ? 8 : 18}px">
        ${[['claude', 'Claude'], ['local', 'Local model'], ['api', 'API / server']].map(([v, l]) => `<button type="button" data-b="${v}" class="${cfg.brain === v ? 'on' : ''}"${brainBlocked(v) ? ' disabled' : ''}>${l}</button>`).join('')}
      </div>
      ${cfg.local_only ? `<p class="small muted" style="margin:0 0 ${usable('local') || usable('api') ? 18 : 6}px">${[
        'Claude is off.',
        cfg.api_base_url && !onOwnNetwork(cfg.api_base_url) ? 'The API address below is on the internet, so it is not used.' : '',
        cfg.api_base_url && isCloudModel(cfg.api_model) ? 'The API model is an Ollama cloud model, so it is not used.' : '',
        cfg.local_enabled && !onOwnNetwork(cfg.ollama_host) ? 'The Ollama address is not on your own network, so the local model is not used.' : '',
        cfg.local_enabled && isCloudModel(cfg.local_model) ? 'The local model is an Ollama cloud model (it runs on ollama.com), so it is not used.' : '',
      ].filter(Boolean).join(' ')}</p>
      ${usable('local') || usable('api') ? '' : '<p class="small err" style="margin:0 0 18px">Nothing can answer yet: tick the local model as a backup, or set an API server on your own network.</p>'}` : ''}
      ${shown.map(card).join('')}
      ${inChain('local') || inChain('api') ? `<div class="card"><b>Web search</b> <span class="small muted">optional</span>
        <p class="small muted" style="margin:4px 0 10px">Lets the local model and API servers search the web (Claude has its own). Free key at brave.com/search/api; searches go to Brave.</p>
        ${keyBox('search', 'Brave Search API key', 'Blank: no web search')}</div>` : ''}`;
  },
  () => {
    const voices = cfg.tts_engine === 'xtts' ? hw.xtts_voices : hw.system_voices;
    return `<h1>Voice and phone</h1>
      <p class="lead">Wake word: “<span id="wakeWord">${esc(cfg.name || 'Jarvis')}</span>”. ${PLATFORM === 'darwin' ? 'Control+Option+V' : 'Ctrl+Alt+V'} also talks or interrupts.</p>
      <div class="card" style="display:flex;flex-direction:column;gap:12px">
        <label class="field">Assistant's name (say it to wake it)<input id="assistantName" maxlength="30" value="${esc(cfg.name || 'Jarvis')}" placeholder="Jarvis"></label>
        <label class="field">Microphone<select id="mic">${hw.mics.map(m => opt(m, m, m === cfg.mic)).join('')}</select></label>
        <label class="field">${cfg.tts_engine === 'xtts' ? 'Neural voice' : SYS_VOICE}<select id="voice">${voices.map(v => opt(v, v, v.toLowerCase().includes(String(cfg.voice).toLowerCase()))).join('')}</select></label>
        <label class="field">It calls you<input id="addressAs" maxlength="40" value="${esc(cfg.address_as ?? 'sir')}" placeholder="Blank: no name. Or sir, madam, boss, your name"></label>
        <label class="field">Keep listening after a reply without the wake word: <b id="fuVal">${cfg.follow_up_seconds} s</b>
          <input type="range" id="followUp" min="0" max="60" step="1" value="${cfg.follow_up_seconds}"></label>
        <p class="small muted" style="margin:-6px 0 0">Say “listen longer” to get a full minute, until it goes quiet again.</p>
        <label class="radio${cfg.read_mood !== false ? ' on' : ''}"><input type="checkbox" id="readMood"${cfg.read_mood !== false ? ' checked' : ''}>
          <span><b>Fit replies to how I sound</b><small>Jarvis learns your normal voice and notices when you sound rushed, tense or worried, then answers to suit. It stays on this computer; brains only get the reply style, never how you sound.</small></span></label>
        <label class="radio${cfg.ask_focus !== false ? ' on' : ''}"><input type="checkbox" id="askFocus"${cfg.ask_focus !== false ? ' checked' : ''}>
          <span><b>Ask where to work when Jarvis starts</b><small>One app or everything, once a day. You can always say “only focus on VS Code” and “stop focusing”, or pick the app in Jarvis's window.</small></span></label>
      </div>
      ${permissionsCard()}
      <div class="card"><b>Phone (Telegram)</b> <span class="small muted">optional</span>
        <p class="small muted" style="margin:4px 0 10px">Text or send voice notes to Jarvis from anywhere. In Telegram, message @BotFather, send /newbot, and put the key it gives you here. Jarvis then shows a code; send it to your new bot. Only your account is obeyed. Messages and screenshots pass through Telegram's servers.</p>
        ${cfg.local_only ? `<label class="radio${cfg.phone_with_local_only ? ' on' : ''}" style="margin-bottom:10px"><input type="checkbox" id="phoneLocal"${cfg.phone_with_local_only ? ' checked' : ''}>
          <span><b>Use the phone with Local only</b><small>The model, speech recognition and tools stay on your hardware. Only the chat goes through Telegram: your messages, voice notes, files and screenshots, which are not end-to-end encrypted. Off: no phone while Local only is on.</small></span></label>` : ''}
        ${keyBox('telegram', 'Bot key from @BotFather', 'Blank: no phone')}
        <p class="small err" id="phoneKeyMsg" role="status" style="margin:8px 0 0"></p>
        <p class="small muted" style="margin:8px 0 10px">Remove the key to disconnect your phone.</p>
        <label class="radio${cfg.standby !== false ? ' on' : ''}"><input type="checkbox" id="standby"${cfg.standby !== false ? ' checked' : ''}>
          <span><b>Answer me when Jarvis is off</b><small>A small helper stays on after Jarvis closes and starts when you log in. It tells you on Telegram that Jarvis is off, and starts it when you ask. The PC must be on, awake and logged in.</small></span></label></div>
      <div class="card" style="display:flex;flex-direction:column;gap:10px"><div><b>Calendar and email</b> <span class="small muted">optional</span></div>
        <p class="small muted" style="margin:0">For “what's on tomorrow?”, “any new email?” and your daily summary. Kept encrypted on this computer. What Jarvis reads is given to the model that answers you${cfg.local_only ? '' : ', so to Claude or your API if you use those'}. For a work account, check your company's rules first.</p>
        ${keyBox('calendar', 'Calendar: secret address in iCal format', 'https://…  Blank: no calendar')}
        <p class="small muted" style="margin:-4px 0 0">Google Calendar on the web: Settings, your calendar, Integrate calendar. Jarvis can read it, not change it.</p>
        <label class="field">Email address<input id="mailAddress" type="email" autocomplete="off" maxlength="120" value="${esc(cfg.mail_address || '')}" placeholder="Blank: no email"></label>
        ${keyBox('mail', 'App password (not your normal password)', 'Blank: no email')}
        <p class="small muted" style="margin:-4px 0 0">Gmail: turn on 2-Step Verification, then make one at myaccount.google.com/apppasswords. Jarvis asks before it sends anything.</p></div>`;
  },
  () => {
    if (!seq || !seq.started) seq = { tasks: planTasks(), running: false, started: false };
    const label = seq.running ? 'Working…' : !seq.started ? 'Download and set up' : prepared ? 'Check again' : 'Start again';
    const failed = seq.tasks.some(t => t.status === 'failed'); // its Try again / Skip buttons are the way on
    return `<h1>Install</h1>
      <p class="lead">Jarvis now downloads and sets up what your choices need. Models can be a few gigabytes, so this may take a while.</p>
      <div class="card steplist">
        ${seq.tasks.map(taskHtml).join('')}
        <div>${failed ? '' : `<button type="button" class="primary" id="runBtn"${seq.running ? ' disabled' : ''}>${label}</button>`}
        <span class="small ${prepared && !seq.running ? 'ok' : 'muted'}" style="margin-left:8px">${prepared && !seq.running ? 'All set. Press Finish to start Jarvis.' : ''}</span></div>
      </div>
      ${signInCard()}
      <div class="card">
        ${showShortcut() ? `<label class="check"><input type="checkbox" id="desk"${opts.desktopShortcut ? ' checked' : ''}> ${PLATFORM === 'linux' ? 'Add Jarvis to the app menu' : 'Create a desktop shortcut'}</label>` : ''}
        <label class="check"><input type="checkbox" id="login"${opts.startAtLogin ? ' checked' : ''}> Start Jarvis when I log in (it waits in the ${PLATFORM === 'darwin' ? 'menu bar' : 'tray'})</label>
      </div>`;
  },
];

// ---------- page behaviour ----------
const binders = [
  () => {
    if ($('preRetry')) $('preRetry').onclick = getReady;
  },
  () => {
    for (const b of document.querySelectorAll('.preset')) b.onclick = () => { applyPreset(b.dataset.preset); render(); };
    $('gpu').onchange = e => {
      if (e.target.value === '') Object.assign(cfg, { gpu_index: null, stt_device: 'cpu', tts_device: 'cpu', tts_engine: 'system', local_gpu_layers: 0, preset: 'custom' });
      else Object.assign(cfg, { gpu_index: Number(e.target.value), preset: cfg.gpu_index == null ? 'custom' : cfg.preset });
      fixVoice();
      render();
    };
    for (const input of document.querySelectorAll('[data-k]')) {
      input.onchange = () => {
        const k = input.dataset.k;
        cfg[k] = input.hasAttribute('data-num') ? (input.value === '' ? null : Number(input.value)) : input.value.trim();
        cfg.preset = 'custom';
        if (k === 'tts_engine') fixVoice();
        for (const b of document.querySelectorAll('.preset')) b.classList.remove('on');
        renderMeter();
      };
    }
    renderMeter();
  },
  () => {
    $('brainSeg').onclick = e => {
      const b = e.target.closest('button');
      if (!b || b.disabled) return;
      const old = cfg.brain;
      cfg.brain = b.dataset.b;
      if (old !== cfg.brain) setBackup(old, true); // the old default stays in the chain, as a backup
      syncLocal();
      render();
    };
    for (const c of document.querySelectorAll('[data-backup]')) c.onchange = () => {
      if (c.checked) openCards.add(c.dataset.backup); // just ticked: show its settings
      setBackup(c.dataset.backup, c.checked); render();
    };
    for (const d of document.querySelectorAll('[data-fold]')) d.ontoggle = () => { if (d.open) openCards.add(d.dataset.fold); else openCards.delete(d.dataset.fold); };
    if ($('screenCloud')) $('screenCloud').onchange = e => { cfg.screen_context_cloud = e.target.checked; e.target.closest('label').classList.toggle('on', e.target.checked); };
    $('localOnly').onchange = e => {
      cfg.local_only = e.target.checked;
      if (cfg.local_only && brainBlocked(cfg.brain)) {
        // move to a brain that is allowed and set up (a LAN server stays the choice); else the local model
        cfg.brain = ['local', 'api'].find(usable) || 'local';
      }
      syncLocal();
      render();
    };
    for (const r of document.querySelectorAll('input[name=auth]')) r.onchange = () => { cfg.claude_auth = r.value; render(); };
    bindKeys(['anthropic', 'api', 'search']);
    if ($('claudeModel')) $('claudeModel').onchange = e => { cfg.claude_model = e.target.value; };
    if ($('olWhere')) $('olWhere').onchange = e => { cfg.ollama_host = e.target.value === 'pc' ? 'http://localhost:11434' : ''; delete tests.local; render(); if ($('olHost') && !$('olHost').disabled) $('olHost').focus(); };
    if ($('olHost')) $('olHost').onchange = e => { cfg.ollama_host = e.target.value.trim(); delete tests.local; if (cfg.local_only) render(); };
    if ($('provider')) {
      $('provider').onchange = e => {
        const p = PROVIDERS.find(([n]) => n === e.target.value);
        cfg.api_provider = p ? p[0] : '';
        cfg.api_base_url = p ? p[1] : '';
        if (!p) cfg.api_model = '';
        apiModels = [];
        delete tests.api;
        render();
      };
      $('apiBase').onchange = e => { cfg.api_base_url = e.target.value.trim(); delete tests.api; if (cfg.local_only) render(); };
      $('apiModel').onchange = e => { cfg.api_model = e.target.value.trim(); delete tests.api; if (cfg.local_only) render(); };
      $('loadModels').onclick = async () => {
        cfg.api_base_url = $('apiBase').value.trim();
        const msg = (cls, text) => { $('modelMsg').className = `small ${cls}`; $('modelMsg').textContent = text; };
        if (!cfg.api_base_url) return msg('err', 'Enter the base URL first.');
        if (cfg.local_only && !onOwnNetwork(cfg.api_base_url)) return msg('err', "Local only is on, so Jarvis doesn't contact this address.");
        msg('muted', 'Loading…');
        const r = await window.jarvis.invoke('list-models', { baseUrl: cfg.api_base_url, key: newKeys.api });
        if (r.error) return msg('err', `Couldn't list models: ${r.error}`);
        apiModels = r.models;
        $('apiModels').innerHTML = r.models.map(m => `<option value="${esc(m)}">`).join('');
        msg('ok', `${r.models.length} models found. Click the Model box to pick one.`);
      };
    }
    for (const b of document.querySelectorAll('[data-server]')) {
      b.onclick = () => { // a server found running on this computer fills in the API settings
        const s = hw.servers[Number(b.dataset.server)];
        const p = PROVIDERS.find(([, url]) => url === s.base_url);
        Object.assign(cfg, { api_provider: p ? p[0] : 'Other OpenAI-compatible endpoint', api_base_url: s.base_url,
          api_model: s.models.includes(cfg.api_model) ? cfg.api_model : s.models[0] || '' });
        apiModels = s.models;
        if (cfg.brain !== 'api') setBackup('api', true);
        delete tests.api;
        render();
      };
    }
    for (const b of document.querySelectorAll('[data-test]')) {
      b.onclick = async () => { // updates only its message: a re-render would empty a key box that is being typed in
        const kind = b.dataset.test;
        const show = (cls, text) => { tests[kind] = { cls, text }; const el = $(`test_${kind}`); if (el) { el.className = `small ${cls}`; el.textContent = text; } };
        if (kind === 'local' && isLocalHost(cfg.ollama_host) && !hw.ollama.installed) return show('warn', 'Ollama is not installed yet: setup installs it and downloads the model on the last step.');
        b.disabled = true;
        show('muted', 'Testing…');
        const r = await window.jarvis.invoke('test-brain', kind === 'local'
          ? { kind, url: cfg.ollama_host, model: cfg.local_model }
          : { kind, url: cfg.api_base_url, model: cfg.api_model, key: newKeys.api });
        b.disabled = false;
        show(!r.ok ? 'err' : r.tools ? 'ok' : 'warn', r.text);
      };
    }
  },
  () => {
    bindKeys(['telegram', 'calendar', 'mail']);
    for (const sel of document.querySelectorAll('[data-rule]')) sel.onchange = () => {
      const rules = { ...(cfg.tool_rules || {}) };
      if (sel.value === 'auto') delete rules[sel.dataset.rule]; else rules[sel.dataset.rule] = sel.value;
      cfg.tool_rules = rules;
    };
    if ($('shellAsk')) $('shellAsk').onchange = e => { cfg.shell_ask = e.target.value.split(',').map(w => w.trim()).filter(Boolean).slice(0, 50); };
    if ($('phoneLocal')) $('phoneLocal').onchange = e => { cfg.phone_with_local_only = e.target.checked; e.target.closest('label').classList.toggle('on', e.target.checked); };
    $('mailAddress').onchange = e => { cfg.mail_address = e.target.value.trim(); };
    const checkKey = () => { // same rule as setSecret in main.js; spaces are taken out there
      const k = (newKeys.telegram || '').replace(/[\s\u200b]/g, '');
      $('phoneKeyMsg').textContent = !k || /^\d+:[\w-]{30,}$/.test(k) ? '' : 'This is not a bot key. It looks like 1234567890:AAE… and is about 46 characters long.';
    };
    $('key_telegram').addEventListener('input', checkKey);
    checkKey();
    if ($('mic')) $('mic').onchange = e => { cfg.mic = e.target.value; };
    if ($('voice')) $('voice').onchange = e => { cfg.voice = e.target.value; };
    $('assistantName').oninput = e => {  // letters, digits, spaces, ' and - only: the engine turns it into the wake word
      cfg.name = e.target.value.replace(/[^\p{L}\p{N}' -]/gu, '').trim() || 'Jarvis';
      $('wakeWord').textContent = cfg.name;
    };
    $('addressAs').onchange = e => { cfg.address_as = e.target.value.trim(); };
    $('followUp').oninput = e => { cfg.follow_up_seconds = Number(e.target.value); $('fuVal').textContent = `${e.target.value} s`; };
    $('standby').onchange = e => { cfg.standby = e.target.checked; e.target.closest('label').classList.toggle('on', cfg.standby); };
    $('askFocus').onchange = e => { cfg.ask_focus = e.target.checked; e.target.closest('label').classList.toggle('on', cfg.ask_focus); };
    $('readMood').onchange = e => { cfg.read_mood = e.target.checked; e.target.closest('label').classList.toggle('on', cfg.read_mood); };
  },
  () => {
    if ($('runBtn')) {
      $('runBtn').onclick = () => {
        if (seq.started) seq = { tasks: planTasks(), running: false, started: false };
        runTasks(0);
      };
    }
    for (const b of document.querySelectorAll('[data-retry]')) b.onclick = () => runTasks(Number(b.dataset.retry));
    for (const b of document.querySelectorAll('[data-skip]')) {
      b.onclick = () => {
        const i = Number(b.dataset.skip);
        Object.assign(seq.tasks[i], { status: 'skipped', error: '' });
        runTasks(i + 1);
      };
    }
    if ($('mcpDesktop')) $('mcpDesktop').onchange = e => { mcpOpts.desktop = e.target.checked; };
    if ($('mcpCode')) $('mcpCode').onchange = e => { mcpOpts.code = e.target.checked; };
    if ($('signIn')) {
      $('signIn').onclick = async () => {
        const opened = await window.jarvis.invoke('claude-sign-in');
        seq.signIn = opened ? 'A terminal window opened. Sign in there, then come back here.'
          : 'No terminal app was found. Open a terminal and run: claude';
        $('signInMsg').textContent = seq.signIn;
      };
    }
    if ($('desk')) $('desk').onchange = e => { opts.desktopShortcut = e.target.checked; };
    $('login').onchange = e => { opts.startAtLogin = e.target.checked; };
  },
];

async function save() {
  const r = await window.jarvis.invoke('save-setup', { config: cfg, keys: newKeys });
  if (r !== true) { notice(`Settings not saved: ${r?.error || 'unknown error'}`); return false; }
  notice('');
  for (const [name, value] of Object.entries(newKeys)) if (value !== undefined) hasKeys[name] = !!value;
  newKeys = {};
  return true;
}

// ---------- updates ----------
function showUpdate(text, button, action) {
  $('updateText').textContent = text;
  $('updateBtn').hidden = !button;
  $('updateBtn').textContent = button || '';
  $('updateBtn').className = action === installUpdate ? 'primary small' : 'ghost small';
  $('updateBtn').onclick = action;
}
async function checkUpdate() {
  showUpdate('Checking for updates…');
  const u = await window.jarvis.invoke('check-update');
  if (u.error) showUpdate(`Could not check: ${u.error}`, 'Try again', checkUpdate);
  else if (!u.newer) showUpdate(`Version ${u.current} is the newest.`, 'Check again', checkUpdate);
  else if (u.canInstall) showUpdate(`Version ${u.version} is out. You have ${u.current}.`, 'Update and restart', installUpdate);
  else showUpdate(`Version ${u.version} is out. You have ${u.current}.`, 'Open download page', () => window.jarvis.openReleases());
}
async function installUpdate() {
  showUpdating({ percent: 0 });
  await window.jarvis.invoke('install-update'); // showUpdating gets what comes of it, also when this page was opened later
}
function showUpdating(u) {
  if (u.error) showUpdate(`Not updated: ${u.error}`, 'Try again', installUpdate);
  else showUpdate(u.percent < 100 ? `Downloading: ${u.percent}%` : 'Installing. Jarvis closes and opens again by itself.');
}
window.jarvis.on(ev => { if (ev.type === 'updating') showUpdating(ev); });

// ---------- navigation ----------
function render() {
  const last = step === STEPS.length - 1;
  const busy = PRE.running || (seq && seq.running);
  // named steps; finished ones can be clicked to go back (like Back, several steps at once)
  $('steps').innerHTML = STEPS.map((name, i) => `<button type="button" class="stp${i < step ? ' done' : i === step ? ' on' : ''}" data-go="${i}"${i < step && !busy ? '' : ' disabled'}${i === step ? ' aria-current="step"' : ''}><span></span>${esc(name)}</button>`).join('');
  $('stepName').textContent = `${step + 1} of ${STEPS.length} · ${STEPS[step]}`;
  $('back').style.visibility = step ? 'visible' : 'hidden';
  $('back').disabled = busy;
  $('next').textContent = last ? (prepared ? 'Finish' : 'Finish without downloading') : 'Next';
  $('next').className = last && !prepared ? '' : 'primary'; // skipping the download is not the main action
  $('next').disabled = busy || (step === 0 && prereqs().length > 0);
  $('page').innerHTML = pages[step]();
  binders[step]();
  if (shownStep !== step) $('setup').scrollTop = 0; // a re-render of the same page keeps its scroll position
  shownStep = step;
}
$('steps').onclick = e => {
  const b = e.target.closest('[data-go]');
  if (!b || b.disabled || +b.dataset.go >= step) return;
  if (step === STEPS.length - 1 && seq && !seq.running) seq = null; // choices may change: plan the install again
  step = +b.dataset.go;
  render();
};
$('back').onclick = () => {
  if (!step) return;
  if (step === STEPS.length - 1 && seq && !seq.running) seq = null; // choices may change: plan the install again
  step--;
  render();
};
$('next').onclick = async () => {
  if (step < STEPS.length - 1) { step++; render(); return; }
  if (!(await save())) return;
  window.jarvis.finishSetup(opts);
};

(async () => {
  info = await window.jarvis.invoke('get-setup');
  if (info.updating) showUpdating(info.updating);
  else if (info.update && !info.config?.local_only) checkUpdate(); // one is waiting: show it right away
  else showUpdate(`Version ${info.version}`, 'Check for updates', checkUpdate);
  hasKeys = info.hasKeys || {};
  opts.startAtLogin = !!info.loginItem;
  opts.desktopShortcut = showShortcut();
  if (!(await detect())) {
    $('page').innerHTML = `<h1>Can't check this computer</h1><p class="err">${esc(hw?.error || 'The Python engine did not start.')}</p>
      <p class="muted">Jarvis needs Python 3 with its packages. Python used: ${esc(info.python)}<br>Log: ${esc(info.log)}</p>`;
    $('next').disabled = true;
    return;
  }
  if (info.config) {
    cfg = { ...hw.defaults, ...info.config };
  } else {
    cfg = { ...hw.defaults };
    applyPreset(hw.recommended);
  }
  if (!info.config || !Array.isArray(info.config.backups)) cfg.backups = initialBackups();
  syncLocal();
  if (/YOUR-SERVER/.test(cfg.api_base_url)) cfg.api_base_url = ''; // example address older versions saved as real
  delete cfg.python; // chosen fresh at every start (see pythonPath in main.js), so an old path can't stick
  if (noXtts()) cfg.tts_engine = 'system';
  if (!hw.mics.includes(cfg.mic)) cfg.mic = hw.mics.find(m => /headset/i.test(m)) || hw.mics[0] || cfg.mic;
  fixVoice();
  render();
  if (prereqs().length) getReady();
})();
