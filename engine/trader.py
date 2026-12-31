"""Position decisions are distinct from the entry gate. No broker calls in this module."""
import math
from datetime import datetime, timedelta
from statistics import fmean
from . import league, rules, watch


def risk_view(stock,now):
    feed=stock.get('feed') or {}
    try:
        age=now-datetime.fromisoformat(feed['checked'])
        if not timedelta(0)<=age<=timedelta(hours=1):
            return '확인 필요'
    except (KeyError,ValueError,TypeError):
        return '확인 필요'
    return feed.get('risk','확인 필요')


def position(stock,now):
    """Compare standalone quarters, using the original pre-release projection."""
    view=stock.get('dossier',{}).get('outlook') or {}
    records=view.get('quarterly',[])
    risk=risk_view(stock,now)
    state=dict(action='판단 대기',reason='비교할 공시 실적이 부족합니다.',risk=risk,period='',diff={})
    if not records:
        return state
    actual=records[0]
    code=f"{actual['year']}Q{actual['q']}"
    prior=next((r for r in records if r['year']==actual['year']-1 and r['q']==actual['q']),{})
    expected=stock.get('forecasts',{}).get(code,{})
    if expected.get('asof','9999')>=actual['filed']:
        expected={}
    state.update(period=code,filed=actual['filed'],actual=actual,previous=prior,estimate=expected)
    keys=('sales','profit')
    if any(actual.get(k) is None for k in keys):
        return state
    falling=all(prior.get(k) is not None and actual[k]<prior[k] for k in keys)
    if falling and risk=='위험 감지':
        state.update(action='매도',reason='전년 동기 대비 매출·순이익이 모두 줄고 현금흐름 위협 보도가 감지됐습니다.')
        return state
    if any(expected.get(k) is None for k in keys):
        state['reason']='발표 전에 기록한 예상치가 없습니다. 다음 실적을 기다립니다.'
        return state
    diff={k:(actual[k]-expected[k])/abs(expected[k]) if expected[k] else (
            0 if not actual[k] else None) for k in keys}
    state['diff']=diff
    if all(x is not None and abs(x)<=.05+1e-10 for x in diff.values()):
        state.update(action='보유',reason='매출과 순이익이 각각 발표 전 예상치의 ±5% 이내입니다.')
    elif all(x is not None and x>.05+1e-10 for x in diff.values()):
        if risk=='미감지':
            state.update(action='추가매수',reason='매출과 순이익이 모두 예상치를 5% 넘게 웃돌고 수집한 보도에서 현금흐름 위협을 찾지 못했습니다.')
        else:
            state['reason']='실적은 예상을 웃돌지만 현금흐름 뉴스 점검을 통과하지 못했습니다.'
    else:
        state['reason']='실적 신호가 엇갈리거나 매도·추가매수 조건을 모두 충족하지 못했습니다.'
    return state


def short_term(bars):
    """A separate chart observation, never a substitute for the investment policy."""
    if len(bars)<51:
        return None
    close=[x[1] for x in bars]
    avg=fmean(x[4] for x in bars[-21:-1])
    if not avg:
        return None
    support=min(x[3] for x in bars[-21:-1])
    resistance=max(x[2] for x in bars[-21:-1])
    vol=bars[-1][4]/avg
    ma=fmean(close[-5:])
    long=fmean(close[-20:])
    moves=[b-a for a,b in zip(close[-15:-1],close[-14:])]
    total=sum(abs(x) for x in moves)
    rsi=100*sum(max(x,0) for x in moves)/total if total else 50
    signal='관찰'
    if close[-1]>resistance and ma>long and vol>=1.5 and 50<=rsi<75:
        signal='거래량 동반 돌파'
    elif bars[-1][2]>resistance and close[-1]<=resistance:
        signal='돌파 실패 주의'
    elif close[-1]<support and vol>=1:
        signal='지지선 이탈'
    def at(i):
        seq=close[i-14:i+1]
        diff=[b-a for a,b in zip(seq,seq[1:])]
        total=sum(abs(x) for x in diff)
        return 100*sum(max(x,0) for x in diff)/total if total else 50
    div='뚜렷한 다이버전스 없음'
    # Require two confirmed turning points, each with two bars on either side.
    for sign in (1,-1):
        points=[i for i in range(max(14,len(close)-35),len(close)-2)
                if sign*close[i]>max(sign*close[j] for j in (i-2,i-1,i+1,i+2))]
        if len(points)>=2:
            i,j=points[-2:]
            if sign*(close[j]-close[i])>0 and sign*(at(j)-at(i))<0:
                div='하락 다이버전스' if sign==1 else '상승 다이버전스'
    return dict(support=support,resistance=resistance,rsi=rsi,volume=vol,ma=ma,long=long,div=div,
                signal=signal,date=bars[-1][0])


def rank(book,macro,now):
    rows=[]
    for key,x in book['stocks'].items():
        a=x['analysis']
        stock_view=position(x,now)
        voters=[(f,p['score']) for f in league.alive(book) for p in f['plan'] if p['symbol']==key]
        owners=[f for f in book['flies'] if f['positions'].get(key)]
        price=x['price']
        val=a.get('valuation')
        econ=macro.get('exposure',0)
        review=stock_view['action']
        direction='대기'
        reason=stock_view['reason'] if owners else a['action']
        risk=stock_view['risk']
        score=None
        # Investment selection uses only validated values from the existing 8/9-step engine.
        if owners and review=='매도':
            direction='매도'
        elif owners and review!='추가매수':
            direction=review
        elif not a['buy'] or not voters or not val or price<=0 or val['base']<=price:
            reason='매수 원칙 또는 초파리 선정 대기'
        elif x.get('auto',{}).get('status')!='done':
            reason='자동 분석 완료 필요'
        elif risk!='미감지':
            reason='위험 보도 또는 뉴스 자료 부족'
        elif not econ or not macro.get('live'):
            reason='거시 지표 확인 또는 위험 완화 대기'
        else:
            tech=a['tech']
            r=x['research']
            industry=(float(r['sector'])-float(r['sp']))/100 if x['market']=='US' else tech['returns'][3]
            momentum=math.tanh(3*industry)
            quality=math.tanh((float(r['salesGrowth'])+float(r['profitGrowth']))/60)
            margin=1-price/val['base']
            score=round(100*(.35*fmean(v for f,v in voters)+.25*momentum+
                .2*quality+.2*math.tanh(3*margin))*econ/.8,2)
            watch.rank(x,len(voters),momentum,quality,margin,econ,score)
            reason=f"군집 {len(voters)}표 · 안전마진 {margin*100:.1f}% · "+(
                f"섹터 상대 {industry*100:+.1f}%p" if x['market']=='US' else f"60일 등락 {industry*100:+.1f}%")
            direction='추가매수' if owners else '신규매수'
        rows.append(dict(symbol=key,name=x['name'],score=score,action=direction,reason=reason,period=stock_view['period'],
                         held=sum(f['positions'][key] for f in owners),votes=len(voters),risk=risk,
                         complete=a['done'],steps=len(a['steps'])))
    return sorted(rows,key=lambda x:(x['action']=='매도',x['score'] is not None,
                  x['score'] or 0,x['complete']/x['steps']),reverse=True)


def managed_qty(book,key,fly_id):
    quantity=0
    for o in reversed(book['orders']):
        if o['symbol']==key and o['flyId']==fly_id:
            filled=o['filled'] if book.get('mode')=='market_paper' else int(o['filled'])
            if o['side']=='SELL':
                quantity=max(0,quantity-filled)
            elif o.get('automatic'):
                quantity+=filled
    return quantity


def proposal(book,row,auto,macro,order_limit):
    """One eligible order at a time. No old exposure may be sold without the user's authorization."""
    k=row['symbol']
    stock=book['stocks'][k]
    if row['action'] not in ('신규매수','추가매수','매도') or k not in auto['symbols'] or not row['period']:
        return
    if stock.get('auto',{}).get('status')!='done' or not stock.get('bars'):
        return
    if any(o['symbol']==k and o['status'] not in ('FILLED','REJECTED','CANCELED') for o in book['orders']):
        return
    owners=[f for f in book['flies'] if f['positions'].get(k,0)]
    sell=row['action']=='매도'
    if sell:
        f=next((f for f in owners if managed_qty(book,k,f['id'])),None)
    else:
        if row['action']=='추가매수' and not any(managed_qty(book,k,f['id']) for f in owners):
            return
        choices=[(p['score'],f) for f in league.alive(book) for p in f['plan']
                 if p['symbol']==k and (not owners or (f in owners and managed_qty(book,k,f['id'])))]
        f=max(choices,key=lambda pair:pair[0])[1] if choices else None
    if not f:
        return
    if owners:
        # A new release or a new adverse event must postdate entry.
        entry=next((o.get('firstFill') or o['day'] for o in book['orders'] if o['symbol']==k
                    and o['flyId']==f['id'] and o['side']=='BUY' and o.get('automatic') and o['filled']),None)
        if not entry:
            return
        filled=datetime.fromisoformat(entry)
        filed=stock['dossier']['outlook']['quarterly'][0]['filed']
        new_risk=any(e.get('attributed') and datetime.fromisoformat(e['date'])>filled
                     for e in stock.get('feed',{}).get('evidence',[]))
        if filed<=filled.date().isoformat() and not (sell and new_risk):
            return
    for o in book['orders']:
        if o['symbol']!=k or not o.get('automatic') or o.get('period')!=row['period']:
            continue
        if (sell and o['side']=='SELL' and o['flyId']==f['id']) or (not sell and o['side']=='BUY'):
            return
    if sell:
        qty=min(f['positions'][k],managed_qty(book,k,f['id']))
    else:
        if row.get('score') is None or row['score']<=0:
            return
        remaining=auto['budget']-auto['used']
        fx=league.rate(book,stock)
        unit=stock['price']*fx
        if unit<=0:
            return
        # 20% per name, 70/80% aggregate allocation. No cash recycling on a sale.
        held=sum(z['positions'][k] for z in owners)*unit
        max_pos=f['nav']*.92/f['slots']*(.5 if stock['analysis']['action']=='일부 매수' else 1)
        cap=min(remaining,auto['budget']*macro['exposure']-auto['used'],auto['budget']*.2-held,
                order_limit,f['cash'],max_pos-held)
        if not owners and cap>=2*unit:
            cap=max(unit,cap/2)
        if book.get('mode')=='market_paper' and book['settings']['fractional']:
            qty=math.floor(cap/unit*1_000_000)/1_000_000
        else:
            qty=math.floor(cap/unit)
    if qty<=0:
        return
    return dict(symbol=k,side='SELL' if sell else 'BUY',qty=qty,price=str(stock['price']),flyId=f['id'])

