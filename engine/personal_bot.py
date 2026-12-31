"""Personal brains and their paper accounts. Virtual money only: no broker, no real order, no other book."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
import json
import re
import secrets
import threading
import time

from . import brain, conversation, explain, market, notes, personal, toss, usage, weekly
from .market import charge

CAPITAL = 10_000_000
MAX_BRAINS = 5
MAX_STOCKS = 14
RATE = dict(KR=Decimal('0.0002'), US=Decimal('0.002'))
STARTERS = ['005930.KS', '000660.KS', 'AAPL', 'MSFT', 'NVDA', '035420.KS']


def number(v):
    return Decimal(str(v))


def equity(b):
    return b['cash']+sum(worth(b, k)[0] for k in b['held'])


def worth(b, key):
    """Value after the exit cost, as in the other paper accounts."""
    h, m = b['held'][key], b['marks'][key]
    gross = number(m['price'])*number(m['fx'])*h['qty']
    return int(gross)-charge(gross*RATE[m['market']]), gross


class Studio:
    def __init__(self, app):
        self.app = app
        self.path = app.research_cache.parent/'personal'/'brains.json'
        self.lock = threading.RLock()
        self.drafts = {}
        self.working = False
        self.wake = threading.Event()
        self.next = 0
        self.fault = ''
        self.data = dict(v=1, brains=[])
        if self.path.is_file():
            try:
                saved = json.loads(self.path.read_text(encoding='utf-8'))
                if saved.get('v') != 1 or not isinstance(saved['brains'], list):
                    raise ValueError
                self.data = saved
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                self.fault = '두뇌 파일을 읽지 못했습니다. 기존 파일은 그대로 두었습니다.'

    def save(self):
        from .lab import atomic
        if self.fault:
            raise notes.NoteError(self.fault)
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        atomic(self.path, json.dumps(self.data, ensure_ascii=False, allow_nan=False).encode())

    def find(self, ident):
        b = next((b for b in self.data['brains'] if b['id'] == ident), None)
        if not b:
            raise notes.NoteError('두뇌를 찾을 수 없습니다.')
        return b

    # ---- companies and prices already on this Mac ----
    def known(self):
        with self.app.lock:
            week = self.app.read(weekly.MODE) or {}
            own = (self.app.read('toss') or {}).get('stocks', {})
        stocks = {**own, **week.get('stocks', {})}
        return week, stocks, conversation.companies(week, own)

    def ticker(self, key, stocks):
        if (stocks.get(key) or {}).get('ticker'):
            return [stocks[key]['ticker']]
        if re.fullmatch(r'\d{6}', key):
            return [key+'.KS', key+'.KQ']
        return [key] if re.fullmatch(r'[A-Z][A-Z.\-]{0,9}', key) else []

    def cached(self, tickers):
        """Bars saved by an earlier check. No request leaves this Mac."""
        for t in tickers:
            path = self.app.research_cache/'daily'/(t+'.json')
            try:
                if path.is_file() and not path.is_symlink():
                    return t, json.loads(path.read_text())['bars']
            except (OSError, ValueError, KeyError, TypeError):
                pass
        return None, None

    def fetch(self, tickers):
        for t in tickers:
            try:
                return t, self.app.week.prices.get(t)['bars']
            except Exception:
                continue
        return None, None

    def collect(self, keys, stocks, online=False):
        """Series by symbol. Going online sends ticker codes only, and only when the person ticked the box."""
        def load(key):
            tickers = self.ticker(key, stocks)
            t, bars = self.cached(tickers)
            if not bars and online:
                t, bars = self.fetch(tickers)
            if not bars and (stocks.get(key) or {}).get('bars'):
                t, bars = (tickers or [None])[0], stocks[key]['bars']
            return key, t, bars
        out, tickers = {}, {}
        with ThreadPoolExecutor(max_workers=4) as pool:
            for key, t, bars in pool.map(load, list(dict.fromkeys(keys))[:40]):
                x = personal.arrays(bars) if bars else None
                if x:
                    out[key], tickers[key] = x, t
        return out, tickers

    def cost(self, series):
        return {k: float(RATE['KR' if re.fullmatch(r'\d{6}', k) else 'US']) for k in series}

    # ---- notes to brain ----
    def analyze(self, req):
        text = notes.gather(req.get('text', ''), req.get('files', []))
        week, stocks, aliases = self.known()
        idx = {n: k for k, _, n, _ in (self.app.insights.index or []) if n and len(n) >= 3}
        pattern = re.compile('|'.join(map(re.escape, sorted(idx, key=len, reverse=True)[:9000]))) if idx else None
        def find(s):
            keys = conversation.mentions(s, aliases)
            if not keys and pattern:
                keys = list(dict.fromkeys(idx[m] for m in pattern.findall(s)))
            return keys
        found = notes.read(text, find)
        old = self.find(req['id']) if req.get('id') else None
        if old:
            seen = {e['id'] for e in old['evidence']}
            found['evidence'] = old['evidence']+[e for e in found['evidence'] if e['id'] not in seen]
            found['trades'] = old['trades']+[t for t in found['trades'] if t not in old['trades']]
        if not found['evidence'] and not found['trades']:
            raise notes.NoteError('투자 원칙이나 매매 기록을 찾지 못했습니다. 손절 기준, 좋아하는 지표, 매수 이유가 적힌 글을 넣어 주세요.')
        mentioned = list(dict.fromkeys(t['symbol'] for t in found['trades']))
        series, tickers = self.collect(mentioned+list(week.get('stocks', {})), stocks, req.get('online') is True)
        draft = dict(id=secrets.token_hex(8), at=time.monotonic(), brain=old['id'] if old else None, evidence=found['evidence'],
                     trades=found['trades'], series=series, tickers=tickers, edits={}, lines=found['lines'], chars=found['chars'],
                     names={k: (aliases.get(k) or [k])[0] for k in mentioned}, manual=old['profile'] if old and old.get('edited') else None)
        with self.lock:
            self.drafts = {k: d for k, d in self.drafts.items() if time.monotonic()-d['at'] < 7200}
            while len(self.drafts) >= 3:
                self.drafts.pop(next(iter(self.drafts)))
            self.drafts[draft['id']] = draft
        return self.draft_view(draft)

    def settle(self, draft):
        evidence = [dict(e, sign=draft['edits'].get(e['id'], e['sign'])) for e in draft['evidence']]
        p = personal.profile(evidence)
        learned = personal.learn(p, draft['trades'], draft['series'])
        p = personal.profile(evidence, learned['used'])
        return evidence, draft['manual'] or p, learned

    def draft_view(self, draft):
        evidence, p, learned = self.settle(draft)
        return dict(draft=draft['id'], brain=draft['brain'], profile=p, evidence=evidence[:60], total=len(evidence), lines=draft['lines'],
                    chars=draft['chars'], trades=[dict(t, name=draft['names'].get(t['symbol'], t['symbol'])) for t in draft['trades'][:30]],
                    tradeTotal=len(draft['trades']), learned=learned['used'], changed=learned['changed'],
                    lacking=[draft['names'].get(k, k) for k in learned['lacking']], styles=notes.STYLE, sights=[n for n, _, _ in notes.SIGHT])

    def adjust(self, req):
        with self.lock:
            draft = self.drafts.get(req.get('draft'))
        if not draft:
            raise notes.NoteError('읽은 기록이 만료됐습니다. 다시 읽어 주세요.')
        if 'signs' in req:
            ids = {e['id'] for e in draft['evidence']}
            if not isinstance(req['signs'], dict) or any(k not in ids or v not in (-1, 0, 1) for k, v in req['signs'].items()):
                raise notes.NoteError('문장 선택을 확인하세요.')
            draft['edits'].update(req['signs'])
            draft['manual'] = None
        if 'profile' in req:
            draft['manual'] = personal.valid(req['profile'])
        return self.draft_view(draft)

    def create(self, req):
        with self.lock:
            draft = self.drafts.get(req.get('draft'))
        if not draft:
            raise notes.NoteError('읽은 기록이 만료됐습니다. 다시 읽어 주세요.')
        name = self.title(req.get('name'))
        evidence, p, _ = self.settle(draft)
        learned = personal.learn(p, draft['trades'], draft['series'])
        test = personal.trial(p, draft['trades'], draft['series'], self.cost(draft['series']))
        level = personal.tune(p, learned['plastic'], draft['series'])
        body = dict(name=name, profile=p, plastic=learned['plastic'], level=level, learned=learned['used'], changed=learned['changed'],
                    evidence=[e for e in evidence if e['sign']][:60], trades=draft['trades'][:400], test=test, edited=bool(draft['manual']),
                    universe=list(dict.fromkeys(draft['tickers'].values()))[:MAX_STOCKS], updated=toss.now().isoformat(timespec='seconds'))
        with self.lock:
            if draft['brain']:
                self.find(draft['brain']).update(body)
                ident = draft['brain']
            else:
                if len(self.data['brains']) >= MAX_BRAINS:
                    raise notes.NoteError(f'두뇌는 {MAX_BRAINS}개까지 만들 수 있습니다. 쓰지 않는 두뇌를 지워 주세요.')
                ident = secrets.token_hex(8)
                self.data['brains'].insert(0, dict(body, id=ident, created=body['updated'], bot=None))
            self.save()
            self.drafts.pop(draft['id'], None)
        self.wake.set()
        return dict(self.view(), made=ident)

    def snapshot(self, ident):
        """Frozen when a real session starts. Later edits to the brain never change a running session."""
        with self.lock:
            b = self.find(ident)
            return dict(id=b['id'], name=b['name'], profile=personal.valid(json.loads(json.dumps(b['profile']))), plastic=b['plastic'], level=list(b['level']))

    @staticmethod
    def title(name):
        name = ' '.join(name.split()) if isinstance(name, str) else ''
        if not 1 <= len(name) <= 24:
            raise notes.NoteError('두뇌 이름을 24자 이내로 적어 주세요.')
        return name

    # ---- share ----
    def export(self, ident):
        with self.lock:
            b = self.find(ident)
            return dict(kind='brain-trading-brain', v=1, name=b['name'], profile=b['profile'], plastic=b['plastic'], level=b['level'], learned=b['learned'])

    def load(self, data):
        if not isinstance(data, dict) or data.get('kind') != 'brain-trading-brain' or data.get('v') != 1 or set(data)-{'kind', 'v', 'name', 'profile', 'plastic', 'level', 'learned'}:
            raise notes.NoteError('이 앱에서 내보낸 두뇌 파일이 아닙니다.')
        p, plastic, name = personal.valid(data.get('profile')), personal.open_plastic(data.get('plastic')), self.title(data.get('name'))
        week, stocks, _ = self.known()
        series, tickers = self.collect(list(week.get('stocks', {})), stocks)
        # Calibrate on this Mac's prices. A number from someone else's file is not trusted.
        level = personal.tune(p, plastic, series) if series else [0., 1.]
        now = toss.now().isoformat(timespec='seconds')
        ident = secrets.token_hex(8)
        test = personal.trial(p, [], series, self.cost(series))
        with self.lock:
            if len(self.data['brains']) >= MAX_BRAINS:
                raise notes.NoteError(f'두뇌는 {MAX_BRAINS}개까지 넣을 수 있습니다.')
            learned = data.get('learned')
            self.data['brains'].insert(0, dict(id=ident, name=name, profile=p, plastic=plastic, level=level, evidence=[], trades=[], test=test,
                learned=learned if type(learned) is int and 0 <= learned <= 400 else 0, changed=0, edited=True, imported=True,
                universe=list(tickers.values())[:MAX_STOCKS], created=now, updated=now, bot=None))
            self.save()
        return dict(self.view(), made=ident)

    # ---- paper account ----
    def bot(self, req):
        with self.lock:
            b, do = self.find(req.get('id')), req.get('do')
            if do == 'start' and not b['bot']:
                b['bot'] = dict(cash=CAPITAL, capital=CAPITAL, held={}, marks={}, pending=[], orders=[], daily=[], views=[], running=True, sessions=0, turnDay='',
                                decided='', opened=toss.now().isoformat(timespec='seconds'), tick='', note='첫 점검을 기다리고 있습니다.')
            elif do == 'resume' and b['bot']:
                b['bot'].update(running=True, note='다시 시작했습니다. 다음 점검을 기다립니다.')
            elif do == 'pause' and b['bot']:
                b['bot'].update(running=False, pending=[], note='멈췄습니다. 대기 중인 가상 주문은 취소했습니다.')
            elif do == 'reset' and b['bot'] and not b['bot']['running']:
                b['bot'] = None
            else:
                raise notes.NoteError('지금 할 수 없는 요청입니다.')
            self.save()
        if do in ('start', 'resume'):
            self.next = 0
            self.wake.set()
        return self.view()

    def pump(self):
        while not self.app.closed:
            try:
                if time.monotonic() >= self.next and any(b['bot'] and b['bot']['running'] for b in self.data['brains']) and not self.fault:
                    self.refresh()
            except Exception as exc:
                self.next = time.monotonic()+600
                print('개인 두뇌 점검 보류', type(exc).__name__, flush=True)
            self.wake.wait(30)
            self.wake.clear()

    def refresh(self):
        with self.lock:
            active = [(b['id'], list(b['universe'])) for b in self.data['brains'] if b['bot'] and b['bot']['running']]
        if not active:
            return
        self.working = True
        try:
            _, stocks, _ = self.known()
            by = {s.get('ticker'): s for s in stocks.values() if s.get('ticker')}
            wanted = list(dict.fromkeys(t for _, u in active for t in (u or STARTERS)))
            if any(not t.endswith(('.KS', '.KQ')) for t in wanted):
                wanted.append(market.FX)
            def load(t):
                try:
                    return t, self.app.week.prices.get(t)
                except Exception:
                    return t, None
            with ThreadPoolExecutor(max_workers=4) as pool:
                data = {t: d for t, d in pool.map(load, wanted) if d and not d.get('cached')}
            for ident, universe in active:
                with self.lock:
                    b = next((b for b in self.data['brains'] if b['id'] == ident), None)
                    if b and b['bot'] and b['bot']['running']:
                        draft = json.loads(json.dumps(b['bot']))
                        self.step(b, draft, {t: data[t] for t in (universe or STARTERS) if t in data}, data.get(market.FX), by)
                        b['bot'] = draft
                        self.save()
            self.next = time.monotonic()+1800
        finally:
            self.working = False

    def step(self, b, bot, data, fx, by):
        """Fill earlier decisions at the first later close, then decide again only when a new close has arrived."""
        now, p = toss.now(), b['profile']
        rows = {}
        for t, d in data.items():
            region = 'KR' if t.endswith(('.KS', '.KQ')) else 'US'
            bars = d['bars'][-260:]
            zone = toss.KST if region == 'KR' else toss.ET
            if not weekly.price_ok(d, region, now) or region == 'US' and (not fx or (now.astimezone(zone).date()-date.fromisoformat(fx['bars'][-1][0])).days > 5):
                continue
            x = personal.arrays(bars)
            if x is None:
                continue
            key = t.split('.')[0]
            rate = float(fx['bars'][-1][1]) if region == 'US' else 1.
            stock = by.get(t) or {}
            rows[key] = dict(x=x, bars=bars, market=region, fx=rate, stock=stock, name=stock.get('name') or d['name'], today=now.astimezone(zone).date().isoformat())
            bot['marks'][key] = dict(price=bars[-1][1], day=bars[-1][0], fx=rate, market=region, name=rows[key]['name'])
        self.fills(bot, rows)
        latest = '|'.join(sorted({r['market']+r['bars'][-1][0] for r in rows.values()}))
        if rows and latest != bot['decided']:
            # Korea and the US close on different hours of one day. Count that day once.
            today = now.date().isoformat()
            bot['sessions'] += bool(bot['turnDay']) and bot['turnDay'] != today
            bot['turnDay'] = today
            self.decide(b, bot, rows)
            bot['decided'] = latest
        value = equity(bot)
        day = now.date().isoformat()
        bot['daily'] = [r for r in bot['daily'] if r[0] != day][-400:]+[[day, value]]
        bot['tick'] = now.isoformat(timespec='seconds')
        waits = len(bot['pending'])
        bot['note'] = (f'가상 주문 {waits}건이 다음 종가를 기다립니다.' if waits else '최신 종가로 점검을 마쳤습니다.' if rows else '시세를 확인하지 못해 다음 점검을 기다립니다.')

    def fills(self, bot, rows):
        rest = []
        for o in bot['pending']:
            r = rows.get(o['symbol'])
            bar = next((v for v in r['bars'] if v[0] > o['after']), None) if r else None
            if not bar:
                rest.append(o)
                continue
            if bar[4] <= 0:
                continue
            gross = number(bar[1])*number(r['fx'])
            rate = RATE[r['market']]
            if o['side'] == 'SELL':
                h = bot['held'].pop(o['symbol'], None)
                if not h:
                    continue
                qty = h['qty']
                net = int(gross*qty)-charge(gross*qty*rate)
                bot['cash'] += net
            else:
                qty = min(o['qty'], int(number(bot['cash'])/(gross*(1+rate))))
                while qty > 0 and charge(gross*qty)+charge(gross*qty*rate) > bot['cash']:
                    qty -= 1
                if qty <= 0:
                    continue
                net = charge(gross*qty)+charge(gross*qty*rate)
                bot['cash'] -= net
                h = bot['held'].setdefault(o['symbol'], dict(qty=0, cost=0., day=bar[0], parts=0))
                h['cost'] = round((h['cost']*h['qty']+bar[1]*qty)/(h['qty']+qty), 6)
                h['qty'] += qty
                h['parts'] += 1
            bot['orders'].insert(0, dict(symbol=o['symbol'], name=r['name'], market=r['market'], side=o['side'], qty=qty, price=bar[1], day=bar[0], net=net, reason=o['reason']))
        bot['pending'] = rest
        del bot['orders'][200:]

    def decide(self, b, bot, rows):
        p, rules = b['profile'], b['profile']['rules']
        f, delta = personal.fly(p, b['plastic'], b['name']), brain.decode(b['plastic'])
        total, views, ranks = equity(bot), [], []
        busy = {o['symbol'] for o in bot['pending']}
        turn = bot['sessions'] % p['pace'] == 0
        for key, r in rows.items():
            full = r['stock'].get('features') if (r['stock'].get('bars') or [[None]])[-1][0] == r['bars'][-1][0] else None
            obs = full or personal.experiment.inputs(r['x'], len(r['x']['c'])-1)
            neural = personal.sense(f, obs, delta, b['level'])
            score, taste, covered = personal.blend(p, personal.style(r['x'], stock=r['stock']), neural)
            views.append(dict(symbol=key, name=r['name'], market=r['market'], score=round(score, 3), neural=round(neural, 3), taste=round(taste, 3),
                              covered=covered, action='관망', reason=''))
            ranks.append((score, key))
        usage.record('trial', len(ranks))
        view = {v['symbol']: v for v in views}
        def order(key, side, qty, reason):
            busy.add(key)
            view[key].update(action='매도 대기' if side == 'SELL' else '매수 대기', reason=reason)
            bot['pending'].append(dict(symbol=key, name=view[key]['name'], side=side, qty=qty, after=rows[key]['today'], reason=reason))
        for key, h in bot['held'].items():
            if key not in rows:
                continue
            why = personal.leave(p, rows[key]['x'], h['cost'])
            if not why and turn and view[key]['score'] <= 0:
                why = f"종합 점수가 {view[key]['score']:+.2f}로 내려갔습니다."
            if key in busy:
                view[key].update(action='주문 대기')
            elif why:
                order(key, 'SELL', h['qty'], why)
            else:
                view[key].update(action='보유', reason='매도 기준에 닿지 않았습니다.')
        going = {o['symbol'] for o in bot['pending'] if o['side'] == 'SELL'}
        room = p['slots']-len([k for k in bot['held'] if k not in going])-len([o for o in bot['pending'] if o['side'] == 'BUY' and o['symbol'] not in bot['held']])
        spent = 0
        keep = int(total*(rules['cash'] or 0)/100)
        for score, key in sorted(ranks, reverse=True):
            r, v, held = rows[key], view[key], bot['held'].get(key)
            if key in busy:
                continue
            price = r['x']['c'][-1]*r['fx']
            qty = personal.size(p, total, price, float(RATE[r['market']]))
            budget = int(bot['cash']-spent-keep)
            stop = (f'점수가 낮습니다({score:+.2f}).' if score <= .05 else
                    f"성향의 {100-v['covered']}%를 차지하는 자료가 없어 보류합니다." if v['covered'] < 60 else
                    '앱의 기본 투자 원칙을 모두 충족하지 못했습니다.' if p['principles'] and not (r['stock'].get('analysis') or {}).get('buy') else
                    personal.gate(p, r['x']) or
                    ('' if turn or personal.eager(p) else f"{p['pace']}거래일마다 새로 고릅니다.") or
                    ('정한 횟수만큼 나눠 샀습니다.' if held and held['parts'] >= int(rules['split'] or 1) else '') or
                    (f"보유 한도 {p['slots']}종목을 채웠습니다." if not held and room <= 0 else '') or
                    ('배정한 금액으로 1주도 살 수 없습니다.' if min(qty, int(budget/(price*(1+float(RATE[r['market']]))))) < 1 else ''))
            if stop:
                if not held:
                    v['reason'] = stop
                continue
            qty = min(qty, int(budget/(price*(1+float(RATE[r['market']])))))
            room -= not held
            spent += charge(number(price)*qty*(1+RATE[r['market']]))
            order(key, 'BUY', qty, f'점수 {score:+.2f} · 성향 {v["taste"]:+.2f}, 신경망 {v["neural"]:+.2f}')
        bot['views'] = sorted(views, key=lambda v: -v['score'])

    # ---- screen ----
    def account(self, b):
        bot = b['bot']
        if not bot:
            return None
        value, now = equity(bot), toss.now()
        held = [dict(symbol=k, name=bot['marks'][k]['name'], market=bot['marks'][k]['market'], qty=h['qty'], cost=h['cost'], price=bot['marks'][k]['price'],
                     day=bot['marks'][k]['day'], change=round(100*(bot['marks'][k]['price']/h['cost']-1), 2), value=worth(bot, k)[0]) for k, h in bot['held'].items()]
        regions = sorted({m['market'] for k, m in bot['marks'].items() if k in bot['held'] or any(o['symbol'] == k for o in bot['pending'])})
        return dict(running=bot['running'], cash=bot['cash'], value=value, profit=value-bot['capital'], rate=round(100*(value/bot['capital']-1), 3),
                    capital=bot['capital'], held=held, pending=[{k: o[k] for k in ('symbol', 'name', 'side', 'qty', 'reason')} for o in bot['pending']],
                    orders=bot['orders'][:15], daily=bot['daily'][-60:], views=bot['views'], note=bot['note'], tick=bot['tick'], opened=bot['opened'],
                    next=[explain.next_close(r, max(m['day'] for m in bot['marks'].values() if m['market'] == r), now)['text'] for r in regions] if bot['running'] else [])

    def view(self):
        with self.lock:
            brains = [dict({k: b.get(k) for k in ('id', 'name', 'profile', 'learned', 'changed', 'test', 'created', 'updated', 'imported')},
                           evidence=b['evidence'][:12], sentences=len(b['evidence']), trades=len(b['trades']), stocks=len(b['universe']), account=self.account(b))
                      for b in self.data['brains']]
        return dict(brains=brains, limit=MAX_BRAINS, working=self.working, fault=self.fault, styles=notes.STYLE,
                    sights=[[n, s] for n, _, s in notes.SIGHT], standard=dict(personal.DEFAULT, root=brain.FOUNDERS[0]))

    def picture(self, ident):
        with self.lock:
            b = json.loads(json.dumps({k: self.find(ident)[k] for k in ('profile', 'plastic', 'level')}))
        _, stocks, _ = self.known()
        rows = [s for s in stocks.values() if len(s.get('bars') or []) >= 121]
        if not rows:
            raise notes.NoteError('계산할 시세가 아직 없습니다. 모의투자 점검이 끝난 뒤 다시 눌러 주세요.')
        shot = personal.look(b['profile'], b['plastic'], max(rows, key=lambda s: bool(s.get('features'))), b['level'])
        if not shot:
            raise notes.NoteError('계산할 시세를 확인하지 못했습니다.')
        return shot

    def handle(self, req):
        do = req.get('action')
        fields = {'status': set(), 'analyze': {'text', 'files', 'id', 'online'}, 'adjust': {'draft', 'signs', 'profile'}, 'create': {'draft', 'name'},
                  'export': {'id'}, 'import': {'data'}, 'bot': {'id', 'do'}, 'delete': {'id', 'confirm'}, 'picture': {'id'}}
        if do not in fields or set(req)-fields[do]-{'action'}:
            raise notes.NoteError('지원하지 않는 요청입니다.')
        if do == 'status':
            return self.view()
        if self.fault:
            raise notes.NoteError(self.fault)
        if do == 'delete':
            with self.lock:
                b = self.find(req.get('id'))
                if req.get('confirm') != b['name']:
                    raise notes.NoteError('두뇌 이름을 똑같이 입력해야 지울 수 있습니다.')
                self.data['brains'].remove(b)
                self.save()
            return self.view()
        return dict(analyze=self.analyze, adjust=self.adjust, create=self.create, bot=self.bot)[do](req) if do in ('analyze', 'adjust', 'create', 'bot') else \
            self.export(req.get('id')) if do == 'export' else self.load(req.get('data')) if do == 'import' else self.picture(req.get('id'))
