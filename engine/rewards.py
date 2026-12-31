"""The reward circuit a member wires by hand or in words: input signal -> outcome -> reward.

Inputs become real input cells of the arena's flies. Rewards act twice: a dopamine-gated rule changes KC->MBON synapses of the FlyWire circuit
and that brain teaches one first fly, then food, breeding, pain and death decide who has heirs. Nothing here sends an order, and the exam and its
rules never see a reward.
"""
import re

import numpy as np

from . import brain, flies, signals, stonkfly_rule, usage
from .market import check

# name, sign in the synapse, how strongly the synapse feels it
LEVELS = dict(food=('식량', 1, 1.), breed=('번식', 1, 1.5), pain=('고통', -1, 1.), death=('사망', -1, 1.5))
ORDER = list(LEVELS)
MEANING = dict(food='점수를 더해요', breed='자손을 늘려요', pain='점수를 깎아요', death='자손을 못 남겨요')
OUT = (30, 20, 15, 10, 5, -5, -10, -15, -20, -30)
DAYS = (1, 5, 10, 20, 60)
IDEAS = ('Finviz 내부거래 검색', '내부자 3명 이상 매수', 'RSI 30 이하', 'RSI 70 이상', '거래량이 평소의 2배 이상', '20일선이 60일선 위로 돌파',
         '20일 전고점 돌파', '5일 동안 5% 이상 하락', '3일 연속 하락', '매수 오더블록', '변동성이 커질 때', '상승 추세이고 거래량 2배')
DEFAULT = (('Finviz 내부거래 검색', 10, 'food', 60), ('RSI 30 이하', 20, 'breed', 85), ('거래량이 평소의 2배 이상', -5, 'pain', 50), ('20일 전고점 돌파', -20, 'death', 95))
MAX = 10


def path(name, output, channel, level, signal=None):
    return dict(name=name, signal=signal or signals.read(name), output=output, channel=channel, level=level)


def blank():
    return dict(rev=0, enabled=False, days=20, rows=[path(*r) for r in DEFAULT])


def validate(rows, days):
    check(type(days) is int and days in DAYS, '수익률을 재는 기간을 고르세요.')
    check(isinstance(rows, list) and 1 <= len(rows) <= MAX, f'선은 1개부터 {MAX}개까지 이을 수 있습니다.')
    seen, out = set(), []
    for i, r in enumerate(rows, 1):
        check(type(r) is dict and set(r) == {'name', 'signal', 'output', 'channel', 'level'}, '회로 형식을 확인하세요.')
        name, o, c, n = r['name'], r['output'], r['channel'], r['level']
        check(isinstance(name, str) and 0 < len(name.strip()) <= 100 and name.isprintable(), f'{i}번 입력을 한 문장으로 적어 주세요.')
        check(not re.search(r'https?://|secret|api.?key|password', name, re.I), f'{i}번 입력에는 신호만 적어 주세요. 주소나 키는 적지 않습니다.')
        # The words decide. A reading made earlier by the local model counts only when the rules cannot read the sentence themselves.
        signal = signals.read(name) or (r['signal'] if signals.valid(r['signal']) else None)
        check(signal, f'{i}번 입력 ‘{name.strip()[:24]}’의 뜻을 찾지 못했습니다. 추천 입력을 고르거나 숫자를 넣어 다시 적어 주세요.')
        check(type(o) is int and o in OUT and type(n) is int and 0 <= n <= 100 and type(c) is str and c in LEVELS, f'{i}번 선의 출력과 보상을 확인하세요.')
        key = (signals.label(signal), o)
        check(key not in seen, f'{i}번 선과 입력, 출력이 같은 선이 이미 있습니다.')
        seen.add(key)
        out.append(path(name.strip(), o, c, n, signal))
    return out


def cells(rows):
    """One input cell per different signal, in the order they were wired."""
    out = []
    for r in rows:
        if r['signal'] not in out:
            out.append(r['signal'])
    return out


def needs_filings(wired):
    return any(signals.insider(s) for s in wired)


def senses(g, items, wired, days, filings=None):
    """What the input cells show on every day of the calendar. Returns the cells and, per asset, the sessions each signal fired on."""
    cue = np.zeros((*g['close'].shape, len(wired)), np.float32)
    at = {d: i for i, d in enumerate(g['days'])}
    fired = []
    for j, key in enumerate(g['keys']):
        rows = items[key]['rows']
        idx = np.array([at[r[0]] for r in rows])
        own = (filings or {}).get(key) if items[key]['kind'] == 'stock' else None
        on = [signals.fires(s, rows, own) for s in wired]
        for k, flag in enumerate(on):
            shown = np.full(len(g['days']), -1)
            shown[idx] = np.arange(len(idx))
            last = np.maximum.accumulate(shown)
            cue[:, j, k] = np.where(last >= 60, signals.cue(flag, days)[np.maximum(last, 0)], 0)
        fired.append((idx, on))
    return cue, fired


def outcomes(g, items, rows, days, filings=None):
    """Follow every signal on the learning days to its outcome, both costs paid. Nothing later than the learning days is read."""
    wired = cells(rows)
    cue, fired = senses(g, items, wired, days, filings)
    first, cut, _, _ = flies.split(g)
    pay = np.zeros((*g['close'].shape, 4))
    stat = [dict(chances=0, hits=0, at=[]) for _ in rows]
    for j, (idx, on) in enumerate(fired):
        inside = np.flatnonzero((idx >= first) & (idx < cut) & g['open'][idx, j])
        if len(inside) < days+2:
            continue
        end = inside[-1]
        for k, signal in enumerate(wired):
            mine = [i for i, r in enumerate(rows) if r['signal'] == signal]
            for t in inside[on[k][inside]]:
                if t+1+days > end:
                    break
                buy, out = idx[t+1], idx[t+1+days]
                net = 100*(g['close'][out, j]/g['close'][buy, j]*(1-g['cost'][j])/(1+g['cost'][j])-1)
                met = [i for i in mine if (net >= rows[i]['output'] if rows[i]['output'] > 0 else net <= rows[i]['output'])]
                for i in mine:
                    stat[i]['chances'] += 1
                if met:
                    i = max(met, key=lambda p: abs(rows[p]['output']))       # +10% and +20% both met: only the larger one pays
                    stat[i]['hits'] += 1
                    stat[i]['at'].append((int(idx[t]), int(buy), j, float(net), int(out)))
                    pay[buy, j, ORDER.index(rows[i]['channel'])] += rows[i]['level']/100
    return wired, cue, pay, stat


def look(x, cue):
    """The FlyWire input has 25 lines: 12 for prices, up to 10 for wired cells, one always on."""
    return np.r_[x, cue, np.zeros(12-len(cue)), 1.]


def dopamine(g, rows, wired, cue, stat):
    """Signal first, reward pulse right after, with the rule published by stonkfly. Reward weakens avoidance, punishment weakens approach."""
    delta = np.zeros_like(brain.W, dtype=float)
    used = []
    for i, r in enumerate(rows):
        stat[i].update(links=0, effect=0.)
        hits = stat[i]['at']
        if not hits or not r['level']:
            continue
        chosen = [hits[p] for p in np.linspace(0, len(hits)-1, min(48, len(hits)), dtype=int)]
        seen = [look(g['x'][t, j], cue[t, j]) for t, _, j, _, _ in chosen]
        drive = sum(brain.activate(s, delta)[0] for s in seen)/len(seen)
        _, sign, feel = LEVELS[r['channel']]
        # How strong the pulse is: what the person set, times how often this signal really ended that way.
        pulse = feel*r['level']/100*min(1, 3*stat[i]['hits']/stat[i]['chances'])
        active = (drive[brain.I] > 0) & (brain.SIGN[brain.J]*sign < 0) & (brain.W > 0)
        sources, back = np.unique(brain.I[active], return_inverse=True)
        if not len(sources):
            continue
        kc = drive[sources]*40
        quiet = np.zeros_like(kc)
        trace, dan, u, w = quiet.copy(), np.zeros(1), quiet.copy(), quiet.copy()
        for tick in range(15):
            stonkfly_rule.advance(trace, dan, u, w, kc if tick < 5 else quiet, np.array([40*pulse if 5 <= tick < 10 else 0.]),
                                  np.ones((1, len(kc))), .01, .17)
        before = delta.copy()
        delta[active] = np.maximum(-.9*brain.W[active], delta[active]+brain.W[active]*w[back])
        stat[i]['links'] = int(np.count_nonzero(delta != before))
        stat[i]['effect'] = float(np.mean([brain.activate(s, delta)[2]-brain.activate(s, before)[2] for s in seen]))
        used += chosen
    return delta, used


def teacher(g, delta, used, cue):
    """Pass the changed brain on to one small fly, by letting the fly copy how the brain now leans on learning days."""
    first, cut, _, _ = flies.split(g)
    rng = np.random.default_rng(597)
    t, j = np.nonzero(g['open'][first:cut])
    pick = rng.choice(len(t), min(400, len(t)), replace=False)
    spots = [(first+t[p], j[p]) for p in pick]+[(u[0], u[2]) for u in used]
    x = np.array([g['x'][s] for s in spots], float)
    c = np.array([cue[s] for s in spots], float)
    plain = np.zeros_like(delta)
    lean = np.array([brain.activate(look(a, b), delta)[2]-brain.activate(look(a, b), plain)[2] for a, b in zip(x, c)])
    if not np.any(lean):
        return None
    goal = .5+.45*np.tanh((lean-np.median(lean))/max(1e-9, np.std(lean)))
    none = np.zeros(len(x))
    return flies.imitate(x, none, none, goal, seed=713, steps=400, cue=c)


def wire(g, items, config, filings=None):
    """Everything a round needs from the circuit: the grid with input cells and rewards, a first fly taught by dopamine, and the notes."""
    rows, days = config['rows'], config['days']
    wired, cue, pay, stat = outcomes(g, items, rows, days, filings)
    delta, used = dopamine(g, rows, wired, cue, stat)
    seed = teacher(g, delta, used, cue) if used else None
    usage.record('synapse', len(used))
    notes = dict(days=days, until=g['days'][flies.split(g)[1]-1], links=int(np.count_nonzero(delta)), samples=len(used),
                 rows=[dict(name=r['name'], label=signals.label(r['signal']), output=r['output'], channel=r['channel'], level=r['level'], **s)
                       for r, s in zip(rows, stat)])
    return dict(g, cue=cue, pay=pay), seed, notes


def follow(w, g, notes, wired):
    """How the fly that came out answers the circuit: how many of the rewarded moments it was in, and what a lit cell does to its wish to buy."""
    first, cut, _, _ = flies.split(g)
    own = flies.simulate(w[None], g, first, cut, True)['own']
    t, j = np.nonzero(g['open'][first:cut])
    x, c = g['x'][first:cut][t, j], g['cue'][first:cut][t, j]
    none = np.zeros((1, len(x)))
    for r in notes['rows']:
        k = next((i for i, s in enumerate(wired) if signals.label(s) == r['label']), None)
        r['caught'] = int(sum(own[buy-first, a] for _, buy, a, _, _ in r.pop('at')))
        if k is not None and len(x):
            on, off = c.copy(), c.copy()
            on[:, k], off[:, k] = 1, 0
            r['pull'] = round(float((flies.think(w[None], x, none, none, on)-flies.think(w[None], x, none, none, off)).mean()), 4)
        r['effect'] = round(r['effect'], 6)
    return notes


def rewire(w, old, new):
    """Bring a fly over to another circuit. Cells for the same signal keep what they learned; the rest start silent."""
    n = flies.extra(w)
    a = flies.SEEN*flies.HIDDEN
    first = w[a:a+n*flies.HIDDEN].reshape(n, flies.HIDDEN)
    kept = np.array([first[old.index(s)] if s in old[:n] else np.zeros(flies.HIDDEN) for s in new]).reshape(-1)
    return np.r_[w[:a], kept, w[a+n*flies.HIDDEN:]]
