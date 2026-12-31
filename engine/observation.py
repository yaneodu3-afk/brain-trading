"""Read-only projection of the weekly simulation, with optional offline experiments."""
import os
import re
import ssl
import tempfile
import threading
import time
from pathlib import Path
from datetime import datetime
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPSHandler, Request

import certifi

from . import academy, conversation, demo, korean, lab, league, reader, sources, watch, weekly


REFERENCES = {
    'wiring': ('PMC11446842.1', 'Neuronal wiring diagram of an adult brain',
               '초파리 뇌의 연결 지도', 'FlyWire가 뉴런과 시냅스 사이의 실제 연결을 어떻게 복원했는지 확인합니다.'),
    'network': ('PMC11446825.1', 'Network statistics of the whole-brain connectome of Drosophila',
                '초파리 뇌의 연결망 통계', '연결이 특정 세포에 집중되는 현상과 회로의 구조적 특징을 살펴봅니다.'),
}


class Papers:
    """Only two versioned open-access files from PMC. No search or account data leaves the Mac."""
    def __init__(self, folder, journal):
        self.folder = Path(folder)/'papers'
        self.journal = journal
        self.lock = threading.Lock()
        self.states = {}

    def path(self, key):
        return self.folder/(REFERENCES[key][0]+'.pdf')

    def rows(self):
        with self.lock:
            result = []
            for key, (code, title, ko, why) in REFERENCES.items():
                path = self.path(key)
                saved = path.is_file() and not path.is_symlink()
                result.append(dict(key=key, title=title, ko=ko, why=why,
                                   url='https://pmc.ncbi.nlm.nih.gov/articles/'+code.split('.')[0]+'/',
                                   state='saved' if saved else self.states.get(key,'idle'),
                                   size=path.stat().st_size if saved else 0))
            return result

    def request(self, key):
        if not isinstance(key, str) or key not in REFERENCES:
            raise ValueError('등록된 공개 논문만 받을 수 있습니다.')
        with self.lock:
            if self.path(key).exists() or self.states.get(key) == 'loading':
                return
            self.states[key] = 'loading'
            threading.Thread(target=self._fetch, args=(key,), daemon=True).start()

    def _fetch(self, key):
        code, _, title, why = REFERENCES[key]
        self.journal.add('paper', title, why, '사용자 요청 · PDF 수신 중', source='PMC', state='start')
        tmp = None
        state = 'error'
        try:
            self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            url = f'https://pmc-oa-opendata.s3.amazonaws.com/{code}/{code}.pdf'
            op = build_opener(sources.Redirects(), HTTPSHandler(context=ssl.create_default_context(cafile=certifi.where())))
            with op.open(Request(url), timeout=25) as response:
                size = int(response.headers.get('Content-Length', 0))
                if not 1000 < size <= 55_000_000 or response.status != 200:
                    raise ValueError
                with tempfile.NamedTemporaryFile(dir=self.folder, delete=False) as f:
                    tmp = Path(f.name)
                    while chunk := response.read(128*1024):
                        if f.tell() + len(chunk) > size or (not f.tell() and not chunk.startswith(b'%PDF-')):
                            raise ValueError
                        f.write(chunk)
                    if f.tell() != size:
                        raise ValueError
                    f.seek(-1000, 2)
                    if b'%%EOF' not in f.read():
                        raise ValueError
                os.replace(tmp, self.path(key))
                state = 'saved'
        except Exception:
            if tmp:
                tmp.unlink(missing_ok=True)
        finally:
            with self.lock:
                self.states[key] = state
            self.journal.add('paper', title, why, '이 Mac에 저장 완료' if state=='saved' else '파일 확인 실패 · 저장 안 됨',
                             source='PMC', state='ok' if state=='saved' else 'wait')
            self.journal.flush()


def public_link(url):
    try:
        parsed = urlsplit(url)
        if parsed.scheme != 'https' or parsed.query and parsed.netloc!='dart.fss.or.kr':
            return ''
        if parsed.netloc == 'dart.fss.or.kr':
            return url if re.fullmatch(r'rcpNo=\d{14}', parsed.query) else ''
        if parsed.netloc in {'www.sec.gov','huggingface.co','finance.yahoo.com','site.financialmodelingprep.com'}:
            return url
        return url if reader.permitted(url) else ''
    except (TypeError, ValueError):
        return ''


def detail(book, row):
    key = row['symbol']
    x = book['stocks'].get(key, {})
    a = x.get('analysis', {})
    valuation = a.get('valuation') or {}
    steps = []
    for item in a.get('steps', []):
        note = item.get('note') or ''
        empty = not re.search(r'[^\W_]', note)
        steps.append(dict(title=item['title'],why=item['hint'],note='' if empty else note[:950],
                          url=public_link(item.get('source') or ''), warning=empty or bool(item['errors']),
                          missing=' · '.join(item['errors']) if item['errors'] else '실질 근거 없음' if empty else ''))
    feed = x.get('feed') or {}
    stories = [dict(id=r.get('id'),title=r['title'][:330], text=(r.get('text') or '')[:1000], date=r.get('date',''),
                    source=r['source'], kind=r.get('kind','공시'), risk=r.get('risk','')[:70],
                    translate=bool(r.get('id')) and (korean.english(r['title']) or korean.english((r.get('text') or '')[:1000])),
                    url=public_link(r.get('page') or '')) for r in feed.get('items',[])[:150]]
    scores = []
    for f in league.alive(book):
        for pos, p in enumerate(f['plan'],1):
            if p['symbol'] == key:
                scores.append(dict(fly=f['name'], rank=pos, strategy=league.strategy(f), score=p['score'],
                                   neural=round(p['neural'],4), tank=p['tank'], fafb=p['fafb']))
    return dict(row, series=watch.chart_data(x), principles=steps, articles=stories, feedAt=feed.get('checked'),
                coverage=feed.get('coverage'), scores=sorted(scores,key=lambda p:-p['score']),
                estimate=valuation.get('how',''), margin=valuation.get('margin'), method=valuation.get('method'),
                indicator=(a.get('tech') or {}).get('signal'), warning=any(z['missing']=='실질 근거 없음' for z in steps),
                eligible=bool(a.get('buy') and x.get('features') is not None))


def snapshot(book):
    if not book:
        return dict(open=False, rows=[], orders=[], note='7일 모의투자를 시작하면 활동이 기록됩니다.')
    report = weekly.report(book)
    data = {k:report[k] for k in ('open','checked','checks','opened','ends','paused','finished','note','flies',
                                  'equity','rate','profit','counts','macro','pending','orders','log','held')}
    data['rows'] = [detail(book,r) for r in report['rows']]
    data['names'] = {f['id']:f['name'] for f in book['flies']}
    return data


class Observation:
    def __init__(self, app):
        self.app = app
        self.week = app.week
        self.papers = Papers(app.research_cache, self.week.journal)
        self.lab = lab.Lab(app)
        self.academy = academy.Academy(self.lab)
        self.sim_lock = threading.Lock()

    def translate(self, symbol, ident):
        if not isinstance(symbol,str) or not isinstance(ident,str) or not ident:
            raise ValueError('기사 확인 필요')
        with self.app.lock:
            book = self.app.read(weekly.MODE) or {}
        stock = book.get('stocks',{}).get(symbol,{})
        item = next((x for x in stock.get('feed',{}).get('items',[])[:150] if x.get('id')==ident),None)
        if not item:
            raise ValueError('현재 기사 목록을 확인하세요.')
        parts = [item['title'][:330], *korean.split((item.get('text') or '')[:1000])]
        result = korean.translate_page(self.app.meter,parts)
        return dict(lines=[x['korean'] for x in result],check=any(x['check'] for x in result))

    def sample(self, symbol, example=False):
        # A fresh JSON decode is the entire sandbox. Never call assess(), plan an
        # order, change a tag, call a broker, refresh research, or save the book.
        if not self.sim_lock.acquire(blocking=False):
            raise ValueError('다시 계산하고 있습니다.')
        try:
            if example:
                # Isolated, clearly labelled example for days with no eligible candidate.
                book = league.new_league('2026-01-02')
                region,symbol,name,p = demo.UNIVERSE[0]
                day,bars = '2025-01-01',[]
                while day < book['day']:
                    bar = demo.quote(len(bars),symbol,day,p,region,True)
                    bars.append(bar)
                    p,day = bar[1],demo.day_after(day)
                stock = dict(market=region,symbol=symbol,name='예제 '+name,price=p,
                             bars=bars[-260:],research=demo.sample(region,0,p))
                book['stocks'][symbol] = stock
                league.analyze(stock,book['day'])
            else:
                with self.app.lock:
                    book = self.app.read(weekly.MODE)
            if not book or not isinstance(symbol,str) or symbol not in book['stocks']:
                raise ValueError('현재 분석 후보를 선택해 주세요.')
            stock = book['stocks'][symbol]
            if not stock.get('analysis',{}).get('buy') or stock.get('features') is None:
                raise ValueError('매수 검토 단계에 도달한 종목만 신경망을 계산합니다.')
            book['stocks'] = {symbol:stock}
            journal = watch.Journal()
            with watch.scope(journal, symbol, stock['name']):
                watch.indicators(stock)
                for fly in league.alive(book):
                    league.plan(book,fly)
            return dict(events=list(journal.events), checked=book['tick'],example=example,
                        chart=watch.chart_data(stock), name=stock['name'], market=stock['market'])
        finally:
            self.sim_lock.release()

    def handle(self, req):
        action = req.get('action')
        if action=='ask':
            return conversation.ask(self.app,self.lab,req)
        if req=={'action':'bulletin'}:
            return self.lab.view(brief=True)
        if req=={'action':'lab'}:
            return self.lab.view()
        if req=={'action':'research'}:
            return dict(started=self.lab.schedule(manual=True))
        if req=={'action':'learn'}:
            return dict(started=self.academy.schedule(manual=True))
        if action=='teach':
            return self.academy.teach(req)
        if action=='ack' and set(req)=={'action','key'}:
            return self.lab.mark(req['key'])
        if action=='article' and set(req)=={'action','key'}:
            return self.lab.read(req['key'])
        if req=={'action':'pulse'}:
            j=self.week.journal
            with j.lock:
                for item in reversed(j.events):
                    age=(datetime.fromisoformat(watch.at())-datetime.fromisoformat(item['at'])).total_seconds()
                    if not 0<=age<=2.5:
                        break
                    if 'trace' in item:
                        return dict(id=item['id'],trace=item['trace'])
            return {}
        if action=='paper' and set(req)=={'action','key'}:
            self.papers.request(req['key'])
            return dict(papers=self.papers.rows())
        if action=='sample' and set(req)=={'action','symbol'}:
            return self.sample(req['symbol'])
        if req=={'action':'example'}:
            return self.sample(None,True)
        if action=='translate' and set(req)=={'action','symbol','id'}:
            return self.translate(req['symbol'],req['id'])
        if action!='read' or set(req)-{'action','epoch','seq','version','labRev'}:
            raise ValueError('조회 요청을 확인하세요.')
        seq = req.get('seq',0)
        if type(seq) is not int or seq<0:
            raise ValueError('기록 위치를 확인하세요.')
        with self.app.lock:
            w = self.week
            reply = w.journal.read(req.get('epoch'),seq)
            reply.update(version=w.version, working=bool(w.work), progress=w.progress,
                         delay=max(0,round(w.next-time.monotonic())))
            changed = reply['reset'] or req.get('version')!=w.version
            if changed:
                book = self.app.read(weekly.MODE)
        if changed:
            reply['book'] = snapshot(book)
        reply['papers'] = self.papers.rows()
        if reply['reset'] or req.get('labRev')!=self.lab.rev:
            reply['lab'] = self.lab.view()
        return reply
