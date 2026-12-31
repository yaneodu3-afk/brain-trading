"""Daily local paper lab, isolated from the order and capital ledgers."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import xml.etree.ElementTree as ET

from . import experiment, scholar, sources, watch, weekly, toss

MAX_PAPERS = 24
MAX_RULES = 40


def atomic(dest, data):
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as output:
            temp = Path(output.name)
            output.write(data)
        os.replace(temp,dest)
    finally:
        if temp:
            temp.unlink(missing_ok=True)


class Cancelled(Exception):
    pass


class Lab:
    def __init__(self, app):
        self.app = app
        self.journal = app.week.journal
        self.root = app.research_cache.parent/'literature'
        self.path = self.root/'library.json'
        self.lock = threading.RLock()
        self.academy = None
        self.running = False
        self.next = 0
        self.progress = ''
        self.fault = ''
        self.rev = 0
        self.data = dict(v=1,day='',history=[],papers=[],reports=[],models={},read=[],last='',issue='')
        if self.path.is_file():
            try:
                saved = json.loads(self.path.read_text(encoding='utf-8'))
                if saved.get('v')!=1 or not self.data.keys()<=saved.keys():
                    raise ValueError
                self.data = saved
            except (OSError,ValueError,TypeError,AttributeError):
                self.fault = '연구 기록을 읽지 못했습니다. 기존 파일을 보존하고 새 연구를 멈췄습니다.'

    def _save(self,data):
        self.root.mkdir(exist_ok=True,mode=0o700,parents=True)
        atomic(self.path,json.dumps(data,ensure_ascii=False,allow_nan=False).encode())
        self.data = data
        self.rev += 1

    def mark(self,key):
        with self.lock:
            if not isinstance(key,str) or key not in {p['key'] for p in self.data['reports']}:
                raise ValueError('보고서 확인 필요')
            if key not in self.data['read']:
                self._save(dict(self.data,read=self.data['read']+[key]))
        return self.view()

    def view(self, brief=False):
        with self.lock:
            d = self.data
            reports = [dict(x,read=x['key'] in d['read']) for x in d['reports']]
            unread = [x for x in reports if not x['read']]
            info = dict(unread=len(unread),total=len(reports),busy=self.running,progress=self.progress,
                        last=d['last'],issue=self.fault or d['issue'],rev=self.rev,day=d['day'])
            if brief:
                return dict(info,top=next(iter(unread or reports),None))
            return dict(info,history=d['history'][:8],papers=d['papers'],reports=reports,
                        skills=self.academy.view() if self.academy else None)

    def model(self,key):
        """The cloned weights behind one report, or nothing for reports without an experiment."""
        with self.lock:
            spec = next((r for r in self.data['reports'] if r['key']==key),None)
            return spec,deepcopy(self.data['models'].get(key)) if spec else None

    def read(self,key):
        if not isinstance(key,str) or not scholar.ID.fullmatch(key):
            raise ValueError
        with self.lock:
            p = next((x for x in self.data['papers'] if x['id']==key),None)
        path = self.root/(key+'.xml')
        if not p or path.is_symlink() or path.stat().st_size>scholar.MAX_XML:
            raise ValueError
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=p['sha']:
            raise ValueError('저장본 변경')
        lines,_ = scholar.parse(raw,p)
        return dict(id=key,lines=lines)

    def _active(self,book):
        if not self.app.week.active(book):
            raise Cancelled

    def schedule(self,manual=False):
        with self.app.lock:
            book = self.app.read(weekly.MODE)
            if (not book or book['paused'] or book['finished'] or not book['tick'] or
                    weekly.due(book,toss.now()) or self.app.week.work or not book['stocks']):
                return False
            if not manual and book['tick'][:10]!=toss.now().date().isoformat():
                return False
        with self.lock:
            if self.running or self.fault or time.monotonic()<self.next or self.academy and self.academy.running:
                return False
            if not manual and self.data['day']==book['tick'][:10]:
                return False
            self.running = True
            self.progress = '연구 주제 선정'
            self.rev += 1
            self.next = time.monotonic()+60
        threading.Thread(target=self.run,args=(book,),daemon=True,name='weekly-literature').start()
        return True

    def pump(self):
        while not self.app.closed:
            try:
                with self.app.lock:
                    book = self.app.read(weekly.MODE)
                if book:
                    self.evolution(book)
                self.schedule()
            except Exception:
                with self.lock:
                    self.progress = '연구 일정 확인 대기'
            time.sleep(45)

    def evolution(self,book):
        # Existing reports from monthly exploration also belong in the weekly inbox.
        if not book.get('reports') or self.fault:
            return
        with self.lock:
            known = {r['key'] for r in self.data['reports']}
            new = []
            for r in book['reports'][:MAX_RULES]:
                key = 'league-'+str(r['id'])
                if key in known:
                    continue
                why = ('월간 수익 목표에 못 미쳐 다른 지표 조합을 시험합니다.' if '미달' in r['reason']
                       else '월간 우승 개체의 강점을 이어받아 새로운 비중을 시험합니다.')
                new.append(dict(key=key,at=r['day'],fly=r['fly'],title=r['title'],paper='',stat=None,
                                lines=[why,r['lines'][0],r['lines'][1]+' '+r['lines'][2]],latest=[]))
            if new:
                self._save(dict(self.data,reports=new+self.data['reports']))

    def _event(self,query,why,result,fly,state='ok',**fields):
        with self.lock:
            self.progress = query
            self.rev += 1
        self.journal.add('paper',query,why,result,fly=fly,source='논문 연구',state=state,**fields)

    def run(self,book):
        try:
            self._work(book)
        except Cancelled:
            self._event('논문 연구 중단','모의투자가 중지되거나 종료됐습니다.','새 학습 결과를 반영하지 않았습니다.','군집','wait')
        except Exception as e:
            reason = ('검색 결과에 연결하지 못했습니다.' if isinstance(e,sources.Unavailable)
                      else '연구 자료를 확인하지 못했습니다.')
            with self.lock:
                self.progress = reason+' 30분 뒤 재시도합니다.'
                self.next = time.monotonic()+1800
            self.journal.add('paper','논문 연구 대기',reason,self.progress,state='wait')
            print('논문 연구 보류',type(e).__name__,flush=True)
        finally:
            with self.lock:
                self.running = False
                self.rev += 1
            self.journal.flush()

    def _work(self,book):
        with self.lock:
            d = deepcopy(self.data)
        self._active(book)
        self.root.mkdir(mode=0o700,parents=True,exist_ok=True)
        client = sources.Client(self.root,{})
        q = scholar.question(book,[r['topic'] for r in d['history'][:8]])
        fly = q['fly']
        self._event(' · '.join(q['words']),q['why'],'Europe PMC 공개 논문 검색',fly,'start',stage='query',words=q['words'])
        hits = scholar.search(client,q['words'])
        self._active(book)
        self._event(q['label']+' 관련 연구',q['why'],f'검색 후보 {len(hits)}편 · 중복과 비공개 자료 제외',fly,stage='hits',words=q['words'],
                    hits=[{k:p[k] for k in ('id','title','journal','date')} for p in hits[:8]])
        known = {p['id'] for p in d['papers']}
        fresh = [p for p in hits if p['id'] not in known]
        papers, reports = [], []
        skipped = []
        now = watch.at()
        prices = experiment.series(book)
        # Reuse frozen models on the latest bars without re-training on the same observations.
        for r in d['reports']:
            model = d['models'].get(r['key'])
            if model:
                r['latest'] = experiment.inspect_latest(prices,r,model)
        existing = {p['key'] for p in d['reports'] if p['paper']}
        for p in fresh[:4]:
            if len(papers)>=2 or len(d['papers'])+len(papers)>=MAX_PAPERS:
                break
            self._active(book)
            self._event(p['title'],q['why'],'원문 수신 및 출처 대조',fly,'start',stage='download',paper=p['id'])
            try:
                raw,lines,license_url = scholar.download(client,p)
                specs = scholar.extract(lines)
            except (sources.Unavailable,ValueError,ET.ParseError,RecursionError) as e:
                known_reason = str(e) in ('공개 라이선스 미확인','본문 형식','본문 분량','서지 정보')
                problem = '원문 연결 실패' if isinstance(e,sources.Unavailable) else str(e) if known_reason else '원문 확인 실패'
                skipped.append(dict(id=p['id'],why=problem))
                self._event(p['title'],'식별자와 공개 범위를 확인한 논문만 사용합니다.',problem,fly,'wait',stage='skip',paper=p['id'])
                continue
            self._active(book)
            p.update(readAt=now,license=license_url,why=q['why'],fly=fly,size=len(raw),paragraphs=len(lines),
                     sha=hashlib.sha256(raw).hexdigest(),rules=[a['key'] for a in specs])
            papers.append(p)
            self._event(p['title'],'본문에서 진입 조건, 청산 조건과 기간을 대조합니다.',
                        f'본문 {len(lines)}문단 · '+(f'규칙 {len(specs)}개 확인' if specs else '재현 가능한 조건 미확인 · 학습 제외'),fly,stage='read',paper=p['id'])
            atomic(self.root/(p['id']+'.xml'),raw)
            for spec in specs:
                self._active(book)
                if spec['key'] in existing or len(existing)>=MAX_RULES:
                    continue
                stat = experiment.experiment(book,prices,spec)
                owner = stat['fly'] if stat else fly
                latest, trace = [],{}
                if stat:
                    model = stat.pop('model')
                    trace = stat.pop('trace')
                    d['models'][spec['key']] = model
                    latest = experiment.inspect_latest(prices,spec,model)
                lines3 = experiment.lines(spec,stat,q['why'])
                reports.append(dict(spec, paper=p['id'],fly=owner,lines=lines3,stat=stat,
                                    at=watch.at(),latest=latest))
                existing.add(spec['key'])
                if stat:
                    self._event('연구용 신경망 · '+spec['title'],'과거 신호로 학습한 개체를 복제된 실험 환경에서 검증합니다.',
                                f"학습 거래 {stat['fit']}건 · 연결 가중치 {stat['changed']:,}개 변경 · 검증 신호 {stat['trials']}건",
                                owner,stage='trial',paper=p['id'],**({'trace':trace,'trial':True} if trace else {}))
        self._active(book)
        reports.sort(key=lambda r: (r['stat'] or {}).get('verdict')!='추가 검증 후보')
        issue = ''
        if fresh and not papers:
            issue = ('논문 보관 한도에 도달했습니다.' if len(known)>=MAX_PAPERS
                     else '읽을 수 있는 공개 원문을 받지 못했습니다.')
        if not hits:
            issue = '조건을 충족한 논문이 없습니다. 다음 점검일에 다른 주제를 찾습니다.'
        retry = bool(fresh and not papers and any(x['why']=='원문 연결 실패' for x in skipped))
        if retry:
            issue += ' 30분 뒤 재시도합니다.'
        q.update(at=now,found=len(hits),skipped=skipped,read=len(papers),new=len(reports),
                 hits=[{k:p[k] for k in ('id','title','journal','date')} for p in hits[:8]])
        d.update(history=([q]+d['history'])[:30],papers=papers+d['papers'],reports=reports+d['reports'],
                 last=watch.at(),day=book['tick'][:10] if not retry else d['day'],issue=issue)
        # Lock order matches schedule(). Read acknowledgements arriving during download survive.
        with self.app.lock:
            self._active(book)
            with self.lock:
                d['read'] = self.data['read']
                self._save(d)
                self.next = time.monotonic()+(1800 if retry else 60)
        for r in reports:
            self._event('새 전략 보고 · '+r['title'],r['lines'][0],' '.join(r['lines'][1:]),r['fly'],stage='report',paper=r['paper'])
        summary = f'논문 {len(papers)}편 읽음 · 새 전략 {len(reports)}건'
        self._event('논문 연구 완료',q['why'],issue or summary,fly,'wait' if issue else 'ok',stage='done')
        with self.lock:
            self.progress = summary
