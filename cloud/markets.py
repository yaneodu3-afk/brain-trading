"""What is traded where, whether it trades now, and since when a fact was public. Public data only, no key."""
from datetime import datetime, timedelta, timezone
import json
import re
import ssl
import urllib.request

KST = timezone(timedelta(hours=9))
CLASSES = ('stock', 'btc', 'alt', 'meme')
# One way, fee plus a cautious guess for the gap between quote and fill. The same numbers as engine/assets.py.
FEE = dict(stock=.0020, btc=.0010, alt=.0015, meme=.0035)
MEME = {'DOGE', 'SHIB', 'PEPE', 'TRUMP', 'BONK', 'PENGU'}
ALT = {'ETH', 'XRP', 'SOL', 'ADA', 'LINK', 'AVAX', 'TRX', 'DOT'}
STALE = 180


class Unknown(ValueError):
    """Not something this program knows how to place."""


def identify(key):
    """The app's key -> (full name, class). Venue, market and code together, so equal codes on two exchanges never mix."""
    if m := re.fullmatch(r'KRW-([A-Z0-9]{1,12})', key or ''):
        kind = 'btc' if m[1] == 'BTC' else 'meme' if m[1] in MEME else 'alt' if m[1] in ALT else None
        if not kind:
            raise Unknown(f'분류하지 않은 코인입니다: {m[1]}')
        return f'UPBIT:KRW:{m[1]}', kind
    if m := re.fullmatch(r'(\d{6})\.(KS|KQ)', key or ''):
        return f"TOSS:{'KOSPI' if m[2] == 'KS' else 'KOSDAQ'}:{m[1]}", 'stock'
    if re.fullmatch(r'[A-Z]{1,5}', key or ''):
        return f'TOSS:US:{key}', 'stock'
    raise Unknown('종목 이름을 알아보지 못했습니다.')


def state(kind, now, traded, session=None, venue_last=None):
    """open, closed, halted, maintenance or stale. `traded` is the exchange's own time of the last trade.

    session: (start, end) of today's regular hours as the exchange calendar gives them, None on a holiday. venue_last: newest trade anywhere on the venue.
    """
    if traded is None or traded > now+5:
        return 'stale'
    if kind == 'stock':
        if not session or not session[0] <= now < session[1]:
            return 'closed'
        return 'open' if now-traded <= 20*60 and traded >= session[0] else 'halted'
    if now-traded <= STALE:
        return 'open'
    # Coins trade day and night. When nothing at all trades there, the exchange is resting; when only this one is silent, this one is stopped.
    return 'maintenance' if venue_last is not None and now-venue_last > STALE else 'halted'


def public_before(fact, at):
    """May a decision made at `at` use this? Only when its first publication is known and was earlier, and this server really had it by then."""
    p, s = fact.get('public_at'), fact.get('seen_at')
    return type(p) is int and type(s) is int and p <= s <= at


# ---- public feeds ----
def fetch(url, timeout=8):
    try:
        import certifi
        ctx = ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        ctx = ssl.create_default_context()
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (paper research)', 'Accept': 'application/json'}), timeout=timeout, context=ctx) as r:
        return json.loads(r.read(4_000_001))


def coins(keys, get=fetch):
    """One code Upbit no longer lists would make the whole answer an error, so only listed ones are asked for."""
    listed = {x['market'] for x in get('https://api.upbit.com/v1/market/all?is_details=true') if not (x.get('market_event') or {}).get('warning')}
    keys = [k for k in keys if k in listed]
    rows = get('https://api.upbit.com/v1/ticker?markets='+','.join(keys))
    last = max((int(q['trade_timestamp'])//1000 for q in rows), default=None)
    return [dict(key=q['market'], price=float(q['trade_price']), traded=int(q['trade_timestamp'])//1000, session=None, venue_last=last) for q in rows]


def share(key, get=fetch):
    """Yahoo gives today's regular hours of the exchange itself. On a holiday the last trade is from another day, so nothing is open."""
    m = get(f'https://query1.finance.yahoo.com/v8/finance/chart/{key}?interval=1d&range=1d')['chart']['result'][0]['meta']
    p = m['currentTradingPeriod']['regular']
    if m['symbol'].upper() != key:
        raise Unknown('다른 종목의 시세가 왔습니다.')
    return dict(key=key, price=float(m['regularMarketPrice']), traded=int(m['regularMarketTime']), session=(int(p['start']), int(p['end'])), venue_last=None)


def depth(book, krw, side='bid'):
    """Walk the order book with an order of this size. Returns (average price paid beyond the best, share of the order that would fill)."""
    units = book['orderbook_units']
    price, size = ('ask_price', 'ask_size') if side == 'bid' else ('bid_price', 'bid_size')
    best, left, got = float(units[0][price]), float(krw), 0.
    for u in units:
        take = min(left, float(u[price])*float(u[size]))
        got += take/float(u[price])
        left -= take
        if left <= 0:
            break
    spent = krw-left
    if not got:
        return 1., 0.
    average = spent/got
    return abs(average/best-1), spent/krw


def day(t):
    return datetime.fromtimestamp(t, KST).date().isoformat()
