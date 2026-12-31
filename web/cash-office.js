// The room on the real-money page: web/office (3D) in place of the flat camera. Crew (crew.js) still plays one decision seat by seat; this file gives it the room
// and fills every desk. Voting seats show the network's own numbers for that decision, the other desks the app's own records. Nothing here is made up.
import { mountOffice } from '/office/src/office.js';

const PARTS = [
  { name: '후보', color: 0x35507f, seats: [0, 1] }, { name: '거시경제', color: 0x2f6a6a, seats: [2, 3] }, { name: '차트', color: 0x2d5f8a, seats: [5, 6] },
  { name: '논문·기술', color: 0x4d6b3c, seats: [11, 12, 13, 14] }, { name: '위험', color: 0x7a3f4c, seats: [7, 8] },
  { name: '공시', color: 0x7a6330, seats: [4] }, { name: '투자 원칙', color: 0x4f5a6b, seats: [9, 10] }, { name: '최종 판단', color: 0x8a6d1f, seats: [15] },
  { name: '자료', color: 0x2f6f63, seats: [16, 17] }, { name: '육성', color: 0x5a6f33, seats: [18, 19] }, { name: '주문·안전', color: 0x7a4a3c, seats: [20, 21] }, { name: '점검', color: 0x55517f, seats: [22, 23] },
];
const PLAN = {
  wide: [[0, 1, 2, 3, 5, 6], [11, 12, 13, 14, 7, 8], [4, 9, 10, 15, 16, 17], [18, 19, 20, 21, 22, 23]],
  tall: [[0, 1, 2, 3], [5, 6, 7, 8], [11, 12, 13, 14], [4, 9, 10, 15], [16, 17, 18, 19], [20, 21, 22, 23]],
  parts: PARTS,
  tallParts: [{ name: '후보·거시경제', color: 0x35507f, seats: [0, 1, 2, 3] }, { name: '차트·위험', color: 0x2d5f8a, seats: [5, 6, 7, 8] }, { name: '논문·기술', color: 0x4d6b3c, seats: [11, 12, 13, 14] },
    { name: '공시·원칙·판단', color: 0x7a6330, seats: [4, 9, 10, 15] }, { name: '자료·육성', color: 0x2f6f63, seats: [16, 17, 18, 19] }, { name: '주문·점검', color: 0x7a4a3c, seats: [20, 21, 22, 23] }],
  shirts: Array.from({ length: 24 }, (_, i) => PARTS.find((p) => p.seats.includes(i)).color),
};
const JUDGE = 15;
const WORD = (v) => (v > 0.45 ? '강하게 찬성' : v > 0.15 ? '찬성' : v < -0.45 ? '강하게 반대' : v < -0.15 ? '반대' : '어느 쪽도 아님');
const PRICES = '업비트, Yahoo Finance의 공개 종가';
const SOURCE = { filings: 'SEC Form 4 내부자 공시', rules: '앱이 산 것의 기록과 종가', stop: '앱이 산 것의 기록과 종가', forecast: 'Amazon Chronos-2 예측', judge: '다른 자리들의 의견' };
const act = (action, args) => CrewApi('/api/team', action, args);

let view = null, money = null, team = null, exam = null;       // the floor, the real book, the school, its last examination: all as the server told them
let now = { r: null, k: '' }, picked = null, big = '기다리는 중';
let cb = () => {}, moves = 0, line = Promise.resolve(), down = false;

const thought = () => (now.r && view ? view.thoughts.find((t) => t.at === now.r.at && t.key === now.r.key) : null);

// ---- the sixteen that vote ----
function worker(w, t) {
  if (w.status === 'empty') return w;
  if (!w.circuit) return { seat: w.seat, key: w.key, role: w.role, status: 'empty', pending: '다음 초파리 시험 중' };      // the desk stays empty until somebody has been taught and examined
  const c = t?.cells[w.key];
  const blank = c && !c.vote && !c.x.some(Boolean);      // nothing to look at: its cells idle and nobody hears it, so no light
  const order = view.workers.map((x) => x.key);
  const mine = now.k === w.key || now.k === 'all' || picked === w.seat;
  const said = c && (mine || now.k === 'judge' || order.indexOf(w.key) < order.indexOf(now.k));
  const lines = [];
  if (!c) lines.push(t ? `${t.name}: 이 초파리가 오기 전의 판단이라 의견이 없음` : '판단한 기록이 아직 없음');
  else if (blank) lines.push(`${t.name}: 볼 자료가 없어 의견을 내지 않음`);
  else if (!said) lines.push(`${t.name}: 차례를 기다리는 중`);
  else {
    lines.push(`${t.name}: ${WORD(c.vote)} (${c.vote.toFixed(2)})`);
    const i = c.x.reduce((best, v, j) => (Math.abs(v) > Math.abs(c.x[best]) ? j : best), 0);
    lines.push(Math.abs(c.x[i]) > 0.12 ? `가장 크게 본 것: ${w.inputs[i]} ${c.x[i] > 0 ? '높음' : '낮음'}` : '눈에 띄는 것이 없음');
  }
  lines.push(w.status === 'testing' ? '10분 시험 중 · 판단에서 빠져 있음' : !w.on ? '설정에서 꺼 둔 자리' : w.passes >= 3 ? '시험 세 번 통과' : `임시 · 시험 ${w.passes}번 통과`);
  if (Number.isFinite(w.share)) lines.push(`지난 시세에서 팀에 보탠 몫 ${crewPct(w.share)}`);
  const k = !said || blank ? 0 : mine ? 1 : 0.35;      // the one that thinks now is bright, those who spoke keep an afterglow
  return {
    ...w,
    busy: mine && !!c,
    opinion: c?.vote ?? 0,
    about: c && (blank ? `${t.name}에는 이 자리가 볼 자료가 없어 불이 꺼져 있습니다.` : `불빛은 ${t.at.slice(11, 16)} ${t.real ? '실제' : '연습'} 판단에서 ${crewJosa(t.name, '을', '를')} 볼 때 이 신경망이 계산한 값입니다.`),
    activity: c ? Object.fromEntries([...c.x.map((v, i) => [`i${i}`, k * Math.abs(v)]), ...c.h.map((v, j) => [`m${j}`, k * Math.abs(v)]), ['vote', k * Math.abs(c.vote)]]) : undefined,
    screen: {
      title: w.role, lines, source: c ? SOURCE[w.key] ?? PRICES : '', updatedAt: c ? Date.parse(t.at) : 0, series: c ? view.series[t.key] : [],
      moreTitle: '다른 종목을 볼 때', more: view.thoughts.filter((x) => x !== t && x.cells[w.key]).slice(0, 5).map((x) => `${x.name}: ${WORD(x.cells[w.key].vote)} (${x.cells[w.key].vote.toFixed(2)})`),
    },
  };
}

// ---- the desks that do not vote: work this app already does by fixed rules ----
const clock = (ms) => new Date(ms).toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit', hour12: false });
const ORDER = { DONE: '체결', PENDING: '체결 대기', SUBMITTING: '확인 중', UNKNOWN: '접수 확인 안 됨', REJECTED: '체결 안 됨' };
function staff() {
  const d = team, x = d?.step ?? {}, b = money?.book, y = d?.synergy, role = (k) => d?.seats.find((s) => s.key === k)?.role ?? '';
  const teaching = ['apply', 'mentor', 'class', 'practice', 'rotate'].includes(x.event), testing = ['exam', 'duel', 'papers'].includes(x.event);
  const rest = !d ? '연결 중' : !d.on && !d.busy ? '쉬는 중' : '대기';
  const next = d?.on ? (d.wait ? `다음 지원자까지 ${Math.ceil(d.wait / 60)}분` : '곧 다음 지원자를 부름') : '5분마다 뽑기를 꺼 둠';
  const names = d?.subjects ?? {}, evo = d?.evo;
  const best = [...(y?.pairs ?? [])].sort((p, q) => q[2] - p[2]);
  const pair = (p) => `${names[p[0]]} + ${names[p[1]]} ${crewPct(p[2])}`;
  const last = b?.orders[0], open = b?.orders.some((o) => ['PENDING', 'SUBMITTING'].includes(o.status));
  const seen = view.workers.filter((w) => w.stats).length;
  const one = (seat, name, title, busy, note, lines, more = {}) => ({ id: `staff-${seat}`, seat, kind: 'staff', status: 'working', name, busy, idle: !busy, note, screen: { title, lines: lines.filter(Boolean), ...more } });
  return [
    one(16, '시세 담당', '시세 받기', x.event === 'prices', x.event === 'prices' ? '받는 중' : rest,
      [x.event === 'prices' ? `${x.name} 받는 중 (${x.done}/${x.total})` : '새 종가를 기다리는 중', y && `계산에 쓴 마지막 종가: ${y.duel[1]}`], { source: PRICES, series: Object.values(view.series)[0] ?? [] }),
    one(17, '예측 담당', '5일 예측', x.event === 'forecast', x.event === 'forecast' ? '예측 중' : rest,
      [x.event === 'forecast' ? `예측 ${x.done}/${x.total}` : y ? (y.forecast ? '지난 차례의 예측이 모두 준비됨' : '예측이 덜 끝나 예측 없이 계산함') : '아직 만든 예측이 없음', '논문·기술 자리의 입력 두 개를 만듦'], { source: 'Amazon Chronos-2' }),
    one(18, '교육 담당', '새 초파리 교육', teaching, teaching ? '교육 중' : rest,
      [teaching ? `지원자 ${x.name} · ${role(x.seat)} 자리` : next, x.event === 'practice' && `${x.gen}번째 연습, ${x.tested.toLocaleString()}마리가 겨룸`, x.event === 'rotate' && `${x.desk} 자리에서 순환 근무`, d && `지금까지 ${d.applicants.toLocaleString()}마리 지원`]),
    one(19, '시험 담당', '초파리 시험', testing, testing ? '시험 중' : rest,
      [exam ? `${exam.name} ${exam.card.number}차 ${exam.card.passed ? '통과' : '탈락'} (${exam.at.slice(11, 16)})` : '본 시험이 아직 없음', exam && !exam.card.passed && `못 미친 기준: ${exam.card.rules.filter((r) => !r[1])[0][0]}`, evo && `지금 시험지: ${evo.papers.find((p) => p.lead).text}`, d && `1차 ${d.passes[0]} · 2차 ${d.passes[1]} · 3차 ${d.passes[2]}마리 통과`],
      evo ? { moreTitle: '겨루는 시험지 네 장', more: evo.papers.map((p) => `${p.lead ? '● ' : ''}${p.gen}대째 · ${p.text} · ${p.closes ? `새 시세 ${p.closes}번에 ${crewPct(p.gain)}` : '새 종가를 기다리는 중'}`) } : {}),
    one(20, '주문 담당', '실제 주문', !!open, open ? '주문 중' : money?.armed ? '대기' : '꺼짐',
      [money?.armed ? '실제 매매가 켜져 있음' : '실제 매매가 꺼져 있음', last ? `마지막 주문: ${last.name} ${last.side === 'BUY' ? '매수' : '매도'} ${ORDER[last.status]} (${last.at.slice(5, 16).replace('T', ' ')})` : '낸 주문이 없음', b && `앱이 산 것 ${b.held.length}건 보유`]),
    one(21, '한도 담당', '손실 한도', !!money?.armed, money?.armed ? '지켜보는 중' : '꺼짐',
      [money?.armed ? `하루 ${b.stop}% 잃으면 새 주문을 멈춤` : '매매가 꺼져 있어 지켜보지 않음', money?.armed && `오늘 ${crewPct(b.today / Math.max(1, b.equity - b.today))}`, '한 자산에 최대 20%, 한꺼번에 5개까지']),
    { ...one(22, '점검 담당', '성과 점검', false, view.nextReviewAt ? `${clock(view.nextReviewAt)} 점검` : '꺼짐',
      [view.nextReviewAt ? `${view.rules.everyMinutes}분마다 점검, 다음은 ${clock(view.nextReviewAt)}` : '점검을 켜지 않음', evo && (evo.closes ? `모의 계좌 ${crewPct(evo.gain)}, 고점에서 ${crewPct(evo.fall)}` : '모의 계좌: 새 종가를 기다리는 중'), evo && `학습 방식: ${evo.program}`, `성적이 나온 초파리 ${seen}마리`],
      evo ? { moreTitle: '스스로 고친 기록', more: evo.log.length ? evo.log.slice(-5).reverse().map((l) => `${l.day} ${l.text}`) : ['최고점을 새로 쓰면 시험지를 고치고, 고점에서 30% 내려오면 모두 바꿉니다. 아직 고친 적이 없습니다.'] } : {}) },
    one(23, '시너지 담당', '초파리들의 시너지', x.event === 'synergy', x.event === 'synergy' ? '계산 중' : rest,
      best.length ? [`가장 잘 맞음: ${pair(best[0])}`, `서로 깎음: ${pair(best.at(-1))}`, `팀 전체 ${crewPct(y.total)}`] : ['자리가 다 차면 계산함'], y ? { source: `${y.start}~${y.end} 지난 시세` } : {}),
  ];
}

function notice() {
  if (down) return '앱과 연결이 끊겼습니다. 아래는 마지막으로 받은 모습입니다.';
  const r = view.real, out = [];
  if (!r.armed) out.push('실제 매매는 꺼져 있습니다. 여기 보이는 판단으로 주문이 나가지 않습니다.');
  else if (!r.team) out.push(`지금 실제 돈은 ${r.n}판이 따로 매매합니다. 이 초파리들은 실제 주문에 참여하지 않습니다.`);
  else out.push('이 초파리들이 실제 돈을 매매하고 있습니다. 내보낸 초파리와 시험 중인 초파리는 판단에서 빠집니다.' + (r.follow ? '' : ' 자리 바꾸기를 꺼 두어 새로 온 초파리는 실제 매매에 들어가지 않습니다.'));
  if (view.battery) out.push('배터리가 30% 아래라 새 초파리 뽑기를 쉬고 있습니다.');
  else if (view.issue) out.push(view.issue);
  return out.join(' ');
}

function push() {
  if (!view) return;
  const t = thought();
  cb({ workers: [...view.workers.map((w) => worker(w, t)), ...staff()], rules: view.rules, nextReviewAt: view.nextReviewAt, notice: notice() });
}

// One change at a time, and an answer that was asked for before a change never covers it up.
function move(action, args) {
  const mine = line.then(async () => { moves++; try { view = await act(action, args); } finally { moves++; } push(); });
  line = mine.catch(() => {});
  return mine;
}

const adapter = {
  subscribe(fn) {
    cb = fn;
    let timer, done = false;
    const turn = async () => {
      if (!document.hidden) {
        const at = moves;
        try {
          const [got, cash] = await Promise.all([act('floor'), CrewApi('/api/cash', 'status')]);
          down = false;
          money = cash;
          if (at === moves && at % 2 === 0) view = got;
        } catch { down = true; }
        push();
      }
      if (!done) timer = setTimeout(turn, 4000);
    };
    turn();
    return () => { done = true; clearTimeout(timer); };
  },
  dismiss: (id) => move('dismiss', { id }),
  startTest: (seat) => move('hire', { seat }),
  applyCircuit: (id, patch) => move('circuit', { id, patch }),
  designCircuit: (id, text) => act('design', { id, text }),
  saveRules: (rules) => move('rules', { rules }),
  stopRules: () => move('rules', { rules: null }),
};

// The same calls crew.js makes to the flat room, answered by the 3D one.
function room(cam, seats, more) {
  cam.classList.add('camera3d');
  let flies = [], onpick = () => {}, onview = () => {}, seen = true;
  const office = mountOffice(cam, adapter, { plan: PLAN, onpick(seat) {
    const was = picked;
    picked = seat !== null && seat <= JUDGE ? seat : null;
    if (picked !== null || was !== null) onpick(picked === null ? null : flies[picked]);
    push();
  } });
  if (office.failed) { cam.replaceChildren(); cam.classList.remove('camera3d'); return FlyRoom(cam, seats, more); }
  const live = () => seen && !document.hidden;
  const board = () => office.board({ big, series: thought() ? view.series[now.r.key] : [] });
  new IntersectionObserver(([x]) => { if (x.isIntersecting !== seen) { seen = x.isIntersecting; onview(live()); } }).observe(cam);
  document.addEventListener('visibilitychange', () => onview(live()));
  board();
  return {
    add(name, role, color, seat) { const f = { name, role, seat, n: document.createElement('i') }; flies[seat] = f; return f; },
    label(f, name, role) { f.name = name; f.role = role; },
    rest() {}, spot: () => 0, info: document.createElement('div'),
    mood: (f, word, cls = '') => office.mood(f.seat, word, cls),
    speak: (f, text) => office.speak(f.seat, text),
    hush: () => office.hush(),
    send(f) { const c = thought()?.cells[view.workers[f.seat].key]; if (c) office.pass(f.seat, JUDGE, c.vote); },
    look: (f) => office.look(f ? f.seat : null),
    title(t) { big = t; board(); },
    stamp: (t, on) => office.stamp(t, on),
    light(r, k) { now = { r, k }; cam.dataset.key = r?.key ?? ''; board(); push(); },
    take(d) { team = d; exam = d.journal.findLast((e) => e.kind === 'exam') ?? exam; push(); },
    calm: () => matchMedia('(prefers-reduced-motion: reduce)').matches, live,
    set onpick(fn) { onpick = fn; }, set onview(fn) { onview = fn; },
  };
}
Crew(document.getElementById('crewRoom'), room);
