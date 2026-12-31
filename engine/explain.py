"""Why the paper account shows this value and why it is not buying more. Reads the book, decides nothing."""
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from . import market_paper as paper, toss

# Closing prices are accepted only after these local hours. See market.parse.
SETTLED = {'KR': (toss.KST, 16), 'US': (toss.ET, 17)}
# Nothing this app may use supplies these two yet.
PAID = ('전문가 의견', '기관 매수')
FINAL = '최종 투자 판단'


def day(text):
    d = date.fromisoformat(text)
    return f'{d.month}월 {d.day}일'


def next_close(region, last, now):
    """The next closing price this book can receive, and when a check may first use it. Holidays are not known here."""
    zone, hour = SETTLED[region]
    d = now.astimezone(zone).date()
    if last and last >= d.isoformat():
        d += timedelta(days=1)
    while d.weekday() > 4:
        d += timedelta(days=1)
    ready = datetime.combine(d, time(hour), zone).astimezone(toss.KST)
    half = '오전' if ready.hour < 12 else '오후'
    return dict(day=d.isoformat(), ready=ready.isoformat(timespec='minutes'),
                text=f"{day(d.isoformat())} 종가는 "+('' if ready.date() == d else day(ready.date().isoformat())+' ')
                     +f"{half} {ready.hour%12 or 12}시가 지난 뒤의 점검부터 반영합니다. 휴장일이면 바뀌지 않습니다.")


def fees(s, m):
    """Paid at each fill, plus the exit cost already deducted from every holding."""
    total = Decimal(0)
    for o in s['orders']:
        stock = s['stocks'].get(o['symbol']) or dict(market='KR' if o['symbol'].isdigit() else 'US')
        rate, net = paper.costs(s, stock, o['side'] == 'BUY'), Decimal(o['net'])
        gross = net/(1+rate) if o['side'] == 'BUY' else net/(1-rate)
        if stock['market'] == 'KR':
            gross = Decimal(str(o['price']))*Decimal(str(o['filled']))
        total += abs(net-gross)
    for key, qty in m['held'].items():
        x = s['stocks'][key]
        total += Decimal(str(x['price']))*Decimal(str(qty))*Decimal(str(x['markFX']))
    return int(total)-m['value']


def blocked(s, x, held):
    """One cause per candidate, in the order the trading rules meet them."""
    key = x['symbol']
    stock = s['stocks'].get(key) or {}
    steps = (stock.get('analysis') or {}).get('steps', [])
    missing = [t['title'] for t in steps if t['errors']]
    review = next((r for r in s['reviews'] if r['name'] == x['name']), {})
    auto = stock.get('auto') or {}
    if (s['pending'] or {}).get('symbol') == key:
        return 'pending', '주문을 냈고 다음 거래일 종가에 체결을 확인합니다.'
    if key in held:
        if review.get('action') == '매도':
            return 'held', review['reason']
        return 'held', '이미 샀습니다. 새 분기 실적이 예상보다 5% 넘게 좋고 위험 보도가 없을 때만 더 삽니다.'
    paid = [t for t in missing if t in PAID]
    if x['market'] == 'US' and paid:
        return 'locked', ', '.join(paid)+' 자료가 들어오는 길이 아직 없습니다.'
    if key in s['issues'] or not steps:
        return 'data', s['issues'].get(key) or '아직 분석하지 못했습니다.'
    if missing:
        cause = [t for t in missing if t != FINAL] or missing
        detail = ''
        if auto.get('issue') == '장내거래 전후 주식수 불일치':
            detail = ' 내부자 거래 공시에서 거래 전후 주식 수가 서로 맞지 않습니다.'
        elif auto.get('issue'):
            detail = ' '+auto['issue'].rstrip('.')+'.'
        return 'data', '자료가 부족한 단계 · '+', '.join(cause)+'.'+detail
    return 'rule', review.get('reason') or '매수 조건을 모두 충족하지 못했습니다.'


GROUPS = [('pending', '체결 대기'), ('held', '보유 중'), ('rule', '조건 미충족'), ('data', '자료 부족'), ('locked', '현재 구조로는 매수 불가')]


def explain(s, now):
    m = paper.metrics(s)
    equity, profit = m['equity'], m['equity']-s['capital']
    cost = fees(s, m)
    holdings = []
    for key, qty in m['held'].items():
        x = s['stocks'][key]
        bought = next((o for o in s['orders'] if o['symbol'] == key and o['side'] == 'BUY'), {})
        holdings.append(dict(symbol=key, name=x['name'], market=x['market'], qty=qty, price=x['price'], day=x['bars'][-1][0],
                             bought=bought.get('price'), boughtDay=bought.get('day')))
    still = bool(holdings) and all(h['day'] == h['boughtDay'] for h in holdings)
    days = sorted({h['day'] for h in holdings})
    if not holdings:
        value = '보유한 주식이 없어 평가액이 움직이지 않습니다.'
    elif still:
        value = f'산 가격과 평가 가격이 모두 {day(days[0])} 종가라 아직 변동이 없습니다.' if len(days) == 1 else '산 날 이후의 새 종가가 아직 없어 변동이 없습니다.'
    else:
        value = f'주가 변동으로 {profit+cost:+,}원이 반영됐습니다.'
    if cost:
        value += f' 지금까지의 수수료와 팔 때 예상 수수료 {cost:,}원을 뺐습니다.'
    rows = []
    for x in s['candidates']:
        kind, text = blocked(s, x, m['held'])
        done = (s['stocks'].get(x['symbol'], {}).get('analysis') or {}).get('done', 0)
        rows.append(dict(symbol=x['symbol'], name=x['name'], kind=kind, text=text, done=done, steps=8 if x['market'] == 'KR' else 9))
    groups = [dict(kind=k, title=t, rows=[r for r in rows if r['kind'] == k]) for k, t in GROUPS]
    macro = s['macro'] or {}
    limit = int(s['capital']*min(.8, macro.get('exposure') or 0)) if macro.get('live') else None
    updates = [] if s['finished'] or s['paused'] else [
        dict(market=r, **next_close(r, max(h['day'] for h in holdings if h['market'] == r), now))
        for r in SETTLED if any(h['market'] == r for h in holdings)]
    return dict(basis=' · '.join(day(d) for d in days)+' 종가 기준' if days else '보유 주식 없음', days=days, still=still, value=value,
                fees=cost, move=profit+cost, holdings=holdings, cash=round(100*m['cash']/equity, 1) if equity else 0,
                stock=round(100*m['value']/equity, 1) if equity else 0, limit=limit, room=max(0, limit-s['used']) if limit is not None else None,
                updates=updates, groups=[g for g in groups if g['rows']])


def safe(s, now):
    """A wording problem must never stop the account from loading."""
    try:
        return explain(s, now)
    except Exception:
        return None
