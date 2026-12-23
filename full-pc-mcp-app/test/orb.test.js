// Tests for the 3D network orb (orb.js). Run: npm test
const test = require('node:test');
const assert = require('node:assert/strict');
const Orb = require('../orb.js');

const net = Orb.build();
const W = (m) => ({ idle: 0, awake: 0, thinking: 0, speaking: 0, [m]: 1 });
const base = { t: 3.2, ay: 0.4, ax: -0.35, level: 0, cx: 200, cy: 200, radius: 100 };

// A canvas 2D context that records what is drawn.
function fakeCtx() {
  const calls = [];
  const grad = { addColorStop() {} };
  return {
    calls, strokeStyle: '', fillStyle: '', lineWidth: 1,
    createRadialGradient: () => grad,
    beginPath() {}, moveTo() {}, lineTo() {}, setTransform() {}, clearRect() {},
    arc() { calls.push(['arc', this.fillStyle]); },
    fill() {}, stroke() { calls.push(['stroke', this.strokeStyle]); },
  };
}

test('every shell has the node count it asks for', () => {
  Orb.SHELLS.forEach((s, i) => assert.equal(net.nodes.filter(n => n.shell === i).length, s.n));
});

test('nodes sit on their shell', () => {
  for (const n of net.nodes) assert.ok(Math.abs(Math.hypot(...n.p) - Orb.SHELLS[n.shell].r) < 1e-9);
});

test('each inner node has a local receptive field: exactly 3 links to the next shell out, none further', () => {
  net.nodes.forEach((n, i) => {
    if (n.shell === 0) return;
    const across = net.edges.filter(e => e.across && e.a === i);
    assert.equal(across.length, 3, `node ${i}`);
    for (const e of across) assert.equal(net.nodes[e.b].shell, n.shell - 1);
  });
  for (const e of net.edges) if (!e.across) assert.equal(net.nodes[e.a].shell, net.nodes[e.b].shell);
});

test('the receptive field is local: the 3 outer nodes are the nearest ones', () => {
  const d = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
  net.nodes.forEach((n, i) => {
    if (n.shell === 0) return;
    const linked = net.edges.filter(e => e.across && e.a === i).map(e => d(n.p, net.nodes[e.b].p));
    const others = net.nodes.filter(m => m.shell === n.shell - 1).map(m => d(n.p, m.p)).sort((a, b) => a - b);
    assert.ok(Math.max(...linked) <= others[2] + 1e-9);
  });
});

test('no link twice, no link to itself, and every node is connected', () => {
  const keys = net.edges.map(e => [Math.min(e.a, e.b), Math.max(e.a, e.b)].join('-'));
  assert.equal(new Set(keys).size, keys.length);
  for (const e of net.edges) assert.notEqual(e.a, e.b);
  const linked = new Set(net.edges.flatMap(e => [e.a, e.b]));
  assert.equal(linked.size, net.nodes.length);
});

test('a custom, smaller network builds the same way', () => {
  const small = Orb.build([{ r: 1, n: 30 }, { r: 0.5, n: 8 }]);
  assert.equal(small.nodes.length, 38);
  assert.equal(small.across.length, 24);
});

test('rotation keeps distances and turns the right way', () => {
  const v = [0.3, -0.5, 0.8];
  assert.ok(Math.abs(Math.hypot(...Orb.rotate(v, 1.1, -0.4)) - Math.hypot(...v)) < 1e-12);
  const r = Orb.rotate([1, 0, 0], Math.PI / 2, 0);
  assert.ok(Math.abs(r[0]) < 1e-12 && Math.abs(r[2] + 1) < 1e-12);
});

test('noise and voice are deterministic and in range', () => {
  assert.equal(Orb.rnd(5, 9), Orb.rnd(5, 9));
  assert.notEqual(Orb.rnd(5, 9), Orb.rnd(5, 10));
  for (let t = 0; t < 5; t += 0.037) {
    const v = Orb.voice(t, 7);
    assert.ok(v >= 0 && v <= 1);
    assert.equal(v, Orb.voice(t, 7));
  }
});

test('projection keeps the orb centred and nearer nodes larger', () => {
  const f = Orb.frame(net, { ...base, w: W('idle') });
  const mx = f.proj.reduce((s, p) => s + p.x, 0) / f.proj.length, my = f.proj.reduce((s, p) => s + p.y, 0) / f.proj.length;
  assert.ok(Math.abs(mx - 200) < 12 && Math.abs(my - 200) < 12);
  for (const p of f.proj) assert.ok(p.k > 0.7 && p.k < 1.5);
  const near = f.proj.reduce((a, b) => (b.depth > a.depth ? b : a)), far = f.proj.reduce((a, b) => (b.depth < a.depth ? b : a));
  assert.ok(near.k > far.k);
});

test('the voice swells the outer shell', () => {
  const size = f => Math.max(...f.proj.map(p => Math.hypot(p.x - 200, p.y - 200)));
  assert.ok(size(Orb.frame(net, { ...base, w: W('speaking'), level: 1 })) > size(Orb.frame(net, { ...base, w: W('speaking') })));
});

test('signals: few when idle, more when working; outward when speaking, inward when listening', () => {
  const count = m => { let n = 0; for (let t = 0; t < 4; t += 0.25) n += Orb.frame(net, { ...base, t, w: W(m) }).signals.length; return n; };
  assert.ok(count('idle') < count('awake'));
  assert.ok(count('awake') < count('thinking'));
  const speak = Orb.frame(net, { ...base, w: W('speaking') }).signals, listen = Orb.frame(net, { ...base, w: W('awake') }).signals;
  assert.ok(speak.length && speak.every(s => s.outward));
  assert.ok(listen.length && listen.every(s => !s.outward));
  assert.equal(Orb.frame(net, { ...base, w: W('thinking'), signals: false }).signals.length, 0);
});

test('turns faster while working', () => {
  assert.ok(Orb.spinRate(W('thinking')) > Orb.spinRate(W('speaking')));
  assert.ok(Orb.spinRate(W('speaking')) > Orb.spinRate(W('idle')));
});

test('every app state has a colour and a motion', () => {
  for (const s of ['loading', 'idle', 'awake', 'thinking', 'speaking', 'error', 'muted']) {
    assert.match(Orb.COLORS[s], /^#[0-9a-f]{6}$/);
    assert.ok(['idle', 'awake', 'thinking', 'speaking'].includes(Orb.MOTION[s]));
  }
});

test('draw paints every link and node', () => {
  const ctx = fakeCtx();
  Orb.draw(ctx, net, { ...base, w: W('awake'), color: Orb.hexRgb(Orb.COLORS.awake) });
  assert.equal(ctx.calls.filter(c => c[0] === 'stroke').length, net.edges.length);
  assert.ok(ctx.calls.filter(c => c[0] === 'arc').length >= net.nodes.length * 2);
});

test('mount follows the app state: sizes for the screen and fades to the state colour', () => {
  const frames = [];
  global.requestAnimationFrame = cb => { frames.push(cb); return frames.length; };
  global.cancelAnimationFrame = () => {};
  global.window = { devicePixelRatio: 2 };
  const ctx = fakeCtx();
  const canvas = { clientWidth: 204, width: 0, height: 0, getContext: () => ctx };
  const view = Orb.mount(canvas);
  view.setState('thinking');
  let now = 1000;
  for (let i = 0; i < 90 && frames.length; i++) { now += 16; frames.shift()(now); }
  view.stop();
  assert.equal(canvas.width, 408);
  const small = Orb.build(Orb.SMALL); // a small canvas gets the lighter network
  const strokes = ctx.calls.filter(c => c[0] === 'stroke').length;
  assert.equal(strokes % small.edges.length, 0);
  const rgb = ctx.calls.filter(c => c[0] === 'stroke').pop()[1].match(/[\d.]+/g).slice(0, 3).map(Number);
  const amber = Orb.hexRgb(Orb.COLORS.thinking);
  rgb.forEach((v, i) => assert.ok(Math.abs(v - amber[i]) < 6, `channel ${i}: ${v} vs ${amber[i]}`));
  delete global.requestAnimationFrame; delete global.cancelAnimationFrame; delete global.window;
});
