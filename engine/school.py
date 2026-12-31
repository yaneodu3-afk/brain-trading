"""How an applicant becomes one of the eight: lessons, practice, rotation, three examinations on three different stretches of the past, a contest.

The steps follow what finance firms have published or had reported about themselves:
  lessons and trading simulations, mentors   JPMorgan Markets analyst programmes (six to seven weeks of training; mentors and simulations)
  eight parts training, two parts rotation   Point72 Academy (ten months: eight of training, two with two investing teams)
  examination, then a seat, more for results the Turtle experiment of Richard Dennis (reported)
  half the voice at -5% from the peak, out at -7.5%   Millennium's loss limits as reported by the Wall Street Journal
Arithmetic only. Runs in its own low-priority process.
"""
import time

import numpy as np

from . import flies, team as T

CROWD = 96
PASSES = 3
CHANCE = .10
CUT, OUT = -.05, -.075


def periods(g):
    """Learning days, choosing days, three examination stretches nobody trains on, and the newest stretch for contests."""
    first, n = flies.split(g)[0], len(g['days'])
    cut = [first+int((n-first)*p) for p in (.55, .70, .77, .84, .91)]
    return dict(learn=(first, cut[0]), choose=(cut[0], cut[1]), exam=((cut[1], cut[2]), (cut[2], cut[3]), (cut[3], cut[4])), duel=(cut[4], n), all=(cut[0], cut[4]))


def play(team, g, sense, config, span, detail=False):
    return T.simulate(g, *span, config=config, detail=detail, **T.lineup(team, sense, config))


def crowd(key, w, team, sense, config):
    """The sitting team with every applicant tried on one seat."""
    line = T.lineup(team, sense, config)
    s = T.KEYS.index(key)
    line['picks'] = np.repeat(line['picks'], len(w), 0)
    line['picks'][:, s] = np.arange(len(w))
    if key == 'rules':
        line['rules'] = w
    elif key == 'judge':
        line['judge'] = w
    else:
        line['votes'][key] = T.opinions(key, w, sense, config)
    return line


def lessons(key, sense, span, opened, rng, steps=250):
    """Class: copy how the proven textbook rules stood on learning days, as far as this seat's own inputs allow."""
    if key in ('rules', 'judge'):
        return None
    a, b = span
    x, goal = sense[key][a:b][opened[a:b]], sense['study'][a:b][opened[a:b]]
    pick = rng.choice(goal.shape[1]-2, 3, replace=False)
    y = np.clip(goal[:, pick].mean(1), -.9, .9)
    n, H = x.shape[1], T.HIDDEN
    w = rng.normal(0, .35, T.size(key))
    m, u = np.zeros(len(w)), np.zeros(len(w))
    for step in range(1, steps+1):
        i = rng.integers(0, len(y), 256)
        p, q, r, d = w[:n*H].reshape(n, H), w[n*H:(n+1)*H], w[(n+1)*H:-1], w[-1]
        h = np.tanh(x[i]@p+q)
        out = np.tanh((h@r+d)/2)
        e = (out-y[i])*(1-out*out)/2/len(i)
        back = (e[:, None]*r)*(1-h*h)
        grad = np.r_[(x[i].T@back).ravel(), back.sum(0), h.T@e, e.sum()]+1e-4*w
        m, u = .9*m+.1*grad, .999*u+.001*grad*grad
        w -= .02*(m/(1-.9**step))/(np.sqrt(u/(1-.999**step))+1e-8)
    return w


def train(key, team, g, sense, config, seeds, seconds, rng, say=lambda *_, **__: None):
    """Practice on learning days with other assets and dates every time, then rotation through single desks. The best on choosing days applies."""
    P = periods(g)
    a, b = P['learn']
    size, K = T.size(key), len(g['keys'])
    kinds = np.array(g['kinds'])
    desks = [('코인', np.flatnonzero(np.isin(kinds, ('btc', 'alt', 'meme')))), ('채권', np.flatnonzero(kinds == 'bond')), ('주식', np.flatnonzero(kinds == 'stock'))]
    desks = [d for d in desks if len(d[1]) >= 3]
    pool = [s for s in seeds if s is not None and len(s) == size]
    w = np.stack([pool[i % len(pool)]+rng.normal(0, 0 if i < len(pool) else .25, size) if pool and i < CROWD*3//4 else rng.normal(0, .6, size) for i in range(CROWD)])
    pay = g.get('pay')
    force = np.zeros(4)
    if pay is not None:
        force = np.minimum(1, pay[a:b].sum((0, 1))/np.maximum((pay[a:b] > 0).sum((0, 1)), 1))
    base = flies.score(play({k: v for k, v in team.items() if k != key}, g, sense, config, P['choose'])['daily'])[0]
    began, best, chosen, quiet, tested, gen = time.monotonic(), -9., None, 0, 0, 0
    while True:
        gen += 1
        used = time.monotonic()-began
        rotate = used > seconds*.8 and len(desks) > 1       # eight parts practice, two parts rotation
        if rotate:
            desk, columns = desks[gen % len(desks)]
        else:
            desk, columns = '', np.sort(rng.choice(K, max(min(4, K), K*3//5), replace=False))
        span = (b-a)*3//5
        first = a+int(rng.integers(0, max(1, b-a-span)))
        rate, fed = None, 0.
        for body in (w, w+rng.normal(0, .12, w.shape)):
            r = T.simulate(g, first, first+span, config=config, columns=columns, **crowd(key, body, team, sense, config))
            mark = flies.score(r['daily'])-np.where(r['trades'] < 8, 2., 0.)
            rate = mark if rate is None else np.minimum(rate, mark)
            fed = fed+r['fed']
        points, heirs, gone = flies.shape(fed, force)
        order = np.argsort(-(rate+points-99.*gone), kind='stable')
        tested += CROWD
        top = w[order[:16]]
        good = flies.score(T.simulate(g, *P['choose'], config=config, **crowd(key, top, team, sense, config))['daily'])
        both = np.minimum(good, rate[order[:16]]+1)
        i = int(np.argmax(both))
        if both[i] > best+.01:
            best, chosen, quiet = float(both[i]), top[i].copy(), 0
        else:
            quiet += 1
        say('rotate' if rotate else 'practice', gen=gen, tested=tested, desk=desk, best=round(best, 2))
        if used > seconds or quiet > 14:
            break
        keep = w[order[:CROWD//8]]
        litter = heirs[order[:CROWD//8]]
        mum, dad = keep[rng.choice(len(keep), (2, CROWD-len(keep)), p=litter/litter.sum())]
        mixed = np.where(rng.random((len(mum), size)) < .5, mum, dad) if gen % 2 else mum
        step = .22*max(.3, 1-gen/40)*rng.choice([.3, 1., 2.], (len(mum), 1))
        w = np.r_[keep, mixed+rng.normal(0, 1, mixed.shape)*step*(rng.random(mixed.shape) < .4)]
        w[-1] = chosen
    return chosen, dict(generations=gen, tested=tested, score=round(best, 3), base=round(float(base), 3))


def compare(key, w, team, g, sense, config, span):
    """The team with this fly on the seat, against the same team with the seat empty."""
    with_, without = {**team, key: w}, {k: v for k, v in team.items() if k != key}
    x, y = play(with_, g, sense, config, span, True), play(without, g, sense, config, span, True)
    a, b = x['daily'][:, 0], y['daily'][:, 0]
    return dict(gain=float(T.grown(x['daily'])[0]), empty=float(T.grown(y['daily'])[0]), hold=float(np.prod(1+flies.hold(g, *span))-1), changed=len(set(x['log']) ^ set(y['log'])),
                luck=flies.luck((1+a)/(1+b)-1), drop=flies.worst(a), start=g['days'][span[0]], end=g['days'][span[1]-1])


def exam(number, key, w, team, g, sense, config):
    """Examination 1, 2 or 3. Each has its own dates, so three passes by chance alone are about one in a thousand."""
    card = compare(key, w, team, g, sense, config, periods(g)['exam'][number-1])
    card['rules'] = [['자리가 비었을 때보다 팀이 더 벎', card['gain'] > card['empty']], ['그냥 보유보다 나음', card['gain'] > card['hold']],
                     ['팀의 거래를 5번 이상 바꿈', card['changed'] >= 5], [f'우연일 가능성 {CHANCE*100:.0f}% 이하', card['luck'] <= CHANCE]]
    card.update(number=number, passed=all(ok for _, ok in card['rules']))
    return card


def duel(key, new, old, team, g, sense, config):
    """Same team, same newest dates, one seat. The higher return takes it; a tie leaves things as they are."""
    span = periods(g)['duel']
    a, b = (float(T.grown(play({**team, key: w}, g, sense, config, span)['daily'])[0]) for w in (new, old))
    return dict(new=a, old=b, won=a > b, start=g['days'][span[0]], end=g['days'][span[1]-1])


def synergy(team, g, sense, config):
    """Exact Shapley values and pair interactions over all 256 groups, with shapiq. Without it, only what the team loses when one leaves."""
    span = periods(g)['all']
    mask, value = T.coalitions(team, g, sense, config, *span)
    here = [i for i, k in enumerate(T.KEYS) if k in team]
    full = value[sum(1 << i for i in here)]
    alone = {T.KEYS[i]: round(float(np.expm1(value[1 << i])), 4) for i in here}
    out = dict(start=g['days'][span[0]], end=g['days'][span[1]-1], total=round(float(np.expm1(full)), 4), alone=alone, share={}, pairs=[], tool='')
    try:
        import shapiq
        game = shapiq.ExactComputer(lambda s: value[np.asarray(s, bool)@(1 << np.arange(8))], 8)
        one, two = game('SV', 1), game('SII', 2)
        out['share'] = {T.KEYS[i]: round(float(one[(i,)]), 4) for i in here}
        out['pairs'] = [[T.KEYS[i], T.KEYS[j], round(float(two[(i, j)]), 4)] for n, i in enumerate(here) for j in here[n+1:]]
        out['tool'] = 'shapiq '+shapiq.__version__
    except ImportError:
        out['share'] = {T.KEYS[i]: round(float(full-value[sum(1 << j for j in here if j != i)]), 4) for i in here}
    out['together'] = round(float(full-sum(value[1 << i] for i in here)), 4)
    return out


def flocks(team, bench, g, sense, config, rng, tries=96):
    """Other line-ups out of flies that earned a seat before. The best on known days still has to beat the sitting team on the newest stretch."""
    P = periods(g)
    choice = {k: [team[k]]+[w for w in bench.get(k, []) if len(w) == T.size(k)] for k in team}
    if all(len(v) == 1 for v in choice.values()):
        return None
    picks = np.array([[int(rng.integers(len(choice[k]))) if k in choice else -1 for k in T.KEYS] for _ in range(tries)])
    picks[0] = [0 if k in choice else -1 for k in T.KEYS]
    votes = {k: T.opinions(k, np.stack(v), sense, config) for k, v in choice.items() if k not in ('rules', 'judge')}
    more = {k: np.stack(choice[k]) if k in choice else None for k in ('rules', 'judge')}
    r = T.simulate(g, *P['all'], votes, config, picks, more['rules'], more['judge'])
    i = int(np.argmax(flies.score(r['daily'])))
    if not picks[i].max() > 0:
        return None
    new = {k: choice[k][picks[i][T.KEYS.index(k)]] for k in choice}
    a, b = (float(T.grown(play(t, g, sense, config, P['duel'])['daily'])[0]) for t in (new, team))
    return dict(picks={k: int(picks[i][T.KEYS.index(k)]) for k in choice}, new=a, old=b, won=a > b)


def review(team, g, sense, config, since):
    """Loss limits on days that came after the team sat down. Returns the fall from the peak and who cost the most, or None while it is too early."""
    days = g['days']
    first = next((i for i, d in enumerate(days) if d > since), len(days))
    if len(days)-first < 3:
        return None
    span = (first-1, len(days))
    r = play(team, g, sense, config, span)['daily'][:, 0]
    path = np.cumprod(1+r)
    fall = float(path[-1]/np.maximum.accumulate(np.r_[1., path])[-1]-1)
    cost = {k: float(np.log1p(r).sum()-np.log1p(play({q: v for q, v in team.items() if q != k}, g, sense, config, span)['daily'][:, 0]).sum()) for k in team}
    return dict(fall=fall, gain=float(path[-1]-1), days=len(days)-first, worst=min(cost, key=cost.get), cost=cost)
