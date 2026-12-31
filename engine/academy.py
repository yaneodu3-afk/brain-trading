"""Find a missing investing skill, look for it where creators publish, then test it here.

Sources are the RSS feeds TradingView and Seeking Alpha publish for readers. YouTube forbids automated
collection, so a video is learned only from words the user chooses to paste. Text is matched against fixed
patterns in memory and dropped. Titles and links remain, for credit. Nothing here can place an order.
"""
from copy import deepcopy
import html
import json
import re
import threading
import time
import xml.etree.ElementTree as ET
from urllib.parse import quote, urlsplit

from . import edition, experiment, sources, toss, watch, weekly

FEEDS = {
    'tradingview': ('트레이딩뷰', ('https://kr.tradingview.com/feed/', 'https://www.tradingview.com/feed/')),
    'seekingalpha': ('시킹알파', ('https://kr.seekingalpha.com/feed.xml',)),
}
CREATORS = {
    'shipalnam': ('쉽알남', 'tech'), 'orlando': ('올랜도킴', 'fund'),
    'tradingview': ('트레이딩뷰', 'tech'), 'seekingalpha': ('시킹알파', 'fund'), 'other': ('직접 입력', 'tech'),
}
HOSTS = {'www.youtube.com', 'youtube.com', 'm.youtube.com', 'youtu.be', 'kr.tradingview.com', 'www.tradingview.com',
         'kr.seekingalpha.com', 'seekingalpha.com'}
LIMIT = 40

# kind: title, pattern, why it is worth testing, style of the fly that studies it, default numbers, rule text.
TECH = {
    'breakout': ('전고점 돌파', r'돌파|break ?out', '새로운 상승이 시작되는 순간을 잡기 위해', 0, [20, 10],
                 '종가가 직전 {0}일 최고가를 넘으면 진입하고 직전 {1}일 최저가 아래로 내려가면 청산'),
    'volbreak': ('거래량 동반 돌파', r'(?:거래량|volume).{0,40}(?:돌파|break ?out)|(?:돌파|break ?out).{0,40}(?:거래량|volume)',
                 '거래가 붙지 않은 가짜 돌파를 걸러내기 위해', 0, [20, 150, 10],
                 '종가가 직전 {0}일 최고가를 넘고 거래량이 20일 평균의 {1}% 이상이면 진입하고 직전 {2}일 최저가 아래면 청산'),
    'support': ('지지선 반등', r'지지|support', '하락하던 가격이 버티는 자리를 찾기 위해', 2, [20, 2],
                '저가가 직전 {0}일 최저가의 {1}% 안까지 내려온 뒤 오르며 마감하면 진입하고, 지지선이 깨지거나 전고점에 닿으면 청산'),
    'stoch': ('스토캐스틱', r'스토캐스틱|stochastic', '단기 과열과 침체를 더 민감하게 보기 위해', 1, [14, 3, 20, 80],
              '스토캐스틱({0}·{1})이 {2} 아래에서 신호선을 상향 돌파하면 진입하고 {3} 위에서 하향 돌파하면 청산'),
    'diverge': ('RSI 다이버전스', r'다이버전스|divergence', '가격과 힘의 방향이 엇갈리는 반전 신호를 찾기 위해', 1, [14, 35],
                '최근 {1}일 안에서 가격 저점은 낮아졌는데 {0}일 RSI 저점이 높아지면 진입하고, 반대 신호가 나오거나 RSI가 70을 넘으면 청산'),
    'boll': ('볼린저밴드', r'볼린저|bollinger', '평소 움직임을 벗어난 가격이 되돌아오는지 보기 위해', 2, [20, 2],
             '종가가 {0}일 평균에서 표준편차 {1}배 아래로 내려가면 진입하고 평균을 회복하면 청산'),
}
FUND = {
    'cash': ('잉여현금흐름', r'현금흐름|free cash flow|cash flow|\bFCF\b', '영업으로 번 현금에서 설비투자를 뺀 금액이 0보다 큰지 봅니다'),
    'debt': ('부채 부담', r'부채|레버리지|leverage|\bdebt\b|balance sheet', '총자산에서 부채가 차지하는 비율이 70% 이하인지 봅니다'),
    'growth': ('실적 성장', r'실적 성장|매출 성장|\bgrowth\b|growing|accelerat', '매출과 순이익이 모두 전년보다 늘었는지 봅니다'),
    'value': ('적정가 대비 가격', r'저평가|고평가|밸류에이션|valuation|undervalued|overvalued|upside|multiple', '추정 적정가보다 20% 이상 싼지 봅니다'),
    'quality': ('자본 수익성', r'\bROE\b|\bROIC\b|수익성|profitab|margins?\b', '최근 12개월 ROE가 15% 이상인지 봅니다'),
    'dividend': ('배당 안정성', r'배당|dividend|yield', '배당금이 현금흐름으로 감당되는지 봐야 합니다'),
    'cycle': ('업황 사이클', r'사이클|업황|supercycle|\bcycle\b|past its peak', '업황이 정점인지 회복기인지 봐야 합니다'),
    'moat': ('경쟁 우위', r'해자|경쟁 우위|\bmoat\b|competitive advantage', '경쟁사가 따라오기 어려운 강점이 있는지 봐야 합니다'),
}
# Drawn by eye. Two people get two different charts, so a result could not be reproduced.
SUBJECTIVE = {'피보나치 되돌림': r'피보나치|fibonacci|\bfib\b', '엘리어트 파동': r'엘리어트|elliott',
              '유동성·BOS 구조': r'\bBOS\b|\bMSS\b|CHoCH|order block|liquidity sweep|유동성 스윕'}
NOT_COLLECTED = ('dividend', 'cycle', 'moat')


def tags(text):
    found = [k for k, v in TECH.items() if re.search(v[1], text, re.I)]
    # A volume breakout is a stricter breakout. Study the specific one.
    if 'volbreak' in found:
        found.remove('breakout')
    return (found, [k for k, v in FUND.items() if re.search(v[1], text, re.I)],
            [k for k, p in SUBJECTIVE.items() if re.search(p, text, re.I)])


def numbers(kind, text):
    """Use a creator's own numbers when they are stated plainly. Otherwise the widely used defaults."""
    base = list(TECH[kind][4])
    def grab(pattern, lo, hi):
        m = re.search(pattern, text, re.I)
        return int(m[1]) if m and lo <= int(m[1]) <= hi else None
    # '12월 27일 고점' is a date. A period needs a word that only a period takes.
    if kind in ('breakout', 'volbreak'):
        n = (grab(r'(?<!월)(?<!월 )(?<!\d)(\d{1,3})\s*일\s*신고가', 5, 120)
             or grab(r'(?:직전|최근|지난)\s*(\d{1,3})\s*일(?:간|\s*동안)?(?:의)?\s*(?:최고가|고점|고가)', 5, 120)
             or grab(r'(\d{1,3})[- ]day high', 5, 120))
        base[0] = n or base[0]
        v = grab(r'거래량[^.\n]{0,20}?(\d{3})\s*%', 110, 500)
        if kind == 'volbreak' and v:
            base[1] = v
            n = v
    elif kind == 'support':
        n = (grab(r'(?<!월)(?<!월 )(?<!\d)(\d{1,3})\s*일\s*신저가', 5, 120)
             or grab(r'(?:직전|최근|지난)\s*(\d{1,3})\s*일(?:간|\s*동안)?(?:의)?\s*(?:최저가|저점|저가)', 5, 120))
        base[0] = n or base[0]
    elif kind == 'boll':
        n = grab(r'(?<!월)(?<!월 )(?<!\d)(\d{1,2})\s*일선?\s*(?:기준\s*)?볼린저', 5, 60) or grab(r'볼린저[^.\n]{0,12}?(\d{2})\s*[,일]', 5, 60)
        base[0] = n or base[0]
    elif kind == 'stoch':
        m = re.search(r'(?:스토캐스틱|stochastic)[^.\n]{0,14}?(\d{1,2})\s*[,·/]\s*(\d)\b', text, re.I)
        n = m and 5 <= int(m[1]) <= 30 and 2 <= int(m[2]) <= 9
        if n:
            base[:2] = int(m[1]), int(m[2])
    else:
        n = grab(r'(?<!월)(?<!월 )(?<!\d)(\d{1,2})일\s*RSI', 5, 30)
        base[0] = n or base[0]
    return base, bool(n)


def spec(kind, text=''):
    title, _, reason, style, _, rule = TECH[kind]
    params, stated = numbers(kind, text)
    return dict(key=kind+'-'+'-'.join(map(str, params)), kind=kind, title=title, reason=reason, style=style,
                params=params, rule=rule.format(*params), section='', paragraph=0, stated=stated)


def items(raw):
    if len(raw) > 3_000_000 or re.search(br'<!DOCTYPE|<!ENTITY', raw, re.I):
        raise ValueError('피드 형식')
    out = []
    for x in ET.fromstring(raw).iter('item'):
        title = ' '.join((x.findtext('title') or '').split())[:160]
        link = (x.findtext('link') or '').split('?')[0]
        body = html.unescape(re.sub(r'<[^>]+>', ' ', x.findtext('description') or ''))[:12000]
        if title and lawful(link):
            out.append((title, link, title+'\n'+body))
    return out[:60]


def lawful(link):
    try:
        p = urlsplit(link)
        return p.scheme == 'https' and p.netloc in HOSTS and len(link) < 400 and not re.search(r'[\s<>"\\]', link)
    except (ValueError, TypeError, AttributeError):
        return False


def lens(kind, x):
    """Value, whether it passes, and the text shown. None means this company has no such figure."""
    r = x.get('research') or {}
    def n(k):
        return r[k] if type(r.get(k)) in (int, float) else None
    if kind == 'cash' and n('cfo') is not None and n('capex') is not None:
        v = n('cfo')-abs(n('capex'))
        unit = f'{v/1e8:,.0f}억원' if x['market'] == 'KR' else f'{v/1e6:,.0f}백만 달러'
        return v > 0, unit
    if kind == 'debt' and n('assets') and n('liabilities') is not None:
        v = n('liabilities')/n('assets')
        return v <= .7, f'부채 {v:.0%}'
    if kind == 'growth' and n('salesGrowth') is not None and n('profitGrowth') is not None:
        return min(n('salesGrowth'), n('profitGrowth')) > 0, f"매출 {n('salesGrowth'):+.1f}% · 순익 {n('profitGrowth'):+.1f}%"
    if kind == 'value':
        m = ((x.get('analysis') or {}).get('valuation') or {}).get('margin')
        return None if m is None else (m >= .2, f'안전마진 {m:.0%}')
    if kind == 'quality' and n('roe') is not None:
        return n('roe') >= 15, f"ROE {n('roe'):.1f}%"
    return None


def wanted(book, done, past):
    """Rank skills that were never tested by how many current candidates they would help with."""
    rows = [s for k, s in book['stocks'].items() if k not in book.get('issues', {}) and (s.get('analysis') or {}).get('tech')]
    need = {}
    def add(kind, hit, text):
        if kind not in done and hit:
            need[kind] = (len(hit), text(hit[0]))
    def t(s):
        return s['analysis']['tech']
    add('diverge', [s for s in rows if s['analysis'].get('buy') and t(s)['signal'] == '매도'],
        lambda s: f"{s['name']}의 기업 분석은 매수 검토인데 차트는 매도예요. 반전 신호를 확인할 기술이 없습니다.")
    add('support', [s for s in rows if t(s)['returns'][3] < -.12],
        lambda s: f"{s['name']}의 60거래일 등락이 {t(s)['returns'][3]:+.1%}예요. 어디서 버티는지 판단할 기술이 없습니다.")
    add('breakout', [s for s in rows if t(s)['highDist'] > -.06],
        lambda s: f"{s['name']}의 가격이 1년 고점에 가까운 상태예요. 돌파를 판단할 기술이 없습니다.")
    add('boll', [s for s in rows if t(s)['vol'] > t(s)['vol60']*1.15],
        lambda s: f"{s['name']}의 최근 변동성이 평소보다 커진 상태예요. 정상 범위를 벗어났는지 볼 기술이 없습니다.")
    add('stoch', [s for s in rows if 40 < t(s)['rsi'] < 60],
        lambda s: f"{s['name']}의 RSI가 중간({t(s)['rsi']:.0f})이에요. 과열과 침체를 구분할 다른 기술이 없습니다.")
    add('volbreak', [s for s in rows if t(s)['volume'] < .7],
        lambda s: f"{s['name']}의 거래량이 평균의 {t(s)['volume']:.2f}배예요. 가짜 돌파를 걸러낼 기술이 없습니다.")
    return sorted(((k, *v) for k, v in need.items()), key=lambda r: (past.count(r[0]), -r[1]))


def stuck(book, done, past):
    """The fundamental view that would explain most of the companies currently on hold."""
    held = {}
    for s in book['stocks'].values():
        for x in (s.get('analysis') or {}).get('steps', []):
            if x['errors']:
                held.setdefault(x['title'], []).append(s['name'])
    name, who = max(held.items(), key=lambda r: len(r[1]), default=('', []))
    why = (f"후보 {len(book['stocks'])}곳 중 {len(who)}곳이 ‘{name}’ 단계에서 막힌 상태예요. 다른 관점으로 기업을 확인합니다." if who else
           '후보 기업을 한 가지 관점으로만 보지 않으려고 새로운 분석 관점을 찾습니다.')
    return [k for k in sorted(FUND, key=past.count) if k not in done], why


class Academy:
    def __init__(self, lab):
        self.lab = lab
        self.app = lab.app
        self.journal = lab.journal
        self.path = lab.root/'academy.json'
        self.running = False
        self.progress = ''
        self.next = 0
        self.fault = ''
        self.data = dict(v=1, day='', last='', history=[], views=[], feeds={}, issue='')
        if self.path.is_file():
            try:
                saved = json.loads(self.path.read_text(encoding='utf-8'))
                if saved.get('v') != 1 or not self.data.keys() <= saved.keys():
                    raise ValueError
                self.data = saved
            except (OSError, ValueError, TypeError, AttributeError):
                self.fault = '기술 학습 기록을 읽지 못했습니다. 기존 파일을 보존하고 학습을 멈췄습니다.'
        lab.academy = self

    # ---- shared inbox. Lab owns its file and lock, so both writers go through it. ----
    def _tested(self):
        return {r.get('kind') for r in self.lab.data['reports']}

    def _publish(self, reports, models, change):
        with self.app.lock, self.lab.lock:
            from .lab import atomic
            self.lab.root.mkdir(mode=0o700, parents=True, exist_ok=True)
            d = dict(self.data)
            change(d)
            atomic(self.path, json.dumps(d, ensure_ascii=False, allow_nan=False).encode())
            self.data = d
            lab = self.lab.data
            known = {r['key'] for r in lab['reports']}
            fresh = [r for r in reports if r['key'] not in known]
            credit = {r['key']: r['sources'] for r in reports if r['key'] in known}
            if fresh or credit:
                old = []
                for r in lab['reports']:
                    if r['key'] in credit:
                        have = {s['link'] for s in r.get('sources', [])}
                        r = dict(r, sources=(r.get('sources', [])+[s for s in credit[r['key']] if s['link'] not in have])[:5])
                    old.append(r)
                self.lab._save(dict(lab, reports=fresh+old, models={**lab['models'], **models}))
            self.lab.rev += 1
            return fresh

    def view(self):
        d, tested = self.data, {}
        for r in self.lab.data['reports']:
            tested.setdefault(r.get('kind'), r)
        tech = [dict(kind=k, title=v[0], state='tested' if k in tested else 'missing',
                     verdict=((tested.get(k) or {}).get('stat') or {}).get('verdict', '')) for k, v in TECH.items()]
        for k, name in (('rsi', 'RSI 과매도'), ('macd', 'MACD'), ('obv', '누적 거래량'), ('ma', '이동평균 교차')):
            tech.insert(0, dict(kind=k, title=name, state='tested' if k in tested else 'missing',
                                verdict=((tested.get(k) or {}).get('stat') or {}).get('verdict', '')))
        seen = {v['kind'] for v in d['views']}
        fund = [dict(kind=k, title=v[0], verdict='', state='nodata' if k in NOT_COLLECTED else
                     'tested' if k in seen else 'missing') for k, v in FUND.items()]
        first = next((t for t in tech if t['state'] == 'missing'), None)
        target = (d['history'][0].get('next') if d['history'] else '') or (first or {}).get('title', '차트 분석')
        view = next((f['title'] for f in fund if f['state'] == 'missing'), '기업 분석')
        youtube = [dict(id=k, name=CREATORS[k][0], skill=s, link='https://www.youtube.com/results?search_query='
                        + quote(CREATORS[k][0]+' '+s)) for k, s in (('shipalnam', target), ('orlando', view))]
        return dict(tech=tech, fund=fund, busy=self.running, progress=self.progress, last=d['last'],
                    issue=self.fault or (edition.FEEDS if edition.PUBLIC else d['issue']), history=d['history'][:6], views=d['views'][:8], feeds=d['feeds'],
                    youtube=youtube, creators=[[k, v[0]] for k, v in CREATORS.items()])

    # ---- daily run ----
    def schedule(self, manual=False):
        if edition.PUBLIC:
            return False
        with self.app.lock:
            book = self.app.read(weekly.MODE)
            if (not book or book['paused'] or book['finished'] or not book['tick'] or weekly.due(book, toss.now())
                    or self.app.week.work or not book['stocks']):
                return False
            if not manual and book['tick'][:10] != toss.now().date().isoformat():
                return False
        with self.lab.lock:
            if self.running or self.lab.running or self.fault or self.lab.fault or time.monotonic() < self.next:
                return False
            if not manual and (self.data['day'] == book['tick'][:10] or self.lab.data['day'] != book['tick'][:10]):
                return False   # Papers first. One researcher on the shared journal at a time.
            self.running = True
            self.progress = '부족한 기술 확인'
            self.next = time.monotonic()+60
            self.lab.rev += 1
        threading.Thread(target=self.run, args=(book,), daemon=True, name='weekly-academy').start()
        return True

    def pump(self):
        while not self.app.closed:
            try:
                self.schedule()
            except Exception:
                self.progress = '기술 학습 일정 확인 대기'
            time.sleep(50)

    def _event(self, query, why, result, state='ok', **fields):
        with self.lab.lock:
            self.progress = query
            self.lab.rev += 1
        self.journal.add('skill', query, why, result, state=state, **fields)

    def run(self, book):
        try:
            self._work(book)
        except Exception as exc:
            with self.lab.lock:
                self.progress = '학습 자료를 확인하지 못했습니다. 30분 뒤 다시 시도합니다.'
                self.next = time.monotonic()+1800
            self.journal.add('skill', '기술 학습 대기', '채널 자료를 확인하지 못했습니다.', self.progress, state='wait')
            print('기술 학습 보류', type(exc).__name__, flush=True)
        finally:
            with self.lab.lock:
                self.running = False
                self.lab.rev += 1
            self.journal.flush()

    def _feed(self, client, site, why):
        name, urls = FEEDS[site]
        self._event(name+' 최신 글', why, '공개 피드 확인 중', 'start', source=name)
        rows, failed = [], 0
        for url in urls:
            try:
                rows += items(client.get(url, 3_000_000))
            except (sources.Unavailable, ValueError, ET.ParseError):
                failed += 1
        seen = set()
        rows = [r for r in rows if not (r[1] in seen or seen.add(r[1]))]
        return rows, failed == len(urls)

    def study(self, book, kind, text, why, credit):
        """Refit a cloned fly on the first 70%, judge on the rest. The trading flies are untouched."""
        rule = spec(kind, text)
        if any(r['key'] == rule['key'] for r in self.lab.data['reports']):
            return dict(rule, sources=credit), None
        stat = experiment.experiment(book, experiment.series(book), rule)
        lines = experiment.lines(rule, stat)
        lines[0] = why+' '+rule['reason']+' 시험했어요.'
        model = stat.pop('model') if stat else None
        trace = stat.pop('trace') if stat else {}
        owner = stat['fly'] if stat else '군집'
        if stat:
            self._event('연구용 신경망 · '+rule['title'], '배운 기술을 과거 일봉으로 시험하고 복제한 초파리만 학습합니다.',
                        f"학습 거래 {stat['fit']}건 · 검증 신호 {stat['trials']}건 · {stat['verdict']}", fly=owner,
                        **({'trace': trace, 'trial': True} if trace else {}))
        latest = experiment.inspect_latest(experiment.series(book), rule, model) if model else []
        return dict(rule, paper='', origin='creator', sources=credit, fly=owner, lines=lines, stat=stat,
                    at=watch.at(), latest=latest), model

    def apply(self, book, kind, why, credit):
        """A fundamental view is applied to today's candidates. Past filings are not stored, so no backtest is claimed."""
        title, _, how = FUND[kind]
        rows = []
        for x in book['stocks'].values():
            found = lens(kind, x)
            if found:
                rows.append([x['name'], found[1], bool(found[0])])
        good = sum(r[2] for r in rows)
        result = ('이 자료는 아직 수집하지 않아 판단할 수 없습니다. 필요한 자료로 기록했습니다.' if kind in NOT_COLLECTED else
                  f"후보 {len(book['stocks'])}곳 중 {len(rows)}곳을 확인했고 {good}곳이 기준을 충족했습니다.")
        return dict(kind=kind, title=title, at=watch.at(), lines=[why, how+'.', result], rows=rows, sources=credit)

    def _work(self, book):
        client = sources.Client(self.lab.root, {})
        past = [h.get('tech', '') for h in self.data['history'][:12]]
        seen = [h.get('fund', '') for h in self.data['history'][:12]]
        needs = wanted(book, self._tested(), past)
        cause = needs[0][2] if needs else '시험하지 않은 차트 기술이 더 있는지 크리에이터의 글에서 찾습니다.'
        self._event('부족한 기술 · '+(TECH[needs[0][0]][0] if needs else '새로운 기술'), cause,
                    '시험하지 않은 기술 '+(', '.join(TECH[n[0]][0] for n in needs) or '없음'))
        posts, down = self._feed(client, 'tradingview', cause)
        marked = [(title, link, text, *tags(text)) for title, link, text in posts]
        counts = {k: [m for m in marked if k in m[3]] for k in TECH}
        order = [n[0] for n in needs if counts[n[0]]]
        # Nothing on the wish list today: learn what creators actually used most, if it is still untested.
        order += [k for k in sorted(counts, key=lambda k: -len(counts[k])) if counts[k] and k not in order and k not in self._tested()]
        subjective = sorted({name for m in marked for name in m[5]})
        self._event('트레이딩뷰에서 찾은 기술', cause, '연결하지 못했습니다.' if down else
                    f'글 {len(posts)}편 · '+(', '.join(f'{TECH[k][0]} {len(v)}편' for k, v in counts.items() if v) or '해당 기술 없음'),
                    'wait' if down else 'ok', source='트레이딩뷰',
                    titles=[[m[0], ', '.join(TECH[k][0] for k in m[3]), ''] for m in marked if m[3]][:4])
        reports, models, learned = [], {}, []
        reasons = {n[0]: n[2] for n in needs}
        for kind in order[:2]:
            self.lab._active(book)
            best = sorted(counts[kind], key=lambda m: -len(re.findall(TECH[kind][1], m[2], re.I)))[:3]
            credit = [dict(site='트레이딩뷰', title=m[0], link=m[1]) for m in best]
            why = reasons.get(kind, f'트레이딩뷰 글 {len(counts[kind])}편이 이 기술을 썼습니다.')
            row, model = self.study(book, kind, best[0][2], why, credit)
            reports.append(row)
            learned.append(row['title'])
            if model:
                models[row['key']] = model
        self.lab._active(book)
        lacking, cause2 = stuck(book, {v['kind'] for v in self.data['views']}, seen)
        heads, down2 = self._feed(client, 'seekingalpha', cause2)
        tagged = [(title, link, tags(title)[1]) for title, link, _ in heads]
        fund = {k: [t for t in tagged if k in t[2]] for k in FUND}
        self._event('시킹알파에서 찾은 관점', cause2, '연결하지 못했습니다.' if down2 else
                    f'제목 {len(heads)}개 · '+(', '.join(f'{FUND[k][0]} {len(v)}개' for k, v in fund.items() if v) or '해당 관점 없음'),
                    'wait' if down2 else 'ok', source='시킹알파',
                    titles=[[t[0], ', '.join(FUND[k][0] for k in t[2]), ''] for t in tagged if t[2]][:4])
        # Prefer a view we can measure. A view without data is still recorded as a gap.
        pick = next((k for k in sorted(lacking, key=lambda k: (k in NOT_COLLECTED, -len(fund[k]))) if fund[k]), None)
        views = []
        if pick:
            views = [self.apply(book, pick, cause2, [dict(site='시킹알파', title=t[0], link=t[1]) for t in fund[pick][:3]])]
            self._event('새 분석 관점 · '+views[0]['title'], views[0]['lines'][1], views[0]['lines'][2],
                        titles=[[r[0], r[1]+(' · 충족' if r[2] else ' · 미충족'), ''] for r in views[0]['rows'][:6]])
        now = watch.at()
        remaining = [n for n in needs if n[0] not in order[:2]]
        entry = dict(at=now, why=cause, tech=order[0] if order else '', fund=pick or '', learned=learned,
                     view=views[0]['title'] if views else '', posts=len(posts), heads=len(heads), skipped=subjective,
                     next=TECH[remaining[0][0]][0] if remaining else '')
        issue = ('채널에 연결하지 못했습니다. 30분 뒤 다시 시도합니다.' if down and down2 else
                 '오늘 글에서는 새로 배울 기술을 찾지 못했습니다.' if not learned and not views else '')
        def change(d):
            if not (down and down2):
                d['day'] = book['tick'][:10]
            d.update(last=now, issue=issue, history=([entry]+d['history'])[:LIMIT], views=(views+d['views'])[:LIMIT],
                     feeds=dict(tradingview=len(posts), seekingalpha=len(heads)))
        with self.app.lock:
            self.lab._active(book)
        fresh = self._publish(reports, models, change)
        for r in fresh:
            self._event('새 전략 보고 · '+r['title'], r['lines'][0], ' '.join(r['lines'][1:]), fly=r['fly'])
        with self.lab.lock:
            self.next = time.monotonic()+(1800 if down and down2 else 60)
        self._event('기술 학습 완료', cause, issue or f"새 전략 {len(fresh)}건 · 새 관점 {len(views)}건", 'wait' if issue else 'ok')

    # ---- a video the user watched ----
    def teach(self, req):
        creator, link, text = req.get('creator'), req.get('link', ''), req.get('text')
        if (set(req)-{'action', 'creator', 'link', 'text'} or creator not in CREATORS or not isinstance(link, str)
                or not isinstance(text, str) or not 10 <= len(text.strip()) <= 12000 or link and not lawful(link)):
            raise ValueError('입력 확인')
        with self.app.lock:
            book = self.app.read(weekly.MODE)
        if not book or not book['stocks']:
            raise ValueError('모의투자 후보 필요')
        with self.lab.lock:
            if self.running or self.lab.running or self.fault or self.lab.fault:
                return dict(busy=True)
            self.running = True
        name = CREATORS[creator][0]
        try:
            tech, fund, subjective = tags(text)
            credit = [dict(site=name, title=name+' · 사용자가 알려준 내용', link=link)]
            why = name+'의 방법을 사용자가 알려줬습니다.'
            self._event(name+'에게 배우기', why, ', '.join([TECH[k][0] for k in tech]+[FUND[k][0] for k in fund]) or '아는 기술을 찾지 못했습니다.',
                        'ok' if tech or fund else 'wait', source=name)
            reports, models, views, already = [], {}, [], []
            for kind in tech[:3]:
                row, model = self.study(book, kind, text, why, credit)
                (reports if 'lines' in row else already).append(row)
                if model:
                    models[row['key']] = model
            views = [self.apply(book, k, why, credit) for k in fund[:3]]
            def change(d):
                kinds = {v['kind'] for v in views}
                d.update(last=watch.at(), views=(views+[v for v in d['views'] if v['kind'] not in kinds])[:LIMIT])
            self._publish(reports+already, models, change)
            return dict(reports=[dict(title=r['title'], lines=r['lines'], stated=r['stated']) for r in reports],
                        already=[r['title'] for r in already], views=views, skipped=subjective,
                        known=[v[0] for v in TECH.values()]+[v[0] for v in FUND.values()])
        finally:
            with self.lab.lock:
                self.running = False
                self.progress = ''
                self.lab.rev += 1
            self.journal.flush()
