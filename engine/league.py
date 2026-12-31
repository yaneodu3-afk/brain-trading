"""Calendar-based league. Numeric returns belong to independent sleeves, never to a shared cash pool."""
import math
import random
from statistics import fmean

from . import brain, rules, usage, watch

NAMES = ['루미','모카','피코','미로','코코','로이','노바','두리','토리','베리','나비','레오','보리','마루','이오','니모','스텔라','로빈','유키','오로라']
STRATEGIES = ['추세 추종','가치 탐색','변동성 방어','실적 성장']
# Preference order: momentum, discount to value, low volatility, profitability.
PREFS = [[55,15,10,20],[10,60,10,20],[15,15,60,10],[10,20,15,55],
         [40,30,25,5],[10,40,35,15],[30,10,20,40],[20,25,35,20]]
MONTH_REWARD=16
QUARTER_FOOD=25
QUARTER_BREED=30


def founder(i, capital, day):
    return dict(id=i+1,name=NAMES[i],root=brain.FOUNDERS[i],gen=1,parent=None,born=day,dead=None,
        weights=PREFS[i],frequency=3+i%5,slots=2+i%3,plastic='',updates=0,error=0,
        food=45,breed=10,drive=45,cash=capital,base=capital,nav=capital,monthBase=capital,
        quarterBase=capital,lastMonth=None,lastQuarter=None,positions={},history=[],tags={},plan=[],
        exposed=False,children=0,observations=0)


def new_league(day,capital=10_000_000,mode='demo'):
    return dict(day=day,mode=mode,capital=capital,fx=1350.,threshold=1.,feeKR=0.02,feeUS=.1,
                flies=[founder(i,capital,day) for i in range(8)],stocks={},curve=[],
                events=[],reports=[],trades=[],reviews=[],paused=False,session=0,monthly=[],quarterly=[],
                start=day,origin={},tick='',error='')


def alive(s):
    return [f for f in s['flies'] if not f['dead']]


def roi(f, period):
    return round(f['nav']/f[period]-1,10)


def strategy(f):
    return STRATEGIES[f['weights'].index(max(f['weights']))]


def log(s,kind,who,detail):
    s['events'].insert(0,dict(day=s['day'],kind=kind,fly=who['name'],detail=detail))


def propose(s,f,reason):
    labels=['20일 추세','가치 할인율','저변동성','ROE·매출 성장']
    a,b=sorted(range(4),key=lambda i:-f['weights'][i])[:2]
    signature=[f['root'],f['weights'][:],f['frequency'],f['slots']]
    if any(p['signature']==signature for p in s['reports']):
        return
    lines=[
        f"{labels[a]} {f['weights'][a]}%, {labels[b]} {f['weights'][b]}%를 우선 봅니다.",
        f"{f['frequency']}거래일마다 신경망을 반영해 상위 {f['slots']}종목을 고릅니다.",
        ['상승세가 꺾여 순위가 밀리면 비중을 줄입니다.','추정 가치가 낮아지면 매수 조건을 다시 봅니다.',
         '변동성이 낮은 종목을 골라 급등을 놓칠 수 있습니다.','매출 성장률이 꺾이면 종목 점수를 낮춥니다.'][a]]
    s['reports'].insert(0,dict(id=len(s['reports'])+1,day=s['day'],fly=f['name'],title=strategy(f),
        reason=reason,signature=signature,lines=lines,read=False))


def mutate(f, seed):
    rng=random.Random(seed)
    i,j=rng.sample(range(4),2)
    shift=min(f['weights'][i]-3,rng.randint(5,15))
    if shift<=0:
        i=f['weights'].index(max(f['weights']))
        j=(i+1)%4
        shift=7
    f['weights'][i]-=shift
    f['weights'][j]+=shift
    f['frequency']=max(2,min(12,f['frequency']+rng.choice([-1,1])))
    f['slots']=max(1,min(5,f['slots']+rng.choice([-1,0,1])))


def spawn(s,parent,next_day):
    idx=len(s['flies'])
    f=founder(0,s['capital'],next_day)
    f.update(id=idx+1,name=NAMES[idx] if idx<len(NAMES) else '플라이 '+str(idx+1),parent=parent['name'],
             gen=parent['gen']+1,root=parent['root'],plastic=parent['plastic'],
             weights=parent['weights'][:],frequency=parent['frequency'],slots=parent['slots'])
    mutate(f,next_day+':'+str(idx))
    s['flies'].append(f)
    parent['children']+=1
    parent['breed']=min(100,parent['breed']+MONTH_REWARD)
    log(s,'번식',parent,f"{f['name']} 탄생 · {f['gen']}세대")
    propose(s,f,f"{parent['name']}의 자손")


def quarter(day):
    return day[:4]+' Q'+str((int(day[5:7])-1)//3+1)


def close(s, next_day):
    """Called once before the first mark/fill in a later month. No mark from next_day enters the ranking."""
    prev=s['day']
    if next_day[:7]==prev[:7]:
        return
    cohort=alive(s)
    month=prev[:7]
    adjacent=(int(next_day[:4])*12+int(next_day[5:7])-int(prev[:4])*12-int(prev[5:7]))==1
    for f in cohort:
        f['lastMonth']=roi(f,'monthBase')
    def ranking(group,field):
        return sorted(group,key=lambda f:(-f[field],f['id']))
    def record(group,field):
        return [{'id':f['id'],'name':f['name'],'value':f[field]} for f in group]
    monthly=ranking([f for f in cohort if f['born'][:7]<=month],'lastMonth')
    result=dict(period=month,ranks=record(monthly,'lastMonth'),winner=None,threshold=s['threshold'])
    s['monthly'].insert(0,result)
    if quarter(prev)!=quarter(next_day):
        for f in cohort:
            f['lastQuarter']=roi(f,'quarterBase')
        start=prev[:4]+'-'+str((int(prev[5:7])-1)//3*3+1).zfill(2)
        full=ranking([f for f in cohort if f['born'][:7]<=start and
                      (s['mode']=='demo' or f['exposed'])],'lastQuarter')
        q=dict(period=quarter(prev),ranks=record(full,'lastQuarter'),winner=None,loser=None)
        s['quarterly'].insert(0,q)
        if adjacent and len(full)>1 and full[0]['lastQuarter']!=full[-1]['lastQuarter']:
            best,worst=full[0],full[-1]
            q.update(winner=best['name'],loser=worst['name'])
            best['food']=min(100,best['food']+QUARTER_FOOD)
            best['breed']=min(100,best['breed']+QUARTER_BREED)
            log(s,'분기 우승',best,f"{best['lastQuarter']:+.2%} · 번식 +30, 식량 +25")
            worst['dead']=prev
            worst['plan']=[]
            log(s,'멸종',worst,f"{worst['lastQuarter']:+.2%} · 신규 진입 종료")
        for f in cohort:
            f['quarterBase']=f['nav']
            f['exposed']=bool(f['positions'])
    if adjacent and monthly:
        champ=monthly[0]
        if not champ['dead'] and champ['lastMonth']>0 and champ['lastMonth']>=s['threshold']/100:
            spawn(s,champ,next_day)
            result['winner']=champ['name']
    for f in cohort:
        f['monthBase']=f['nav']
        if f['dead']:
            continue
        if f['name']!=result['winner']:
            f['breed']=max(0,f['breed']-3)
        if f['lastMonth']<=0 and f['observations'] and f['plan'] and adjacent:
            # Exploration changes the ranking policy only. It cannot change the market rules.
            mutate(f,month+'-'+str(f['id']))
            propose(s,f,'월간 목표 미달 · 탐색')
        f['replan']=True


def begin(s, day):
    if day<s['day']:
        raise ValueError('이미 마감된 날짜입니다.')
    if day!=s['day']:
        close(s,day)
        s['session']+=1
        s['day']=day


def rate(s, stock):
    return s['fx'] if stock['market']=='US' else 1.


def fill(s,f,symbol,side,qty,amount,cost,fx,when):
    """Apply one incremental execution. Cash uses KRW, positions use actual shares."""
    held=f['positions'].get(symbol,0)
    if qty<0 or amount<0 or side not in ('BUY','SELL') or (side=='SELL' and held<qty):
        raise ValueError('체결 수량 또는 금액을 대조하세요.')
    f['cash']=round(f['cash']+((amount if side=='SELL' else -amount)-cost)*fx,6)
    remaining=held+(qty if side=='BUY' else -qty)
    if remaining:
        f['positions'][symbol]=remaining
    else:
        f['positions'].pop(symbol,None)
    if qty:
        f['exposed']=True
        s['trades'].insert(0,dict(day=when,fly=f['name'],symbol=symbol,side=side,qty=qty,
            price=amount/qty,fee=cost,fx=fx,market=s['stocks'][symbol]['market']))
        if s['mode']=='demo':
            del s['trades'][3000:]


def mark(s,f):
    f['nav']=round(f['cash']+sum(q*s['stocks'][k]['price']*rate(s,s['stocks'][k])
                            for k,q in f['positions'].items()),5)


def plan(s,f):
    delta=brain.decode(f['plastic'])
    ranks=[]
    for key,stock in s['stocks'].items():
        a=stock['analysis']
        if not a['buy']:
            continue
        x=stock['features']
        if x is None:
            continue
        trace={} if watch.enabled() else None
        neural,tank,fafb=brain.infer(f,x,delta,trace)
        t,v,r=a['tech'],a['valuation'],stock['research']
        quality=(float(r['roe'])+float(r['salesGrowth']))/45
        if stock['market']=='US':
            op=a['extra']['opinions']
            quality+=.1*((op[0]-op[2])/sum(op)+(r['insider']=='매수')*2+(r['flow']=='매수')+a['financial']['supportive'])
        factors=[math.tanh(t['returns'][2]*9),math.tanh(v['margin']*3),1-min(2,t['vol']*32),math.tanh(quality)]
        weighted=sum(u*w for u,w in zip(factors,f['weights']))/100
        score=.65*weighted+.35*neural
        watch.note_score(f,stock,score,weighted,neural,tank,fafb,trace,factors)
        ranks.append(dict(symbol=key,score=round(score,6),tank=tank,fafb=fafb,neural=neural))
    usage.record('tank',len(ranks))
    usage.record('fly',len(ranks))
    f['plan']=sorted(ranks,key=lambda o:-o['score'])[:f['slots']]


def analyze(stock, day):
    """A broken data point must never keep the previous buy signal or stop its neighbours."""
    stock['features']=None
    try:
        stock['analysis']=rules.evaluate(stock,day)
        stock['features']=rules.features(stock)
    except Exception as exc:
        # Avoid including the input, provider response or secrets in the UI.
        error=f"분석 처리 오류 ({type(exc).__name__}) · 이 종목만 보류했습니다."
        stock['analysis']=dict(steps=[dict(title=t,hint=h,note='',source='',errors=['다시 분석 필요'])
            for t,h in rules.STEPS[stock['market']]],done=0,action='보류',reasons=[error],
            tech=None,valuation=None,financial={},extra={},buy=False,exit=False,failed=True)


def assess(s, is_new=True):
    """Learning uses only the previous tag and newly known mark. Repeated refreshes never train twice."""
    for stock in s['stocks'].values():
        analyze(stock,s['day'])
    for f in s['flies']:
        if f['dead'] and s['mode']=='demo':
            continue
        mark(s,f)
        if f['dead']:
            continue
        if is_new:
            old=f['history'][-1][1] if f['history'] else f['base']
            earned=f['nav']/old-1 if old>0 else 0
            examples=[]
            for sym,tag in f['tags'].items():
                if sym not in s['stocks']:
                    continue
                examples.append((tag['x'],tag['pred'],earned))
            brain.reinforce(f,examples)
            if examples:
                usage.record('learn',len(examples))
                f['observations']+=1
        shortage=max(0,s['threshold']/100-roi(f,'monthBase'))
        f['drive']=min(100,round(20+shortage*550+(100-f['breed'])*.32+(100-f['food'])*.18))
        if not f['plan'] or f.pop('replan',False) or (is_new and s['session']%f['frequency']==0) or any(
            not s['stocks'][r['symbol']]['analysis']['buy'] for r in f['plan']):
            plan(s,f)
        f['tags']={r['symbol']:dict(x=s['stocks'][r['symbol']]['features'],pred=r['neural']*.01)
                   for r in f['plan'] if r['symbol'] in f['positions'] and s['stocks'][r['symbol']]['features']}
    record_curve(s)


def record_curve(s):
    returns=[]
    for f in alive(s):
        h=f['history']
        if h and h[-1][0]==s['day']:
            h.pop()
        prev=h[-1][1] if h else f['base']
        returns.append(f['nav']/prev-1 if prev else 0)
        h.append([s['day'],f['nav']])
    curve=s['curve']
    if curve and curve[-1][0]==s['day']:
        curve.pop()
    base=curve[-1][1] if curve else 1.
    values=[]
    for k,stock in s['stocks'].items():
        value=stock['price']*rate(s,stock)
        if value<=0:
            continue
        values.append(value/s['origin'].setdefault(k,value))
    curve.append([s['day'],base*(1+fmean(returns)),fmean(values) if values else 1.])

