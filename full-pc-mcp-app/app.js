// Main window: shows what the engine is doing, the conversation, feedback buttons and the learning panel.
const $ = id => document.getElementById(id);
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const LABEL = { loading: 'Starting up', idle: 'Ready', awake: 'Listening', thinking: 'Working', speaking: 'Speaking', error: 'Problem', muted: 'Microphone off' };
const THUMB_UP = '<svg viewBox="0 0 24 24"><path d="M7 11v9H4v-9zM7 11l4-8a2 2 0 0 1 2.6 1.9L13 9h5.6a2 2 0 0 1 2 2.3l-1.3 7a2 2 0 0 1-2 1.7H7"/></svg>';
const THUMB_DOWN = '<svg viewBox="0 0 24 24"><path d="M17 13V4h3v9zM17 13l-4 8a2 2 0 0 1-2.6-1.9L11 15H5.4a2 2 0 0 1-2-2.3l1.3-7a2 2 0 0 1 2-1.7H17"/></svg>';
const FLAG_TEXT = { tool_error: 'a tool failed', refusal: 'it said it could not', failed: 'no answer', fallback: 'the other brain had to step in', interrupted: 'interrupted', rephrased: 'you asked again' };

let current = null;            // the Full PC MCP bubble being written: { id, el, text, chips }
let state = 'loading', brain = null, avail = {}, models = {}, muted = false, dataDir = null;
const calls = {};              // "<reply id>:<n>" -> { chip, bubble, name, args, result, ok }: what the tool chips show

if (window.jarvis.platform === 'darwin') { // the same keys, as a Mac names them
  $('hotkey').textContent = 'Control+Option+V';
  $('orbWrap').title = 'Click (or Control+Option+V) to talk or interrupt';
}

// ---------- status & orb ----------
const orb = Orb.mount($('orb'));
function setStatus(s, text) {
  state = s;
  $('stage').dataset.state = s;
  $('stateLabel').textContent = LABEL[s] || s;
  $('stateText').textContent = text || '';
  const busy = s === 'thinking' || s === 'speaking';
  $('sendBtn').textContent = busy && !$('input').value.trim() ? 'Stop' : 'Send';
  $('modelName').classList.toggle('busy', s === 'thinking');
  orb.setState(s);
}
function setBrain(b, available, names) {
  if (b) brain = b;
  if (available) avail = available;
  if (names) models = names;
  const model = models[brain];
  $('modelName').hidden = !model;
  $('modelText').textContent = model || '';
  $('modelName').classList.toggle('off', avail[brain] === false);
  $('modelName').title = model ? `${{ claude: 'Claude', local: 'Local model', api: 'API model' }[brain] || brain}: ${model}${avail[brain] === false ? ' (not reachable)' : ''}` : '';
  for (const btn of $('brainSeg').querySelectorAll('button')) {
    const name = btn.dataset.brain, on = name === brain;
    btn.classList.toggle('on', on);
    btn.setAttribute('aria-checked', on);
    btn.disabled = avail[name] === false && !on;
    btn.title = avail[name] === false ? {
      claude: 'Claude Code not found, no API key, or Local only is on (Settings)',
      local: 'Local model not installed, turned off, or its server is unreachable (Settings)',
      api: 'No API provider set up, or Local only is on and the server is not on your network (Settings)',
    }[name] : (models[name] ? `Model: ${models[name]}` : '');
  }
}
function setMuted(m) {
  muted = m;
  $('micBtn').setAttribute('aria-pressed', !m);
  $('micBtn').classList.toggle('on', !m);
  $('micSlash').style.display = m ? '' : 'none';
}
function banner(html) {
  const b = $('banner');
  b.style.display = html ? 'block' : 'none';
  b.innerHTML = html || '';
}

// ---------- chat ----------
function scrollDown() { $('chat').scrollTop = $('chat').scrollHeight; }
function add(node) { $('empty')?.remove(); $('chat').append(node); scrollDown(); return node; }
// the orb moves aside once there is a conversation (notes alone, like "Brain: local model", don't count)
function talking() { document.body.classList.add('compact'); }
function addUser(text) { talking(); add(el('div', 'msg user', text)); }
function bubble(id) {
  // tool chips can arrive before the reply's first sentence: that bubble (no id yet) belongs to this reply
  if (current && (current.id === id || current.id == null)) { current.id ??= id; return current; }
  const node = el('div', 'msg jarvis');
  const text = el('div', null, '');
  const chips = el('div', 'chips');
  const foot = el('div', 'foot');
  foot.append(chips);
  node.append(text, foot);
  talking();
  add(node);
  current = { id, el: node, text, chips, foot, detail: null };
  return current;
}
function addReply(id, sentence) {
  const b = bubble(id);
  b.text.textContent += (b.text.textContent ? ' ' : '') + sentence;
  scrollDown();
}
function addTool(ev) {
  const b = bubble(ev.id ?? null);
  const chip = el('button', 'chip', ev.name.replace(/_/g, ' '));
  chip.type = 'button';
  chip.title = 'What this tool did';
  chip.setAttribute('aria-expanded', 'false');
  const call = { chip, bubble: b, name: ev.name, args: ev.args, result: null, ok: true };
  if (ev.id != null && ev.n != null) calls[`${ev.id}:${ev.n}`] = call;
  chip.onclick = () => toggleDetail(call);
  b.chips.append(chip);
}
function toolResult(ev) {
  const call = calls[`${ev.id}:${ev.n}`];
  if (!call) return;
  Object.assign(call, { result: ev.text, ok: ev.ok });
  call.chip.classList.toggle('fail', !ev.ok);
  if (!ev.ok) call.chip.title = 'This tool reported a problem: click to see it';
  if (call.chip.classList.contains('open')) showDetail(call);
}
// one panel per reply: a chip opens it, the same chip closes it, another chip switches it
function toggleDetail(call) {
  const b = call.bubble;
  if (call.chip.classList.contains('open')) {
    call.chip.classList.remove('open'); call.chip.setAttribute('aria-expanded', 'false');
    b.detail?.remove(); b.detail = null;
    return;
  }
  for (const c of b.chips.querySelectorAll('.chip.open')) { c.classList.remove('open'); c.setAttribute('aria-expanded', 'false'); }
  call.chip.classList.add('open'); call.chip.setAttribute('aria-expanded', 'true');
  showDetail(call);
}
function showDetail(call) {
  const b = call.bubble;
  const box = el('div', 'tooldetail');
  box.append(el('b', null, call.name.replace(/_/g, ' ')));
  let args = call.args;
  try { args = JSON.stringify(JSON.parse(args || '{}'), null, 2); } catch { /* shown as it came */ }
  if (args && args !== '{}') box.append(el('div', 'lbl', 'Asked'), el('pre', null, args));
  box.append(el('div', 'lbl', 'Result'), el('pre', call.ok ? null : 'err', call.result ?? 'Still running…'));
  if (b.detail) b.detail.replaceWith(box); else b.foot.before(box);
  b.detail = box;
}
function endReply(id, outcome, flags = []) {
  if (!current || (id && current.id && current.id !== id)) return;
  const b = current;
  current = null;
  if (!b.id || !b.text.textContent) return;
  const problems = [...flags, ...(outcome && outcome !== 'ok' ? [outcome] : [])];
  if (problems.length) b.foot.before(el('div', 'flag', `Logged for learning: ${problems.map(p => FLAG_TEXT[p] || p).join(', ')}`));
  b.foot.append(rateBar(b.id));
  scrollDown();
}
function rateBar(id) {
  const bar = el('div', 'rate');
  const up = el('button'), down = el('button');
  up.type = down.type = 'button';
  up.innerHTML = THUMB_UP; up.title = 'Good answer'; up.setAttribute('aria-label', 'Good answer');
  down.innerHTML = THUMB_DOWN; down.title = 'Wrong: teach Jarvis'; down.setAttribute('aria-label', 'Wrong answer');
  up.onclick = () => {
    window.jarvis.send({ cmd: 'feedback', id, rating: 1 });
    up.classList.add('on'); down.classList.remove('on'); bar.classList.add('set');
  };
  down.onclick = () => {
    window.jarvis.send({ cmd: 'feedback', id, rating: -1 });
    down.classList.add('on'); up.classList.remove('on'); bar.classList.add('set');
    if (bar.dataset.fix) return;
    bar.dataset.fix = '1';
    const form = el('form', 'fix');
    const input = el('input');
    input.placeholder = 'What should I have done?';
    const save = el('button', null, 'Teach');
    form.append(input, save);
    form.onsubmit = e => {
      e.preventDefault();
      if (!input.value.trim()) return;
      window.jarvis.send({ cmd: 'feedback', id, rating: -1, correction: input.value.trim() });
      form.replaceWith(el('div', 'flag', `Lesson saved: ${input.value.trim()}`));
    };
    bar.closest('.msg').append(form);
    input.focus();
  };
  bar.append(up, down);
  return bar;
}

// ---------- yes/no questions from risky tools ----------
const questions = {};          // id -> card, while open
function addQuestion(id, action, several) {
  const card = el('div', 'msg confirm');
  card.setAttribute('role', 'alertdialog');
  card.setAttribute('aria-label', 'Jarvis asks for confirmation');
  card.append(el('div', 'q', `Should I ${action}?`));
  const row = el('div', 'actions');
  const yes = el('button', 'danger', 'Yes'), no = el('button', null, 'No'); // every question is a risky action
  yes.type = no.type = 'button';
  yes.onclick = () => window.jarvis.send({ cmd: 'confirm', id, value: true });
  no.onclick = () => window.jarvis.send({ cmd: 'confirm', id, value: false });
  row.append(yes, no);
  if (several) {               // the same kind of step again in this request
    const all = el('button', null, 'Yes to all');
    all.type = 'button';
    all.title = 'Also the same kind of step again in this request';
    all.onclick = () => window.jarvis.send({ cmd: 'confirm', id, value: 'all' });
    row.append(all);
  }
  row.append(el('span', 'small dim', several ? 'or say yes / no / yes to all' : 'or say yes / no'));
  card.append(row);
  current = null;              // the rest of the reply continues below the question
  questions[id] = card;
  talking();
  add(card);
  no.focus({ preventScroll: true }); // an Enter meant for the message box must not approve it
}
function endQuestion(id, value) {
  const card = questions[id];
  if (!card) return;
  delete questions[id];
  card.querySelector('.actions').replaceWith(el('div', value ? 'small ok' : 'small dim', value ? 'Yes: doing it' : 'Not done'));
  card.removeAttribute('role');
}

// ---------- learning drawer ----------
function renderLearning(ev) {
  dataDir = ev.dir;
  const s = ev.stats;
  $('stats').replaceChildren(...[['Requests', s.turns], ['Failed', s.failed], ['Downvoted', s.downvoted], ['Lessons', s.lessons]]
    .map(([label, n]) => { const d = el('div', 'stat'); d.append(el('b', null, n), label); return d; }));
  $('lessons').replaceChildren(...(ev.lessons.length ? ev.lessons.map(l => {
    const item = el('div', 'item');
    const row = el('div', 'row');
    const del = el('button', 'ghost small', 'Remove');
    del.type = 'button';
    del.onclick = () => window.jarvis.send({ cmd: 'delete_lesson', id: l.id });
    row.append(el('span', null, l.text), del);
    item.append(row);
    if (l.prompt) item.append(el('span', 'small dim', `From: “${l.prompt}”`));
    return item;
  }) : [el('p', 'small dim', 'Nothing yet. Say “Jarvis, remember that …”, add one above, or 👎 a reply.')]));
  $('notes').replaceChildren(...((ev.notes || []).length ? ev.notes.map(n => {
    const item = el('div', 'item');
    const row = el('div', 'row');
    const del = el('button', 'ghost small', 'Remove');
    del.type = 'button';
    del.onclick = () => window.jarvis.send({ cmd: 'delete_note', id: n.id });
    row.append(el('span', null, n.text), del);
    item.append(row);
    return item;
  }) : [el('p', 'small dim', 'Nothing yet. A note comes ten minutes after your last request, or when you say “we\'re done with this”.')]));
  $('tokens').replaceChildren(...(ev.tokens || []).map(([period, models]) => {
    const n = x => x.toLocaleString('en-US');
    const sum = list => list.reduce((a, b) => a + b, 0);
    const item = el('div', 'item');
    const row = el('div', 'row');
    row.append(el('span', null, period), el('b', null, n(sum(Object.values(models).flat()))));
    item.append(row, ...Object.entries(models).sort((a, b) => sum(b[1]) - sum(a[1]))
      .map(([model, [fresh, reused, written]]) => el('span', 'small dim', `${model}: ${n(fresh)} new · ${n(reused)} reused · ${n(written)} written`)));
    return item;
  }));
  const p = ev.profile || { heard: 0, moods: {} };
  const moods = Object.entries(p.moods).sort((a, b) => b[1] - a[1]).map(([m, n]) => `${m} ${n}`).join(' · ');
  const info = el('div', 'item');
  const row = el('div', 'row');
  const reset = el('button', 'ghost small', 'Reset');
  reset.type = 'button';
  reset.onclick = () => window.jarvis.send({ cmd: 'reset_profile' });
  row.append(el('span', null, p.ready ? `Knows your normal voice (${p.heard} requests heard)`
    : `Learning your normal voice: ${p.heard} of 8 requests. Until then it goes by your words.`), reset);
  info.append(row, el('span', 'small dim', moods ? `Moods so far: ${moods}` : 'No requests yet.'));
  $('profile').replaceChildren(info);
  $('failures').replaceChildren(...(ev.failures.length ? ev.failures.map(f => {
    const item = el('div', 'item');
    const row = el('div', 'row');
    row.append(el('span', 'q', f.prompt));
    const tags = el('span', 'inline');
    for (const t of [...(f.flags || []), ...(f.outcome !== 'ok' ? [f.outcome] : []), ...(f.rating < 0 ? ['downvoted'] : [])])
      tags.append(el('span', t === 'failed' || t === 'downvoted' ? 'tag red' : 'tag', FLAG_TEXT[t] || t));
    row.append(tags);
    item.append(row, el('span', 'a', f.reply || '(no reply)'));
    if (f.correction) item.append(el('span', 'small ok', `Lesson: ${f.correction}`));
    else {
      const form = el('form', 'inline');
      const input = el('input');
      input.placeholder = 'What should it have done?';
      const btn = el('button', null, 'Teach');
      form.append(input, btn);
      form.onsubmit = e => { e.preventDefault(); if (input.value.trim()) window.jarvis.send({ cmd: 'feedback', id: f.id, rating: -1, correction: input.value.trim() }); };
      item.append(form);
    }
    return item;
  }) : [el('p', 'small dim', 'No failures logged. Anything that errors, gets interrupted or downvoted shows up here.')]));
}
$('learnBtn').onclick = () => {
  const open = !$('drawer').classList.contains('open');
  $('drawer').classList.toggle('open', open);
  if (open) window.jarvis.send({ cmd: 'learning' });
};
$('closeDrawer').onclick = () => $('drawer').classList.remove('open');
$('lessonForm').onsubmit = e => {
  e.preventDefault();
  const text = $('lessonInput').value.trim();
  if (text) { window.jarvis.send({ cmd: 'add_lesson', text }); $('lessonInput').value = ''; }
};
$('exportBtn').onclick = () => { $('exportInfo').textContent = 'Exporting…'; window.jarvis.send({ cmd: 'export' }); };
$('openData').onclick = () => dataDir && window.jarvis.openPath(dataDir);

// ---------- controls ----------
$('brainSeg').onclick = e => {
  const b = e.target.closest('button');
  if (b && !b.disabled && b.dataset.brain !== brain) window.jarvis.send({ cmd: 'brain', value: b.dataset.brain });
};
$('micBtn').onclick = () => window.jarvis.send({ cmd: 'mute', value: !muted });
$('setupBtn').onclick = () => window.jarvis.openSetup();
$('orbWrap').onclick = () => window.jarvis.send({ cmd: 'hotkey' });
$('orbWrap').onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); window.jarvis.send({ cmd: 'hotkey' }); } };
$('input').oninput = () => setStatus(state, $('stateText').textContent);
$('composer').onsubmit = e => {
  e.preventDefault();
  const text = $('input').value.trim();
  if (!text) { if (state === 'thinking' || state === 'speaking') window.jarvis.send({ cmd: 'interrupt' }); return; }
  window.jarvis.send({ cmd: 'text', text });
  $('input').value = '';
};
document.addEventListener('keydown', e => { if (e.key === 'Escape') $('drawer').classList.remove('open'); });

// ---------- engine events ----------
window.jarvis.on(ev => {
  switch (ev.type) {
    case 'status': setStatus(ev.state, ev.text); if (ev.state !== 'error') banner(''); break;
    case 'level': if (state === 'awake' || state === 'idle') orb.setLevel(ev.v); break;
    case 'ready': setBrain(ev.brain, ev.available, ev.models); banner(''); showName(ev.name); break;
    case 'brain': if (ev.brain !== brain) add(el('div', 'msg note', `Brain: ${{ claude: 'Claude', local: 'local model', api: 'API model' }[ev.brain]}${ev.models?.[ev.brain] ? ` (${ev.models[ev.brain]})` : ''}`)); setBrain(ev.brain, ev.available, ev.models); break;
    case 'muted': setMuted(ev.value); break;
    case 'focus': showFocus(ev); break;
    case 'update': showUpdate(ev.version, true); break;
    case 'updating': if (ev.error || ev.percent === 100) add(el('div', 'msg note', ev.error ? `Not updated: ${ev.error}` : 'Installing the update. Jarvis closes and opens again by itself.')); break;
    case 'note': add(el('div', 'msg note', ev.text)); break;
    case 'transcript': if (current) endReply(current.id); addUser(ev.text); break;
    case 'reply': addReply(ev.id, ev.text); break;
    case 'tool': addTool(ev); break;
    case 'tool_result': toolResult(ev); break;
    case 'reply_end': endReply(ev.id, ev.outcome, ev.flags); break;
    case 'confirm': addQuestion(ev.id, ev.action, ev.all); break;
    case 'confirm_end': endQuestion(ev.id, ev.value); break;
    case 'learning': renderLearning(ev); break;
    case 'exported':
      dataDir = ev.dir.replace(/[\\/]training$/, '');
      $('exportInfo').textContent = `Saved ${ev.sft} training examples, ${ev.preferences} preference pairs and ${ev.failures} failures to ${ev.dir}`;
      break;
    case 'engine_exit':
      setStatus('error', 'The engine stopped.');
      banner(`Jarvis's engine stopped (code ${ev.code}). <button type="button" id="restartBtn">Restart</button>`);
      $('restartBtn').onclick = () => { banner(''); setStatus('loading', 'Restarting…'); window.jarvis.send({ cmd: 'restart' }); };
      break;
  }
});

// the name the user gave the assistant, in the header and the empty-chat hint
function showName(name) {
  if (!name) return;
  document.getElementById('wakeName').textContent = name;
  document.getElementById('brandName').textContent = name.toUpperCase();
  document.title = name;
}
// first-run ideas in the empty chat: one click sends them like typed text
$('suggest').onclick = e => {
  const b = e.target.closest('button');
  if (b) window.jarvis.send({ cmd: 'text', text: b.textContent });
};
// the one app Jarvis works in, or everything
function showFocus({ name, apps }) {
  const option = (value, text) => Object.assign(el('option', null, text), { value });
  $('focusSel').replaceChildren(option('', 'Everything'), ...[...new Set([...(name ? [name] : []), ...apps])].map(a => option(a, `Only ${a}`)));
  $('focusSel').value = name;
  $('focusRow').classList.toggle('on', !!name);
  $('focusRow').hidden = false;
}
$('focusSel').onchange = e => window.jarvis.send({ cmd: 'focus', value: e.target.value });
$('focusSel').onpointerenter = () => { if (document.activeElement !== $('focusSel')) window.jarvis.send({ cmd: 'focus' }); }; // what is open now, before it is clicked
function showUpdate(version, tell) {
  $('setupBtn').classList.add('has-update');
  $('setupBtn').title = `Settings: version ${version} is out`;
  $('setupBtn').setAttribute('aria-label', $('setupBtn').title);
  if (tell) add(el('div', 'msg note', `Version ${version} is out. Open Settings to update.`));
}
window.jarvis.invoke('state').then(s => {
  if (s.update) showUpdate(s.update);
  if (s.ready) { setBrain(s.brain, s.ready.available, s.ready.models); showName(s.ready.name); }
  if (s.focus) showFocus(s.focus);
  if (s.status) setStatus(s.status.state, s.status.text);
  setMuted(!!s.muted);
});
