"""Read-only discovery for the seven-day paper book. No account or order provider."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
import json
import os
import re
import tempfile
from urllib.parse import urlencode

from . import disclosures, league, market, news, outlook, research, rules, sec, sources, toss, watch
from .sources import Unavailable

SLOTS={'KR':6,'US':4}
DART='https://dart.fss.or.kr/report/viewer.do?'


def screen(c, region, day, flies):
    """Cheap first pass only. No output of this function authorizes a buy."""
    kr=region=='KR'
    index=c.table('metadata/corpList' if kr else 'edgar/tickers/tickers')
    meta={x['종목코드' if kr else 'ticker']:x for x in index}
    quotes=research.quotes(c,region,day)
    if not quotes:
        raise Unavailable('최근 시세 목록 대기')
    groups=Counter(meta[k].get('업종') for k in quotes if k in meta) if kr else {}
    pool=[]
    for symbol,x in quotes.items():
        row=meta.get(symbol)
        if not row or not rules.symbol_ok(region,symbol):
            continue
        if kr:
            if row.get('시장구분') not in ('유가','코스닥') or not row.get('업종') or groups[row['업종']]<4:
                continue
            ticker=symbol+('.KS' if row['시장구분']=='유가' else '.KQ')
        else:
            if not row.get('is_exchange_listed') or row.get('is_otc') or row.get('exchange') not in ('NYSE','Nasdaq'):
                continue
            ticker=symbol
        try:
            market.symbols([ticker])
            cap,pe,pb,price=[rules.number(x[k]) for k in ('marketCap','per','pbr','current')]
        except (TypeError,KeyError,ValueError):
            continue
        if min(cap,pe,pb,price)<=0:
            continue
        pool.append(dict(symbol=symbol,name=row['회사명' if kr else 'title'],ticker=ticker,market=region,
                         industry=row.get('업종'),cap=cap,pe=pe,pb=pb,day=str(x['snapshotAt'])[:10]))
    if not pool:
        raise Unavailable('거래소와 가격 대조 필요')
    # Percentile ranks avoid mixing currencies, and reduce sensitivity to extreme multiples.
    ordered=sorted(pool,key=lambda x:(-x['cap'],x['ticker']))[:160]
    for field,key in [('size',lambda x:x['cap']),('value',lambda x:-x['pe']),
                      ('quality',lambda x:x['pb']/x['pe'])]:
        for i,x in enumerate(sorted(ordered,key=key)):
            x[field]=(i+1)/len(ordered)
    for x in ordered:
        # Proxies for the initial reading list only. Actual neural scores need all 8/9 steps.
        x['votes']=0
        x['points']=0
    for f in flies:
        _,v,_,q=f['weights']
        def score(x):
            return .4*x['size']+.6*(v*x['value']+q*x['quality'])/(v+q)
        for i,x in enumerate(sorted(ordered,key=score,reverse=True)):
            x['votes']+=int(i<SLOTS[region])
            x['points']+=len(ordered)-i
    ranked=sorted(ordered,key=lambda x:(-x['votes'],-x['points'],x['ticker']))
    if kr:
        # Give the leading name of each industry a turn before looking at a second peer.
        seen=set()
        first,rest=[],[]
        for row in ranked:
            (rest if row['industry'] in seen else first).append(row)
            seen.add(row['industry'])
        ranked=first+rest
    return dict(total=len(quotes),eligible=len(pool),ranked=len(ranked),rows=ranked)


def coverage(c,region,day,rows,cycle,active):
    """Prioritize issuers whose public filings support the worksheet, before deep research."""
    kr=region=='KR'
    index={} if kr else {x['ticker']:x for x in c.table('edgar/tickers/tickers')}
    size=32 if kr else 12
    head=size//2
    tail=rows[head:]
    offset=cycle*head%len(tail) if tail else 0
    sample=(rows[:head]+tail[offset:]+tail[:offset])[:size]
    ready=[]
    for x in sample:
        if not active():
            raise Unavailable('조회 중지')
        try:
            periods=research.statements(c,region,x['symbol'],index,day)
            fields=research.measurements(periods,region)
            research.forecast(periods,day.year)
            if all(name in fields for n,name,*_ in rules.FIELDS[region] if n==4):
                ready.append(x)
        except (Unavailable,KeyError,ValueError,TypeError,ArithmeticError):
            continue
    return ready+[x for x in sample if x not in ready],len(ready)


def shortlist(s, cache, day, active=lambda:True):
    """Re-screen daily. Never drop a holding or a previously queued order."""
    c=sources.Client(cache,{})
    important={k for f in s['flies'] for k in f['positions']}
    if s['pending']:
        important.add(s['pending']['symbol'])
    old=s['candidates']
    final=[]
    counts={}
    for region,quota in SLOTS.items():
        title='국내' if region=='KR' else '미국'
        watch.emit('screen',title+' 상장사 · 시가총액 · PER · PBR','시장별 시세와 상장 정보를 대조하고 저평가와 수익성 순위를 비교합니다.',source='DartLab',state='start')
        previous=[x for x in old if x['market']==region]
        keep=[x for x in previous if x['symbol'] in important]
        try:
            result=screen(c,region,day,league.alive(s))
        except Exception:
            final+=previous
            counts[region]=dict(total=0,eligible=0,ranked=0,missing=True)
            watch.emit('screen',title+' 기업 목록','기존 보유·주문 후보를 보호합니다.','자료 부족 · 기존 후보 유지',state='wait')
            continue
        rows,ready=coverage(c,region,day,result.pop('rows'),s['round'],active)
        result['filings']=ready
        counts[region]=result
        # Rotate the back half once per new local day. Retain the leaders and held names.
        head=quota//2
        tail=rows[head:]
        offset=(s['round']*(quota-head))%len(tail) if tail else 0
        order=rows[:head]+tail[offset:]+tail[:offset]
        for x in order:
            if len(keep)>=quota:
                break
            if not any(a['symbol']==x['symbol'] for a in keep):
                keep.append(x)
        final+=keep
        watch.emit('screen',title+' 분석 후보','공시로 실적 전망을 계산할 수 있는 기업과 기존 보유·주문 종목을 우선합니다.',
                   f"{result['total']:,}곳 중 "+', '.join(x['name'] for x in keep),source='DartLab')
    if not final:
        raise Unavailable('국내·미국 기업 목록을 다시 조회합니다.')
    return final,counts


def transaction_section(c,receipt,name):
    """DART's public index gives offsets for the ownership section of each report."""
    if not re.fullmatch(r'\d{14}',receipt):
        raise Unavailable('보고서 번호 확인 필요')
    main=c.get(research.DART_VIEW+receipt,2_000_000).decode('utf-8')
    title=re.search(r'<title>(.*?)</title>',main,re.S|re.I)
    if not title or name.replace(' ','') not in title[1].replace(' ','') or '소유상황보고서' not in title[1]:
        raise Unavailable('공시 회사 확인 필요')
    related=set(re.findall(r'<option\s+value="rcpNo=(\d{14})"[^>]*title="[^"]*특정증권등소유상황보고서"',main))
    for part in re.split(r"node\d+\['text'\]\s*=",main)[1:]:
        if not re.search(r'특정증권등의\s*소유상황',part.split(';',1)[0]):
            continue
        info=dict(re.findall(r"""node\d+\['(\w+)'\]\s*=\s*["']([\w.]+)["']""",part))
        params={k:info.get(k,'') for k in ('rcpNo','dcmNo','eleId','offset','length','dtd')}
        if (params['rcpNo']!=receipt or any(not re.fullmatch(r'\d{1,14}',params[k])
                for k in ('dcmNo','eleId','offset','length')) or not re.fullmatch(r'dart\d+\.xsd',params['dtd'])):
            break
        table=c.get(DART+urlencode(params),2_000_000).decode('utf-8')
        if '세부변동내역' not in re.sub(r'\s+','',table):
            break
        return table,sorted(related)
    raise Unavailable('공시 세부변동내역 미확인')


def public_trades(html,day):
    """Verify before, signed change and after on the same explicitly labelled market row."""
    out=[]
    seen=False
    for row in re.findall(r'<TR\b[^>]*>(.*?)</TR>',html,re.I|re.S):
        cells=[re.sub(r'\s+','',news.plain(v)) for v in re.findall(r'<TD\b[^>]*>(.*?)</TD>',row,re.I|re.S)]
        if not cells or not re.search(r'장내매[수도]',cells[0]):
            continue
        if len(cells)<6:
            raise Unavailable('주식수 열 누락')
        date_match=re.fullmatch(r'(20\d\d)[년./-](\d{1,2})[월./-](\d{1,2})일?',cells[1])
        if not date_match:
            raise Unavailable('변동일 확인 필요')
        seen=True
        d=date(*map(int,date_match.groups()))
        if d>day:
            raise Unavailable('공시 후 변동일')
        if d<day-timedelta(days=183):
            continue
        # A dash in a pre/post quantity is accepted only if independently reconciled.
        nums=[v.replace(',','').replace('−','-') for v in cells[3:6]]
        if not all(re.fullmatch(r'[-+]?\d+|-',v) for v in nums) or nums[1]=='-':
            raise Unavailable('거래 수량 확인 필요')
        before,change,after=[int(v) if v!='-' else 0 for v in nums]
        delta=abs(change)*(1 if '장내매수' in cells[0] else -1)
        if not delta or min(before,after)<0 or before+delta!=after or change<0<delta:
            raise Unavailable('장내거래 전후 주식수 불일치')
        out.append([d.isoformat(),delta])
    if not seen and re.search(r'장내매[수도]',re.sub(r'\s+','',news.plain(html))):
        raise Unavailable('공시 거래 원문 확인 필요')
    return out


def insider_evidence(c,stock,day,active):
    """Cache verified public rows by immutable receipt. Never turn partial coverage into a vote."""
    code=stock['symbol']
    recent=c.table('dart/allFilings/byCode/'+code[:2]+'_recent','stock_code',code)
    receipts={}
    corrected=set()
    for record in recent:
        title=re.sub(r'\s+','',record['report_nm'])
        if '임원' not in title or '특정증권등소유상황보고서' not in title:
            continue
        when=research.iso(record['rcept_dt'])
        if not day-timedelta(days=183)<=when<=day:
            continue
        receipt=record['rcept_no']
        if ('철회' in title or not re.fullmatch(r'\d{14}',receipt)
                or research.iso(receipt[:8])>when or record['stock_code']!=code):
            raise Unavailable('정정 공시 또는 공시 식별자 대조 필요')
        if '정정' in title:
            corrected.add(receipt)
        receipts[receipt]=record['corp_name']
    if not receipts:
        raise Unavailable('183일간 확인 가능한 임원 지분 공시 없음')
    folder=c.folder/'week-disclosures'/code
    folder.mkdir(parents=True,exist_ok=True,mode=0o700)
    trades=[]
    links=[]
    replaced=set()
    reads=0
    for receipt,name in sorted(receipts.items(),reverse=True):
        if receipt in replaced:
            continue
        if not active():
            raise Unavailable('조회 중지')
        dest=folder/(receipt+'.json')
        if dest.exists():
            entry=json.loads(dest.read_text())
        else:
            if reads>=12:
                raise Unavailable('임원 지분 공시 순차 확인 중')
            reads+=1
            watch.emit('source','지분 공시 '+receipt,'장내매매 전후 수량을 대조해 내부자 순매수·순매도를 구분합니다.',source='DART',state='start')
            table,family=transaction_section(c,receipt,name)
            entry=dict(rows=public_trades(table,day),family=family)
            with tempfile.NamedTemporaryFile('w',dir=folder,delete=False) as tmp:
                json.dump(entry,tmp)
            os.replace(tmp.name,dest)
        family=set(entry['family'])
        if receipt in corrected:
            if receipt not in family or not any(x<receipt for x in family):
                raise Unavailable('정정 공시와 원 공시 대조 필요')
            replaced.update(x for x in family if x<receipt)
        if any(x>receipt and x[:8]<=day.strftime('%Y%m%d') for x in family):
            raise Unavailable('후속 정정 공시 대조 필요')
        for stamp,qty in entry['rows']:
            if day-timedelta(days=183)<=date.fromisoformat(stamp)<=day and type(qty) is int and qty:
                trades.append((stamp,qty))
                if receipt not in links:
                    links.append(receipt)
    direction,detail=disclosures.net_insiders(trades)
    return direction,detail,links


def related_reports(cache,stock,now):
    """Issuer-specific, first-party Korean RSS summaries. No aggregation-site text."""
    feeds=[('한국경제','https://www.hankyung.com/feed/it'),
           ('한국경제','https://www.hankyung.com/feed/finance'),
           ('연합뉴스','https://www.yna.co.kr/rss/industry.xml')]
    if stock['symbol']=='000660':
        feeds.append(('기업 IR','https://news.skhynix.co.kr/feed/'))
    def get(pair):
        source,url=pair
        try:
            watch.emit('news',source+' · '+stock['name'],'국내 기사와 기업 발표에서 유동성 관련 소식을 교차 확인합니다.',source=source,state='start')
            raw=sources.Client(cache,{}).get(url,4_000_000)
            rows=news.parse(raw,source,stock['symbol'],stock['name'],now,source=='기업 IR')
            if stock['symbol']=='064400':
                rows+=news.parse(raw,source,stock['symbol'],'LG CNS',now,False)
            watch.emit('news',source+' · '+stock['name'],'제목과 제공된 원문·요약을 종목명과 비교합니다.',f'관련 자료 {len(rows)}건',source=source,
                       titles=[[r['title'][:160],str(r.get('date',''))[:10],(r.get('risk') or '')[:60]] for r in rows[:4]])
            return rows
        except Exception:
            watch.emit('news',source+' · '+stock['name'],'국내 피드 응답을 확인합니다.','해당 피드 조회 실패',source=source,state='wait')
            return []
    with ThreadPoolExecutor(max_workers=3) as pool:
        return [item for rows in pool.map(watch.worker(get),feeds) for item in rows]


@watch.passive
def filed(stock):
    """Show the figures that were actually collected. Missing ones are left out."""
    r=stock['research']
    figures=[label+' '+form.format(r[k]) for label,k,form in (('매출 성장','salesGrowth','{:+.1f}%'),
             ('순이익 성장','profitGrowth','{:+.1f}%'),('ROE','roe','{:.1f}%')) if type(r.get(k)) in (int,float)]
    notes=[[str(v['text'])[:160],'',''] for _,v in sorted(r.get('notes',{}).items()) if (v.get('text') or '').strip(' -·')]
    watch.emit('source','사업보고서 · 재무제표 확인','수집한 실적을 투자 원칙과 신경망 입력값에 사용합니다.',
               ' · '.join(figures) or '성장률 확인 불가',source='DartLab',titles=notes[:4])


def analyze(cache,s,stock,active):
    day=date.fromisoformat(s['day'])
    c=sources.Client(cache,{})
    c.sec=sec.Sec(cache)
    c.prices=market.Prices(cache)
    auto=stock['auto']
    asof=stock['bars'][-1][0]
    if (auto.get('day'),auto.get('bar'))!=(s['day'],asof) or auto.get('status')!='done':
        stock['auto']=auto=dict(status='waiting',day=s['day'],bar=asof)
        watch.emit('source','사업보고서 · 매출 · 순이익 · 영업현금흐름','전년 동기 실적과 현금 창출력으로 재무 상태와 가치평가 근거를 확인합니다.',source='DartLab',state='start')
        result=research.collect(c,stock,s['day'],public_close=market.price_url(stock['ticker']))
        json.dumps(result,allow_nan=False)
        stock.update(research=result['research'],dossier=result['dossier'])
        outlook.preserve_forecasts(stock)
        auto['status']='done'
        filed(stock)
    else:
        watch.emit('source','기존 분석 자료 재사용','평가 기준일과 종가 날짜가 같아 저장된 공시와 재무자료를 사용합니다.',asof,source='로컬 저장본')
    r=stock['research']
    if stock['market']=='KR' and not r.get('insider') and r.get('band') and '5' in r['notes']:
        try:
            side,desc,links=insider_evidence(c,stock,day,active)
            r['insider']=side
            auto['evidence']=links
            auto.pop('issue',None)
            r['notes']['5']['text']+=' · '+desc
            research.synthesis(r,stock['price'],r['notes'],r['notes']['4']['url'])
        except Unavailable as exc:
            auto['issue']=str(exc)
    league.analyze(stock,s['day'])
    watch.indicators(stock)
    if active() and (stock['analysis']['buy'] or any(stock['symbol'] in f['positions'] for f in s['flies'])):
        now=toss.now()
        extra=related_reports(cache,stock,now) if stock['market']=='KR' else []
        stock['feed']=news.collect(cache,stock,now,additional=extra)
        watch.emit('news','현금흐름 위협 보도','기업에 직접 관련된 위험 표현과 최근 7일의 보도 범위를 확인합니다.',
                   f"최근 출처 {stock['feed'].get('coverage',0)}곳 · "+stock['feed']['risk'])
