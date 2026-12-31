"""Turn notes into the numbers of one personal brain, then test it. Never touches the league, the week, or a broker."""
from statistics import fmean
import base64
import math
import zlib

import numpy as np

from . import brain, experiment, league, notes, usage, watch

DEFAULT = dict(share=.35, caution=1., gain=[1.]*25, weights=[25]*4, slots=3, pace=5, principles=False,
               rules=dict(stop=None, take=None, position=None, cash=None, rsiBuy=None, rsiSell=None, volume=None, split=None))
RANGE = dict(stop=(1, 50), take=(2, 300), position=(2, 100), cash=(0, 95), rsiBuy=(10, 60), rsiSell=(55, 95), volume=(1.1, 9), split=(1, 5))
WINDOW = 120


def valid(p):
    """The same gate for sliders, imported files and stored brains."""
    def num(v, lo, hi):
        if type(v) not in (int, float) or not math.isfinite(v) or not lo <= v <= hi:
            raise notes.NoteError('두뇌 설정값의 범위를 확인하세요.')
        return v
    if not isinstance(p, dict) or set(p) != {'share', 'caution', 'gain', 'weights', 'slots', 'pace', 'principles', 'rules', 'root'}:
        raise notes.NoteError('두뇌 파일 형식을 확인하세요.')
    if (not isinstance(p['gain'], list) or len(p['gain']) != 25 or not isinstance(p['weights'], list) or len(p['weights']) != 4
            or not isinstance(p['rules'], dict) or set(p['rules']) != set(RANGE) or p['root'] not in brain.FOUNDERS
            or type(p['principles']) is not bool):
        raise notes.NoteError('두뇌 파일 형식을 확인하세요.')
    weights = [num(w, 0, 100) for w in p['weights']]
    if sum(weights) <= 0:
        raise notes.NoteError('투자 성향을 하나 이상 고르세요.')
    return dict(share=round(num(p['share'], 0, .8), 3), caution=round(num(p['caution'], .5, 2), 3),
                gain=[round(num(g, 0, 3), 3) for g in p['gain']], weights=share100(weights), root=p['root'],
                slots=int(num(p['slots'], 1, 10)), pace=int(num(p['pace'], 1, 60)), principles=p['principles'],
                rules={k: None if v is None else num(v, *RANGE[k]) for k, v in p['rules'].items()})


def share100(values):
    total = sum(values)
    out = [int(100*v/total) for v in values]
    for i in sorted(range(len(values)), key=lambda i: out[i]-100*values[i]/total)[:100-sum(out)]:
        out[i] += 1
    return out


def profile(evidence, learned=0):
    """Counts become settings through fixed, published formulas. Few notes stay close to the default."""
    used = [e for e in evidence if e['sign']]
    style, sight = [0]*4, [0]*len(notes.SIGHT)
    for e in used:
        for i in e['style']:
            # Losing without a stop, or avoiding risk, both mean more defence.
            style[i] += e['strength']*(1 if i == 2 else e['sign'])
        for i in e['sight']:
            sight[i] += e['strength']*e['sign']
    gain = [1.]*25
    for (_, _, slots), n in zip(notes.SIGHT, sight):
        for k in slots:
            gain[k] = round(min(2.2, max(.4, 1+.18*n)), 3)
    p = dict(DEFAULT, gain=gain, weights=share100([max(.4, 3+v) for v in style]))
    p['caution'] = round(min(1.5, max(.8, 1+.05*style[2]-.03*style[0])), 3)
    p['share'] = round(.35+min(.15, .01*learned), 3)
    chosen = {}
    for e in used:
        for k, v in e['rules'].items():
            votes = chosen.setdefault(k, {})
            votes[v] = votes.get(v, 0)+e['strength']
    best = {k: max(v.items(), key=lambda r: r[1])[0] for k, v in chosen.items()}
    p['slots'], p['pace'] = int(best.pop('slots', 3)), int(best.pop('pace', 5))
    p['rules'] = dict(DEFAULT['rules'], **best)
    # Start from the founder circuit whose habits are closest.
    p['root'] = brain.FOUNDERS[min(range(8), key=lambda i: sum((a-b)**2 for a, b in zip(league.PREFS[i], p['weights'])))]
    return valid(p)


def fly(p, plastic='', name='나의 두뇌'):
    return dict(root=p['root'], gain=p['gain'], caution=p['caution'], plastic=plastic, name=name, drive=45, food=45, updates=0)


def open_plastic(value):
    """An imported file cannot expand without limit or carry weights the learning rule could not produce."""
    if not value:
        return ''
    try:
        if not isinstance(value, str) or len(value) > 200_000:
            raise ValueError
        z = zlib.decompressobj()
        raw = z.decompress(base64.b64decode(value, validate=True), brain.W.size*4+1)
        arr = np.frombuffer(raw, dtype='<f4').astype(float)
        if not z.eof or arr.size != brain.W.size or not np.isfinite(arr).all() or np.linalg.norm(arr) > .08*brain.W_NORM:
            raise ValueError
    except (ValueError, zlib.error):
        raise notes.NoteError('두뇌 파일의 신경망 값을 확인할 수 없습니다.') from None
    return brain.encode(arr)


def arrays(bars):
    c, h, l, v = (np.array([b[i] for b in bars], float) for i in (1, 2, 3, 4))
    if len(bars) < 80 or not all(np.isfinite(x).all() for x in (c, h, l, v)) or c.min() <= 0:
        return None
    return dict(days=[b[0] for b in bars], c=c, h=h, l=l, v=v, rsi=experiment.rsi(c))


def learn(p, trades, series, until='9999'):
    """Fit the FlyWire connections of a clone to the person's own trades. The return is what they recorded, or what followed."""
    examples, used, lacking = [], 0, set()
    opens = {}
    for t in sorted(trades, key=lambda t: t['day']):
        x = series.get(t['symbol'])
        if x is None:
            lacking.add(t['symbol'])
            continue
        i = int(np.searchsorted(x['days'], t['day'], side='right'))-1
        if i < 61 or t['day'] > x['days'][-1]:
            continue
        if t['side'] == 'BUY':
            opens.setdefault(t['symbol'], []).append(i)
            if t['result'] is None:
                continue
            entry, end, gain = i, min(i+20, len(x['c'])-1), t['result']
        else:
            entry = opens[t['symbol']].pop(0) if opens.get(t['symbol']) else None
            if entry is None:
                if t['result'] is None:
                    continue
                entry = max(61, i-20)
            end, gain = i, t['result'] if t['result'] is not None else x['c'][i]/x['c'][entry]-1
        if x['days'][end] < until:
            examples.append((entry, t['symbol'], float(np.clip(gain, -.5, .5))))
    for key, rows in opens.items():
        # Bought and never sold in the notes: judge by the following 20 sessions.
        x = series[key]
        for i in rows:
            if i+20 < len(x['c']) and x['days'][i+20] < until and not any(e[:2] == (i, key) for e in examples):
                examples.append((i, key, float(np.clip(x['c'][i+20]/x['c'][i]-1, -.5, .5))))
    f = fly(p)
    if examples:
        gain = np.array(p['gain'])
        data = [(np.clip(np.array(experiment.inputs(series[k], i))*gain, -1, 1), r) for i, k, r in examples]
        for _ in range(40):
            delta = brain.decode(f['plastic'])
            if np.linalg.norm(delta) > .04*brain.W_NORM:
                break
            brain.reinforce(f, [(x, brain.activate(np.asarray(x, dtype=np.float32), delta, caution=p['caution'])[2]*.01, r) for x, r in data])
        usage.record('fit', len(examples))
    changed = int(np.count_nonzero(brain.decode(f['plastic']))) if f['plastic'] else 0
    return dict(plastic=f['plastic'], used=len(examples), changed=changed, lacking=sorted(lacking))


def raw(f, obs, delta, trace=None):
    _, tank, fafb = brain.infer(f, obs, delta, trace)
    return 3.5*fafb+tank


def tune(p, plastic, series, until='9999'):
    """Some circuits answer almost the same for every stock. Their usual answer becomes zero, so only the difference counts."""
    f, delta, seen = fly(p, plastic), brain.decode(plastic), []
    for x in series.values():
        last = int(np.searchsorted(x['days'], until))-1
        seen += [raw(f, experiment.inputs(x, i), delta) for i in range(max(61, last-160), last+1, 8)]
    usage.record('trial', len(seen))
    if len(seen) < 20:
        return [0., 1.]
    return [round(float(np.median(seen)), 5), round(max(.05, float(np.std(seen))), 5)]


def sense(f, obs, delta, level, trace=None):
    return math.tanh((raw(f, obs, delta, trace)-level[0])/level[1])


def style(x, i=None, stock=None):
    """Four habits at one close. None marks a figure that is not known, never a neutral guess."""
    c = x['c'] if i is None else x['c'][:i+1]
    r = np.diff(c[-21:])/c[-21:-1]
    out = [math.tanh((c[-1]/c[-21]-1)*9), None, 1-min(2, float(r.std())*32), None]
    if stock:
        margin = ((stock.get('analysis') or {}).get('valuation') or {}).get('margin')
        if type(margin) in (int, float):
            out[1] = math.tanh(margin*3)
        q = stock.get('research') or {}
        if all(type(q.get(k)) in (int, float) for k in ('roe', 'salesGrowth')):
            out[3] = math.tanh((q['roe']+q['salesGrowth'])/45)
    return out


def blend(p, habits, neural):
    known = [(w, v) for w, v in zip(p['weights'], habits) if v is not None]
    covered = sum(w for w, _ in known)
    taste = sum(w*v for w, v in known)/covered if covered else 0
    return (1-p['share'])*taste+p['share']*neural, taste, covered


def gate(p, x, i=None):
    """The person's own entry conditions. Returns the first one that is not met."""
    r, i = p['rules'], len(x['c'])-1 if i is None else i
    if r['rsiBuy'] is not None and not x['rsi'][i] <= r['rsiBuy']:
        return f"RSI {x['rsi'][i]:.0f} · {r['rsiBuy']:g} 이하일 때만 삽니다."
    if r['volume'] is not None:
        ratio = x['v'][i]/max(1, x['v'][max(0, i-20):i].mean())
        if ratio < r['volume']:
            return f"거래량이 평균의 {ratio:.1f}배 · {r['volume']:g}배 이상일 때만 삽니다."
    return ''


def eager(p):
    """A written entry condition is watched at every close. Without one, new picks follow the chosen pace."""
    return p['rules']['rsiBuy'] is not None or p['rules']['volume'] is not None


def leave(p, x, cost, i=None, price=None):
    r, i = p['rules'], len(x['c'])-1 if i is None else i
    change = (x['c'][i] if price is None else price)/cost-1
    if r['stop'] is not None and change <= -r['stop']/100:
        return f"산 가격보다 {change:+.1%} · 손절 기준 -{r['stop']:g}%"
    if r['take'] is not None and change >= r['take']/100:
        return f"산 가격보다 {change:+.1%} · 익절 기준 +{r['take']:g}%"
    if r['rsiSell'] is not None and x['rsi'][i] >= r['rsiSell']:
        return f"RSI {x['rsi'][i]:.0f} · 매도 기준 {r['rsiSell']:g} 이상"
    return ''


def size(p, equity, price, cost):
    """Shares for one entry. Whole shares only."""
    r = p['rules']
    cap = min((1-(r['cash'] or 0)/100)/p['slots'], (r['position'] or 100)/100)
    return int(equity*cap/int(r['split'] or 1)/(price*(1+cost)))


def simulate(p, plastic, series, costs, start, level):
    """Decide on one close, trade at the next. Fractional sizes, so the comparison does not depend on share prices."""
    days = sorted({d for x in series.values() for d in x['days'] if d >= start})
    at = {k: {d: i for i, d in enumerate(x['days'])} for k, x in series.items()}
    f, delta = fly(p, plastic), brain.decode(plastic)
    cash, held, orders, curve, count, last = 1., {}, [], [], 0, {}
    cap = min((1-(p['rules']['cash'] or 0)/100)/p['slots'], (p['rules']['position'] or 100)/100)/int(p['rules']['split'] or 1)
    for n, d in enumerate(days):
        live = {k: at[k][d] for k in series if d in at[k]}
        last.update({k: series[k]['c'][i] for k, i in live.items()})
        waiting = []
        for side, k, amount in orders:
            if k not in live:
                waiting.append((side, k, amount))
                continue
            price = last[k]
            if side == 'SELL' and k in held:
                cash += held.pop(k)[0]*price*(1-costs[k])
                count += 1
            elif side == 'BUY':
                spend = min(amount, cash)
                if spend > 1e-6:
                    q, c = held.get(k, (0, 0))
                    bought = spend/(price*(1+costs[k]))
                    held[k] = (q+bought, (q*c+bought*price)/(q+bought))
                    cash -= spend
                    count += 1
        orders = waiting
        equity = cash+sum(q*last[k] for k, (q, _) in held.items())
        curve.append(equity)
        if n == len(days)-1:
            break
        busy = {k for _, k, _ in orders}
        for k in list(held):
            if k in live and k not in busy and leave(p, series[k], held[k][1], live[k]):
                orders.append(('SELL', k, 0))
                busy.add(k)
        turn = n % p['pace'] == 0
        if not turn and not eager(p):
            continue
        ranks = []
        for k, i in live.items():
            if i < 61:
                continue
            neural = sense(f, experiment.inputs(series[k], i), delta, level)
            ranks.append((blend(p, style(series[k], i), neural)[0], k, i))
        usage.record('trial', len(ranks))
        for s, k, i in ranks:
            if turn and k in held and s <= 0 and k not in busy:
                orders.append(('SELL', k, 0))
                busy.add(k)
        room = p['slots']-len([k for k in held if not any(o[:2] == ('SELL', k) for o in orders)])
        for s, k, i in sorted(ranks, reverse=True):
            full = k in held and held[k][0]*last[k] >= .95*equity*cap*int(p['rules']['split'] or 1)
            if s <= .05 or k in busy or full or (k not in held and room <= 0) or gate(p, series[k], i):
                continue
            room -= k not in held
            orders.append(('BUY', k, equity*cap))
            busy.add(k)
    if not curve:
        return None
    top, fall = 0, 0
    for v in curve:
        top = max(top, v)
        fall = min(fall, v/top-1)
    return dict(rate=round(100*(curve[-1]-1), 2), fall=round(100*fall, 2), trades=count, curve=[round(v, 5) for v in curve])


def trial(p, trades, series, costs):
    """Personal brain against the standard one and plain holding, over the same recent sessions and the same costs."""
    days = sorted({d for x in series.values() for d in x['days']})
    if len(series) < 2 or len(days) < WINDOW+80:
        return None
    start = days[-WINDOW]
    # Trades that ended inside the test window would leak its outcome.
    before = learn(p, trades, series, until=start)
    # Both brains get the same treatment, using only sessions before the test.
    mine = simulate(p, before['plastic'], series, costs, start, tune(p, before['plastic'], series, start))
    base = valid(dict(DEFAULT, root=p['root']))
    plain = simulate(base, '', series, costs, start, tune(base, '', series, start))
    hold = []
    for k, x in series.items():
        i = next((i for i, d in enumerate(x['days']) if d >= start), None)
        if i is not None:
            hold.append(x['c'][-1]/x['c'][i]*(1-costs[k])/(1+costs[k])-1)
    return dict(start=start, end=days[-1], stocks=len(series), mine=mine, plain=plain, hold=round(100*fmean(hold), 2),
                learned=before['used'], unseen=[notes.STYLE[1], notes.STYLE[3]])


def look(p, plastic, stock, level=(0., 1.)):
    """One stock through both networks, for the picture. The traces are the inferences themselves."""
    x = arrays((stock.get('bars') or [])[-260:])
    if x is None:
        return None
    obs = stock.get('features') or experiment.inputs(x, len(x['c'])-1)
    out = []
    for f, delta in ((dict(root=p['root']), brain.decode('')), (fly(p, plastic), brain.decode(plastic))):
        trace = {}
        own = 'gain' in f
        neural = sense(f, obs, delta, level, trace) if own else brain.infer(f, obs, delta, trace)[0]
        out.append(dict(neural=round(neural, 3), trace=trace))
    usage.record('trial', 2)
    return dict(name=stock.get('name', ''), full=bool(stock.get('features')), before=out[0], after=out[1],
                inputs=[[n, round(float(v), 3), g] for n, v, g in zip(watch.INPUTS, obs, p['gain']) if n and g != 1][:8])
