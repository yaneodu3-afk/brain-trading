"""Ten-minute arena: thousands of small neural traders replay years of real prices, and the survivor may run a practice book.

It holds no key and can send no order. A version changes only when the member says so, or in the practice book if they switched that on.
"""
from datetime import datetime
import json
import secrets
import threading
import time

import numpy as np

from . import assets, flies, habits, insiders, recruit, rewards, signals, toss, wiring
from .market import MarketError, check

MODE = 'arena_paper'
MINUTES = 10
FLIES = 256
RULES = (('ma', (20, 50), '이동평균 교차'), ('macd', (12, 26, 9), 'MACD 전환'), ('rsi', (14, 30, 70), 'RSI 과매도'), ('obv', (20,), '누적 거래량 전환'),
         ('breakout', (20, 10), '전고점 돌파'), ('volbreak', (20, 150, 10), '거래량 동반 돌파'), ('support', (20, 2), '지지선 반등'),
         ('stoch', (14, 3, 20, 80), '스토캐스틱'))
TURN = threading.Semaphore(1)      # one arena at a time on this Mac


def stamp():
    return toss.now().astimezone(toss.KST).isoformat(timespec='seconds')


def lean(w):
    return [round(float(v), 4) for v in w]


class Arena:
    def __init__(self, app):
        self.app = app
        self.assets = assets.Assets(app.research_cache)
        self.insiders = insiders.Insiders(app.research_cache)
        self.path = app.research_cache.parent/'arena.json'
        self.lock = threading.RLock()
        self.wake = threading.Event()
        self.halt = threading.Event()
        self.running, self.phase, self.live, self.fault, self.next = False, '', {}, '', 0
        self.data = dict(v=1, kinds=['btc', 'alt', 'meme', 'bond', 'stock'], versions=[], use='', auto=False, day='', habit=None, exams=[], issue='', last=None)
        if self.path.is_file():
            try:
                saved = json.loads(self.path.read_text(encoding='utf-8'))
                if saved.get('v') != 1 or not self.data.keys() <= saved.keys():
                    raise ValueError
                self.data = saved
                for r in (saved.get('circuit') or {}).get('rows', []):      # sentences are read again, in case the reading rules were corrected
                    r['signal'] = signals.read(r['name']) or r['signal']
            except (OSError, ValueError, TypeError, AttributeError):
                self.fault = '시험 기록을 읽지 못했습니다. 기존 파일은 그대로 두었습니다.'
        self.office = recruit.Office(app, self)

    def _save(self):
        from .lab import atomic
        check(not self.fault, self.fault)
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        atomic(self.path, json.dumps(self.data, ensure_ascii=False, allow_nan=False).encode())

    # ---- learning from a file ----
    def names(self):
        out = {}
        for key, (_, name) in self.assets.catalog(assets.KINDS).items():
            code = key[4:] if key.startswith('KRW-') else key.split('.')[0]
            out.update({key.upper(): key, code: key, name.replace(' ', '').upper(): key})
        coins = self.assets.names()
        out.update({'KRW-'+c: 'KRW-'+c for c in coins})
        for c, n in coins.items():
            out.setdefault(n.replace(' ', '').upper(), 'KRW-'+c)
            out.setdefault(c, 'KRW-'+c)
        from . import sources
        client = sources.Client(self.app.research_cache, {})
        for r in client.optional('국내 종목', client.table, 'metadata/corpList') or []:
            if r.get('시장구분') in ('유가', '코스닥') and r.get('종목코드'):
                key = r['종목코드']+('.KS' if r['시장구분'] == '유가' else '.KQ')
                out.setdefault(r['종목코드'], key)
                out.setdefault(str(r['회사명']).replace(' ', '').upper(), key)
        for r in client.optional('미국 종목', client.table, 'edgar/tickers/tickers') or []:
            if r.get('is_exchange_listed') and r['ticker'].isalpha():
                out.setdefault(r['ticker'], r['ticker'])
        return out

    def learn(self, files):
        got = habits.read(files, self.names())
        trades = got['trades']
        check(len(trades) >= habits.LEAST, f"매수·매도 기록이 {len(trades)}번뿐입니다. {habits.LEAST}번 이상 있어야 습관을 배울 수 있습니다."
              + (f" 찾지 못한 종목: {', '.join(n for n, _ in got['unknown'][:4])}" if got['unknown'] else ''))
        count = {}
        for _, k, _ in trades:
            count[k] = count.get(k, 0)+1
        keep = sorted(count, key=lambda k: -count[k])[:20]
        known = self.assets.catalog(assets.KINDS)
        back = {}
        for name, key in self.names().items():
            back.setdefault(key, name)
        items = {k: known.get(k) or ('alt' if k.startswith('KRW-') else 'stock', back.get(k, k)) for k in keep}
        good, bad = self.assets.load(items)
        check(good, '파일에 있는 종목의 시세를 받지 못했습니다. 잠시 뒤 다시 넣어 주세요.')
        used = [t for t in trades if t[1] in good]
        w, stat = habits.copy(assets.grid(good), used)
        with self.lock:
            # The file itself and its other columns are gone here. Only the fly and these counts stay.
            self.data['habit'] = dict(stat, w=lean(w), at=stamp(), unknown=got['unknown'], missing=bad,
                                      items={k: [x['kind'], x['name']] for k, x in good.items()})
            self._save()

    # ---- ten-minute test ----
    def _say(self, **k):
        with self.lock:
            self.live.update(k)

    def _seeds(self, g):
        until = flies.split(g)[1]
        rules = list(RULES)
        lab = getattr(self.app, 'observation', None)
        for r in (lab.lab.data['reports'] if lab else [])[:20]:      # what the lab has read since
            if r.get('kind') and r.get('params') and (r['kind'], tuple(r['params'])) not in [(k, p) for k, p, _ in rules]:
                rules.append((r['kind'], tuple(r['params']), r['title']))
        out, taught = [], []
        for i, (kind, params, title) in enumerate(rules[:16]):
            if self.halt.is_set():
                break
            self._say(taught=len(taught), rule=title)
            try:
                w = flies.from_rule(g, kind, params, until, i)
            except (ValueError, IndexError, FloatingPointError):
                w = None
            if w is not None:
                out.append(w)
                taught.append(title)
        return out, taught

    def test(self, kinds, seconds, auto=False):
        """Prices, lab rules, breeding, exam. Everything a version needs to explain itself is stored with it."""
        began = time.monotonic()
        self.phase = '시세 받는 중'
        items = self.assets.catalog(kinds)
        habit = self.data['habit']
        if habit:
            items.update({k: tuple(v) for k, v in habit['items'].items() if v[0] in kinds})
        circuit = self.data.get('circuit')
        wired = rewards.cells(circuit['rows']) if circuit and circuit['enabled'] else []
        if rewards.needs_filings(wired) and 'stock' in kinds:
            items.update({k: ('stock', n) for k, n in insiders.SHARES.items()})     # the usual shares hardly ever have an insider purchase
        good, bad = self.assets.load(items, lambda i, n, name: self._say(loaded=i, total=n, name=name))
        check(len(good) >= (1 if kinds == ['btc'] else 2), '시세를 충분히 받지 못했습니다. 인터넷 연결을 확인하고 다시 누르세요.')
        g = assets.grid(good)
        self.phase = '연구실 규칙 배우는 중'
        seeds, taught = self._seeds(g)
        mine = np.array(habit['w']) if habit else None
        now = self.version()
        before = (now or {}).get('cues')
        if now:
            seeds.insert(0, rewards.rewire(np.array(now['w']), before['signals'] if before else [], wired))      # each round starts from the version in use: that is the recursion
        if mine is not None:
            seeds.insert(0, mine)
        notes = None
        if wired:
            filings = None
            if rewards.needs_filings(wired) and 'stock' in kinds:
                self.phase = '내부자 공시 받는 중'
                filings = self.filings(good, g['days'][0])
            self.phase = '보상회로 배우는 중'
            g, first, notes = rewards.wire(g, good, circuit, filings)
            notes['rev'] = circuit['rev']
            if first is not None:
                seeds.append(first)
                taught.append('시냅스 보상회로')
        self.phase = '초파리 시험 중'
        left = max(5, seconds-(time.monotonic()-began)-8)
        r = flies.breed(g, seeds, FLIES, left, self._say, self.halt.is_set, seed=secrets.randbelow(2**31))
        check(r['w'] is not None and not self.halt.is_set(), '시험을 멈췄습니다.')
        self.phase = '처음 보는 기간으로 채점 중'
        recent = [e for e in self.data['exams'] if (datetime.fromisoformat(stamp())-datetime.fromisoformat(e['at'])).days < 7 and e['kinds'] == sorted(kinds)]
        card = flies.exam(r['w'], g, len(recent)+1)
        if notes:
            rewards.follow(r['w'], g, notes, wired)
        rivals = {}
        for name, w in (('mine', mine), ('now', np.array(now['w']) if now else None)):
            if w is not None:
                field = g
                if flies.extra(w) and before['signals'] != wired:       # the version in use reads its own signals, not the new ones
                    field = dict(g, cue=rewards.senses(g, good, before['signals'], before['days'],
                                                      self.filings(good, g['days'][0]) if rewards.needs_filings(before['signals']) else None)[0])
                e = flies.exam(w, field, 1)
                rivals[name] = {k: e[k] for k in ('gain', 'drop', 'trades', 'curve')}
        v = dict(id=secrets.token_hex(8), n=max([x['n'] for x in self.data['versions']], default=0)+1, at=stamp(), kinds=sorted(kinds), w=lean(r['w']),
                 exam=card, rivals=rivals, flies=r['tested'], generations=r['generations'], history=r['history'][-120:], taught=taught, missing=bad,
                 assets={k: [x['kind'], x['name']] for k, x in good.items()}, seconds=round(time.monotonic()-began), habit=bool(habit), auto=auto,
                 parent=now['n'] if now else None, reward=notes, cues=dict(signals=wired, days=circuit['days']) if wired else None)
        with self.lock:
            self.data['exams'] = (self.data['exams']+[dict(at=v['at'], kinds=v['kinds'])])[-60:]
            used = self.data['use']
            old = [x for x in self.data['versions'] if x['id'] == used]
            rest = [x for x in self.data['versions'] if x['id'] != used][-10:]
            self.data['versions'] = sorted(old+rest+[v], key=lambda x: x['n'])
            self.data.update(last=v['id'], day=v['at'][:10], issue='')
            # Left to itself it may change the practice book only, and only for a version that passed and beat the one in use.
            if auto and card['passed'] and (not now or card['gain'] > rivals['now']['gain']):
                self.data['use'] = v['id']
            self._save()
        return v

    def _run(self, kinds, seconds, auto=False):
        try:
            with TURN:
                self.test(kinds, seconds, auto)
        except Exception as exc:
            with self.lock:
                self.data['issue'] = str(exc) if isinstance(exc, MarketError) else '시험을 마치지 못했습니다. 잠시 뒤 다시 누르세요.'
            if not isinstance(exc, MarketError):
                print('10분 시험 오류', type(exc).__name__, flush=True)
        finally:
            with self.lock:
                self.running, self.phase, self.live = False, '', {}
            self.wake.set()

    def start(self, kinds, auto=False, seconds=MINUTES*60):
        with self.lock:
            check(not self.running, '이미 시험하고 있습니다.')
            self.running, self.phase = True, '차례를 기다리는 중'
            self.live = dict(began=time.monotonic(), seconds=0)
            self.data['issue'] = ''
            self.halt.clear()
        threading.Thread(target=self._run, args=(list(kinds), seconds, auto), daemon=True, name='arena').start()

    def filings(self, items, first):
        """Insider filings of the US shares among these."""
        return self.insiders.load([k for k, x in items.items() if x['kind'] == 'stock' and '.' not in k and not k.startswith('KRW-')], first)

    # ---- practice book ----
    def version(self, ident=None):
        ident = ident or self.data['use']
        return next((v for v in self.data['versions'] if v['id'] == ident), None)

    def wishes(self, w, items, held, seen, cues=None):
        """What this fly wants now, for things whose newest close it has not judged yet. held: {key: (kind, name, won paid per unit)}

        cues: the signals wired into this fly and how long they stay lit. Without today's filings no US share is judged; it waits.
        """
        names = {**items, **{k: h[:2] for k, h in held.items()}}
        good, _ = self.assets.load({k: tuple(v) for k, v in names.items()})
        price = self.assets.now(list(good))
        fresh, wired, filings, blind = [], cues['signals'] if cues else [], {}, ()
        if rewards.needs_filings(wired):
            shares = {k: x for k, x in good.items() if x['kind'] == 'stock' and '.' not in k and not k.startswith('KRW-')}
            try:
                filings = self.filings(shares, str(toss.now().year-1)) if shares else {}
            except MarketError:
                blind = shares
        for k, x in good.items():
            day = x['rows'][-1][0]
            if k in price and seen.get(k) != day and k not in blind:
                c, h, l, vol = np.array([r[1:] for r in x['rows'][-260:]], float).T
                own = held.get(k)
                gain = np.clip((price[k][0]/own[2]-1)*4, -1.5, 1.5) if own else 0.
                lit = np.array([[signals.cue(signals.fires(s, x['rows'], filings.get(k)), cues['days'])[-1] for s in wired]]) if wired else None
                p = float(flies.think(w[None], flies.features(c, h, l, vol)[-1:], np.array([[1. if own else 0.]]), np.array([[gain]]), lit)[0, 0])
                fresh.append((k, day, p, bool(own)))
        return names, fresh, price

    def tick(self):
        """One look at the market with the version in use. Fills at the price seen now; a shut market waits for its next close."""
        with self.app.lock:
            book = self.app.read(MODE)
        with self.lock:
            v = self.version()
        if not book or book['paused'] or not v:
            return
        names, fresh, price = self.wishes(np.array(v['w']), v['assets'], {k: (h['kind'], h['name'], h['price']) for k, h in book['held'].items()}, book['seen'], v.get('cues'))
        with self.app.lock:
            now = self.app.read(MODE)
            if not now or now['id'] != book['id'] or now['paused']:
                return
            for k, h in book['held'].items():
                if k in price:
                    h['last'] = price[k][0]
            for k, day, p, own in fresh:
                book['seen'][k] = day
                if own and p <= .45:
                    book['orders'][k] = dict(side='SELL', day=day, p=p)
                elif not own and p > .55 and p > book['orders'].get(k, {}).get('p', 0):
                    book['orders'][k] = dict(side='BUY', day=day, p=p)
                else:
                    book['orders'].pop(k, None)
            for k, o in sorted(book['orders'].items(), key=lambda kv: (kv[1]['side'] == 'BUY', -kv[1]['p'])):
                if k not in price or price[k][1] <= o['day']:
                    continue
                fee, paid = assets.COST[names[k][0]], price[k][0]
                if o['side'] == 'SELL' and k in book['held']:
                    h = book['held'].pop(k)
                    got = int(h['qty']*paid*(1-fee))
                    book['cash'] += got
                    self._note(book, k, names[k][1], 'SELL', got, got-h['cost'])
                elif o['side'] == 'BUY' and k not in book['held'] and len(book['held']) < 5:
                    equity = self.equity(book)
                    spend = min(book['cash'], int(equity*flies.SLOT))
                    if spend >= 5000:
                        book['held'][k] = dict(kind=names[k][0], name=names[k][1], qty=spend*(1-fee)/paid, price=paid, last=paid, cost=spend, day=stamp())
                        book['cash'] -= spend
                        self._note(book, k, names[k][1], 'BUY', spend, None)
                book['orders'].pop(k, None)
            book['checked'], book['checks'] = stamp(), book['checks']+1
            day, value = stamp()[:10], self.equity(book)
            if book['marks'] and book['marks'][-1][0] == day:
                book['marks'].pop()
            book['marks'] = (book['marks']+[[day, value]])[-400:]
            self.app.save(book)

    @staticmethod
    def _note(book, key, name, side, money, profit):
        book['log'].insert(0, dict(at=stamp(), key=key, name=name, side=side, money=money, profit=profit))
        del book['log'][200:]

    @staticmethod
    def equity(book):
        return int(book['cash']+sum(h['qty']*h['last']*(1-assets.COST[h['kind']]) for h in book['held'].values()))

    # ---- screen ----
    def show(self, v, full=False):
        if not v:
            return None
        e = v['exam']
        out = {k: v[k] for k in ('id', 'n', 'at', 'kinds', 'flies', 'generations', 'seconds', 'habit', 'auto', 'parent')}
        out.update(gain=e['gain'], hold=e['hold'], passed=e['passed'], start=e['start'], end=e['end'], old='cues' not in v)     # scored before Friday wishes were filled on Monday
        if full:
            out['reward'] = v.get('reward')
            step = max(1, len(e['curve'])//160)
            pick = [*range(0, len(e['curve']), step), len(e['curve'])-1]

            def thin(c):
                return [c[i] for i in pick] if len(c) == len(e['curve']) else []
            out.update(curve=thin(e['curve']), base=thin(e['base']), days=[e['days'][i] for i in pick], rules=e['rules'], drop=e['drop'], holdDrop=e['holdDrop'],
                       learned=e.get('learned'), learnedHold=e.get('learnedHold'), trades=e['trades'], won=e['won'], closed=e['closed'], luck=e['luck'], attempts=e['attempts'], taught=v['taught'], missing=v['missing'],
                       assets=[[k, *x] for k, x in v['assets'].items()], history=v['history'],
                       rivals={k: dict(gain=r['gain'], trades=r['trades'], curve=thin(r['curve'])) for k, r in v['rivals'].items()})
        return out

    def view(self):
        with self.app.lock:
            book = self.app.read(MODE)
        with self.lock:
            d = self.data
            habit = {k: v for k, v in d['habit'].items() if k not in ('w', 'items')} if d['habit'] else None
            live = dict(self.live)
            if 'began' in live:
                live['seconds'] = round(time.monotonic()-live.pop('began'))
            out = dict(kinds=d['kinds'], names=assets.KINDS, running=self.running, phase=self.phase, live=live, issue=self.fault or d['issue'],
                       minutes=MINUTES, habit=habit, auto=d['auto'], use=d['use'], result=self.show(self.version(d['last']), True) if d['last'] else None,
                       versions=[self.show(v) for v in reversed(d['versions'])], book=None)
        if book:
            value = self.equity(book)
            out['book'] = dict(id=book['id'], amount=book['amount'], equity=value, cash=book['cash'], profit=value-book['amount'], rate=100*(value/book['amount']-1),
                               paused=book['paused'], checked=book['checked'], checks=book['checks'], log=book['log'][:12], marks=book['marks'][-120:],
                               held=[dict(key=k, name=h['name'], kind=h['kind'], value=int(h['qty']*h['last']), rate=100*(h['last']/h['price']-1)) for k, h in book['held'].items()],
                               orders=[dict(name=(self.version() or {'assets': {}})['assets'].get(k, ['', k])[1], side=o['side']) for k, o in book['orders'].items()])
        return out

    def circuit(self, p):
        """The page where a member wires inputs, outcomes and rewards. A draft changes nothing until it is applied, and then only the next test."""
        action = p['action']
        fields = dict(circuit=(), read=('name',), design=('text', 'rows', 'days'), applyCircuit=('rows', 'days', 'enabled', 'rev'))
        check(set(p) == {'action', *fields[action]}, '회로 입력을 확인하세요.')
        if action == 'read':
            check(isinstance(p['name'], str) and 0 < len(p['name'].strip()) <= 100 and p['name'].isprintable(), '입력을 한 문장으로 적어 주세요.')
            return wiring.understand(p['name'], self.app.local_settings)
        if action == 'design':
            return wiring.design(p['text'], p['rows'], p['days'], self.app.local_settings, self.app.ai)
        with self.lock:
            d = self.data.get('circuit') or rewards.blank()
            if action == 'applyCircuit':
                check(not self.running, '시험이 끝난 뒤 적용하세요.')
                check(type(p['rev']) is int and d['rev'] == p['rev'], '다른 창에서 회로가 바뀌었습니다. 새로고침하세요.')
                check(type(p['enabled']) is bool, '사용 설정을 확인하세요.')
                prior = self.data
                d = dict(rows=rewards.validate(p['rows'], p['days']), days=p['days'], enabled=p['enabled'], rev=d['rev']+1)
                self.data = dict(prior, circuit=d)
                try:
                    self._save()
                except Exception:
                    self.data = prior
                    raise
            last = self.version(self.data['last']) if self.data['last'] else None
            return dict(rows=[dict(r, label=signals.label(r['signal'])) for r in d['rows']], days=d['days'], enabled=d['enabled'], rev=d['rev'], running=self.running,
                        ideas=rewards.IDEAS, outputs=rewards.OUT, periods=rewards.DAYS, most=rewards.MAX,
                        channels=[dict(key=k, name=v[0], does=rewards.MEANING[k]) for k, v in rewards.LEVELS.items()],
                        last=dict(n=last['n'], rev=last['reward']['rev'], rows=last['reward']['rows']) if last and last.get('reward') else None)

    def handle(self, p):
        action = p.get('action')
        if action in ('circuit', 'read', 'design', 'applyCircuit'):
            return self.circuit(p)
        fields = dict(status=(), start=('kinds',), stop=(), learn=('files',), forget=(), use=('id',), auto=('on',), open=('amount',),
                      pause=('id',), resume=('id',), close=('id', 'confirm'))
        check(action in fields and set(p) == {'action', *fields[action]}, '입력을 확인하세요.')
        if action == 'start':
            kinds = p['kinds']
            check(isinstance(kinds, list) and kinds and set(kinds) <= set(assets.KINDS) and len(set(kinds)) == len(kinds), '시험할 종류를 하나 이상 고르세요.')
            with self.lock:
                self.data['kinds'] = [k for k in assets.KINDS if k in kinds]
                self._save()
            self.start(self.data['kinds'])
        elif action == 'stop':
            self.halt.set()
        elif action == 'learn':
            check(not self.running, '시험이 끝난 뒤 파일을 넣어 주세요.')
            self.learn(p['files'])
        elif action == 'forget':
            with self.lock:
                self.data['habit'] = None
                self._save()
        elif action == 'auto':
            check(type(p['on']) is bool)
            with self.lock:
                self.data['auto'] = p['on']
                self._save()
        elif action == 'use':
            with self.lock:
                check(isinstance(p['id'], str) and self.version(p['id']), '판을 찾지 못했습니다.')
                self.data['use'] = p['id']
                self._save()
            self._fresh(None)
        elif action == 'open':
            check(type(p['amount']) is int and 10_000 <= p['amount'] <= 1_000_000_000, '금액은 1만 원부터 10억 원까지 원 단위로 입력하세요.')
            check(self.version(), '먼저 시험을 하고 쓸 판을 고르세요.')
            with self.app.lock:
                check(not self.app.read(MODE), '이미 모의 장부가 있습니다.')
                self.app.save(dict(mode=MODE, id=secrets.token_hex(16), amount=p['amount'], cash=p['amount'], held={}, orders={}, seen={}, log=[], marks=[],
                                   paused=False, checked='', checks=0, opened=stamp()))
        elif action in ('pause', 'resume', 'close'):
            with self.app.lock:
                book = self.app.read(MODE)
                check(book and book['id'] == p['id'], '장부가 바뀌었습니다. 다시 누르세요.')
                if action == 'close':
                    check(p['confirm'] == '모의 장부 지우기' and book['paused'], '먼저 멈춘 뒤 지울 수 있습니다.')
                    with self.app.db:
                        self.app.db.execute('DELETE FROM books WHERE mode=?', (MODE,))
                else:
                    book.update(id=secrets.token_hex(16), paused=action == 'pause', orders={})
                    self.app.save(book)
        if action in ('open', 'resume', 'use'):
            self.next = 0
            self.wake.set()
        return self.view()

    def _fresh(self, _):
        """A new version looks at everything again, but keeps what is held."""
        with self.app.lock:
            book = self.app.read(MODE)
            if book:
                book.update(seen={}, orders={}, id=secrets.token_hex(16))
                self.app.save(book)

    def pump(self):
        while not self.app.closed:
            try:
                if time.monotonic() >= self.next and not self.running:
                    self.next = time.monotonic()+600
                    if self.data['auto'] and self.data['versions'] and self.data['day'] != stamp()[:10]:
                        self.start(self.data['kinds'], auto=True, seconds=180)
                    else:
                        self.tick()
            except Exception as exc:
                print('모의 장부 확인 대기', type(exc).__name__, flush=True)
            self.wake.wait(30)
            self.wake.clear()
