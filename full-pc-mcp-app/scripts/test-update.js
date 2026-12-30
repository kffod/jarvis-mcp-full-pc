// CI only: a real update. Installs the built app, starts it, updates it with update.js as the app does, and checks that its files
// were replaced and that it runs again. It installs and closes Jarvis on this computer, so it refuses to run anywhere else.
const { spawn, execFileSync } = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { version } = require('../package.json');
const { fileName, install } = require('../update.js');

if (!process.env.GITHUB_ACTIONS) { console.error('Only for GitHub Actions.'); process.exit(1); }
const WIN = process.platform === 'win32', MAC = process.platform === 'darwin';
const dist = path.join(__dirname, '..', 'dist'), tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'update-'));
const wait = ms => new Promise(r => setTimeout(r, ms));
async function until(what, check, seconds = 180) {
  for (const end = Date.now() + seconds * 1000; Date.now() < end; await wait(1000)) if (check()) return console.log('ok:', what);
  throw new Error(`not in ${seconds} s: ${what}`);
}
const run = (cmd, args) => { try { return execFileSync(cmd, args, { encoding: 'utf8' }); } catch { return ''; } };
const running = () => (WIN ? /Jarvis\.exe/i.test(run('tasklist', ['/FI', 'IMAGENAME eq Jarvis.exe'])) : !!run('pgrep', ['-x', 'Jarvis']).trim());

(async () => {
  const file = path.join(tmp, fileName(version, { appImage: 'yes' }));
  fs.copyFileSync(path.join(dist, path.basename(file)), file);
  if (!WIN && !MAC) { // the running app itself needs FUSE, which the runner may lack: the replaced file is checked
    const appImage = path.join(tmp, 'Jarvis.AppImage');
    fs.writeFileSync(appImage, 'old');
    await install(file, '', { appImage });
    if (!fs.readFileSync(appImage).equals(fs.readFileSync(file)) || !(fs.statSync(appImage).mode & 0o100)) throw new Error('the AppImage was not replaced');
    return console.log('ok: the AppImage was replaced');
  }
  let exe, resources;
  if (WIN) {
    execFileSync(file, ['/S']);
    const programs = path.join(process.env.LOCALAPPDATA, 'Programs');
    exe = fs.readdirSync(programs).map(d => path.join(programs, d, 'Jarvis.exe')).find(f => fs.existsSync(f));
    resources = path.join(path.dirname(exe), 'resources');
  } else {
    const app = path.join(tmp, 'Jarvis.app');
    execFileSync('ditto', [path.join(dist, 'mac-arm64', 'Jarvis.app'), app]);
    exe = path.join(app, 'Contents', 'MacOS', 'Jarvis');
    resources = path.join(app, 'Contents', 'Resources');
  }
  console.log('installed:', exe);
  const old = path.join(resources, 'old-version.txt');
  fs.writeFileSync(old, 'gone after the update');
  const app = spawn(exe, [], { detached: true, stdio: 'ignore' });
  await until('the old version runs', running);
  await wait(5000);
  if (MAC) {
    await install(file, '', { exe, pid: app.pid });
    app.kill(); // the app quits after install()
  } else install(file, '', { exe }).catch(() => {}); // the installer closes the app; when it is done it ends
  await until('its files were replaced', () => !fs.existsSync(old) && fs.existsSync(exe));
  await until('the new version runs', running);
  await wait(10000);
  if (!running()) throw new Error('the new version closed again');
  console.log('UPDATE TEST OK');
  if (WIN) run('taskkill', ['/F', '/IM', 'Jarvis.exe']); else run('pkill', ['-x', 'Jarvis']);
})().then(() => process.exit(0), err => { console.error(`UPDATE TEST FAILED: ${err.message}`); process.exit(1); });
