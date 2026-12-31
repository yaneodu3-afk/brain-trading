"""Forward-only paper account. Public prices only. No access to order submission."""
from datetime import datetime
from decimal import Decimal
import secrets
import threading
import time

from . import league, market, news, outlook, research, sources, toss, trader
from .market import MarketError, check

MODE='market_paper'


def security(key):
    return key.split('.')[0]


def fx_on(data, day):
    if market.FX not in data:
        return Decimal(1)
    row=next((v for v in reversed(data[market.FX]['bars']) if v[0]<=day),None)
    check(row and (datetime.fromisoformat(day)-datetime.fromisoformat(row[0])).days<=4,'같은 시점의 환율이 없습니다.')
    return Decimal(str(row[1]))


def costs(s,stock,buy):
    rates=market.fields(s['settings'])[-1]
    if stock['market']=='US':
        return rates['usFee']+rates['spread']
    return rates['krFee']+(0 if buy else rates['tax'])


def metrics(s):
    cash=s['capital']-s['used']+s['sales']
    held={}
    for f in s['flies']:
        for key,qty in f['positions'].items():
            held[key]=round(held.get(key,0)+qty,6)
    value=0
    for key,qty in held.items():
        stock=s['stocks'][key]
        gross=Decimal(str(stock['price']))*Decimal(str(qty))*Decimal(str(stock['markFX']))
        value+=max(0,int(gross)-market.charge(gross*costs(s,stock,False)))
    return dict(cash=cash,held=held,value=value,equity=cash+value,remaining=s['capital']-s['used'])


def execute(s,data):
    """Fill only a PREVIOUS decision at the first later session's closing price."""
    p=s['pending']
    if not p:
        return
    stock=s['stocks'][p['symbol']]
    entry=next((b for b in data[stock['ticker']]['bars'] if b[0]>p['after']),None)
    if not entry:
        return
    s['pending']=None
    if entry[4]<=0 or not entry[3]<=entry[1]<=entry[2]:
        s['note']='거래량이나 종가 범위를 확인할 수 없어 가상 주문을 만료했습니다.'
        return
    price=Decimal(str(entry[1]))
    buy=p['side']=='BUY'
    limit=Decimal(p['price'])
    fx=fx_on(data,entry[0]) if stock['market']=='US' else Decimal(1)
    qty=Decimal(str(p['qty']))
    gross=price*fx*qty
    commission=market.charge(gross*costs(s,stock,buy))
    net=market.charge(gross)+commission if buy else max(0,int(gross)-commission)
    check(qty>0 and p['side'] in ('BUY','SELL'))
    if (buy and (price>limit or net>p['reserve'])) or (not buy and price<limit):
        s['note']='다음 종가가 지정가나 배정액을 벗어나 가상 주문을 만료했습니다.'
        return
    fly=next(f for f in s['flies'] if f['id']==p['flyId'])
    if buy:
        check(net+s['used']<=s['capital'])
        s['used']+=net
    else:
        s['sales']+=net
    fee=(net-gross if buy else gross-net)/fx
    league.fill(s,fly,p['symbol'],p['side'],p['qty'],float(price*qty),float(fee),float(fx),entry[0])
    for key,v in list(fly['positions'].items()):
        if round(v,6)==0:
            fly['positions'].pop(key)
        else:
            fly['positions'][key]=round(v,6)
    close=datetime.fromisoformat(entry[0])
    close=(close.replace(hour=15,minute=30,tzinfo=toss.KST) if stock['market']=='KR' else
           close.replace(hour=16,tzinfo=toss.ET))
    s['orders'].insert(0,dict(p,automatic=True,status='FILLED',net=net,filled=p['qty'],
                              day=entry[0],firstFill=close.isoformat(),price=float(price)))
    s['note']='새 모의 체결을 반영했습니다.'


def plan(s,macro,now):
    rows=trader.rank(s,macro,now)
    s['reviews']=[]
    for row in rows:
        stock=s['stocks'][row['symbol']]
        miss=[step['title'] for step in stock['analysis']['steps'] if step['errors']]
        issue=('ETF는 기업 분석 대상에서 제외합니다.' if stock.get('etf') else
               ('자료 대기 · '+', '.join(miss[:2]) if miss else row['reason']))
        s['reviews'].append(dict(name=stock['name'],complete=row['complete'],steps=row['steps'],
                            action=row['action'],reason=issue))
    if s['pending'] or not macro.get('live'):
        return
    auto=dict(budget=s['capital'],used=s['used'],symbols=list(s['stocks']))
    left=int(s['capital']*min(.8,macro['exposure']))-s['used']
    for row in rows:
        key=row['symbol']
        stock=s['stocks'][key]
        if stock.get('etf') or stock.get('auto',{}).get('status')!='done':
            continue
        p=trader.proposal(s,row,auto,macro,max(0,left))
        if not p:
            continue
        market_day=now.astimezone(toss.KST if stock['market']=='KR' else toss.ET)
        if (market_day.date()-datetime.fromisoformat(stock['bars'][-1][0]).date()).days>5:
            continue
        reserve=0
        if p['side']=='BUY':
            held=metrics(s)['held'].get(key,0)
            unit=Decimal(str(stock['price']))*Decimal(str(stock['markFX']))
            cap=min(left, s['capital']//5-market.charge(Decimal(str(held))*unit))
            if cap<=0:
                continue
            size=min(Decimal(str(p['qty'])),market.lot_size(cap,unit,costs(s,stock,True),s['settings']['fractional']))
            if size<=0:
                continue
            p['qty']=float(size)
            reserve=market.unit_cost(size*unit,costs(s,stock,True))
        s['pending']=dict(p,after=market_day.date().isoformat(),reserve=reserve,period=row['period'],
                          reason=row['reason'],created=now.isoformat(timespec='seconds'))
        return


class MarketPaper:
    def __init__(self, app, research_settings=None):
        self.app=app
        self.research_settings=research_settings or dict
        self.prices=market.Prices(app.research_cache)
        self.wake=threading.Event()
        self.working=False
        self.next=0

    def providers(self):
        try:
            available=self.research_settings()
            return {k:v for k,v in available.items() if k in ('DART_API_KEY','FMP_API_KEY') and v}
        except (OSError,ValueError):
            return {}

    def view(self,s):
        if not s:
            return {'open':False,'sources':[k.split('_')[0] for k in self.providers()]}
        summary=metrics(s)
        return dict(summary,open=True,paused=s['paused'],working=self.working,opened=s['opened'],
                    id=s['id'],amount=s['capital'],spent=s['used'],sales=s['sales'],note=s['note'],
                    review=s['reviews'],paperOrders=s['orders'][:15],pending=s['pending'],checked=s['tick'],
                    benchmark=s['benchmark'],settings=s['settings'],curve=s['marks'][-366:])

    def handle(self,p):
        action=p.get('action')
        if action=='replay':
            return market.replay(self.prices,p)
        if action=='open':
            with self.app.lock:
                check(not self.app.read(MODE),'기존 가상 계좌가 있습니다.')
            settings={k:v for k,v in p.items() if k in ('amount','symbols','fractional','krFee','usFee','tax','spread')}
            keys,budget,fractional,rates=market.fields(settings)
            settings['sources']=[k.split('_')[0] for k in self.providers()] if p.get('useResearch') is True else []
            check(len(set(map(security,keys)))==len(keys),'중복된 기업을 제외하세요.')
            settings['symbols']=keys
            data=self.prices.load(keys)
            s=league.new_league(toss.trading_day(),budget,MODE)
            s.update(id=secrets.token_hex(16),settings=settings,opened=toss.now().isoformat(timespec='seconds'),
                     anchor=None,marks=[],used=0,sales=0,note='실제 시세와 공시 자료를 확인하고 있습니다.',
                     benchmark=None,pending=None,orders=[])
            self.mark(s,data)
            with self.app.lock:
                check(not self.app.read(MODE),'다른 화면에서 추적을 시작했습니다.')
                self.app.save(s)
                self.next=0
                self.wake.set()
                return self.view(s)
        with self.app.lock:
            s=self.app.read(MODE)
            if action=='status':
                return self.view(s)
            check(s and s['id']==p.get('id'),'가상 계좌를 다시 확인하세요.')
            if action=='clear':
                check(s['paused'] and p.get('confirm')=='가상 기록 삭제','추적을 중지한 후 기록 삭제를 확인하세요.')
                with self.app.db:
                    self.app.db.execute('DELETE FROM books WHERE mode=?',(MODE,))
                return self.view(None)
            if action=='pause':
                s.update(paused=True,pending=None,note='추적을 중지하고 미체결 가상 주문을 취소했습니다.')
            elif action=='resume' and s['paused']:
                s.update(paused=False,note='시세를 다시 확인합니다.',id=secrets.token_hex(16))
                self.next=0
                self.wake.set()
            else:
                raise MarketError('현재 실행할 수 없는 요청입니다.')
            self.app.save(s)
            return self.view(s)

    def mark(self,s,data):
        keys=s['settings']['symbols']
        _,days,_=market.aligned(data,keys)
        check(days and (toss.now().date()-datetime.fromisoformat(days[-1]).date()).days<=5
              and not any(d.get('cached') for d in data.values()),'최근 종가 확인 전까지 모의 체결을 보류합니다.')
        # Simulated buy-and-hold also has to wait for a close after the account was opened.
        if not s['anchor']:
            zone=toss.KST if any(data[k]['currency']=='KRW' for k in keys) else toss.ET
            opened=datetime.fromisoformat(s['opened']).astimezone(zone).date().isoformat()
            s['anchor']=next((d for d in days if d>opened),None)
        if s['anchor']:
            result=market.simulate(data,*market.fields(s['settings']),anchor=s['anchor'])
            check(result['start']==s['anchor'],'처음 매수한 날의 시세를 다시 확인합니다.')
            s['benchmark']={k:result[k] for k in ('start','end','endValue','profit','rate','cash')}
        else:
            s['benchmark']=dict(start=None,end=None,endValue=s['capital'],profit=0,rate=0,cash=s['capital'])
        for ticker in s['settings']['symbols']:
            series=data[ticker]
            key=security(ticker)
            bars=series['bars'][-260:]
            stock=s['stocks'].setdefault(key,dict(ticker=ticker,symbol=key,name=series['name'],research={},
                    auto=dict(status='waiting'),market='KR' if series['currency']=='KRW' else 'US'))
            if stock.get('bars'):
                old=stock['bars'][-1][:2]
                prior=next((b for b in series['bars'] if b[0]==old[0]),None)
                check(prior and prior[1]==old[1],'수정주가가 바뀌어 모의 체결을 보류합니다.')
            stock.update(bars=bars,price=bars[-1][1],etf=market.is_etf(series),
                         markFX=float(fx_on(data,bars[-1][0])) if stock['market']=='US' else 1.)
            if stock['market']=='US':
                s['fx']=stock['markFX']

    def analyze(self,s,stock,source):
        if stock['etf']:
            return
        cached=source.get(stock['symbol'],{})
        basis=(cached.get('research') or {}).get('basis') or ''
        if (cached.get('auto',{}).get('status')=='done' and basis.startswith('자동 수집')
            and cached['research'].get('asof')==s['day'] and len(cached.get('bars',[]))>=200):
            for field in ('research','dossier','forecasts','feed'):
                if field in cached:
                    stock[field]=cached[field]
            stock['auto']={'status':'done'}
        elif stock['research'].get('asof')!=s['day'] or stock['auto']['status']!='done':
            stock['auto']={'status':'waiting'}
            allowed=s['settings'].get('sources') or []
            keys={k:v for k,v in self.providers().items() if k.split('_')[0] in allowed} if allowed else {}
            c=sources.Client(self.app.research_cache,keys)
            result=research.collect(c,stock,s['day'],public_close=market.price_url(stock['ticker']))
            stock.update(research=result['research'],dossier=result['dossier'],auto={'status':'done'})
            outlook.preserve_forecasts(stock)
        league.analyze(stock,s['day'])
        if stock['analysis']['buy'] or any(stock['symbol'] in f['positions'] for f in s['flies']):
            stock['feed']=news.collect(self.app.research_cache,stock,toss.now())

    def refresh(self):
        with self.app.lock:
            s=self.app.read(MODE)
            if not s or s['paused'] or self.working:
                return
            self.working=True
        try:
            with self.app.lock:
                source=self.app.read('toss')['stocks']
                macro=self.app.insights.economy()
            data=self.prices.load(s['settings']['symbols'])
            old={k:x['bars'][-1][0] for k,x in s['stocks'].items()}
            self.mark(s,data)
            changed=any(old[k]!=x['bars'][-1][0] for k,x in s['stocks'].items())
            league.begin(s,toss.trading_day())
            s['note']='최신 종가를 반영했습니다.'
            execute(s,data)
            for stock in s['stocks'].values():
                with self.app.lock:
                    current=self.app.read(MODE)
                    if not current or current['paused'] or current['id']!=s['id']:
                        return
                try:
                    self.analyze(s,stock,source)
                except Exception:
                    stock['auto']={'status':'waiting'}
            league.assess(s,changed or not s['curve'])
            plan(s,macro,toss.now())
            if not s['orders'] and not s['pending']:
                s['note']='원칙을 충족한 매수 후보가 없어 현금으로 보유 중입니다.' if macro.get('live') else '거시 지표 확인 전이라 현금으로 보유 중입니다.'
            stamp=toss.now().isoformat(timespec='seconds')
            s['tick']=stamp
            if s['marks'] and s['marks'][-1][0]==stamp[:10]:
                s['marks'].pop()
            s['marks'].append([stamp[:10],metrics(s)['equity'],s['benchmark']['endValue']])
        except Exception as e:
            with self.app.lock:
                current=self.app.read(MODE)
                if not current or current['id']!=s['id']:
                    return
                s=current
            s['note']=str(e) if isinstance(e,MarketError) else '자료를 검증하지 못해 모의 거래를 보류합니다.'
        finally:
            with self.app.lock:
                self.working=False
                current=self.app.read(MODE)
                if current and not current['paused'] and current['id']==s['id']:
                    self.next=time.monotonic()+1800
                    self.app.save(s)

    def pump(self):
        while not self.app.closed:
            if time.monotonic()>=self.next:
                self.refresh()
            self.wake.wait(30)
            self.wake.clear()
