// 사무실 화면의 버튼과 창. 앱과는 adapter 로만 이야기한다(README 참고).
import { OfficeScene, screenLines, PLAN } from './scene.js';
import { normalizePatch, describePatch, applyPatch, edgeKey, REWARD_MIN, REWARD_MAX } from './circuit.js';
import { RULE_LIMITS, validateRules } from './review.js';
import { mountBrain } from './brain.js';

function h(tag, props = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (k in el && k !== 'list') el[k] = v;
    else el.setAttribute(k, v);
  }
  el.append(...kids.filter((x) => x !== null && x !== undefined));
  return el;
}
const pct = (v) => (Number.isFinite(v) ? `${v > 0 ? '+' : ''}${v.toFixed(2)}%` : '성적 없음');
const sign = (v) => (v > 0 ? `+${v}` : `${v}`);
const clock = (ms) => {
  const s = Math.max(0, Math.ceil(ms / 1000));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
};
const STATUS = { working: '근무 중', testing: '시험 중', empty: '빈자리' };

// plan 은 자리 배치(scene.js 의 PLAN 모양), onpick 은 직원의 창을 열고 닫을 때 부르는 함수다. 둘 다 없어도 된다.
export function mountOffice(host, adapter, { plan = PLAN, onpick = () => {} } = {}) {
  const COUNT = plan.wide.flat().filter((s) => s !== null).length;
  const moods = new Map();
  let follow = false, watched = null, talk = null, picked = null;
  let state = { workers: [], rules: null, nextReviewAt: null, notice: null };
  let panel = null; // { kind: 'brain' | 'screen', seat, ... }
  let firing = new Set();
  const can = (name) => typeof adapter[name] === 'function';
  const workerAt = (seat) => state.workers.find((w) => w.seat === seat) ?? { seat, status: 'empty' };

  const view = h('div', { className: 'bo-view' });
  const labels = h('div', { className: 'bo-labels' });
  const notice = h('p', { className: 'bo-notice', hidden: true });
  const toast = h('p', { className: 'bo-toast', role: 'status' });
  const side = h('aside', { className: 'bo-panel', hidden: true });
  const gunBtn = h('button', { type: 'button', onclick: () => arm(!scene.armed) }, '총 꺼내기');
  const enterBtn = h('button', { type: 'button', className: 'bo-primary', onclick: () => enter() }, '사무실로 들어가기');
  const leaveBtn = h('button', { type: 'button', onclick: () => leave() }, '위에서 보기');
  const rulesBtn = h('button', { type: 'button', onclick: () => openRules() }, '성과 점검 설정');
  const followBtn = h('button', { type: 'button', onclick: () => setFollow(!follow) }, '따라가기');
  const sound = makeSound();
  const soundBtn = h('button', { type: 'button', onclick: () => { sound.turn(!sound.on); soundBtn.textContent = sound.on ? '소리 끄기' : '소리 켜기'; if (sound.on) sound.arrive(); } }, sound.on ? '소리 끄기' : '소리 켜기');
  const stampEl = h('span', { className: 'bo-stamp', hidden: true });
  const review = h('span', { className: 'bo-review' });
  const bar = h('div', { className: 'bo-bar' }, enterBtn, leaveBtn, followBtn, gunBtn, rulesBtn, soundBtn, stampEl, review);
  const bubble = h('p', { className: 'bo-bubble', hidden: true });
  const hint = h('p', { className: 'bo-hint' });
  const pad = h('div', { className: 'bo-pad' }, ...[['f', '▲', '앞으로'], ['l', '◀', '왼쪽으로'], ['b', '▼', '뒤로'], ['r', '▶', '오른쪽으로']].map(([key, icon, name]) => {
    const up = () => scene.press(key, false);
    return h('button', { type: 'button', className: `bo-pad-${key}`, 'aria-label': name, onpointerdown: () => scene.press(key, true), onpointerup: up, onpointerleave: up, onpointercancel: up }, icon);
  }));
  const root = h('section', { className: 'bo-root', 'aria-label': '브레인 트레이딩 사무실' }, bar, notice, h('div', { className: 'bo-stage' }, view, labels, hint, pad, toast, side));
  host.append(root);

  let scene;
  const isTall = () => host.clientWidth < 560;
  let tall = isTall();
  const build = () => new OfficeScene(view, {
    enter, near: onNear, shoot, frame: placeLabels, thud: () => sound.thud(), arrive: () => sound.arrive(), moved: () => { if (follow) setFollow(false); },
    head: (seat) => { if (workerAt(seat).status !== 'empty') openWorker(seat); },
    monitor: (seat) => openScreen(seat),
  }, plan, tall);
  try {
    scene = build();
  } catch (err) {
    root.replaceChildren(h('p', { className: 'bo-notice' }, '이 브라우저에서는 3D 화면(WebGL)을 켤 수 없습니다.'));
    console.error(err);
    return { failed: true, destroy: () => root.remove() };
  }

  const tags = Array.from({ length: COUNT }, (_, seat) => {
    const name = h('b');
    const role = h('i');
    const info = h('span');
    const btn = h('button', { type: 'button', onclick: () => clickTag(seat) }, name, role, info);
    const li = h('div', { className: 'bo-tag' }, btn);
    labels.append(li);
    return { li, name, role, info, btn };
  });
  labels.append(bubble);
  // 폭이 휴대폰만큼 좁아지거나 다시 넓어지면 자리 배치를 바꿔 새로 그린다.
  const shape = new ResizeObserver(() => {
    if (isTall() === tall || !host.clientWidth) return;
    tall = isTall();
    leave();
    scene.dispose();
    scene = build();
    if (lastBoard) scene.board(lastBoard);
    mode();
    render();
  });
  shape.observe(host);
  let lastBoard = null;

  let toastTimer;
  function say(text) {
    toast.textContent = text;
    toast.classList.add('on');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toast.classList.remove('on'), 5000);
  }
  async function call(name, ...args) {
    if (!can(name)) { say('이 기능은 아직 앱과 연결되지 않았습니다'); return { ok: false }; }
    try {
      return { ok: true, value: await adapter[name](...args) };
    } catch (err) {
      say(err?.message || '앱이 요청을 처리하지 못했습니다');
      return { ok: false };
    }
  }

  function mode() {
    const inside = scene.mode === 'inside';
    enterBtn.hidden = inside;
    leaveBtn.hidden = gunBtn.hidden = !inside;
    pad.hidden = !inside;
    followBtn.setAttribute('aria-pressed', follow);
    gunBtn.textContent = scene.armed ? '총 넣기' : '총 꺼내기';
    gunBtn.setAttribute('aria-pressed', scene.armed);
    root.classList.toggle('bo-armed', scene.armed);
    hint.textContent = !inside ? '사무실을 클릭하면 안으로 들어갑니다'
      : scene.armed ? '직원을 클릭하면 총을 쏩니다. 맞은 직원은 해고됩니다'
        : 'WASD로 걷기 · 끌어서 둘러보기 · 머리를 클릭하면 뇌 회로 · 컴퓨터에 다가가면 화면';
  }
  function enter(seat) { scene.enter(seat); mode(); }
  function leave() { follow = false; close(); scene.leave(); mode(); }
  function setFollow(v) {
    follow = v;
    if (v) { close(); scene.setArmed(false); if (watched !== null) scene.watch(watched); else scene.enter(); }
    mode();
  }
  function arm(v) { if (v && !scene.armed) sound.load(); if (v) { follow = false; close(); } scene.setArmed(v); mode(); }
  function close() { panel?.big?.destroy(); panel = null; shown = ''; side.hidden = true; side.replaceChildren(); choose(null); }
  let shown = '';
  function choose(seat) { if (picked === seat) return; picked = seat; onpick(seat); }
  function openWorker(seat) {
    const w = workerAt(seat);
    if (w.kind !== 'staff') openBrain(seat);
    else if (w.opens === 'rules') openRules();
    else openScreen(seat);
  }
  function clickTag(seat) {
    if (scene.mode === 'overview') enter(seat);
    else if (scene.armed) shoot(seat);
    else if (workerAt(seat).status !== 'empty') openWorker(seat);
    else openScreen(seat);
  }
  function onNear(seat) {
    if (panel && panel.kind !== 'screen') return;
    if (seat === null) { if (panel?.auto) close(); } else if (!scene.armed) openScreen(seat, true);
  }

  async function shoot(seat, point) {
    const w = workerAt(seat);
    if (w.status === 'empty' || firing.has(seat)) return;
    if (w.kind === 'staff') { say('정해진 규칙대로 일하는 직원이라 내보낼 수 없습니다'); return; }
    if (!can('dismiss')) { say('해고 기능이 아직 앱과 연결되지 않았습니다'); return; }
    firing.add(seat);
    sound.shot();
    await scene.poof(seat, point);
    const r = await call('dismiss', w.id);
    if (r.ok) say(`${w.name} 직원의 자리가 비었습니다. 시험을 본 다음 초파리가 들어옵니다`);
    else scene.restore(seat);
    firing.delete(seat);
    if (r.ok) { render(); await hire(seat); }
  }
  async function hire(seat) { if (workerAt(seat).status === 'empty' && !workerAt(seat).pending) await call('startTest', seat); }

  function show(title, ...body) {
    side.replaceChildren(h('header', {}, h('h3', {}, title), h('button', { type: 'button', 'aria-label': '닫기', onclick: close }, '✕')), ...body.filter(Boolean));
    side.hidden = false;
  }

  function openScreen(seat, auto = false) { panel = { kind: 'screen', seat, auto }; shown = ''; if (!auto) choose(seat); renderScreen(); }
  function renderScreen() {
    const w = workerAt(panel.seat);
    const s = screenLines(w);
    const now = JSON.stringify([w.id, w.status, s]);
    if (now === shown) return;
    shown = now;
    show(w.status === 'empty' ? `${w.role ?? `${panel.seat + 1}번`} 자리` : `${w.name}의 컴퓨터`,
      h('p', { className: 'bo-screen-title' }, s.title),
      ...(s.lines ?? []).map((l) => h('p', {}, l)),
      s.more?.length ? h('h4', {}, s.moreTitle ?? '최근 기록') : null,
      ...(s.more ?? []).map((l) => h('p', { className: 'bo-more' }, l)),
      w.screen?.source ? h('p', { className: 'bo-sub' }, `출처: ${w.screen.source}`) : null,
      w.screen?.updatedAt ? h('p', { className: 'bo-sub' }, `받은 시각: ${new Date(w.screen.updatedAt).toLocaleTimeString('ko-KR')}`) : null,
      w.status === 'empty' && !w.pending ? h('button', { type: 'button', className: 'bo-primary', onclick: () => hire(panel.seat) }, '새 지원자 시험 시작') : null);
  }

  function openBrain(seat) {
    const w = workerAt(seat);
    choose(seat);
    if (!w.circuit) { panel = { kind: 'brain', seat }; show(`${w.name}의 뇌 회로`, h('p', {}, '앱에서 받은 회로 데이터가 없습니다.')); return; }
    panel?.big?.destroy();
    panel = { kind: 'brain', seat, id: w.id, view: h('div', { className: 'bo-brain', role: 'img', 'aria-label': '실제 초파리 뇌. 끌면 돌아갑니다' }), draft: { rewards: {}, edges: [] }, edge: null, log: [], busy: false };
    renderBrain();
    const mine = panel;
    mountBrain(mine.view).then((big) => {
      if (panel !== mine) { big.destroy(); return; }
      mine.big = big;
      mine.view.append(h('small', {}, `실제 초파리 뇌(Janelia Male CNS) · 신경 자리 ${big.neurons.toLocaleString()}개 · 가지 모양 ${big.shapes}개`));
      lightSvg();
    }).catch((err) => { console.warn(err); mine.view.remove(); });
  }

  function setDraft(patch) {
    const c = workerAt(panel.seat).circuit;
    const edges = new Map(panel.draft.edges.map((e) => [edgeKey(e), e]));
    for (const e of patch.edges ?? []) edges.set(edgeKey(e), e);
    panel.draft = normalizePatch(c, { rewards: { ...panel.draft.rewards, ...patch.rewards }, edges: [...edges.values()] }).patch;
    renderChanges();
  }

  function renderBrain() {
    const w = workerAt(panel.seat);
    const c = w.circuit;
    const drafted = applyPatch(c, panel.draft);
    panel.svg = brainSvg(c);
    panel.changes = h('div', { className: 'bo-changes', 'aria-live': 'polite' });
    panel.weight = h('div');
    const rewards = drafted.rewards.map((r) => {
      const out = h('output', {}, sign(r.level));
      return h('label', { className: 'bo-row' }, h('span', {}, r.label),
        h('input', { type: 'range', min: REWARD_MIN, max: REWARD_MAX, step: 1, value: r.level, oninput: (e) => { const v = Number(e.target.value); out.textContent = sign(v); setDraft({ rewards: { [r.action]: v } }); } }), out);
    });
    const input = h('textarea', { rows: 2, placeholder: '예: 손실을 더 싫어하게 하고 뉴스는 덜 믿게 해 줘', 'aria-label': 'AI에게 회로 설계 부탁하기', disabled: !can('designCircuit') });
    const send = h('button', { type: 'submit', disabled: !can('designCircuit') || panel.busy }, panel.busy ? '설계 중…' : '설계 부탁');
    const form = h('form', { onsubmit: (e) => { e.preventDefault(); design(input.value.trim()); } }, input, send);
    input.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); } });
    show(`${w.name}의 뇌 회로`,
      h('p', { className: 'bo-sub' }, w.activity ? `${w.about ?? '빛나는 곳이 지금 켜진 회로입니다.'} 선을 누르면 세기를 바꿀 수 있습니다.` : '지금 켜진 회로 데이터가 없습니다. 선을 누르면 세기를 바꿀 수 있습니다.'),
      panel.view, h('h4', {}, '이 직원이 쓰는 회로'), panel.svg.el, panel.weight,
      h('h4', {}, '행동에 따른 보상'), ...rewards,
      h('h4', {}, 'AI에게 말로 설계하기'),
      ...panel.log.map((m) => h('p', { className: `bo-chat bo-${m.who}` }, m.text)),
      can('designCircuit') ? null : h('p', { className: 'bo-sub' }, 'AI가 아직 앱과 연결되지 않았습니다.'),
      form, panel.changes);
    renderWeight();
    renderChanges();
    lightSvg();
  }

  function renderWeight() {
    const c = applyPatch(workerAt(panel.seat).circuit, panel.draft);
    const e = c.edges.find((x) => edgeKey(x) === panel.edge);
    panel.weight.replaceChildren();
    if (!e) return;
    const name = (id) => c.nodes.find((n) => n.id === id)?.label ?? id;
    const out = h('output', {}, sign(e.weight));
    panel.weight.append(h('label', { className: 'bo-row' }, h('span', {}, `${name(e.from)} → ${name(e.to)}`),
      h('input', { type: 'range', min: -1, max: 1, step: 0.05, value: e.weight, oninput: (ev) => { const v = Number(ev.target.value); out.textContent = sign(v); setDraft({ edges: [{ from: e.from, to: e.to, weight: v }] }); } }), out));
  }

  function renderChanges() {
    const w = workerAt(panel.seat);
    const list = describePatch(w.circuit, panel.draft);
    panel.changes.replaceChildren(...(list.length ? [
      h('h4', {}, '바뀔 내용'),
      h('ul', {}, ...list.map((d) => h('li', {}, `${d.what}: ${sign(d.from)} → ${sign(d.to)}`))),
      h('div', { className: 'bo-actions' },
        h('button', { type: 'button', className: 'bo-primary', onclick: save, disabled: !can('applyCircuit') }, '이대로 적용'),
        h('button', { type: 'button', onclick: () => { panel.draft = { rewards: {}, edges: [] }; renderBrain(); } }, '되돌리기')),
      can('applyCircuit') ? '' : h('p', { className: 'bo-sub' }, '회로 저장이 아직 앱과 연결되지 않았습니다.'),
    ] : []));
  }

  async function design(text) {
    if (!text || panel.busy) return;
    const mine = panel;
    mine.log.push({ who: 'me', text });
    mine.busy = true;
    renderBrain();
    const r = await call('designCircuit', mine.id, text);
    mine.busy = false;
    if (panel !== mine) return;
    if (r.ok) {
      const { patch, rejected } = normalizePatch(workerAt(mine.seat).circuit, r.value?.patch);
      const empty = !Object.keys(patch.rewards).length && !patch.edges.length;
      mine.log.push({ who: 'ai', text: r.value?.message || (empty ? '바꿀 곳을 찾지 못했습니다.' : '아래처럼 바꾸면 됩니다. 확인하고 적용해 주세요.') });
      if (rejected.length) mine.log.push({ who: 'ai', text: `이 회로에 없어서 뺀 항목이 있습니다. ${rejected.join(', ')}` });
      setDraft(patch);
    }
    renderBrain();
  }

  async function save() {
    const mine = panel;
    const r = await call('applyCircuit', mine.id, mine.draft);
    if (!r.ok) return;
    say('회로를 바꿨습니다');
    if (panel === mine) { mine.draft = { rewards: {}, edges: [] }; renderBrain(); }
  }

  function brainSvg(c) {
    const NS = 'http://www.w3.org/2000/svg';
    const s = (tag, attrs) => { const el = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v); return el; };
    const col = { input: 74, relay: 180, output: 286 };
    const pos = new Map();
    const groups = Object.keys(col).map((k) => c.nodes.filter((n) => (col[n.kind] ? n.kind : 'relay') === k));
    const H = Math.max(200, ...groups.map((g) => g.length * 30));
    groups.forEach((g, gi) => g.forEach((n, i) => pos.set(n.id, [Object.values(col)[gi], ((i + 0.5) / g.length) * H])));
    const el = s('svg', { viewBox: `0 -12 360 ${H + 12}`, class: 'bo-svg', role: 'group', 'aria-label': '뇌 회로' });
    const lines = [];
    const dots = new Map();
    for (const e of c.edges) {
      if (!pos.has(e.from) || !pos.has(e.to)) continue;
      const [x1, y1] = pos.get(e.from);
      const [x2, y2] = pos.get(e.to);
      const line = s('line', { x1, y1, x2, y2 });
      const hit = s('line', { x1, y1, x2, y2, class: 'hit', tabindex: 0, role: 'button', 'aria-label': `${c.nodes.find((n) => n.id === e.from).label}에서 ${c.nodes.find((n) => n.id === e.to).label} 연결` });
      const choose = () => { panel.edge = edgeKey(e); renderWeight(); lightSvg(); };
      hit.addEventListener('click', choose);
      hit.addEventListener('keydown', (ev) => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); choose(); } });
      el.append(line, hit);
      lines.push({ line, key: edgeKey(e), from: e.from, to: e.to });
    }
    for (const n of c.nodes) {
      const [x, y] = pos.get(n.id);
      const dot = s('circle', { cx: x, cy: y, r: 6 });
      const left = x < 100;
      const text = s('text', { x: x === 180 ? 180 : left ? x - 11 : x + 11, y: x === 180 ? y - 10 : y + 4, 'text-anchor': x === 180 ? 'middle' : left ? 'end' : 'start' });
      text.textContent = n.label;
      el.append(dot, text);
      dots.set(n.id, dot);
    }
    return { el, lines, dots };
  }

  function lightSvg() {
    const w = workerAt(panel.seat);
    const c = applyPatch(w.circuit, panel.draft);
    const level = (id) => Math.min(1, Math.max(0, Number(w.activity?.[id]) || 0));
    panel.big?.set(w.circuit, w.activity, w.opinion);
    for (const [id, dot] of panel.svg.dots) dot.style.setProperty('--on', level(id));
    for (const l of panel.svg.lines) {
      const weight = c.edges.find((e) => edgeKey(e) === l.key)?.weight ?? 0;
      l.line.style.setProperty('--on', Math.min(level(l.from), level(l.to)));
      l.line.style.strokeWidth = 1 + Math.abs(weight) * 3;
      l.line.classList.toggle('neg', weight < 0);
      l.line.classList.toggle('sel', panel.edge === l.key);
    }
  }

  function openRules() {
    if (!state.rules) { say('성과 점검이 아직 앱과 연결되지 않았습니다'); return; }
    choose(null);
    panel = { kind: 'rules' };
    const field = (key, label, unit) => h('label', { className: 'bo-row' }, h('span', {}, label),
      h('input', { type: 'number', name: key, value: state.rules[key], ...RULE_LIMITS[key], required: true }), h('output', {}, unit));
    show('성과 점검 설정',
      h('p', {}, '정한 시간마다 성적을 확인해, 기준보다 나쁜 직원 중 가장 나쁜 한 명을 시험을 통과한 지원자로 바꿉니다.'),
      h('form', { onsubmit: async (e) => {
        e.preventDefault();
        const rules = Object.fromEntries(Object.keys(RULE_LIMITS).map((k) => [k, Number(e.target.elements[k].value)]));
        if (validateRules(rules).length) { say('숫자를 다시 확인해 주세요'); return; }
        if ((await call('saveRules', rules)).ok) { say('점검 기준을 저장했습니다'); if (panel?.kind === 'rules') close(); }
      } },
      field('everyMinutes', '점검 간격', '분'), field('minReturnPct', '최소 수익률', '%'), field('minTrades', '평가에 필요한 거래', '건'),
      h('button', { type: 'submit', className: 'bo-primary', disabled: !can('saveRules') }, '저장')),
    Number.isFinite(state.nextReviewAt) && can('stopRules') ? h('button', { type: 'button', onclick: async () => { if ((await call('stopRules')).ok) { say('성과 점검을 껐습니다'); if (panel?.kind === 'rules') close(); } } }, '점검 끄기') : null);
  }

  function placeLabels() {
    tags.forEach((t, i) => {
      const p = scene.labelAt(i);
      t.li.hidden = !p;
      if (p) t.li.style.transform = `translate(${p.x}px, ${p.y}px) translate(-50%, -100%)`;
      if (talk?.seat === i) {
        bubble.hidden = !p;
        if (p) {
          const half = bubble.offsetWidth / 2 + 8;
          const x = Math.min(Math.max(p.x, half), Math.max(half, labels.clientWidth - half));
          bubble.style.transform = `translate(${x}px, ${Math.max(p.y - t.li.offsetHeight - 8, bubble.offsetHeight + 4)}px) translate(-50%, -100%)`;
        }
      }
    });
    if (!talk) bubble.hidden = true;
  }

  function renderClocks() {
    tags.forEach((t, i) => {
      const w = workerAt(i);
      const set = (el, v) => { if (el.textContent !== v) el.textContent = v; };
      set(t.name, w.status === 'empty' ? '공석' : w.name);
      const m = w.kind === 'staff' ? { word: w.note ?? '', cls: w.busy ? 'work' : '' } : moods.get(i);
      set(t.role, w.role ?? '');
      set(t.info, w.status === 'working' ? (w.kind === 'staff' ? m.word : m && !Number.isFinite(w.stats?.returnPct) ? '' : pct(w.stats?.returnPct))
        : w.status === 'testing' ? `시험 중${Number.isFinite(w.testEndsAt) ? ` ${clock(w.testEndsAt - Date.now())}` : ''}` : w.pending ?? '');
      t.li.dataset.status = w.status;
      t.li.dataset.mood = w.status === 'working' ? m?.cls ?? '' : '';
      t.li.classList.toggle('staff', w.kind === 'staff');
      t.li.classList.toggle('picked', picked === i);
      t.li.classList.toggle('bad', w.stats?.returnPct < 0 && w.status === 'working');
      t.btn.title = [w.role, m?.word || STATUS[w.status]].filter(Boolean).join(' · ');
    });
    review.textContent = Number.isFinite(state.nextReviewAt) ? `다음 점검까지 ${clock(state.nextReviewAt - Date.now())}` : state.rules ? '성과 점검 꺼짐' : '성과 점검 연결 안 됨';
  }

  function render() {
    // 총에 맞는 장면이 끝나기 전에는 그 자리를 새로 그리지 않는다.
    if (!firing.size) scene.setWorkers(state.workers);
    notice.hidden = !state.notice;
    notice.textContent = state.notice ?? '';
    renderClocks();
    if (panel?.kind === 'screen') renderScreen();
    else if (panel?.kind === 'brain') {
      const w = workerAt(panel.seat);
      if (panel.id && (w.id !== panel.id || !w.circuit)) { close(); say('이 자리의 직원이 바뀌어 회로 창을 닫았습니다'); }
      else if (panel.svg) lightSvg();
    }
  }

  const stop = adapter.subscribe((next) => { state = { ...state, ...next }; render(); });
  const timer = setInterval(renderClocks, 500);
  mode();
  render();
  return {
    enter, leave, openRules, open: openWorker,
    sound,
    // 앱이 판단 과정을 한 자리씩 보여 줄 때 쓰는 것들.
    mood(seat, word, cls = '') { moods.set(seat, { word, cls }); renderClocks(); },
    speak(seat, text) { sound.word(seat); talk = { seat }; bubble.replaceChildren(h('b', {}, workerAt(seat).name ?? ''), text); placeLabels(); },
    hush() { talk = null; bubble.hidden = true; },
    look(seat) { watched = seat; if (follow && seat !== null) scene.watch(seat); },
    board(b) { lastBoard = b; scene.board(b); },
    pass: (from, to, vote) => { sound.pass(vote); scene.pass(from, to, vote); },
    stamp(text, live = false) { stampEl.hidden = !text; stampEl.textContent = text; stampEl.classList.toggle('live', live); },
    destroy() { stop?.(); shape.disconnect(); clearInterval(timer); clearTimeout(toastTimer); scene.dispose(); root.remove(); },
  };
}

// 소리는 파일 없이 브라우저가 그때그때 만든다. 브라우저 규칙에 따라 화면을 한 번 누른 뒤부터 들린다.
function makeSound() {
  let ctx = null;
  const store = { get: () => { try { return localStorage.getItem('officeSound'); } catch { return null; } }, set: (v) => { try { localStorage.setItem('officeSound', v); } catch { /* 저장을 막은 브라우저 */ } } };
  const s = { on: store.get() !== 'off', played: [] };
  const ready = () => {
    if (!s.on || !globalThis.AudioContext || !(navigator.userActivation?.hasBeenActive ?? true)) return null;
    ctx ??= new AudioContext();
    if (ctx.state === 'suspended') ctx.resume();
    return ctx;
  };
  const env = (g, t, peak, len) => { g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(peak, t + 0.004); g.gain.exponentialRampToValueAtTime(0.0001, t + len); };
  const noise = (at, len, peak, type, from, to) => {
    const c = ctx, t = c.currentTime + at, n = Math.ceil(c.sampleRate * len), b = c.createBuffer(1, n, c.sampleRate), d = b.getChannelData(0);
    for (let i = 0; i < n; i++) d[i] = Math.random() * 2 - 1;
    const src = c.createBufferSource(), f = c.createBiquadFilter(), g = c.createGain();
    src.buffer = b; f.type = type; f.frequency.setValueAtTime(from, t); f.frequency.exponentialRampToValueAtTime(to, t + len); env(g, t, peak, len);
    src.connect(f).connect(g).connect(c.destination); src.start(t); src.stop(t + len);
  };
  const tone = (at, len, peak, from, to, type = 'sine') => {
    const c = ctx, t = c.currentTime + at, o = c.createOscillator(), g = c.createGain();
    o.type = type; o.frequency.setValueAtTime(from, t); o.frequency.exponentialRampToValueAtTime(to, t + len); env(g, t, peak, len);
    o.connect(g).connect(c.destination); o.start(t); o.stop(t + len);
  };
  const play = (name, make) => (...a) => { s.played.push(name); s.played.splice(0, s.played.length - 20); if (ready()) make(...a); };
  s.turn = (v) => { s.on = v; store.set(v ? 'on' : 'off'); };
  s.load = play('load', () => { noise(0, 0.04, 0.25, 'highpass', 3000, 1800); noise(0.12, 0.05, 0.3, 'highpass', 2200, 1200); });
  s.shot = play('shot', () => { noise(0, 0.28, 0.9, 'lowpass', 7000, 300); tone(0, 0.22, 0.7, 170, 42); noise(0.09, 0.3, 0.28, 'bandpass', 900, 260); noise(0.24, 0.5, 0.12, 'lowpass', 900, 160); });
  s.thud = play('thud', () => { tone(0, 0.2, 0.5, 96, 38); noise(0, 0.12, 0.22, 'lowpass', 500, 120); });
  s.arrive = play('arrive', () => { tone(0, 0.22, 0.12, 523, 523); tone(0.12, 0.3, 0.12, 784, 784); });
  s.word = play('word', (seat) => { const f = 250 + (seat * 47) % 260; for (let i = 0; i < 3; i++) tone(i * 0.07, 0.06, 0.035, f * (1 + (i % 2) * 0.12), f, 'triangle'); });
  s.pass = play('pass', (v) => tone(Math.random() * 0.25, 0.5, 0.02, v > 0 ? 440 : 330, v > 0 ? 880 : 180));
  return s;
}
