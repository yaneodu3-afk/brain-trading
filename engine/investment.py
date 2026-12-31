"""One KRW 10,000 envelope shared by all flies. Separate books from personal trading."""
from datetime import datetime
from decimal import Decimal
from math import ceil
import re
import secrets
import threading
import time

from . import league, practice, rules, toss, trader
from .partner import FundingError, require

CAP = 10_000
MODES = ('practice', 'partner')


def new_book(mode):
    day = '2026-01-02' if mode == 'practice' else toss.trading_day()
    book = league.new_league(day, CAP, 'invest_' + mode)
    book.update(kind=mode, phase='empty', revision=secrets.token_hex(12), orders=[], pending=None,
                symbols=[], note='', ticks=0, intent=None, allocation=None)
    return book


def amount(n):
    require(type(n) is int and 0 <= n < 10**12)
    return n


def opaque(value):
    require(isinstance(value, str) and re.fullmatch('[a-zA-Z0-9_-]{8,128}', value))
    return value


def totals(book):
    # Amounts in the broker's final KRW settlement include all fees and FX costs.
    funded = CAP if book['phase'] == 'funded' else 0
    spent = sum(amount(o['netKRW']) for o in book['orders'] if o['side'] == 'BUY')
    sales = sum(amount(o['netKRW']) for o in book['orders'] if o['side'] == 'SELL')
    held = amount(book['pending']['maxDebitKRW']) if book['pending'] else 0
    require(spent + held <= funded)
    return dict(deposit=funded, spent=spent, reserved=held, remaining=funded-spent-held,
                cash=funded-spent+sales, sales=sales)


def positions(book):
    return {key:sum(f['positions'].get(key,0) for f in book['flies'])
            for key in book['symbols'] if any(f['positions'].get(key) for f in book['flies'])}


def eligible(app):
    return sorted(k for k,x in app.read('toss')['stocks'].items() if x.get('auto',{}).get('status') == 'done'
                  and x.get('bars') and not x.get('research',{}).get('basis','').startswith('가상')
                  and rules.symbol_ok(x['market'],k))


def settle(book, reply):
    """Only a terminal cumulative fill releases a reservation, once. Never re-submit on a timeout."""
    order = book['pending']
    require(order and reply.get('orderRef') == order['id'] and reply.get('symbol') == order['symbol']
            and reply.get('side') == order['side'] and reply.get('currency') == 'KRW')
    status = reply.get('status')
    if status in ('PENDING','PARTIAL'):
        book['note'] = '주문 결과 확인 중입니다. 미체결 금액은 다시 쓰지 않습니다.'
        return
    qty, net = amount(reply['filled']), amount(reply['netKRW'])
    require((status == 'FILLED' and qty == order['qty']) or
            (status == 'CANCELED' and qty < order['qty']) or (status == 'REJECTED' and not qty))
    buy = order['side'] == 'BUY'
    require((qty == 0) == (net == 0) and (not buy or net <= order['maxDebitKRW']))
    fly = next(f for f in book['flies'] if f['id'] == order['flyId'])
    if qty:
        price = toss.decimal(reply['price'])
        fx = toss.decimal(reply['fx'])
        limit = Decimal(order['price'])
        require(price > 0 and fx > 0 and (price <= limit if buy else price >= limit)
                and (order['market'] != 'KR' or fx == 1))
        principal = price * qty * fx
        fees = net-principal if buy else principal-net
        require(fees >= 0 and (buy or qty <= fly['positions'].get(order['symbol'],0)))
        league.fill(book, fly, order['symbol'], order['side'], qty, float(price*qty),
                    float(fees/fx), float(fx), order['day'])
        league.mark(book, fly)
        order['firstFill'] = order['day']
    order.update(status=status, filled=qty, netKRW=net)
    book['orders'].insert(0,order)
    book['pending'] = None
    book['note'] = (order['name']+' '+('매수' if buy else '매도')+f' {qty}주 체결') if qty else '미체결로 종료됐습니다.'


class Investment:
    def __init__(self, service, gateway=None):
        self.app = service
        self.gateway = gateway
        self.running = {mode:False for mode in MODES}
        self.halt = {mode:threading.Event() for mode in MODES}
        self.next = {mode:0 for mode in MODES}

    def book(self, mode):
        book = self.app.read('invest_'+mode)
        if not book:
            book = new_book(mode)
            self.app.save(book)
        require(book['kind'] == mode and book['mode'] == 'invest_'+mode)
        return book

    def save(self, book):
        totals(book)
        book['revision'] = secrets.token_hex(12)
        self.app.save(book)

    def view(self, book):
        mode = book['kind']
        live = mode == 'partner'
        owned = positions(book)
        funds = totals(book)
        value = round(sum(n * book['stocks'][k]['price'] * league.rate(book, book['stocks'][k])
                          for k,n in owned.items()))
        active = self.running[mode]
        symbols = book['symbols'] or (eligible(self.app) if live and self.gateway else [])
        return dict(**funds, kind=mode, phase=book['phase'], revision=book['revision'], running=active,
                    activeKind=next((k for k in MODES if self.running[k]),None),
                    available=bool(self.gateway) if live else True, day=book['day'], ticks=book['ticks'],
                    institution=self.gateway.name if live and self.gateway else '', mask=book.get('mask',''),
                    symbols=symbols, pending=bool(book['pending']), note=book['note'],
                    equity=funds['cash']+value, marketValue=value, flies=len(league.alive(book)),
                    holdings=[dict(name=book['stocks'][k]['name'],qty=n) for k,n in owned.items()],
                    orders=[{k:o[k] for k in ('name','fly','side','filled','netKRW','day','reason','status')}
                            for o in book['orders'][:25]])

    def call(self, book, operation, **payload):
        require(book['kind'] == 'partner' and self.gateway and self.gateway.server == book.get('issuer'))
        ref = book['allocation']
        if ref:
            payload.update(allocation=ref)
        response = self.gateway.call(operation, book['intent'], **payload)
        require(response.get('intent') == book['intent'] and (not ref or response.get('allocation') == ref))
        return response

    def verify(self, book):
        result = self.call(book, 'verify')
        if book['phase'] == 'requested' and result.get('status') == 'PENDING':
            book['note'] = '금융기관에서 입금을 확인하고 있습니다.'
            return False
        if book['phase'] == 'requested' and result.get('status') == 'VOID' and amount(result['amountKRW']) == 0:
            book.update(phase='empty', intent=None, note='입금 없이 종료됐습니다.')
            return False
        require(result.get('status') == 'SETTLED' and result.get('currency') == 'KRW'
                and amount(result['amountKRW']) == CAP and amount(result['capKRW']) == CAP
                and all(result.get(k) is True for k in ('ownAccount','cashOnly','isolated','tradingConsent')),
                '본인 계좌의 1만 원 입금과 전용 한도를 확인하지 못했습니다. 주문하지 않습니다.')
        ref = opaque(result['allocation'])
        receipt = opaque(result['receipt'])
        mask = result['lastFour']
        require(isinstance(mask,str) and re.fullmatch('[0-9]{4}',mask))
        if book['phase'] == 'funded':
            require(ref == book['allocation'] and receipt == book['receipt'] and mask == book['mask'])
        require(amount(result['remainingKRW']) == CAP - totals(book)['spent'])
        book.update(phase='funded', allocation=ref, receipt=receipt, mask=mask)
        return True

    def handle(self, p):
        mode, action = p.get('kind'), p.get('action')
        require(mode in MODES and not set(p)-{'kind','action','revision','confirm','symbols'},
                '허용되지 않은 요청입니다.')
        live = mode == 'partner'
        if action == 'stop':
            self.halt[mode].set()
        with self.app.lock:
            book = self.book(mode)
            if action == 'view':
                return self.view(book)
            if action == 'stop':
                self.running[mode] = False
                self.halt[mode].set()
                book['note'] = '새 주문을 중지했습니다. 접수된 주문은 별도로 확인하세요.' if book['pending'] else '자동투자를 중지했습니다.'
                self.save(book)
                return self.view(book)
            require(not live or self.gateway, '승인된 제휴 금융기관이 연결되지 않아 실제 입금과 주문을 할 수 없습니다.')
            require(p.get('revision') == book['revision'], '상태가 바뀌었습니다. 최신 내역을 확인해 주세요.')
            require(not self.running[mode], '자동투자를 먼저 중지하세요.')
            if action == 'deposit':
                require(book['phase'] == 'empty', '이 투자금은 이미 준비됐거나 입금 확인 중입니다.')
                if live:
                    require(p.get('confirm') == '본인 계좌로 1만 원 입금 요청')
                    book.update(phase='requested', intent=secrets.token_hex(24), issuer=self.gateway.server)
                    self.save(book)  # persist identity before leaving this process
                else:
                    practice.seed(book)
                    book.update(phase='funded', note='가상 투자금 10,000원을 준비했습니다.')
            elif live and action == 'verify' and book['phase'] == 'requested':
                if self.verify(book):
                    book['note'] = '금융기관에서 전용 계좌 입금을 확인했습니다.'
            elif live and action == 'reconcile' and book['pending']:
                self.reconcile(book)
            elif action == 'start':
                require(book['phase'] == 'funded' and not book['pending'])
                require(not any(self.running.values()) and (not live or not self.app.auto),
                        '진행 중인 자동투자를 먼저 중지하세요.')
                if live:
                    require(p.get('confirm') == '1만 원 자동투자 시작')
                    keys = book['symbols'] or eligible(self.app)
                    require(keys and keys == p.get('symbols') and set(keys) <= set(eligible(self.app)),
                            '승인할 자동 분석 완료 종목을 다시 확인하세요.')
                    require(self.verify(book))
                    book['symbols'] = keys
                else:
                    book['pauseAt'] = book['ticks'] + 65
                book['note'] = '국내 8단계 · 미국 9단계 기준으로 투자 후보를 검토합니다.'
                self.halt[mode].clear()
                self.save(book)
                self.next[mode] = 0
                self.running[mode] = True
                return self.view(book)
            elif not live and action == 'reset' and p.get('confirm') == '모의 초기화':
                book = new_book(mode)
            elif not (live and action == 'resumeApproval' and book['phase'] == 'requested'):
                raise FundingError('현재 단계에서 사용할 수 없는 기능입니다.')
            if live and action in ('deposit','resumeApproval'):
                link = self.call(book,'begin',currency='KRW',amountKRW=CAP,capKRW=CAP)
                return dict(self.view(book), approval=self.gateway.approval_url(link['approval']))
            self.save(book)
            return self.view(book)

    def reconcile(self, book):
        pending = book['pending']
        reply = self.call(book, 'reconcile', orderRef=pending['id'])
        settle(book, reply)

    def live_market(self, book):
        require(self.verify(book))
        symbols = book['symbols']
        report = self.call(book,'market',symbols=symbols)
        now = toss.now()
        require(report['positions'] == positions(book) and report['openOrders'] == []
                and amount(report['availableKRW']) >= totals(book)['remaining'])
        current = self.app.read('toss')['stocks']
        require(set(symbols) <= set(eligible(self.app)), '분석 대상 변경 또는 자료 갱신으로 중지했습니다.')
        day = toss.trading_day(now)
        changed = book['day'] != day or not book['curve']
        league.begin(book, day)
        fx = toss.decimal(report['fx'])
        require(fx > 0)
        book['fx'] = float(fx)
        tradable = {}
        for key in symbols:
            stock = current[key]
            self.app.insights.request_feed(stock)
            quote = report['quotes'][key]
            require(quote['currency'] == rules.CURRENCY[stock['market']])
            price = toss.decimal(quote['price'])
            require(price > 0)
            stock['price'] = float(price)
            book['stocks'][key] = stock
            if quote['regular'] is True and 0 <= (now-datetime.fromisoformat(quote['at'])).total_seconds() <= 120:
                tradable[key] = quote
        league.assess(book,changed)
        return now, self.app.insights.economy(), tradable

    def tick(self, mode):
        with self.app.lock:
            if not self.running[mode] or self.halt[mode].is_set():
                return
            try:
                book = self.book(mode)
                require(book['phase'] == 'funded')
                if book['pending']:
                    self.reconcile(book)
                else:
                    if mode == 'practice':
                        now, macro = practice.advance(book)
                        quotes = None
                    else:
                        now, macro, quotes = self.live_market(book)
                    book['ticks'] += 1
                    self.trade(book, now, macro, quotes)
                    if mode == 'practice' and book['ticks'] >= book['pauseAt']:
                        self.running[mode] = False
                        book['note'] = '가상 65거래일을 마쳤습니다. 이어서 진행할 수 있습니다.'
                self.save(book)
            except Exception:
                # Reload the last durable version. A failed dispatch stays reserved for reconciliation.
                self.running[mode] = False
                book = self.book(mode)
                book['note'] = ('주문 결과가 확인되지 않았습니다. 재주문 없이 대조하세요.' if book['pending']
                                else '확인할 수 없는 자료가 있어 자동투자를 중지했습니다.')
                self.save(book)

    def trade(self, book, now, macro, quotes):
        live = book['kind'] == 'partner'
        require(not live or self.gateway is not None)
        if not macro.get('live'):
            book['note'] = '최신 거시 지표가 확인될 때까지 기다립니다.'
            return
        funds = totals(book)
        exposure = min(.8, max(0,macro.get('exposure',0)))
        auto = dict(budget=CAP,used=funds['spent'],symbols=book['symbols'])
        left = max(0, min(funds['remaining'], int(CAP*exposure)-funds['spent']))
        book['note'] = '원칙과 남은 한도에 맞는 종목을 기다리고 있습니다.'
        for row in trader.rank(book,macro,now):
            key = row['symbol']
            if live and key not in quotes:
                continue
            item = trader.proposal(book,row,auto,macro,left)
            if not item:
                continue
            stock = book['stocks'][key]
            price, qty = Decimal(item['price']), item['qty']
            market, fx = stock['market'], Decimal(str(league.rate(book,stock)))
            buy = item['side'] == 'BUY'
            prior = positions(book).get(key,0)
            if live:
                quote = quotes[key]
                require(0 <= (toss.now()-datetime.fromisoformat(quote['at'])).total_seconds() <= 120)
                unit = amount(quote['maxUnitKRW']) if buy else 0
                require(not buy or unit >= price*fx)
                require(not buy or (stock['analysis']['buy'] and not stock['research']['basis'].startswith('가상')))
                require(not buy or abs(price / toss.decimal(quote['price']) - 1) < Decimal('.000001'))
            else:
                unit = ceil(price*fx*(1+Decimal(str(book['fee'+market]))/100))
            if buy:
                qty = min(qty, left//unit, max(0,CAP//5-ceil(price*fx*prior))//unit)
                if not qty:
                    continue
            maximum = unit * qty if buy else 0
            require(qty > 0 and maximum <= left and (buy or qty <= prior))
            fly = next(f for f in book['flies'] if f['id'] == item['flyId'])
            order = dict(item, id=secrets.token_hex(20), market=market, name=stock['name'], qty=qty,
                         automatic=True, day=now.isoformat(), fly=fly['name'], period=row['period'],
                         reason=row['reason'], maxDebitKRW=maximum)
            if self.halt[book['kind']].is_set():
                return
            book['pending'] = order
            if live:
                self.save(book)  # reservation and order id must be durable BEFORE dispatch
                if self.halt[book['kind']].is_set():
                    book['pending'] = None
                    return
                result = self.call(book,'submit',orderRef=order['id'],symbol=key,side=order['side'],
                    quantity=qty,limit=order['price'],orderType='LIMIT',timeInForce='DAY',
                    maxDebitKRW=maximum,remainingKRW=funds['remaining'],quoteId=opaque(quote['quoteId']))
            else:
                # Illustrative immediate fill at the synthetic quote, rounded against the trader.
                fee = Decimal(str(book['fee'+market]))/100
                net = ceil(price*fx*qty*(1+fee)) if buy else int(price*fx*qty*(1-fee))
                result = dict(orderRef=order['id'],symbol=key,side=order['side'],currency='KRW',
                              status='FILLED',filled=qty,netKRW=net,price=str(price),fx=str(fx))
            settle(book,result)
            return

    def pump(self):
        while not self.app.closed:
            for mode in MODES:
                if self.running[mode] and time.monotonic() >= self.next[mode]:
                    self.tick(mode)
                    self.next[mode] = time.monotonic() + (3 if mode == 'practice' else 60)
            time.sleep(.5)
