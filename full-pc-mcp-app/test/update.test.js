const test = require('node:test');
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { newer, fileName, check, download, ownAppImage } = require('../update.js');

const WIN = { platform: 'win32', arch: 'x64' };
const DATA = Buffer.from('installer '.repeat(5000));
const SUM = crypto.createHash('sha256').update(DATA).digest('hex');
const asset = (name, more = {}) => ({ name, size: DATA.length, digest: `sha256:${SUM}`, browser_download_url: `https://github.com/kffod/jarvis-mcp-full-pc/releases/download/v1.10.0/${name}`, ...more });
const github = release => async () => new Response(JSON.stringify(release));

test('versions compare as numbers', () => {
  assert.ok(newer('v1.10.0', '1.9.3') && newer('2.0.0', '1.99.99') && newer('1.8.1', '1.8.0'));
  for (const [a, b] of [['1.8.0', '1.8.0'], ['1.7.9', '1.8.0'], ['1.9.0-beta', '1.8.0'], ['', '1.8.0'], ['abc', '1.8.0']]) assert.ok(!newer(a, b), a);
});

test('each computer gets the file its build makes', () => {
  const b = require('../package.json').build, fill = (t, arch, ext) => t.replace('${version}', '1.2.3').replace('${arch}', arch).replace('${ext}', ext);
  assert.equal(fileName('1.2.3', WIN), fill(b.nsis.artifactName, 'x64', 'exe'));
  assert.equal(fileName('1.2.3', { platform: 'darwin', arch: 'arm64' }), fill(b.dmg.artifactName, 'arm64', 'dmg'));
  assert.equal(fileName('1.2.3', { platform: 'linux', arch: 'x64', appImage: '/a' }), fill(b.appImage.artifactName, 'x86_64', 'AppImage'));
  assert.equal(fileName('1.2.3', { platform: 'linux', arch: 'arm64', appImage: '' }), fill(b.deb.artifactName, 'arm64', 'deb'));
  assert.equal(fileName('1.2.3', { platform: 'linux', arch: 'x64', appImage: '' }), fill(b.deb.artifactName, 'amd64', 'deb'));
  assert.equal(fileName('1.2.3', { platform: 'darwin', arch: 'x64' }), null);
});

test('another program\'s AppImage is never taken for this app', () => {
  const env = { APPIMAGE: '/home/u/Editor.AppImage', APPDIR: '/tmp/.mount_EditorX' };
  assert.equal(ownAppImage(env, '/opt/Jarvis/jarvis'), '');
  assert.equal(ownAppImage(env, '/tmp/.mount_EditorX2/jarvis'), '');
  assert.equal(ownAppImage(env, '/tmp/.mount_EditorX/jarvis'), env.APPIMAGE);
  assert.equal(ownAppImage({}, '/opt/Jarvis/jarvis'), '');
});

test('only this project\'s file with a checksum is offered', async () => {
  const name = 'Full-PC-MCP-Setup-1.10.0.exe';
  const found = await check('1.9.0', github({ tag_name: 'v1.10.0', assets: [asset('other.exe'), asset(name)] }), WIN);
  assert.deepEqual([found.version, found.newer, found.file.name, found.file.sha256], ['1.10.0', true, name, SUM]);
  for (const a of [asset(name, { digest: null }), asset(name, { browser_download_url: `https://example.com/${name}` }), asset('other.exe')])
    assert.equal((await check('1.9.0', github({ tag_name: 'v1.10.0', assets: [a] }), WIN)).file, null);
  assert.equal((await check('1.10.0', github({ tag_name: 'v1.10.0', assets: [] }), WIN)).newer, false);
  await assert.rejects(check('1.9.0', github({ tag_name: 'v1/../../x', assets: [] }), WIN));
  await assert.rejects(check('1.9.0', async () => new Response('', { status: 403 }), WIN), /busy/);
});

test('a damaged, short or too long download is refused', async () => {
  const dir = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'upd-')), 'updates'), seen = [];
  const file = { name: 'a.exe', url: 'x', size: DATA.length, sha256: SUM };
  const done = await download(file, dir, p => seen.push(p), async () => new Response(DATA));
  assert.ok(fs.readFileSync(done).equals(DATA));
  assert.equal(seen.at(-1), 100);
  const bad = Buffer.from(DATA); bad[7] ^= 1;
  for (const body of [bad, DATA.subarray(1), Buffer.concat([DATA, DATA])]) {
    await assert.rejects(download(file, dir, () => {}, async () => new Response(body)), /damaged/);
    assert.deepEqual(fs.readdirSync(dir), []);
  }
  await assert.rejects(download(file, dir, () => {}, async () => new Response('', { status: 404 })), /404/);
  fs.rmSync(path.dirname(dir), { recursive: true, force: true });
});
