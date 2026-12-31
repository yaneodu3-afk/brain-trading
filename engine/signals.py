"""A sentence becomes a signal the flies can see. Prices and public insider filings only; every signal at day t uses nothing later than day t."""
from bisect import bisect_right
import re
import unicodedata

import numpy as np

from .experiment import rsi
from .market import check

MOST = 3            # signals joined in one sentence
LATE = 5            # joined with others, a one-day event still counts for this many sessions
UNIT = dict(일=1, 주=5, 개월=21, 달=21, 년=252)
WORD = dict(하루=1, 이틀=2, 사흘=3, 나흘=4, 닷새=5, 일주일=5, 한달=21, 두달=42, 석달=63, 반년=126, 일년=252)
TIMES = dict(두=2, 세=3, 네=4, 다섯=5, 열=10)
SPAN = r'(?:(\d{1,3})(일|주|개월|달|년)|(하루|이틀|사흘|나흘|닷새|일주일|한달|두달|석달|반년|일년))'
UP, DOWN = r'상승|오르|올라|올랐|급등|뛰|양봉', r'하락|떨어|급락|빠지|빠진|빠졌|내리|내려|내렸|음봉'
EVENT = ('insider', 'cross', 'macd', 'block')
OTHER = r'볼린저|일목|피보나치|엘리어트|호가|매물대|뉴스|기사|실적|매출|금리|환율|물가|per\b|pbr|eps|배당|공매도|외국인|기관|연준|유튜브|트위터|날씨|선물|옵션'


def squash(text):
    text = re.sub(r'(?<=[가-힣])과\s+(?=매[수도])', '과·', text)        # 'A과 매수봉' is 'A and a buying candle', not 'overbought'
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', text).lower()).replace('−', '-').replace('퍼센트', '%').replace('프로', '%')


def _span(m, i, default):
    if m[i]:
        return max(1, min(252, int(m[i])*UNIT[m[i+1]]))
    return WORD[m[i+2]] if m[i+2] else default


def _insider(m, q):
    near = q[m.start():m.end()+14]
    if re.search(r'여러|동시|세명|3명|무더기|몰려|함께|cluster', near):
        return ['insider', 'cluster']
    sell = re.search(r'매도|팔|sell|sale', near)
    buy = re.search(r'매수|사면|사들|사는|샀|산다|buy|purchase', near)
    return ['insider', 'sell' if sell and not (buy and buy.start() < sell.start()) else 'buy']


def _rsi(m, q):
    n = int(m[1]) if m[1] else 0
    word = m[0]
    if re.search(r'과매수|과열|이상|초과|위|넘|높', word):
        return ['rsi', 'over', n or 70]
    if re.search(r'과매도|침체|이하|미만|밑|아래|낮', word) or not n:
        return ['rsi', 'under', n or 30]
    return ['rsi', 'under' if n <= 50 else 'over', n]


def _volume(m, q):
    near = m[0]
    k = float(m[1]) if m[1] else TIMES[m[2]] if m[2] else 0
    if re.search(r'줄|감소|적|마르|말라|조용', near):
        return ['volume', 'under', .5]
    return ['volume', 'over', k or 2.]


def _cross(m, q):
    a, b = int(m[1]), int(m[2])
    down = bool(re.search(r'하향|아래|이탈|깨|데드', m[0]))
    # "the short line crosses the long one" said either way round
    return ['cross', 'down' if down != (a > b) else 'up', min(a, b), max(a, b)]


def _under(m, q):
    """'under the 60-day line falls the 20-day line': the second line is the one that moves."""
    a, b, down = int(m[1]), int(m[3]), m[2] == '아래'
    return ['cross', 'down' if down == (b < a) else 'up', min(a, b), max(a, b)]


def _edge(m, q):
    low = re.search(r'저가|저점|최저', m[4])
    return ['edge', 'low' if low else 'high', max(5, _span(m, 1, 252 if m[4] in ('신고가', '신저가') else 20))]


RULES = (
    ('block', r'(?:매도|하락|약세|공급)?(?:오더블[록럭]|orderblock)', lambda m, q: ['block', 'down' if re.search('매도|하락|약세|공급', m[0]) else 'up']),
    ('insider', r'(?:finviz|핀비즈)?(?:의)?(?:내부(?:자|거래)|임원|경영진|대주주|ceo|cfo|insider|form4|폼4|finviz|핀비즈)(?:거래|들|들이|가|이|의)?(?:매수|매도|공시)?', _insider),
    ('macd', r'macd.{0,5}?(?:하향|데드|매도|아래)(?:크로스|돌파|전환|신호)?|macd.{0,3}?골든크로스|macd', lambda m, q: ['macd', 'down' if re.search('하향|데드|매도|아래', m[0]) else 'up']),
    ('cross', r'(\d{1,3})일선(?:의)?(위|아래)로(\d{1,3})일선(?:이|가)?(?:상향|하향)?(?:돌파|이탈|넘|내려|올라|뚫|깨)?', _under),
    ('cross', r'(\d{1,3})일(?:이동평균|이평)?선?(?:이|가|과|와|을|를)?(\d{1,3})일(?:이동평균|이평)?선?(?:을|를|에|의|과|와)?.{0,4}?(?:상향돌파|하향돌파|상향|하향|골든|데드|돌파|위|아래|이탈|넘|뚫|깨|교차)(?:크로스)?', _cross),
    ('cross', r'골든크로스|이평선(?:상향)?돌파|이동평균(?:선)?(?:상향)?돌파|이동평균교차', lambda m, q: ['cross', 'up', 20, 60]),
    ('cross', r'데드크로스|이평선(?:하향|이탈)|이동평균(?:선)?(?:하향|이탈)', lambda m, q: ['cross', 'down', 20, 60]),
    ('line', r'(\d{1,3})일(?:이동평균|이평)?선(?:을|를|보다|의)?(위|아래|밑|돌파|이탈|깨|넘|높|낮|지지)', lambda m, q: ['line', 'under' if m[2] in ('아래', '밑', '이탈', '깨', '낮') else 'over', int(m[1])]),
    ('edge', SPAN+r'?(?:간|동안|중|만에|내|이래)?(?:의)?(신고가|전고점|최고가|최고점|고점|신저가|전저점|최저가|최저점|저점)(?:을|를)?(?:돌파|갱신|경신|이탈|붕괴)?', _edge),
    ('run', r'(?:(\d{1,2})일|(이틀|사흘|나흘|닷새))(?:연속|째|내리)(?:으로)?('+UP+'|'+DOWN+')', lambda m, q: ['run', 'up' if re.fullmatch(UP, m[3]) else 'down', int(m[1]) if m[1] else WORD[m[2]]]),
    ('move', SPAN+r'(?:간|동안|만에|새|사이|안에|에)?(?:에)?[-+]?(\d{1,2})%(?:이상|넘게|씩)?('+UP+'|'+DOWN+')', lambda m, q: ['move', 'up' if re.fullmatch(UP, m[5]) else 'down', min(60, _span(m, 1, 5)), int(m[4])]),
    ('move', r'(?<!%)(?<!%이상)(?:급락|폭락)', lambda m, q: ['move', 'down', 5, 10]),
    ('move', r'(?<!%)(?<!%이상)(?:급등|폭등)', lambda m, q: ['move', 'up', 5, 10]),
    ('move', r'눌림목?|조정받', lambda m, q: ['move', 'down', 5, 5]),
    ('rsi', r'(?:rsi|상대강도)(?:지수)?(?:\(14\))?(?:가|이|는|은)?(\d{1,2})?(?:을|를|보다)?(?:이하|미만|밑|아래|낮|이상|초과|위|넘|높|과매도|과매수|침체|과열)?', _rsi),
    ('rsi', r'()과매도(?!봉|세)|()과매수(?!봉|세)|()침체권?|()과열권?', lambda m, q: ['rsi', *(('over', 70) if re.search('과매수|과열', m[0]) else ('under', 30))]),
    ('volume', r'(?:거래량|거래대금|volume)(?:이|은|을)?(?:\d+일)?(?:평소|평균)?(?:의|보다|대비)?(?:(\d{1,2}(?:\.\d)?)배|(두|세|네|다섯|열)배)?(?:이상|넘게)?(?:으로)?(?:급증|증가|늘|많|터지|터진|폭발|줄|감소|적|마르|말라)?', _volume),
    ('wild', r'변동성(?:이|은|을)?(?:줄|낮|작|축소|감소)|변동성', lambda m, q: ['wild', 'over' if m[0] == '변동성' else 'under']),
    ('trend', r'(?:상승추세|우상향|오름세|상승장|상승세|모멘텀|하락추세|우하향|내림세|하락장|하락세)', lambda m, q: ['trend', 'down' if re.search('하락|우하향|내림', m[0]) else 'up', 20]),
)


def scan(q):
    """Every signal named in squashed text, as (start, end, signal), in reading order."""
    found = []
    for _, pattern, build in RULES:
        for m in re.finditer(pattern, q):
            if m.end() > m.start() and not any(m.start() < e and s < m.end() for s, e, _ in found):
                found.append((m.start(), m.end(), build(m, q)))
    return sorted(found)


def valid(signal):
    """One to three atoms, each exactly in the shape this file makes. Anything else is refused."""
    if not isinstance(signal, list) or not 1 <= len(signal) <= MOST:
        return False
    for a in signal:
        if not isinstance(a, list) or not a or any(type(v) not in (str, int, float) for v in a):
            return False
        kind, rest = a[0], a[1:]
        whole = all(type(v) is int for v in rest[1:])
        ok = (kind == 'insider' and rest in (['buy'], ['sell'], ['cluster'])
              or kind == 'rsi' and len(rest) == 2 and rest[0] in ('under', 'over') and whole and 1 <= rest[1] <= 99
              or kind == 'volume' and len(rest) == 2 and rest[0] in ('under', 'over') and .1 <= rest[1] <= 20
              or kind == 'cross' and len(rest) == 3 and rest[0] in ('up', 'down') and whole and 1 <= rest[1] < rest[2] <= 252
              or kind == 'line' and len(rest) == 2 and rest[0] in ('under', 'over') and whole and 2 <= rest[1] <= 252
              or kind == 'edge' and len(rest) == 2 and rest[0] in ('high', 'low') and whole and 5 <= rest[1] <= 252
              or kind == 'run' and len(rest) == 2 and rest[0] in ('up', 'down') and whole and 2 <= rest[1] <= 15
              or kind == 'move' and len(rest) == 3 and rest[0] in ('up', 'down') and whole and 1 <= rest[1] <= 60 and 1 <= rest[2] <= 90
              or kind == 'macd' and rest in (['up'], ['down'])
              or kind == 'block' and rest in (['up'], ['down'])
              or kind == 'wild' and rest in (['over'], ['under'])
              or kind == 'trend' and len(rest) == 2 and rest[0] in ('up', 'down') and whole and 5 <= rest[1] <= 120)
        if not ok:
            return False
    return True


def read(name):
    """The signal a sentence means, or None."""
    q = squash(name)
    if re.search(OTHER, q):
        return None
    got = []
    for _, _, atom in scan(q):
        if atom not in got:
            got.append(atom)
    return got if valid(got) else None


def _long(n):
    return {252: '52주', 126: '반년', 63: '석 달', 21: '한 달'}.get(n, f'{n}일')


def one(a):
    kind, way, *n = a
    if kind == 'insider':
        return dict(buy='내부자 매수 공시', sell='내부자 매도 공시', cluster='내부자 3명 이상 매수')[way]
    if kind == 'rsi':
        return f"RSI {n[0]} {'이하' if way == 'under' else '이상'}"
    if kind == 'volume':
        return f"거래량 평소의 {n[0]:g}배 {'이하' if way == 'under' else '이상'}"
    if kind == 'cross':
        return f"{n[0]}일선이 {n[1]}일선 {'위로' if way == 'up' else '아래로'} 돌파"
    if kind == 'line':
        return f"{n[0]}일선 {'위' if way == 'over' else '아래'}"
    if kind == 'edge':
        return f"{_long(n[0])} {'최고가 돌파' if way == 'high' else '최저가 이탈'}"
    if kind == 'run':
        return f"{n[0]}일 연속 {'상승' if way == 'up' else '하락'}"
    if kind == 'move':
        return f"{n[0]}일 동안 {n[1]}% 이상 {'상승' if way == 'up' else '하락'}"
    if kind == 'macd':
        return f"MACD {'상승' if way == 'up' else '하락'} 전환"
    if kind == 'block':
        return '매수 오더블록에 되돌아옴' if way == 'up' else '매도 오더블록에 되돌아옴'
    if kind == 'wild':
        return '변동성 확대' if way == 'over' else '변동성 축소'
    return f"{n[0]}일 {'상승' if way == 'up' else '하락'} 추세"


def label(signal):
    return ' + '.join(one(a) for a in signal)


def insider(signal):
    return any(a[0] == 'insider' for a in signal)


def _mean(a, n):
    s = np.cumsum(np.r_[0., a])
    k = np.arange(1, len(a)+1)
    return (s[1:]-s[np.maximum(k-n, 0)])/np.minimum(k, n)


def _before(a, n, pick):
    """The edge of the n days before today."""
    pad = np.r_[np.full(n, a[0]), a[:-1]]
    return pick(np.lib.stride_tricks.sliding_window_view(pad, n), axis=1)


def _ema(a, n):
    out, k = np.empty(len(a)), 2/(n+1)
    out[0] = a[0]
    for t in range(1, len(a)):
        out[t] = out[t-1]+k*(a[t]-out[t-1])
    return out


def _turn(over, wait, up):
    now = over if up else ~over
    out = np.r_[False, now[1:] & ~now[:-1]]
    out[:wait] = False
    return out


def _blocks(c, h, l, up):
    """The day price first comes back to an order block: the last candle against a strong move, whose range the move then broke within three days.

    Daily prices here have no opening price, so a candle's colour is judged against the close before it. A block is used once, dies after 40
    days, or when a close goes through it.
    """
    if not up:
        c, h, l = -c, -l, -h
    n, out = len(c), np.zeros(len(c), bool)
    r = np.r_[0., np.diff(c)]
    wide = np.sqrt(np.maximum(_mean(r*r, 60), 1e-18))
    live = []
    for t in range(62, n):
        keep = []
        for born, low, high in live:
            if c[t] < low or t-born > 40:
                continue
            if l[t] <= high:
                out[t] = True
            else:
                keep.append((born, low, high))
        live = keep
        for d in (t-1, t-2, t-3):               # the newest candle against the move that this close has just broken away from
            if r[d] < 0:
                if c[t] > h[d] and c[t-1] <= h[d] and c[t]-c[d] >= 2*wide[d]:
                    live.append((t, l[d], h[d]))
                break
    return out


def _atom(a, days, c, h, l, v, filings):
    kind, way, *n = a
    t = np.arange(len(c))
    if kind == 'insider':
        out = np.zeros(len(c), bool)
        for day, what in filings or ():
            i = bisect_right(days, day)      # published after the close at the latest, so the next session is the first to know
            if what == way and 0 < i < len(days):
                out[i] = True
        return out
    if kind == 'rsi':
        r = np.nan_to_num(rsi(c), nan=50.)
        return (r <= n[0] if way == 'under' else r >= n[0]) & (t >= 15)
    if kind == 'volume':
        usual = np.r_[0., _mean(v, 20)[:-1]]
        return (v >= n[0]*usual if way == 'over' else v <= n[0]*usual) & (t >= 20) & (usual > 0) & (v > 0)
    if kind == 'cross':
        return _turn(_mean(c, n[0]) > _mean(c, n[1]), n[1], way == 'up')
    if kind == 'line':
        m = _mean(c, n[0])
        return (c > m if way == 'over' else c < m) & (t >= n[0])
    if kind == 'edge':
        return (c > _before(h, n[0], np.max) if way == 'high' else c < _before(l, n[0], np.min)) & (t >= n[0])
    if kind == 'run':
        step = np.r_[False, c[1:] > c[:-1] if way == 'up' else c[1:] < c[:-1]]
        return (_mean(step*1., n[0]) > 1-1e-9) & (t >= n[0])
    if kind == 'move':
        r = c/c[np.maximum(t-n[0], 0)]-1
        return (r >= n[1]/100 if way == 'up' else r <= -n[1]/100) & (t >= n[0])
    if kind == 'macd':
        line = _ema(c, 12)-_ema(c, 26)
        return _turn(line > _ema(line, 9), 35, way == 'up')
    if kind == 'block':
        return _blocks(np.log(c), np.log(h), np.log(l), way == 'up')
    if kind == 'wild':
        r = np.r_[0., np.diff(np.log(c))]
        near, wide = np.sqrt(_mean(r*r, 20)), np.sqrt(_mean(r*r, 60))
        return (near >= 1.4*wide if way == 'over' else near <= .7*wide) & (t >= 60) & (wide > 0)
    r = c-c[np.maximum(t-n[0], 0)]
    return (r > 0 if way == 'up' else r < 0) & (t >= n[0])


def fires(signal, rows, filings=None):
    """On which of these closes the signal is on. rows: [day, close, high, low, volume]"""
    days = [r[0] for r in rows]
    c, h, l, v = np.array([r[1:] for r in rows], float).T
    out = np.ones(len(rows), bool)
    for a in signal:
        on = _atom(a, days, c, h, l, v, filings)
        if len(signal) > 1 and a[0] in EVENT:
            on = _mean(on*1., LATE) > 0
        out &= on
    return out


def cue(on, days):
    """What the input cell shows: full at the signal, then fading out over the days the outcome is measured on."""
    t = np.arange(len(on))
    last = np.maximum.accumulate(np.where(on, t, -10**6))
    return np.clip(1-(t-last)/days, 0, 1)


def ask(name):
    """For the screen: what was understood, or how to say it."""
    signal = read(name)
    if signal:
        return dict(signal=signal, label=label(signal))
    check(not re.search(OTHER, squash(name)), '아직 볼 수 없는 신호입니다. 뉴스, 실적, 금리, 볼린저밴드, 매물대, 호가는 입력으로 쓰지 못합니다. RSI, 거래량, 이동평균, 신고가, 오더블록, 내부자 공시는 됩니다.')
    return None
