// Setup wizard: detects the hardware, offers presets, lets the user pick GPU / models / memory limits / Claude access,
// then downloads what the choices need. Writes %APPDATA%\Jarvis\config.json (the API key is stored separately, encrypted).
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const opt = (value, label, selected) => `<option value="${esc(value)}"${selected ? ' selected' : ''}>${esc(label)}</option>`;
const STEPS = ['Your PC', 'Performance', 'Brain', 'Voice & mic', 'Install'];
const PRESET_TEXT = {
  light: 'Speech recognition and voice run on the processor. Robotic Windows voice, small 1.5B local model. Works on any PC.',
  balanced: 'Accurate speech recognition and the natural neural voice on the graphics card, 3B local model. Best for 4 to 6 GB cards.',
  performance: 'Most accurate speech recognition and a smarter 7B local model. Needs 8 GB or more of video memory.',
};
const STT_GB = { tiny: 0.3, base: 0.4, small: 0.7, medium: 1.7, 'large-v3': 3.3 };
// q4 local models need ~0.62 GB per billion parameters plus runtime overhead; context adds a little
const localGb = () => (parseFloat((cfg.local_model.match(/(\d+(?:\.\d+)?)b/i) || [])[1] || 3) * 0.62 + 0.4 + cfg.local_ctx / 8192 * 0.5);

let hw = null, cfg = null, step = 0, hasKeys = {}, newKeys = {}, prepared = false;
const isLocalHost = h => /\/\/(localhost|127\.0\.0\.1|\[::1\])(:|\/|$)/.test(h || 'http://localhost');
// OpenAI-compatible endpoints: cloud APIs, or a model server on your own hardware (DGX Spark, GPU box)
const PROVIDERS = [
  ['OpenAI', 'https://api.openai.com/v1'], ['Google Gemini', 'https://generativelanguage.googleapis.com/v1beta/openai'],
  ['OpenRouter', 'https://openrouter.ai/api/v1'], ['Groq', 'https://api.groq.com/openai/v1'],
  ['Mistral', 'https://api.mistral.ai/v1'], ['DeepSeek', 'https://api.deepseek.com/v1'], ['xAI', 'https://api.x.ai/v1'],
  ['Together AI', 'https://api.together.xyz/v1'],
  ['Own server: vLLM / NVIDIA NIM / SGLang (DGX Spark, GPU box)', 'http://YOUR-SERVER:8000/v1'],
  ['LM Studio', 'http://localhost:1234/v1'], ['llama.cpp server', 'http://localhost:8080/v1'],
  ['Ollama (OpenAI mode)', 'http://localhost:11434/v1'], ['Other OpenAI-compatible endpoint', ''],
];
const opts = { desktopShortcut: true, startWithWindows: false };

// ---------- helpers ----------
function applyPreset(name) {
  const { label, ...values } = hw.presets[name];
  const gpu = cfg.gpu_index;
  Object.assign(cfg, values, { preset: name });
  if (values.gpu_index !== null && hw.gpus.length) cfg.gpu_index = hw.gpus.some(g => g.index === gpu) ? gpu : hw.gpus[0].index;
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
  if (cfg.stt_device === 'cuda') parts.push(['speech recognition', STT_GB[cfg.stt_model] || 1]);
  if (cfg.tts_engine === 'xtts' && cfg.tts_device === 'cuda') parts.push(['neural voice', 1.9]);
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
  const over = v.used > v.total * 0.95;
  box.innerHTML = `<span class="small muted">Estimated video memory use</span>
    <div class="meter"><i style="width:${pct}%;background:${over ? 'var(--amber)' : 'var(--green)'}"></i></div>
    <span class="small ${over ? 'warn' : 'muted'}">${v.used.toFixed(1)} of ${v.total.toFixed(0)} GB: ${v.parts.map(([n, gb]) => `${n} ${gb.toFixed(1)}`).join(', ') || 'nothing on the GPU'}.
    ${over ? 'More than the card has: Ollama will run part of the local model on the processor, so local answers get slower. Pick a smaller local model or move something to the CPU to avoid that.' : ''}</span>`;
}

// ---------- pages ----------
const pages = [
  () => {
    const m = hw.python_missing;
    const gpus = hw.gpus.length ? hw.gpus.map(g => `${esc(g.name)} (${(g.vram_mb / 1024).toFixed(0)} GB, ${(g.free_mb / 1024).toFixed(1)} GB free)`).join('<br>') : '<span class="warn">No NVIDIA graphics card found: Jarvis will run on the processor</span>';
    const ol = hw.ollama;
    return `<h1>Welcome to Jarvis</h1>
      <p class="lead">Jarvis listens for its name, controls this PC and answers out loud. Here is what this PC has; the next steps pick settings that fit it.</p>
      <div class="card"><dl class="hw">
        <dt>Graphics</dt><dd>${gpus}</dd>
        <dt>Memory</dt><dd>${hw.ram_gb} GB RAM, ${hw.cpu_cores} CPU threads</dd>
        <dt>Microphones</dt><dd>${hw.mics.length ? `${hw.mics.length} found` : '<span class="err">None found</span>'}</dd>
        <dt>Claude</dt><dd>${hw.claude_cli ? '<span class="ok">Claude Code found</span>' : '<span class="warn">Claude Code not installed: Claude needs it (or use only the local model)</span>'}</dd>
        <dt>Local models</dt><dd>${ol.installed ? (ol.running ? `<span class="ok">Ollama running</span> ${ol.models.length ? '· ' + esc(ol.models.join(', ')) : ''}` : '<span class="warn">Ollama installed but not running</span>') : '<span class="warn">Ollama not installed (you can install it on the last step)</span>'}</dd>
        <dt>Audio tools</dt><dd>${hw.ffmpeg ? '<span class="ok">ffmpeg found</span>' : '<span class="err">ffmpeg missing: run the install command again (it adds ffmpeg, with or without winget), then restart setup</span>'}</dd>
        <dt>Python</dt><dd>${m.length ? `<span class="warn">Missing: ${esc(m.join(', '))}</span>` : '<span class="ok">All packages installed</span>'}</dd>
      </dl></div>
      ${m.length ? '<button type="button" id="pyInstall">Install missing Python packages</button><pre class="log" id="pyLog" hidden></pre>' : ''}
      <p class="muted">Recommended for this PC: <b>${esc(hw.presets[hw.recommended].label)}</b></p>`;
  },
  () => `<h1>Performance</h1>
      <p class="lead">Pick a preset. Fine-tune it under Advanced, or change it any time from Settings.</p>
      ${['light', 'balanced', 'performance'].map(k => `<button type="button" class="preset${cfg.preset === k ? ' on' : ''}" data-preset="${k}">
        <b>${esc(hw.presets[k].label)}</b>${k === hw.recommended ? '<span class="badge">Recommended</span>' : ''}<small>${PRESET_TEXT[k]}</small></button>`).join('')}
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
          <label class="field">Voice<select data-k="tts_engine">${opt('xtts', 'Neural voice (natural, GPU)', cfg.tts_engine === 'xtts')}${opt('system', 'Windows voice (instant, robotic)', cfg.tts_engine === 'system')}</select></label>
          <label class="field">Neural voice runs on<select data-k="tts_device">${opt('cuda', 'Graphics card', cfg.tts_device === 'cuda')}${opt('cpu', 'Processor (very slow)', cfg.tts_device === 'cpu')}</select></label>
          <label class="field">Local model (Ollama name)<input data-k="local_model" list="models" value="${esc(cfg.local_model)}">
            <datalist id="models">${['qwen2.5:1.5b', 'qwen2.5:3b', 'qwen2.5:7b', 'qwen2.5:14b', 'qwen2.5:32b', 'llama3.2:3b', 'llama3.3:70b'].map(m => `<option value="${m}">`).join('')}</datalist></label>
          <label class="field">Local model memory (context)<select data-k="local_ctx" data-num>${[[2048, '2K tokens (least memory)'], [4096, '4K tokens'], [8192, '8K tokens'], [16384, '16K tokens (big GPU / DGX Spark)'], [32768, '32K tokens (big GPU / DGX Spark)']].map(([v, l]) => opt(v, l, cfg.local_ctx === v)).join('')}</select></label>
          <label class="field">Local model on the graphics card<select data-k="local_gpu_layers" data-num>${opt('', 'Automatic (as much as fits)', cfg.local_gpu_layers == null)}${opt(0, 'No, processor only (frees video memory)', cfg.local_gpu_layers === 0)}${opt(999, 'All of it (fastest, most memory)', cfg.local_gpu_layers === 999)}</select></label>
          <label class="field">Keep local model loaded for<select data-k="local_keep_alive_min" data-num>${[[1, '1 minute (frees memory soon)'], [5, '5 minutes'], [30, '30 minutes'], [60, '1 hour (fastest replies)']].map(([v, l]) => opt(v, l, cfg.local_keep_alive_min === v)).join('')}</select></label>
        </div>
      </details>`,
  () => {
    const keyBox = (name, label, placeholder) => `<label class="field">${label}
      <span style="display:flex;gap:8px"><input type="password" id="key_${name}" style="flex:1" autocomplete="off"
        placeholder="${hasKeys[name] && newKeys[name] !== '' ? 'A key is saved. Type to replace it.' : placeholder}">
      ${hasKeys[name] && newKeys[name] !== '' ? `<button type="button" class="danger" data-forget="${name}">Remove</button>` : ''}</span></label>`;
    const remote = !isLocalHost(cfg.ollama_host);
    return `<h1>Brain</h1>
      <p class="lead">Who answers your requests. If the chosen one can't, Jarvis automatically asks the next one that is set up.</p>
      <h3>Default</h3>
      <div class="seg" id="brainSeg" style="margin-bottom:18px">
        ${[['claude', 'Claude'], ['local', 'Local model'], ['api', 'API / server']].map(([v, l]) => `<button type="button" data-b="${v}" class="${cfg.brain === v ? 'on' : ''}">${l}</button>`).join('')}
      </div>

      <h3>Claude</h3>
      ${hw.claude_cli ? '' : '<p class="small warn">Claude Code is not installed on this PC. Both options below need it (npm install -g @anthropic-ai/claude-code).</p>'}
      <label class="radio${cfg.claude_auth === 'subscription' ? ' on' : ''}"><input type="radio" name="auth" value="subscription"${cfg.claude_auth === 'subscription' ? ' checked' : ''}>
        <span><b>Claude subscription</b><small>Uses the Claude Code sign-in on this PC. Usage counts toward your plan.</small></span></label>
      <label class="radio${cfg.claude_auth === 'api_key' ? ' on' : ''}"><input type="radio" name="auth" value="api_key"${cfg.claude_auth === 'api_key' ? ' checked' : ''}>
        <span><b>Anthropic API key</b><small>Pay per request with your own key. Stored encrypted on this PC, never in the config file.</small></span></label>
      ${cfg.claude_auth === 'api_key' ? `<div style="margin:0 0 10px">${keyBox('anthropic', 'Anthropic API key', 'Key from console.anthropic.com')}</div>` : ''}
      <label class="field" style="margin-bottom:18px">Claude model<select id="claudeModel">${[['sonnet', 'Sonnet: balanced (recommended)'], ['haiku', 'Haiku: fastest and cheapest'], ['opus', 'Opus: smartest, slower']].map(([v, l]) => opt(v, l, cfg.claude_model === v)).join('')}</select></label>

      <h3>Local model (Ollama)</h3>
      <label class="check"><input type="checkbox" id="localOn"${cfg.local_enabled ? ' checked' : ''}> Use a local model (${esc(cfg.local_model)}): private, works offline, backs the others up</label>
      ${cfg.local_enabled ? `<div class="grid2" style="margin:8px 0 6px">
        <label class="field">Runs on<select id="olWhere">${opt('pc', 'This PC', !remote)}${opt('remote', 'Another machine (DGX Spark, GPU server...)', remote)}</select></label>
        <label class="field">Ollama address<input id="olHost" value="${esc(cfg.ollama_host)}" placeholder="http://spark.local:11434"${remote ? '' : ' disabled'}></label>
      </div>
      ${remote ? '<p class="small muted" style="margin:0 0 18px">On that machine, start Ollama with OLLAMA_HOST=0.0.0.0 so this PC can reach it. The model is downloaded there, and its memory settings apply there. A 128 GB DGX Spark can run 70B-class models.</p>' : '<div style="margin-bottom:18px"></div>'}` : '<div style="margin-bottom:18px"></div>'}

      <h3>Any API or model server</h3>
      <p class="small muted" style="margin:0 0 10px">Any OpenAI-compatible endpoint: cloud providers, or models you host yourself (vLLM, NVIDIA NIM, SGLang, llama.cpp, LM Studio) on a DGX Spark or GPU server.</p>
      <div class="grid2">
        <label class="field">Provider<select id="provider">${opt('', 'Not used', !cfg.api_base_url)}${PROVIDERS.map(([n]) => opt(n, n, cfg.api_provider === n)).join('')}</select></label>
        <label class="field">Base URL<input id="apiBase" value="${esc(cfg.api_base_url)}" placeholder="https://.../v1"></label>
        <label class="field">Model
          <span style="display:flex;gap:8px"><input id="apiModel" list="apiModels" style="flex:1" value="${esc(cfg.api_model)}" placeholder="model id"><button type="button" id="loadModels">Load</button></span>
          <datalist id="apiModels"></datalist><span class="small" id="modelMsg"></span></label>
        ${keyBox('api', 'API key (blank for most own servers)', 'Provider API key')}
      </div>`;
  },
  () => {
    const voices = cfg.tts_engine === 'xtts' ? hw.xtts_voices : hw.system_voices;
    return `<h1>Voice and microphone</h1>
      <p class="lead">Wake word: “Jarvis”. Ctrl+Alt+V also talks or interrupts.</p>
      <div class="card" style="display:flex;flex-direction:column;gap:12px">
        <label class="field">Microphone<select id="mic">${hw.mics.map(m => opt(m, m, m === cfg.mic)).join('')}</select></label>
        <label class="field">${cfg.tts_engine === 'xtts' ? 'Neural voice' : 'Windows voice'}<select id="voice">${voices.map(v => opt(v, v, v.toLowerCase().includes(String(cfg.voice).toLowerCase()))).join('')}</select></label>
        <label class="field">Keep listening after a reply without the wake word: <b id="fuVal">${cfg.follow_up_seconds} s</b>
          <input type="range" id="followUp" min="0" max="15" step="1" value="${cfg.follow_up_seconds}"></label>
      </div>`;
  },
  () => {
    const needOllama = cfg.local_enabled && isLocalHost(cfg.ollama_host) && !hw.ollama.installed;
    const row = (k, label) => `<div style="margin-bottom:12px"><div class="row" style="display:flex;justify-content:space-between"><span>${label}</span><span class="small muted" id="t_${k}">Waiting</span></div><div class="progress" id="p_${k}"><i></i></div></div>`;
    return `<h1>Install</h1>
      <p class="lead">Jarvis downloads what your choices need: models can be a few gigabytes, so this may take a while.</p>
      ${needOllama ? `<div class="card"><b>Ollama</b> <span class="small muted">runs the local model</span>
        <div style="margin-top:8px"><button type="button" id="ollamaBtn">Install Ollama</button></div><pre class="log" id="olLog" hidden></pre></div>` : ''}
      <div class="card">
        ${row('stt', `Speech recognition (${esc(cfg.stt_model)})`)}
        ${row('tts', cfg.tts_engine === 'xtts' ? 'Neural voice (XTTS-v2)' : 'Windows voice')}
        ${row('local', cfg.local_enabled ? `Local model (${esc(cfg.local_model)}${isLocalHost(cfg.ollama_host) ? '' : ' on ' + esc(cfg.ollama_host)})` : 'Local model (turned off)')}
        <button type="button" class="primary" id="prepBtn">${prepared ? 'Check again' : 'Download and set up'}</button>
        <p class="small" id="prepMsg"></p>
      </div>
      <div class="card">
        <label class="check"><input type="checkbox" id="desk"${opts.desktopShortcut ? ' checked' : ''}> Create a desktop shortcut</label>
        <label class="check"><input type="checkbox" id="login"${opts.startWithWindows ? ' checked' : ''}> Start Jarvis when I sign in to Windows (it waits in the tray)</label>
      </div>`;
  },
];

// ---------- page behaviour ----------
const binders = [
  () => {
    const btn = $('pyInstall');
    if (btn) btn.onclick = () => runInstall('python', btn, $('pyLog'), async () => { hw = await window.jarvis.invoke('detect'); render(); });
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
    $('brainSeg').onclick = e => { const b = e.target.closest('button'); if (b) { cfg.brain = b.dataset.b; render(); } };
    for (const r of document.querySelectorAll('input[name=auth]')) r.onchange = () => { cfg.claude_auth = r.value; render(); };
    for (const name of ['anthropic', 'api']) if ($(`key_${name}`)) $(`key_${name}`).oninput = e => { newKeys[name] = e.target.value.trim() || undefined; };
    for (const b of document.querySelectorAll('[data-forget]')) b.onclick = () => { newKeys[b.dataset.forget] = ''; render(); };
    $('claudeModel').onchange = e => { cfg.claude_model = e.target.value; };
    $('localOn').onchange = e => { cfg.local_enabled = e.target.checked; if (!cfg.local_enabled && cfg.brain === 'local') cfg.brain = 'claude'; render(); };
    if ($('olWhere')) $('olWhere').onchange = e => { cfg.ollama_host = e.target.value === 'pc' ? 'http://localhost:11434' : ''; render(); if ($('olHost') && !$('olHost').disabled) $('olHost').focus(); };
    if ($('olHost')) $('olHost').onchange = e => { cfg.ollama_host = e.target.value.trim(); };
    $('provider').onchange = e => {
      const p = PROVIDERS.find(([n]) => n === e.target.value);
      cfg.api_provider = p ? p[0] : '';
      cfg.api_base_url = p ? p[1] : '';
      if (!p) cfg.api_model = '';
      render();
    };
    $('apiBase').onchange = e => { cfg.api_base_url = e.target.value.trim(); };
    $('apiModel').onchange = e => { cfg.api_model = e.target.value.trim(); };
    $('loadModels').onclick = async () => {
      cfg.api_base_url = $('apiBase').value.trim();
      if (!cfg.api_base_url) { $('modelMsg').textContent = 'Enter the base URL first.'; return; }
      $('modelMsg').className = 'small muted';
      $('modelMsg').textContent = 'Loading…';
      const r = await window.jarvis.invoke('list-models', { baseUrl: cfg.api_base_url, key: newKeys.api });
      if (r.error) { $('modelMsg').className = 'small err'; $('modelMsg').textContent = `Couldn't list models: ${r.error}`; return; }
      $('apiModels').innerHTML = r.models.map(m => `<option value="${esc(m)}">`).join('');
      $('modelMsg').className = 'small ok';
      $('modelMsg').textContent = `${r.models.length} models found. Click the Model box to pick one.`;
    };
  },
  () => {
    if ($('mic')) $('mic').onchange = e => { cfg.mic = e.target.value; };
    if ($('voice')) $('voice').onchange = e => { cfg.voice = e.target.value; };
    $('followUp').oninput = e => { cfg.follow_up_seconds = Number(e.target.value); $('fuVal').textContent = `${e.target.value} s`; };
  },
  () => {
    if ($('ollamaBtn')) $('ollamaBtn').onclick = () => runInstall('ollama', $('ollamaBtn'), $('olLog'), async () => {
      hw = await window.jarvis.invoke('detect'); render();
    });
    $('prepBtn').onclick = prepare;
    $('desk').onchange = e => { opts.desktopShortcut = e.target.checked; };
    $('login').onchange = e => { opts.startWithWindows = e.target.checked; };
  },
];

async function runInstall(what, btn, logEl, after) {
  btn.disabled = true;
  btn.textContent = 'Installing…';
  logEl.hidden = false;
  logEl.textContent = '';
  window.jarvis.onInstallOutput(t => { logEl.textContent += t; logEl.scrollTop = logEl.scrollHeight; });
  const code = await window.jarvis.invoke('install', what);
  logEl.textContent += code === 0 ? '\nDone.' : `\nFailed (exit code ${code}).`;
  if (code === 0) await after();
  else { btn.disabled = false; btn.textContent = 'Try again'; }
}

async function save() {
  await window.jarvis.invoke('save-setup', { config: cfg, keys: newKeys });
  for (const [name, value] of Object.entries(newKeys)) if (value !== undefined) hasKeys[name] = !!value;
  newKeys = {};
}

async function prepare() {
  const btn = $('prepBtn');
  btn.disabled = true;
  $('prepMsg').textContent = '';
  for (const k of ['stt', 'tts', 'local']) { $(`p_${k}`).className = 'progress busy'; $(`t_${k}`).textContent = 'Waiting'; }
  await save();
  let finished = false;
  window.jarvis.prepare(ev => {
    if (ev.type === 'progress') {
      const bar = $(`p_${ev.step}`);
      if (!bar) return;
      bar.className = ev.pct == null ? 'progress busy' : 'progress';
      bar.firstElementChild.style.width = `${ev.pct ?? 0}%`;
      $(`t_${ev.step}`).textContent = ev.text;
    } else if (ev.type === 'done') {
      finished = true;
      prepared = ev.ok;
      btn.disabled = false;
      btn.textContent = ev.ok ? 'Check again' : 'Try again';
      $('prepMsg').className = ev.ok ? 'small ok' : 'small err';
      $('prepMsg').textContent = ev.ok ? 'All set. Press Finish to start Jarvis.' : ev.error;
      for (const k of ['stt', 'tts', 'local']) if ($(`p_${k}`).className.includes('busy')) $(`p_${k}`).className = 'progress';
    } else if (ev.type === 'exit' && !finished) {
      btn.disabled = false;
      $('prepMsg').className = 'small err';
      $('prepMsg').textContent = `Setup stopped unexpectedly (code ${ev.code}). The engine log is in %APPDATA%\\Jarvis\\engine.log.`;
    }
  });
}

// ---------- navigation ----------
function render() {
  $('steps').innerHTML = STEPS.map((_, i) => `<span class="${i <= step ? 'on' : ''}"></span>`).join('');
  $('stepName').textContent = `${step + 1} of ${STEPS.length} · ${STEPS[step]}`;
  $('back').style.visibility = step ? 'visible' : 'hidden';
  $('next').textContent = step === STEPS.length - 1 ? (prepared ? 'Finish' : 'Finish without downloading') : 'Next';
  $('page').innerHTML = pages[step]();
  binders[step]();
  $('setup').scrollTop = 0;
}
$('back').onclick = () => { if (step) { step--; render(); } };
$('next').onclick = async () => {
  if (step < STEPS.length - 1) { step++; render(); return; }
  await save();
  window.jarvis.finishSetup(opts);
};

(async () => {
  const s = await window.jarvis.invoke('get-setup');
  hasKeys = s.hasKeys || {};
  opts.startWithWindows = s.loginItem;
  hw = await window.jarvis.invoke('detect');
  if (!hw || hw.error) {
    $('page').innerHTML = `<h1>Can't check this PC</h1><p class="err">${esc(hw?.error || 'The Python engine did not start.')}</p>
      <p class="muted">Jarvis needs Python 3 with its packages. Python used: ${esc(s.python)}</p>`;
    $('next').disabled = true;
    return;
  }
  if (s.config) {
    cfg = { ...hw.defaults, ...s.config };
  } else {
    cfg = { ...hw.defaults };
    applyPreset(hw.recommended);
  }
  delete cfg.python; // chosen fresh at every start (see pythonPath in main.js), so an old path can't stick
  if (!hw.mics.includes(cfg.mic)) cfg.mic = hw.mics.find(m => /headset/i.test(m)) || hw.mics[0] || cfg.mic;
  if (!hw.claude_cli && cfg.brain === 'claude' && cfg.local_enabled) cfg.brain = 'local';
  fixVoice();
  render();
})();
