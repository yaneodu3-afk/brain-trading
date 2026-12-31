"""Watchlist research. Builds an ordinary evidence worksheet, never an order."""
from datetime import date,timedelta
import calendar
import re
from statistics import median, fmean
from xml.etree import ElementTree
from . import rules, outlook, sec as edgar
from .fundamentals import american, korean, measurements, forecast, iso, summary
from .disclosures import analyst_ratings, broker_reports, institutions, kr_insiders, net_insiders, us_insiders
from .sources import HF,Unavailable

FMP_DOC='https://site.financialmodelingprep.com/developer/docs'
DART_VIEW='https://dart.fss.or.kr/dsaf001/main.do?rcpNo='
TOSS_DOC='https://developers.tossinvest.com/'
SECTORS={'Technology':'XLK','Financial Services':'XLF','Healthcare':'XLV',
         'Energy':'XLE','Real Estate':'XLRE','Basic Materials':'XLB','Utilities':'XLU',
         'Industrials':'XLI','Consumer Cyclical':'XLY','Consumer Defensive':'XLP',
         'Communication Services':'XLC'}


def clean(s,length=180):
    return ' '.join(str(s or '').split())[:length]


def filings(c,key,corp,day):
    rows=c.optional('DART 공시 목록',c.table,'dart/allFilings/byCode/'+key[:2]+'_recent','stock_code',key) or []
    announcements={r['rcept_no']:clean(r['report_nm']) for r in rows if iso(r['rcept_dt'])<=day}
    if re.fullmatch(r'\d{8}',corp or ''):
        xml=c.optional('DART RSS',c.get,'https://dart.fss.or.kr/api/companyRSS.xml?crpCd='+corp,1_000_000)
        if xml:
            for node in ElementTree.fromstring(xml).iter('item'):
                rid=re.search(r'rcpNo=(\d{14})',node.findtext('link',''))
                if rid and iso(rid[1][:8])<=day:
                    announcements[rid[1]]=clean(node.findtext('title','').split(' - ')[-1])
    return [dict(date=iso(k[:8]).isoformat(),title=announcements[k],url=DART_VIEW+k)
            for k in sorted(announcements,reverse=True)[:8]]


def filings_ready(c):
    return bool(getattr(c,'sec',None)) and c.sec.ready()


def fund_closes(c,ticker,start,day):
    if getattr(c,'prices',None):   # The S&P 500 fund stands in for the index, on the same public closes as every other price here.
        bars=c.prices.get('SPY' if ticker=='^GSPC' else ticker)['bars']
        return {iso(b[0]):b[1] for b in bars if start-timedelta(days=8)<=iso(b[0])<=day}
    rows=c.fmp('historical-price-eod/full',symbol=ticker,
               **{'from':(start-timedelta(days=8)).isoformat(),'to':day.isoformat()})
    return {iso(r['date']):rules.number(r['close']) for r in rows
            if r.get('symbol')==ticker and r.get('close') and iso(r['date'])<=day}


def sector_performance(c,industry,day):
    etf=SECTORS.get(industry)
    if not etf:
        raise Unavailable('섹터 ETF 미확인')
    month=(day.month-4)%12+1
    year=day.year-int(day.month<=3)
    start=date(year,month,min(day.day,calendar.monthrange(year,month)[1]))
    prices={}
    for ticker in list(SECTORS.values())+['^GSPC']:
        prices[ticker]=fund_closes(c,ticker,start,day)
    common=sorted(set.intersection(*(set(p) for p in prices.values())))
    if not common or common[0]>start or (day-common[-1]).days>7 or len(common)<45:
        raise Unavailable('섹터·지수 공통 기준일 미확인')
    first=max(d for d in common if d<=start)
    last=common[-1]
    def change(t,d):
        return round((prices[t][last]/prices[t][d]-1)*100,4)
    order=sorted(SECTORS.values(),key=lambda t:-change(t,first))
    relation='주도' if etf==order[0] else ('추격' if etf==order[1] and
        change(etf,common[-21])>change(order[0],common[-21]) else '기타')
    out=dict(sector=change(etf,first),sp=change('^GSPC',first),leader=relation)
    return out,(f"{first} ~ {last} · {industry} {etf} {out['sector']:+.2f}% · S&P 500 {out['sp']:+.2f}% · "
                f"섹터 ETF 11개 중 {order.index(etf)+1}위. 1위는 주도, 2위가 최근 20거래일 동안 1위보다 강하면 추격으로 추정합니다.")


def bars_for(c,key,day):
    raw=c.fmp('historical-price-eod/full',symbol=key,
              **{'from':(day-timedelta(days=2400)).isoformat(),'to':day.isoformat()})
    return sorted([[iso(r['date']).isoformat()]+[rules.number(r[k]) for k in ('close','high','low','volume')]
                   for r in raw if r.get('symbol')==key and iso(r['date'])<=day])


def history_multiple(periods,bars):
    # Compute each past forward multiple with the same EPS model and only filings
    # that were available on the date of its observation.
    values=[]
    for y,q in sorted((k for k in periods if k[1]==4),reverse=True)[:5]:
        p=periods[y,q]
        known={k:v for k,v in periods.items() if v['filed']<=p['filed']}
        obs=[b[1] for b in bars if b[0]<=p['filed']]
        if not obs:
            return None
        try:
            est=forecast(known,y)['forward'][0]
        except Unavailable:
            return None
        values.append(obs[-1]/est)
    if len(values)==5:
        return round(fmean(values),4)


def quotes(c,market,day):
    rows=c.table(('dart' if market=='KR' else 'edgar')+'/scan/valuation')
    return {r['stockCode']:r for r in rows if r.get('snapshotAt') and
            0<=(day-iso(r['snapshotAt'])).days<=7 and r.get('current') and r['current']>0}


def sec_peers(c,key,companies,values):
    """The largest listed filers that SEC puts in the same industry, widening the code only when there are too few."""
    big=sorted((k for k in values if k in companies and companies[k].get('is_exchange_listed')),
               key=lambda k:-(values[k].get('marketCap') or 0))[:800]
    codes=c.sec.industries({companies[k]['cik'] for k in [*big,key]})
    mine=codes.get(companies[key]['cik'],[''])[0]
    if not mine:
        raise Unavailable('SEC 업종 미확인')
    for size in (4,3):
        same=[k for k in big if k!=key and companies[k]['cik']!=companies[key]['cik']
              and codes.get(companies[k]['cik'],[''])[0][:size]==mine[:size]]
        if len(same)>=7:
            break
    return same


def peer_group(c,market,key,day,companies,values):
    if market=='KR':
        industry=companies[key]['업종']
        if not industry:
            return []
        peers=[k for k,x in companies.items() if x['업종']==industry and k in values]
    else:
        peers=(sec_peers(c,key,companies,values) if getattr(c,'sec',None) and not c.keys.get('FMP_API_KEY') else
               [r['symbol'] for r in c.fmp('stock-peers',symbol=key) if r.get('symbol') in companies])
    ranked=sorted(set(peers).intersection(values)-{key},key=lambda k:(-(values[k].get('marketCap') or 0),k))
    out=[]
    for ticker in ranked[:9]:
        if not rules.symbol_ok(market,ticker):
            continue
        try:
            rows=statements(c,market,ticker,companies,day)
            pred=forecast(rows,day.year)
            out.append(dict(symbol=ticker,per=round(values[ticker]['current']/pred['forward'][0],4),
                            growth=pred['growth'],filed=rows[max(rows)]['filed'],priceDate=iso(values[ticker]['snapshotAt']).isoformat()))
        except (Unavailable,KeyError,TypeError,ValueError):
            continue
        if len(out)==5:
            break
    return out


def statements(c,market,key,companies,day):
    if market=='KR':
        return korean(c.table('dart/finance/'+key,'stock_code',key),day)
    cik=companies[key]['cik']
    rows=c.table('edgar/finance/'+cik,'cik',cik)
    if filings_ready(c):
        latest=max((r['accn'] for r in rows if r['form'] in ('10-K','10-Q')),default='')
        named={r['tag'] for r in rows if r['accn']==latest}
        if not {'NetIncomeLoss','StockholdersEquity'}<=named:
            extra=c.optional('SEC 재무 원문',c.sec.facts,cik)
            rows=edgar.complete(rows,extra) if extra else rows
    return american(rows,day)


def business(c,key,cur,meta,day):
    if meta.get('주요제품'):
        text=clean(meta['주요제품'])
        products=c.optional('부문 매출',c.table,'dart/scan/salesByProduct','stockCode',key) or []
        for p in products:
            if p.get('segments') and p['period']<=f"{cur['year']}Q{cur['quarter']}":
                text+=' · '+p['period']+' '+p['segments']
                break
        return text
    return ''


def executives(c,key,day):
    rows=c.table('dart/report/'+key,'apiType','executive',['nm','ofcps','chrg_job','main_career','rcept_no'])
    rows=[r for r in rows if r['rcept_no'] and iso(r['rcept_no'][:8])<=day and r['nm']]
    if rows:
        last=max(r['rcept_no'] for r in rows)
        managers=sorted([r for r in rows if r['rcept_no']==last],key=lambda r:'대표이사' not in str(r['chrg_job']))
        return ' / '.join(f"{r['nm']} {r['ofcps']} · {clean(r['chrg_job'],60)} · {clean(r['main_career'],95)}"
                          for r in managers[:2]),DART_VIEW+last


def us_profile(c,key,periods,day):
    annual=[v for (y,q),v in periods.items() if q==4]
    if not annual:
        return ''
    rid=annual[-1]['receipt']
    rows=c.table('edgar/panel/'+key,'rceptNo',rid,['sectionLeaf','contentRaw','leafType'])
    content=[clean(r['contentRaw'],1600) for r in rows if r['leafType']=='text'
             and re.search(r'Item\s+1\.\s+Business',r['sectionLeaf'],re.I)]
    text=next((t for t in content if len(t)>70 and 'forward-looking' not in t.lower()
               and 'item 1 of' not in t.lower()),'')
    results=[text[:240]] if text else []
    segments=c.optional('SEC 부문 매출',c.table,'edgar/scan/report/segments','stockCode',key) or []
    rows=[r for r in segments if r.get('flow')=='Y' and r.get('revenue') and int(r['year'])<=day.year]
    if rows:
        period=max(r['period'] for r in rows)
        top=sorted([r for r in rows if r['period']==period],key=lambda r:-r['revenue'])[:3]
        results.append(period+' 연간 매출 상위 · '+', '.join(f"{r['segment']} \u0024{r['revenue']/1e6:,.0f}M" for r in top))
    return ' / '.join(results)


def us_executives(c,key,day):
    rows=[r for r in c.table('edgar/scan/report/execPayIndividual','stockCode',key)
          if r['year'] and int(r['year'])<day.year and r['totalPay'] is not None and r['title']]
    if not rows:
        return ''
    y=max(r['year'] for r in rows)
    top=sorted([r for r in rows if r['year']==y],key=lambda r:-r['totalPay'])[:3]
    return y+'년 경영진 보상 · '+' / '.join(f"{r['name']} ({clean(r['title'],65)}) \u0024{r['totalPay']:,.0f}" for r in top)


def trade_notes(r,market,price,bars,note,url):
    if not bars:
        return
    t=rules.chart(bars)
    text=f"{bars[-1][0]} · 수정 일봉 {len(bars)}개 · 60거래일 수익률 {t['returns'][3]*100:+.2f}% · 거래량 {t['volume']:.2f}배"
    if market=='KR':
        turnover=median(b[1]*b[4] for b in bars[-20:])
        r['liquid']='충족' if turnover>0 and bars[-1][4]>0 else '보류'
        text+=f" · 20일 거래대금 중앙값 약 {turnover/1e8:,.1f}억원"
    note(6,text,url)


def synthesis(r,price,notes,source):
    # Only emit a machine verdict when the underlying data is actually present.
    required=('salesGrowth','profitGrowth','cfo','capex','finance','roe','forward','band','insider','liquid','liabilities','assets')
    if not all(k in r for k in required) or not price or not all(str(n) in notes for n in range(1,8)):
        return
    base=r['forward'][0]*r['band'][1]
    fcf=r['cfo']-r['capex']
    r['limit']=int(base*.9)
    r['reasons']=f"동기 매출 {r['salesGrowth']:+.1f}% · 순익 {r['profitGrowth']:+.1f}%\n최근 12개월 ROE {r['roe']:.1f}% · 누적 FCF {fcf/1e8:,.0f}억원\n동종사 기준가 {base:,.0f}원 · 진입 한도 {r['limit']:,}원"
    r['risks']=f"보수 시나리오 {r['forward'][0]*r['band'][0]:,.0f}원까지 변동 가능\n내부자 순거래 {r['insider']} · 공시 시차\n성장률과 비교사 배수에 따라 적정가 변동"
    r['thesis']='최근 공시 누적 영업현금흐름이 0원 이하이면서 전년 동기 매출이 10% 이상 감소'
    broken=r['cfo']<=0 and r['salesGrowth']<=-10
    r['broken']='훼손' if broken else '유지'
    r['verdict']='보유 재검토' if broken or r['finance']=='위험' else (
        '매수 검토' if r['finance']=='양호' and fcf>0 and r['liquid']=='충족' and price<=r['limit'] else '관망')
    notes['8']=dict(text=f"자동 의견 · {r['verdict']} · 기준가에서 10% 할인한 진입 상한. "+r['reasons'].replace('\n',' / '),url=source)


def collect(c,stock,day_text,broker_quotes=False,public_close=None):
    """This function works on an isolated copy. No state or order API is reachable here."""
    day=iso(day_text)
    key,market=stock['symbol'],stock['market']
    kr=market=='KR'
    if not rules.symbol_ok(market,key):
        raise Unavailable('종목 코드 확인 필요')
    notes,links,opinions={},[],[]
    r=dict(notes=notes,asof=day_text,review=(day+timedelta(days=1)).isoformat())
    def note(n,text,url):
        if text:
            notes[str(n)]=dict(text=text,url=url)
    ask=c.optional
    meta_rows=c.table('metadata/corpList' if kr else 'edgar/tickers/tickers')
    companies={row['종목코드' if kr else 'ticker']:row for row in meta_rows}
    if key not in companies:
        raise Unavailable('종목과 공시 법인 매칭 실패')
    meta=companies[key]
    name=meta['회사명' if kr else 'title']
    periods=statements(c,market,key,companies,day)
    cur=periods[max(periods)]
    if kr:
        source=DART_VIEW+cur['receipt']
    else:
        def sec(row):
            return f"https://www.sec.gov/Archives/edgar/data/{int(meta['cik'])}/{row['receipt'].replace('-','')}/"
        source=sec(cur)
    r.update(measurements(periods,market))
    r['basis']=f"자동 수집 · {cur['scope']} · {rules.CURRENCY[market]} · {cur['filed']} 제출 · DartLab 가공"
    note(4,summary(periods,market),source)
    prices=ask('공개 가격',quotes,c,market,day) or {}
    snapshot=prices.get(key,{})
    price=stock.get('price') if broker_quotes or public_close else snapshot.get('current',0)
    bars=stock['bars'] if broker_quotes or public_close else []
    price_source='토스증권' if broker_quotes else 'DartLab'
    quote_date=day_text if broker_quotes else (iso(snapshot['snapshotAt']).isoformat() if snapshot else '')
    price_url=TOSS_DOC
    if public_close:
        price_source,price_url,quote_date='Yahoo Finance',public_close,bars[-1][0]
    histbars=[]
    if not kr and c.keys.get('FMP_API_KEY'):
        histbars=ask('미국 수정 일봉',bars_for,c,key,day) or []
        if histbars and not broker_quotes and not public_close:
            bars=histbars[-260:]
            quote_date,price=bars[-1][:2]
            price_source='FMP'
            price_url=FMP_DOC+'/stable/historical-price-eod-full'
    if bars:
        ask('차트',trade_notes,r,market,price,bars,note,price_url)
    else:
        c.errors.append('수정 일봉 · 토스 시세 연결 필요' if kr else '수정 일봉 · 토스 또는 FMP 연결 필요')
    if kr:
        profile=ask('주요 제품',business,c,key,cur,meta,day)
        note(1,profile,HF+'/tree/main/metadata')
        execs=ask('경영진',executives,c,key,day)
        if execs:
            note(2,*execs)
        links=ask('공시 원문',filings,c,key,cur.get('corp'),day) or []
        if links and profile:
            events=' / '.join(row['date']+' '+row['title'] for row in links[:3])
            note(7,events+' · '+profile[:110]+' · 지분공시 제목만으로 매매 방향을 정하지 않습니다.',links[0]['url'])
        opinions=ask('리포트',broker_reports,c,key,day) or []
        insider=ask('장내거래 원문',kr_insiders,c,cur.get('corp'),day)
    else:
        links=[dict(date=row['filed'],title=('10-K' if q==4 else '10-Q')+f' · FY{y} Q{q}',url=sec(row))
               for (y,q),row in sorted(periods.items(),reverse=True)[:8]]
        annual=next((row for row in links if row['title'].startswith('10-K')),None)
        note(1,ask('사업 부문',us_profile,c,key,periods,day),annual['url'] if annual else source)
        note(2,ask('경영진',us_executives,c,key,day),HF+'/tree/main/edgar/scan/report')
        if c.keys.get('FMP_API_KEY'):
            profile=ask('섹터',c.fmp,'profile',symbol=key)
            industry=next((x.get('sector') for x in profile or [] if x.get('symbol')==key),None)
            sector=ask('섹터 수익률',sector_performance,c,industry,day)
            if sector:
                r.update(sector[0])
                note(3,sector[1],FMP_DOC+'/stable/index-historical-price-eod-full')
            opinions=ask('TipRanks',analyst_ratings,c,key,day) or []
            if opinions:
                r['analysts']='\n'.join(f"{o['rating']},{o['opinion']},{o['target']}" for o in opinions)
                note(7,f"전문가 식별자와 별점 대조 완료 · 4점 이상 {len(opinions)}명 · 1인당 최신 의견 1건",
                     'https://site.financialmodelingprep.com/datasets/analyst-ratings-tipranks')
            holders=ask('기관 13F',institutions,c,key,day)
            if holders:
                r.update(holders[0])
                note(9,holders[1],FMP_DOC)
            insider=ask('내부자 거래',us_insiders,c,key,day)
        else:
            insider=industry=None
            if filings_ready(c):
                found=ask('SEC 업종',c.sec.industries,[meta['cik']]) or {}
                code,label=found.get(meta['cik'],['',''])
                industry=edgar.sector_of(code) if code else None
                sector=ask('섹터 수익률',sector_performance,c,industry,day)
                if sector:
                    r.update(sector[0])
                    note(3,f"SEC 업종 {code} {label} · "+sector[1].replace('S&P 500','S&P 500 ETF(SPY)'),
                         f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={meta['cik']}&type=10-K")
                insider=ask('내부자 거래',lambda:net_insiders(c.sec.insiders(meta['cik'],day)))
            c.errors.append('전문가 의견·기관 보유 자료 대기')
    if insider:
        r['insider']=insider[0]
        if not kr:
            note(8,insider[1]+' · P/S 코드만 집계',FMP_DOC if c.keys.get('FMP_API_KEY') else
                 f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={meta['cik']}&type=4")
    model=ask('3년 전망',forecast,periods,day.year)
    peers=[]
    if model:
        r.update(model)
        if price and price>0:
            r['own']=round(price/r['forward'][0],4)
        if kr or c.keys.get('FMP_API_KEY') or filings_ready(c):
            peers=ask('동종사',peer_group,c,market,key,day,companies,prices) or []
        mult=[p['per'] for p in peers]
        if mult:
            r['peers']=mult
        desc=' / '.join(f"{p['symbol']} {p['per']:.2f}배" for p in peers)
        if kr and len(peers)>=3:
            mid=median(mult)
            r['band']=[round(mid*.8,4),mid,round(mid*1.2,4)]
            note(3,f"{meta['업종']} · 비교사 선행 PER {desc}. 성장률 추정 중앙값 {median(p['growth'] for p in peers):.1f}%. 자사와 사업 구성이 다를 수 있습니다.",HF+'/tree/main/dart/finance')
        elif not kr and len(peers)==5:
            r['sectorMultiple']=median(mult)
            # Internal relative grade, not a rating from a research firm.
            better=sum(p['growth']<model['growth'] for p in peers)
            r['grade']=['D','C','B-','B','B+','A'][better]
            hist=ask('5년 평균 배수',history_multiple,periods,histbars)
            if hist:
                r['history']=hist
        text=(f"자체 PER 모형 · {day.year+1}~{day.year+3}년 추정 EPS "+
              ' / '.join(f'{x:,.2f}' for x in model['forward'])+
              f" · 최근 12개월 희석 EPS에 과거 연간 증가율 중앙값 적용(±15% 한도) · 적용 {model['growth']:+.2f}%.")
        if kr and r.get('band'):
            text+=' 비교사 중앙값에 ±20% 시나리오 적용.'
        if not kr and r.get('grade'):
            text+=f" 비교사 성장률 순위로 추정한 자체 등급 {r['grade']} · 비교군 중앙값을 섹터 대용치로 사용."
        if kr and insider:
            text+=' '+insider[1]
        note(5,text,source)
        if kr:
            synthesis(r,price,notes,source)
    if not links:
        links=[dict(date=cur['filed'],title='재무제표',url=source)]
    history=[dict(period=f"{y} Q{q}",filed=p['filed'],sales=p.get('sales'),profit=p.get('profit'),
                  cfo=p.get('cfo'),eps=p.get('eps')) for (y,q),p in sorted(periods.items(),reverse=True)[:20]]
    extended=ask('4개년 전망',outlook.enrich,c,market,key,periods,day,r,price,snapshot) or {}
    if not peers and extended and not kr:
        reference(key,prices,extended)
    dossier=dict(sources=links,opinions=opinions,comparables=peers,history=history,outlook=extended,
                 exchange=meta.get('시장구분' if kr else 'exchange'),industry=meta.get('업종') if kr else (
                     industry),
                 priceSource=price_source,priceDate=quote_date,issues=c.errors,asof=day_text)
    return dict(name=name,research=r,price=price or 0,bars=bars,dossier=dossier)



def reference(key,prices,extended):
    # The display fallback does not supply peers or multipliers to the order engine.
    groups=['LLY MRK JNJ ABBV AMGN BMY GILD PFE', 'NVDA AMD INTC AVGO TXN QCOM MU MRVL', 'AAPL DELL HPQ HPE LOGI STX WDC',
            'MSFT ORCL CRM ADBE NOW INTU', 'GOOG GOOGL META PINS SNAP RDDT',
            'AMZN WMT TGT COST EBAY', 'TSLA F GM RIVN LCID']
    basket=next((g.split() for g in groups if key in g.split()),[])
    sample=[dict(symbol=k,per=prices[k]['per']) for k in basket
            if k!=key and not ({k,key}<={'GOOG','GOOGL'}) and (prices.get(k,{}).get('per') or 0)>0][:5]
    if len(sample)>=3:
        extended.update(referencePE=median(x['per'] for x in sample),references=sample,
                        referenceDate=min(str(prices[x['symbol']]['snapshotAt'])[:10] for x in sample))
    elif (prices.get(key,{}).get('per') or 0)>0:
        extended.update(referencePE=prices[key]['per'],selfPE=True,referenceDate=str(prices[key]['snapshotAt'])[:10])
