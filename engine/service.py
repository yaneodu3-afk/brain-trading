"""A single writer, isolated books, and durable order intents. No credential is serialized."""
from __future__ import annotations
import hashlib
import math
import copy
import json
import secrets
import sqlite3
import threading
import time
from decimal import Decimal
from pathlib import Path

from .connection import LocalConnection, ConnectionIssue
from .investment import Investment
from .market_paper import MarketPaper
from .weekly import Weekly
from .account import Account
from .ai import Ai
from .arena import Arena
from .cash import Cash
from .sec import Contact
from .observation import Observation
from .personal_bot import Studio
from . import personal_live
from . import demo, league, rules, toss, sources, research, outlook, trader, insights, usage

FINAL={'FILLED','REJECTED','CANCELED'}
ROOT=Path(__file__).resolve().parents[1]


def find_fly(s,ident):
    f=next((x for x in s['flies'] if x['id']==ident),None)
    if not f:
        raise ValueError('개체를 확인하세요.')
    return f


def verify_research(data,market):
    if not isinstance(data,dict) or not isinstance(data.get('notes',{}),dict):
        raise ValueError('근거 형식을 확인하세요.')
    allowed={'notes','asof','review','basis'}|{f[1] for f in rules.FIELDS[market]}
    res={}
    for key,val in data.items():
        if key not in allowed or key=='notes':
            continue
        if isinstance(val,list):
            val=','.join(map(str,val))
        if not isinstance(val,(str,int,float)) or len(str(val))>6000:
            raise ValueError('값의 형식·길이를 확인하세요.')
        res[key]=str(val).strip()
    res['notes']={}
    for n in range(1,len(rules.STEPS[market])+1):
        entry=data.get('notes',{}).get(str(n),{})
        if not isinstance(entry,dict):
            raise ValueError('근거 형식을 확인하세요.')
        res['notes'][str(n)]={key:str(entry.get(key,'')).strip()[:6000] for key in ('text','url')}
    return res


def reconcile(s,order,detail):
    """Convert broker cumulative totals to increments. Unexpected responses stay unresolved."""
    qty=toss.decimal(detail['quantity'])
    if (detail['orderId']!=order['brokerId'] or detail['symbol']!=order['symbol'] or detail['side']!=order['side']
        or detail['currency']!=rules.CURRENCY[order['market']] or qty!=order['qty']
        or detail['orderType']!='LIMIT' or toss.decimal(detail['price'])!=Decimal(order['price'])):
        raise ValueError('증권사 원주문과 일치하지 않습니다.')
    execution=detail['execution']
    filled=toss.decimal(execution['filledQuantity'])
    if (filled<order['filled'] or filled>qty or filled!=int(filled)
        or (detail['status']=='FILLED' and filled!=qty) or detail['status']=='REPLACED'):
        raise ValueError('수량 또는 외부 정정 내역을 직접 대조하세요.')
    amount=toss.decimal(execution.get('filledAmount') or 0)
    fee=toss.decimal(execution.get('commission') or 0)+toss.decimal(execution.get('tax') or 0)
    delta=amount-Decimal(order['amount'])
    cost=fee-Decimal(order['cost'])
    change=int(filled)-order['filled']
    if delta<0 or (change and delta<=0) or (delta and not change):
        raise ValueError('체결 대금 확인 필요')
    if change or cost:
        f=find_fly(s,order['flyId'])
        when=execution.get('filledAt') or toss.now().isoformat()
        if change and order['side']=='BUY':
            order.setdefault('firstFill',when)
        league.fill(s,f,order['symbol'],order['side'],change,float(delta),float(cost),order['fx'],when)
        league.mark(s,f)
    order.update(filled=int(filled),amount=str(amount),cost=str(fee),status=detail['status'],
                 feePending=bool(filled and (execution.get('commission') is None or execution.get('tax') is None)))


class Service:
    def __init__(self,folder=None,broker=None,keys=ROOT/'.env'):
        base=Path(folder or ROOT/'state')
        base.mkdir(exist_ok=True,mode=0o700,parents=True)
        self.closed=False
        self.keys=keys   # None for a member who did not write this Mac's key file
        self.broker=broker or toss.Toss(toss.environment(keys) if keys else {})
        self.local_settings=broker is None
        self.lock=threading.RLock()
        self.research_cache=base/'public'
        self.wake=threading.Event()
        self.halt=threading.Event()
        self.auto=None
        self.meter=usage.Meter(base)
        if broker is None:
            usage.install(self.meter,replace=False)
        self.insights=insights.Insights(self)
        self.db=sqlite3.connect(base/'engine.sqlite3',check_same_thread=False)
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.execute('CREATE TABLE IF NOT EXISTS books(mode TEXT PRIMARY KEY, payload TEXT NOT NULL)')
        self.link=LocalConnection(self)
        self.investment=Investment(self)
        self.paper=MarketPaper(self,self.providers if self.local_settings else None)
        self.week=Weekly(self)
        self.account=Account(self)
        self.observation=Observation(self)
        self.personal=Studio(self)
        self.ai=Ai(self.research_cache.parent)
        self.arena=Arena(self)
        self.cash=Cash(self)
        self.preview={}
        self.connected=False
        self.last_error=''
        self.assets=None
        self.mask=''
        if not self.read('demo'):
            self.save(demo.create())
        if not self.read('toss'):
            s=league.new_league(toss.trading_day(),self.broker.capital,'toss')
            s.update(orders=[],accountHash='',paused=True)
            self.save(s)
        # Loaded assessments and candidate lists can predate a rules update.
        revision=hashlib.sha256(Path(rules.__file__).read_bytes()).hexdigest()
        for mode in ('demo','toss'):
            book=self.read(mode)
            changed=book.get('revision')!=revision
            resumed=False
            for stock in book['stocks'].values():
                extended=stock.get('dossier',{}).get('outlook') or {}
                if (mode=='toss' and stock['market']=='US' and stock.get('auto',{}).get('status')=='done'
                    and extended.get('rows') and extended.get('displayRevision')!=2):
                    self.enqueue(stock)
                    resumed=True
                if stock.get('auto',{}).get('status')=='running':
                    self.enqueue(stock)
                    resumed=True
                if changed:
                    league.analyze(stock,book['day'])
            if changed:
                book['revision']=revision
                for fly in league.alive(book):
                    league.plan(book,fly)
            if changed or resumed:
                self.save(book)

    def providers(self):
        return sources.settings(self.keys) if self.keys else dict(DART_API_KEY='',FMP_API_KEY='')

    def start(self):
        for job in (self.pump,self.research_pump,self.investment.pump,self.paper.pump,self.week.pump,self.account.pump,self.arena.pump,self.arena.office.pump,self.cash.pump,
                    self.observation.lab.pump,self.observation.academy.pump,self.personal.pump):
            threading.Thread(target=job,daemon=True).start()
        return self

    def close(self):
        """Stop every loop and forget the broker session. A check still in flight cannot save after this."""
        with self.lock:
            self.closed=True
            self.auto=None
            self.halt.set()
            for stop in self.investment.halt.values():
                stop.set()
            self.link._forget()
            self.link.session=None
            self.broker=toss.Toss({})
            self.connected=False
            self.db.close()
            self.arena.halt.set()
            self.arena.office.close()
            self.cash.close()
            for part in (self,self.paper,self.week,self.account,self.personal,self.arena):
                part.wake.set()
        usage.remove(self.meter)
        self.insights.pool.shutdown(wait=False,cancel_futures=True)

    def sec_contact(self,p):
        """The member's own choice of what SEC sees. Shown back only to that member."""
        contact=Contact(self.research_cache.parent)
        if p.get('action')=='set' and set(p)=={'action','mail'}:
            contact.set(p['mail'])
        elif p!={'action':'status'}:
            raise ValueError('입력을 확인하세요.')
        return dict(mail=contact.get())

    def summary(self):
        """What is stored for this person, in counts only."""
        with self.lock:
            account,week,live=self.read('account_paper'),self.read('week_paper'),self.read('toss')
            return dict(account=dict(name=account['name'],put=account['put'],opened=account['opened']) if account else None,
                        week=dict(opened=week['opened'],ends=week['ends'],finished=week['finished']) if week else None,
                        stocks=len(live['stocks']),orders=len(live['orders']),brains=len(self.personal.data['brains']),
                        connected=self.connected)

    def export(self):
        """Everything this person made, without the sample book, keys or the hashed account number."""
        with self.lock:
            books={mode:json.loads(data) for mode,data in self.db.execute("SELECT mode,payload FROM books WHERE mode!='demo'")}
            brains=copy.deepcopy(self.personal.data['brains'])
        for book in books.values():
            book.pop('accountHash',None)
        return dict(books=books,brains=brains)

    def save(self,s):
        data=json.dumps(s,ensure_ascii=False,allow_nan=False,separators=(',',':'))
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO books VALUES (?,?)',(s['mode'],data))

    def read(self,mode):
        row=self.db.execute('SELECT payload FROM books WHERE mode=?',(mode,)).fetchone()
        return json.loads(row[0]) if row else None

    def view(self,mode):
        with self.lock:
            s=self.read(mode)
            for f in s['flies']:
                f.update(month=league.roi(f,'monthBase'),quarter=league.roi(f,'quarterBase'),
                         total=league.roi(f,'base'),strategy=league.strategy(f))
                f.pop('plastic')
                f.pop('tags')
            for stock in s['stocks'].values():
                stock.pop('features',None)
                stock.pop('feed',None)
                stock.pop('tracking',None)
                stock.pop('forecasts',None)
                if 'auto' in stock:
                    stock['auto'].pop('id',None)
            s.pop('accountHash',None)
            s.pop('origin',None)
            s.pop('reviews',None)
            s['trades']=s['trades'][:500]
            s['broker']=dict(configured=self.broker.configured,enabled=self.broker.enabled,
                connected=self.connected,limit=self.broker.limit,mask=self.mask,error=self.last_error,
                temporary=bool(self.link.session),remaining=self.link.remaining(s) if mode=='toss' else None)
            s['sessionAuto']=self.session_view()
            if mode=='toss':
                s['assets']=self.assets
                keys=self.providers()
                s['providers']=dict(dart=bool(keys['DART_API_KEY']),fmp=bool(keys['FMP_API_KEY']))
            return s

    def enqueue(self,stock):
        stock['auto']=dict(status='queued',id=secrets.token_hex(12))
        self.wake.set()

    def next_job(self):
        now=toss.now()
        day=toss.trading_day(now)
        with self.lock:
            s=self.read('toss')
            for stock in s['stocks'].values():
                auto=stock.get('auto')
                if not auto:
                    continue
                if auto['status']!='queued' and (auto.get('day')==day and auto.get('next',0)>now.timestamp()):
                    continue
                self.enqueue(stock)
                stock['auto'].update(status='running',day=day,next=now.timestamp()+1800)
                self.save(s)
                return copy.deepcopy(stock),day,self.connected and s['day']==day

    def run_research(self,collector=research.collect):
        job=self.next_job()
        if not job:
            return False
        snapshot,day,connected=job
        client=sources.Client(self.research_cache,self.providers())
        result=None
        try:
            data=collector(client,snapshot,day,connected)
            data['research']=verify_research(data['research'],snapshot['market'])
            json.dumps(data,allow_nan=False)
            result=data
        except sources.Unavailable as exc:
            problem=str(exc)
        except Exception as exc:
            problem='자료 형식 또는 연결 확인 필요 ('+type(exc).__name__+')'
        # While fetching data, the user can edit, remove, re-add or connect a stock.
        # Only the current job identifier may publish, and never overwrite a live quote.
        with self.lock:
            s=self.read('toss')
            stock=s['stocks'].get(snapshot['symbol'])
            if not stock or stock.get('auto',{}).get('id')!=snapshot['auto']['id']:
                return True
            if day!=toss.trading_day() or connected!=(self.connected and s['day']==day):
                self.enqueue(stock)
                self.save(s)
                return True
            if not s['curve'] and not s['orders']:
                s['day']=day
            now=toss.now()
            delay=6*3600 if result else 1800
            auto=stock['auto']
            auto.update(status='done' if result else 'error',checked=now.isoformat(timespec='seconds'),
                        next=now.timestamp()+delay)
            if result:
                if connected:
                    result.pop('price',None)
                    result.pop('bars',None)
                stock.update(result)
                outlook.preserve_forecasts(stock)
            else:
                auto['message']=problem
                stock['research']={}
                stock.pop('dossier',None)
            league.analyze(stock,day)
            for f in league.alive(s):
                league.plan(s,f)
            self.preview.clear()
            self.save(s)
        return True

    def research_pump(self):
        while not self.closed:
            try:
                if self.run_research():
                    continue
            except Exception as exc:
                print('자동 분석 작업 오류',type(exc).__name__,flush=True)
            self.wake.wait(30)
            self.wake.clear()

    @staticmethod
    def check_identity(s,broker):
        identity=hashlib.sha256((broker.account_no+'-'+str(broker.account)).encode()).hexdigest()
        if s['accountHash'] and identity!=s['accountHash']:
            raise ConnectionIssue('기존 장부에 연결한 계좌와 다릅니다. 별도 데이터 폴더를 사용하세요.')
        s['accountHash']=identity

    def bind(self,s):
        name=self.broker.identify()
        self.check_identity(s,self.broker)
        if self.broker.capital!=s['capital']:
            if s['orders']:
                raise ValueError('주문이 있는 장부의 기준 자본은 변경할 수 없습니다.')
            s.update(league.new_league(toss.trading_day(),self.broker.capital,'toss') | {
                'stocks':s['stocks'],'paused':True})
        self.mask=name

    def reload_keys(self,s):
        if self.link.session:
            raise ValueError('현재 계좌 연결을 해제한 후 저장된 설정을 불러오세요.')
        self.link._forget()
        self.auto=None
        if not self.local_settings:
            return
        config=toss.Toss(toss.environment(self.keys) if self.keys else {})
        if not config.configured:
            raise ValueError('로컬 설정 파일에 토스증권 키가 없습니다.')
        self.connected=False
        self.preview.clear()
        self.mask=''
        self.assets=None
        self.broker=config
        s['paused']=True
        self.save(s)

    def refresh(self,s,force=False):
        self.bind(s)
        b=self.broker
        today=toss.trading_day()
        # Reconcile before rolling the calendar so yesterday's trades keep their attribution.
        changed=False
        for item in s['orders']:
            if item['status'] in ('SUBMITTING','UNKNOWN'):
                continue
            if item['status'] not in FINAL or item.get('feePending'):
                totals=(item['amount'],item['cost'])
                reconcile(s,item,b.detail(item['brokerId']))
                changed|=totals!=(item['amount'],item['cost'])
        if changed and s['curve']:
            league.record_curve(s)
        self.save(s)
        symbols={k:x['market'] for k,x in s['stocks'].items()}
        market={k:{} for k in symbols}
        for k,m in symbols.items():
            if force or today!=s['day'] or not s['stocks'][k]['bars']:
                market[k]=b.fetch_stock(k,m)
        quotes=b.prices(symbols)
        fx=b.fx() if 'US' in symbols.values() else 1.
        assets=b.assets()
        if not s['curve']:
            s['day']=today
            s['start']=today
            for f in s['flies']:
                f['born']=today
        new=today!=s['day']
        if new and any(o['status'] in ('SUBMITTING','UNKNOWN') for o in s['orders']):
            raise ValueError('미확인 주문을 먼저 대조하세요. 기간 마감을 보류했습니다.')
        league.begin(s,today)
        s['fx']=fx
        for k,stock in s['stocks'].items():
            stock.update(market[k])
            stock.update(price=float(quotes[k]['lastPrice']),stamp=quotes[k].get('timestamp'))
            if stock.get('auto') and (not self.connected or new):
                self.enqueue(stock)
        if symbols:
            league.assess(s,new)
        s['tick']=toss.now().isoformat(timespec='seconds')
        self.assets=assets
        self.connected=True
        self.last_error=''
        self.save(s)

    def pump(self):
        while not self.closed:
            time.sleep(60)
            if not self.connected:
                continue
            with self.lock:
                if not self.connected:
                    continue
                try:
                    s=self.read('toss')
                    self.refresh(s,force=toss.now().minute%30==0)
                    if self.auto:
                        self.auto_tick(s)
                except Exception as exc:
                    self.auto=None
                    self.last_error=str(exc) if isinstance(exc,ValueError) else '계좌 동기화 오류'

    def session_view(self):
        funded=next((k for k,v in self.investment.running.items() if v),None)
        if not self.auto:
            return dict(active=False,funded=funded)
        own=self.auto.get('brain')
        return dict(active=True,funded=funded,brain=own['name'] if own else '',
                    **{k:v for k,v in self.auto.items() if k not in ('id','brain')})

    def activate(self,s,p):
        if self.investment.running['partner']:
            raise ValueError('1만 원 실투자를 먼저 중지하세요.')
        if self.cash.armed:
            raise ValueError('시험장의 실전 매매가 켜져 있습니다. 먼저 멈추세요.')
        if self.auto or not self.connected or not self.broker.enabled or s['paused'] or self.last_error:
            raise ValueError('계좌 연결, 실주문 권한과 주문 잠금 상태를 확인하세요.')
        if p.get('confirm')!='자동매매 시작':
            raise ValueError('자동매매 시작 문구를 확인하세요.')
        budget=toss.decimal(p['budget'])
        if budget!=int(budget) or not 0<budget<=10**12:
            raise ValueError('원 단위 매수 예산을 입력하세요.')
        remaining=self.link.remaining(s)
        if remaining is not None and budget>remaining:
            raise ValueError('자동매매 예산이 이 연결의 남은 매수 한도를 초과합니다.')
        if any(x['status'] not in FINAL for x in s['orders']):
            raise ValueError('미결 주문을 먼저 확인하세요.')
        names=sorted(k for k,x in s['stocks'].items() if x.get('auto'))
        if not names or names!=sorted(p.get('symbols',[])):
            raise ValueError('자동 분석 대상이 바뀌었습니다. 목록을 다시 확인하세요.')
        if not self.insights.economy().get('live'):
            raise ValueError('최신 거시 지표를 수집한 뒤 다시 시작하세요.')
        ident=p.get('brain') or ''
        if not isinstance(ident,str):
            raise ValueError('사용할 두뇌를 다시 고르세요.')
        own=self.personal.snapshot(ident) if ident else None
        self.preview.clear()
        self.halt.clear()
        self.auto=dict(brain=own,id=secrets.token_hex(16),budget=int(budget),used=0,started=toss.now().isoformat(timespec='seconds'),
                       symbols=names,message='다음 계좌 동기화 때 매매 조건을 점검합니다.')

    def auto_tick(self,s):
        """Only reached after a successful broker refresh, never from a quote or UI read."""
        auto=self.auto
        if not auto:
            return
        if (self.halt.is_set() or s['mode']!='toss' or not self.connected or not self.broker.enabled or s['paused'] or self.last_error
            or any(o['status'] in ('SUBMITTING','UNKNOWN') for o in s['orders'])):
            self.auto=None
            return
        board=self.insights.dashboard(s)
        macro=board['economy']
        if not macro.get('live'):
            auto['message']='거시 지표 갱신 대기'
            return
        auto['message']='조건을 충족하고 예산 안에서 주문 가능한 종목이 없습니다.'
        closed=set()
        ranked=board['ranked']
        if auto.get('brain'):
            ranked=personal_live.rows(auto['brain'],s,ranked,auto)
            held=next((r for r in ranked if r['reason'].startswith('내 기준')),None)
            auto['message']='내 두뇌 ‘'+auto['brain']['name']+'’ · '+(held['name']+' · '+held['reason'][7:] if held else '조건을 충족하는 종목을 기다립니다.')
        for row in ranked:
            if self.halt.is_set():
                return
            market=s['stocks'][row['symbol']]['market']
            if market in closed:
                continue
            remaining=self.link.remaining(s)
            limit=self.broker.limit if remaining is None else min(remaining,self.broker.limit)
            p=row.get('order') or trader.proposal(s,row,auto,macro,limit)
            if not p:
                continue
            if p['side']=='BUY' and auto.get('brain'):
                p['qty']=min(p['qty'],row.get('maxQty',0))
                if p['qty']<1:
                    continue
            try:
                order=self.prepare(s,p)
            except toss.ClosedMarket as exc:
                closed.add(market)
                auto['message']=str(exc)
                continue
            except ValueError as exc:
                auto['message']=str(exc)[:130]
                return
            cost=0
            if order['side']=='BUY':
                cost=math.ceil(Decimal(order['price'])*order['qty']*Decimal(str(order['fx'])))
                held=sum(f['positions'].get(order['symbol'],0) for f in s['flies'])
                exposure=math.ceil(Decimal(order['price'])*(held+order['qty'])*Decimal(str(order['fx'])))
                if auto['used']+cost>math.floor(auto['budget']*macro['exposure']) or exposure*5>auto['budget']:
                    auto['message']='최종 환율에서 예산 또는 비중 한도를 넘습니다.'
                    return
            if self.auto is not auto or self.halt.is_set() or s['paused']:
                return
            order.update(automatic=True,sessionId=auto['id'],period=row['period'],decision=row['action'],
                         explanation=row['reason'],budgetKRW=cost)
            auto['used']+=cost
            auto['message']=order['symbol']+' · '+row['action']+' 주문 접수 요청'
            self.commit_order(s,order,secrets.token_hex(16))
            return

    def prepare(self,s,p):
        if s['mode']!='toss' or not self.connected or not self.broker.enabled or s['paused'] or self.last_error:
            raise ValueError('실주문 설정과 연결·정지 상태를 확인하세요.')
        if s['day']!=toss.trading_day():
            raise ValueError('계좌를 새로고침하세요.')
        if (toss.now()-toss.datetime.fromisoformat(s['tick'])).total_seconds()>150:
            raise ValueError('계좌 정보가 오래됐습니다. 새로고침하세요.')
        f=find_fly(s,p['flyId'])
        key,side=p['symbol'],p['side']
        stock=s['stocks'][key]
        m=stock['market']
        if side not in ('BUY','SELL') or not rules.symbol_ok(m,key):
            raise ValueError('종목·방향 오류')
        qty=toss.decimal(p['qty'])
        price=toss.decimal(p['price'])
        if qty!=int(qty) or qty<=0 or price<=0 or qty>10**8:
            raise ValueError('양의 정수 수량과 지정가를 입력하세요.')
        unit=Decimal(1) if m=='KR' else Decimal('.01' if price>=1 else '.0001')
        if price%unit:
            raise ValueError('지정가 소수 자릿수를 확인하세요.')
        pending=[o for o in s['orders'] if o['status'] not in FINAL]
        if any(o['symbol']==key or o['status'] in ('UNKNOWN','SUBMITTING') for o in pending):
            raise ValueError('미결 주문을 먼저 확인하세요.')
        if side=='BUY':
            if stock.get('auto',{}).get('status') in ('queued','running','error'):
                raise ValueError('종목 자동 분석이 완료된 뒤 검토하세요.')
            if f['dead'] or key not in [r['symbol'] for r in f['plan']]:
                raise ValueError('활성 개체의 매수 후보만 주문할 수 있습니다.')
            if s['stocks'][key]['research'].get('basis','').startswith('가상'):
                raise ValueError('가상 자료는 사용할 수 없습니다.')
        elif f['positions'].get(key,0)<qty:
            raise ValueError('이 개체의 실제 체결 잔고를 초과합니다.')
        last,fx=self.broker.preflight(stock,side,qty,price)
        if side=='BUY':
            remaining=self.link.remaining(s)
            if remaining is not None and math.ceil(price*qty*Decimal(str(fx)))>remaining:
                raise ValueError('이 연결의 남은 누적 매수 예산을 초과합니다.')
            checked=dict(stock,price=max(last,float(price)))
            league.analyze(checked,s['day'])
            actual=checked['analysis']
            if not actual['buy']:
                raise ValueError('현재 시세 또는 지정가에서 매수 원칙을 충족하지 않습니다.')
            held=f['positions'].get(key,0)
            reserved=sum(o['qty']*float(o['price'])*o['fx'] for o in pending if o['flyId']==f['id'] and o['side']=='BUY')
            max_position=f['nav']*.92/f['slots']*(.5 if actual['action']=='일부 매수' else 1)
            if float(price)*fx*int(qty)>f['cash']-reserved or (held+int(qty))*float(price)*fx>max_position:
                raise ValueError('개체의 남은 배정액 또는 종목별 비중을 초과합니다.')
        # Korean prices are whole won. '1134000.0' is refused by the exchange gateway.
        return dict(symbol=key,market=m,price=str(int(price)) if m=='KR' else format(price,'f'),qty=int(qty),side=side,flyId=f['id'],
                    fly=f['name'],last=last,fx=fx,total=round(float(price*qty)*fx,2),mask=self.mask)

    def submit(self,s,p):
        token=p.get('token','')
        item=self.preview.pop(token,None)
        if not item or time.monotonic()>item['until'] or p.get('confirm')!='실제 주문':
            raise ValueError('주문 확인 시간이 지났거나 확인 문구가 다릅니다.')
        verified=self.prepare(s,item)
        if time.monotonic()>item['until']:
            raise ValueError('재검사 중 유효시간이 지났습니다. 주문을 다시 검토하세요.')
        if abs(verified['fx']/item['fx']-1)>.005:
            raise ValueError('환율이 변했습니다. 주문을 다시 검토하세요.')
        self.commit_order(s,verified,token)

    def commit_order(self,s,verified,token):
        verified.update(id=token,day=toss.now().isoformat(timespec='seconds'),brokerId=None,
                        status='SUBMITTING',filled=0,amount='0',cost='0')
        # Commit before network I/O. A crash leaves a quarantined, never auto-retried intent.
        s['orders'].insert(0,verified)
        self.save(s)
        try:
            verified['brokerId']=self.broker.create(verified)
            verified['status']='PENDING'
        except toss.Rejected:
            verified['status']='REJECTED'
            raise
        except Exception:
            verified['status']='UNKNOWN'
            self.auto=None
            s['paused']=True
            raise ValueError('접수 여부 미확인. 재전송하지 말고 토스에서 대조하세요.') from None
        finally:
            self.save(s)


    def update(self,mode,action,p):
        if mode=='toss' and action in ('headlines','article'):
            return self.insights.reader(action,p)
        if mode=='toss' and action in ('usage','usageSave') and self.local_settings and not usage.counting(self.meter):
            raise ValueError('모델 사용량은 이 Mac 전체를 합한 값이라 처음 가입한 회원의 화면에서만 봅니다.')
        if mode=='toss' and action=='usage':
            return self.meter.report(p.get('month'))
        if mode=='toss' and action=='usageSave':
            return self.meter.update(p)
        # Signal an in-flight preflight before waiting for the broker refresh lock.
        if mode=='toss' and (action=='deactivate' or (action=='reload' and not self.link.session) or (action=='pause' and p.get('paused') is not False)):
            self.halt.set()
        with self.lock:
            s=self.read(mode)
            if action=='advance' and mode=='demo':
                n=p.get('count')
                if n not in (1,5,21,63):
                    raise ValueError('진행할 거래일 수를 확인하세요.')
                demo.advance(s,n)
            elif action=='settings':
                x=rules.number(p['threshold'])
                if not 0<=x<=100:
                    raise ValueError('월간 기준은 0~100%입니다.')
                s['threshold']=x
                if mode=='demo':
                    for k in ('feeKR','feeUS'):
                        y=rules.number(p[k])
                        if not 0<=y<=5:
                            raise ValueError('편도 비용은 0~5%입니다.')
                        s[k]=y
            elif action=='read':
                for item in s['reports']:
                    if item['id']==p.get('id') or p.get('id')=='all':
                        item['read']=True
            elif action=='research':
                key=p['symbol']
                stock=s['stocks'][key]
                data=verify_research(p['research'],stock['market'])
                if mode=='toss' and ('example.invalid' in json.dumps(data) or '[가상]' in str(data)):
                    raise ValueError('가상 분석을 실계좌로 옮길 수 없습니다.')
                stock['research']=data
                stock.pop('auto',None)
                stock.pop('dossier',None)
                league.analyze(stock,s['day'])
                s['reviews'].append(dict(symbol=key,asof=s['day'],data=data))
                for f in league.alive(s):
                    league.plan(s,f)
                self.preview.clear()
            elif mode=='toss':
                if action=='lookup':
                    return self.insights.search(p['query'])
                if action=='detail':
                    return self.insights.detail(s,p['symbol'],p.get('force') is True)
                if action=='overview':
                    board=self.insights.dashboard(s)
                    if self.auto and self.auto.get('brain'):
                        board['ranked']=[{k:v for k,v in r.items() if k not in ('order','maxQty')}
                                         for r in personal_live.rows(self.auto['brain'],s,board['ranked'],self.auto)]
                    return board
                if action=='session':
                    return self.session_view()
                if action=='minutes':
                    stock=s['stocks'][p['symbol']]
                    if not self.connected:
                        raise ValueError('토스증권 시세를 먼저 연결하세요.')
                    rows=self.broker.request('candles',dict(symbol=p['symbol'],interval='1m',count=120,adjusted='true'))
                    candles={}
                    for row in rows['candles']:
                        dt=toss.datetime.fromisoformat(row['timestamp'])
                        if row['currency']==rules.CURRENCY[stock['market']] and dt+toss.timedelta(minutes=1)<=toss.now():
                            candles[dt]=[dt.isoformat()]+[float(toss.decimal(row[k])) for k in ('closePrice','highPrice','lowPrice','volume')]
                    return dict(short=trader.short_term([candles[d] for d in sorted(candles)]))
                if action=='activate':
                    self.activate(s,p)
                elif action=='deactivate':
                    self.auto=None
                    self.preview.clear()
                elif action in ('refresh','reload'):
                    if action=='reload' and self.link.session:
                        raise ValueError('현재 계좌 연결을 먼저 해제하세요.')
                    try:
                        if action=='reload':
                            self.reload_keys(s)
                        self.refresh(s,True)
                    except Exception as exc:
                        self.auto=None
                        self.last_error=str(exc) if isinstance(exc,ValueError) else '계좌 동기화에 실패했습니다.'
                        raise
                elif action=='add':
                    key,m=p['symbol'].strip().upper(),p['market']
                    if not rules.symbol_ok(m,key) or key in s['stocks'] or len(s['stocks'])>=200:
                        raise ValueError('시장, 중복 또는 200개 종목 한도를 확인하세요.')
                    stock=dict(symbol=key,market=m,price=0,bars=[],name=key,research={},features=None,tracking=secrets.token_hex(8))
                    self.enqueue(stock)
                    league.analyze(stock,s['day'])
                    s['stocks'][key]=stock
                    if self.connected:
                        self.refresh(s,True)
                elif action=='collect':
                    if p.get('symbol'):
                        self.enqueue(s['stocks'][p['symbol']])
                    else:
                        for stock in s['stocks'].values():
                            if stock.get('auto'):
                                self.enqueue(stock)
                    self.preview.clear()
                elif action=='remove':
                    key=p['symbol']
                    if any(key in f['positions'] for f in s['flies']) or any(o['symbol']==key and o['status'] not in FINAL for o in s['orders']):
                        raise ValueError('보유 또는 미결 종목은 삭제할 수 없습니다.')
                    s['stocks'].pop(key)
                    if self.auto and key in self.auto['symbols']:
                        self.auto=None
                    s['origin'].pop(key,None)
                    for f in s['flies']:
                        f['plan']=[r for r in f['plan'] if r['symbol']!=key]
                        f['tags'].pop(key,None)
                    self.preview.clear()
                elif action=='pause':
                    if p.get('paused') is False and (not self.connected or not self.broker.enabled or self.last_error):
                        raise ValueError('먼저 실주문 설정과 계좌 연결을 확인하세요.')
                    s['paused']=p.get('paused') is not False
                    if s['paused']:
                        self.auto=None
                    self.preview.clear()
                elif action=='preview':
                    verified=self.prepare(s,p)
                    token=secrets.token_hex(16)
                    self.preview={token:dict(verified,until=time.monotonic()+45)}
                    return dict(preview=verified,token=token)
                elif action=='submit':
                    self.submit(s,p)
                elif action in ('cancel','match'):
                    self.bind(s)
                    order=next((o for o in s['orders'] if o['id']==p['id']),None)
                    if not order or order['status'] in FINAL:
                        raise ValueError('진행 중인 주문이 아닙니다.')
                    if action=='cancel':
                        if not order['brokerId'] or order.get('cancelId') or not self.broker.enabled:
                            raise ValueError('원주문과 취소 요청 상태를 확인하세요.')
                        order['cancelId']=self.broker.cancel(order['brokerId'])
                        order['status']='PENDING_CANCEL'
                    else:
                        if order['brokerId'] or any(o['brokerId']==p['brokerId'] for o in s['orders']):
                            raise ValueError('이미 연결된 주문입니다.')
                        detail=self.broker.detail(p['brokerId'])
                        dt=toss.datetime.fromisoformat
                        if abs((dt(detail['orderedAt'])-dt(order['day'])).total_seconds())>180:
                            raise ValueError('주문 시각이 다릅니다.')
                        order['brokerId']=p['brokerId']
                        reconcile(s,order,detail)
                else:
                    raise ValueError('잘못된 요청입니다.')
            else:
                raise ValueError('모의 모드에서는 증권사에 주문할 수 없습니다.')
            self.save(s)
            return self.view(mode)

