"""Four-year display scenarios and point-in-time quarterly earnings comparisons."""
import re
from statistics import median
from . import rules
from .fundamentals import trailing, growth


def number(x):
    return round(x,5) if x is not None else None


def quarter(periods,y,q,key):
    try:
        v=periods[y,q][key]
        return v if q==1 else v-periods[y,q-1][key]
    except (KeyError,TypeError):
        return None


def target_period(y,q):
    return (y+1,1) if q==4 else (y,q+1)


def quarterly(periods,day):
    y,q=max(periods)
    ny,nq=target_period(y,q)
    actuals=[]
    for a,b in sorted(periods,reverse=True)[:8]:
        actuals.append(dict(year=a,q=b,filed=periods[a,b]['filed'],
            **{field:quarter(periods,a,b,field) for field in ('sales','profit')}))
    projection=dict(year=ny,q=nq,asof=day.isoformat(),filed=periods[y,q]['filed'])
    for key in ('sales','profit'):
        # Project from the same seasonal quarter using only reported YoY changes.
        changes=[]
        for a,b in sorted(periods,reverse=True)[:4]:
            latest,prior=quarter(periods,a,b,key),quarter(periods,a-1,b,key)
            if prior and latest is not None:
                changes.append(growth(latest,prior))
        basis=quarter(periods,ny-1,nq,key)
        if changes and basis is not None:
            speed=max(-30,min(30,median(changes)))
            projection[key]=number(basis+abs(basis)*speed/100)
    return dict(quarterly=actuals,next=projection)


def depreciation(c,key,periods):
    current=periods[max(periods)]
    if 'da' in current:
        return
    needed={p['receipt']:p for p in list(periods.values())[-9:]}
    rows=c.table('dart/panel/'+key,None,None,['sectionLeaf','rceptNo','contentRaw'])
    pattern=re.compile(r'<TE\b([^>]*\bACODE="ifrs-full_AdjustmentsFor(Depreciation|Amortisation)Expense"[^>]*)>([\d,]+)</TE>',re.I)
    for row in rows:
        p=needed.get(row['rceptNo'])
        if not p or '주석' not in row['sectionLeaf'] or ('연결' in row['sectionLeaf'])!=(p['scope']=='CFS'):
            continue
        for attrs,tag,raw in pattern.findall(row['contentRaw'] or ''):
            if not re.search(r'ACONTEXT="CFY'+str(p['year'])+r'd(?:TQA|HYA|FYA|FY|FQ)(?:_|")',attrs):
                continue
            units=re.search(r'ADECIMAL="(-?\d+)"',attrs)
            if units and -9<=int(units[1])<=0:
                name='depreciation' if tag.lower()=='depreciation' else 'amortization'
                p[name]=int(raw.replace(',',''))*10**(-int(units[1]))
    for p in periods.values():
        if 'depreciation' in p and 'amortization' in p:
            p['da']=p['depreciation']+p['amortization']


def annual_trend(periods,key):
    y,q=max(periods)
    seq=[periods.get((a,4),{}).get(key) for a in range(y-5,y+int(q==4))]
    rates=[growth(z,v) for v,z in zip(seq,seq[1:]) if v and z and v>0 and z>0]
    return max(-15,min(15,median(rates))) if rates else None


def project(periods,day,price,snapshot,r,market):
    y,q=max(periods)
    cur=periods[y,q]
    def ttm(key):
        try:
            return trailing(periods,y,q,key)
        except KeyError:
            return None
    share=cur.get('outstanding') or cur.get('diluted')
    basis='기말 주식수' if cur.get('outstanding') else '희석 가중평균 주식수'
    if not share and snapshot.get('marketCap') and snapshot.get('current'):
        share=snapshot['marketCap']/snapshot['current']
        basis='시가총액 ÷ 동일 시점 주가로 추정한 주식수'
    equity=cur.get('owners',cur.get('equity'))
    op=ttm('operating')
    da=ttm('da')
    note=''
    if op is None and market=='US':
        # Only a display estimate. Derive the two trailing values on the same fiscal windows.
        before,other=ttm('beforeTax'),ttm('nonOperatingIncome')
        if before is not None and other is not None:
            op=before-other
            note='영업이익 공시 항목이 없어 최근 12개월 세전이익에서 순영업외이익을 뺀 근사치를 사용했습니다. '
    if da is None and cur.get('da') is not None:
        da=cur['da']*4/q
        note+='상각비는 누적 수치를 연환산했습니다.'
    ebitda=op+da if op is not None and da is not None else None
    debt=None
    if any(k in cur for k in ('longDebt','currentDebt','totalDebt','shortDebt','bonds')):
        debt=cur.get('shortDebt',0)+cur.get('bonds',0)+cur.get('totalDebt',cur.get('longDebt',0)+cur.get('currentDebt',0))
    if market=='US' and 'debtCurrentTotal' in cur and 'longDebt' in cur:
        # DebtCurrent includes short-term borrowings and current maturities. Count each once.
        debt=cur['debtCurrentTotal']+cur['longDebt']
    ev=price*share+debt-cur['cash'] if price and share and debt is not None and 'cash' in cur else None
    sales=ttm('sales')
    rate=r.get('growth')
    g_sales=annual_trend(periods,'sales')
    g_book=annual_trend(periods,'equity')
    predictions=[]
    def apply(x,g,h):
        if x is not None and g is not None:
            return x*(1+g/100)**h
    for i in range(4):
        year=day.year+1+i
        h=year-y+(4-q)/4
        eps=apply(ttm('eps'),rate,h)
        if r.get('method')=='PER' and r.get('forward'):
            eps=r['forward'][i] if i<3 else apply(r['forward'][2],rate,1)
        projected=apply(ebitda,g_sales,h)
        predictions.append(dict(year=year,eps=number(eps),bps=number(apply(equity/share if equity and share else None,g_book,h)),
            sps=number(apply(sales/share if sales and share else None,g_sales,h)),
            ev=number(ev/projected if ev and projected and projected>0 else None),
            ebitda=number(projected)))
    return dict(rows=predictions,displayRevision=2,share=number(share),shareBasis=basis if share else '미확인',enterprise=number(ev),
                gSales=number(g_sales),gBook=number(g_book),gEPS=number(rate),daNote=note,
                anchor=cur['filed'],**quarterly(periods,day))


def enrich(c,market,key,periods,day,r,price,snapshot):
    if market=='KR' and not periods[max(periods)].get('da'):
        c.optional('상각비 주석',depreciation,c,key,periods)
    return project(periods,day,price,snapshot,r,market)


def fair(stock):
    """The 4th scenario never feeds back into the independently tested three-year gate."""
    r=stock.get('research') or {}
    outlook=stock.get('dossier',{}).get('outlook') or {}
    result=dict(outlook)
    result['rows']=[dict(row) for row in outlook.get('rows',[])]
    v=stock['analysis'].get('valuation')
    method=r.get('method')
    if not result['rows']:
        if not v:
            return result
        # When a user supplies an approved three-year model, use just its driver.
        field={'PER':'eps','PSR':'sps','PBR':'bps','EV/EBITDA':'ebitda'}[method]
        rate=max(-15,min(15,float(r['growth'])))
        path=v['forward']+[v['forward'][2]*(1+rate/100)]
        result.update(manual=True,extensionRate=rate,anchor=r.get('asof'))
        for i,x in enumerate(path):
            row={'year':int(v['year'])+i+1,field:number(x)}
            if method=='EV/EBITDA':
                n=min(2,i)
                claims=rules.series(r['netClaims'])[n]
                shares=rules.series(r['shares'])[n]
                row.update(ev=number((stock['price']*shares+claims)/x),shares=shares,claims=claims)
            result['rows'].append(row)
    if v:
        band=v['band']
        how=v['how']
        verified=True
    elif method=='PER' and r.get('band') and r.get('peers'):
        band=rules.series(r['band'])
        how='비교사 선행 PER 중앙값과 ±20% 범위'
        verified=False
    elif method=='PER' and r.get('peers'):
        mid=median(rules.series(r['peers']))
        band=[mid*.8,mid,mid*1.2]
        how='비교사 선행 PER 중앙값의 ±20% 참고 범위'
        verified=False
    elif outlook.get('referencePE') and method=='PER':
        mid=outlook['referencePE']
        band=[mid*.8,mid,mid*1.2]
        how=('자사 후행 PER 고정 · 현재 평가 수준을 유지한다는 가정' if outlook.get('selfPE')
             else '동종 비교군 후행 PER 중앙값 고정')+' · ±20% 참고 범위 · '+str(outlook.get('referenceDate',''))
        verified=False
    else:
        return result
    result.update(band=band,method=method,how=how,validated=verified)
    for i,row in enumerate(result['rows']):
        x=row.get({'PER':'eps','PSR':'sps','PBR':'bps','EV/EBITDA':'ebitda'}.get(method))
        if v and i<3:
            row.update(base=v['matrix'][i][1],low=v['matrix'][i][0],high=v['matrix'][i][2],driver=v['forward'][i])
        elif method=='EV/EBITDA' and x and row.get('shares'):
            values=[number((x*b-row['claims'])/row['shares']) for b in band]
            if values[1]>0:
                row.update(low=values[0],base=values[1],high=values[2],driver=x)
        elif x and x>0 and len(band)==3 and method!='EV/EBITDA':
            row.update(low=number(x*band[0]),base=number(x*band[1]),high=number(x*band[2]),driver=x)
    return result


def preserve_forecasts(stock):
    view=stock.get('dossier',{}).get('outlook') or {}
    next_est=view.get('next')
    if not next_est or any(next_est.get(k) is None for k in ('sales','profit')):
        return
    code=f"{next_est['year']}Q{next_est['q']}"
    forecasts=stock.setdefault('forecasts',{})
    # The first estimate is immutable even when the same filing is reprocessed.
    forecasts.setdefault(code,dict(next_est))
    for k in sorted(forecasts)[:-12]:
        forecasts.pop(k,None)

