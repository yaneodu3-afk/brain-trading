"""The 3D office on the real-money page: who sits where, sending one away, the ten-minute trial of a new one, one fly's circuit, the check every n minutes.

It gives web/office the shape its README asks for and keeps the rules that must hold with the page closed. No key, no account, no order. The amount a
member may give and the loss limit stay in cash.py.
"""
import json
import math
import re
import time

import numpy as np

from . import rewards, signals, team as T, toss
from .market import check

TRIAL = 600
SCALE = 3.          # a line drawn at 1.00 is a weight of 3 in the fly
LIMITS = dict(everyMinutes=(1, 1440, True), minReturnPct=(-100, 100, False), minTrades=(1, 1000, True))
USUAL = dict(everyMinutes=10, minReturnPct=0, minTrades=3)
FRESH = dict(gone=[], hire=[], rules=None, checked=0, marks=None)       # what this part keeps in the recruiting office's file
# The drawing has room for about six letters beside an input. The computer screen in the room shows the full names.
VIEW = dict(pick=('5일 강세', '20일 강세', '60일 강세', '거래량 급증', '고점 근접', '흔들림'),
             macro=('S&P 20일', 'S&P 60일', '장기 국채', '회사채 차이', 'BTC 20일', 'BTC 60일', '오르는 비율', '시장 흔들림', '코인인가', '채권인가'),
             filings=('내부자 매수', '내부자 매도', '여러 명 매수'),
             chart=('1일 등락', '5일 등락', '20일 등락', '60일 등락', 'RSI', '20일선 거리', '60일선 거리', '20·60일선', '거래량', '20일 고점', '20일 저점', '흔들림 변화'),
             risk=('5일 급락', '60일 낙폭', '하락 거래량', '연속 하락', '하락 비율', '흔들림 급증'),
             rules=('갖고 있는가', '산 뒤 손익', '산 뒤 날수', '고점 낙폭', '흔들림'),
             study=('이평선 교차', 'MACD 전환', 'RSI 과매도', '누적 거래량', '전고점 돌파', '거래량 돌파', '지지선 반등', '스토캐스틱', '예측 5일', '예측 확신'))
SHORT = {k: tuple(VIEW[T.SUBJECT[k]][c] for c in T.COLS[k]) for k in T.KEYS[:-1]}
SHORT['judge'] = tuple(n.removesuffix(' 의견') for n in T.SEATS[-1][3])
TURN = dict(food='pain', pain='food', breed='death', death='breed')


def number(v):
    return type(v) in (int, float) and math.isfinite(v)


# ---- web/office/src/review.js, kept in step with it ----
def valid(rules):
    return (isinstance(rules, dict) and set(rules) == set(LIMITS) and
            all(number(rules[k]) and low <= rules[k] <= high and (not whole or rules[k] == int(rules[k])) for k, (low, high, whole) in LIMITS.items()))


def verdicts(workers, rules):
    """Only the working ones are judged, and at most one, the worst below the line, is replaced."""
    out = []
    for w in workers:
        if w['status'] != 'working':
            continue
        s = w.get('stats')
        if not s or not number(s.get('returnPct')) or not number(s.get('trades')) or s['trades'] < rules['minTrades']:
            out.append(dict(id=w['id'], verdict='wait'))
        else:
            out.append(dict(id=w['id'], verdict='keep' if s['returnPct'] >= rules['minReturnPct'] else 'below', returnPct=s['returnPct']))
    below = [v for v in out if v['verdict'] == 'below']
    if below:
        min(below, key=lambda v: v['returnPct'])['verdict'] = 'replace'
    return out


# ---- one fly's network as a drawing, and back. web/office/src/circuit.js, kept in step with it ----
def wire(row):
    """A line of the reward circuit has no number of its own. Its signal and outcome never repeat."""
    return f"{signals.label(row['signal'])}|{row['output']}"


def feel(row):
    return rewards.LEVELS[row['channel']][1]*round(row['level']*3/100)


def draw(key, w, wired):
    inputs, H = SHORT[key], T.HIDDEN
    n = len(inputs)

    def line(a, b, v):
        return {'from': a, 'to': b, 'weight': round(max(-1., min(1., v/SCALE)), 2)}
    return dict(nodes=[dict(id=f'i{i}', label=t, kind='input') for i, t in enumerate(inputs)]+[dict(id=f'm{j}', label=f'중간 {j+1}', kind='relay') for j in range(H)]
                + [dict(id='vote', label='매수 의견', kind='output')],
                edges=[line(f'i{i}', f'm{j}', w[i*H+j]) for i in range(n) for j in range(H)]+[line(f'm{j}', 'vote', w[(n+1)*H+j]) for j in range(H)],
                rewards=[dict(action=wire(r), label=f"{r['name'][:24]} 뒤 {r['output']:+d}%", level=feel(r)) for r in wired])


def normalize(circuit, patch):
    """Keep what this circuit has, inside its limits. Whatever else was asked for is named."""
    patch = patch if isinstance(patch, dict) else {}
    lines, acts = {(e['from'], e['to']) for e in circuit['edges']}, {r['action'] for r in circuit['rewards']}
    out, no = dict(rewards={}, edges=[]), []
    for k, v in (patch.get('rewards') if isinstance(patch.get('rewards'), dict) else {}).items():
        if k in acts and number(v):
            out['rewards'][k] = int(max(-3, min(3, math.floor(v+.5))))
        else:
            no.append(str(k)[:40])
    for e in patch.get('edges') if isinstance(patch.get('edges'), list) else []:
        a, b, v = (e.get(k) for k in ('from', 'to', 'weight')) if isinstance(e, dict) else (None, None, None)
        if isinstance(a, str) and isinstance(b, str) and (a, b) in lines and number(v):
            out['edges'].append({'from': a, 'to': b, 'weight': round(max(-1., min(1., v)), 2)})
        else:
            no.append(f'{a} → {b}'[:40])
    return out, no


def redraw(key, w, circuit, edges):
    """The fly's own weights with only the changed lines replaced. The rest keeps every digit."""
    now, w, H, n = {(e['from'], e['to']): e['weight'] for e in circuit['edges']}, list(w), T.HIDDEN, T.WIDTH[key]
    for e in edges:
        if now[e['from'], e['to']] != e['weight']:
            at = (n+1)*H+int(e['from'][1:]) if e['to'] == 'vote' else int(e['from'][1:])*H+int(e['to'][1:])
            w[at] = round(e['weight']*SCALE, 4)
    return w


class Floor:
    ACTIONS = dict(floor=(), dismiss=('id',), hire=('seat',), circuit=('id', 'patch'), design=('id', 'text'), rules=('rules',))

    def __init__(self, office):
        self.office, self.prices = office, {}

    # ---- who takes part ----
    @staticmethod
    def trial(fly):
        return fly.get('until', 0) > time.time()

    def on_duty(self, team):
        """The same team without those who were sent away or are still on trial. Asked before every real decision."""
        with self.office.lock:
            d = self.office.data
            away = set(d['gone']) | {f['id'] for f in d['seats'].values() if f and self.trial(f)}
        return dict(team, seats={k: f for k, f in team['seats'].items() if f['id'] not in away})

    def real(self):
        cash = self.office.app.cash
        return cash.armed, cash.book()

    @staticmethod
    def proven_only(armed, b):
        """Above this amount only flies that passed may trade, so nothing here may bring in one that did not."""
        from .cash import UNPROVEN
        return bool(armed and b and b.get('team') and b['budget'] > UNPROVEN)

    def _changeable(self):
        armed, b = self.real()
        check(not self.proven_only(armed, b), '100만 원 넘게 맡긴 동안에는 시험을 통과한 초파리만 매매할 수 있습니다. 매매를 멈춘 뒤 바꾸세요.')
        return b

    def _leave(self, seat, b, by):
        """Off the desk and out of every list it could come back from. What it bought stays in the real book under the book's own rules."""
        d = self.office.data
        fly, d['seats'][seat] = d['seats'][seat], None
        d['cut'].pop(seat, None)
        d['waiting'] = [a for a in d['waiting'] if a['id'] != fly['id']]
        d['bench'][seat] = [f for f in d['bench'].get(seat, []) if f['id'] != fly['id']]
        still = {f['id'] for f in b['team']['seats'].values()} if b and b.get('team') else set()
        d['gone'] = [g for g in d['gone'] if g in still]+[fly['id']]
        d['marks'] = None
        d['rev'] += 1
        self.office.note('fired', seat, fly['id'], fly['name'], card=dict(by=by))

    def dismiss(self, ident):
        o = self.office
        check(isinstance(ident, str) and not ident.startswith('new-'), '새 지원자가 시험을 준비하고 있습니다. 자리에 앉은 뒤 내보낼 수 있습니다.')
        b = self._changeable()
        with o.lock:
            self._leave(self._seat(ident), b, 'hand')
            o._save()

    def _seat(self, ident):
        seat = next((k for k, f in self.office.data['seats'].items() if f and f['id'] == ident), None)
        check(seat, '이미 자리를 떠난 직원입니다.')
        return seat

    def hire(self, seat):
        """The next round teaches one applicant for this desk, also while the five-minute recruiting is off."""
        o = self.office
        check(type(seat) is int and 0 <= seat < len(T.KEYS), '자리를 확인하세요.')
        with o.lock:
            check(not o.data['seats'][T.KEYS[seat]], '이미 사람이 있는 자리입니다.')
            if T.KEYS[seat] not in o.data['hire']:
                o.data['hire'].append(T.KEYS[seat])
                o._save()
        o.next = 0
        o.wake.set()

    # ---- the check every n minutes ----
    def rules(self, rules):
        check(rules is None or valid(rules), '숫자를 다시 확인해 주세요.')
        with self.office.lock:
            self.office.data.update(rules=rules, checked=time.time())
            self.office._save()

    def check_up(self):
        o = self.office
        with o.lock:
            r = o.data['rules']
            if not r or time.time()-o.data['checked'] < r['everyMinutes']*60:
                return
        armed, b = self.real()
        with o.lock:
            o.data['checked'] = time.time()
            worst = next((v['id'] for v in verdicts(self.workers(), r) if v['verdict'] == 'replace'), None)
            if worst and not self.proven_only(armed, b):
                seat = self._seat(worst)
                self._leave(seat, b, 'check')
                o.data['hire'].append(seat)
                o.next = 0
            o._save()

    # ---- one fly's circuit ----
    def wired(self):
        c = self.office.arena.data.get('circuit')
        return c['rows'] if c and c['enabled'] else []

    def circuit(self, ident, patch):
        """Changed lines go into this fly, which then has passed nothing and waits for its first examination. Rewards belong to all: they teach later flies."""
        o, arena = self.office, self.office.arena
        self._changeable()
        with o.lock:
            seat = self._seat(ident)
            now = draw(seat, o.data['seats'][seat]['w'], self.wired())
        new, no = normalize(now, patch)
        check(not no, '회로가 그사이 바뀌었습니다. 창을 닫았다가 다시 열어 주세요.')
        level = {r['action']: r['level'] for r in now['rewards']}
        turned = {k: v for k, v in new['rewards'].items() if v != level[k]}
        if turned:
            with arena.lock:
                c, rows = arena.data['circuit'], []
                for r in c['rows']:
                    v = turned.get(wire(r))
                    channel = r['channel'] if not v or v*rewards.LEVELS[r['channel']][1] > 0 else TURN[r['channel']]
                    rows.append(r if v is None else dict(r, channel=channel, level=round(abs(v)*100/3)))
                arena.circuit(dict(action='applyCircuit', rows=rows, days=c['days'], enabled=c['enabled'], rev=c['rev']))
        with o.lock:
            d, seat = o.data, self._seat(ident)
            fly = d['seats'][seat]
            w = redraw(seat, fly['w'], now, new['edges'])
            if w != fly['w']:
                fly.update(w=w, passes=0, exams=[], edited=toss.now().astimezone(toss.KST).isoformat(timespec='seconds'))
                d['waiting'] = ([a for a in d['waiting'] if a['id'] != ident]+[{k: fly[k] for k in ('id', 'name', 'seat', 'w', 'born', 'passes', 'exams', 'notes') if k in fly}])[-12:]
                d.update(marks=None, rev=d['rev']+1, since=fly['edited'][:10])
                o.note('config')
                o._save()

    def design(self, ident, text):
        """A sentence -> a draft for one fly. Only the member's own AI answers this; there is no made-up answer without it."""
        o = self.office
        check(isinstance(text, str) and 0 < len(text.strip()) <= 350, '무엇을 바꿀지 한두 문장으로 적어 주세요.')
        check(not re.search(r'https?://|sk-ant|secret|password|비밀번호|api.?key', text, re.I), '주소나 키는 적지 마세요.')
        check(o.app.ai.ready(), '진짜 AI가 아직 연결되지 않았습니다. 위 작업실의 ‘진짜 AI 연결’에서 앤트로픽 키를 넣으면 쓸 수 있습니다.')
        with o.lock:
            seat = self._seat(ident)
            now = draw(seat, o.data['seats'][seat]['w'], self.wired())
        _, _, role, inputs = T.SEATS[T.KEYS.index(seat)]
        full = dict(now, nodes=[dict(n, label=inputs[int(n['id'][1:])]) if n['kind'] == 'input' else n for n in now['nodes']])
        out = o.app.ai.fly(text.strip(), ident, role, full)
        check(out['understood'], out['reply'])
        patch, no = normalize(now, out)
        return dict(patch=patch, message=out['reply']+(f' 이 회로에 없는 {len(no)}가지는 뺐습니다.' if no else ''))

    # ---- screen ----
    def workers(self, wired=()):
        d, out = self.office.data, []
        for i, (k, _, role, inputs) in enumerate(T.SEATS):
            f = d['seats'][k]
            if not f:
                out.append(dict(seat=i, key=k, role=role, status='empty') if k not in d['hire'] else
                           dict(id='new-'+k, seat=i, key=k, role=role, status='testing', name='새 지원자', testEndsAt=None, stats=None))
                continue
            m, trial, y = d['marks'], self.trial(f), d['synergy'] or {}
            sat = max(f.get('sat', ''), f.get('edited', ''))
            stats = dict(returnPct=round(100*math.expm1(m['cost'][k]), 2), trades=m['moved'][k]) if m and m['ids'].get(k) == f['id'] else None
            out.append(dict(id=f['id'], seat=i, key=k, role=role, inputs=inputs, status='testing' if trial else 'working', name=f['name'], testEndsAt=int(f['until']*1000) if trial else None,
                            stats=stats, passes=f['passes'], on=d['config'][k]['on'], share=y.get('share', {}).get(T.SUBJECT.get(k, k)) if sat <= y.get('at', '') else None, sat=sat, circuit=draw(k, f['w'], wired)))
        return out

    def _closes(self, key):
        """The last sixty closes this Mac already has. Nothing is asked for here."""
        path = self.office.arena.assets.folder/(key.replace('.', '_')+'.json')
        try:
            at = path.stat().st_mtime
            if self.prices.get(key, (0,))[0] != at:
                self.prices[key] = at, [r[1] for r in json.loads(path.read_text())[-60:]]
            return self.prices[key][1]
        except (OSError, ValueError):
            return []

    def view(self):
        o = self.office
        armed, b = self.real()
        with o.lock:
            d = o.data
            workers = self.workers(self.wired())
            sat = {w['key']: w['sat'] for w in workers if 'sat' in w}
            real = [t for t in d['thoughts'] if t['real']]
            # A decision belongs to the flies that made it: whoever sat down later has no light from it.
            looks = [dict({k: t[k] for k in ('at', 'key', 'name', 'p', 'act', 'own', 'real')}, cells={k: {n: c[n] for n in ('x', 'h', 'vote')} for k, c in t['cells'].items() if sat.get(k, '~') <= t['at']})
                     for t in (real or d['thoughts'])[:8]]
            r = d['rules']
            return dict(workers=workers, thoughts=looks, series={t['key']: self._closes(t['key']) for t in looks}, rules=r or USUAL, nextReviewAt=int((d['checked']+r['everyMinutes']*60)*1000) if r else None,
                        issue=o.fault or (d['issue'] if d['hire'] else ''), battery=o.step.get('event') == 'battery', real=dict(armed=armed, team=bool(b and b.get('team')), n=b['n'] if b else 0, follow=bool(b and b.get('follow'))))

    def handle(self, p):
        action = p['action']
        check(set(p) == {'action', *self.ACTIONS[action]}, '입력을 확인하세요.')
        args = [p[k] for k in self.ACTIONS[action]]
        if action == 'design':
            return self.design(*args)
        if action != 'floor':
            getattr(self, action)(*args)
        return self.view()
