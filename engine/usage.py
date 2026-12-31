"""Local cost accounting. Never record credentials, article text, balances or order payloads."""
from datetime import datetime
from pathlib import Path
import re
import sqlite3
import threading
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from . import edition

MODELS={
 'synapse':('보상회로 학습','시험장 · FlyWire와 Stonkfly 학습 수식','표본'),
 'tank':('League v8 · 8종','초파리별 후보 점수 · 이 Mac의 NumPy','추론'),
 'fly':('FlyWire FAFB v783','신경망 점수 · 이 Mac의 NumPy','추론'),
 'learn':('FAFB v783 가소성 학습','수익률 관측 후 연결 가중치 갱신 · 이 Mac','학습'),
 'trial':('논문 전략 검증','실험용 League v8과 FlyWire의 과거·최신 신호 계산','추론'),
 'fit':('논문 전략 학습','복제한 개체에만 반영한 과거 거래 표본','표본'),
 'query_in':('Qwen3 4B · 질문 입력','이 Mac의 Ollama에서 질문 의도 분류','토큰'),
 'query_out':('Qwen3 4B · 분류 출력','로컬 모델이 반환한 검색 분류','토큰'),
 'paper':('Europe PMC · PMC','공개 논문 검색과 원문 수신','요청'),
 'translate':('Argos EN→KO 1.1','기사 제목·본문 한국어 번역 · 로컬 CTranslate2','문장'),
 'reuse':('번역 캐시','같은 원문을 재사용 · 로컬 SQLite','재사용'),
 'dartlab':('DartLab','공개 재무제표·기업 공시·배수 수집','요청'),
 'dart':('OpenDART','국내 지분공시 원문 조회','요청'),
 'fred':('FRED · 연준','거시경제·점도표 조회','요청'),
 'claude':('Claude Opus 5.6','보상회로와 초파리 팀을 말로 바꾸기 · 요금은 내 앤트로픽 계정에서','요청'),
 'press':('뉴스 · 기업 IR','공개 피드와 허용된 본문 조회','요청'),
 'fmp':('FMP · TipRanks','미국 섹터·일봉·전문가 등 · 요금제 별도','요청'),
 'market':('Yahoo Finance','국내·미국 종목과 원·달러 환율 일봉','요청'),
 'toss':('토스증권 Open API','인증·시세·계좌·주문 API · 매매 비용 별도','요청')
}
_current=None


def now():
    return datetime.now(ZoneInfo('Asia/Seoul'))


def install(meter,replace=True):
    """One meter counts for the whole Mac. With several members it is the first one's."""
    global _current
    if replace or _current is None:
        _current=meter


def remove(meter):
    global _current
    if _current is meter:
        _current=None


def counting(meter):
    return _current is None or _current is meter


def record(model,count=1,chars=0):
    if _current is not None and not (edition.PUBLIC and model=='tank'):
        try:
            _current.add(model,count,chars)
        except (sqlite3.Error,OSError):
            _current.incomplete=True


def provider(url):
    host=urlsplit(url).hostname or ''
    return {'www.ebi.ac.uk':'paper','pmc-oa-opendata.s3.amazonaws.com':'paper',
            'huggingface.co':'dartlab','opendart.fss.or.kr':'dart','financialmodelingprep.com':'fmp',
            'fred.stlouisfed.org':'fred','www.federalreserve.gov':'fred'}.get(host,'press')


def month_key(key):
    if not key:
        return now().strftime('%Y-%m')
    if not isinstance(key,str) or not re.fullmatch(r'20\d\d-(?:0[1-9]|1[0-2])',key):
        raise ValueError('조회할 연월을 확인하세요.')
    return key


def won(v):
    if not re.fullmatch('[0-9]{1,12}',str(v)):
        raise ValueError('비용은 원 단위 정수로 입력하세요.')
    return int(v)


class Meter:
    def __init__(self,folder):
        self.lock=threading.RLock()
        self.incomplete=False
        self.db=sqlite3.connect(Path(folder)/'usage.sqlite3',check_same_thread=False)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS totals(day TEXT,model TEXT,n INTEGER,chars INTEGER,PRIMARY KEY(day,model));
            CREATE TABLE IF NOT EXISTS budgets(month TEXT PRIMARY KEY,budget INTEGER);
            CREATE TABLE IF NOT EXISTS fees(month TEXT,label TEXT,amount INTEGER,PRIMARY KEY(month,label));
            CREATE TABLE IF NOT EXISTS cache(id TEXT PRIMARY KEY,translation TEXT,stamp INTEGER);
            CREATE TABLE IF NOT EXISTS meta(start TEXT);
        """)
        with self.db:
            self.db.execute('INSERT INTO meta SELECT ? WHERE NOT EXISTS (SELECT 1 FROM meta)',(now().isoformat(timespec='seconds'),))
        self.start=self.db.execute('SELECT start FROM meta').fetchone()[0]

    def add(self,model,count=1,chars=0):
        if not count:
            return
        with self.lock,self.db:
            self.db.execute("""INSERT INTO totals VALUES(?,?,?,?)
              ON CONFLICT(day,model) DO UPDATE SET n=n+excluded.n,chars=chars+excluded.chars""",
              (now().date().isoformat(),model,count,chars))

    def get(self,ident):
        with self.lock:
            found=self.db.execute('SELECT translation FROM cache WHERE id=?',(ident,)).fetchone()
            return found[0] if found else None

    def put(self,entries):
        with self.lock,self.db:
            self.db.executemany("INSERT OR REPLACE INTO cache VALUES(?,?,strftime('%s','now'))",entries)
            self.db.execute("DELETE FROM cache WHERE stamp<strftime('%s','now','-31 days') OR id IN (SELECT id FROM cache ORDER BY stamp DESC LIMIT -1 OFFSET 12000)")

    def update(self,p):
        m=month_key(p['month'])
        if p.get('kind')=='budget':
            with self.lock,self.db:
                self.db.execute('INSERT OR REPLACE INTO budgets VALUES(?,?)',(m,won(p['amount'])))
        elif p.get('kind')=='fee':
            name=str(p['label']).strip()
            if not re.fullmatch(r'[A-Za-z가-힣0-9][가-힣a-zA-Z0-9 .·()/+_-]{0,38}',name):
                raise ValueError('이름은 한글, 영문, 숫자로 시작하는 39자 이내로 입력하세요.')
            amount=won(p['amount'])
            with self.lock,self.db:
                if amount:
                    self.db.execute('INSERT OR REPLACE INTO fees VALUES(?,?,?)',(m,name,amount))
                else:
                    self.db.execute('DELETE FROM fees WHERE month=? AND label=?',(m,name))
        else:
            raise ValueError('비용 항목이 올바르지 않습니다.')
        return self.report(m)

    def report(self,month=None):
        m=month_key(month)
        with self.lock:
            totals={k:(n,c) for k,n,c in self.db.execute('SELECT model,SUM(n),SUM(chars) FROM totals WHERE day LIKE ? GROUP BY model',(m+'-%',))}
            fees=[dict(label=k,amount=v) for k,v in self.db.execute('SELECT label,amount FROM fees WHERE month=? ORDER BY amount DESC',(m,))]
            budget=self.db.execute('SELECT budget FROM budgets WHERE month=?',(m,)).fetchone()
        entries=[]
        for mid,(label,why,unit) in MODELS.items():
            n,chars=totals.get(mid,(0,0))
            entries.append(dict(id=mid,name=label,why=why,unit=unit,count=n,chars=chars,
                                cost=0 if mid in ('tank','fly','learn','translate','reuse','trial','fit','query_in','query_out','synapse') else None))
        return dict(month=m,started=self.start,budget=budget[0] if budget else None,
                    recorded=sum(x['amount'] for x in fees),fees=fees,rows=entries,incomplete=self.incomplete)

