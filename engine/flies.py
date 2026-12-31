"""Small neural traders and the fast-forward arena that breeds and examines them. Arithmetic only: no network, no account, no order."""
import time

import numpy as np

from .experiment import rsi, signal

WIDTH = 12          # what a fly sees of one price history
SEEN = WIDTH+2      # plus: do I hold it, and how is it doing
HIDDEN = 12
SIZE = SEEN*HIDDEN+HIDDEN+HIDDEN+1
SLOT = .2           # never more than a fifth of the money in one thing


def _mean(a, n):
    s = np.cumsum(np.r_[0., a])
    out = np.empty(len(a))
    k = np.minimum(np.arange(1, len(a)+1), n)
    out[:] = (s[1:]-s[np.arange(1, len(a)+1)-k])/k
    return out


def _edge(a, n, pick):
    pad = np.r_[np.full(n-1, a[0]), a]
    return pick(np.lib.stride_tricks.sliding_window_view(pad, n), axis=1)


def features(c, h, l, v):
    """Row t uses closes up to and including t. Moves are measured in the asset's own daily wobble, so a bond and a meme coin look alike in scale."""
    n = len(c)
    r = np.r_[0., np.diff(np.log(c))]
    wide = np.sqrt(np.maximum(_mean(r*r, 60), 1e-10))
    near = np.sqrt(np.maximum(_mean(r*r, 20), 1e-10))
    log = np.log(c)

    def back(k):
        return (log-log[np.maximum(np.arange(n)-k, 0)])/(wide*np.sqrt(k))
    strength = np.nan_to_num(rsi(c), nan=50.)
    m20, m60 = _mean(c, 20), _mean(c, 60)
    out = np.stack([back(1), back(5), back(20), back(60), (strength-50)/25, np.log(c/m20)/(wide*4), np.log(c/m60)/(wide*7),
                    np.log(m20/m60)/(wide*6), np.log((v+1e-9)/(_mean(v, 20)+1e-9)), np.log(c/_edge(h, 20, np.max))/(wide*4),
                    np.log(c/_edge(l, 20, np.min))/(wide*4), near/wide-1], 1)
    return np.clip(np.nan_to_num(out/2), -1.5, 1.5).astype(np.float32)


def extra(w):
    """How many wired input cells these weights carry on top of the usual senses."""
    return (w.shape[-1]-SIZE)//HIDDEN


def grow(w, cells):
    """The same fly with room for more input cells. Silent until something teaches them."""
    a = w.shape[-1]-2*HIDDEN-1
    return np.r_[w[:a], np.zeros(cells*HIDDEN), w[a:]]


def unpack(w):
    """w: (flies, SIZE), or longer when input cells are wired in"""
    f = len(w)
    seen = SEEN+extra(w)
    a = seen*HIDDEN
    return w[:, :a].reshape(f, seen, HIDDEN), w[:, a:a+HIDDEN][:, None], w[:, a+HIDDEN:a+2*HIDDEN][:, :, None], w[:, -1:]


def think(w, x, held, gain, cue=None):
    """Chance that each fly wants to own each thing. x: (assets, WIDTH); held, gain: (flies, assets); cue: (assets, wired cells)"""
    first, bias, second, last = unpack(w)
    z = np.matmul(x[None], first[:, :WIDTH])+held[..., None]*first[:, WIDTH][:, None]+gain[..., None]*first[:, WIDTH+1][:, None]+bias
    if first.shape[1] > SEEN:
        z = z+np.matmul(cue[None], first[:, SEEN:])
    return 1/(1+np.exp(-np.clip(np.matmul(np.tanh(z), second)[..., 0]+last, -30, 30)))


def simulate(w, g, start, stop, detail=False):
    """Decide at one close, trade at the next open close, pay for every change. Returns daily growth per fly."""
    f, assets = len(w), len(g['keys'])
    close, opened, x, cost = g['close'], g['open'], g['x'], g['cost']
    held, entry, want = np.zeros((f, assets)), np.ones((f, assets)), np.zeros((f, assets))
    weight = np.zeros((f, assets))
    daily, trades = np.zeros((stop-start, f)), np.zeros(f, int)
    wins, closed, log = np.zeros(f), np.zeros(f), []
    cue, pay = g.get('cue') if extra(w) else None, g.get('pay')
    fed, own, chance = np.zeros((f, 4)), np.zeros((stop-start, assets), bool), np.zeros((f, assets))
    price0 = np.nan_to_num(close, nan=1.)
    for t in range(start, stop):
        now, before = price0[t], price0[max(t-1, 0)]
        if t > start:
            daily[t-start] = (weight*(now/before-1)).sum(1)
            live = opened[t]
            buy, sell = (want > held) & live, (want < held) & live
            if buy.any():
                # Fill free fifths with the strongest wishes first.
                room = np.round((1-held.sum(1)*SLOT+(sell.sum(1)*SLOT))/SLOT)
                rank = np.argsort(np.argsort(-np.where(buy, chance, -1), 1), 1)
                buy &= rank < room[:, None]
            changed = buy | sell
            daily[t-start] -= (changed*cost*SLOT).sum(1)
            trades += changed.sum(1)
            got = now/entry-1
            wins += (sell & (got > 2*cost)).sum(1)
            closed += sell.sum(1)
            if detail and changed.any():
                for i, j in zip(*np.nonzero(changed)):
                    log.append((g['days'][t], int(i), g['keys'][j], 'BUY' if buy[i, j] else 'SELL', float(now[j]), 0. if buy[i, j] else float(got[i, j])))
            entry = np.where(buy, now, entry)
            held = np.where(buy, 1., np.where(sell, 0., held))
            weight = held*SLOT
            if pay is not None:
                fed += held@pay[t]
            own[t-start] = held[0] > 0
        gain = np.clip(held*(now/entry-1)*4, -1.5, 1.5)
        # A shut market keeps the wish of its last close, exactly as the practice book does, so a Friday wish is filled on Monday.
        chance = np.where(opened[t], think(w, x[t], held, gain, None if cue is None else cue[t]), chance)
        want = np.where(held > 0, chance > .45, chance > .55)*1.
    return dict(daily=daily, trades=trades, wins=wins, closed=closed, log=log, fed=fed, own=own)


def hold(g, start, stop):
    """Buy everything at the start in equal parts and leave it alone."""
    c = np.nan_to_num(g['close'][start:stop], nan=0.)
    ok = c[0] > 0
    path = (c[:, ok]/c[0, ok]).mean(1)*(1-g['cost'][ok].mean())
    return np.r_[-g['cost'][ok].mean(), path[1:]/path[:-1]-1] if ok.any() else np.zeros(stop-start)


def score(daily):
    """Steady growth. The worse half counts, so one lucky month cannot carry a fly."""
    def part(d):
        return d.mean(0)/(d.std(0)+.002)*19
    half = len(daily)//2
    return np.minimum(part(daily[:half]), part(daily[half:]))


def worst(daily):
    path = np.cumprod(1+daily)
    return float((path/np.maximum.accumulate(np.r_[1., path])[1:]-1).min()) if len(path) else 0.


def luck(daily, rounds=2000, block=10, seed=3):
    """How often would a history like this lose money if its ten-day stretches were dealt again?"""
    rng = np.random.default_rng(seed)
    n = len(daily)
    if n < 3*block or not np.any(daily):
        return 1.
    first = rng.integers(0, n-block, (rounds, n//block))
    sums = np.r_[0., np.cumsum(np.log1p(daily))]
    return float((np.sum(sums[first+block]-sums[first], 1) <= 0).mean())


def imitate(x, held, gain, target, weight=None, seed=0, steps=500, start=None, cue=None):
    """Teach one fly to copy positions: ordinary back-propagation with Adam."""
    rng = np.random.default_rng(seed)
    s = (np.c_[x, held, gain] if cue is None else np.c_[x, held, gain, cue]).astype(float)
    y = target.astype(float)
    k = np.ones(len(y)) if weight is None else weight
    k = k/k.mean()
    seen = s.shape[1]
    size = SIZE+(seen-SEEN)*HIDDEN
    w = rng.normal(0, .35, size) if start is None else start.copy()
    m, u = np.zeros(size), np.zeros(size)
    a = seen*HIDDEN
    for step in range(1, steps+1):
        pick = rng.integers(0, len(y), min(512, len(y)))
        sx, sy, sk = s[pick], y[pick], k[pick]
        w1, b1, w2, b2 = w[:a].reshape(seen, HIDDEN), w[a:a+HIDDEN], w[a+HIDDEN:-1], w[-1]
        h = np.tanh(sx@w1+b1)
        p = 1/(1+np.exp(-np.clip(h@w2+b2, -30, 30)))
        e = (p-sy)*sk/len(sy)
        back = (e[:, None]*w2)*(1-h*h)
        grad = np.r_[(sx.T@back).ravel(), back.sum(0), h.T@e, e.sum()]+1e-4*w
        m, u = .9*m+.1*grad, .999*u+.001*grad*grad
        w -= .02*(m/(1-.9**step))/(np.sqrt(u/(1-.999**step))+1e-8)
    return w


def path_state(position, close):
    """What the holder of these positions would have known at each close."""
    held = np.r_[0., position[:-1]]
    entry, gain = close[0], np.zeros(len(close))
    for t in range(1, len(close)):
        if held[t] and not held[t-1]:
            entry = close[t-1]
        gain[t] = held[t]*(close[t]/entry-1)
    return held, np.clip(gain*4, -1.5, 1.5)


def from_rule(g, kind, params, stop, seed):
    """A lab strategy handed to a fly: it learns the rule's positions on the training days only."""
    xs, hs, gs, ts = [], [], [], []
    for j in range(len(g['keys'])):
        days = np.flatnonzero(g['open'][:stop, j])
        if len(days) < 120:
            continue
        c, raw = g['close'][days, j], g['raw'][j]
        enter, leave = signal(kind, params, c, raw['v'][:len(days)], raw['h'][:len(days)], raw['l'][:len(days)])
        pos = np.zeros(len(days))
        for t in range(1, len(days)):
            pos[t] = 1. if enter[t] and not leave[t] else 0. if leave[t] else pos[t-1]
        held, gain = path_state(pos, c)
        xs.append(g['x'][days, j]); hs.append(held); gs.append(gain); ts.append(pos)
    if not xs or not .02 < np.concatenate(ts).mean() < .98:
        return None
    return imitate(np.concatenate(xs), np.concatenate(hs), np.concatenate(gs), np.concatenate(ts), seed=seed)


def split(g):
    """Learn on the first part, choose on the next, and keep the last part unseen until the exam."""
    n = len(g['days'])
    first = int(np.argmax(g['open'].sum(1) >= max(1, len(g['keys'])//3)))
    span = n-first
    return first, first+int(span*.6), first+int(span*.8), n


def part(g, columns):
    """The same days with only some of the assets."""
    wired = {k: g[k][:, columns] for k in ('cue', 'pay') if g.get(k) is not None}
    return dict(g, **wired, close=g['close'][:, columns], open=g['open'][:, columns], x=g['x'][:, columns], cost=g['cost'][columns],
                keys=[g['keys'][j] for j in columns], kinds=[g['kinds'][j] for j in columns])


def shape(got, force):
    """What wired rewards do to one generation. Food adds points, pain takes them, breeding means more heirs, death means none.

    got: how much of each reward every fly met. force: how strong the person set each of the four, 0 to 1.
    """
    share = got/np.maximum(got.max(0), 1e-9)        # against the fly that met the most
    points = force[0]*share[:, 0]-force[2]*share[:, 2]
    heirs = 1+4*force[1]*share[:, 1]
    gone = np.zeros(len(got), bool)
    worst = np.argsort(-share[:, 3], kind='stable')[:int(len(got)*force[3]/2)]
    gone[worst] = share[worst, 3] > 0
    return points, heirs, gone


def breed(g, seeds, flies=256, seconds=480, say=lambda **_: None, stop=lambda: False, seed=1, generations=120):
    """Generation after generation: copy the best, change them a little, keep what also works on the choosing days.

    Every generation sees other assets and another stretch of the learning days, and is scored by the worse of itself and a slightly
    shaken copy. A fly that merely remembers one history cannot win twice that way. Wired rewards (g['pay']) decide who has heirs;
    which fly leaves the arena is still decided by its results alone.
    """
    rng = np.random.default_rng(seed)
    a, b, c, _ = split(g)
    began = time.monotonic()
    cells = g['cue'].shape[2] if g.get('cue') is not None else 0
    size, pay = SIZE+cells*HIDDEN, g.get('pay')
    pool = [grow(s, cells-extra(s)) for s in seeds if s is not None]
    w = np.stack([pool[i % len(pool)]+rng.normal(0, .0 if i < len(pool) else .25, size) if pool and i < flies*3//4
                  else rng.normal(0, .5, size) for i in range(flies)])
    force = np.zeros(4)
    if pay is not None:
        met = (pay[a:b] > 0).sum((0, 1))
        force = np.minimum(1, pay[a:b].sum((0, 1))/np.maximum(met, 1))
    best, chosen, quiet, history, tested = -9., None, 0, [], 0
    assets, span = len(g['keys']), (b-a)*3//5
    for gen in range(1, generations+1):
        some = part(g, np.sort(rng.choice(assets, max(min(3, assets), assets*3//5), replace=False)))
        first = a+int(rng.integers(0, max(1, b-a-span)))
        rate, got = None, 0.
        for body in (w, w+rng.normal(0, .12, w.shape)):
            learn = simulate(body, some, first, first+span)
            mark = score(learn['daily'])-np.where(learn['trades'] < 12, 2., 0.)
            rate = mark if rate is None else np.minimum(rate, mark)
            got = got+learn['fed']
        points, heirs, gone = shape(got, force)
        order = np.argsort(-(rate+points-99.*gone))
        tested += flies
        top = w[order[:24]]
        check = simulate(top, g, b, c)
        good = score(check['daily'])-np.where(check['trades'] < 6, 2., 0.)
        # Both stretches must agree: a fly is only as good as its weaker one.
        both = np.minimum(good, rate[order[:24]])
        i = int(np.argmax(both))
        if both[i] > best+.01:
            best, chosen, quiet = float(both[i]), top[i].copy(), 0
        else:
            quiet += 1
        history.append([gen, round(float(rate[order[0]]), 3), round(best, 3)])
        say(gen=gen, tested=tested, best=best, seconds=time.monotonic()-began)
        if stop() or time.monotonic()-began > seconds or quiet >= 25:
            break
        keep = w[order[:flies//8]]
        litter = heirs[order[:flies//8]]
        mum, dad = keep[rng.integers(0, len(keep), (2, flies-len(keep))) if pay is None
                        else rng.choice(len(keep), (2, flies-len(keep)), p=litter/litter.sum())]
        mixed = np.where(rng.random((len(mum), size)) < .5, mum, dad) if gen % 2 else mum
        step = .22*max(.25, 1-gen/80)*rng.choice([.3, 1., 2.], (len(mum), 1))
        w = np.r_[keep, mixed+rng.normal(0, 1, mixed.shape)*step*(rng.random(mixed.shape) < .35)]
        if chosen is not None:
            w[-1] = chosen
    return dict(w=chosen, generations=len(history), tested=tested, history=history, seconds=time.monotonic()-began)


def exam(w, g, attempts=1):
    """The unseen days, once per fly. The more often the same days are used, the less chance is forgiven."""
    a, b, c, n = split(g)
    run = simulate(w[None], g, c, n, True)
    learned = float(np.prod(1+simulate(w[None], g, a, b)['daily'][:, 0])-1)
    d, h = run['daily'][:, 0], hold(g, c, n)
    out = dict(learned=learned, learnedHold=float(np.prod(1+hold(g, a, b))-1), start=g['days'][c], end=g['days'][n-1], gain=float(np.prod(1+d)-1), hold=float(np.prod(1+h)-1), drop=worst(d), holdDrop=worst(h),
               trades=int(run['trades'][0]), closed=int(run['closed'][0]), won=int(run['wins'][0]), luck=luck(d), attempts=attempts,
               curve=[round(float(v), 5) for v in np.cumprod(1+d)], base=[round(float(v), 5) for v in np.cumprod(1+h)],
               days=[g['days'][c+i] for i in range(n-c)], log=[r[:1]+r[2:] for r in run['log']][-60:])
    limit = .10/attempts
    out['rules'] = [['수수료를 빼고도 이익', out['gain'] > 0],
                    ['그냥 들고 있기보다 나음', out['gain'] > out['hold']],
                    ['거래 20번 이상', out['trades'] >= 20],
                    [f'우연일 가능성 {limit*100:.0f}% 이하' if limit >= .01 else '우연일 가능성 1% 미만', out['luck'] <= limit]]
    out['passed'] = all(ok for _, ok in out['rules'])
    return out
