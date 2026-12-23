// The orb as a 3D neural network: shells of nodes like network layers, each inner node wired only to its nearest
// nodes on the next shell out (local receptive fields, as in a CNN), signals running along those links, and a glowing
// core. One file for the app (window.Orb, drawn live on a canvas), the website video (tools/orb-video imports it)
// and the tests (require). Colours follow the app's states (app.css).
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.Orb = api;
})(typeof self !== 'undefined' ? self : this, function () {
  const COLORS = {
    loading: '#5b6b80', idle: '#3d7aa0', awake: '#5ee0ff', thinking: '#ffb547',
    speaking: '#6aa8ff', error: '#ff5c6c', muted: '#3a4352',
  };
  // Which motion each state uses: the four the network acts out, the rest move like idle.
  const MOTION = { loading: 'idle', idle: 'idle', awake: 'awake', thinking: 'thinking', speaking: 'speaking', error: 'idle', muted: 'idle' };
  const SHELLS = [{ r: 1, n: 150 }, { r: 0.66, n: 64 }, { r: 0.34, n: 20 }];
  const SMALL = [{ r: 1, n: 110 }, { r: 0.66, n: 44 }, { r: 0.34, n: 14 }]; // fewer nodes when drawn small, as in the app

  // Deterministic 0..1 noise from two integers: the same picture for the same time, in the app and the video.
  function rnd(a, b) {
    let h = Math.imul((a | 0) ^ 0x9e3779b9, 0x85ebca6b) ^ Math.imul(((b | 0) + 0x632be5ab) | 0, 0xc2b2ae35);
    h ^= h >>> 13; h = Math.imul(h, 0x27d4eb2d); h ^= h >>> 15;
    return (h >>> 0) / 4294967296;
  }

  function fibonacci(n, twist) {
    const out = [];
    for (let i = 0; i < n; i++) {
      const y = 1 - (2 * (i + 0.5)) / n, r = Math.sqrt(1 - y * y), a = i * Math.PI * (3 - Math.sqrt(5)) + twist;
      out.push([Math.cos(a) * r, y, Math.sin(a) * r]);
    }
    return out;
  }
  const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
  function nearest(p, pool, k, skipSelf) {
    return pool.map((q, j) => [dist(p, q), j]).filter(([d]) => !skipSelf || d > 1e-9)
      .sort((x, y) => x[0] - y[0]).slice(0, k).map(([, j]) => j);
  }

  // nodes: [{ p: [x, y, z], shell }]; edges: [{ a, b, across }] where an across edge has a = inner node, b = outer node.
  function build(shells) {
    shells = shells || SHELLS;
    const nodes = [], edges = [], seen = new Set();
    const add = (a, b, across) => {
      const key = a < b ? a + '-' + b : b + '-' + a;
      if (!seen.has(key)) { seen.add(key); edges.push({ a, b, across }); }
    };
    shells.forEach(({ r, n }, si) => fibonacci(n, si * 0.9).forEach(v => nodes.push({ p: [v[0] * r, v[1] * r, v[2] * r], shell: si })));
    shells.forEach((_, si) => {
      const own = nodes.map((n, i) => [n, i]).filter(([n]) => n.shell === si);
      const pts = own.map(([n]) => n.p);
      own.forEach(([n, i]) => nearest(n.p, pts, si === 0 ? 3 : 2, true).forEach(j => add(i, own[j][1], false)));
      if (si > 0) {
        const outer = nodes.map((m, i) => [m, i]).filter(([m]) => m.shell === si - 1);
        own.forEach(([n, i]) => nearest(n.p, outer.map(([m]) => m.p), 3, false).forEach(j => add(i, outer[j][1], true)));
      }
    });
    return { nodes, edges, across: edges.map((e, i) => [e, i]).filter(([e]) => e.across) };
  }

  function rotate(v, ay, ax) {
    const x1 = v[0] * Math.cos(ay) + v[2] * Math.sin(ay), z1 = -v[0] * Math.sin(ay) + v[2] * Math.cos(ay);
    return [x1, v[1] * Math.cos(ax) - z1 * Math.sin(ax), v[1] * Math.sin(ax) + z1 * Math.cos(ax)];
  }

  // Speech-like loudness: ~5 syllables a second, grouped into words with short gaps.
  function voice(t, seed) {
    const syll = Math.max(0, Math.sin(t * Math.PI * 2 * 4.6 + rnd(seed, 0) * 6));
    const word = Math.floor(t * 2.1);
    const gap = rnd(seed, 100 + word) < 0.22 ? 0.15 : 1;
    return Math.pow(syll, 0.7) * (0.55 + 0.45 * rnd(seed, 500 + word)) * gap;
  }

  // Turning speed in radians a second: faster while working.
  const spinRate = w => 0.225 + 0.66 * (w.thinking || 0) + 0.18 * (w.speaking || 0) + 0.12 * (w.awake || 0);

  // Where everything is at time t. w: weight of each motion (idle, awake, thinking, speaking), summing to 1.
  function frame(net, o) {
    const { t, ay, ax, level, w, cx, cy, radius } = o, cam = 3.4;
    const br = (1 - Math.cos((t % 4.5) / 4.5 * Math.PI * 2)) / 2; // the app's 4.5 s idle breathing
    const breathe = 1 - (w.idle || 0) * 0.035 * br;
    const proj = net.nodes.map(({ p, shell }, i) => {
      const swell = shell === 0 ? 1 + level * (0.1 + 0.1 * Math.sin(i * 1.7 + t * 9)) : 1 + level * 0.08 * (2 - shell);
      const k0 = swell * breathe;
      const [x, y, z] = rotate([p[0] * k0, p[1] * k0, p[2] * k0], ay, ax);
      const k = cam / (cam - z);
      return { x: cx + x * radius * k, y: cy + y * radius * k, depth: (z + 1.2) / 2.4, k };
    });
    // Signals on the layer-to-layer links: inward while listening, outward while speaking, both ways while working.
    const activity = Math.min(1, 0.08 * (w.idle || 0) + 0.55 * (w.awake || 0) + 0.8 * (w.thinking || 0) +
      0.55 * (w.speaking || 0) + level * 0.9) * (o.signals === false ? 0 : 1);
    const signals = [];
    for (const [e, i] of net.across) {
      const phase = t * (0.55 + rnd(i, 1) * 0.5) + rnd(i, 2), cycle = Math.floor(phase), u = phase - cycle;
      if (rnd(i, 1000 + cycle) > activity * 0.55) continue;
      const outward = (w.speaking || 0) + (w.thinking || 0) * (rnd(i, 2000 + cycle) < 0.5 ? 1 : 0) + (w.idle || 0) * 0.5;
      const A = proj[outward >= 0.5 ? e.a : e.b], B = proj[outward >= 0.5 ? e.b : e.a];
      signals.push({ x: A.x + (B.x - A.x) * u, y: A.y + (B.y - A.y) * u, depth: A.depth + (B.depth - A.depth) * u,
        fade: Math.sin(u * Math.PI), outward: outward >= 0.5 });
    }
    return { proj, signals, glow: 1 - (w.idle || 0) * 0.35 * br };
  }

  const hexRgb = hex => hex.match(/\w\w/g).map(x => parseInt(x, 16));
  const mix = (a, b, k) => a.map((v, i) => v + (b[i] - v) * k);
  const rgba = (c, a) => `rgba(${c[0] | 0},${c[1] | 0},${c[2] | 0},${Math.max(0, Math.min(1, a))})`;

  // Draws one picture on a 2D canvas context in CSS pixels. color: [r, g, b].
  function draw(ctx, net, o) {
    const { cx, cy, radius, color, level } = o;
    const f = frame(net, o), s = Math.max(0.55, Math.min(1.4, radius / 175));
    const halo = ctx.createRadialGradient(cx, cy, 0, cx, cy, radius * 1.55);
    halo.addColorStop(0, rgba(color, 0.22 * f.glow)); halo.addColorStop(1, rgba(color, 0));
    ctx.fillStyle = halo; ctx.beginPath(); ctx.arc(cx, cy, radius * 1.55, 0, Math.PI * 2); ctx.fill();
    const cr = radius * (0.58 + level * 0.28);
    const core = ctx.createRadialGradient(cx, cy, 0, cx, cy, cr);
    core.addColorStop(0, `rgba(255,255,255,${0.95 * f.glow})`); core.addColorStop(0.18, rgba(color, 0.9 * f.glow));
    core.addColorStop(0.55, rgba(color, 0.18 * f.glow)); core.addColorStop(1, rgba(color, 0));
    ctx.fillStyle = core; ctx.beginPath(); ctx.arc(cx, cy, cr, 0, Math.PI * 2); ctx.fill();

    const P = f.proj;
    const edges = net.edges.map((e, i) => [i, (P[e.a].depth + P[e.b].depth) / 2]).sort((a, b) => a[1] - b[1]);
    for (const [i, d] of edges) { // far links first, near ones on top
      const e = net.edges[i];
      ctx.strokeStyle = rgba(color, (e.across ? 0.1 : 0.16) + d * (e.across ? 0.22 : 0.4));
      ctx.lineWidth = (e.across ? 0.9 : 1.1) * s;
      ctx.beginPath(); ctx.moveTo(P[e.a].x, P[e.a].y); ctx.lineTo(P[e.b].x, P[e.b].y); ctx.stroke();
    }
    const order = P.map((p, i) => [i, p.depth]).sort((a, b) => a[1] - b[1]);
    for (const [i] of order) {
      const p = P[i], shell = net.nodes[i].shell, r = (shell === 2 ? 2.6 : 2) * p.k * (0.7 + p.depth * 0.6) * s;
      const fill = shell === 0 ? color : [255, 255, 255], a = 0.25 + p.depth * 0.75;
      ctx.fillStyle = rgba(fill, a * 0.22); ctx.beginPath(); ctx.arc(p.x, p.y, r * 2.6, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = rgba(fill, a); ctx.beginPath(); ctx.arc(p.x, p.y, r, 0, Math.PI * 2); ctx.fill();
    }
    for (const g of f.signals) {
      const r = (2.6 + g.depth * 1.6) * s, a = g.fade * (0.45 + g.depth * 0.55);
      ctx.fillStyle = `rgba(255,255,255,${a * 0.25})`; ctx.beginPath(); ctx.arc(g.x, g.y, r * 2.4, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = `rgba(255,255,255,${a})`; ctx.beginPath(); ctx.arc(g.x, g.y, r, 0, Math.PI * 2); ctx.fill();
    }
    return f;
  }

  // The app: draws live on `canvas`, following setState / setLevel. Returns { setState, setLevel, stop }.
  function mount(canvas, opts) {
    opts = opts || {};
    const net = build(opts.shells || (canvas.clientWidth < 300 ? SMALL : SHELLS));
    const still = typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches;
    const ctx = canvas.getContext('2d');
    const w = { idle: 1, awake: 0, thinking: 0, speaking: 0 };
    let state = 'loading', target = 'idle', color = hexRgb(COLORS.loading), level = 0, heard = 0;
    let ay = 0, last = 0, t0 = 0, raf = 0, drawnAt = 0;
    function tick(now) {
      raf = requestAnimationFrame(tick);
      const t = (now - t0) / 1000, dt = Math.min(0.1, last ? (now - last) / 1000 : 0);
      last = now;
      const busy = target !== 'idle' || level > 0.01;
      if (!busy && now - drawnAt < 45) return; // ~20 frames a second while idle: the app sits in the tray all day
      drawnAt = now;
      const k = 1 - Math.exp(-dt / 0.15);
      for (const m in w) w[m] += ((m === target ? 1 : 0) - w[m]) * k;
      color = mix(color, hexRgb(COLORS[state] || COLORS.idle), k);
      const talk = target === 'speaking' ? voice(t, 7) * 0.6 : 0; // the engine sends no level while it speaks
      level += (Math.max(heard, talk) - level) * (1 - Math.exp(-dt / 0.06));
      if (!still) ay += spinRate(w) * dt;
      const dpr = window.devicePixelRatio || 1, size = canvas.clientWidth;
      if (canvas.width !== Math.round(size * dpr)) { canvas.width = canvas.height = Math.round(size * dpr); }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, size, size);
      draw(ctx, net, { t: still ? 0 : t, ay, ax: -0.35 + (still ? 0 : 0.08 * Math.sin(t * 0.7)), level, w,
        cx: size / 2, cy: size / 2, radius: size * 0.33, color, signals: !still });
    }
    raf = requestAnimationFrame(now => { t0 = now; tick(now); });
    return {
      setState(s) { state = s; target = MOTION[s] || 'idle'; if (target !== 'awake' && target !== 'idle') heard = 0; },
      setLevel(v) { heard = Math.max(0, Math.min(1, +v || 0)); },
      stop() { cancelAnimationFrame(raf); },
    };
  }

  return { COLORS, MOTION, SHELLS, SMALL, rnd, build, rotate, voice, spinRate, frame, draw, mount, hexRgb, mix };
});
