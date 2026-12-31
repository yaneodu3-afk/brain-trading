"""Local search index and independent, asynchronous RSS and macro jobs."""
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timedelta
from . import macro, news, rules, toss, trader, outlook, reader, korean, watch
from .sources import Client,Unavailable

COMMON=[
 ('LLY','US','일라이 릴리','Eli Lilly'),
 ('NVDA','US','엔비디아','NVIDIA'),('AAPL','US','애플','Apple'),('005930','KR','삼성전자','Samsung'),
 ('000660','KR','SK하이닉스','SK Hynix'),('MSFT','US','마이크로소프트','Microsoft'),('TSLA','US','테슬라','Tesla'),
 ('META','US','메타','Meta'),('AMZN','US','아마존','Amazon'),('GOOGL','US','알파벳','Google 구글'),
 ('AMD','US','AMD','어드밴스드마이크로디바이시스'),('AVGO','US','브로드컴','Broadcom'),('PLTR','US','팔란티어','Palantir'),
 ('035420','KR','NAVER','네이버'),('005380','KR','현대차','현대자동차'),('035720','KR','카카오','Kakao'),
 ('NFLX','US','넷플릭스','Netflix'),('TSM','US','TSMC','대만반도체'),('MU','US','마이크론','Micron')]
NOTES=['3d5f63d45428807a8834f838a9755c95','c42f63d45428825a84bc010d4d2711a8','887f63d4542883c09c3b01b026ebae8a']


def norm(value):
    return re.sub(r'\s','',str(value)).casefold()


def lookup(q,entries):
    needle=norm(q)
    matches={}
    for key,market,name,alias in entries:
        if not rules.symbol_ok(market,key):
            continue
        names=[norm(v) for v in (key,name,alias) if v]
        rank=min((0 if needle==x else 1 if x.startswith(needle) else 2 for x in names if needle in x),default=9)
        if rank<9 and (key not in matches or rank<matches[key][0]):
            matches[key]=(rank,dict(symbol=key,market=market,name=name))
    return [x[1] for x in sorted(matches.values(),key=lambda x:x[0])[:10]]


class Insights:
    def __init__(self,service):
        self.s=service
        self.cache=service.research_cache
        self.index=[]
        self.next_index=0
        self.tasks=set()
        self.pool=ThreadPoolExecutor(max_workers=3,thread_name_prefix='read')
        self.data={}
        self.next_macro=0
        self.pages={}
        self.page_lock=threading.Lock()
        self.file=self.cache.parent/'economy.json'
        if self.file.exists():
            try:
                self.data=json.loads(self.file.read_text())
                self.data['live']=False
            except (OSError,ValueError):
                self.data={}

    def start(self,name,fn,*args):
        if name in self.tasks:
            return
        self.tasks.add(name)
        def run():
            try:
                fn(*args)
            except Exception as exc:
                print('자료 작업 오류',type(exc).__name__,flush=True)
            finally:
                with self.s.lock:
                    self.tasks.discard(name)
        self.pool.submit(watch.worker(run) if name=='macro' else run)

    def build(self):
        c=Client(self.cache,{})
        entries=[]
        for market,file,field,name in [('KR','metadata/corpList','종목코드','회사명'),
                                       ('US','edgar/tickers/tickers','ticker','title')]:
            rows=c.optional(name,c.table,file) or []
            entries.extend((r[field],market,r[name],'') for r in rows if r.get(field) and r.get(name))
        with self.s.lock:
            if entries:
                self.index=entries
            self.next_index=time.time()+(21600 if not c.errors else 120)

    def search(self,query):
        if time.time()>self.next_index:
            self.start('index',self.build)
        q=query.strip()[:70]
        return dict(matches=lookup(q,COMMON+self.index),loading='index' in self.tasks)

    def load_macro(self):
        result=macro.fetch(Client(self.cache,{}),toss.now().date())
        with self.s.lock:
            now=toss.now()
            self.next_macro=time.time()+(3600 if not result['missing'] else 300)
            if result['missing'] and self.data.get('series') and not self.data.get('missing'):
                self.data.update(live=False,errors=result['errors'],failed=result['missing'])
                return
            self.data=dict(result,checked=now.isoformat(timespec='seconds'),live=not result['missing'])
            dest=self.file.with_suffix('.tmp')
            dest.write_text(json.dumps(self.data,allow_nan=False,ensure_ascii=False))
            dest.replace(self.file)

    def economy(self):
        now=toss.now()
        if time.time()>=self.next_macro:
            self.start('macro',self.load_macro)
        d=dict(self.data,loading='macro' in self.tasks,links=NOTES)
        if d.get('live') and now-datetime.fromisoformat(d['checked'])>timedelta(minutes=75):
            d['live']=False
        return d

    def load_feed(self,stock):
        result=news.collect(self.cache,stock,toss.now())
        result['basis']=self.feed_basis(stock)
        with self.s.lock:
            s=self.s.read('toss')
            current=s['stocks'].get(stock['symbol'])
            if not current or stock.get('tracking')!=current.get('tracking'):
                return
            current['feed']=result
            self.s.save(s)

    @staticmethod
    def feed_basis(stock):
        reports=stock.get('dossier',{}).get('sources') or []
        return [stock['name'],reports[0].get('date') if reports else None]

    def request_feed(self,stock,force=False):
        key=stock['symbol']
        feed=stock.get('feed',{})
        try:
            age=(toss.now()-datetime.fromisoformat(feed['checked'])).total_seconds()
        except (ValueError,KeyError):
            age=1e9
        if age>=(60 if force else 900) or self.feed_basis(stock)!=feed.get('basis') or feed.get('revision')!=2:
            # Only these public identifiers are sent to external sources.
            self.start('news:'+key,self.load_feed,dict(symbol=key,name=stock['name'],tracking=stock.get('tracking'),
                       dossier=dict(sources=stock.get('dossier',{}).get('sources',[]))))
        return dict(feed,loading='news:'+key in self.tasks)

    def reader(self,action,p):
        # The only input is an ID issued by the server. Do not fetch a user-provided URL.
        with self.s.lock:
            stock=self.s.read('toss')['stocks'][p['symbol']]
            articles={x['id']:x for x in stock.get('feed',{}).get('items',[])}
        if action=='headlines':
            ids=p['ids']
            if not isinstance(ids,list) or len(ids)>12:
                raise ValueError('기사 목록을 확인하세요.')
            ids=list(dict.fromkeys(k for k in ids if k in articles))
            return dict(zip(ids,korean.translate(self.s.meter,[articles[k]['title'] for k in ids])))
        item=articles.get(p['id'])
        if not item:
            raise ValueError('뉴스 목록이 변경됐습니다. 기사를 다시 선택하세요.')
        content=item['text']
        kind=item.get('kind','공개 요약' if content else '제목')
        url=item.get('page','')
        if url:
            with self.page_lock:
                cached=self.pages.get(url)
            if not cached or time.time()>cached[0]:
                try:
                    article=reader.read_page(Client(self.cache,{}),url)
                    cached=(time.time()+3600,article,True)
                except (Unavailable,ValueError):
                    cached=(time.time()+180,content,False)
                with self.page_lock:
                    if len(self.pages)>=40:
                        self.pages.pop(next(iter(self.pages)))
                    self.pages[url]=cached
            content=cached[1]
            if not cached[2]:
                kind='피드 내용 · 기업 페이지 연결 대기' if content else '본문 연결 대기'
        parts=korean.split(content)
        offset=p.get('offset',0)
        if type(offset)!=int or offset<0 or offset>len(parts):
            raise ValueError('본문 위치를 확인하세요.')
        current=parts[offset:offset+10]
        lines=[item['title']]+current
        try:
            translated=korean.translate_page(self.s.meter,lines)
            note=''
        except (Unavailable,RuntimeError,ValueError,OSError):
            note='로컬 번역을 사용할 수 없습니다. 원문을 표시합니다.'
            translated=[dict(original=x,korean=x,translated=False,check=False) for x in lines]
        return dict(id=item['id'],kind=kind,title=translated[0],parts=translated[1:],note=note,
                    offset=offset,total=len(parts),model=korean.VERSION)

    def detail(self,s,key,force=False):
        stock=s['stocks'][key]
        feed=self.request_feed(stock,force)
        feed['items']=[{k:v for k,v in row.items() if k!='page'} | {'text':row['text'][:500]} for row in feed.get('items',[])]
        view={k:v for k,v in stock.items() if k not in ('feed','forecasts','tracking','features','auto')}
        if stock.get('auto'):
            view['auto']={k:v for k,v in stock['auto'].items() if k!='id'}
        view.update(outlook=outlook.fair(stock),position=trader.position(stock,toss.now()),
            held=sum(f['positions'].get(key,0) for f in s['flies']),
            short=trader.short_term(stock['bars']),feed=feed,sessionAuto=self.s.session_view())
        return view

    def dashboard(self,s):
        econ=self.economy()
        now=toss.now()
        for x in s['stocks'].values():
            if any(x['symbol'] in f['positions'] for f in s['flies']) or x['analysis']['buy']:
                self.request_feed(x)
        return dict(economy=econ,ranked=trader.rank(s,econ,now),session=self.s.session_view(),
                    enabled=self.s.broker.enabled,connected=self.s.connected,paused=s['paused'],
                    limit=self.s.broker.limit,remaining=self.s.link.remaining(s),error=self.s.last_error,mask=self.s.mask,
                    eligible=sorted(k for k,x in s['stocks'].items() if x.get('auto')),
                    orders=[o for o in s['orders'] if o.get('automatic')][:20])

