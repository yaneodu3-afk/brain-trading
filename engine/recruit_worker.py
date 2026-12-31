"""One recruiting round in its own low-priority process, so that breeding flies can never hold up a real order.

One JSON request on standard input, one JSON line per event on standard output, the result last. It sees prices, filings and flies. No key, no account.
"""
import json
import os
import sys
import time

for name in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS'):
    os.environ[name] = '2'
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np                                                                       # noqa: E402

from engine import assets, evolve as E, rewards, school as S, team as T                               # noqa: E402

AHEAD, BACK = 5, 128


def out(**row):
    print(json.dumps(row, ensure_ascii=False, allow_nan=False), flush=True)


def lean(w):
    return [round(float(v), 4) for v in w]


def forecast(items, path, model, budget):
    """Five-day forecasts from Amazon's Chronos-2, made once for every past day from the days before it, then only for new days."""
    try:
        with open(path) as f:
            done = json.load(f)
    except (OSError, ValueError):
        done = {}
    todo = [(k, i) for k, x in items.items() for i in range(BACK, len(x['rows'])) if x['rows'][i][0] not in done.get(k, {})]
    if not todo or not os.path.isdir(model or ''):
        return done if not todo else None
    try:
        os.environ['HF_HUB_OFFLINE'] = '1'
        import torch
        from chronos import BaseChronosPipeline
        torch.set_num_threads(2)
        pipe = BaseChronosPipeline.from_pretrained(model, device_map='cpu')
    except Exception:
        return None
    began, total = time.monotonic(), len(todo)
    logs = {k: np.log(np.array([r[1] for r in x['rows']], float)) for k, x in items.items()}
    for n in range(0, total, 256):
        if time.monotonic()-began > budget:
            break
        part = todo[n:n+256]
        x = np.stack([logs[k][i+1-BACK:i+1]-logs[k][i] for k, i in part])
        q, _ = pipe.predict_quantiles(inputs=torch.tensor(x[:, None], dtype=torch.float32), prediction_length=AHEAD, quantile_levels=[.1, .5, .9])
        for (k, i), r in zip(part, q):
            low, mid, high = r[0, -1].tolist()
            wide = max(float(np.std(np.diff(logs[k][max(0, i-60):i+1]))), 1e-4)*AHEAD**.5
            done.setdefault(k, {})[items[k]['rows'][i][0]] = [round(float(np.clip(mid/wide*2, -1.5, 1.5)), 3), round(float(np.clip(1-(high-low)/(2.56*wide), -1.5, 1.5)), 3)]
        out(event='forecast', done=min(n+256, total), total=total)
    tmp = path+'.part'
    with open(tmp, 'w') as f:
        json.dump(done, f)
    os.replace(tmp, path)
    left = any(r[0] not in done.get(k, {}) for k, x in items.items() for r in x['rows'][BACK:])
    return None if left else done


def main():
    ask = json.loads(sys.stdin.read())
    rng = np.random.default_rng(ask['seed'])
    items = {}
    for k, x in ask['items'].items():
        with open(x['file']) as f:
            items[k] = dict(kind=x['kind'], name=x['name'], rows=json.load(f))
    model = forecast(items, ask['forecast'], ask['model'], ask['budget'])
    if ask.get('only') == 'forecast':
        return out(event='result', forecast=model is not None)
    g = assets.grid(items)
    sense = T.senses(g, items, ask['filings'], model)
    if ask['circuit']:
        g['pay'] = rewards.outcomes(g, items, ask['circuit']['rows'], ask['circuit']['days'], ask['filings'])[2]
    config, seats = ask['config'], ask['seats']
    team = {k: np.array(f['w']) for k, f in seats.items() if f}
    result = dict(event='result', cards=[], duels=[], day=g['days'][-1], forecast=model is not None)
    P = S.periods(g)
    evo, program = ask.get('evo'), (ask.get('evo') or {}).get('program', 'breed')
    paper = next((p for p in evo['papers'] if p['id'] == evo['lead']), None) if evo else None
    if evo:       # every line-up trades the closes that came since the last round
        result['main'] = E.forward(evo['main'], team, g, sense, config)
        result['books'] = {p['id']: E.forward(evo['books'][p['id']], {k: np.array(f['w']) for k, f in evo['rosters'][p['id']].items()}, g, sense, config) for p in evo['papers']}

    # Those who passed an examination before come first.
    for a in ask['waiting']:
        card = S.exam(a['passes']+1, a['seat'], np.array(a['w']), team, g, sense, config, paper)
        out(event='exam', seat=a['seat'], fly=a['id'], name=a['name'], card=card)
        result['cards'].append([a['id'], card])
        if card['passed'] and a['passes']+1 >= S.PASSES:
            old = seats.get(a['seat'])
            fight = S.duel(a['seat'], np.array(a['w']), np.array(old['w']), team, g, sense, config) if old and old['id'] != a['id'] else dict(won=True, new=card['gain'], old=None)
            out(event='duel', seat=a['seat'], fly=a['id'], name=a['name'], rival=old['name'] if old else '', card=fight)
            result['duels'].append([a['id'], fight])
            if fight['won']:
                team[a['seat']] = np.array(a['w'])
                seats[a['seat']] = a

    # One new applicant for one seat.
    key, new = ask['seat'], ask['applicant']
    out(event='apply', seat=key, **new)
    seeds = [np.array(w) for w in ask['seeds']]
    if seeds:
        out(event='mentor', seat=key, **new)
    seeds += [w for w in (S.lessons(key, sense, P['learn'], g['open'], rng) for _ in range(3)) if w is not None]
    out(event='class', seat=key, **new)
    last = [0.]

    def say(kind, **row):
        if time.monotonic()-last[0] > 1.5:
            last[0] = time.monotonic()
            out(event=kind, seat=key, **new, **row)
    w, notes = S.train(key, team, g, sense, config, seeds, ask['seconds'], rng, say, program)
    if key == 'forecast' and model is None:
        w[:2*T.HIDDEN] = 0      # it was taught without the forecast, so it must not listen to one later
    result.update(w=lean(w), notes=notes)
    result['fits'] = bool(notes['score'] > notes['base'])
    card = S.exam(1, key, w, team, g, sense, config, paper)
    out(event='exam', seat=key, fly=new['fly'], name=new['name'], card=card)
    result['card'] = card
    if evo:
        out(event='papers', seat=key, **new)
        result['grades'] = {p['id']: round(S.grade(p, key, w, {**{k: np.array(f['w']) for k, f in evo['rosters'][p['id']].items()}}, g, sense, config), 5) for p in evo['papers']}
    if key not in team:
        team[key] = w

    if ask['flock']:
        r = S.flocks(team, {k: [np.array(w) for w in v] for k, v in ask['bench'].items()}, g, sense, config, rng)
        if r:
            out(event='flock', card=r)
            result['flock'] = r
            if r['won']:
                team = {k: team[k] if n == 0 else np.array(ask['bench'][k][n-1]) for k, n in r['picks'].items()}
    out(event='synergy')
    result['synergy'] = S.synergy(team, g, sense, config)
    result['review'] = S.review(team, g, sense, config, ask['since']) if ask['since'] else None
    result['duel'] = [g['days'][P['duel'][0]], g['days'][-1]]
    result['record'] = {k: round(float(T.grown(S.play(team, g, sense, config, P[k])['daily'])[0]), 4) for k in ('duel',)}
    out(**result)


if __name__ == '__main__':
    main()
