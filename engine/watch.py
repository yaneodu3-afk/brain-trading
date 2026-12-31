"""Bounded, per-evaluation telemetry for the weekly paper engine only.

The context is opt-in. Provider and inference hooks outside that context are inert.
Never pass request headers, raw URLs, the account, or arbitrary provider responses.
"""
import json
import os
import secrets
import tempfile
import threading
from functools import wraps
from collections import deque
from contextlib import contextmanager
from contextvars import ContextVar, copy_context
from pathlib import Path

from . import toss


SCOPE = ContextVar('paper_observer', default=(None, '', ''))
LIMIT = 480


@contextmanager
def scope(sink=None, symbol='', name=''):
    parent, _, _ = SCOPE.get()
    token = SCOPE.set((sink or parent, symbol, name))
    try:
        yield
    finally:
        SCOPE.reset(token)


def enabled():
    return SCOPE.get()[0] is not None


def passive(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not enabled():
            return
        try:
            return fn(*args, **kwargs)
        except Exception:
            SCOPE.get()[0].incomplete = True
    return wrapped


def worker(fn):
    """Copy for each invocation, including pools shared with other books."""
    if not enabled():
        return fn
    ctx = copy_context()
    return lambda *args: ctx.copy().run(fn, *args)


def emit(kind, query, why, result='', **details):
    sink, symbol, name = SCOPE.get()
    if sink is not None:
        try:
            sink.add(kind, query, why, result, symbol=symbol, name=name, **details)
        except Exception:
            # A malformed display value must never change a trading decision.
            sink.incomplete = True


def at():
    return toss.now().isoformat(timespec='milliseconds')


class Journal:
    def __init__(self, folder=None):
        self.lock = threading.RLock()
        self.path = Path(folder)/'week-activity.json' if folder else None
        self.events = deque(maxlen=LIMIT)
        self.epoch = secrets.token_hex(8)
        self.seq = 0
        self.incomplete = False
        self.batch = 0
        self.opened = ''
        if self.path and self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding='utf-8'))
                if data['v'] != 1:
                    return
                self.opened = data['opened']
                self.seq, self.batch = int(data['seq']), int(data['batch'])
                self.events.extend(data['events'])
            except (OSError, ValueError, KeyError, TypeError):
                self.incomplete = True

    def begin(self, opened):
        with self.lock:
            if self.opened != opened:
                self.events.clear()
                self.opened = opened
            self.batch += 1
            self.add('cycle', '시장과 기업 자료 점검', '기존 주문과 새 후보를 같은 기준으로 점검합니다.',
                     '분석을 시작했습니다.', state='start')

    def add(self, kind, query, why, result='', **details):
        with self.lock:
            row = dict(kind=kind, query=str(query)[:200], why=str(why)[:320],
                       result=str(result)[:440], at=at(), id=self.seq+1, batch=self.batch, **details)
            json.dumps(row, allow_nan=False)
            self.seq += 1
            self.events.append(row)

    def flush(self):
        if self.path is None:
            return
        try:
            with self.lock:
                data = dict(v=1, opened=self.opened, seq=self.seq, batch=self.batch, events=list(self.events))
                with tempfile.NamedTemporaryFile('w', dir=self.path.parent, delete=False,
                                                 encoding='utf-8') as tmp:
                    json.dump(data, tmp, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
                os.replace(tmp.name, self.path)
        except (OSError, TypeError, ValueError):
            self.incomplete = True

    def read(self, epoch, after):
        with self.lock:
            reset = (epoch != self.epoch or after > self.seq or
                     bool(self.events and after < self.events[0]['id'] - 1))
            return dict(epoch=self.epoch, seq=self.seq, batch=self.batch, reset=reset,
                        incomplete=self.incomplete, now=at(),
                        events=[e for e in self.events if reset or e['id'] > after])


def circuit(active, weights, output, total, readout):
    """Exact active IDs and up to 80 strongest non-zero contributions to the readout.

    weights is (KC ids, output ids, signed contributions), never a generated layout.
    """
    import numpy as np
    i, j, contribution = weights
    active_outputs = (output != 0) & readout
    used = np.flatnonzero((contribution != 0) & active_outputs[j])
    top = used[np.argsort(-np.abs(contribution[used]), kind='stable')[:80]]
    return dict(n=int(total), m=len(output), ids=active.tolist(),
                out=np.flatnonzero(active_outputs).tolist(), links=len(used),
                lines=(i[top].astype(int)*len(output) + j[top]).tolist())


# Same order as rules.features. Unobserved slots stay neutral and are never shown.
INPUTS = ['1일 등락','5일 등락','20일 등락','60일 등락','120일 등락','장기 추세','변동성','변동성 변화','거래량',
          '50일선 이격','200일선 이격','RSI','고점 대비 하락','이익 대비 가격','자산 대비 가격','','ROE','','',
          '매출 성장','순이익 성장','','','재무자료 경과일','']


def inputs(features, count=5):
    """The largest observed inputs. Magnitude describes the input, not its effect on the output."""
    rows = [(name, float(v)) for name, v in zip(INPUTS, features or []) if name and v]
    return [[name, round(v, 3)] for name, v in sorted(rows, key=lambda r: -abs(r[1]))[:count]]


@passive
def note_score(f, stock, score, weighted, neural, tank, fafb, trace, factors):
    if not enabled() or not trace:
        return
    labels = ['20일 추세','적정가 할인율','변동성 방어','실적과 수익성']
    parts = [value * w / 100 for value, w in zip(factors, f['weights'])]
    driver = max(range(len(parts)), key=lambda i: abs(parts[i]))
    why = f"{labels[driver]} 항목이 성향 점수에 가장 크게 작용했어요({parts[driver]:+.3f}). "
    why += '두 회로의 반응이 점수를 '+('높였어요.' if neural>0 else '낮췄어요.' if neural<0 else '바꾸지 않았어요.')
    with scope(symbol=stock['symbol'], name=stock['name']):
        emit('neural', '신경망으로 후보 비교', why,
             f"성향 {weighted:+.3f} × 65% ＋ 신경망 {neural:+.3f} × 35% → 후보 점수 {score:+.3f}",
             fly=f['name'], root=f['root'], score=round(score, 6), tank=tank, fafb=fafb,
             factors=[dict(name=k,weight=w,contribution=round(v,5)) for k,w,v in zip(labels,f['weights'],parts)],
             neural=round(neural, 5), inputs=inputs(stock.get('features')), trace=trace, chart='rsi')


@passive
def rank(stock, voters, momentum, quality, margin, econ, score):
    with scope(symbol=stock['symbol'], name=stock['name']):
        emit('decision','최종 매수 후보 순위','개체 평균 35%, 추세 25%, 실적 20%, 안전마진 20%를 종합하고 거시 한도를 반영합니다.',
             f"후보에 포함한 개체 {voters}마리 · 추세 신호 {momentum:+.2f} · 실적 신호 {quality:+.2f} · "
             f"안전마진 {margin:.1%} · 한도 {econ:.0%} → 순위 점수 {score:+.2f}",chart='price')


def chart_data(stock):
    """Use the same smoothing, seed and 260-bar window as rules.chart. No state change."""
    import numpy as np
    bars = stock.get('bars', [])[-260:]
    if not bars:
        return {}
    output = {'dates':[b[0] for b in bars[-60:]],'price':[b[1] for b in bars[-60:]],
              'volume':[b[4] for b in bars[-60:]]}
    tech = stock.get('analysis',{}).get('tech') or {}
    if len(bars) >= 201 and tech.get('rsi') is not None:
        dif = np.diff([b[1] for b in bars])
        up, down = np.maximum(dif,0), np.maximum(-dif,0)
        a, b = up[:14].mean(), down[:14].mean()
        rsi = []
        for x,y in zip(up[14:],down[14:]):
            a,b = (a*13+x)/14, (b*13+y)/14
            rsi.append(100*a/(a+b) if a+b else 50.)
        if abs(rsi[-1]-tech['rsi']) < 1e-6:
            output['rsi'] = [round(v, 2) for v in rsi[-60:]]
    return output


@passive
def indicators(stock):
    if not enabled():
        return
    a = stock.get('analysis') or {}
    tech = a.get('tech')
    if tech and tech.get('rsi') is not None:
        series = chart_data(stock)
        emit('metric', 'RSI 14일 · 상대강도지수', '최근 상승폭과 하락폭의 균형을 확인합니다. 매수 검토 대상이면 신경망 입력에도 포함합니다.',
             f"RSI {tech['rsi']:.2f} · 차트 종합 {tech.get('signal','확인 중')}", chart='rsi', source='일봉 계산',
             series=series,market=stock['market'],indicator=tech.get('signal'))
        if tech.get('volume') is not None:
            emit('metric', '거래량 · 추세', '최근 가격 움직임에 거래량이 뒷받침되는지 확인합니다.',
                 f"거래량 {tech['volume']:.2f}배 · {tech.get('trend','')}", chart='volume', source='일봉 계산',
                 series=series,market=stock['market'])
    v = a.get('valuation')
    if v and v.get('base'):
        emit('metric', '적정주가 · '+v['method'], '전망치와 비교 배수로 현재 종가가 자체 기준가보다 낮은지 비교합니다.',
             f"기준 {v['base']:,.2f} · 안전마진 {v['margin']:.1%}", chart='price', source='자체 추정')
    missing = [x['title'] for x in a.get('steps', []) if x['errors']]
    emit('rules', '투자 원칙 점검', '근거와 필수 수치가 있어야 후보 점수를 계산할 수 있습니다.',
         ('자료 대기 · '+', '.join(missing)) if missing else a.get('action','확인 대기'),
         state='wait' if missing else 'ok')


MACRO = {
    'spread': ('장단기 금리차', '10년물과 3개월물의 금리가 역전됐는지 확인합니다.'),
    'jobs': ('실업률', '3개월 변화로 고용 둔화를 살핍니다.'),
    'cpi': ('소비자물가 상승률', '전년 동기 대비 물가 상승률이 높아지는지 확인합니다.'),
    'credit': ('신용 스프레드', '20거래일 동안 기업의 자금 조달 여건이 악화됐는지 봅니다.'),
    'gdp': ('GDP 성장률', '성장세와 물가 방향을 함께 비교합니다.'),
    'rate': ('정책금리 상단', '연준 점도표의 다음 연말 중간값과 비교합니다.'),
    'fx': ('원·달러 환율', '미국 시장의 환율 환경을 참고합니다.'),
}


@passive
def economy(macro):
    for key, (title, why) in MACRO.items():
        d = macro.get('series', {}).get(key, {})
        if d.get('value') is not None:
            emit('macro', title+' · '+d['sid'], why, f"{d['date']} · {d['value']:,.3f}"+
                 (' · 시효 경과' if d.get('stale') else ''), source='FRED', chart=key,
                 points=d.get('points', [])[-60:])
    emit('macro', '거시경제 · 매수 한도', '경기와 금리 위험에 따라 누적 매수 금액의 상한을 정합니다.',
         (f"{macro.get('regime','')} · 한도 {macro.get('exposure',0):.0%} · "+
          (' / '.join(macro.get('risk') or []) or '위험 신호 없음')) if macro.get('live') else '최신 자료 대기',
         source='FRED · 연준')


@passive
def decisions(book, rows):
    for row in rows:
        key = row['symbol']
        with scope(symbol=key, name=row['name']):
            emit('decision', row['action']+' · 투자 판단',
                 f"투자 원칙 {row['done']}/{row['steps']}단계와 종목 순위, 뉴스, 거시 한도를 대조했습니다.",
                 row['reason'], chart='price', state='wait' if row['action'] in ('보류','대기') else 'ok')
    p = book.get('pending')
    if p:
        with scope(symbol=p['symbol'], name=book['stocks'][p['symbol']]['name']):
            fly = next((f['name'] for f in book['flies'] if f['id'] == p['flyId']), '')
            side = '매수' if p['side'] == 'BUY' else '매도'
            emit('order', '가상 '+side+' 대기', p.get('reason','기존 지정가 확인'),
                 f"{p['qty']:g}주 · 지정가 {float(p['price']):,} · 첫 후속 거래일 종가로 확인",
                 fly=fly, chart='price')


@passive
def settlement(book, old, count):
    key = old['symbol']
    with scope(symbol=key, name=book['stocks'][key]['name']):
        if len(book['orders']) > count:
            row = book['orders'][0]
            side = '매수' if row['side'] == 'BUY' else '매도'
            emit('order', '가상 '+side+' 체결', '판단일 뒤 첫 종가와 수량, 지정가 조건을 확인했습니다.',
                 f"{row['day']} · {row['filled']:g}주 · 체결가 {row['price']:,} · 비용 반영 {row['net']:,}원",chart='price')
        else:
            emit('order','가상 주문 만료','이전 지정가 주문의 체결 조건을 확인했습니다.',
                 '거래량·종가 범위 또는 지정가·예약금 조건 미충족',state='wait')
