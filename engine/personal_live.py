"""A personal brain inside an approved real session. It can only narrow what the existing rules allow, or sell by its owner's own limits.

This module proposes. Budget, principles, market hours, price bands and the single submission stay in service.py.
"""
from decimal import Decimal

from . import brain, personal, toss, trader


def basis(s, key, ident):
    """Average price actually paid by automatic buys, from the broker's own fill totals."""
    amount, filled = Decimal(0), 0
    for o in s['orders']:
        if o['symbol'] == key and o['flyId'] == ident and o['side'] == 'BUY' and o.get('automatic') and int(o['filled']):
            amount += Decimal(str(o.get('amount') or 0))
            filled += int(o['filled'])
    return float(amount/filled) if filled and amount > 0 else None


def owned(s):
    return {k for f in s['flies'] for k in f['positions'] if trader.managed_qty(s, k, f['id'])} | {
        o['symbol'] for o in s['orders'] if o.get('automatic') and o['side'] == 'BUY' and o['status'] not in ('FILLED', 'REJECTED', 'CANCELED')}


def sale(s, key, stock, p, x):
    for f in s['flies']:
        qty = min(f['positions'].get(key, 0), trader.managed_qty(s, key, f['id']))
        cost = basis(s, key, f['id']) if qty else None
        if not cost:
            continue
        why = personal.leave(p, x, cost, price=stock['price'])
        today = toss.now().date().isoformat()
        # A day order that did not fill is tried again on the next day, not every minute.
        tried = any(o['symbol'] == key and o['side'] == 'SELL' and o.get('automatic') and str(o['day'])[:10] == today for o in s['orders'])
        if why:
            return why, None if tried else dict(symbol=key, side='SELL', qty=int(qty), price=str(stock['price']), flyId=f['id'])
    return '', None


def rows(own, s, ranked, auto):
    p, rules = own['profile'], own['profile']['rules']
    f, delta = personal.fly(p, own['plastic'], own['name']), brain.decode(own['plastic'])
    have = owned(s)
    room = p['slots']-len(have)
    share = 1-(rules['cash'] or 0)/100
    left = int(auto['budget']*share)-auto['used']
    out = []
    for r in ranked:
        r, key = dict(r), r['symbol']
        stock = s['stocks'][key]
        x = personal.arrays((stock.get('bars') or [])[-260:])
        buying = r['action'] in ('신규매수', '추가매수')
        if x is None or not stock.get('price'):
            if buying:
                r.update(action='대기', reason='일봉이 부족해 내 두뇌로 판단하지 못했습니다.')
            out.append((0, -9, r))
            continue
        why, order = sale(s, key, stock, p, x)
        if why:
            r.update(action='매도', reason='내 기준 · '+why, order=order)
            out.append((2 if order else 0, 0, r))
            continue
        obs = stock.get('features') or personal.experiment.inputs(x, len(x['c'])-1)
        score, _, covered = personal.blend(p, personal.style(x, stock=stock), personal.sense(f, obs, delta, own['level']))
        r['personal'] = round(score, 3)
        if buying:
            unit = stock['price']*(s['fx'] if stock['market'] == 'US' else 1)
            most = min(share/p['slots'], (rules['position'] or 100)/100)*auto['budget']/int(rules['split'] or 1)
            qty = int(min(most, left)/unit) if unit > 0 else 0
            stop = (f'내 두뇌의 점수가 낮습니다({score:+.2f}).' if score <= .05 else f'내 성향의 {100-covered}%를 차지하는 자료가 없습니다.' if covered < 60 else
                    personal.gate(p, x) or (f"보유 한도 {p['slots']}종목을 채웠습니다." if key not in have and room <= 0 else '') or
                    ('내가 정한 한도로는 1주도 살 수 없습니다.' if qty < 1 else ''))
            if stop:
                r.update(action='대기', reason='내 기준 · '+stop)
            else:
                r['maxQty'] = qty
        out.append((1 if buying and 'maxQty' in r else 0, score, r))
    return [r for _, _, r in sorted(out, key=lambda v: (-v[0], -v[1]))]
