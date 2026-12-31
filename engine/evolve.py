"""How the office improves itself: four examination papers compete on days that came after the choice, and the programme changes when that stops working.

Every paper picks its own flies and its line-up trades pretend money forward, close by close, on prices nobody had seen when the flies were chosen. The paper
whose line-up earns most gives the sitting team. A new high of the sitting team replaces the worst paper by a changed copy of the best. Thirty percent below
the high replaces everything: flies, papers and the way flies are taught. No key, no account, no order.
"""
import random
import secrets

import numpy as np

from . import team as T
from .market import check

RUIN = -.30
LEAST, LEAD = 5, .02          # closes a line-up must have traded, and how far ahead it must be, before it takes the seats
LOOKS = dict(mix='고르게 섞은 기간', fall='내린 기간', rise='오른 기간', wild='크게 흔들린 기간', recent='가장 최근 기간')
BEATS = dict(empty='빈자리일 때보다 나음', hold='그냥 보유보다 나음', both='빈자리와 보유 둘 다보다 나음')
PROGRAMS = dict(steady='교과서를 지키며 조금씩', breed='짝짓기와 식량', nes='기울기 따라 걷기', elites='서로 다른 습성 모으기')       # tried in this order, best past result first
FIRST = dict(look='mix', beat='both', luck=.10, changed=5, drop=.30)


def paper(genes, gen=1, parent=''):
    return dict(id=secrets.token_hex(4), gen=gen, parent=parent, **genes)


def genes(p):
    return {k: p[k] for k in FIRST}


def words(p):
    return f"{LOOKS[p['look']]} · {BEATS[p['beat']]} · 우연 {p['luck']*100:.0f}% 이하 · 최대 하락 {p['drop']*100:.0f}% 이내"


def child(p, rng=random):
    """One or two answers changed."""
    g = genes(p)
    for k in rng.sample(list(g), rng.choice((1, 2))):
        g[k] = dict(look=lambda: rng.choice([x for x in LOOKS if x != g['look']]), beat=lambda: rng.choice([x for x in BEATS if x != g['beat']]),
                    luck=lambda: round(min(.3, max(.03, g['luck']*rng.choice((.6, .8, 1.3, 1.6)))), 3), changed=lambda: min(15, max(2, g['changed']+rng.choice((-2, -1, 1, 2)))),
                    drop=lambda: round(min(.5, max(.08, g['drop']*rng.choice((.7, .85, 1.2, 1.4)))), 2))[k]()
    return paper(g, p['gen']+1, p['id'])


def fresh(program='steady'):
    papers = [paper(FIRST), paper(dict(FIRST, look='fall', beat='hold')), paper(dict(FIRST, look='recent', beat='empty', luck=.2)), paper(dict(FIRST, look='wild', drop=.15))]
    return dict(program=program, papers=papers, rosters={p['id']: {} for p in papers}, books={p['id']: book() for p in papers}, main=book(), lead=papers[0]['id'], times=1, revised=0, overhauls=0, log=[])


# ---- pretend money, forward only ----
def book():
    return dict(equity=1., peak=1., day='', born='', closes=0, held={}, marks=[])


def forward(b, team, g, sense, config):
    """Trade the closes that came since this book was last looked at. The first look only sets the date."""
    days = g['days']
    if not b['day']:
        return dict(b, day=days[-1], born=days[-1])
    start = max((i for i, d in enumerate(days) if d <= b['day']), default=0)
    if start >= len(days)-1 or not team:
        return b
    keys, a = g['keys'], len(g['keys'])
    carry = dict(held=np.zeros(a), entry=np.ones(a), since=np.zeros(a), peak=np.ones(a))
    for k, (entry, since, peak) in b['held'].items():
        if k in keys:
            j = keys.index(k)
            carry['held'][j], carry['entry'][j], carry['peak'][j] = 1, entry, peak
            carry['since'][j] = max((i for i, d in enumerate(days) if d <= since), default=0)
    r = T.simulate(g, start, len(days), config=config, carry=carry, **T.lineup(team, sense, config))
    e, marks, peak = b['equity'], list(b['marks']), b['peak']
    for i, x in enumerate(r['daily'][1:, 0], start+1):
        e *= 1+float(x)
        peak = max(peak, e)
        marks.append([days[i], round(e, 5)])
    s = r['carry']
    held = {keys[j]: [float(s['entry'][0, j]), days[int(s['since'][0, j])], float(s['peak'][0, j])] for j in np.flatnonzero(s['held'][0])}
    return dict(b, equity=e, peak=peak, day=days[-1], closes=b['closes']+len(days)-1-start, held=held, marks=marks[-400:])


def merit(b):
    """A few lucky days count for little."""
    return (b['equity']-1)*b['closes']/(b['closes']+20)


# ---- what follows from it ----
def grade(e, seat, fly, grades):
    """The applicant joins every line-up whose paper prefers it to the one on that desk."""
    for p in e['papers']:
        s = grades.get(p['id'])
        now = e['rosters'][p['id']].get(seat)
        if s is not None and (now is None or s > now['score']):
            e['rosters'][p['id']][seat] = dict(id=fly['id'], name=fly['name'], w=fly['w'], score=round(float(s), 5))


def leader(e):
    """The paper whose line-up should sit: the present one unless another is clearly ahead after enough closes."""
    best = max(e['papers'], key=lambda p: merit(e['books'][p['id']]))['id']
    b, now = e['books'][best], e['books'].get(e['lead'])
    ready = b['closes'] >= LEAST and len(e['rosters'][best]) == len(T.KEYS)
    return best if best != e['lead'] and ready and (now is None or merit(b) > merit(now)+LEAD) else e['lead']


def say(e, day, kind, text):
    e['log'] = (e['log']+[dict(day=day, kind=kind, text=text)])[-60:]


def revise(e, day, rng=random):
    """A new high: the paper that did best stays, the one that did worst makes room for a changed copy of the best."""
    order = sorted(e['papers'], key=lambda p: merit(e['books'][p['id']]))
    best, worst = order[-1], next(p for p in order if p['id'] != e['lead'])
    if best['id'] == worst['id']:
        return
    new = child(best, rng)
    e['papers'] = [new if p['id'] == worst['id'] else p for p in e['papers']]
    for part, value in (('rosters', {k: dict(f) for k, f in e['rosters'][best['id']].items()}), ('books', book())):
        e[part].pop(worst['id'])
        e[part][new['id']] = value
    e['revised'] += 1
    say(e, day, 'high', f"모의 수익률이 최고점({(e['main']['peak']-1)*100:+.1f}%)을 새로 써서 시험지를 고쳤습니다. 버린 것: {words(worst)}. 새것: {words(new)}.")


def overhaul(e, day):
    """Down thirty percent from the high: nothing is kept but the record of what failed."""
    names = list(PROGRAMS)
    new = fresh(names[(names.index(e['program'])+1) % len(names)])
    fall = e['main']['equity']/e['main']['peak']-1
    new.update(times=e['times']+1, revised=e['revised'], overhauls=e['overhauls']+1, log=e['log'])
    say(new, day, 'ruin', f"고점에서 {fall*100:.0f}%까지 내려와 초파리와 시험지를 모두 바꾸고, 학습을 ‘{PROGRAMS[e['program']]}’에서 ‘{PROGRAMS[new['program']]}’로 바꿨습니다.")
    return new


def settle(e, books, main, rng=random):
    """Take in the new closes. Returns the state, and 'ruin', 'lead' or '' for what the office has to do."""
    before = e['main']
    e['books'].update({k: b for k, b in books.items() if k in e['books']})
    e['main'] = main
    if main['closes'] == before['closes']:
        return e, ''
    if main['equity']/main['peak']-1 <= RUIN:
        return overhaul(e, main['day']), 'ruin'
    if main['peak'] > before['peak']:
        revise(e, main['day'], rng)
    best = leader(e)
    if best != e['lead']:
        e['lead'] = best
        p = next(p for p in e['papers'] if p['id'] == best)
        say(e, main['day'], 'lead', f"새 시세에서 더 번 시험지의 팀이 본팀이 됐습니다: {words(p)}.")
        return e, 'lead'
    return e, ''


def show(e):
    m = e['main']
    rows = [dict(id=p['id'], gen=p['gen'], text=words(p), gain=e['books'][p['id']]['equity']-1, closes=e['books'][p['id']]['closes'], seats=len(e['rosters'][p['id']]), lead=p['id'] == e['lead']) for p in e['papers']]
    return dict(program=PROGRAMS[e['program']], papers=rows, gain=m['equity']-1, peak=m['peak']-1, fall=m['equity']/m['peak']-1, ruin=RUIN, closes=m['closes'], born=m['born'], marks=m['marks'][-120:],
                times=e['times'], revised=e['revised'], overhauls=e['overhauls'], log=e['log'][-12:])


def valid(e):
    ids = [p['id'] for p in e['papers']]
    check(e['program'] in PROGRAMS and len(ids) == 4 and set(ids) == set(e['rosters']) == set(e['books']) and e['lead'] in ids, '시험지 기록이 맞지 않습니다.')
    return e
