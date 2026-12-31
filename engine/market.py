"""End-of-day research prices, independent of every order and account transport."""
import calendar
import json
import math
import os
import re
import ssl
import tempfile
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP
from pathlib import Path
from urllib.parse import quote
from urllib.request import HTTPSHandler, Request, build_opener
from zoneinfo import ZoneInfo

import certifi

from . import toss, usage, watch
from .sources import Redirects


NAMES = {'069500.KS':'KODEX 200','SPY':'SPDR S&P 500','005930.KS':'삼성전자','000660.KS':'SK하이닉스',
         '035420.KS':'NAVER','NVDA':'엔비디아','AAPL':'애플','MSFT':'마이크로소프트','QQQ':'나스닥 100 ETF',
         '005380.KS':'현대차','035720.KS':'카카오','TSLA':'테슬라'}
FX = 'KRW=X'
LOCKS = [threading.Lock() for _ in range(32)]
POOL = ThreadPoolExecutor(max_workers=3,thread_name_prefix='public-close')
ZERO = Decimal('0')
ONE = Decimal('1')


class MarketError(ValueError):
    pass


def check(ok, message='시세 형식을 확인할 수 없습니다.'):
    if not ok:
        raise MarketError(message)


def symbols(values):
    check(isinstance(values,list) and 1 <= len(values) <= 10,'종목을 1~10개 선택하세요.')
    out=[]
    for item in values:
        check(isinstance(item,str) and len(item)<40,'종목코드를 확인하세요.')
        key=item.strip().upper()
        if re.fullmatch(r'[0-9]{6}',key):
            key+='.KS'
        check(re.fullmatch(r'(?:[0-9]{6}\.K[SQ]|[A-Z]{1,6}(?:-[A-Z])?)',key),
              '국내 6자리 코드 또는 미국 티커로 입력하세요. 코스닥은 .KQ를 붙이세요.')
        check(key not in out,'중복된 종목을 제외하세요.')
        out.append(key)
    return out


def capital(n):
    check(type(n) is int and 1 <= n <= 10**10,'금액은 1원부터 100억 원까지 정수로 입력하세요.')
    return n


def price_url(key):
    return 'https://finance.yahoo.com/quote/'+quote(key,safe='')+'/history/'


def parse(key, source, now):
    payload=source['chart']['result'][0]
    meta=payload['meta']
    domestic=key.endswith(('.KS','.KQ'))
    expected='KRW' if domestic or key==FX else 'USD'
    check(meta['symbol'].upper()==key and meta['currency']==expected)
    check(meta['instrumentType'] in (('CURRENCY',) if key==FX else ('EQUITY','ETF')))
    zone = ZoneInfo('Europe/London') if key==FX else (toss.KST if domestic else toss.ET)
    local=now.astimezone(zone)
    # No partially formed intraday candles, including half days.
    cutoff=local.date()
    if (domestic and local.hour>=16) or (not domestic and key!=FX and local.hour>=17):
        cutoff+=timedelta(days=1)
    prices=payload['indicators']['quote'][0]
    bars={}
    for i,stamp in enumerate(payload['timestamp']):
        day=datetime.fromtimestamp(stamp,zone).date()
        if day>=cutoff or day.weekday()>4:
            continue
        row=[prices[field][i] for field in ('close','high','low','volume')]
        if any(v is None for v in row):
            continue
        close,high,low,volume=row
        check(all(type(x) in (int,float) and math.isfinite(x) for x in row) and
              min(close,high,low)>0 and high>=low and volume>=0)
        # Splits are already reflected in close. Never add dividends a second time.
        bars[day.isoformat()]=[day.isoformat(),*[round(x,4 if domestic else 5) for x in (close,high,low)],int(volume)]
    check(len(bars)>=2,'일봉 이력이 부족합니다.')
    return dict(symbol=key,currency=expected,type=meta['instrumentType'],name=NAMES.get(key) or str(meta.get('shortName') or key)[:60],
                asOf=now.isoformat(timespec='seconds'),bars=[bars[k] for k in sorted(bars)])


def download(key):
    watch.emit('price',key+' · 일봉 요청','환산 또는 평가에 필요한 확정 종가와 거래량을 조회합니다.',source='Yahoo Finance',state='start',chart='price')
    usage.record('market')
    url='https://query1.finance.yahoo.com/v8/finance/chart/'+key+'?interval=1d&range=2y'
    context=ssl.create_default_context(cafile=certifi.where())
    opener=build_opener(Redirects(),HTTPSHandler(context=context))
    request=Request(url,headers={'User-Agent':'Mozilla/5.0 (compatible; BrainTrading/1.6)','Accept':'application/json'})
    with opener.open(request,timeout=9) as response:
        data=response.read(2_000_001)
    check(len(data)<=2_000_000)
    return parse(key,json.loads(data),toss.now())


class Prices:
    def __init__(self,folder):
        self.folder=Path(folder)/'daily'

    def get(self,key):
        check(key==FX or symbols([key])==[key])
        with LOCKS[hash(key)%len(LOCKS)]:
            self.folder.mkdir(parents=True,exist_ok=True,mode=0o700)
            dest=self.folder/(key+'.json')
            saved=None
            if dest.exists():
                try:
                    old=json.loads(dest.read_text())
                    if old['symbol']==key and old['bars'] and old['currency'] in ('KRW','USD'):
                        saved=old
                        if 0<=time.time()-dest.stat().st_mtime<1800:
                            watch.emit('price',key+' · 일봉 재사용','30분 안에 확인한 종가 자료를 다시 사용합니다.',source='로컬 저장본',chart='price')
                            return saved
                except (KeyError,ValueError,OSError,TypeError):
                    pass
            try:
                data=download(key)
            except Exception:
                if saved:
                    return dict(saved,cached=True)
                raise MarketError(key+' 시세를 불러오지 못했습니다. 종목코드와 네트워크를 확인하세요.') from None
            with tempfile.NamedTemporaryFile(mode='w',dir=self.folder,delete=False) as temp:
                json.dump(data,temp,allow_nan=False)
            os.replace(temp.name,dest)
            return data

    def load(self,keys):
        needed=list(keys)
        if any(not k.endswith(('.KS','.KQ')) for k in keys):
            needed.append(FX)
        result=dict(zip(needed,POOL.map(self.get,needed)))
        return result


def last_months(end,months):
    n=end.year*12+end.month-1-months
    year,m=divmod(n,12)
    return date(year,m+1,min(end.day,calendar.monthrange(year,m+1)[1]))


def charge(value):
    return int(value.to_integral_value(rounding=ROUND_CEILING))


def won(value):
    return int(value.to_integral_value(rounding=ROUND_HALF_UP))


def money_rate(n):
    check(type(n) in (int,float) and 0<=n<=5,'비용률은 0~5%로 지정하세요.')
    return Decimal(str(n))/100


def fields(p):
    keys=symbols(p.get('symbols'))
    budget=capital(p.get('amount'))
    fractional=p.get('fractional')
    check(type(fractional) is bool,'매수 단위를 확인하세요.')
    rates={k:money_rate(p.get(k,v)) for k,v in [('krFee',.02),('usFee',.1),('spread',.1),('tax',0)]}
    return keys,budget,fractional,rates


def unit_cost(raw,fee):
    return charge(raw)+charge(raw*fee)


def lot_size(budget,unit,rate,fractional):
    step=Decimal('0.000001') if fractional else ONE
    # Two integer round-ups are applied at purchase. Never borrow a fraction of a won.
    hi=int(Decimal(budget)/(unit*(1+rate)*step))
    lo=0
    while lo<hi:
        mid=(hi+lo+1)//2
        if unit_cost(unit*mid*step,rate)<=budget:
            lo=mid
        else:
            hi=mid-1
    return lo*step


def aligned(data,keys):
    maps={key:{bar[0]:Decimal(str(bar[1])) for bar in item['bars']} for key,item in data.items()}
    dates=sorted(set.intersection(*(set(maps[key]) for key in keys)))
    check(len(dates)>=2,'선택한 종목의 공통 거래일이 부족합니다.')
    fx={}
    for day in dates:
        if FX not in data:
            fx[day]=(ONE,day)
            continue
        # As-of join. Future FX marks are never borrowed to fill a missing observation.
        prior=max((d for d in maps[FX] if d<=day),default=None)
        if prior and (date.fromisoformat(day)-date.fromisoformat(prior)).days<=4:
            fx[day]=(maps[FX][prior],prior)
    check(dates[-1] in fx,'마지막 거래일의 환율을 확인하지 못했습니다.')
    return maps,[d for d in dates if d in fx],fx


def replay(prices,p):
    keys,budget,fractional,rates=fields(p)
    months=p.get('months',1)
    check(type(months) is int and months in (1,3,6,12),'조회 기간을 확인하세요.')
    data=prices.load(keys)
    return simulate(data,keys,budget,fractional,rates,months=months)


def simulate(data,keys,budget,fractional,rates,months=1,anchor=None):
    maps,days,fx=aligned(data,keys)
    check(days,'환율과 주가의 공통 날짜가 없습니다.')
    end=date.fromisoformat(days[-1])
    start=date.fromisoformat(anchor) if anchor else last_months(end,months)
    check(date.fromisoformat(days[0])<=start,'해당 기간을 계산할 일봉이 부족합니다. 더 짧은 기간을 선택하세요.')
    days=[d for d in days if d>=start.isoformat()]
    check(len(days)>=(1 if anchor else 2),'거래일이 부족합니다.')
    first,last=days[0],days[-1]
    curve=defaultdict(int)
    rows=[]
    cash=budget
    for key in keys:
        us=data[key]['currency']=='USD'
        fee=rates['usFee' if us else 'krFee']
        spread=rates['spread'] if us else ZERO
        tax=ZERO if us else rates['tax']
        entry=maps[key][first]
        unit=entry*(fx[first][0] if us else ONE)
        qty=lot_size(budget//len(keys),unit,fee+spread,fractional)
        cost=unit_cost(unit*qty,fee+spread)
        cash-=cost
        for day in days:
            gross=maps[key][day]*qty*(fx[day][0] if us else ONE)
            net=max(0,int(gross)-charge(gross*(fee+spread+tax)))
            curve[day]+=net
        rows.append(dict(symbol=key,name=data[key]['name'],currency=data[key]['currency'],qty=float(qty),
                         etf=is_etf(data[key]),
                         buy=float(entry),sell=float(maps[key][last]),paid=cost,value=net,profit=net-cost,
                         fees=cost-won(unit*qty)+won(gross)-net,url=price_url(key)))
    check(cash>=0)
    peak=budget
    drawdown=0
    history=[]
    for day in days:
        nav=cash+curve[day]
        peak=max(peak,nav)
        drawdown=min(drawdown,nav/peak-1)
        history.append([day,nav])
    final=history[-1][1]
    return dict(amount=budget,cash=cash,endValue=final,profit=final-budget,rate=round((final/budget-1)*100,4),
                fees=sum(r['fees'] for r in rows),rows=rows,history=history,start=first,end=last,
                mdd=round(drawdown*100,4),count=len(history),old=any(x.get('cached') for x in data.values())
                or (toss.now().date()-end).days>5,
                fx=([dict(date=fx[d][1],value=float(fx[d][0])) for d in (first,last)] if FX in data else []),
                fxUrl=price_url(FX),checked=min(x['asOf'] for x in data.values()))


def is_etf(series):
    # Earlier local cache entries may not include instrumentType.
    return series.get('type')=='ETF' or series['symbol'] in ('069500.KS','SPY','QQQ')
