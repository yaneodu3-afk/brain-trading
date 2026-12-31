"""Extract auditable transactions and opinions. Unknown is not a neutral vote."""
from datetime import date,timedelta
from html import unescape
import json
import re
from urllib.parse import urlsplit
from .fundamentals import iso
from .rules import number
from .sources import Unavailable


def direction(delta):
    return '매수' if delta>0 else '매도' if delta<0 else '중립'


def public_link(url):
    try:
        info=urlsplit(url or '')
        if info.scheme=='https' and info.hostname and not info.username and not info.password:
            return url
    except ValueError:
        pass
    return ''


def analyst_ratings(c,symbol,day):
    data=c.fmp('tipranks-search',symbol=symbol)
    latest={}
    for row in data:
        if row.get('symbol')!=symbol or not row.get('expertUID') or not row.get('analystName'):
            continue
        uid=row['expertUID']
        row=dict(row,lastRecommendationDate=row.get('recommendationDate') or row.get('lastRecommendationDate'),
                 lastRecommendation=row.get('recommendation') or row.get('lastRecommendation'))
        if not row['lastRecommendationDate']:
            continue
        d=iso(row['lastRecommendationDate'])
        if d<=day and (not row.get('date') or iso(row['date'])<=day) and (
            uid not in latest or d>iso(latest[uid]['lastRecommendationDate'])):
            latest[uid]=row
    results=[]
    opinions={'buy':'매수','hold':'중립','sell':'매도','neutral':'중립'}
    for uid,row in sorted(latest.items(),key=lambda x:x[1]['lastRecommendationDate'],reverse=True)[:12]:
        view=opinions.get(str(row.get('lastRecommendation')).lower())
        if not view or row.get('priceTargetCurrency')!='USD' or not row.get('priceTarget'):
            continue
        target=number(row['priceTarget'])
        if target<=0:
            continue
        profile=c.optional('전문가 별점',c.fmp,'tipranks-analysts',analystName=row['analystName'])
        match=[r for r in profile or [] if r.get('expertUID')==uid and r.get('analystName')==row['analystName']]
        if len(match)!=1 or match[0].get('numOfStars') is None:
            continue
        rating=number(match[0]['numOfStars'])
        if 4<=rating<=5:
            results.append(dict(name=row['analystName'],rating=rating,opinion=view,target=target,
                date=row['lastRecommendationDate'],url=public_link(row.get('url'))))
    if not results:
        raise Unavailable('별점 4 이상·달러 목표가 동시 확인 불가')
    return results


def institutions(c,symbol,day):
    # Only use a quarter whose normal 13F filing window has ended.
    cutoff=day-timedelta(days=46)
    end=date(cutoff.year,1+3*((cutoff.month-1)//3),1)-timedelta(days=1)
    rows=c.fmp('institutional-ownership/symbol-positions-summary',
               symbol=symbol,year=end.year,quarter=end.month//3)
    for row in rows:
        if row.get('symbol')!=symbol or iso(row['date'])!=end:
            continue
        count=number(row['investorsHolding'])
        amount=number(row['totalInvested'])
        delta=number(row['numberOf13FsharesChange'])
        if count<0 or not count.is_integer() or amount<0:
            break
        return dict(institutions=int(count),invested=amount,flow=direction(delta)),(
            f"{end} · 13F 보유 기관 {count:,.0f}곳 · 공시 보유액 \u0024{amount:,.0f} · 전 분기 대비 {delta:+,.0f}주. "
            "보고 시차가 있으며 주식수 증감으로 순거래 방향을 추정합니다.")
    raise Unavailable('최근 보고 분기 미확인')


def us_insiders(c,symbol,day):
    trades=[]
    start=day-timedelta(days=183)
    for page in range(12):
        rows=c.fmp('insider-trading/search',symbol=symbol,page=page,limit=100)
        for row in rows:
            if row.get('symbol')!=symbol or iso(row['filingDate'])>day:
                continue
            code=row.get('transactionType','').partition('-')[0].strip()
            if code not in ('P','S') or not start<=iso(row['transactionDate'])<=day:
                continue
            qty=number(row['securitiesTransacted'])
            if qty>0:
                trades.append((row['transactionDate'],qty if code=='P' else -qty))
        if len(rows)<100 or max(iso(r['filingDate']) for r in rows)<start:
            break
    else:
        raise Unavailable('공시 페이지 확인 필요')
    return net_insiders(trades)


def net_insiders(trades):
    if not trades:
        raise Unavailable('거래일과 수량을 확인한 매수·매도 없음')
    buy=sum(q for d,q in trades if q>0)
    sell=-sum(q for d,q in trades if q<0)
    return direction(buy-sell),f"최근 183일 · 매수 {buy:,.0f}주 · 매도 {sell:,.0f}주 · 최근 거래일 {max(d for d,q in trades)}"


def market_trades(xml,day):
    # Require an explicit transaction label and reconcile the three share-count columns.
    found=[]
    for row in re.findall(r'<TR\b[^>]*>(.*?)</TR>',xml,re.I|re.S):
        cells=[re.sub(r'\s+','',unescape(re.sub(r'<[^>]*>','',x)))
               for x in re.findall(r'<(?:TD|TU)\b[^>]*>(.*?)</(?:TD|TU)>',row,re.S|re.I)]
        text=' '.join(cells)
        side=re.search(r'장내(매수|매도)',text)
        if not side:
            continue
        dt=re.search(r'(20\d\d)[년./-](\d{1,2})[월./-](\d{1,2})',text)
        if not dt:
            raise Unavailable('장내거래 날짜 확인 필요')
        when=date(*map(int,dt.groups()))
        if not day-timedelta(days=183)<=when<=day:
            continue
        values=[int(v.replace(',','')) for v in cells if re.fullmatch(r'[+-]?\d[\d,]*',v)]
        if len(values)<3:
            raise Unavailable('장내거래 수량 확인 필요')
        before,change,after=values[:3]
        delta=abs(change)*(1 if side.group(1)=='매수' else -1)
        if before+delta!=after or not delta:
            raise Unavailable('장내거래 전후 주식수 불일치')
        found.append((when.isoformat(),delta))
    if not found and re.search(r'장내\s*매[수도]',xml):
        raise Unavailable('원문 장내거래 표 대조 필요')
    return found


def kr_insiders(c,corp,day):
    trades=[]
    seen=set()
    for page in range(1,11):
        result=json.loads(c.dart('list.json',corp_code=corp,pblntf_detail_ty='D002',
            bgn_de=(day-timedelta(days=183)).strftime('%Y%m%d'),end_de=day.strftime('%Y%m%d'),
            last_reprt_at='Y',page_no=page,page_count=100))
        if result.get('status')=='013':
            break
        if result.get('status')!='000':
            raise Unavailable('공시 목록 또는 인증 확인 필요')
        for row in result['list']:
            rid=row['rcept_no']
            if rid in seen:
                continue
            if not re.fullmatch('[0-9]{14}',rid) or row['corp_code']!=corp or iso(rid[:8])>day:
                raise Unavailable('지분공시 종목·날짜 불일치')
            seen.add(rid)
            trades.extend(market_trades(c.document(rid),day))
        if page>=int(result['total_page']):
            break
    else:
        raise Unavailable('지분공시 페이지 확인 필요')
    return net_insiders(trades)


def broker_reports(c,key,day):
    results=[]
    month=day
    for _ in range(3):
        rows=c.optional('증권사 리포트',c.table,f'research/brokerage/{month:%Y%m}','ticker',key)
        for r in rows or []:
            if not r.get('pub_date') or iso(r['pub_date'])>day:
                continue
            results.append(dict(name=r['broker_name'],date=str(r['pub_date']),opinion=r.get('opinion') or '의견 미표기',
                                title=str(r['title'])[:105],url=public_link(r.get('url'))))
        month=month.replace(day=1)-timedelta(days=1)
    return sorted(results,key=lambda r:r['date'],reverse=True)[:8]
