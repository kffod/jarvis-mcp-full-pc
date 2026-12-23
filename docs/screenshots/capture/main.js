// Retakes the README screenshots: renders the real app pages (offscreen) with the example data below, through a
// stand-in for preload.js, and saves them over docs/screenshots/*.png. Nothing runs: no engine, no config read.
// The hardware comes from a --detect run; the conversations, stats and the LM Studio server are examples. From the repo:
//   python pc-mcp-engine/jarvis_engine.py --detect > detect.json
//   full-pc-mcp-app/node_modules/.bin/electron docs/screenshots/capture/main.js detect.json
// SHOT=<name> retakes one (main, confirm, learning, overlay, setup-welcome, ...).
const { app, BrowserWindow } = require('electron');
const fs = require('fs'), path = require('path');
const detectPath = path.resolve(process.argv[process.argv.length - 1]);
const appDir = path.join(__dirname, '..', '..', '..', 'full-pc-mcp-app'), outDir = path.join(__dirname, '..');
app.commandLine.appendSwitch('force-device-scale-factor', '1.25');
const wait = ms => new Promise(r => setTimeout(r, ms));

const hw = { ...JSON.parse(fs.readFileSync(detectPath, 'utf8')), needs: [], python_missing: [] };
hw.mics = ['Microphone (USB Audio Device)', 'Headset Microphone']; // examples: no real device names in the docs
hw.servers = [{ name: 'LM Studio', base_url: 'http://localhost:1234/v1', models: ['qwen3-8b', 'gemma-3-12b'] }];
hw.ollama = { ...hw.ollama, models: ['qwen2.5:1.5b'] };
const setupData = { detect: hw, 'get-setup': { hasKeys: {}, config: null, loginItem: true, python: 'bundled' } };

const chat = (pairs) => pairs.flatMap(([you, reply, tools], i) => [
  { type: 'transcript', text: you },
  ...tools.map(name => ({ type: 'tool', name })),
  { type: 'reply', id: `r${i}`, text: reply },
  { type: 'reply_end', id: `r${i}`, outcome: 'ok', flags: [] },
]);
const READY = { type: 'ready', brain: 'claude', available: { claude: true, local: true, api: true } };

const shots = [
  { name: 'main', page: 'index.html', data: { state: {} }, events: [READY, ...chat([
    ['Remind me to take the tea out in 5 minutes', 'Done. I\'ll remind you at 17:42.', ['reminder']],
    ['Is GitHub down or is it my internet?', 'Your internet is fine. GitHub answers in 42 milliseconds, so it\'s up.', ['net_check']],
    ['Turn it down a bit', 'Volume is at 40 percent now.', ['media']],
  ]), { type: 'status', state: 'awake', text: 'Anything else?' }] },
  { name: 'confirm', page: 'index.html', data: { state: {} }, events: [READY,
    { type: 'transcript', text: 'Close the camera app' },
    { type: 'tool', name: 'list_processes' }, { type: 'tool', name: 'kill_process' },
    { type: 'reply', id: 'a', text: 'On it.' },
    { type: 'confirm', id: 'q1', action: 'close WindowsCamera' }, { type: 'confirm_end', id: 'q1', value: true },
    { type: 'reply_end', id: 'a', outcome: 'ok', flags: [] },
    { type: 'transcript', text: 'Update all my apps' },
    { type: 'tool', name: 'apps_update' },
    { type: 'reply', id: 'b', text: 'Seven apps have updates, including Chrome and VS Code.' },
    { type: 'confirm', id: 'q2', action: 'update all apps with winget' },
    { type: 'status', state: 'awake', text: 'Say yes or no' }] },
  { name: 'learning', page: 'index.html', data: { state: {} }, drawer: true, events: [READY, ...chat([
    ['How much memory is in use?', 'You are using 9.8 of 15.6 gigabytes, about 63 percent.', ['system_info']],
    ['Open my projects folder', 'Opened D:\\Work in Explorer.', ['open_item']],
  ]), { type: 'status', state: 'idle', text: 'Say "Jarvis"' }, { type: 'learning', dir: 'C:\\Jarvis\\data',
    stats: { turns: 48, failed: 3, downvoted: 2, lessons: 3 },
    lessons: [{ id: 1, text: 'My projects are in D:\\Work', prompt: 'open my projects folder' },
      { id: 2, text: 'I prefer short answers' }, { id: 3, text: 'Use VS Code to open code files', prompt: 'open main.py' }],
    profile: { heard: 31, ready: true, moods: { calm: 22, rushed: 6, frustrated: 3 } },
    failures: [{ id: 'f1', prompt: 'turn on night light', reply: 'I can\'t change that setting.', outcome: 'ok', flags: ['refusal'] },
      { id: 'f2', prompt: 'what is on my second monitor', reply: 'Done.', outcome: 'ok', flags: ['fallback'], rating: -1,
        correction: 'Take a screenshot of display 2 and describe it' }] }] },
  { name: 'overlay', page: 'overlay.html', size: [760, 110], bg: '#2b3240', data: {}, events: [
    { type: 'status', state: 'speaking', text: 'Your internet is fine. GitHub answers in 42 milliseconds, so it\'s up.' }] },
  { name: 'setup-welcome', page: 'setup.html', data: setupData, run: 'step = 0; render();' },
  { name: 'setup-performance', page: 'setup.html', data: setupData, run: `applyPreset('balanced'); step = 1; render(); document.querySelector('[data-fix="voice"]').click();` },
  { name: 'setup-brain', page: 'setup.html', data: { ...setupData, test: { ok: true, tools: true, text: 'qwen3-8b answers and can use tools.' } },
    run: `step = 2; render(); document.querySelector('[data-server="0"]').click();
          tests.local = { cls: 'ok', text: 'qwen2.5:1.5b is ready and can use tools.' }; render();
          document.querySelector('[data-test="api"]').click();`,
    scroll: `[...document.querySelectorAll('.card')].find(c => c.textContent.includes('Local model (Ollama)'))` },
  { name: 'setup-voice', page: 'setup.html', data: setupData, run: 'step = 3; render();' },
  { name: 'setup-install', page: 'setup.html', data: setupData, run: 'step = 4; render();' },
];

app.on('window-all-closed', () => {});
app.whenReady().then(async () => {
  const only = process.env.SHOT;
  for (const s of shots.filter(s => !only || s.name === only)) try {
    const [w, h] = s.size || [503, 816];
    const win = new BrowserWindow({ width: w, height: h, useContentSize: true, frame: false, show: false,
      backgroundColor: s.bg || '#0a0e14', webPreferences: { offscreen: true, preload: path.join(__dirname, 'preload.js'), sandbox: false,
        contextIsolation: true, additionalArguments: ['--shot=' + Buffer.from(JSON.stringify(s.data)).toString('base64')] } });
    for (let i = 0; ; i++) { try { await win.loadFile(path.join(appDir, s.page)); break; } catch (e) { if (i > 3) throw e; await wait(500); } }
    await wait(400);
    if (s.run) await win.webContents.executeJavaScript(s.run);
    for (const ev of s.events || []) await win.webContents.executeJavaScript(`__emit(${JSON.stringify(ev)})`);
    if (s.drawer) await win.webContents.executeJavaScript(`document.getElementById('drawer').classList.add('open')`);
    if (s.scroll) await win.webContents.executeJavaScript(
      `document.getElementById('setup').scrollTop = (${s.scroll}).offsetTop - 30`);
    await wait(1200); // transitions, orb glow
    const img = await win.webContents.capturePage();
    fs.writeFileSync(path.join(outDir, `${s.name}.png`), img.toPNG());
    console.log(s.name, img.getSize());
    win.destroy();
  } catch (e) { console.error(s.name, 'FAILED', e); }
  app.quit();
});
