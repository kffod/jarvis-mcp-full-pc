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
  for (const page of ['index.html', 'setup.html', 'overlay.html']) {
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
