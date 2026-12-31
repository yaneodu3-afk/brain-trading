"""Chronological, long/cash experiments. No brokerage API and no writes to the trading book."""
from datetime import date
from statistics import fmean
import math

import numpy as np

from . import brain, league, market_paper, usage


def ema(values, length):
    v = np.array(values, dtype=float)
    out = np.full(len(v), np.nan)
    start = np.flatnonzero(np.isfinite(v))
    if len(start) < length:
        return out
    first = start[0]
    last = first+length-1
    out[last] = v[first:last+1].mean()
    for k in range(last+1,len(v)):
        out[k] = (v[k]*2 + out[k-1]*(length-1))/(length+1)
    return out


def rsi(prices, n=14):
    changes = np.diff(prices)
    up, down = np.maximum(changes,0), np.maximum(-changes,0)
    gain, loss = up[:n].mean(), down[:n].mean()
    result = np.full(len(prices), np.nan)
    for i in range(n,len(prices)):
        if i>n:
            gain,loss = (gain*(n-1)+up[i-1])/n,(loss*(n-1)+down[i-1])/n
        result[i] = 100*gain/(gain+loss) if gain+loss else 50
    return result


def before(values, n, pick):
    """Extreme of the previous n bars. Today is excluded, so a close can be compared with it."""
    out = np.full(len(values), np.nan)
    if len(values) > n:
        out[n:] = pick(np.lib.stride_tricks.sliding_window_view(values, n)[:-1], axis=1)
    return out


def mean(values, n):
    out = np.full(len(values), np.nan)
    if len(values) >= n:
        out[n-1:] = np.lib.stride_tricks.sliding_window_view(values, n).mean(axis=1)
    return out


def divergence(price, strength, span, low):
    """Two confirmed pivots, two bars each side. The signal is dated when the second one is confirmed."""
    out = np.zeros(len(price), bool)
    p, s = (price, strength) if low else (-price, -strength)
    pivots = []
    for i in range(2, len(p)-2):
        if p[i] == p[i-2:i+3].min() and p[i] < min(p[i-1], p[i+1]):
            if pivots and i-pivots[-1] <= span and p[i] < p[pivots[-1]] and s[i] > s[pivots[-1]]:
                out[i+2] = True
            pivots.append(i)
    return out


def creator_signal(kind, params, c, volume, high, low):
    if kind in ('breakout','volbreak'):
        n, back = params[0], params[-1]
        enter = c > before(high, n, np.max)
        if kind == 'volbreak':
            enter &= volume >= before(volume, 20, np.mean)*params[1]/100
        return enter, c < before(low, back, np.min)
    if kind == 'support':
        n, near = params
        floor, top = before(low, n, np.min), before(high, n, np.max)
        up = np.r_[False, c[1:] > c[:-1]]
        return (low <= floor*(1+near/100)) & (c > floor) & up, (c < floor) | (c >= top)
    if kind == 'stoch':
        n, smooth, lo, hi = params
        top, floor = np.full(len(c), np.nan), np.full(len(c), np.nan)
        windows = np.lib.stride_tricks.sliding_window_view
        top[n-1:], floor[n-1:] = windows(high, n).max(axis=1), windows(low, n).min(axis=1)
        k = mean(100*(c-floor)/np.maximum(top-floor, 1e-9), smooth)
        diff = k-mean(k, smooth)
        prev = np.r_[np.nan, diff[:-1]]
        return (prev <= 0) & (diff > 0) & (k < lo), (prev >= 0) & (diff < 0) & (k > hi)
    if kind == 'diverge':
        n, span = params
        x = rsi(c, n)
        return divergence(c, x, span, True), divergence(c, x, span, False) | (x > 70)
    if kind == 'boll':
        n, width = params
        mid = mean(c, n)
        sd = np.full(len(c), np.nan)
        sd[n-1:] = np.lib.stride_tricks.sliding_window_view(c, n).std(axis=1)
        return c < mid-width*sd, c >= mid
    raise ValueError('미지원 전략')


def signal(kind, params, c, volume, high=None, low=None):
    if kind=='rsi':
        n,lo,hi = params
        x = rsi(c,n)
        return x<lo,x>hi
    if kind=='macd':
        short,long,smooth = params
        macd = ema(c,short)-ema(c,long)
        diff = macd-ema(macd,smooth)
    elif kind=='ma':
        short,long = params
        def avg(n):
            return np.r_[np.full(n-1,np.nan),np.convolve(c,np.ones(n)/n,'valid')]
        diff = avg(short)-avg(long)
    elif kind=='obv':
        obv = np.cumsum(np.sign(np.diff(c,prepend=c[0]))*volume)
        diff = obv-ema(obv,params[0])
    else:
        return creator_signal(kind, params, c, volume, c if high is None else high, c if low is None else low)
    prev = np.r_[np.nan,diff[:-1]]
    return (prev<=0)&(diff>0),(prev>=0)&(diff<0)


def series(book):
    out = {}
    for key,x in book['stocks'].items():
        if key in book.get('issues',{}):
            continue
        try:
            bars = x['bars'][-260:]
            dates = [date.fromisoformat(b[0]).isoformat() for b in bars]
            if len(dates)<200 or dates!=sorted(set(dates)) or dates[-1]>book['day']:
                continue
            if any(type(n) not in (float,int) or not math.isfinite(n) or n<0 or n>1e18
                   for b in bars for n in b[1:5]):
                continue
            close = np.array([b[1] for b in bars],float)
            volume = np.array([b[4] for b in bars],float)
            high,low = (np.array([b[i] for b in bars],float) for i in (2,3))
            if min(close)<.0001 or np.max(np.abs(np.diff(np.log(close))))>math.log(2):
                continue
            buy,sell = (float(market_paper.costs(book,x,b)) for b in (True,False))
            out[key] = dict(name=x['name'],days=dates,c=close,v=volume,h=high,l=low,rsi=rsi(close),
                            cost=(1-sell)/(1+buy))
        except (ValueError, KeyError, IndexError, TypeError):
            continue
    return out


def inputs(x,i):
    """Use only prices and volumes available at the signal close. Missing fundamentals stay neutral."""
    c,v = x['c'][:i+1], x['v'][:i+1]
    changes = np.diff(c[-61:])/c[-61:-1]
    ret = [(c[-1]/c[-n-1]-1)/scale if i>=n else 0
           for n,scale in zip((1,5,20,60,120),(.06,.12,.22,.4,.6))]
    vol = changes[-20:].std()
    obs = ret+[c[-21]/c[0]-1,vol*20-.35,vol/max(.001,changes.std())-1,
               v[-1]/max(1,v[-21:-1].mean())-1,c[-1]/c[-50:].mean()-1,
               c[-1]/c[-200:].mean()-1 if len(c)>=200 else 0,
               x['rsi'][i]/50-1,c[-1]/max(c[-252:])-1]+[0]*11+[1]
    return np.clip(obs,-1,1).round(5).tolist()


def trades(x,start,end):
    """Segment is inclusive. Signals at t execute at t+1, flatten at last available close."""
    entry = None
    for i in range(max(60,start),end):
        if not x['v'][i+1]:
            continue
        if entry is None:
            if x['enter'][i] and i+1<end:
                entry = i
        elif x['exit'][i]:
            yield entry,i+1
            entry = None
    if entry is not None and x['v'][end]:
        yield entry,end


def experiment(book, prices, spec):
    """Refit from a clean founder on the first 70% of distinct dates. Freeze for the remainder."""
    if not prices:
        return None
    dates = sorted({d for x in prices.values() for d in x['days']})
    cut = dates[int(len(dates)*.70)]
    target = max(league.alive(book), key=lambda f:f['weights'][spec['style']])
    f = dict(root=target['root'],name=target['name'],drive=45,food=45,plastic='',updates=0)
    train, test, baseline = [],{},[]
    for key,row in prices.items():
        n = len(row['c'])
        split = sum(d<cut for d in row['days'])
        if split<100 or n-split<30 or not all(row['v'][j] for j in (split-1,split+1,n-1)):
            continue
        entry,exit_ = signal(spec['kind'],spec['params'],row['c'],row['v'],row['h'],row['l'])
        x = dict(row,enter=entry,exit=exit_)
        def gain(i,j):
            return (x['c'][j]/x['c'][i+1])*x['cost']-1
        for i,j in trades(x,60,split-1):
            train.append((x['days'][j],inputs(x,i),gain(i,j)))
        test[key] = [(inputs(x,i),gain(i,j)) for i,j in trades(x,split,n-1)]
        baseline.append(gain(split,n-1))
    if not baseline:
        return None
    # The fitted weights are per-rule and never overwrite a live fly. A single batch
    # uses completed training trades only. A held-out observation cannot update it.
    initial = brain.decode('')
    examples = [(a,brain.infer(f,a,initial)[0]*.01,float(b)) for _,a,b in sorted(train)]
    brain.reinforce(f,examples)
    delta = brain.decode(f['plastic'])
    trace = {}
    raw,learned = [],[]
    observed = kept = 0
    for trials in test.values():
        value = plain = 1.
        for obs,gain in trials:
            score = brain.infer(f,obs,delta,None if trace else trace)[0]
            observed += 1
            plain *= 1+gain
            if score>0:
                value *= 1+gain
                kept += 1
        raw.append(plain-1)
        learned.append(value-1)
    usage.record('trial',len(train)+observed)
    usage.record('fit',len(train))
    result,base = fmean(learned),fmean(baseline)
    if len(train)<10 or kept<10 or len(test)<3:
        verdict = '표본 부족'
    elif result<=0 or result<=base:
        verdict = '채택 보류'
    else:
        verdict = '추가 검증 후보'
    return dict(fly=f['name'],start=dates[0],cut=cut,end=dates[-1],count=len(test),fit=len(train),
                trials=observed,kept=kept,raw=round(fmean(raw)*100,3),
                adjusted=round(result*100,3),baseline=round(base*100,3),
                verdict=verdict,updates=f['updates'],changed=int(np.count_nonzero(delta)),
                model=dict(root=f['root'],plastic=f['plastic']),trace=trace)


def inspect_latest(prices,spec,model):
    """Use the persisted research weights again as new candidate bars arrive."""
    out = []
    if not model.get('plastic'):
        return out
    weights = brain.decode(model['plastic'])
    for k,x in prices.items():
        enter,_ = signal(spec['kind'],spec['params'],x['c'],x['v'],x['h'],x['l'])
        if not enter[-1]:
            continue
        y = brain.infer(model,inputs(x,len(x['c'])-1),weights)[0]
        out.append(dict(symbol=k,name=x['name'],day=x['days'][-1],score=round(y,4)))
    usage.record('trial',len(out))
    return out


def lines(spec, stat, cause=''):
    """Three lines: the question that led here, the rule, and what the held-out period showed."""
    seen = cause.split('예요.')[0]+'예요. ' if '예요.' in cause else ''
    why = seen+spec['reason']+' 이 조건을 시험했어요.'
    how = spec['rule']+'합니다.'
    if not stat:
        return [why,how,'검증할 확정 일봉이 부족해 학습과 채택을 보류합니다.']
    if not stat['fit']:
        return [why,how,'학습 구간에 완료된 거래가 없어 채택을 보류합니다.']
    return [why,how,
            f"검증 {stat['kept']}건 · 실험 {stat['adjusted']:+.2f}%, 단순 보유 {stat['baseline']:+.2f}% · {stat['verdict']}"+
            (' (표본이 적어 우연일 수 있음)' if stat['verdict']=='추가 검증 후보' and stat['kept']<30 else '')]
