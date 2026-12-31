"""The steps behind one answer. Every lit neuron here comes from an inference made for this question.

Nothing is written: no order, no training, no journal entry, no book. The numbers in the answer come from
stored data. The networks add a separate reaction, and stay dark when a question gives them nothing to compute.
"""
from statistics import fmean
import math

import numpy as np

from . import brain, experiment, league, usage, watch

# Module numbers match the observation screen. 7 and 8 are the only neural networks.
LOOK = {
    'rsi':(4,'RSI','최근 상승폭과 하락폭을 비교해 과열인지 살핍니다.'),
    'volume':(4,'거래량','가격 움직임에 거래가 뒷받침되는지 봅니다.'),
    'price':(4,'주가','확정 종가와 기간 등락을 확인합니다.'),
    'technical':(4,'차트 추세','이동평균과 추세 신호를 함께 봅니다.'),
    'valuation':(3,'적정주가','실적 전망과 비교 배수로 추정한 가격을 봅니다.'),
    'financial':(3,'재무·사업','공시에서 수집한 실적과 사업 내용을 봅니다.'),
    'news':(5,'기사·위험','현금흐름을 위협하는 보도가 있었는지 봅니다.'),
    'decision':(6,'원칙과 판단','투자 원칙을 얼마나 충족했는지 봅니다.'),
    'brain':(6,'초파리 점수','최근 점검에서 초파리들이 매긴 점수를 봅니다.'),
    'order':(10,'매매 내역','모의 장부에서 체결과 당시 근거를 찾습니다.'),
    'profit':(10,'모의투자 손익','모의 장부의 현금과 평가액을 더합니다.'),
    'macro':(2,'거시경제','최근 점검에서 확인한 금리·물가 국면을 봅니다.'),
    'paper':(9,'읽은 논문','초파리가 저장한 논문과 규칙을 찾습니다.'),
    'skill':(11,'배운 투자기술','시험해 본 기술과 아직 부족한 기술을 찾습니다.'),
    'strategy':(9,'전략 보고서','논문에서 찾아 검증한 전략을 찾습니다.'),
}


def step(n, title, why, result='', **details):
    return dict(n=n, title=title, why=why, result=str(result)[:240], **details)


def understand(names, topics, carried, model):
    words = [LOOK[t][1] for t in topics if t in LOOK]
    found = ' · '.join([*names[:3], *words]) or '종목과 주제를 찾지 못함'
    why = ('앞 대화에서 말한 종목을 이어받았어요.' if carried and names else '문장에서 종목 이름과 묻는 내용을 찾습니다.')
    if model:
        why += ' 표현이 간접적이라 이 Mac의 Qwen3 4B로 뜻을 분류했습니다.'
    return step(0, '질문 이해', why, found)


def look(topic, name, result):
    n, title, why = LOOK[topic]
    return step(n, (name+' · ' if name else '')+title, why, result)


def features(stock):
    """Full inputs when every principle was met, otherwise prices and volumes with the rest left neutral."""
    if stock.get('features'):
        return list(stock['features']), True
    bars = stock.get('bars', [])[-260:]
    if len(bars) < 121:
        return None, False
    c = np.array([b[1] for b in bars], float)
    v = np.array([b[4] for b in bars], float)
    if not np.isfinite(c).all() or not np.isfinite(v).all() or c.min() <= 0 or v.min() < 0:
        return None, False
    return experiment.inputs(dict(c=c, v=v, rsi=experiment.rsi(c)), len(c)-1), False


def uneven(stocks):
    """Reactions are comparable only when every company is described by the same kind of input."""
    return len({bool(s.get('features')) for s in stocks}) > 1


def react(book, stock, level=False):
    """One forward pass per living fly. Learned weights are read, never changed."""
    name = stock.get('name') or stock.get('symbol', '')
    title = name+' · 초파리 신경망 반응'
    flies = league.alive(book) if book else []
    x, full = features(dict(stock, features=None) if level else stock)
    if not flies or x is None:
        return step(0, title, '신경망에 넣을 자료를 확인합니다.',
                    '시작된 모의투자가 없어 계산하지 않았습니다.' if not flies else '일봉이 부족해 계산하지 않았습니다.')
    rows = []
    for f in flies:
        trace = {}
        neural, tank, fafb = brain.infer(f, x, brain.decode(f['plastic']), trace)
        if not math.isfinite(neural):
            continue
        rows.append(dict(name=f['name'], neural=round(neural, 3), tank=tank, fafb=fafb, trace=trace))
    usage.record('tank', len(rows))
    usage.record('fly', len(rows))
    near = sum(r['neural'] > 0 for r in rows)
    mean = fmean(r['neural'] for r in rows)
    why = ('공시·차트에서 얻은 입력값을 7번과 8번 신경망에 넣어 다가갈지 피할지 계산합니다.' if full else
           '같은 조건으로 비교하려고 모든 종목에 가격과 거래량만 넣었습니다.' if level else
           '재무 근거가 부족해 가격과 거래량만 7번과 8번 신경망에 넣었습니다.')
    return step(7, title, why, f'{len(rows)}마리 중 {near}마리 접근 · 평균 {mean:+.2f}', flies=rows, full=full,
                inputs=watch.inputs(x), stock=name, near=near, mean=round(mean, 3))


def rehearse(model, spec, stock):
    """The cloned fly that studied this rule, shown the latest bars. Never the trading fly."""
    x, _ = features(dict(stock, features=None))
    if x is None or not model.get('plastic'):
        return None
    trace = {}
    neural, tank, fafb = brain.infer(model, x, brain.decode(model['plastic']), trace)
    usage.record('trial', 1)
    name = stock.get('name') or stock.get('symbol', '')
    return step(7, name+' · 연구용 신경망 반응', spec['title']+' 전략을 학습한 복제 초파리에게 최근 가격과 거래량을 보여줍니다.',
                f"{spec['fly']} 복제 {'접근' if neural > 0 else '회피'} · {neural:+.2f}", research=True, full=False,
                flies=[dict(name=spec['fly']+' 복제', neural=round(neural, 3), tank=tank, fafb=fafb, trace=trace)],
                inputs=watch.inputs(x), stock=name, near=int(neural > 0), mean=round(neural, 3))


def reaction(steps):
    """A separate sentence, so a network's response is never mistaken for a stored figure."""
    rows = [s for s in steps if s.get('flies')]
    if not rows:
        return ''
    if rows[0].get('research'):
        return '연구용 신경망 · '+' / '.join(s['stock']+' '+s['result'] for s in rows)
    text = ' / '.join(f"{s['stock']} {s['result']}"+('' if s['full'] else ' (가격·거래량만)') for s in rows)
    if len(rows) > 1:
        ranked = sorted(rows, key=lambda s: -s['mean'])
        gap = ranked[0]['mean']-ranked[1]['mean']
        if len({s['full'] for s in rows}) == 1:
            text += '. 반응 차이는 거의 없습니다' if gap < .1 else f". {ranked[0]['stock']} 쪽 반응이 더 큽니다"
    return text


def conclude(steps, lines):
    used = any(s.get('flies') for s in steps)
    return step(0, '답변 정리', '찾은 수치와 신경망 반응을 구분해 정리합니다.' if used else
                '이 질문은 저장된 기록만으로 답할 수 있어 신경망을 쓰지 않았습니다.', lines[0] if lines else '')
