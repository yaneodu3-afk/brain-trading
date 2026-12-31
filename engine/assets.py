"""Daily prices beyond single shares: coins from Upbit, bond funds and shares from Yahoo Finance. Public prices only, no account."""
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener
import json
import math
import os
import ssl
import tempfile
import threading
import time

import certifi
import numpy as np

from . import market, toss, usage
from .market import MarketError, check

KINDS = dict(btc='비트코인', alt='알트코인', meme='밈코인', bond='채권', stock='주식')
COINS = dict(btc=('BTC',), alt=('ETH', 'XRP', 'SOL', 'ADA', 'LINK', 'AVAX', 'TRX', 'DOT'),
             meme=('DOGE', 'SHIB', 'PEPE', 'TRUMP', 'BONK', 'PENGU'))
FUNDS = {'TLT': '미국 국채 20년 이상', 'IEF': '미국 국채 7~10년', 'SHY': '미국 국채 1~3년', 'LQD': '미국 우량 회사채',
         'HYG': '미국 고수익 회사채', 'TIP': '미국 물가 연동 국채', '148070.KS': '한국 국고채 10년', '114260.KS': '한국 국고채 3년'}
SHARES = {'SPY': 'S&P 500 ETF', '069500.KS': 'KODEX 200', '005930.KS': '삼성전자', '000660.KS': 'SK하이닉스',
          'NVDA': '엔비디아', 'AAPL': '애플', 'MSFT': '마이크로소프트', 'MU': '마이크론'}
UPBIT = 'https://api.upbit.com/v1/'
# One way: fee plus a cautious guess for the gap between quote and fill.
COST = dict(btc=.0010, alt=.0015, meme=.0035, bond=.0020, stock=.0020)
LOCK = threading.Lock()


class Stay(HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise MarketError('허용되지 않은 경로')


def fetch(url):
    opener = build_opener(Stay(), HTTPSHandler(context=ssl.create_default_context(cafile=certifi.where())))
    usage.record('market')
    with opener.open(Request(url, headers={'User-Agent': 'BrainTrading/2.1', 'Accept': 'application/json'}), timeout=10) as r:
        raw = r.read(4_000_001)
    check(len(raw) <= 4_000_000)
    return json.loads(raw)


def clean(rows):
    """[day, close, high, low, volume], strictly ordered and finite."""
    out = {}
    for day, *v in rows:
        if all(type(x) in (int, float) and math.isfinite(x) for x in v) and min(v[:3]) > 0 and v[1] >= v[2] and v[3] >= 0:
            out[date.fromisoformat(day).isoformat()] = [day, *map(float, v)]
    return [out[d] for d in sorted(out)]


def coin_days(code):
    rows, to = [], ''
    for _ in range(6):
        page = fetch(UPBIT+f'candles/days?market=KRW-{code}&count=200'+(f'&to={to}' if to else ''))
        rows += [[x['candle_date_time_utc'][:10], x['trade_price'], x['high_price'], x['low_price'], x['candle_acc_trade_volume']] for x in page]
        if len(page) < 200:
            break
        to = page[-1]['candle_date_time_utc']
        time.sleep(.13)
    today = datetime.now(timezone.utc).date().isoformat()
    return clean(r for r in rows if r[0] < today)      # the running day is never treated as closed


def fund_days(key):
    data = fetch('https://query1.finance.yahoo.com/v8/finance/chart/'+quote(key, safe='.')+'?interval=1d&range=5y')
    x = data['chart']['result'][0]
    check(x['meta']['symbol'].upper() == key and x['meta']['currency'] == ('KRW' if key.endswith(('.KS', '.KQ')) else 'USD'))
    zone, hour = (toss.KST, 16) if key.endswith(('.KS', '.KQ')) else (toss.ET, 17)
    now, q = toss.now().astimezone(zone), x['indicators']['quote'][0]
    last = now.date().isoformat() if now.hour >= hour else None
    rows = []
    for i, stamp in enumerate(x['timestamp']):
        day = datetime.fromtimestamp(stamp, zone).date().isoformat()
        if (day < now.date().isoformat() or day == last) and None not in (q['close'][i], q['high'][i], q['low'][i], q['volume'][i]):
            rows.append([day, q['close'][i], max(q['high'][i], q['close'][i]), min(q['low'][i], q['close'][i]), q['volume'][i]])
    return clean(rows)


class Assets:
    def __init__(self, cache):
        self.folder = Path(cache)/'arena'
        self.rate = market.Prices(cache)

    def saved(self, name, seconds, make):
        dest = self.folder/(name+'.json')
        try:
            if time.time()-dest.stat().st_mtime < seconds:
                return json.loads(dest.read_text())
        except (OSError, ValueError):
            pass
        with LOCK:
            value = make()
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        with tempfile.NamedTemporaryFile('w', dir=self.folder, delete=False) as tmp:
            json.dump(value, tmp, allow_nan=False)
        os.replace(tmp.name, dest)
        return value

    def names(self):
        """Korean names of tradable KRW coins. Upbit's own trading warnings are left out."""
        rows = self.saved('coins', 6*3600, lambda: fetch(UPBIT+'market/all?is_details=true'))
        return {x['market'][4:]: x['korean_name'] for x in rows if x['market'].startswith('KRW-') and not x['market_event']['warning']}

    def catalog(self, kinds):
        out = {}
        if {'btc', 'alt', 'meme'} & set(kinds):
            names = self.names()
            for k in ('btc', 'alt', 'meme'):
                if k in kinds:
                    out.update({'KRW-'+c: (k, names[c]) for c in COINS[k] if c in names})
        if 'bond' in kinds:
            out.update({c: ('bond', n) for c, n in FUNDS.items()})
        if 'stock' in kinds:
            out.update({c: ('stock', n) for c, n in SHARES.items()})
        return out

    def days(self, key, age=1800):
        safe = key.replace('.', '_')
        return self.saved(safe, age, lambda: coin_days(key[4:]) if key.startswith('KRW-') else fund_days(key))

    def load(self, items, say=lambda *_: None, age=1800):
        """Everything with at least 300 closed days. A source that fails is named, not hidden."""
        good, bad = {}, []
        for i, (key, (kind, name)) in enumerate(items.items()):
            say(i, len(items), name)
            try:
                rows = self.days(key, age)
                if len(rows) < 300:
                    bad.append([name, '기록이 300일보다 짧음'])
                    continue
                good[key] = dict(kind=kind, name=name, rows=rows)
            except Exception:
                bad.append([name, '시세를 받지 못함'])
        return good, bad

    def now(self, keys):
        """Latest price in won, and the day it belongs to."""
        out = {}
        coins = [k for k in keys if k.startswith('KRW-')]
        if coins:
            for x in fetch(UPBIT+'ticker?markets='+','.join(coins)):
                out[x['market']] = (float(x['trade_price']), datetime.now(timezone.utc).date().isoformat())
        others = [k for k in keys if k not in out and not k.startswith('KRW-')]
        fx = float(self.rate.get(market.FX)['bars'][-1][1]) if any(not k.endswith(('.KS', '.KQ')) for k in others) else 1
        for k in others:
            day, close, *_ = self.days(k)[-1]
            out[k] = (close*(1 if k.endswith(('.KS', '.KQ')) else fx), day)
        return out


def grid(items):
    """One calendar for all. On a day a market is shut its price stands still and nothing can trade."""
    days = sorted({r[0] for x in items.values() for r in x['rows']})
    at = {d: i for i, d in enumerate(days)}
    keys = list(items)
    shape = (len(days), len(keys))
    close, opened = np.full(shape, np.nan), np.zeros(shape, bool)
    from .flies import features, WIDTH
    x = np.zeros((*shape, WIDTH), np.float32)
    raw = []
    for j, k in enumerate(keys):
        rows = items[k]['rows']
        idx = np.array([at[r[0]] for r in rows])
        c, h, l, v = np.array([r[1:] for r in rows], float).T
        close[idx, j], opened[idx, j] = c, True
        f = features(c, h, l, v)
        fill = np.maximum.accumulate(np.where(opened[:, j], np.arange(len(days)), -1))
        pos = np.full(len(days), -1)
        pos[idx] = np.arange(len(idx))
        src = np.where(fill >= 0, pos[np.maximum(fill, 0)], -1)
        close[:, j] = np.where(src >= 0, c[np.maximum(src, 0)], np.nan)
        x[:, j] = np.where((src >= 60)[:, None], f[np.maximum(src, 0)], 0)
        opened[:, j] &= src >= 60
        raw.append(dict(v=v[60:], h=h[60:], l=l[60:]))
    return dict(days=days, keys=keys, close=close, open=opened, x=x, raw=raw,
                cost=np.array([COST[items[k]['kind']] for k in keys]), kinds=[items[k]['kind'] for k in keys])
