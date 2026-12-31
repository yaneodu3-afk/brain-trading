"""A practice account opened inside the app. The person adds pretend money, and the flies invest it at real closing prices.

No bank, broker or payment provider is reachable from here. Trading rules, limits and fills are the seven-day book's own.
"""
from datetime import datetime
import secrets
import time

from . import explain, league, market_paper as paper, toss, watch, weekly
from .market import check

MODE = 'account_paper'
LEAST = 10_000
MOST = 1_000_000_000
CLOSE = '모의 계좌 해지'


def money(n):
    check(type(n) is int and LEAST <= n <= MOST, '금액은 1만 원부터 10억 원까지 원 단위로 입력하세요.')
    return n


def title(value):
    check(isinstance(value, str), '이름을 확인하세요.')
    value = ' '.join(value.split())
    check(1 <= len(value) <= 12 and value.isprintable(), '이름은 1~12자로 적어 주세요.')
    return value


def fresh(name, amount, now):
    s = league.new_league(toss.trading_day(now), amount, MODE)
    s.update(id=secrets.token_hex(16), name=name, number=f'{secrets.randbelow(9000)+1000}-{secrets.randbelow(9000)+1000}',
             opened=weekly.stamp(now), finished=False, put=amount, paid=0, entries=[],
             settings=dict(amount=amount, symbols=[], fractional=False, krFee=.02, usFee=.1, spread=.1, tax=0),
             note='두 시장에서 분석할 기업을 고르고 있습니다.', used=0, sales=0, pending=None, orders=[],
             candidates=[], counts={}, scanned='', round=0, marks=[], macro={}, issues={}, attempt='', log=[], checks=0)
    write(s, now, '넣기', amount)
    return s


def write(s, now, kind, amount):
    s['entries'].append(dict(at=weekly.stamp(now), kind=kind, amount=amount))


def resize(s, amount):
    """Principal moved in or out. Every fly's own return must look the same before and after."""
    s['capital'] += amount
    s['settings']['amount'] = s['capital']
    for f in s['flies']:
        for key in ('cash', 'base', 'nav', 'monthBase', 'quarterBase'):
            f[key] += amount
        for row in f['history']:
            row[1] += amount


def free(s):
    """Sale proceeds, then principal that no buy has used or reserved. A little principal stays while the account is open."""
    reserved = s['pending']['reserve'] if s['pending'] else 0
    return s['sales'], max(0, s['capital']-s['used']-reserved-LEAST)


def passbook(s):
    """Every movement of cash in order, with the balance after it."""
    rows = [dict(at=e['at'], kind=e['kind'], text='모의 돈', move=e['amount'] if e['kind'] == '넣기' else -e['amount']) for e in s['entries']]
    for o in reversed(s['orders']):
        buy = o['side'] == 'BUY'
        name = (s['stocks'].get(o['symbol']) or {}).get('name') or o.get('name') or o['symbol']
        rows.append(dict(at=datetime.fromisoformat(o['firstFill']).astimezone(toss.KST).isoformat(timespec='seconds'),
                         kind='매수' if buy else '매도', text=f"{name} {int(o['filled']):,}주", move=-o['net'] if buy else o['net']))
    rows.sort(key=lambda r: r['at'])
    balance = 0
    for r in rows:
        balance += r['move']
        r['balance'] = balance
    return rows


def report(s, working=False, progress='', now=None):
    m = paper.metrics(s)
    reserved = s['pending']['reserve'] if s['pending'] else 0
    check(s['mode'] == MODE and 0 <= reserved <= m['remaining'] <= s['capital'] and m['cash'] >= 0)
    rows = passbook(s)
    check(rows[-1]['balance'] == m['cash'], '통장 잔액을 다시 확인합니다.')
    # Deposits are not gains and withdrawals are not losses.
    profit = m['equity']+s['paid']-s['capital']
    names = {k: x['name'] for k, x in s['stocks'].items()}
    why = explain.safe(s, now or toss.now()) or {}
    held = [dict(name=names[k], symbol=k, qty=int(q), value=int(s['stocks'][k]['price']*q*s['stocks'][k]['markFX']),
                 day=s['stocks'][k]['bars'][-1][0]) for k, q in m['held'].items()]
    p = s['pending']
    return dict(open=True, id=s['id'], name=s['name'], number=s['number'], opened=s['opened'], paused=s['paused'],
                working=working, progress=progress, checked=s['tick'], checks=s['checks'], note=s['note'],
                equity=m['equity'], cash=m['cash'], value=m['value'], put=s['put'], profit=profit, rate=100*profit/s['put'],
                reserved=reserved, free=sum(free(s)), held=held, book=rows[-80:][::-1], entries=len(rows),
                pending=dict(name=names.get(p['symbol'], p['symbol']), side=p['side'], qty=int(p['qty'])) if p else None,
                limit=why.get('limit'), room=why.get('room'), groups=why.get('groups', []), updates=why.get('updates', []))


class Account(weekly.Weekly):
    """The seven-day engine without a deadline, on its own book."""
    def __init__(self, app):
        super().__init__(app)
        self.journal = watch.Journal()   # the observation room keeps showing the seven-day run only

    def current(self):
        return self.app.read(MODE)

    def active(self, s):
        with self.app.lock:
            now = self.app.read(MODE)
            return bool(now and now['id'] == s['id'] and not now['paused'])

    def audit(self, s):
        report(s)

    def _again(self, s):
        """A changed book gets a new id, so a check that is still running cannot write the old one back."""
        s['id'] = secrets.token_hex(16)
        self.save(s)
        self.next = 0
        self.wake.set()

    def handle(self, p):
        action = p.get('action')
        with self.app.lock:
            s, now = self.current(), toss.now()
            if action == 'status':
                check(set(p) == {'action'})
                if not s:
                    return dict(open=False, least=LEAST, most=MOST)
            elif action == 'open':
                check(not s, '이미 만든 모의 계좌가 있습니다.')
                check(set(p) == {'action', 'name', 'amount'}, '입력을 확인하세요.')
                s = fresh(title(p['name']), money(p['amount']), now)
                self._again(s)
            else:
                check(s and p.get('id') == s['id'], '계좌 내용이 바뀌었습니다. 다시 눌러 주세요.')
                if action == 'put':
                    check(set(p) == {'action', 'id', 'amount'}, '입력을 확인하세요.')
                    amount = money(p['amount'])
                    check(s['capital']+amount <= MOST, '모의 계좌에는 10억 원까지 넣을 수 있습니다.')
                    resize(s, amount)
                    s['put'] += amount
                    write(s, now, '넣기', amount)
                    s['note'] = f'모의 돈 {amount:,}원을 넣었습니다. 늘어난 금액으로 다시 점검합니다.'
                elif action == 'take':
                    check(set(p) == {'action', 'id', 'amount'}, '입력을 확인하세요.')
                    amount = money(p['amount'])
                    sold, spare = free(s)
                    check(amount <= sold+spare, f'지금 뺄 수 있는 금액은 {sold+spare:,}원입니다. 주식에 들어간 돈과 주문에 잡힌 돈은 뺄 수 없습니다.')
                    first = min(amount, sold)
                    s['sales'] -= first
                    s['paid'] += first
                    if amount > first:
                        resize(s, first-amount)
                    write(s, now, '빼기', amount)
                    s['note'] = f'모의 돈 {amount:,}원을 뺐습니다.'
                elif action in ('pause', 'resume'):
                    check(set(p) == {'action', 'id'}, '입력을 확인하세요.')
                    check(s['paused'] == (action == 'resume'), '이미 처리한 요청입니다.')
                    s.update(paused=action == 'pause', pending=None,
                             note='투자를 멈추고 기다리던 주문을 취소했습니다. 가진 주식은 그대로입니다.' if action == 'pause' else '투자를 다시 시작합니다.')
                elif action == 'close':
                    check(set(p) == {'action', 'id', 'confirm'} and p['confirm'] == CLOSE and s['paused'], '투자를 멈춘 뒤 해지를 확인하세요.')
                    with self.app.db:
                        self.app.db.execute('DELETE FROM books WHERE mode=?', (MODE,))
                    return dict(open=False, least=LEAST, most=MOST)
                else:
                    check(False, '모의 계좌에서 할 수 없는 요청입니다.')
                self._again(s)
            working = self.work == s['id'] and not s['paused']
            return report(s, working, self.progress if working else '', now)
