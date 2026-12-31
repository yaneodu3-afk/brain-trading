"""Deterministic synthetic teaching market. No external symbol or quote can enter this path."""
from datetime import date, timedelta
from random import Random
from math import sin, exp

from . import rules, league

UNIVERSE = [
 ('KR','100001','가온전자',62400),('KR','100002','여울금융',32800),
 ('KR','100003','해솔산업',92000),('KR','100004','모아유통',26500),
 ('KR','100005','푸른통신',43800),('KR','100006','다온소재',51500),
 ('US','LUMA','루마 테크',142),('US','VOLA','볼라 에너지',54),
 ('US','NORI','노리 리테일',82),('US','BREE','브리 파이낸스',93)
]


def sample(m, i, p):
    method=['PER','PBR','EV/EBITDA','PSR'][i%4]
    own={'PER':16.,'PBR':1.25,'PSR':3.4,'EV/EBITDA':9.}[method]
    fair=p*(1.24+.07*(i%5))
    forward=fair/own
    if method=='EV/EBITDA':
        forward=(fair*100+200)/own
    datum=dict(asof='2025-12-31',review='2031-01-01',basis='가상 재무제표 · 현지 통화 백만 단위 · 직전 12개월 및 3년 추정',
        assets=390+i*12,liabilities=225,capex=89,cfo=154,cfi=-105,cff=-31,
        salesGrowth=(i*13+6)%42,profitGrowth=8+i,roe=8+(i*5)%21,
        method=method,own=own,history=own*.95,forward=[round(forward*k,3) for k in [1,1.12,1.24]],
        peers=[round(own*k,3) for k in [.85,.93,1,1.07,1.2]],growth=18,required=10,longGrowth=3,
        netClaims=[200]*3,shares=[100]*3,sales=2300,ar=342,days=365,finance='양호',band=[own*.7,own,own*1.23],
        insider=['매수','중립','매도'][i%3],liquid='충족',
        reasons='반복 매출 증가\n영업현금흐름 개선\n비교사 대비 낮은 배수',risks='수요 둔화\n원가 상승\n회수 지연',
        thesis='2분기 연속 영업현금흐름이 0 이하로 하락',broken='유지',verdict='매수 검토',
        limit=fair*.96,sector=9,sp=5,leader='추격' if i%2 else '주도',grade='A' if i!=9 else 'B',
        sectorMultiple=own,sectorRatio=1.2,analysts=f'4.5,매수,{fair:.2f}\n4.2,중립,{fair*.9:.2f}\n3.5,매도,15',
        institutions=14+i,invested=1300000+i*10000,flow='매수')
    paragraphs=['주력 제품이 매출의 65%를 차지하며 직판 계약에서 현금이 들어옵니다.',
                '경영진은 증설보다 부채 상환을 먼저 집행했습니다.',
                '시장 수요가 늘고 상위 기업의 점유율이 유지됐습니다.',
                '매출 증가와 함께 현금 회수도 개선됐습니다. 차입 만기가 분산돼 있습니다.',
                '현금창출력과 비교사 배수를 대조했습니다. 낙관 시나리오는 수요 회복을 가정합니다.',
                '최근 수정 일봉을 기준으로 수급과 추세를 관찰합니다.']
    paragraphs+=['계약이 실제 납품으로 이어지는 시점을 다음 분기에 점검합니다.',
                 '신규 수주와 매출채권 회수를 다음 실적 발표에서 확인합니다.'] if m=='KR' else [
                 '별점과 목표가 데이터에서 4점 이상 의견만 집계했습니다.',
                 '임원 거래에서 보상성 지급을 분리했습니다.','기관의 최근 공시 수량을 이전 분기와 대조했습니다.']
    datum['notes']={str(j+1):dict(text='[가상] '+s,url='https://example.invalid/demo') for j,s in enumerate(paragraphs)}
    return datum


def day_after(day):
    d=date.fromisoformat(day)+timedelta(days=1)
    while d.weekday()>=5:
        d+=timedelta(days=1)
    return d.isoformat()


def quote(index,key,day,p,m,initial=False):
    rng=Random(day+key)
    cycle=.0016*sin(index/13+int(index/48)*.8+int(ord(key[-1]))*1.7)
    vol=.009+UNIVERSE_INDEX[key]%4*.004
    drift=(.0001 if initial else .00052)+cycle
    common=Random(day).gauss(0,.006)
    close=round(max(.2,p*exp(drift+common+rng.gauss(0,vol))),0 if m=='KR' else 2)
    return [day,close,max(close,p)*(1+rng.random()*.01),min(close,p)*(1-rng.random()*.01),int(rng.uniform(250000,1300000))]


UNIVERSE_INDEX={row[1]:i for i,row in enumerate(UNIVERSE)}


def create(count=132):
    s=league.new_league('2026-01-02')
    for i,(m,key,name,p) in enumerate(UNIVERSE):
        day='2025-01-01'
        bars=[]
        while day<s['day']:
            bars.append(quote(len(bars),key,day,bars[-1][1] if bars else p,m,True))
            day=day_after(day)
        anchor=bars[-1][1]
        s['stocks'][key]=dict(name=name,symbol=key,market=m,price=anchor,bars=bars,research=sample(m,i,anchor))
    advance(s,count)
    return s


def paper_execute(s, f, old_prices):
    # Signals from t-1 can only fill at t. An entry is a limit order capped by the reviewed price.
    targets={p['symbol'] for p in f['plan']}
    budget=f['nav']*.92/f['slots']
    for key in list(f['positions']):
        stock=s['stocks'][key]
        if key in targets and stock['analysis']['buy']:
            continue
        qty=f['positions'][key]
        amount=qty*stock['price']
        league.fill(s,f,key,'SELL',qty,amount,amount*s['fee'+stock['market']]/100,league.rate(s,stock),s['day'])
    for k in f['plan']:
        key=k['symbol']
        if key in f['positions']:
            continue
        stock=s['stocks'][key]
        a=stock['analysis']
        if not a['buy'] or s['day']>=stock['research']['review']:
            continue
        fx=league.rate(s,stock)
        entry=min(a['valuation']['base'],old_prices[key]*1.02)
        if stock['market']=='KR':
            entry=min(entry,float(stock['research']['limit']))
        if stock['price']>entry:
            continue
        fraction=.5 if a['action']=='일부 매수' else 1
        fee=s['fee'+stock['market']]/100
        qty=int(min(budget*fraction,f['cash'])/(entry*fx*(1+fee)))
        if qty>0:
            amount=qty*stock['price']
            league.fill(s,f,key,'BUY',qty,amount,amount*fee,fx,s['day'])


def advance(s,count):
    if s['mode']!='demo' or count not in range(1,201):
        raise ValueError('모의 장부 범위를 확인하세요.')
    for _ in range(count):
        day=day_after(s['day']) if s['curve'] else s['day']
        league.begin(s,day)
        old={key:o['price'] for key,o in s['stocks'].items()}
        s['fx']=round(1340+32*sin(s['session']/24)+Random(day+'fx').gauss(0,3),2)
        for key,o in s['stocks'].items():
            bar=quote(s['session'],key,day,o['price'],o['market'])
            o['price']=bar[1]
            o['bars']=(o['bars']+[bar])[-260:]
        for f in league.alive(s):
            if f['plan'] or f['positions']:
                paper_execute(s,f,old)
        league.assess(s)

