// Updates from this project's GitHub releases: find a newer version, download its installer, check it, run it.
// The installers aren't signed. What protects an update: the fixed address below, HTTPS, and the SHA-256 GitHub gives for the file.
const { spawn } = require('child_process');
const crypto = require('crypto');
const fs = require('fs');
const os = require('os');
const path = require('path');

const REPO = 'kffod/jarvis-mcp-full-pc';
const PAGE = `https://github.com/${REPO}/releases/latest`;
const FILES = `https://github.com/${REPO}/releases/download/`;

// The AppImage this app runs from. A program started from another AppImage inherits that one's APPIMAGE: never touch it.
const ownAppImage = (env = process.env, exe = process.execPath) =>
  (env.APPIMAGE && env.APPDIR && exe.startsWith(`${env.APPDIR.replace(/\/$/, '')}/`) ? env.APPIMAGE : '');

const parts = v => (String(v).match(/^v?(\d+)\.(\d+)\.(\d+)$/) || []).slice(1).map(Number);
function newer(a, b) { // is version a newer than b?
  const [x, y] = [parts(a), parts(b)];
  if (!x.length || !y.length) return false;
  const i = x.findIndex((n, k) => n !== y[k]);
  return i >= 0 && x[i] > y[i];
}

// The installer's file name, as electron-builder makes it (package.json).
function fileName(ver, { platform = process.platform, arch = process.arch, appImage = ownAppImage() } = {}) {
  if (platform === 'win32') return arch === 'x64' ? `Full-PC-MCP-Setup-${ver}.exe` : null;
  if (platform === 'darwin') return arch === 'arm64' ? `Full-PC-MCP-${ver}-mac-arm64.dmg` : null;
  if (platform !== 'linux' || !['x64', 'arm64'].includes(arch)) return null;
  return appImage ? `Full-PC-MCP-${ver}-linux-${arch === 'x64' ? 'x86_64' : arch}.AppImage` : `full-pc-mcp_${ver}_${arch === 'x64' ? 'amd64' : arch}.deb`;
}

// { version, newer, file } of the latest release; file is null when it has none for this computer.
async function check(current, get = fetch, computer) {
  const res = await get(`https://api.github.com/repos/${REPO}/releases/latest`,
    { headers: { Accept: 'application/vnd.github+json', 'User-Agent': 'Jarvis' }, signal: AbortSignal.timeout(15000) });
  if (res.status === 403 || res.status === 429) throw new Error('GitHub is busy. Try again in an hour.');
  if (!res.ok) throw new Error(`GitHub answered ${res.status}`);
  const release = await res.json(), version = String(release.tag_name).replace(/^v/, '');
  if (!parts(version).length) throw new Error('the latest release has an unknown version number');
  const name = fileName(version, computer), a = (release.assets || []).find(f => f.name === name);
  const sum = /^sha256:([0-9a-f]{64})$/.exec((a && a.digest) || '');
  const file = a && sum && a.browser_download_url === `${FILES}v${version}/${name}` ? { name, url: a.browser_download_url, size: a.size, sha256: sum[1] } : null;
  return { version, newer: newer(version, current), file };
}

// Download into dir; the file's path. Nothing is left there under its real name unless its checksum is right.
async function download(file, dir, progress = () => {}, get = fetch) {
  fs.rmSync(dir, { recursive: true, force: true });
  fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
  const stop = new AbortController();
  let quiet;
  const alive = () => { clearTimeout(quiet); quiet = setTimeout(() => stop.abort(new Error('the download stopped')), 60000); };
  const part = path.join(dir, `${file.name}.part`), hash = crypto.createHash('sha256'), out = fs.openSync(part, 'w');
  let got = 0;
  try {
    alive();
    const res = await get(file.url, { headers: { 'User-Agent': 'Jarvis' }, signal: stop.signal });
    if (!res.ok) throw new Error(`the download failed (${res.status})`);
    for await (const chunk of res.body) {
      alive();
      got += chunk.length;
      if (got > file.size) break; // more than announced: the check below refuses it
      hash.update(chunk);
      fs.writeSync(out, chunk);
      progress(Math.floor(got / file.size * 100));
    }
  } finally { clearTimeout(quiet); fs.closeSync(out); }
  if (got !== file.size || hash.digest('hex') !== file.sha256) {
    fs.rmSync(part, { force: true });
    throw new Error('the downloaded file is damaged. Try again.');
  }
  const done = path.join(dir, file.name);
  fs.renameSync(part, done);
  return done;
}

// Mac: replace the app once it has closed, and open it again. The old one stays until the new one is copied.
const MAC = `file=$1 app=$2 pid=$3; mnt=$(mktemp -d)
for i in $(seq 120); do kill -0 "$pid" 2>/dev/null || break; sleep 0.5; done
if hdiutil attach -nobrowse -readonly -noautoopen -mountpoint "$mnt" "$file" && rm -rf "$app.new" && ditto "$mnt/Jarvis.app" "$app.new"; then
  xattr -dr com.apple.quarantine "$app.new"
  rm -rf "$app.old"; mv "$app" "$app.old" && { mv "$app.new" "$app" || mv "$app.old" "$app"; }
fi
rm -rf "$app.new" "$app.old"; hdiutil detach "$mnt"
open "$app"`;
const APPIMAGE = `for i in $(seq 120); do kill -0 "$2" 2>/dev/null || break; sleep 0.5; done; exec "$1"`;

// As root: check a copy that only root can change, and install that one.
const DEB = `d=$(mktemp -d) && cp -- "$1" "$d/jarvis.deb" && echo "$2  $d/jarvis.deb" | sha256sum -c - && chmod 755 "$d" && apt-get install -y "$d/jarvis.deb"
r=$?; rm -rf "$d"; exit $r`;

// Start the downloaded installer. The caller quits right after; the new version starts by itself.
// On Windows the installer closes the app: this returns only if it ended without doing so, with an error.
async function install(file, sha256, { platform = process.platform, exe = process.execPath, appImage = ownAppImage(), pid = process.pid } = {}) {
  let cmd;
  if (platform === 'win32') cmd = [file, '--updated', '/S', '--force-run']; // into the folder it was installed in; waits for the app to close
  else if (platform === 'darwin') {
    const app = path.resolve(exe, '..', '..', '..');
    if (!app.endsWith('.app') || /^\/Volumes\/|\/AppTranslocation\//.test(app)) throw new Error('first move Jarvis into Applications and open it from there.');
    try { fs.accessSync(path.dirname(app), fs.constants.W_OK); } catch { throw new Error(`this account may not change ${path.dirname(app)}.`); }
    cmd = ['/bin/bash', '-c', MAC, 'bash', file, app, String(pid)];
  } else if (appImage) {
    const next = path.join(path.dirname(appImage), '.Jarvis.AppImage.new'); // next to it, then renamed: works while it runs
    fs.copyFileSync(file, next);
    fs.chmodSync(next, 0o755);
    fs.renameSync(next, appImage);
    cmd = ['/bin/sh', '-c', APPIMAGE, 'sh', appImage, String(pid)];
  } else { // the .deb: the system asks for the password
    const code = await new Promise(resolve => spawn('pkexec', ['/bin/sh', '-c', DEB, 'sh', file, sha256], { stdio: 'ignore' })
      .on('error', () => resolve(-1)).on('exit', resolve));
    if (code !== 0) throw new Error(code === 126 || code === 127 ? 'the password was not given.' : `it could not be installed. In a terminal: sudo apt install "${file}"`);
    cmd = ['/bin/sh', '-c', APPIMAGE, 'sh', exe, String(pid)];
  }
  await new Promise((resolve, reject) => {
    const child = spawn(cmd[0], cmd.slice(1), { detached: true, stdio: 'ignore', cwd: os.homedir() });
    child.on('error', reject);
    if (platform === 'win32') child.on('exit', () => reject(new Error('the installer stopped before it changed anything. Try again.')));
    else child.on('spawn', () => { child.unref(); resolve(); });
  });
}

module.exports = { PAGE, ownAppImage, newer, fileName, check, download, install };
