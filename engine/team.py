"""Sixteen flies, one decision. Every seat sees something different; the last one weighs the others.

Arithmetic only: no network, no account, no order. The recruiting office (recruit.py) and the real-money book use the same functions, so what
was examined is what trades.
"""
import numpy as np

from . import flies
from .experiment import signal

HIDDEN = 8
# What can be seen at all, by subject. A seat looks at a few columns of one subject.
VIEW = dict(
    pick=('5일 강세 순위', '20일 강세 순위', '60일 강세 순위', '거래량 급증 순위', '고점 근접 순위', '흔들림 순위'),
    macro=('S&P 500 20일', 'S&P 500 60일', '미국 장기 국채', '회사채와 국채 차이', '비트코인 20일', '비트코인 60일', '오르는 자산 비율', '시장 흔들림', '코인인가', '채권인가'),
    filings=('내부자 매수', '내부자 매도', '내부자 여러 명 매수'),
    chart=('1일 등락', '5일 등락', '20일 등락', '60일 등락', 'RSI', '20일선과 거리', '60일선과 거리', '20일선과 60일선', '거래량', '20일 고점과 거리', '20일 저점과 거리', '흔들림 변화'),
    risk=('5일 안 가장 큰 급락', '60일 고점에서 떨어진 폭', '하락일 거래량', '연속 하락', '오늘 떨어진 자산 비율', '흔들림 급증'),
    rules=('갖고 있는가', '산 뒤 손익', '산 뒤 지난 날', '산 뒤 고점에서 떨어진 폭', '흔들림'),
    study=('이동평균 교차', 'MACD 전환', 'RSI 과매도', '누적 거래량', '전고점 돌파', '거래량 동반 돌파', '지지선 반등', '스토캐스틱', '예측 모델 5일', '예측 모델 확신'))
# key, the name on the desk, what it does, subject, columns
DESKS = (
    ('pick', '루미', '강세 순위', 'pick', (0, 1, 2)), ('flow', '누리', '거래 순위', 'pick', (3, 4, 5)),
    ('macro', '모카', '주식·금리', 'macro', (0, 1, 2, 3)), ('crypto', '보리', '코인 시장', 'macro', (4, 5, 6, 7, 8, 9)),
    ('filings', '피코', '내부자 공시', 'filings', (0, 1, 2)),
    ('chart', '미로', '추세', 'chart', (0, 1, 2, 3, 5, 6, 7)), ('swing', '하루', '과열·되돌림', 'chart', (4, 8, 9, 10, 11)),
    ('risk', '코코', '급락 감시', 'risk', (0, 1, 5)), ('slump', '소라', '하락 지속', 'risk', (2, 3, 4)),
    ('rules', '로이', '보유 기간', 'rules', (0, 1, 2, 4)), ('stop', '단비', '손절·익절', 'rules', (0, 1, 3, 4)),
    ('study', '노바', '추세 규칙', 'study', (0, 1, 3)), ('break', '마루', '돌파 규칙', 'study', (4, 5, 6)), ('bounce', '새벽', '반등 규칙', 'study', (2, 7)),
    ('forecast', '아라', '예측 모델', 'study', (8, 9)))


def lay(desks, grouped):
    """Derive everything that depends on the table of desks. The last fly hears one voice per subject, or every desk on its own."""
    global SEATS, KEYS, WIDTH, SUBJECT, COLS, STATE, JUDGE, MIX, SUBJECTS
    SUBJECTS = list(dict.fromkeys(d[3] for d in desks))
    heard = [(d[2], d[0]) for d in desks] if not grouped else [(SUBJECT_NAME[s], s) for s in SUBJECTS]
    SEATS = tuple((k, n, r, tuple(VIEW[s][c] for c in cols)) for k, n, r, s, cols in desks)+(('judge', '두리', '매매 판단', (*(h[0]+' 의견' for h in heard), '갖고 있는가', '산 뒤 손익')),)
    KEYS = [s[0] for s in SEATS]
    WIDTH = {s[0]: len(s[3]) for s in SEATS}
    SUBJECT, COLS = {d[0]: d[3] for d in desks}, {d[0]: list(d[4]) for d in desks}
    STATE = [d[0] for d in desks if d[3] == 'rules']          # these need to know what is held
    JUDGE = KEYS.index('judge')
    MIX = np.eye(len(desks)) if not grouped else np.array([[float(d[3] == s) for s in SUBJECTS] for d in desks])
    MIX = MIX/MIX.sum(0)


SUBJECT_NAME = dict(pick='후보 선정', macro='거시경제', filings='공시', chart='차트', risk='위험', rules='투자 원칙', study='논문·기술')
lay(DESKS, False)          # every desk is heard on its own: on four past stretches this did better than one voice per subject
LAB = (('ma', (20, 50)), ('macd', (12, 26, 9)), ('rsi', (14, 30, 70)), ('obv', (20,)), ('breakout', (20, 10)), ('volbreak', (20, 150, 10)),
       ('support', (20, 2)), ('stoch', (14, 3, 20, 80)))
BUY, SELL = .55, .45


def size(key):
    return (WIDTH[key]+2)*HIDDEN+1


def settings():
    """What a member may turn by hand: a seat on or off, how loud it is, and which of its inputs it may look at."""
    return {k: dict(on=True, voice=100, off=[]) for k in KEYS}


def valid(config):
    return (isinstance(config, dict) and set(config) == set(KEYS) and all(
        isinstance(c, dict) and set(c) == {'on', 'voice', 'off'} and type(c['on']) is bool and type(c['voice']) is int and 0 <= c['voice'] <= 200
        and isinstance(c['off'], list) and all(type(i) is int and 0 <= i < WIDTH[k] for i in c['off']) and len(set(c['off'])) == len(c['off']) < WIDTH[k]
        for k, c in config.items()))


def net(w, x):
    """w: (flies, size). x: (..., inputs) shared by all, or (flies, ..., inputs) of their own. Opinion from -1 (sell) to 1 (buy)."""
    n = w.shape[1]//HIDDEN-2
    a, b, c, d = w[:, :n*HIDDEN].reshape(-1, n, HIDDEN), w[:, n*HIDDEN:(n+1)*HIDDEN], w[:, (n+1)*HIDDEN:-1], w[:, -1]
    if x.ndim == 2:
        h = np.tanh(np.matmul(x[None], a)+b[:, None])
    else:
        h = np.tanh(np.matmul(x, a)+b[:, None])
    return np.tanh((np.matmul(h, c[:, :, None])[..., 0]+d[:, None])/2)


def inside(w, x):
    """One fly, one look: what every hidden cell does. For the drawing on the screen."""
    n = len(w)//HIDDEN-2
    a, b, c, d = w[:n*HIDDEN].reshape(n, HIDDEN), w[n*HIDDEN:(n+1)*HIDDEN], w[(n+1)*HIDDEN:-1], w[-1]
    h = np.tanh(x@a+b)
    return h, x[:, None]*a, h*c, float(np.tanh((h@c+d)/2))


def rank(v, ok):
    """Place among the others, -1 to 1. A thing that is not listed yet stays in the middle."""
    out = np.zeros(v.shape, np.float32)
    for t in range(len(v)):
        j = np.flatnonzero(ok[t])
        if len(j) > 2:
            out[t, j] = np.argsort(np.argsort(v[t, j]))/(len(j)-1)*2-1
    return out


def senses(g, items, filings=None, forecast=None):
    """What the seats see on every day of the calendar: {seat: (days, assets, inputs)}. Day t uses closes up to t and filings public before t."""
    x, days, keys = g['x'].astype(np.float32), g['days'], g['keys']
    shape = g['close'].shape
    ok = np.isfinite(g['close']) & (np.abs(x).sum(2) > 0)
    out = {'chart': x}
    out['pick'] = np.stack([rank(x[:, :, i], ok) for i in (1, 2, 3, 8, 9, 11)], 2)

    def of(key, i):
        return x[:, keys.index(key), i] if key in keys else np.zeros(shape[0], np.float32)
    listed = np.maximum(ok.sum(1), 1)
    rising, falling = ((x[:, :, 6] > 0) & ok).sum(1)/listed, ((x[:, :, 0] < 0) & ok).sum(1)/listed
    common = np.stack([of('SPY', 2), of('SPY', 3), of('TLT', 2), of('HYG', 2)-of('IEF', 2), of('KRW-BTC', 2), of('KRW-BTC', 3), rising*2-1,
                       (x[:, :, 11]*ok).sum(1)/listed], 1)
    kind = np.array([[k in ('btc', 'alt', 'meme'), k == 'bond'] for k in g['kinds']], np.float32)
    out['macro'] = np.concatenate([np.repeat(common[:, None], shape[1], 1), np.repeat(kind[None], shape[0], 0)], 2).astype(np.float32)
    file, risk, study = np.zeros((*shape, 3), np.float32), np.zeros((*shape, 6), np.float32), np.zeros((*shape, 10), np.float32)
    from . import signals
    at = {d: i for i, d in enumerate(days)}
    for j, k in enumerate(keys):
        rows = items[k]['rows']
        idx = np.array([at[r[0]] for r in rows])
        c, h, l, v = np.array([r[1:] for r in rows], float).T
        n = len(c)
        place = np.full(shape[0], -1)
        place[idx] = np.arange(n)
        place = np.maximum.accumulate(place)
        seen = place >= 60
        src = np.maximum(place, 0)
        if filings and filings.get(k):
            for i, what in enumerate(('buy', 'sell', 'cluster')):
                file[:, j, i] = np.where(seen, signals.cue(signals.fires([['insider', what]], rows, filings[k]), 30)[src], 0)
        r = np.r_[0., np.diff(np.log(c))]
        wide = np.sqrt(np.maximum(flies._mean(r*r, 60), 1e-10))
        worst = -np.lib.stride_tricks.sliding_window_view(np.r_[np.zeros(4), r/wide], 5).min(1)/4
        top = flies._edge(h, 60, np.max)
        down = r < 0
        run, streak = 0, np.zeros(n)
        for t in range(n):
            run = run+1 if down[t] else 0
            streak[t] = run
        bad = np.where(down, np.log((v+1e-9)/(flies._mean(v, 20)+1e-9)), 0)
        mine = np.stack([worst, np.log(c/top)/(wide*8), bad, streak/5, np.zeros(n), np.sqrt(np.maximum(flies._mean(r*r, 5), 1e-10))/wide-1], 1)
        risk[:, j] = np.where(seen[:, None], np.clip(np.nan_to_num(mine), -1.5, 1.5)[src], 0)
        lab = np.zeros((n, 10))
        for i, (kind_, params) in enumerate(LAB):
            enter, leave = signal(kind_, params, c, v, h, l)
            state = 0.
            for t in range(1, n):
                state = -1. if leave[t] else 1. if enter[t] else state*.97
                lab[t, i] = state
        if forecast and k in forecast:
            for t, r_ in enumerate(rows):
                if r_[0] in forecast[k]:
                    lab[t, 8:] = np.clip(forecast[k][r_[0]], -1.5, 1.5)
        study[:, j] = np.where(seen[:, None], lab[src], 0)
    risk[:, :, 4] = np.where(ok, (falling*2-1)[:, None], 0)
    out.update(filings=file, risk=risk, study=study)
    return desks(out)


def desks(view):
    """The columns every seat really gets."""
    return dict({k: view[SUBJECT[k]][..., COLS[k]] for k in KEYS[:-1] if k not in STATE}, lab=view['study'][..., :8])       # lab: how the textbook rules stand, for the lessons


def hide(x, off):
    if off:
        x = x.copy()
        x[..., off] = 0
    return x


def opinions(key, w, sense, config):
    """Every fly of one signal seat on every day at once: (flies, days, assets). Silence where the seat has nothing to look at."""
    x = hide(sense[key], config[key]['off'])
    t, a, n = x.shape
    out = net(w, x.reshape(-1, n)).reshape(len(w), t, a).astype(np.float32)
    if SUBJECT[key] == 'filings':
        out *= np.abs(x).sum(2) > 0
    return out


def book(team, sense, config):
    """Opinions of the flies that sit now, one per signal seat."""
    return {k: opinions(k, team[k][None], sense, config) for k in KEYS[:-1] if k in team and k not in STATE}


def state(held, now, entry, since, peak, t, wobble):
    gain = np.where(held > 0, now/entry-1, 0.)
    return np.stack([held, np.clip(gain*4, -1.5, 1.5), np.where(held > 0, np.minimum((t-since)/30, 1.5), 0),
                     np.where(held > 0, np.clip((now/peak-1)*4, -1.5, 0), 0), np.broadcast_to(wobble, held.shape)], -1)


def weigh(says, me, judge, config):
    """says: (flies, assets, seats) opinions, already 0 for an empty seat. Returns the chance that the team wants to own each thing."""
    loud = np.array([config[k]['voice']/100*config[k]['on'] for k in KEYS[:-1]])
    says = says*loud
    if judge is not None and config['judge']['on']:
        x = np.concatenate([says@MIX, me[..., :2]], -1)
        return .5+.5*net(judge, hide(x, config['judge']['off']))
    # Without the last fly the others simply count votes.
    speak = np.maximum((np.abs(says) > 1e-9).sum(-1), 1)
    return .5+.5*np.tanh(1.5*says.sum(-1)/speak)


def simulate(g, start, stop, votes, config, picks=None, rules=None, judge=None, mask=None, columns=None, detail=False, carry=None):
    """Play many teams at once, closing price by closing price. Same costs, slots and waiting as flies.simulate.

    votes: {seat: (choices, days, assets)}; picks: (teams, seats) which choice sits on each seat, -1 for nobody.
    rules: {seat: (choices, size)} for the seats that need to know what is held, judge: (choices, size). mask: (teams, seats) 1 where the seat takes part.
    carry: what one team held at the close of `start`, to go on from there.
    """
    f = len(picks)
    col = np.arange(len(g['keys'])) if columns is None else np.asarray(columns)
    close, opened, cost = np.nan_to_num(g['close'][:, col], nan=1.), g['open'][:, col], g['cost'][col]
    a = len(col)
    wobble = g['x'][:, col, 11]
    zero = np.zeros((f, a))
    held, entry, since, peak, chance, want = zero.copy(), zero+1, zero.copy(), zero+1, zero.copy(), zero.copy()
    if carry:
        held, entry, since, peak = (carry[k][None].astype(float).copy() for k in ('held', 'entry', 'since', 'peak'))
    daily, trades, fed = np.zeros((stop-start, f)), np.zeros(f, int), np.zeros((f, 4))
    pay = g.get('pay')
    own = np.zeros((stop-start, f, a), bool) if detail else None
    log = []
    on = np.array([config[k]['on'] for k in KEYS])
    seated = (picks >= 0) & on & (True if mask is None else mask.astype(bool))
    slot = flies.SLOT
    signal_seats = [(i, k) for i, k in enumerate(KEYS) if k in votes and seated[:, i].any()]
    who = {i: np.maximum(picks[:, i], 0) for i in range(len(KEYS))}
    states = [(KEYS.index(k), k, w) for k, w in (rules or {}).items() if seated[:, KEYS.index(k)].any()]
    with_judge = judge is not None and seated[:, JUDGE].any()
    for t in range(start, stop):
        now, before = close[t], close[max(t-1, 0)]
        live = opened[t]
        if t > start:
            daily[t-start] = (held*slot*(now/before-1)).sum(1)
            buy, sell = (want > held) & live, (want < held) & live
            if buy.any():
                room = np.round((1-held.sum(1)*slot+sell.sum(1)*slot)/slot)
                place = np.argsort(np.argsort(-np.where(buy, chance, -1), 1, kind='stable'), 1)
                buy &= place < room[:, None]
            changed = buy | sell
            if changed.any():
                daily[t-start] -= (changed*cost*slot).sum(1)
                trades += changed.sum(1)
                if detail:
                    log += [(g['days'][t], int(i), g['keys'][col[j]], 'BUY' if buy[i, j] else 'SELL') for i, j in zip(*np.nonzero(changed))]
                entry, peak, since = np.where(buy, now, entry), np.where(buy, now, peak), np.where(buy, t, since)
                held = np.where(buy, 1., np.where(sell, 0., held))
            if pay is not None:
                fed += held@pay[t][col]
        peak = np.where(held > 0, np.maximum(peak, now), peak)
        if own is not None:
            own[t-start] = held > 0
        if not live.any():
            continue
        says = np.zeros((f, a, JUDGE))
        for i, k in signal_seats:
            says[:, :, i] = votes[k][who[i], t][:, col]*seated[:, i, None]
        me = state(held, now, entry, since, peak, t, wobble[t])
        for i, k, w in states:
            says[:, :, i] = net(w[who[i]], hide(me[..., COLS[k]], config[k]['off']))*seated[:, i, None]
        if with_judge:
            fresh = np.where(seated[:, JUDGE, None], weigh(says, me, judge[who[JUDGE]], config), weigh(says, me, None, config))
        else:
            fresh = weigh(says, me, None, config)
        chance = np.where(live, fresh, chance)
        want = np.where(held > 0, chance > SELL, chance > BUY)*1.
    return dict(daily=daily, trades=trades, fed=fed, own=own, log=log, carry=dict(held=held, entry=entry, since=since, peak=peak))


def grown(daily):
    return np.expm1(np.log1p(daily).sum(0))


def lineup(team, sense, config):
    """The sitting team in the shape simulate() wants."""
    votes = book(team, sense, config)
    picks = np.array([[0 if k in team else -1 for k in KEYS]])
    return dict(votes=votes, picks=picks, rules={k: team[k][None] for k in STATE if k in team}, judge=team['judge'][None] if 'judge' in team else None)


def coalitions(team, g, sense, config, start, stop):
    """What every possible group of subjects would have earned: one team for each, log growth each. Seats of one subject come and go together, the last fly alone."""
    line, n = lineup(team, sense, config), len(SUBJECTS)+1
    part = np.array([[i >> s & 1 for s in range(n)] for i in range(2**n)])
    where = [SUBJECTS.index(SUBJECT[k]) for k in KEYS[:-1]]+[n-1]
    line['picks'] = np.repeat(line['picks'], len(part), 0)
    return part, np.log1p(simulate(g, start, stop, config=config, mask=part[:, where], **line)['daily']).sum(0)


def look(team, config, sense, j, me):
    """One live decision on one thing, with everything the screen needs to show how it came about. sense: rows of the last day only."""
    says, cells = np.zeros(JUDGE), {}
    for i, k in enumerate(KEYS[:-1]):
        if k in team and config[k]['on']:
            x = hide(me[COLS[k]] if k in STATE else sense[k][j], config[k]['off']).astype(float)
            h, enter, leave, vote = inside(team[k], x)
            if SUBJECT[k] == 'filings' and not np.abs(x).sum():
                vote = 0.
            says[i] = vote
            cells[k] = dict(x=x, h=h, out=leave, vote=vote)
    p = float(weigh(says[None, None], me[None, None], team['judge'][None] if 'judge' in team else None, config)[0, 0])
    if 'judge' in team and config['judge']['on']:
        loud = np.array([config[k]['voice']/100*config[k]['on'] for k in KEYS[:-1]])
        x = hide(np.r_[(says*loud)@MIX, me[:2]], config['judge']['off'])
        h, enter, leave, vote = inside(team['judge'], x)
        cells['judge'] = dict(x=x, h=h, out=leave, vote=vote)
    return p, says, cells
