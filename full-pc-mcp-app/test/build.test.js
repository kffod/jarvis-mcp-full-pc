// Checks that what `npm run dist:*` packages is complete and consistent, without running the slow build. The full
// installers are built and installed on clean machines by .github/workflows/installers.yml. Run: npm test
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { execFileSync } = require('node:child_process');

const APP = path.join(__dirname, '..');
const ROOT = path.join(APP, '..');
const pkg = JSON.parse(fs.readFileSync(path.join(APP, 'package.json'), 'utf8'));
const read = f => fs.readFileSync(path.join(APP, f), 'utf8');

test('the entry point exists', () => {
  assert.ok(fs.existsSync(path.join(APP, pkg.main)), pkg.main);
});

test('every local script and stylesheet a page loads exists', () => {
  for (const page of ['index.html', 'setup.html', 'overlay.html', 'labels.html', 'panel.html']) {
    const refs = [...read(page).matchAll(/<(?:script[^>]*\ssrc|link[^>]*\shref)="([^"]+)"/g)].map(m => m[1])
      .filter(r => !/^[a-z]+:/i.test(r));
    for (const r of refs) assert.ok(fs.existsSync(path.join(APP, r)), `${page} loads ${r}`);
  }
});

test('the main window loads orb.js before app.js, under its content security policy', () => {
  const html = read('index.html');
  assert.ok(html.indexOf('src="orb.js"') > 0 && html.indexOf('src="orb.js"') < html.indexOf('src="app.js"'));
  assert.match(html, /Content-Security-Policy" content="default-src 'self'/);
});

test('the engine files packed into the installers exist', () => {
  for (const r of pkg.build.extraResources) {
    if (r.from.includes('python-dist')) continue; // fetched by `npm run fetch-python` right before a build
    assert.ok(fs.existsSync(path.join(APP, r.from)), r.from);
  }
});

test('every engine module is packed into the installers', () => {
  const packed = pkg.build.extraResources.map(r => path.basename(r.from));
  for (const f of fs.readdirSync(path.join(ROOT, 'pc-mcp-engine')).filter(f => f.endsWith('.py'))) assert.ok(packed.includes(f), f);
});

test('tests and build tooling stay out of the installed app', () => {
  for (const pattern of ['!build${/*}', '!scripts${/*}', '!test${/*}']) assert.ok(pkg.build.files.includes(pattern), pattern);
});

test('the build hook script exists', () => {
  assert.ok(fs.existsSync(path.join(APP, pkg.build.beforePack)), pkg.build.beforePack);
});

test('package.json, package-lock.json and CHANGELOG.md agree on the version', () => {
  const lock = JSON.parse(read('package-lock.json'));
  assert.equal(lock.version, pkg.version);
  assert.equal(lock.packages[''].version, pkg.version);
  assert.match(fs.readFileSync(path.join(ROOT, 'CHANGELOG.md'), 'utf8'), new RegExp(`^## \\[${pkg.version.replace(/\./g, '\\.')}\\]`, 'm'));
});

test('every app script parses', () => {
  const files = fs.readdirSync(APP).filter(f => f.endsWith('.js'))
    .concat(fs.readdirSync(path.join(APP, 'scripts')).filter(f => f.endsWith('.js')).map(f => path.join('scripts', f)));
  for (const f of files) execFileSync(process.execPath, ['--check', path.join(APP, f)]);
});

// The files electron-builder makes, for a version, as named in package.json.
function artifacts(ver) {
  const b = pkg.build, fill = (t, arch, ext) => t.replace('${version}', ver).replace('${arch}', arch).replace('${ext}', ext);
  return [fill(b.nsis.artifactName, 'x64', 'exe'), fill(b.dmg.artifactName, 'arm64', 'dmg'),
    fill(b.appImage.artifactName, 'x86_64', 'AppImage'), fill(b.appImage.artifactName, 'arm64', 'AppImage'),
    fill(b.deb.artifactName, 'amd64', 'deb'), fill(b.deb.artifactName, 'arm64', 'deb')];
}

test('installers are named Full PC MCP; the installed app stays Jarvis', () => {
  for (const name of artifacts('9.9.9')) assert.match(name, /^(Full-PC-MCP-|full-pc-mcp_)/, name);
  assert.equal(pkg.build.productName, 'Jarvis');
  assert.equal(pkg.name, 'jarvis'); // the .deb package name: apt updates the installed jarvis package
});

test('the release workflow and install.sh look for the files the build makes', () => {
  const wf = fs.readFileSync(path.join(ROOT, '.github', 'workflows', 'installers.yml'), 'utf8');
  const sh = fs.readFileSync(path.join(ROOT, 'install.sh'), 'utf8');
  for (const name of artifacts('$ver')) {
    const wfName = name.replace(/_\$ver_/, '_${ver}_');
    assert.ok(wf.includes(`"${wfName}"`), `installers.yml checks ${wfName}`);
    assert.ok(wf.includes(`(\$dl/${wfName})`), `release notes link ${wfName}`);
  }
  for (const name of ['Full-PC-MCP-$VER-mac-arm64.dmg', 'full-pc-mcp_${VER}_$1.deb', 'Full-PC-MCP-$VER-linux-$1.AppImage'])
    assert.ok(sh.includes(`"${name}"`), `install.sh asks for ${name}`);
});

test('install.sh gives a Mac the newest release that has a Mac installer', { skip: process.platform === 'win32' && 'runs on the Linux and macOS jobs' }, () => {
  const sh = fs.readFileSync(path.join(ROOT, 'install.sh'), 'utf8');
  const fn = sh.match(/^mac_tag\(\) \{[\s\S]*?^\}/m)[0];
  const pick = sums => execFileSync('bash', ['-c', `REPO=r; TMP=$(mktemp -d); fetch() { printf '%s' "$SUMS" > "$2"; [ -n "$SUMS" ]; }\n${fn}\nmac_tag v1.9.0; ls "$TMP"`],
    { encoding: 'utf8', env: { ...process.env, SUMS: sums } });
  assert.equal(pick('abc  Full-PC-MCP-1.9.0-mac-arm64.dmg\n').trim(), 'v1.9.0');
  assert.equal(pick('abc  Full-PC-MCP-Setup-1.8.0.exe\n').trim(), 'v1.5.0');
  assert.equal(pick('').trim(), 'v1.9.0'); // not reachable: the download itself then says what is wrong
});

test('install.sh picks the new name on new releases and the old one on old releases', { skip: process.platform === 'win32' && 'runs on the Linux and macOS jobs' }, () => {
  const sh = fs.readFileSync(path.join(ROOT, 'install.sh'), 'utf8');
  const fn = sh.match(/^asset\(\) \{[\s\S]*?^\}/m)[0];
  const tmp = fs.mkdtempSync(path.join(require('node:os').tmpdir(), 'asset-'));
  const pick = sums => {
    fs.writeFileSync(path.join(tmp, 'SHA256SUMS.txt'), sums);
    const script = `TMP="$1"; fetch() { return 1; }\n${fn}\nasset "Full-PC-MCP-1.4.0-mac-arm64.dmg" "Jarvis-1.4.0-mac-arm64.dmg"`;
    return execFileSync('bash', ['-c', script, 'bash', tmp.replace(/\\/g, '/')], { encoding: 'utf8' });
  };
  assert.equal(pick('abc  Full-PC-MCP-1.4.0-mac-arm64.dmg\n'), 'Full-PC-MCP-1.4.0-mac-arm64.dmg');
  assert.equal(pick('abc  Jarvis-1.4.0-mac-arm64.dmg\n'), 'Jarvis-1.4.0-mac-arm64.dmg');
  fs.rmSync(tmp, { recursive: true, force: true });
});
