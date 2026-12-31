"""Real money for a version from the arena, on the member's own Toss Securities and Upbit accounts.

Only the member can connect, set the amount and start, on this Mac, in this session. Every start is off again after the app closes.
It spends no more than the amount given, sells only what it bought itself, and stops by itself at the day's loss limit or on any answer it cannot explain.
"""
from datetime import datetime
from decimal import ROUND_DOWN, Decimal
import math
import re
import secrets
import threading
import time

import numpy as np

from . import assets, edition, flies, route, toss, upbit
from .market import MarketError, check

MODE = 'arena_cash'
LEAST = 30_000
MOST = 10_000_000
UNPROVEN = 1_000_000       # a version that failed its exam gets a smaller ceiling
START = '실제 돈으로 시작'
SELL = '모두 팔기'
OPEN = ('SUBMITTING', 'UNKNOWN', 'PENDING')
ZERO = Decimal(0)


def stamp():
    return toss.now().astimezone(toss.KST).isoformat(timespec='seconds')


def age(at):
    return (toss.now()-datetime.fromisoformat(at)).total_seconds()


def won(x):
    return int(x.to_integral_value()) if isinstance(x, Decimal) else int(round(x))


def step(price, fund):
    """Korea Exchange price units."""
    if fund:
        return 1 if price < 2000 else 5
    return next(u for top, u in ((2000, 1), (5000, 5), (20_000, 10), (50_000, 50), (200_000, 100), (500_000, 500), (float('inf'), 1000)) if price < top)


class Shut(Exception):
    """The market is not open for this order now."""


class Stocks:
    """Shares and bond funds through the Toss connection made on /connect."""
    def __init__(self, broker):
        self.b = broker

    @staticmethod
    def code(key):
        return key.split('.')[0]

    @staticmethod
    def korean(key):
        return key.endswith(('.KS', '.KQ'))

    def cash(self):
        self.fx = Decimal(str(self.b.fx()))
        return self.b.power('KRW'), self.b.power('USD')

    def prices(self, keys):
        """Won per share."""
        rows = self.b.prices({self.code(k): 'KR' if self.korean(k) else 'US' for k in keys})
        fx = Decimal(str(self.b.fx())) if any(not self.korean(k) for k in keys) else 1
        return {k: toss.decimal(rows[self.code(k)]['lastPrice'])*(1 if self.korean(k) else fx) for k in keys}

    def plan(self, o):
        """Fill in what will be sent, or raise. Whole shares at a limit in Korea, an exact dollar amount in the US."""
        kr = self.korean(o['key'])
        zone, m = (toss.KST, 'KR') if kr else (toss.ET, 'US')
        now = toss.now()
        today = now.astimezone(zone).date().isoformat()
        day = self.b.request('market-calendar/'+m, dict(date=today))['today']
        hours = ((day.get('integrated') or {}) if kr else day).get('regularMarket')
        if day['date'] != today or not hours:
            raise Shut('휴장일입니다.')
        first, last = (datetime.fromisoformat(hours[k]) for k in ('startTime', 'endTime'))
        # Toss takes dollar-amount and fractional orders until one hour before the close.
        if not first <= now < last or not kr and (last-now).total_seconds() <= 3660:
            raise Shut('정규장 시간을 기다립니다.')
        q = self.b.prices({self.code(o['key']): m})[self.code(o['key'])]
        if not q.get('timestamp') or not -5 <= (toss.now()-datetime.fromisoformat(q['timestamp'])).total_seconds() <= 180:
            raise Shut('최근 체결 시세를 기다립니다.')
        price = toss.decimal(q['lastPrice'])
        o['fx'] = '1' if kr else str(self.b.fx())
        if o['side'] == 'BUY':
            if kr:
                unit = step(price, o['kind'] == 'bond' or o['key'] == '069500.KS')
                limit = math.ceil(price*Decimal('1.003')/unit)*unit
                qty = o['krw']//limit
                if qty < 1:
                    raise Shut(f'한 주 값({limit:,}원)이 한 번에 쓸 금액보다 큽니다.')
                o.update(qty=str(qty), limit=str(limit), krw=int(qty*limit))
                need, have = Decimal(qty*limit), self.b.power('KRW')
            else:
                usd = (Decimal(o['krw'])/Decimal(o['fx'])).quantize(Decimal('.01'), ROUND_DOWN)
                if usd < 1:
                    raise Shut('1달러보다 적은 주문입니다.')
                o.update(usd=str(usd))
                need, have = usd, self.b.power('USD')
            if need > have:
                raise Shut('토스증권에 살 수 있는 '+('원화' if kr else '달러')+'가 모자랍니다.')
        else:
            if kr:
                unit = step(price, o['kind'] == 'bond' or o['key'] == '069500.KS')
                o['limit'] = str(max(unit, math.floor(price*Decimal('.997')/unit)*unit))
            can = toss.decimal(self.b.request('sellable-quantity', dict(symbol=self.code(o['key'])), account=True)['sellableQuantity'])
            if can < Decimal(o['qty']):
                raise Shut('토스증권에서 팔 수 있는 수량이 앱의 기록보다 적습니다. 직접 판 것이 있는지 확인하세요.')

    def send(self, o):
        body = dict(symbol=self.code(o['key']), side=o['side'], clientOrderId=o['id'])
        if self.korean(o['key']):
            body.update(orderType='LIMIT', timeInForce='DAY', price=o['limit'], quantity=o['qty'])
        elif o['side'] == 'BUY':
            body.update(orderType='MARKET', orderAmount=o['usd'])
        else:
            body.update(orderType='MARKET', quantity=o['qty'])
        r = self.b.request('orders', account=True, body=body)
        if not r.get('orderId') or r.get('clientOrderId') != o['id']:
            raise toss.BrokerError('주문 응답이 맞지 않습니다.')
        return r['orderId']

    def look(self, o):
        if not o['brokerId']:
            # Toss answers a repeated clientOrderId with the first result and makes no second order. Only seconds after sending, while still running:
            # if the first one never arrived this is the order itself, so it must not happen after a stop or a restart.
            if not o.get('again') or age(o['at']) > 60:
                raise toss.BrokerError('접수 여부 미확인')
            try:
                o['brokerId'] = self.send(o)
            except toss.Rejected as exc:
                o['why'] = str(exc)[:120]
                return dict(id=None, done=True, qty=ZERO, money=ZERO, fee=ZERO)
        d = self.b.detail(o['brokerId'])
        if d['orderId'] != o['brokerId'] or d['symbol'] != self.code(o['key']) or d['side'] != o['side']:
            raise toss.BrokerError('다른 주문이 조회됐습니다.')
        x = d['execution']
        fee = toss.decimal(x.get('commission') or 0)+toss.decimal(x.get('tax') or 0)
        return dict(id=d['orderId'], done=d['status'] in ('FILLED', 'CANCELED', 'REJECTED'), qty=toss.decimal(x['filledQuantity']),
                    money=toss.decimal(x.get('filledAmount') or 0), fee=fee)

    def cancel(self, o):
        self.b.cancel(o['brokerId'])

    refused = toss.Rejected


class Coins:
    def __init__(self, client):
        self.c = client

    def cash(self):
        return self.c.balances().get('KRW', ZERO)

    def prices(self, keys):
        return {x['market']: Decimal(str(x['trade_price'])) for x in assets.fetch(assets.UPBIT+'ticker?markets='+','.join(keys))}

    def plan(self, o):
        book = assets.fetch(assets.UPBIT+'orderbook?markets='+o['key'])[0]['orderbook_units']
        ask, bid = book[0]['ask_price'], book[0]['bid_price']
        if ask/bid-1 > .01:
            raise Shut('사는 값과 파는 값의 차이가 1%를 넘어 기다립니다.')
        o['fx'] = '1'
        money = self.c.balances()
        if o['side'] == 'BUY':
            if o['krw'] < upbit.LEAST:
                raise Shut('업비트의 최소 주문 금액 5,000원보다 적습니다.')
            if sum(u['ask_price']*u['ask_size'] for u in book if u['ask_price'] <= ask*1.01) < o['krw']*2:
                raise Shut('팔려고 내놓은 물량이 적어 기다립니다.')
            if money.get('KRW', ZERO) < Decimal(o['krw'])*Decimal('1.001'):
                raise Shut('업비트의 원화가 모자랍니다.')
        else:
            if money.get(o['key'][4:], ZERO) < Decimal(o['qty']):
                raise Shut('업비트에 있는 수량이 앱의 기록보다 적습니다. 직접 판 것이 있는지 확인하세요.')
            if Decimal(o['qty'])*Decimal(str(bid)) < upbit.LEAST:
                raise Shut('남은 금액이 5,000원보다 적어 업비트에서 팔 수 없습니다.')

    def send(self, o):
        return self.c.order(o)

    def look(self, o):
        got = self.c.look(o)
        if got is None and age(o['at']) > 45:
            return dict(id=None, done=True, qty=ZERO, money=ZERO, fee=ZERO)       # its own number is unknown there: never received
        if got is None:
            raise upbit.UpbitError('확인 중')
        return got

    cancel = None
    refused = upbit.Refused


class Cash:
    def __init__(self, app):
        self.app = app
        self.coin = None
        self.armed = False
        self.turn = threading.RLock()       # one order at a time
        self.halt = threading.Event()
        self.wake = threading.Event()
        self.money, self.message, self.next = {}, '', 0
        self.address, self.asked = '', -999.

    # ---- accounts ----
    def venues(self):
        out = {}
        if self.coin:
            out['upbit'] = Coins(self.coin)
        if self.app.connected and self.app.link.session:
            out['toss'] = Stocks(self.app.broker)
        return out

    @staticmethod
    def venue_of(key):
        return 'upbit' if key.startswith('KRW-') else 'toss'

    def balance(self):
        out = {}
        for name, v in self.venues().items():
            if name == 'upbit':
                out[name] = dict(krw=won(v.cash()))
            else:
                krw, usd = v.cash()
                out[name] = dict(krw=won(krw), usd=float(usd), worth=won(krw+usd*v.fx))
        self.money = out
        return sum(x.get('worth', x['krw']) for x in out.values())

    # ---- book ----
    def book(self):
        with self.app.lock:
            return self.app.read(MODE)

    def save(self, b):
        with self.app.lock:
            self.app.save(b)

    @staticmethod
    def equity(b):
        value = sum(Decimal(h['qty'])*Decimal(str(h['last']))-h['cost'] for h in b['held'].values())
        return b['budget']+b['realized']+won(value)

    @staticmethod
    def free(b):
        """Gains are never put back to work, losses are not topped up."""
        used = sum(h['cost'] for h in b['held'].values())+sum(o['krw'] for o in b['orders'] if o['side'] == 'BUY' and o['status'] in OPEN)
        return b['budget']+min(0, b['realized'])-used

    def stop(self, reason, b=None):
        self.halt.set()          # at once, whatever else is going on
        self.armed = False
        self.message = reason
        with self.turn:          # the record waits for an order that is being written down
            b = b or self.book()
            if b:
                b['stopped'] = dict(at=stamp(), why=reason)
                self.save(b)

    def apply(self, b, o, got):
        """Turn the exchange's running totals into changes in this book."""
        dq, dm, df = got['qty']-Decimal(o['filled']), got['money']-Decimal(o['money']), got['fee']-Decimal(o['fee'])
        if min(dq, dm, df) < 0 or bool(dq) != bool(dm):
            raise ValueError('totals')
        fx = Decimal(o['fx'])
        h = b['held'].get(o['key'])
        if o['side'] == 'BUY' and (dq or df):
            h = h or dict(kind=o['kind'], name=o['name'], qty='0', cost=0, last=0, day=stamp())
            h['qty'] = str(Decimal(h['qty'])+dq)
            h['cost'] += won((dm+df)*fx)
            if dq:
                h['last'] = float(dm*fx/dq)
            b['held'][o['key']] = h
        elif o['side'] == 'SELL' and (dq or df):
            have = Decimal(h['qty']) if h else ZERO
            if dq > have:
                raise ValueError('sold more')
            part = won(Decimal(h['cost'])*dq/have) if have else 0
            gain = won((dm-df)*fx)-part
            b['realized'] += gain
            o['profit'] = o.get('profit', 0)+gain
            if h:
                h['qty'], h['cost'] = str(have-dq), h['cost']-part
                if have == dq:
                    b['held'].pop(o['key'])
        o.update(filled=str(got['qty']), money=str(got['money']), fee=str(got['fee']), brokerId=got['id'] or o['brokerId'])
        if got['done']:
            o['status'] = 'DONE' if got['qty'] else 'REJECTED'
            if not got['qty']:
                o.setdefault('why', '체결되지 않았습니다.')
        else:
            o['status'] = 'PENDING'

    def settle(self, b):
        """Ask about every open order. Whatever cannot be explained stops the trading."""
        venues = self.venues()
        for o in b['orders']:
            if o['status'] not in OPEN or self.venue_of(o['key']) not in venues:
                continue
            v = venues[self.venue_of(o['key'])]
            try:
                self.apply(b, o, v.look(o))
                if o['status'] == 'PENDING' and v.cancel and age(o['at']) > 600 and not o.get('canceling'):
                    o['canceling'] = True
                    self.save(b)
                    v.cancel(o)
            except (toss.BrokerError, upbit.UpbitError):      # a refused question is not a refused order
                if not o['brokerId']:
                    o['status'] = 'UNKNOWN'
            except (ValueError, KeyError, ArithmeticError, TypeError):
                o['status'] = 'UNKNOWN'
                self.stop('주문 기록과 거래소의 답이 맞지 않아 멈췄습니다. 거래소 앱에서 주문 내역을 확인하세요.', b)
                return b
            self.save(b)
        return b

    def place(self, b, key, side, krw=0, qty='', manual=False):
        """Write the intention down first, send it once, and never guess what happened."""
        kind, name = b['assets'][key] if key in b['assets'] else (b['held'][key]['kind'], b['held'][key]['name'])
        v = self.venues()[self.venue_of(key)]
        o = dict(id=secrets.token_hex(16), key=key, kind=kind, name=name, side=side, krw=int(krw), qty=str(qty), status='SUBMITTING', brokerId=None,
                 filled='0', money='0', fee='0', fx='1', at=stamp(), manual=manual)
        if side == 'BUY':
            o['krw'] = int(o['krw']/1.002)       # the fee comes out of the same amount
        try:
            v.plan(o)
        except (Shut, toss.BrokerError, upbit.UpbitError) as exc:
            return str(exc)[:160]
        if side == 'BUY' and o['krw'] > self.free(b):
            return '정한 금액을 넘어 사지 않았습니다.'
        if self.halt.is_set() and not manual or side == 'BUY' and not self.armed:
            return '멈춤'
        o['at'] = stamp()
        b['orders'].insert(0, o)
        self.save(b)
        if self.halt.is_set() and not manual:
            o.update(status='REJECTED', why='보내기 전에 멈췄습니다.')
            self.save(b)
            return '멈춤'
        try:
            o['brokerId'] = v.send(o)
            o['status'] = 'PENDING'
        except v.refused as exc:
            o.update(status='REJECTED', why=str(exc)[:120])
        except Exception:
            o['status'] = 'UNKNOWN'
        self.save(b)
        for wait in (.6, 1.5, 3):
            if o['status'] not in OPEN:
                break
            time.sleep(wait)
            o['again'] = manual or not self.halt.is_set()
            self.settle(b)
        o.pop('again', None)
        self.save(b)
        if o['status'] == 'UNKNOWN':
            self.stop(name+' 주문이 접수됐는지 확인하지 못해 멈췄습니다. 거래소 앱에서 확인하세요.', b)
        return ''

    # ---- the loop ----
    def mark(self, b):
        for name, v in self.venues().items():
            keys = [k for k in b['held'] if self.venue_of(k) == name]
            if keys:
                for k, p in v.prices(keys).items():
                    b['held'][k]['last'] = float(p)
        today, value = stamp()[:10], self.equity(b)
        if b['dayStart'][0] != today:
            b['dayStart'] = [today, value]
        if b['marks'] and b['marks'][-1][0] == today:
            b['marks'].pop()
        b['marks'] = (b['marks']+[[today, value]])[-400:]
        b['checked'] = stamp()
        self.save(b)
        return value

    def tick(self):
        with self.turn:
            b = self.book()
            if not b or not self.venues():
                return
            b = self.settle(b)
            value = self.mark(b)
            if not self.armed or self.halt.is_set():
                return
            floor = b['dayStart'][1]*(1-b['stop']/100)
            if value <= floor:
                self.stop(f"오늘 손실이 {b['stop']}%에 닿아 멈췄습니다. 가진 것은 그대로 두었습니다.", b)
                return
            if any(o['status'] in ('SUBMITTING', 'UNKNOWN') for o in b['orders']):
                self.stop('확인하지 못한 주문이 있어 멈췄습니다. 거래소 앱에서 확인하세요.', b)
                return
            self.balance()
            mine = {k: v for k, v in b['assets'].items() if self.venue_of(k) in self.venues()}
            held, looks = {k: h for k, h in b['held'].items() if self.venue_of(k) in self.venues()}, []
            if b.get('team'):
                office = self.app.arena.office
                if b['follow'] and office.snapshot()['rev'] != b['team']['rev'] and office.ready():
                    b['team'] = office.snapshot()          # the seats changed. The new eight decide from the next close on; nothing is sold for the change itself.
                names, fresh, _, looks = office.wishes(office.floor.on_duty(b['team']), mine, {k: (h['kind'], h['name'], h['cost']/float(h['qty']), h['day'][:10]) for k, h in held.items()}, b['seen'])
            else:
                names, fresh, _ = self.app.arena.wishes(np.array(b['w']), mine, {k: (h['kind'], h['name'], h['cost']/float(h['qty'])) for k, h in held.items()}, b['seen'], b.get('cues'))
            for k, day, p, own in fresh:
                b['seen'][k] = day
                if own and p <= .45:
                    b['wish'][k] = ['SELL', p]
                elif not own and p > .55:
                    b['wish'][k] = ['BUY', p]
                else:
                    b['wish'].pop(k, None)
            self.save(b)
            if looks:
                self.app.arena.office.remember(looks, {k: w[0] for k, w in b['wish'].items()}, True)
            notes = []
            for k, (side, p) in sorted(b['wish'].items(), key=lambda x: (x[1][0] == 'BUY', -x[1][1])):
                if self.halt.is_set():
                    return
                if self.venue_of(k) not in self.venues() or any(o['key'] == k and o['status'] in OPEN for o in b['orders']):
                    continue
                if side == 'SELL':
                    if k not in b['held']:
                        b['wish'].pop(k)
                        continue
                    why = self.place(b, k, 'SELL', qty=b['held'][k]['qty'])
                else:
                    waiting = {o['key'] for o in b['orders'] if o['side'] == 'BUY' and o['status'] in OPEN}
                    if k in b['held'] or len(set(b['held']) | waiting) >= 5:
                        continue
                    spend = min(int(b['budget']*flies.SLOT), self.free(b))
                    why = self.place(b, k, 'BUY', krw=spend) if spend >= upbit.LEAST else '남은 금액이 5,000원보다 적습니다.'
                if why:
                    notes.append(names[k][1]+': '+why)
                else:
                    b['wish'].pop(k, None)
            b['note'] = notes[0] if notes else ('다음 종가를 보고 판단합니다.' if not b['wish'] else b.get('note', ''))
            self.save(b)
            self.message = ''

    def pump(self):
        while not self.app.closed:
            try:
                if (self.armed or time.monotonic() >= self.next) and self.venues():
                    self.next = time.monotonic()+300
                    self.tick()
            except Exception as exc:
                moved = getattr(exc, 'code', '') == 'no_authorization_ip' or 'ip-not-allowed' in str(exc)
                self.message = ('인터넷 주소가 바뀌어 거래소가 막았습니다. 아래 새 주소를 거래소의 허용 IP에 등록하면 이어집니다. 그때까지 새 주문은 내지 않습니다.' if moved
                                else '거래소 응답을 기다립니다. 새 주문은 내지 않습니다.')
                if moved:
                    self.asked = -999.
                print('실전 확인 대기', type(exc).__name__, flush=True)
            self.wake.wait(60)
            self.wake.clear()

    # ---- the member's own hands ----
    def connect(self, p):
        check(not edition.PUBLIC, edition.ORDERS)
        check(not self.coin, '이미 연결돼 있습니다.')
        keys = [p[k].strip() if isinstance(p[k], str) else '' for k in ('access', 'secret')]
        check(all(re.fullmatch(r'[A-Za-z0-9]{20,100}', k) for k in keys), 'Access Key와 Secret Key를 그대로 복사해 넣으세요.')
        client = upbit.Upbit(*keys)
        try:
            client.verify()
        except upbit.Refused as exc:
            raise MarketError('출금 권한이 있는 키입니다. 업비트에서 자산조회, 주문조회, 주문하기만 켠 키를 새로 만들어 넣으세요.' if exc.code == 'withdraw_allowed' else str(exc)) from None
        except (upbit.UpbitError, ValueError, KeyError, TypeError):
            raise MarketError('업비트의 답을 확인하지 못했습니다. 잠시 뒤 다시 하세요.') from None
        self.coin = client

    def team(self):
        """The eight as one version. All desks must be taken; it counts as proven only when every one of them has passed three examinations."""
        office = self.app.arena.office
        check(office.ready(), '초파리 자리가 아직 다 차지 않았습니다. 육성 센터에서 모집을 켜 두면 자리가 찹니다.')
        now = office.snapshot()
        items = self.app.arena.assets.catalog(list(assets.KINDS))
        return dict(id='team', n=0, w=[], assets={k: list(v) for k, v in items.items()}, exam=dict(passed=all(f['passed'] for f in now['seats'].values())), team=now)

    def arm(self, p):
        check(not edition.PUBLIC, edition.ORDERS)
        check(not self.armed, '이미 실제 돈으로 매매하고 있습니다.')
        check(p['confirm'] == START, '확인 문구를 적어 주세요.')
        check(type(p['follow']) is bool, '입력을 확인하세요.')
        version = self.team() if p['version'] == 'team' else self.app.arena.version(p['version']) if isinstance(p['version'], str) and p['version'] else None
        check(version, '실전에 쓸 판을 고르세요.')
        venues = self.venues()
        mine = {k: x for k, x in version['assets'].items() if self.venue_of(k) in venues}
        check(mine, '이 판이 거래하는 자산의 계좌가 연결되지 않았습니다. 코인은 업비트, 주식과 채권 ETF는 토스증권을 연결하세요.')
        check('toss' not in venues or not (self.app.auto or self.app.link.cap or self.app.investment.running['partner']),
              '다른 토스증권 매매가 켜져 있습니다. 계좌 연결 화면에서 주문을 다시 잠근 뒤 시작하세요.')
        top = MOST if version['exam']['passed'] else UNPROVEN
        check(type(p['budget']) is int and LEAST <= p['budget'] <= top, f'금액은 {LEAST:,}원부터 {top:,}원까지 정할 수 있습니다.'+
              ('' if version['exam']['passed'] else ' 채점을 통과하지 못한 판이라 한도가 작습니다.'))
        check(type(p['stop']) is int and 1 <= p['stop'] <= 20, '하루 손실 한도는 1~20%로 정하세요.')
        with self.turn:
            b = self.book()
            if b:
                b = self.settle(b)
                check(not any(o['status'] in ('SUBMITTING', 'UNKNOWN') for o in b['orders']), '확인하지 못한 주문이 있습니다. 거래소 앱에서 확인한 뒤 아래 기록을 정리하세요.')
                check(all(self.venue_of(k) in venues for k in b['held']), '지금 가진 자산의 계좌를 먼저 연결하세요.')
                check(p['budget'] >= sum(h['cost'] for h in b['held'].values()), '이미 산 금액보다 적게 정할 수 없습니다.')
            try:
                have = self.balance()
            except (toss.BrokerError, upbit.UpbitError):
                raise MarketError('계좌의 돈을 확인하지 못했습니다. 잠시 뒤 다시 하세요.') from None
            need = p['budget']-(sum(h['cost'] for h in b['held'].values()) if b else 0)
            check(have >= need, f'연결한 계좌에 있는 돈은 {have:,}원입니다. 입금하거나 금액을 줄이세요.')
            b = b or dict(mode=MODE, held={}, orders=[], marks=[], opened=stamp())
            b.update(id=secrets.token_hex(16), version=version['id'], n=version['n'], passed=version['exam']['passed'], w=version['w'], cues=version.get('cues'), team=version.get('team'), follow=bool(version.get('team')) and p['follow'], assets=version['assets'],
                     budget=p['budget'], stop=p['stop'], realized=0, seen={}, wish={}, note='첫 판단을 준비합니다.', stopped=None, started=stamp(), checked='')
            b['dayStart'] = [stamp()[:10], self.equity(b)]
            self.save(b)
            self.halt.clear()
            self.message = ''
            self.armed = True
        self.wake.set()

    def liquidate(self, p):
        check(p['confirm'] == SELL, '확인 문구를 적어 주세요.')
        self.halt.set()
        self.armed = False
        notes = []
        with self.turn:
            b = self.settle(self.book() or {'held': {}, 'orders': []})
            check(b['held'], '앱이 산 것이 없습니다.')
            for k in list(b['held']):
                if self.venue_of(k) not in self.venues():
                    notes.append(b['held'][k]['name']+': 계좌가 연결되지 않았습니다.')
                elif not any(o['key'] == k and o['status'] in OPEN for o in b['orders']):
                    name = b['held'][k]['name']
                    why = self.place(b, k, 'SELL', qty=b['held'][k]['qty'], manual=True)
                    if why:
                        notes.append(name+': '+why)
            b['stopped'] = dict(at=stamp(), why='직접 모두 팔고 멈췄습니다.' if not notes else '멈췄습니다. 팔지 못한 것이 있습니다.')
            self.save(b)
        self.message = ' '.join(notes)[:300]

    def where(self):
        """Asked at most once a minute, and only while the member has this page or the connection page open."""
        if time.monotonic()-self.asked > 60:
            self.address, self.asked = route.public(), time.monotonic()
        return dict(address=self.address)

    def view(self):
        b = self.book()
        on = self.venues()
        out = dict(armed=self.armed, message=self.message, locked=edition.PUBLIC, least=LEAST, most=MOST, unproven=UNPROVEN,
                   upbit=dict(connected='upbit' in on, **self.money.get('upbit', {})),
                   toss=dict(connected='toss' in on, mask=self.app.mask if 'toss' in on else '', busy=bool(self.app.auto or self.app.link.cap), **self.money.get('toss', {})),
                   versions=[self.app.arena.show(v) for v in reversed(self.app.arena.data['versions'])], use=self.app.arena.data['use'], team=dict(ready=self.app.arena.office.ready(), passed=sum(bool(f and f['passes'] >= 3) for f in self.app.arena.office.data['seats'].values()), seats=len(self.app.arena.office.data['seats'])), book=None)
        if b:
            value = self.equity(b)
            out['book'] = dict(id=b['id'], n=b['n'], team=[dict(seat=k, name=f['name'], passed=f['passed']) for k, f in b['team']['seats'].items()] if b.get('team') else None, follow=b.get('follow', False), version=b['version'], passed=b['passed'], budget=b['budget'], stop=b['stop'], equity=value, profit=value-b['budget'],
                               rate=100*(value/b['budget']-1), today=value-b['dayStart'][1], spent=sum(h['cost'] for h in b['held'].values()), free=max(0, self.free(b)),
                               note=b['note'], stopped=b['stopped'], started=b['started'], checked=b['checked'],
                               held=[dict(key=k, name=h['name'], kind=h['kind'], value=won(Decimal(h['qty'])*Decimal(str(h['last']))), cost=h['cost']) for k, h in b['held'].items()],
                               orders=[dict(id=o['id'], name=o['name'], side=o['side'], status=o['status'], at=o['at'], why=o.get('why', ''), profit=o.get('profit'),
                                            money=won(Decimal(o['money'])*Decimal(o['fx'])) if Decimal(o['money']) else o['krw'], old=age(o['at']) > 600) for o in b['orders'][:30]])
        return out

    def handle(self, p):
        action = p.get('action')
        fields = dict(status=(), address=(), connect=('access', 'secret'), disconnect=(), arm=('version', 'budget', 'stop', 'follow', 'confirm'), stop=(), sellall=('confirm',),
                      settle=('id', 'confirm'))
        check(action in fields and set(p) == {'action', *fields[action]}, '입력을 확인하세요.')
        if action == 'address':
            return self.where()
        if action == 'connect':
            self.connect(p)
            self.balance()
        elif action == 'disconnect':
            check(not self.armed, '먼저 매매를 멈추세요.')
            self.coin = None
            self.money.pop('upbit', None)
        elif action == 'arm':
            self.arm(p)
        elif action == 'stop':
            self.stop('직접 멈췄습니다. 가진 것은 그대로 있습니다.')
        elif action == 'sellall':
            self.liquidate(p)
        elif action == 'settle':
            check(p['confirm'] == '체결되지 않음' and not self.armed, '먼저 멈춘 뒤 거래소 앱에서 확인하세요.')
            with self.turn:
                b = self.book()
                o = next((o for o in (b or {}).get('orders', []) if o['id'] == p['id'] and o['status'] in ('SUBMITTING', 'UNKNOWN') and age(o['at']) > 600), None)
                check(o, '아직 정리할 수 없는 주문입니다. 10분 뒤 다시 확인하세요.')
                o.update(status='REJECTED', why='거래소에서 체결되지 않은 것을 직접 확인했습니다.')
                self.save(b)
        return self.view()

    def close(self):
        self.halt.set()
        self.armed = False
        self.coin = None
        self.wake.set()
