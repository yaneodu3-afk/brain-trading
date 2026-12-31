"""How much may be bought right now: one approval, two venues, one ledger. It answers with an amount and never sends anything.

Grown from FlyCloud's guard.py. The rule of the day is counted from Korean midnight, and money put in later never makes a loss look smaller.
"""
from datetime import datetime
import json

from .markets import CLASSES, KST, day

FRESH = 90
PHRASE = '증액 확인'


class Refused(ValueError):
    """Nothing may be bought, and why."""


def scope(budget=30_000, loss=.45, order=None, venues=('TOSS', 'UPBIT'), classes=CLASSES, products=('stock', 'spot')):
    """What the owner approved. order=None: no limit of its own for one order, still never above the cash that is there."""
    if type(budget) is not int or budget <= 0 or not 0 < loss < 1 or order is not None and (type(order) is not int or order <= 0) or not set(classes) <= set(CLASSES) or not set(venues) <= {'TOSS', 'UPBIT'}:
        raise Refused('승인 내용의 형식이 맞지 않습니다.')
    return dict(budget=budget, loss=loss, order=order, venues=sorted(venues), classes=sorted(classes), products=sorted(products))


def table(db):
    db.executescript('create table if not exists halted(day text primary key, t integer, equity integer); create table if not exists approvals(t integer, text text);'
                     'create table if not exists opening(day text primary key, equity integer, t integer);')


def approve(db, s, t, phrase=''):
    """The first approval is stored. A larger budget needs the owner's own words again."""
    table(db)
    old = current(db)
    if old and s['budget'] > old['budget'] and phrase != PHRASE:
        raise Refused('증액은 본인이 확인 문구를 적어야 반영됩니다.')
    db.execute('insert into approvals values(?,?)', (t, json.dumps(s, sort_keys=True)))
    return s


def current(db):
    table(db)
    row = db.execute('select text from approvals order by rowid desc limit 1').fetchone()
    return json.loads(row[0]) if row else None


def allowance(db, venues, now, realized):
    """venues: {'TOSS': {t, cash, reserved, holdings, reconciled}, ...} in won. realized: profit of this programme so far, all days.

    Returns the won that may go into new purchases. Both venues must have answered lately and agree with the order book; otherwise nothing.
    """
    s = current(db)
    if not s:
        raise Refused('승인된 매매 범위가 없습니다.')
    today = day(now)
    for name in s['venues']:
        v = venues.get(name)
        if not v or any(type(v.get(k)) is not int or v[k] < 0 for k in ('t', 'cash', 'reserved', 'holdings', 'cost')):
            raise Refused(f'{name} 잔고를 확인하지 못했습니다.')
        if not 0 <= now-v['t'] <= FRESH or day(v['t']) != today:
            raise Refused(f'{name} 잔고가 오래됐습니다.')
        if v.get('reconciled') is not True:
            raise Refused(f'{name}의 미체결과 체결 내역이 장부와 맞지 않습니다.')
    mine = [venues[n] for n in s['venues']]
    held, cost, reserved = (sum(v[k] for v in mine) for k in ('holdings', 'cost', 'reserved'))
    # The programme's own money: what was approved, plus what it made or lost. Deposits and other holdings of the owner are not in it.
    equity = s['budget']+realized+held-cost
    db.execute('insert or ignore into opening values(?,?,?)', (today, equity, now))
    opening = db.execute('select equity from opening where day=?', (today,)).fetchone()[0]
    if opening <= 0 or equity <= opening*(1-s['loss']):
        db.execute('insert or ignore into halted values(?,?,?)', (today, now, equity))
    if db.execute('select 1 from halted where day=?', (today,)).fetchone():
        raise Refused(f"오늘 손실이 {s['loss']*100:.0f}%에 닿아 오늘은 새로 사지 않습니다.")
    return max(0, min(sum(v['cash'] for v in mine)-reserved, s['budget']+min(0, realized)-cost-reserved))


def permit(db, order, room, venues, book=None, slip=.01):
    """One purchase: inside the approved venue, class and amount, inside the cash of its own venue, and with an order book deep enough for its size."""
    from .markets import depth
    s = current(db)
    if order['venue'] not in s['venues'] or order['kind'] not in s['classes'] or order['product'] not in s['products']:
        raise Refused('승인된 거래소, 시장, 상품이 아닙니다.')
    v = venues[order['venue']]
    if order['krw'] > room or order['krw'] > v['cash']-v['reserved']:
        raise Refused('쓸 수 있는 돈보다 큰 주문입니다.')
    if s['order'] and order['krw'] > s['order']:
        raise Refused('승인된 주문 한도보다 큽니다.')
    if order['venue'] == 'UPBIT':
        if not book:
            raise Refused('호가를 확인하지 못했습니다.')
        extra, filled = depth(book, order['krw'])
        back, sold = depth(book, order['krw'], 'ask')
        spread = float(book['orderbook_units'][0]['ask_price'])/float(book['orderbook_units'][0]['bid_price'])-1
        cost = extra+back+spread+.001
        if filled < 1 or sold < 1 or cost > slip*(1 if order['kind'] != 'meme' else 1.5):
            raise Refused(f'이 금액을 받아 줄 호가가 얕습니다. 사고파는 데 {cost*100:.2f}%가 듭니다.')
        return dict(cost=round(cost, 5))
    return dict(cost=None)


def midnight(now):
    d = datetime.fromtimestamp(now, KST)
    return int(d.replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
