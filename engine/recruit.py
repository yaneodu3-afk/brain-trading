"""The recruiting office: every five minutes one new applicant is taught and examined for one of the eight seats.

It keeps the seats, the settings a member turned by hand, and the journal the cameras show. It holds no key and sends no order. The real-money book
takes a copy of the eight only when the member started it with them.
"""
from datetime import datetime
from pathlib import Path
import json
import os
import re
import secrets
import subprocess
import threading
import time

import numpy as np

from . import assets, insiders, rewards, team as T, toss
from .market import MarketError, check

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT/'.venv-lab'/'bin'/'python'
MODEL = ROOT/'vendor'/'models'/'amazon__chronos-2'
EVERY = 300
SECONDS = 32
KEEP = 3
PASSES = 3
FIRST = ('chart', 'pick', 'risk', 'study', 'macro', 'rules', 'filings', 'judge')       # those others build on sit down first
SYLLABLES = ('가나다라마바사아자하고노도로모보소오조호구누두루무부수우주후', '니리미비시이지히온율솔별달봄빛결담람슬찬')


def stamp():
    return toss.now().astimezone(toss.KST).isoformat(timespec='seconds')


def power():
    """(running on battery, percent left). Unknown counts as plugged in."""
    try:
        text = subprocess.run(['/usr/bin/pmset', '-g', 'batt'], capture_output=True, text=True, timeout=4).stdout
        return 'Battery Power' in text, int(re.search(r'(\d+)%', text)[1])
    except (OSError, subprocess.SubprocessError, TypeError):
        return False, 100


class Office:
    def __init__(self, app, arena):
        self.app, self.arena = app, arena
        self.path = app.research_cache.parent/'team.json'
        self.lock = threading.RLock()
        self.wake, self.closed = threading.Event(), False
        self.busy, self.next, self.child, self.step, self.fault = False, 0., None, {}, ''
        self.missing, self.asked = {}, -9999.
        self.data = dict(v=1, on=False, seats={k: None for k in T.KEYS}, config=T.settings(), bench={}, waiting=[], round=0, applicants=0, passes=[0, 0, 0], duels=[0, 0],
                         journal=[], seq=0, synergy=None, since='', cut={}, rev=0, issue='', thoughts=[])
        if self.path.is_file():
            try:
                saved = json.loads(self.path.read_text(encoding='utf-8'))
                if saved.get('v') != 1 or not self.data.keys() <= saved.keys() or not T.valid(saved['config']):
                    raise ValueError
                self.data = saved
            except (OSError, ValueError, TypeError, AttributeError):
                self.fault = '초파리 팀 기록을 읽지 못했습니다. 기존 파일은 그대로 두었습니다.'

    def _save(self):
        from .lab import atomic
        check(not self.fault, self.fault)
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        atomic(self.path, json.dumps(self.data, ensure_ascii=False, allow_nan=False).encode())

    # ---- what the cameras show ----
    def note(self, kind, seat='', fly='', name='', **more):
        with self.lock:
            self.data['seq'] += 1
            self.data['journal'] = (self.data['journal']+[dict(id=self.data['seq'], at=stamp(), kind=kind, seat=seat, fly=fly, name=name, **more)])[-160:]

    # ---- the eight ----
    def config(self):
        """The member's settings, with the loss limit's cut on top."""
        return {k: dict(c, voice=int(c['voice']*self.data['cut'].get(k, 1))) for k, c in self.data['config'].items()}

    def snapshot(self):
        """What the real-money book takes along. It changes only when a seat or a setting changes."""
        with self.lock:
            seats = {k: dict(id=f['id'], name=f['name'], w=f['w'], passed=f['passes'] >= PASSES) for k, f in self.data['seats'].items() if f}
            return dict(rev=self.data['rev'], seats=seats, config=self.config())

    def ready(self):
        return all(self.data['seats'].values())

    def wishes(self, team, items, held, seen):
        """The team's wish for everything whose newest close it has not judged. held: {key: (kind, name, won paid per unit, day bought)}"""
        names = {**items, **{k: h[:2] for k, h in held.items()}}
        good, _ = self.arena.assets.load({k: tuple(v) for k, v in names.items()})
        new = [k for k, x in good.items() if seen.get(k) != x['rows'][-1][0]]
        new = [k for k in new if not self._early(team, k, good[k]['rows'][-1][0])]
        if not new:
            return names, [], {}, []
        price = self.arena.assets.now(list(good))
        sense, g, whole = self._today(good)
        weights = {k: np.array(f['w']) for k, f in team['seats'].items()}
        fresh, looks = [], []
        for k in new:
            if k not in price or k not in g['keys']:
                continue
            j, own = g['keys'].index(k), held.get(k)
            me = np.zeros(5)
            me[4] = g['x'][-1, j, 11]
            if own:
                after = [r[1] for r in whole[k]['rows'] if r[0] >= own[3]]
                fx = price[k][0]/whole[k]['rows'][-1][1] if whole[k]['rows'][-1][1] else 1
                peak = max([own[2], *(c*fx for c in after)])
                days = max(0, (datetime.fromisoformat(g['days'][-1])-datetime.fromisoformat(own[3])).days)
                me[:4] = 1, np.clip((price[k][0]/own[2]-1)*4, -1.5, 1.5), min(days/30, 1.5), np.clip((price[k][0]/peak-1)*4, -1.5, 0)
            p, says, cells = T.look(weights, team['config'], sense, j, me)
            fresh.append((k, whole[k]['rows'][-1][0], p, bool(own)))
            looks.append(dict(key=k, name=names[k][1], p=round(p, 3), own=bool(own), says={s: round(float(says[i]), 3) for i, s in enumerate(T.KEYS[:-1]) if s in cells},
                              judge=round(cells['judge']['vote'], 3) if 'judge' in cells else None, cells=cells))
        return names, fresh, price, looks

    def _guess(self):
        try:
            return json.loads((self.arena.assets.folder/'forecast-chronos.json').read_text())
        except (OSError, ValueError):
            return None

    def _early(self, team, key, day):
        """True while the forecast one seat was taught with is still being made for this new close. After twenty minutes the others decide without it."""
        fly, c = team['seats'].get('study'), team['config']['study']
        if not fly or not c['on'] or {8, 9} <= set(c['off']) or not any(fly['w'][8*T.HIDDEN:10*T.HIDDEN]):
            return False
        guess = self._guess()
        if guess is not None and day in guess.get(key, {}):
            self.missing.pop(key, None)
            return False
        since = self.missing.get(key)
        if not since or since[0] != day:
            self.missing[key] = since = (day, time.monotonic())
        self.wake.set()
        return time.monotonic()-since[1] < 1200

    def _today(self, need):
        """Everything the seats look at, on the last day. Ranks and the market view need all assets, not only those traded."""
        items = self.arena.assets.catalog(list(assets.KINDS))
        items.update({k: ('stock', n) for k, n in insiders.SHARES.items()})
        whole, _ = self.arena.assets.load({k: tuple(v) for k, v in items.items() if k not in need}, age=6*3600)
        whole = {**whole, **need}
        g = assets.grid({k: dict(x, rows=x['rows'][-420:]) for k, x in whole.items()})
        try:
            filings = self.arena.filings(whole, str(toss.now().year-1))
        except MarketError:
            filings = None
        guess = self._guess()
        sense = T.senses(g, {k: dict(x, rows=x['rows'][-420:]) for k, x in whole.items()}, filings, guess)
        return {k: v[-1] for k, v in sense.items()}, g, whole

    def remember(self, looks, acts, real):
        """Decisions as they were made, kept for the screen."""
        rows = []
        for x in looks:
            rows.append(dict(at=stamp(), real=real, act=acts.get(x['key'], ''), **{k: v for k, v in x.items() if k != 'cells'},
                             cells={s: dict(x=[round(float(v), 3) for v in c['x']], h=[round(float(v), 3) for v in c['h']], out=[round(float(v), 3) for v in c['out']], vote=round(float(c['vote']), 3))
                                    for s, c in x['cells'].items()}))
        rows.sort(key=lambda r: (not r['act'], not r['own'], -abs(r['p']-.5)))
        with self.lock:
            self.data['thoughts'] = [r for r in self.data['thoughts'] if r['real'] != real][:20 if not real else 0]+rows[:20]
            self._save()

    # ---- one round ----
    def _name(self):
        used = {f['name'] for f in self.data['seats'].values() if f}
        while True:
            name = secrets.choice(SYLLABLES[0])+secrets.choice(SYLLABLES[1])
            if name not in used:
                return name

    def _seat(self):
        """An empty desk first, then the desks held without a pass, then in turn."""
        d = self.data
        empty = [k for k in FIRST if not d['seats'][k]]
        if empty:
            return empty[0]
        temp = [k for k in FIRST if d['seats'][k]['passes'] < PASSES]
        some = temp if temp and d['round'] % 3 else list(FIRST)
        return some[d['round'] % len(some)]

    def _ask(self):
        items = self.arena.assets.catalog(list(assets.KINDS))
        items.update({k: ('stock', n) for k, n in insiders.SHARES.items()})
        good, _ = self.arena.assets.load(items, lambda i, n, name: self._show(event='prices', done=i, total=n, name=name), age=3*3600)
        check(len(good) >= 8, '시세를 충분히 받지 못했습니다. 다음 차례에 다시 합니다.')
        try:
            filings = self.arena.filings(good, min(x['rows'][0][0] for x in good.values()))
        except MarketError:
            filings = {}
        folder, circuit = self.arena.assets.folder, self.arena.data.get('circuit')
        with self.lock:
            d = self.data
            seat = self._seat()
            now = d['seats'][seat]
            seeds = ([now['w']] if now else [])+[f['w'] for f in d['bench'].get(seat, [])]
            return dict(items={k: dict(kind=x['kind'], name=x['name'], file=str(folder/(k.replace('.', '_')+'.json'))) for k, x in good.items()}, filings=filings,
                        forecast=str(folder/'forecast-chronos.json'), model=str(MODEL), budget=60, seats=d['seats'], config=self.config(), waiting=d['waiting'][:4],
                        bench={k: [f['w'] for f in v] for k, v in d['bench'].items()}, seat=seat, applicant=dict(fly=secrets.token_hex(5), name=self._name()), seeds=seeds,
                        seconds=SECONDS, seed=secrets.randbelow(2**31), since=d['since'], flock=d['round'] % 12 == 11 and any(d['bench'].values()),
                        circuit=dict(rows=circuit['rows'], days=circuit['days']) if circuit and circuit['enabled'] else None)

    def _show(self, **row):
        self.step = dict(row, at=time.time())

    def _run(self, ask):
        python = LAB if LAB.is_file() else Path(os.sys.executable)
        env = dict(PATH='/usr/bin:/bin', HOME=str(self.path.parent), LANG='en_US.UTF-8')
        self.child = subprocess.Popen(['/usr/bin/nice', '-n', '12', str(python), '-B', str(ROOT/'engine'/'recruit_worker.py')], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL, text=True, cwd=self.path.parent)
        self.child.stdin.write(json.dumps(ask, ensure_ascii=False))
        self.child.stdin.close()
        result = None
        for line in self.child.stdout:
            row = json.loads(line)
            if row['event'] == 'result':
                result = row
                break
            self._show(**row)
            if row['event'] in ('apply', 'mentor', 'class'):
                self.note(row['event'], row['seat'], row['fly'], row['name'])
            elif row['event'] in ('exam', 'duel'):
                self.note(row['event'], row['seat'], row['fly'], row['name'], card=row['card'], rival=row.get('rival', ''))
            elif row['event'] == 'flock':
                self.note('flock', card=row['card'])
        self.child.wait(timeout=20)
        check(result, '육성 계산이 끝나지 않았습니다. 다음 차례에 다시 합니다.')
        return result

    def round(self):
        ask = self._ask()
        r = self._run(ask)
        with self.lock:
            d = self.data
            if d['config'] != ask['config'] and self.config() != ask['config']:
                return          # the member turned something meanwhile: this round measured another team
            changed = False
            d['round'] += 1
            d['applicants'] += 1
            cards, fights = dict(map(tuple, r['cards'])), dict(map(tuple, r['duels']))
            stay = []
            for a in d['waiting']:
                card = cards.get(a['id'])
                if card is None:
                    stay.append(a)
                    continue
                if not card['passed']:
                    continue
                d['passes'][a['passes']] += 1
                a['passes'] += 1
                a['exams'].append(self._thin(card))
                same = d['seats'][a['seat']]
                if a['passes'] < PASSES:
                    if same and same['id'] == a['id']:
                        same.update(passes=a['passes'], exams=a['exams'])
                    stay.append(a)
                    continue
                fight = fights.get(a['id'])
                if fight and same and same['id'] != a['id']:
                    d['duels'][0 if fight['won'] else 1] += 1
                if fight and fight['won']:
                    changed = self._sit(a, fight) or changed
                else:
                    self._bench(a)
            fly = dict(id=ask['applicant']['fly'], name=ask['applicant']['name'], seat=ask['seat'], w=r['w'], born=stamp(), passes=0, exams=[self._thin(r['card'])], notes=r['notes'])
            if r['card']['passed']:
                d['passes'][0] += 1
                fly['passes'] = 1
                stay.append(dict(fly))
            if not d['seats'][fly['seat']]:
                self._sit(dict(fly), None)
                changed = True
            d['waiting'] = stay[-12:]
            flock = r.get('flock')
            if flock and flock['won']:
                for k, n in flock['picks'].items():
                    if n:
                        new, old = d['bench'][k].pop(n-1), d['seats'][k]
                        d['seats'][k] = new
                        self._bench(old)
                changed = True
            changed = self._review(r['review']) or changed
            d['synergy'] = dict(r['synergy'], at=stamp(), record=r['record'], duel=r['duel'], forecast=r['forecast'])
            d['issue'] = ''
            if changed:
                d['rev'] += 1
                d['since'] = r['day']
            self._save()

    @staticmethod
    def _thin(card):
        return {k: card[k] for k in ('number', 'passed', 'gain', 'empty', 'hold', 'changed', 'luck', 'start', 'end', 'rules')}

    def _sit(self, a, fight):
        d = self.data
        old = d['seats'][a['seat']]
        d['seats'][a['seat']] = dict(a, sat=stamp(), duel=fight)
        d['cut'].pop(a['seat'], None)
        if old and old['id'] != a['id']:
            self._bench(old)
        self.note('seat', a['seat'], a['id'], a['name'], temp=a['passes'] < PASSES, rival=old['name'] if old and old['id'] != a['id'] else '')
        return True

    def _bench(self, f):
        """Only flies that once earned a seat wait on the bench."""
        if f and f['passes'] >= PASSES:
            kept = [x for x in self.data['bench'].get(f['seat'], []) if x['id'] != f['id']]
            self.data['bench'][f['seat']] = ([f]+kept)[:KEEP]

    def _review(self, r):
        """Half the voice at five percent below the peak, the seat at seven and a half: for the one who cost the team most since it sat down."""
        d = self.data
        if not r or r['fall'] > -.05:
            return False
        k = r['worst']
        fly = d['seats'][k]
        if not fly or r['cost'][k] >= 0:
            return False
        if r['fall'] <= -.075:
            d['seats'][k] = None
            d['cut'].pop(k, None)
            self.note('out', k, fly['id'], fly['name'], card=dict(fall=r['fall'], cost=r['cost'][k]))
            return True
        if d['cut'].get(k, 1) == 1:
            d['cut'][k] = .5
            self.note('cut', k, fly['id'], fly['name'], card=dict(fall=r['fall'], cost=r['cost'][k]))
            return True
        return False

    def pump(self):
        while not self.closed:
            self.wake.wait(1 if self.data['on'] else 5)
            self.wake.clear()
            if self.closed:
                break
            if self.missing and time.monotonic()-self.asked > 120:      # a new close the real-money book is waiting to judge
                self.asked = time.monotonic()
                self.busy = True
                try:
                    self._run(dict(self._ask(), only='forecast'))
                except Exception as exc:
                    print('예측 준비 오류', type(exc).__name__, flush=True)
                finally:
                    self.busy, self.child, self.step = False, None, {}
                continue
            if not self.data['on'] or time.monotonic() < self.next:
                continue
            battery, left = power()
            if battery and left < 30:
                self.next = time.monotonic()+EVERY
                self.step = dict(event='battery', at=time.time())
                continue
            began = time.monotonic()
            self.busy = True
            try:
                self.round()
            except Exception as exc:
                with self.lock:
                    self.data['issue'] = str(exc) if isinstance(exc, MarketError) else '이번 차례를 마치지 못했습니다. 다음 차례에 다시 합니다.'
                if not isinstance(exc, MarketError) and not self.closed:
                    print('초파리 모집 오류', type(exc).__name__, flush=True)
            finally:
                self.busy, self.child, self.step = False, None, {}
            # Until every desk is taken the office does not wait.
            self.next = began+EVERY if self.ready() or self.data['issue'] else time.monotonic()+1

    # ---- screen ----
    def view(self, after=0):
        with self.lock:
            d = self.data
            seats = []
            for k, name, role, inputs in T.SEATS:
                f = d['seats'][k]
                seats.append(dict(key=k, desk=name, role=role, inputs=inputs, on=d['config'][k]['on'], voice=d['config'][k]['voice'], off=d['config'][k]['off'], cut=d['cut'].get(k, 1),
                                  fly=dict(name=f['name'], passes=f['passes'], sat=f.get('sat', ''), exams=f['exams'], duel=f.get('duel'), tested=f.get('notes', {}).get('tested')) if f else None,
                                  bench=[x['name'] for x in d['bench'].get(k, [])], waiting=[dict(name=a['name'], passes=a['passes']) for a in d['waiting'] if a['seat'] == k]))
            tried = d['applicants']
            return dict(on=d['on'], busy=self.busy, step={k: v for k, v in self.step.items() if k not in ('at', 'card')}, wait=max(0, round(self.next-time.monotonic())) if d['on'] and not self.busy else 0,
                        every=EVERY, round=d['round'], applicants=tried, passes=d['passes'], duels=d['duels'], byluck=round(tried*.1**3, 2), seats=seats, ready=self.ready(), rev=d['rev'],
                        synergy=d['synergy'], issue=self.fault or d['issue'], journal=[e for e in d['journal'] if e['id'] > after], seq=d['seq'], thoughts=d['thoughts'], since=d['since'])

    def handle(self, p):
        action = p.get('action')
        fields = dict(status=('after',), on=('on',), set=('config',), try_=('config',), think=(), say=('text', 'config'))
        check(action in ('status', 'on', 'set', 'try', 'think', 'say') and set(p) == {'action', *fields['try_' if action == 'try' else action]}, '입력을 확인하세요.')
        if action == 'status':
            check(type(p['after']) is int)
            return self.view(p['after'])
        if action == 'on':
            check(type(p['on']) is bool)
            with self.lock:
                self.data['on'] = p['on']
                self._save()
            self.next = 0 if p['on'] else self.next
            if not p['on'] and self.child:
                self.child.terminate()
            self.wake.set()
        elif action in ('set', 'try'):
            check(T.valid(p['config']), '설정을 확인하세요. 자리마다 입력은 하나 이상 남겨 두어야 합니다.')
            check(any(c['on'] for k, c in p['config'].items() if k != 'judge'), '의견을 낼 자리를 하나 이상 켜 두세요.')
            if action == 'try':
                return self.compare(p['config'])
            with self.lock:
                if p['config'] != self.data['config']:
                    self.data['config'] = p['config']
                    self.data['rev'] += 1
                    self.note('config')
                self._save()
        elif action == 'say':
            return self.words(p['text'], p['config'])
        elif action == 'think':
            self.think()
        return self.view()

    def words(self, text, config):
        """The member's sentence -> a draft of the settings. Claude when connected, otherwise plain reading rules."""
        check(isinstance(text, str) and 0 < len(text.strip()) <= 350, '무엇을 바꿀지 한두 문장으로 적어 주세요.')
        check(not re.search(r'https?://|sk-ant|secret|password|비밀번호|api.?key', text, re.I), '주소나 키는 적지 마세요.')
        check(T.valid(config), '설정을 확인하세요.')
        if self.app.ai.ready():
            out = self.app.ai.brain(text.strip(), config)
            check(out['understood'], out['reply'])
            return dict(config=out['config'], how='ai', say=[out['reply']])
        q, new, said = re.sub(r'\s+', '', text), {k: dict(c, off=list(c['off'])) for k, c in config.items()}, []
        called = dict(pick='후보|루미', macro='거시|모카|시장전체', filings='공시|재무|내부자|피코', chart='차트|미로|지표', risk='뉴스|위험|코코', rules='원칙|로이', study='논문|기술|노바', judge='판단|두리')
        spots = sorted((m.start(), k) for k, w in called.items() for m in [re.search(w, q)] if m)
        for n, (at, k) in enumerate(spots):
            part = q[at:spots[n+1][0] if n+1 < len(spots) else len(q)]
            rest = q[at:] if not re.search(r'꺼|끄|빼|켜|크게|세게|작게|약하게|조용|\d', part) else part
            number = re.search(r'(?<!\d)(\d{1,3})(?!\d)', rest)
            if re.search(r'꺼|끄|빼|쉬', rest):
                new[k]['on'] = False
            elif re.search(r'켜|다시', rest):
                new[k]['on'] = True
            elif k != 'judge' and number and int(number[1]) <= 200:
                new[k].update(on=True, voice=int(number[1]))
            elif k != 'judge' and re.search(r'크게|세게|많이|믿', rest):
                new[k].update(on=True, voice=min(200, new[k]['voice']+50))
            elif k != 'judge' and re.search(r'작게|약하게|조용|덜', rest):
                new[k]['voice'] = max(0, new[k]['voice']-50)
            else:
                continue
            c = new[k]
            said.append(f"{T.SEATS[T.KEYS.index(k)][2]}: "+(f"켜짐, 목소리 {c['voice']}" if c['on'] else '꺼짐'))
        check(said, '자리와 할 일을 함께 적어 주세요. 예: 차트 지표를 크게, 뉴스 위험은 꺼 줘. 진짜 AI를 연결하면 편하게 말해도 알아듣습니다.')
        return dict(config=new, how='rule', say=said)

    def compare(self, config):
        """The same eight with the member's new settings, on days that were not used for teaching."""
        from . import school as S
        with self.lock:
            team = {k: np.array(f['w']) for k, f in self.data['seats'].items() if f}
            now = self.config()
        check(team, '아직 앉은 초파리가 없습니다.')
        items = self.arena.assets.catalog(list(assets.KINDS))
        items.update({k: ('stock', n) for k, n in insiders.SHARES.items()})
        good, _ = self.arena.assets.load(items, age=6*3600)
        g = assets.grid(good)
        guess = self._guess()
        sense = T.senses(g, good, self.arena.filings(good, g['days'][0]), guess)
        span = S.periods(g)['all']
        a, b = (S.play(team, g, sense, c, span) for c in (now, config))
        return dict(now=float(T.grown(a['daily'])[0]), new=float(T.grown(b['daily'])[0]), trades=[int(a['trades'][0]), int(b['trades'][0])], start=g['days'][span[0]], end=g['days'][span[1]-1])

    def think(self):
        """A rehearsal on the newest closes for the screen. Nothing is bought."""
        team = self.snapshot()
        check(team['seats'], '아직 앉은 초파리가 없습니다. 모집을 켜면 몇 분 안에 자리가 찹니다.')
        items = {k: v for k, v in self.arena.assets.catalog(['btc', 'alt', 'meme']).items()}
        _, _, _, looks = self.wishes(team, items, {}, {})
        check(looks, '새 종가의 예측을 준비하고 있습니다. 1~2분 뒤 다시 누르세요.')
        self.remember(looks, {}, False)

    def close(self):
        self.closed = True
        if self.child:
            self.child.terminate()
        self.wake.set()
