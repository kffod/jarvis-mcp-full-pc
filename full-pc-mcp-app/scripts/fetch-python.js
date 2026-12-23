// Downloads the standalone CPython that the installers bundle (python-build-standalone), checks its SHA-256 and
// unpacks it to <repo>/python-dist/<os>-<arch>/, where package.json's extraResources picks it up.
//   node scripts/fetch-python.js [--os win|mac|linux] [--arch x64|arm64] [--force]
// No npm dependencies: CI runs it before `npm ci`. Unpack on the target OS (Linux archives hold ~1000 symlinks).
const { execFileSync } = require('child_process');
const crypto = require('crypto');
const fs = require('fs');
const path = require('path');

const TAG = '20261215', VERSION = '3.12.16';
const BUILD = `cpython-${VERSION}+${TAG}`; // main.js re-copies the runtime when this stamp changes
const BASE = `https://github.com/astral-sh/python-build-standalone/releases/download/${TAG}`;
const TRIPLES = {
  'win-x64': 'x86_64-pc-windows-msvc',
  'mac-arm64': 'aarch64-apple-darwin',
  'linux-x64': 'x86_64-unknown-linux-gnu',
  'linux-arm64': 'aarch64-unknown-linux-gnu',
};

function arg(name, fallback) {
  const i = process.argv.indexOf(name);
  return i > 0 && process.argv[i + 1] ? process.argv[i + 1] : fallback;
}
const OS_NAMES = { win32: 'win', windows: 'win', darwin: 'mac', macos: 'mac' };
const osName = arg('--os', arg('--platform', process.platform));
const target = `${OS_NAMES[osName] || osName}-${arg('--arch', process.arch)}`;
const triple = TRIPLES[target];
if (!triple) {
  console.error(`No Python build for "${target}". Choose one of: ${Object.keys(TRIPLES).join(', ')}`);
  process.exit(2);
}

const DIST = path.resolve(__dirname, '..', '..', 'python-dist');
const DEST = path.join(DIST, target);
const STAMP = path.join(DEST, 'JARVIS_PYTHON_BUILD');
const ARCHIVE = `${BUILD}-${triple}-install_only_stripped.tar.gz`;

async function download(name) {
  const url = `${BASE}/${encodeURIComponent(name)}`;
  console.log(`Downloading ${url}`);
  const res = await fetch(url, { signal: AbortSignal.timeout(600000) });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText} for ${url}`);
  return Buffer.from(await res.arrayBuffer());
}

// Windows: System32 tar (bsdtar) understands C:\ paths; Git for Windows' GNU tar on PATH would read "C:" as a host
const TAR = process.platform === 'win32' ? path.join(process.env.SystemRoot || 'C:\\Windows', 'System32', 'tar.exe') : 'tar';

async function main() {
  if (!process.argv.includes('--force') && fs.existsSync(STAMP) && fs.readFileSync(STAMP, 'utf8').trim() === BUILD) {
    console.log(`python-dist/${target} already has ${BUILD}`);
    return;
  }
  const sums = (await download('SHA256SUMS')).toString('utf8');
  const line = sums.split('\n').find(l => l.trim().endsWith(`  ${ARCHIVE}`) || l.trim().split(/\s+/)[1] === ARCHIVE);
  if (!line) throw new Error(`${ARCHIVE} is not listed in SHA256SUMS`);
  const expected = line.trim().split(/\s+/)[0].toLowerCase();
  const data = await download(ARCHIVE);
  const actual = crypto.createHash('sha256').update(data).digest('hex');
  if (actual !== expected) throw new Error(`SHA-256 mismatch for ${ARCHIVE}: expected ${expected}, got ${actual}`);
  console.log(`SHA-256 OK (${actual})`);

  fs.mkdirSync(DIST, { recursive: true });
  const work = fs.mkdtempSync(path.join(DIST, '.download-')); // same disk as DEST, so the rename below works
  try {
    fs.writeFileSync(path.join(work, 'python.tar.gz'), data);
    execFileSync(TAR, ['-xzf', 'python.tar.gz'], { cwd: work, stdio: 'inherit' }); // keeps symlinks and exec bits
    const exe = path.join(work, 'python', target.startsWith('win') ? 'python.exe' : path.join('bin', 'python3'));
    if (!fs.existsSync(exe)) throw new Error(`the archive has no ${path.relative(work, exe)}`);
    fs.rmSync(DEST, { recursive: true, force: true });
    fs.renameSync(path.join(work, 'python'), DEST);
  } finally {
    fs.rmSync(work, { recursive: true, force: true });
  }
  fs.writeFileSync(STAMP, `${BUILD}\n`);
  console.log(`Python ${VERSION} for ${target} is in ${DEST}`);
}

main().catch(err => { console.error(`fetch-python failed: ${err.message}`); process.exit(1); });
