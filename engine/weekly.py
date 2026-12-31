"""An expiring, isolated competition using actual daily closes and simulated KRW only."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
import json
import secrets
import threading
import time

from . import explain, league, market, market_paper as paper, toss, week_research as scan, watch
from .market import MarketError, check

MODE='week_paper'
BUDGET=20_000_000
DURATION=timedelta(days=7)
TURN=threading.BoundedSemaphore(2)   # Market checks at once on this Mac, however many members there are.


def stamp(t):
    return t.astimezone(toss.KST).isoformat(timespec='seconds')


def fresh(t):
    s=league.new_league(toss.trading_day(t),BUDGET,MODE)
    s.update(id=secrets.token_hex(16),opened=stamp(t),ends=stamp(t+DURATION),finished=False,
        settings=dict(amount=BUDGET,symbols=[],fractional=False,krFee=.02,usFee=.1,spread=.1,tax=0),
        note='두 시장에서 분석할 기업을 고르고 있습니다.',used=0,sales=0,pending=None,orders=[],
        candidates=[],counts={},scanned='',round=0,marks=[],macro={},issues={},attempt='',log=[],checks=0)
    return s


def due(s,now):
    return now>=datetime.fromisoformat(s['ends'])


def log(s,now,msg):
    s['log'].insert(0,[stamp(now),msg])
    del s['log'][150:]


def daily(s,now):
    m=paper.metrics(s)
    d=stamp(now)[:10]
    if s['marks'] and s['marks'][-1][0]==d:
        s['marks'].pop()
    s['marks'].append([d,m['equity'],m['cash'],len(s['orders'])])


def finish(s):
    s.update(finished=True,paused=True,pending=None,
             note='7일 종료 · 새 주문을 중단하고 미체결을 취소했습니다. 보유분은 마지막 확인 종가로 평가합니다.')
    log(s,datetime.fromisoformat(s['ends']),s['note'])


def price_ok(series,region,now):
    latest=date.fromisoformat(series['bars'][-1][0])
    today=now.astimezone(toss.KST if region=='KR' else toss.ET).date()
    return (not series.get('cached') and 0<=(today-latest).days<=5
            and not market.is_etf(series) and series['currency']==('KRW' if region=='KR' else 'USD')
            and series['bars'][-1][1]>0)


def refresh_stock(s,row,data,now):
    key,ticker=row['symbol'],row['ticker']
    series=data.get(ticker)
    if not series or series['symbol']!=ticker or not price_ok(series,row['market'],now):
        raise MarketError('최근 종가 확인 대기')
    bars=series['bars'][-260:]
    old=s['stocks'].get(key)
    if old:
        last=old['bars'][-1]
        previous=next((b for b in series['bars'] if b[0]==last[0]),None)
        check(previous,'이전 기준일 일봉 누락 · 재조회 대기')
        check(previous[1]==last[1],'수정주가 변경 · 재검증 대기')
    fx=1.0
    if row['market']=='US':
        check(market.FX in data and not data[market.FX].get('cached'),'환율 대기')
        fx=float(paper.fx_on(data,bars[-1][0]))
        s['fx']=fx
    stock=s['stocks'].setdefault(key,dict(ticker=ticker,symbol=key,market=row['market'],name=row['name'],
                                           auto=dict(status='waiting'),research={}))
    stock.update(price=bars[-1][1],bars=bars,markFX=fx)
    return stock


def describe(s):
    reviews={r['name']:r for r in s['reviews']}
    rows=[]
    for x in s['candidates']:
        k=x['symbol']
        stock=s['stocks'].get(k,{})
        analysis=stock.get('analysis',{})
        a=reviews.get(x['name'],{})
        auto=stock.get('auto',{})
        missing=[step['title'] for step in analysis.get('steps',[]) if step['errors']]
        issue=s['issues'].get(k) or auto.get('issue')
        note=a.get('reason','자료 확인 중')
        if issue:
            note=issue
        elif missing:
            note='자료 대기 · '+', '.join(missing)
        elif analysis.get('action')=='관망':
            note=' · '.join(analysis.get('reasons',[]))
        elif a.get('action') in ('신규매수','추가매수') and (not s['pending'] or s['pending']['symbol']!=k):
            note+=' · 지정가, 주문 차례 및 잔여 한도 확인'
        rows.append(dict(symbol=k,ticker=x['ticker'],name=x['name'],market=x['market'],votes=x['votes'],
                done=analysis.get('done',0),steps=8 if x['market']=='KR' else 9,
                action='보류' if issue or missing else a.get('action','확인 중'),reason=note,
                price=stock.get('price'),date=stock['bars'][-1][0] if stock.get('bars') else None,
                value=(analysis.get('valuation') or {}).get('base'),risk=stock.get('feed',{}).get('risk'),
                evidence=auto.get('evidence',[])[:3]))
    return rows


def report(s,working=False,progress=''):
    m=paper.metrics(s)
    pending=s['pending']
    reserved=pending['reserve'] if pending else 0
    check(s['mode']==MODE and s['capital']==BUDGET and 0<=reserved<=m['remaining']<=BUDGET)
    return dict(m,open=True,amount=BUDGET,opened=s['opened'],ends=s['ends'],id=s['id'],
        finished=s['finished'],paused=s['paused'],working=working,progress=progress,checked=s['tick'],
        attempt=s['attempt'],checks=s['checks'],flies=len(league.alive(s)),pending=pending,orders=s['orders'],
        reserved=reserved,spent=s['used'],profit=m['equity']-BUDGET,rate=100*(m['equity']/BUDGET-1),
        note=s['note'],macro=s['macro'],counts=s['counts'],rows=describe(s),daily=s['marks'],log=s['log'][:25])


class Weekly:
    def __init__(self,app):
        self.app=app
        self.prices=market.Prices(app.research_cache)
        self.wake=threading.Event()
        self.next=0
        self.work=None
        self.progress=''
        self.journal=watch.Journal(app.research_cache.parent)
        self.version=0

    def save(self,s):
        self.app.save(s)
        self.version+=1

    def current(self):
        # Under the app lock. Checking the deadline is independent of provider availability.
        s=self.app.read(MODE)
        if s and not s['finished'] and due(s,toss.now()):
            finish(s)
            self.save(s)
        return s

    def handle(self,p):
        action=p.get('action')
        with self.app.lock:
            s=self.current()
            if action=='status':
                check(set(p)=={'action'})
                if not s:
                    return dict(open=False,amount=BUDGET)
            elif action=='start':
                check(not s,'이미 7일 모의투자 기록이 있습니다.')
                check(set(p)=={'action','amount'} and type(p['amount']) is int and p['amount']==BUDGET,
                      '가상 원금 2,000만 원만 지원합니다.')
                s=fresh(toss.now())
                log(s,toss.now(),'가상 원금 2,000만 원의 7일 모의투자를 시작했습니다.')
                self.save(s)
                self.next=0
                self.wake.set()
            elif action in ('pause','resume'):
                check(set(p)=={'action','id'} and s and p['id']==s['id'],'다시 확인하세요.')
                check(not s['finished'],'종료된 기록입니다.')
                check(s['paused']==(action=='resume'),'이미 처리한 요청입니다.')
                s.update(id=secrets.token_hex(16),paused=action=='pause',pending=None,
                         note='일시 중지 · 미체결을 취소했습니다. 종료 시각은 유지됩니다.' if action=='pause' else '남은 기간 추적을 재개했습니다.')
                log(s,toss.now(),s['note'])
                self.save(s)
                self.next=0
                self.wake.set()
            else:
                raise MarketError('7일 모의투자에서 지원하지 않는 요청입니다.')
            working=self.work==s['id'] and not s['paused']
            return dict(report(s,working,self.progress if working else ''),why=explain.safe(s,toss.now()))

    def audit(self,s):
        report(s)

    def active(self,s):
        if due(s,toss.now()):
            return False
        with self.app.lock:
            current=self.app.read(MODE)
            return bool(current and current['id']==s['id'] and not current['paused'])

    def prices_for(self,rows):
        keys=[x['ticker'] for x in rows]
        lookup={x['ticker']:x for x in rows}
        if any(x['market']=='US' for x in rows):
            keys.append(market.FX)
        def load(key):
            try:
                item=lookup.get(key,{})
                with watch.scope(symbol=item.get('symbol',''),name=item.get('name','원·달러')):
                    return self.prices.get(key)
            except Exception:
                return None
        return {k:v for k,v in zip(keys,market.POOL.map(watch.worker(load),keys)) if v}

    def assess_one(self,s,stock):
        if not self.active(s):
            return
        with watch.scope(symbol=stock['symbol'],name=stock['name']):
            try:
                scan.analyze(self.app.research_cache,s,stock,lambda:self.active(s))
            except Exception:
                stock['auto']=dict(status='waiting')
                stock['research']={}
                s['issues'][stock['symbol']]='기업 공시 및 재무자료를 다시 확인합니다.'
                watch.emit('source','공시·재무자료 확인 대기','근거를 확인한 뒤 다시 평가합니다.','이번 회차 조회 불가',state='wait')

    def evaluate(self,s):
        now=toss.now()
        watch.emit('macro','연준 점도표 · FRED','금리·물가·고용 자료의 최신 여부를 확인합니다.',state='start')
        with self.app.lock:
            self.app.insights.economy()  # warm the asynchronous macro feed
        day=toss.trading_day(now)
        league.begin(s,day)
        self.progress='국내·미국 1차 후보 선정'
        if day!=s['scanned'] or any(x.get('missing') for x in s['counts'].values()):
            rows,counts=scan.shortlist(s,self.app.research_cache,date.fromisoformat(day),lambda:self.active(s))
            check({key for f in s['flies'] for key in f['positions']} <= {x['symbol'] for x in rows})
            if s['pending']:
                check(s['pending']['symbol'] in {x['symbol'] for x in rows})
            s.update(candidates=rows,counts=counts,scanned=day,round=s['round']+int(s['scanned']!=day))
            s['settings']['symbols']=market.symbols([x['ticker'] for x in rows])
            log(s,now,'분석 후보 선정 · '+', '.join(x['symbol'] for x in rows))
        else:
            watch.emit('screen','당일 후보 유지','새 기준일에 두 시장을 다시 선별합니다.',f"기존 후보 {len(s['candidates'])}곳")
        if not self.active(s):
            return
        rows=s['candidates']
        self.progress='확정 종가와 원·달러 환율 확인'
        data=self.prices_for(rows)
        symbols={x['symbol'] for x in rows}
        s['stocks']={k:v for k,v in s['stocks'].items() if k in symbols}
        for f in s['flies']:
            f['plan']=[]
        s['issues']={}
        ready=[]
        changed=False
        for row in rows:
            k=row['symbol']
            try:
                previous=s['stocks'][k]['bars'][-1][0] if k in s['stocks'] else None
                stock=refresh_stock(s,row,data,now)
                changed|=previous is not None and previous!=stock['bars'][-1][0]
                ready.append(stock)
                with watch.scope(symbol=k,name=row['name']):
                    watch.emit('price','확정 종가 · 거래량','미체결 주문과 보유 종목을 마지막 확정 종가로 점검합니다.',
                               f"{stock['bars'][-1][0]} · {stock['price']:,}",source='Yahoo Finance',chart='price')
            except (ValueError,KeyError,TypeError,IndexError) as exc:
                s['issues'][k]=str(exc) if isinstance(exc,MarketError) else '가격 자료 확인 필요'
                with watch.scope(symbol=k,name=row['name']):
                    watch.emit('price','시세 검증','오래되거나 불완전한 가격으로 주문을 처리하지 않습니다.',s['issues'][k],state='wait')
                if k in s['stocks']:
                    s['stocks'][k].update(auto=dict(status='waiting'),research={})
        pending=s['pending']
        if pending and pending['symbol'] not in s['issues']:
            paper.execute(s,data)
            if not s['pending']:
                log(s,now,pending['symbol']+' · '+s['note'])
        self.progress='후보 '+str(len(ready))+'곳의 공시와 투자 원칙 검토'
        with ThreadPoolExecutor(max_workers=2,thread_name_prefix='week-public') as pool:
            for i,_ in enumerate(pool.map(watch.worker(lambda x:self.assess_one(s,x)),ready)):
                self.progress=f'공시와 투자 원칙 검토 {i+1}/{len(ready)}'
        if not self.active(s):
            return
        # A cold app starts the shared economic series on demand. Give that read time to
        # finish without holding the book lock, and never treat a cached regime as live.
        for _ in range(31):
            with self.app.lock:
                macro=self.app.insights.economy()
            if macro.get('live') or not macro.get('loading') or not self.active(s):
                break
            self.progress='연준·FRED 거시 지표 갱신 대기'
            time.sleep(1)
        s['macro']={k:macro.get(k) for k in ('live','regime','exposure','risk','missing','checked')}
        watch.economy(macro)
        # A rollover while collecting data cannot turn yesterday's observations into today's vote.
        now=toss.now()
        check(toss.trading_day(now)==day,'기준일이 바뀌어 자료를 다시 확인합니다.')
        league.assess(s,changed or not s['curve'])
        # Missing price for a holding blocks new risk. Other failed candidates remain isolated.
        gap=any(k in s['issues'] for f in s['flies'] for k in f['positions'])
        paper.plan(s,dict(macro,live=False) if gap else macro,now)
        if not pending and s['pending']:
            log(s,now,s['pending']['symbol']+' · 다음 종가에 가상 주문 검토')
        if gap:
            reason='보유 종목 자료 확인 대기 · 마지막 확인 가격으로 표시합니다.'
        elif s['pending']:
            reason='가상 주문이 다음 거래일 종가를 기다립니다.'
        elif not ready:
            reason='최근 시세를 확인할 수 없어 거래를 보류했습니다.'
        elif not macro.get('live'):
            reason='최신 거시 지표 확인 전까지 추가 주문을 보류합니다.'
        elif not macro.get('exposure'):
            reason='거시 위험 기준에 따라 신규 매수를 보류합니다.'
        else:
            reason='매매 조건을 모두 충족한 종목이 없습니다.' if not s['orders'] else '최신 종가로 평가와 매매 검토를 마쳤습니다.'
        s.update(note=reason,tick=stamp(now),checks=s['checks']+1)
        daily(s,now)
        self.audit(s)
        json.dumps(s,allow_nan=False)

    def refresh(self):
        with self.app.lock:
            s=self.current()
            if not s or s['paused'] or self.work:
                return
            self.work=s['id']
            self.progress='시장 자료 확인'
            prior_order=s['pending']
            prior_count=len(s['orders'])
            self.journal.begin(s['opened'])
        success=False
        problem='자료를 검증하지 못해 다음 조회를 기다립니다.'
        try:
            with TURN,watch.scope(self.journal):
                self.evaluate(s)
            success=True
        except Exception as exc:
            problem=str(exc) if isinstance(exc,(MarketError,scan.Unavailable)) else '이번 조회를 마치지 못해 다시 시도합니다.'
            print('7일 모의투자 조회 보류',type(exc).__name__,flush=True)
        finally:
            with self.app.lock:
                self.work=None
                self.progress=''
                current=self.current()
                if current and current['id']==s['id'] and not current['paused']:
                    if not success:
                        s=current
                        s['note']=problem
                    s['attempt']=stamp(toss.now())
                    self.next=time.monotonic()+(1800 if success and s['macro'].get('live') else 300)
                    self.save(s)
                    with watch.scope(self.journal):
                        if success:
                            watch.decisions(s,describe(s))
                            if prior_order and s['pending'] is not prior_order:
                                watch.settlement(s,prior_order,prior_count)
                        watch.emit('cycle','평가 완료' if success else '다음 조회 대기',
                                   '7일 모의 장부에 저장한 결과입니다.',s['note'],state='ok' if success else 'wait')
                else:
                    with watch.scope(self.journal):
                        watch.emit('cycle','평가 중단','종료 또는 상태 변경으로 이번 평가를 폐기했습니다.',state='wait')
            self.journal.flush()

    def pump(self):
        while not self.app.closed:
            try:
                with self.app.lock:
                    s=self.current()
                    active=s and not s['paused']
                if active and time.monotonic()>=self.next:
                    self.refresh()
            except Exception as exc:
                print('7일 장부 확인 대기',type(exc).__name__,flush=True)
            self.wake.wait(30)
            self.wake.clear()
