"""Observe the US cycle. Never infer a guaranteed return from an economic indicator."""
import csv
import html
import io
import re
from datetime import date
from statistics import median
from . import rules, watch
from .sources import Unavailable

FRED='https://fred.stlouisfed.org/graph/fredgraph.csv?id='
FED='https://www.federalreserve.gov/monetarypolicy/'
SERIES={'spread':'T10Y3M','jobs':'UNRATE','cpi':'CPIAUCSL','gdp':'A191RL1Q225SBEA',
        'credit':'BAMLH0A0HYM2','fx':'DEXKOUS','rate':'DFEDTARU'}
AGE={'spread':8,'jobs':70,'cpi':70,'gdp':195,'credit':10,'fx':14,'rate':8}


def series(c,sid,day):
    raw=c.get(FRED+sid,2_000_000)
    data=csv.reader(io.StringIO(raw.decode('utf-8-sig')))
    if next(data)[1]!=sid:
        raise Unavailable('경제지표 코드 불일치')
    points={}
    for dt,x in data:
        if x.strip() in ('.',''):
            continue
        d=date.fromisoformat(dt)
        if d<=day:
            points[dt]=rules.number(x)
    if not points:
        raise Unavailable('관측값 없음')
    return [[d,points[d]] for d in sorted(points)[-350:]]


def dotplot(markup):
    section=re.search(r'Figure 2\..{0,300}?[Mm]idpoint of target range.*?<table\b[^>]*>(.*?)</table>',markup,re.S)
    if not section:
        raise Unavailable('연준 점도표 구조 확인 필요')
    data=[]
    for tr in re.findall(r'<tr\b[^>]*>(.*?)</tr>',section[1],re.S|re.I):
        fields=[html.unescape(re.sub(r'<[^>]+>','',v)).strip() for v in
                re.findall(r'<t[dh]\b[^>]*>(.*?)</t[dh]>',tr,re.S|re.I)]
        if fields:
            data.append(fields)
    labels=data[0][1:]
    if len(labels)<2 or not all(re.fullmatch(r'20\d\d|Longer run',x) for x in labels):
        raise Unavailable('점도표 연도 확인 필요')
    result=[]
    for i,label in enumerate(labels,1):
        vals=[]
        for row in data[1:]:
            count=int(row[i] or '0')
            if not 0<=count<=25:
                raise Unavailable('참여자 수 확인 필요')
            vals.extend([rules.number(row[0])]*count)
        if not 8<=len(vals)<=25:
            raise Unavailable('전망 분포 확인 필요')
        result.append(dict(label='장기' if label=='Longer run' else label,dots=vals,median=median(vals)))
    return result


def sep(c,day):
    page=c.get(FED+'fomccalendars.htm').decode()
    editions={d for d in re.findall(r'fomcprojtabl(20\d{6})\.htm',page) if date.fromisoformat(d)<=day}
    edition=max(editions)
    url=FED+'fomcprojtabl'+edition+'.htm'
    return dict(date=date.fromisoformat(edition).isoformat(),url=url,columns=dotplot(c.get(url).decode()))


def pct_year(rows):
    values=dict(rows)
    out=[]
    for dt,v in rows:
        old=values.get(str(int(dt[:4])-1)+dt[4:])
        if old and old>0:
            out.append([dt,round((v/old-1)*100,3)])
    return out


def fetch(c,day):
    data={}
    for k,sid in SERIES.items():
        if watch.enabled() and k in watch.MACRO:
            title,why=watch.MACRO[k]
            watch.emit('macro',title+' · '+sid,why,source='FRED',state='start')
        rows=c.optional(sid,series,c,sid,day)
        if not rows:
            continue
        if k=='cpi':
            rows=pct_year(rows)
        if len(rows)<(21 if k=='credit' else 4):
            continue
        last,val=rows[-1]
        prev=rows[-2][1]
        data[k]=dict(value=val,prev=prev,date=last,points=rows[-252:] if k=='spread' else rows[-24:],
                     stale=(day-date.fromisoformat(last)).days>AGE[k],sid=sid)
    watch.emit('macro','연준 점도표 · FOMC SEP','다음 연말 금리 전망을 현재 정책금리 상단과 비교합니다.',source='미 연준',state='start')
    dots=c.optional('연준 점도표',sep,c,day)
    required=set(SERIES)-{'fx'}
    missing=[SERIES[x] for x in sorted(required) if x not in data or data[x]['stale']]
    if not dots or (day-date.fromisoformat(dots['date'])).days>135:
        missing.append('FOMC SEP')
    regime='자료 확인 중'
    risk=[]
    if not missing:
        def value(k):
            return data[k]['value']
        def change(k,n=1):
            return value(k)-data[k]['points'][-1-n][1]
        growth=change('gdp')>=0 and change('jobs',3)<=0.2
        hotter=change('cpi',3)>0
        regime=('리플레이션' if hotter else '물가 둔화 · 성장 우세') if growth else (
            '물가 상승 · 성장 둔화' if hotter else '물가·성장 둔화')
        if value('spread')<0:
            risk.append('장단기 금리 역전')
        if change('jobs',3)>=.5:
            risk.append('3개월 실업률 0.5%p 이상 상승')
        if change('credit',20)>=.75:
            risk.append('20거래일 신용스프레드 0.75%p 이상 확대')
        if hotter and not growth:
            risk.append('물가와 경기 방향 엇갈림')
        if dots['columns'][1]['median']>value('rate'):
            risk.append('다음 연말 금리 중간값이 현 상단 초과')
    return dict(series=data,dots=dots,regime=regime,risk=risk,missing=missing,errors=c.errors,
                asof=day.isoformat(),exposure=0 if missing or len(risk)>=3 else .7 if risk else .8)

