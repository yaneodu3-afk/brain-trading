"""Rules shared by research, the simulator, and server-side live order validation."""
import math
import re
from datetime import date
from statistics import fmean, geometric_mean, median
from urllib.parse import urlsplit
import numpy as np

SOURCES = {'KR': 'https://app.notion.com/p/8-3e9f63d45428801da9a5e71d3e03e9e6',
           'US': 'https://app.notion.com/p/9-3d1f63d45428801cb74ccc6efb6b067a'}
STEPS = {
    'KR': [
        ['사업 구조', 'DART·IR에서 제품별 매출과 이익, 자회사 역할, 고객과 현금 회수 경로를 확인합니다.'],
        ['경영진과 자본 배분', '경영진의 경력, 공시된 이해관계, 3~5년 투자·차입·주주환원, 약속 대비 실적을 비교합니다.'],
        ['산업 전망과 경쟁력', '실물 성장률과 지수 성과를 구분하고, 동종사 3~5곳과 점유율·수익성·진입장벽을 비교합니다. 성장 요인과 위협을 각각 3개 기록합니다.'],
        ['재무상태와 이익의 질', '3~5년과 8분기의 매출·이익, 채권 회수, 재고, 영업현금, 만기, 담보와 희석 위험을 검토합니다.'],
        ['적정가와 내부자 거래', '근거가 같은 비교사와 3년 전망, 보조 평가법, 시나리오별 할인·할증 사유, 6~12개월 내부자 거래 유형을 기록합니다.'],
        ['추세와 거래 유동성', '수정 일봉·주봉, 시장·업종 대비 수익률, 거래대금과 수급을 공시일에 맞춰 검토합니다. 거래량만으로 방향을 확정하지 않습니다.'],
        ['공시 이슈와 제품·기술', '계약과 실제 매출·수금을 구분하고 제품 경쟁력, 사건일과 공시일, 기술의 한계, 가설 훼손 조건을 확인합니다.'],
        ['최종 투자 판단', '사업·재무·가격·실행 조건을 종합합니다. 가장 민감한 가정과 다음 검토 자료를 적고, 훼손 기준은 기간과 숫자로 정합니다.']
    ],
    'US': [
        ['사업 구조', 'IR·SEC에서 소재지와 자회사, 사업별 매출·이익 기여도와 전분기 대비 변화를 확인합니다.'],
        ['경영진의 이력과 비전', '창업자·경영진의 공개된 이력과 이해관계, 행보와 사업 비전을 검토합니다.'],
        ['섹터와 S&P 500 비교', '매출 비중이 가장 큰 사업을 기준으로 섹터를 정합니다. 최근 3개월 시장 대비 성과와 주도 섹터 추격 여부를 비교합니다.'],
        ['실적 전망과 재무제표', 'SEC의 자산·부채 변화와 매출·순이익 전망, 영업·투자·재무 현금흐름의 부호 및 유동비율을 검토합니다.'],
        ['3개년 적정주가', '산업별 선행 배수, 등급과 성장률을 비교하고 EPS·FCF, SPS·GPM·CFO, ROE, 배당 또는 설비투자·부채 추세로 교차 검증합니다.'],
        ['추세·이평선·거래량', '추세, 5·10·50·100·200일선과 거래량을 각각 확인합니다. 횡보 시 Stoch RSI(14,14,3,3)와 Stochastic(5,3,3)의 쌍바닥 및 50 돌파를 봅니다.'],
        ['전문가 의견', 'TipRanks 4점 이상 전문가의 별점, 매수·중립·매도 의견과 목표가를 기록합니다.'],
        ['내부자 거래', 'Finviz 등에서 내부자 매수와 매도를 구분하고 거래일과 규모를 확인합니다.'],
        ['기관 매수', 'WhaleWisdom 등의 보고 기준일, 주요 기관 수와 투자 규모, 순매수 방향을 확인합니다.']
    ]
}

# Descriptors are also used to build the editable workbook in the browser.
COMMON = [
    [4,'assets','유동자산','number'], [4,'liabilities','유동부채','positive'],
    [4,'cfo','영업현금흐름','number'], [4,'cfi','투자현금흐름','number'], [4,'cff','재무현금흐름','number'],
    [4,'capex','유·무형자산 취득 지출 (양수)','nonneg'], [4,'salesGrowth','매출 성장률 (%)','number'],
    [4,'profitGrowth','순이익 변화율 (%)','number'], [4,'roe','ROE (%)','number'],
    [5,'method','평가 기준',['PER','PSR','PBR','EV/EBITDA']], [5,'forward','향후 3개년 EPS / SPS / BPS / EBITDA','list'],
    [5,'peers','비교사 배수 5개 (자사 제외)','list'], [5,'own','자사 선행 배수','positive'],
    [5,'history','5년 평균 배수 (없으면 공란)','optional'], [5,'growth','EPS / 매출 / EBITDA 증가율 (%)','number'],
    [5,'required','자기자본비용 r (%) · PBR','pbr'], [5,'longGrowth','영구 성장률 g (%) · PBR','pbr'],
    [5,'netClaims','순차입·리스·비지배·우선주 − 비영업자산 (3년)','ev'],
    [5,'shares','희석 주식수 (3년, EBITDA와 단위 통일)','ev']
]
FIELDS = {
    'KR': COMMON + [
        [4,'sales','기간 매출액','positive'], [4,'ar','기간 평균 매출채권','nonneg'], [4,'days','대상 기간 일수','positive'],
        [4,'finance','지급 여력 검토',['양호','주의','위험']],
        [5,'band','보수·기준·낙관 배수','list'], [5,'insider','내부자 장내 거래',['매수','중립','매도']],
        [6,'liquid','유동성 및 진입 조건',['충족','보류']],
        [8,'reasons','핵심 근거 3개 (줄바꿈)','three'], [8,'risks','주요 위험 3개 (줄바꿈)','three'],
        [8,'thesis','가설 훼손 기준 (수치와 관찰기간)','text'], [8,'broken','가설 점검',['유지','훼손']],
        [8,'limit','검토한 최대 진입가 (원)','positive'],
        [8,'verdict','분석자 의견',['매수 검토','관망','투자 제외','보유 재검토']]
    ],
    'US': COMMON + [
        [3,'sector','섹터 3개월 수익률 (%)','number'], [3,'sp','S&P 500 3개월 수익률 (%)','number'],
        [3,'leader','주도 섹터와의 관계',['추격','주도','기타']],
        [5,'grade','섹터 상대 등급',['A+','A','A-','B+','B','B-','C','D','F']],
        [5,'sectorMultiple','섹터 기준 배수','positive'], [5,'sectorRatio','섹터 배수 / 성장률 (EV 방식)','evRatio'],
        [7,'analysts','전문가별 별점,의견,목표가 (한 줄에 한 명)','analyst'],
        [8,'insider','내부자 순거래',['매수','중립','매도']], [9,'institutions','보유 기관 수','nonneg'],
        [9,'invested','기관 보유액 (달러)','nonneg'], [9,'flow','기관 순거래',['매수','중립','매도']]
    ]
}
CURRENCY = {'KR':'KRW','US':'USD'}


def symbol_ok(market, symbol):
    return bool(isinstance(symbol,str) and market in CURRENCY and re.fullmatch(
        r'(?=[A-Z0-9]*[0-9])[A-Z0-9]{6}' if market == 'KR' else r'[A-Z]{1,6}(?:[.-][A-Z])?', symbol))


def number(v):
    if isinstance(v, bool):
        raise ValueError('숫자를 확인하세요.')
    n = float(v)
    if not math.isfinite(n) or abs(n)>1e20:
        raise ValueError('유효한 숫자가 필요합니다.')
    return n


def series(v):
    return [number(x) for x in (v.split(',') if isinstance(v, str) else v)]


def parse_field(kind, value):
    if isinstance(kind, list):
        if value not in kind:
            raise ValueError
        return value
    if kind in ('list','ev'):
        return series(value)
    if kind == 'analyst':
        opinions = []
        for line in value.strip().splitlines():
            rating, view, price = [v.strip() for v in line.split(',')]
            if view not in ('매수','중립','매도') or not 0<=number(rating)<=5 or number(price)<=0:
                raise ValueError
            if number(rating)>=4:
                opinions.append((view,number(price)))
        if not opinions:
            raise ValueError
        return opinions
    if kind in ('three','text'):
        if not value.strip() or (kind=='three' and len([x for x in value.splitlines() if x.strip()])!=3):
            raise ValueError
        if kind=='text' and not re.search('[0-9]',value):
            raise ValueError
        return value
    n = number(value)
    if (kind in ('positive','evRatio') and n<=0) or (kind=='nonneg' and n<0):
        raise ValueError
    return n


def valuation(market, f, price, year):
    method, own, hist = f['method'], f['own'], f.get('history')
    peers = [n for n in f['peers'] if n>0]
    forward = f['forward']
    if len(forward)!=3 or min(forward)<=0 or not 1<=len(peers)<=5 or (hist is not None and hist<=0):
        raise ValueError('양수인 3년 전망치와 유효 비교사 1~5곳이 필요합니다.')
    if market=='US' and len(peers)!=5 and f['grade'] not in ('A+','A'):
        raise ValueError('미국 비교 배수에는 자사 외 5곳이 필요합니다.')
    if method=='EV/EBITDA' and (len(f['shares'])!=3 or min(f['shares'])<=0 or len(f['netClaims'])!=3):
        raise ValueError('순청구권과 희석 주식수 3개년을 확인하세요.')
    group = peers if market=='KR' else peers+[own]
    avg, geo, mid = fmean(group), geometric_mean(group), median(group)
    ratio = own / f['growth'] if f['growth']>0 else None
    if method=='PBR':
        if f['required']<=f['longGrowth']:
            raise ValueError('자기자본비용 r이 영구 성장률 g보다 커야 합니다.')
        ratio = (f['roe']-f['longGrowth'])/(f['required']-f['longGrowth'])
        if ratio<=0:
            raise ValueError('정당화 PBR이 0 이하입니다. 가정을 검토하세요.')
    if market=='KR':
        band = f['band']
        if len(band)!=3 or min(band)<=0 or sorted(band)!=band:
            raise ValueError('보수·기준·낙관 배수를 낮은 순서로 입력하세요.')
        how = '자사를 제외한 동종사 중앙값과 대조한 분석자 시나리오'
    else:
        sector = f['sectorMultiple']
        high = f['grade'] in ('A','A+')
        if high or (method=='PER' and ratio is not None and ratio<=1) or (method=='PSR' and ratio is not None and ratio<1):
            chosen, how = own, '상대 등급 또는 성장 대비 조건 충족 · 자사 배수'
        elif method=='PBR' and ratio<=2 and ratio<sector:
            chosen, how = own, '정당화 PBR이 섹터 미만 · 자사 배수'
        elif method=='EV/EBITDA' and ratio is not None and ratio<f['sectorRatio']:
            chosen, how = geo, '섹터 대비 낮은 성장 조정 배수 · 6개사 기하평균'
        else:
            if not hist:
                raise ValueError('이 분기는 5년 평균 배수가 필요합니다.')
            if method=='PER':
                chosen, how = min(hist,sector), '5년 평균과 섹터 중앙값 중 작은 값'
            elif method in ('PSR','PBR') and ratio is not None and ratio>2:
                chosen, how = min(hist,sector), '성장 조정 배수 또는 정당화 PBR 2 초과 · 5년과 섹터 중 작은 값'
            elif method=='PSR':
                chosen = min(own,hist) if sector>own else (own if hist>own else geo)
                how = 'PSR의 섹터·자사·5년 이력 비교'
            else:
                chosen, how = min(avg,geo,hist), '6개사 산술·기하평균과 5년 평균 중 작은 값'
                if method=='PBR' and hist>own:
                    chosen, how = own, '5년 평균보다 낮은 자사 PBR'
        band = [min(geo,avg,chosen),chosen,max(geo,avg,chosen)]
    def per_share(i, multiple):
        v = forward[i]*multiple
        if method=='EV/EBITDA':
            v=(v-f['netClaims'][i])/f['shares'][i]
        return round(v,4)
    matrix = [[per_share(i,b) for b in band] for i in range(3)]
    low,base,high = matrix[0]
    if base<=0:
        raise ValueError('기준 주주가치가 양수가 아닙니다.')
    return dict(method=method,band=band,base=base,low=low,high=high,how=how,year=year,matrix=matrix,
                upside=base/price-1,downside=low/price-1,margin=1-price/base,average=avg,geo=geo,
                median=mid,included=median(peers+[own]),n=len(group),ratio=ratio,
                history=hist,forward=forward,comparison=[[per_share(i,b) for b in [avg,geo,hist] if b] for i in range(3)])


def _smooth(a, window):
    return np.convolve(a, np.ones(window)/window, mode='valid')


def _stochastic(c, h, l, n):
    highest = np.lib.stride_tricks.sliding_window_view(h,n).max(1)
    lowest = np.lib.stride_tricks.sliding_window_view(l,n).min(1)
    span = highest-lowest
    raw = np.divide((c[n-1:]-lowest)*100, span, out=np.full_like(span,50.),where=span>0)
    return _smooth(_smooth(raw,3),3)


def _double(a):
    a=a[-24:]
    troughs = [i for i in range(1,len(a)-1) if a[i-1]>a[i]<=a[i+1] and a[i]<50]
    return bool(len(troughs)>1 and a[troughs[-1]]>=a[troughs[-2]] and min(a[troughs[-1]:])<50<a[-1])


def chart(bars):
    if len(bars)<201:
        raise ValueError('수정 일봉이 201개 미만입니다.')
    if any(a[0]>=b[0] for a,b in zip(bars,bars[1:])):
        raise ValueError('일봉 날짜가 중복되거나 순서가 맞지 않습니다.')
    c,h,l,v=np.array([b[1:] for b in bars[-260:]],float).T
    if not np.all(np.isfinite([c,h,l,v])) or min(c)<=0 or min(l)<=0 or min(v)<0 or np.any(c>h) or np.any(c<l):
        raise ValueError('일봉 가격·수량 오류')
    dif=np.diff(c)
    gain,loss=np.maximum(dif,0),np.maximum(-dif,0)
    up,down=gain[:14].mean(),loss[:14].mean()
    rsi=[]
    for gp,lp in zip(gain[14:],loss[14:]):
        up,down=(up*13+gp)/14,(down*13+lp)/14
        rsi.append(100*up/(up+down) if up+down else 50)
    rsi=np.array(rsi,float)
    srsi=_stochastic(rsi,rsi,rsi,14)
    sto=_stochastic(c,h,l,5)
    ma={n:_smooth(c,n) for n in (5,10,50,100,200)}
    a=[ma[n][-1] for n in ma]
    ascending=all(p>q for p,q in zip(a,a[1:]))
    descending=all(p<q for p,q in zip(a,a[1:]))
    gap=ma[5][-10:]-ma[50][-10:]
    expanding=abs(gap[-1])>abs(gap[-2])
    highs=[h[-20:-10].max(),h[-10:].max()]
    lows=[l[-20:-10].min(),l[-10:].min()]
    trend='상승' if highs[1]>highs[0] and lows[1]>lows[0] else ('하락' if highs[1]<highs[0] and lows[1]<lows[0] else '횡보')
    double=_double(srsi) and _double(sto)
    trend_signal='매수' if trend=='상승' or (trend=='횡보' and double) else '보류'
    if gap[-2]<=0<gap[-1]:
        moving,pattern='매수','골든크로스'
    elif gap[-2]>=0>gap[-1]:
        moving,pattern='매도','데드크로스'
    elif descending and expanding:
        moving,pattern='매도','역배열 이격 확대'
    elif abs(gap[-1])/c[-1]<.01 and ma[50][-1]<ma[50][-2]:
        moving,pattern='매도','수렴 중 장기선 하락'
    elif ascending and expanding:
        moving,pattern='보류','정배열 이격 확대'
    elif ascending and not expanding and ma[5][-1]>ma[5][-2] and _double(np.minimum(100,50*gap/np.maximum(.0001,.015*c[-10:]))):
        moving,pattern='매수','정배열 지지 후 반등'
    else:
        moving,pattern='보류','추가 확인'
    volume=float(v[-1]/max(1,v[-21:-1].mean()))
    if c[-1]==c[-2]:
        vol='보류'
    elif volume>=1:
        vol='매수' if c[-1]>c[-2] else '매도'
    else:
        vol='보류' if c[-1]<c[-2] else '매도'
    votes=[trend_signal,moving,vol]
    signal='매도' if '매도' in votes else ('강한 매수' if votes.count('매수')==3 else ('일부 매수' if votes.count('매수')==2 else '보류'))
    if vol=='매도' and c[-1]>c[-2] and '매도' not in votes[:2]:
        signal='보류'
    ret=dif/c[:-1]
    return dict(ma=[round(float(z),3) for z in a],volume=volume,trend=trend,pattern=pattern,signals=votes,
                signal=signal,rsi=float(rsi[-1]),sto=float(sto[-1]),srsi=float(srsi[-1]),double=double,
                returns=[float(c[-1]/c[-n-1]-1) for n in (1,5,20,60,120)],
                momentum=float(c[-21]/c[0]-1),vol=float(ret[-20:].std()),vol60=float(ret[-60:].std()),
                highDist=float(c[-1]/h[-252:].max()-1))


def evaluate(stock, day):
    market, data, price = stock['market'],stock['research'],stock['price']
    steps = [dict(title=t,hint=h,errors=[]) for t,h in STEPS[market]]
    def missing(index,msg):
        steps[index-1]['errors'].append(msg)
    priced = price is not None and not isinstance(price,(bool,str)) and math.isfinite(price) and price>0
    if not symbol_ok(market,stock['symbol']) or not priced:
        missing(1,'종목과 가격 확인')
    try:
        if not (date.fromisoformat(data['asof'])<=date.fromisoformat(day)<date.fromisoformat(data['review'])):
            missing(1,'기준일이 미래이거나 재검토일이 도래했습니다.')
    except (ValueError,TypeError,KeyError):
        missing(1,'분석 기준일·다음 점검일')
    if not (data.get('basis') or '').strip():
        missing(4,'자료 기준과 단위')
    for i,step in enumerate(steps):
        note=(data.get('notes') or {}).get(str(i+1)) or {}
        step.update(note=note.get('text') or '',source=note.get('url') or '')
        if not step['note'].strip():
            missing(i+1,'근거 기록')
        try:
            u=urlsplit(step['source'])
            if u.scheme not in ('http','https') or not u.hostname:
                missing(i+1,'근거 링크')
        except ValueError:
            missing(i+1,'근거 링크')
    f={}
    for n,key,label,kind in FIELDS[market]:
        if (kind in ('ev','evRatio') and data.get('method')!='EV/EBITDA') or (kind=='pbr' and data.get('method')!='PBR'):
            continue
        if kind=='optional' and data.get(key) in ('',None):
            continue
        try:
            f[key]=parse_field(kind,data.get(key))
        except (ValueError,TypeError,AttributeError):
            missing(n,label)
    value,technical,financial,extra=None,None,{},{}
    if not steps[3]['errors']:
        financial=dict(current=f['assets']/f['liabilities']*100,fcf=f['cfo']-f['capex'],
                       supportive=f['cfo']>0>f['cfi'] and f['cff']<0)
        if market=='KR':
            financial['dso']=f['ar']/f['sales']*f['days']
    if not steps[4]['errors'] and not steps[3]['errors'] and priced:
        try:
            value=valuation(market,f,price,int(day[:4]))
        except ValueError as e:
            missing(5,str(e))
    try:
        technical=chart(stock['bars'])
        if stock['bars'][-1][0]>day or (date.fromisoformat(day)-date.fromisoformat(stock['bars'][-1][0])).days>7:
            missing(6,'일봉 기준일 확인')
    except ValueError as e:
        missing(6,str(e))
    except TypeError:
        missing(6,'일봉 형식 확인')
    if market=='US':
        if 'institutions' in f and not f['institutions'].is_integer():
            missing(9,'기관 수는 정수로 입력하세요.')
        if 'analysts' in f:
            extra['target']=fmean(p for _,p in f['analysts'])
            extra['opinions']=[sum(v==name for v,_ in f['analysts']) for name in ['매수','중립','매도']]
        if not steps[2]['errors']:
            extra['sector']={'추격':'강한 매수','주도':'매수','기타':'매도' if f['sector']<f['sp'] else '관망'}[f['leader']]
            if f['leader']!='기타' and f['sector']<f['sp']:
                extra['sector']='관망'
    done=sum(not s['errors'] for s in steps)
    action='보류'
    reasons=[]
    if done<len(steps):
        reasons=[f"{i}단계 · {', '.join(s['errors'])}" for i,s in enumerate(steps,1) if s['errors']]
    elif market=='KR':
        if f['broken']=='훼손' or f['finance']=='위험' or f['verdict'] in ('투자 제외','보유 재검토'):
            action='보유 재검토' if f['verdict']!='투자 제외' else '투자 제외'
            reasons=['재무·가설 또는 최종 의견에 따라 신규 매수를 중단합니다.']
        elif f['verdict']=='매수 검토' and f['liquid']=='충족' and price<=f['limit'] and value['upside']>0:
            action='매수 검토'
            reasons=f['reasons'].splitlines()
        else:
            action='관망'
            reasons=['진입 한도, 기준 가치, 유동성 또는 최종 의견이 매수 조건을 충족하지 않습니다.']
    else:
        chart_view,sector=technical['signal'],extra['sector']
        if sector=='매도' or chart_view=='매도':
            action='매도 검토'
        elif '매수' in sector and '매수' in chart_view and value['upside']>0:
            action=chart_view
        else:
            action='관망'
        reasons=[f"섹터 {sector} · 차트 {chart_view}",f"4점 이상 목표가 평균 ${extra['target']:,.2f}",
                 f"내부자 {f['insider']} · 기관 {f['flow']}"]
    return dict(steps=steps,done=done,action=action,reasons=reasons,valuation=value,tech=technical,
                financial=financial,extra=extra,buy='매수' in action,exit=action in ('투자 제외','보유 재검토','매도 검토'))


def features(stock):
    report, f = stock['analysis'], stock['research']
    t, v = report['tech'],report['valuation']
    if t is None or v is None or report['done']!=len(report['steps']):
        return None
    p=stock['price']
    hist=[a/b for a,b in zip(t['returns'],[.06,.12,.22,.4,.6])]
    x=hist+[t['momentum'],t['vol']*20-.35,t['vol']/max(.001,t['vol60'])-1,t['volume']-1,
            p/t['ma'][2]-1,p/t['ma'][4]-1,t['rsi']/50-1,t['highDist']]
    # Unobserved predictors are neutral. These are bounded inputs, not the original cross-sectional ranks.
    x+=[v['forward'][0]/p if f['method']==m else 0 for m in ('PER','PBR')]
    x+=[0,number(f['roe'])/30,0,0,number(f['salesGrowth'])/50,number(f['profitGrowth'])/50,0,0,
        (date.fromisoformat(stock['bars'][-1][0])-date.fromisoformat(f['asof'])).days/365,1]
    return np.clip(x,-1,1).round(5).tolist()

