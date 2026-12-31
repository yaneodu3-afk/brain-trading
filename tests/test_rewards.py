"""The reward circuit: sentences, outcomes without a look ahead, rewards that act, and nothing that touches the exam or an order. Offline."""
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch
import json
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine import arena, assets, brain, flies, insiders, league, rewards, service, signals, stonkfly_rule, toss, wiring
from engine.market import MarketError
from test_arena import prices, world


def rows_of(*closes, volume=100.):
    d = date(2025, 1, 1)
    return [[(d+timedelta(days=i)).isoformat(), float(c), c*1.01, c*.99, float(volume)] for i, c in enumerate(closes)]


class Sentences(unittest.TestCase):
    def test_what_people_write(self):
        for text, label in {
            'Finviz 내부거래 검색': '내부자 매수 공시', '내부자가 팔면': '내부자 매도 공시', '임원 여러 명이 동시에 사면': '내부자 3명 이상 매수',
            'rsi가 25 밑으로': 'RSI 25 이하', '과매수': 'RSI 70 이상', 'RSI 80 이상': 'RSI 80 이상', '거래량이 평소보다 3배 이상 늘면': '거래량 평소의 3배 이상',
            '거래량이 줄면': '거래량 평소의 0.5배 이하', '60일선 아래로 20일선이 이탈': '20일선이 60일선 아래로 돌파', '골든크로스': '20일선이 60일선 위로 돌파',
            'macd 데드크로스': 'MACD 하락 전환', '52주 신고가': '52주 최고가 돌파', '하루에 10% 급등': '1일 동안 10% 이상 상승', '사흘째 오르면': '3일 연속 상승',
            '매도봉과 매수봉이 겹치는 오더블록에서 주문': '매수 오더블록에 되돌아옴', '매도 오더블록': '매도 오더블록에 되돌아옴', '과매수 구간': 'RSI 70 이상',
            'RSI 30 이하이고 거래량 2배': 'RSI 30 이하 + 거래량 평소의 2배 이상'}.items():
            self.assertEqual(signals.label(signals.read(text)), label, text)
        for text in ('매도봉과 매수봉이 겹칠 때', '볼린저밴드 하단', '매물대에서', '뉴스에 전쟁이 나오면', '엘론 머스크가 글을 올리면', '실적이 좋으면', ''):
            self.assertIsNone(signals.read(text), text)

    def test_every_suggestion_is_understood(self):
        for text in (*rewards.IDEAS, *wiring.MENU.values(), *(r[0] for r in rewards.DEFAULT), *(r[0] for s in wiring.STYLES for r in s[3])):
            self.assertTrue(signals.valid(signals.read(text)), text)

    def test_only_shapes_made_here_are_accepted(self):
        for bad in ([], 'rsi', [['rsi', 'under', '30']], [['rsi', 'under', 300]], [['eval', 'x']], [['edge', 'high', 9999]], [['rsi', 'under', 30]]*4, [['volume', 'over', 0]], [{}], None):
            self.assertFalse(signals.valid(bad), bad)
        row = dict(name='알 수 없는 말', signal=[['rsi', 'under', 30]], output=10, channel='food', level=50)
        self.assertEqual(rewards.validate([row], 20)[0]['signal'], [['rsi', 'under', 30]])
        for change in (dict(output=7), dict(level=101), dict(level=True), dict(channel='money'), dict(name=''), dict(name='http://x.y'), dict(signal=[['x']]), dict(more=1)):
            with self.assertRaises(MarketError):
                rewards.validate([dict(row, **change)], 20)
        with self.assertRaises(MarketError):
            rewards.validate([row, dict(row)], 20)
        # The sentence wins over a reading the page sends along.
        self.assertEqual(rewards.validate([dict(row, name='RSI 70 이상')], 20)[0]['signal'], [['rsi', 'over', 70]])


class Signals(unittest.TestCase):
    def test_plain_cases(self):
        up = rows_of(*[100+i for i in range(40)], 200)
        self.assertTrue(signals.fires([['edge', 'high', 20]], up)[-1])
        self.assertTrue(signals.fires([['move', 'up', 5, 20]], up)[-1])
        self.assertFalse(signals.fires([['move', 'up', 5, 20]], up)[-2])
        self.assertTrue(signals.fires([['run', 'up', 3]], up)[-1])
        self.assertFalse(signals.fires([['trend', 'down', 20]], up).any())
        busy = rows_of(*[100]*30)
        busy[-1][4] = 301.
        self.assertEqual(list(np.flatnonzero(signals.fires([['volume', 'over', 3.]], busy))), [29])

    def test_order_block_by_hand(self):
        # Quiet days, one down candle (98 to 99.5), a jump that breaks it, and a return into it eight days later.
        c = [100+.1*(i % 2) for i in range(70)]+[98.5, 104, 106, 107, 107, 107, 106, 104, 99.2, 101, 99, 103]
        rows = [[(date(2025, 1, 1)+timedelta(days=i)).isoformat(), float(x), x+.5, x-.5, 9.] for i, x in enumerate(c)]
        on = signals.fires([['block', 'up']], rows)
        self.assertEqual(list(np.flatnonzero(on)), [78])
        self.assertFalse(signals.fires([['block', 'down']], rows).any())
        turned = [[r[0], 10000/r[1], 10000/r[3], 10000/r[2], 9.] for r in rows]
        self.assertEqual(list(np.flatnonzero(signals.fires([['block', 'down']], turned))), [78])

    def test_nothing_looks_ahead(self):
        rows = prices(420, 5, wobble=.03)
        other = [list(r) for r in rows]
        for r in other[300:]:
            r[1:4] = [v*3 for v in r[1:4]]
            r[4] *= 7
        filings = [(rows[i][0], 'buy') for i in range(80, 400, 13)]
        for text in (*rewards.IDEAS, *wiring.MENU.values(), '52주 신고가', '200일선 위'):
            s = signals.read(text)
            a, b = signals.fires(s, rows, filings), signals.fires(s, other, filings)
            np.testing.assert_array_equal(a[:300], b[:300], text)
            np.testing.assert_array_equal(signals.cue(a, 20)[:300], signals.cue(b, 20)[:300])

    def test_a_filing_is_known_from_the_next_session(self):
        week = prices(100, 3, start=date(2025, 1, 1), week=True)
        friday = next(r[0] for r in week if date.fromisoformat(r[0]).weekday() == 4)
        saturday = (date.fromisoformat(friday)+timedelta(days=1)).isoformat()
        for day in (friday, saturday):
            on = np.flatnonzero(signals.fires([['insider', 'buy']], week, [(day, 'buy'), (day, 'sell')]))
            self.assertEqual([date.fromisoformat(week[i][0]).weekday() for i in on], [0])
            self.assertGreater(week[on[0]][0], day)
        self.assertFalse(signals.fires([['insider', 'cluster']], week, [(friday, 'buy')]).any())
        self.assertFalse(signals.fires([['insider', 'buy']], week).any())

    def test_the_cell_fades(self):
        on = np.zeros(12, bool)
        on[2] = True
        np.testing.assert_allclose(signals.cue(on, 5), [0, 0, 1, .8, .6, .4, .2, 0, 0, 0, 0, 0])


class Circuit(unittest.TestCase):
    config = dict(days=5, rows=[rewards.path('3일 연속 상승', 5, 'food', 80), rewards.path('3일 연속 상승', 10, 'breed', 100), rewards.path('3일 연속 하락', -5, 'pain', 60), rewards.path('RSI 30 이하', -10, 'death', 90)])

    def setUp(self):
        self.items = world(wobble=.04)
        self.g = assets.grid(self.items)

    def test_outcomes_by_hand_and_only_on_learning_days(self):
        a, b, c, n = flies.split(self.g)
        wired, cue, pay, stat = rewards.outcomes(self.g, self.items, self.config['rows'], 5)
        self.assertEqual((len(wired), cue.shape[2], pay.shape[2]), (3, 3, 4))
        self.assertTrue(pay[a:b].any())
        self.assertFalse(pay[b:].any())
        for r, s in zip(self.config['rows'], stat):
            self.assertGreater(s['chances'], s['hits'])
            for t, buy, j, net, out in s['at']:
                self.assertTrue(a <= t < buy < out < b)
                want = 100*(self.g['close'][out, j]/self.g['close'][buy, j]*(1-.0015)/(1+.0015)-1)
                self.assertAlmostEqual(net, want)
                self.assertTrue(net >= r['output'] if r['output'] > 0 else net <= r['output'])
        # +5% and +10% wired to one signal: a gain of 10% pays the larger one only.
        self.assertTrue(all(x[3] < 10 for x in stat[0]['at']))
        later = json.loads(json.dumps(self.items))
        for x in later.values():
            for r in x['rows'][int(b)+1:]:
                r[1:4] = [v*5 for v in r[1:4]]
        np.testing.assert_array_equal(pay[:b], rewards.outcomes(assets.grid(later), later, self.config['rows'], 5)[2][:b])

    def test_dopamine_moves_the_synapse_the_right_way(self):
        for channel, sign in (('food', 1), ('breed', 1), ('pain', -1), ('death', -1)):
            rows = [rewards.path('3일 연속 상승', 5, channel, 90)]
            g, seed, notes = rewards.wire(self.g, self.items, dict(rows=rows, days=5))
            self.assertGreater(notes['rows'][0]['effect']*sign, 0, channel)
            self.assertGreater(notes['links'], 0)
            x, none = np.zeros((1, 12)), np.zeros((1, 1))
            self.assertGreater(sign*(flies.think(seed[None], x, none, none, np.ones((1, 1)))-flies.think(seed[None], x, none, none, np.zeros((1, 1))))[0, 0], 0, channel)
        before = brain.W.copy()
        rewards.wire(self.g, self.items, self.config)
        np.testing.assert_array_equal(before, brain.W)
        _, seed, notes = rewards.wire(self.g, self.items, dict(rows=[rewards.path('3일 연속 상승', 5, 'food', 0)], days=5))
        self.assertTrue(seed is None and notes['links'] == 0)

    def test_rule_is_the_published_one(self):
        def run(order):
            k, d, u, w = np.zeros(2), np.zeros(1), np.zeros(2), np.zeros(2)
            for phase in order:
                for _ in range(20):
                    stonkfly_rule.advance(k, d, u, w, np.array([20., 0.]) if phase == 'cue' else np.zeros(2), np.array([30.]) if phase == 'reward' else np.zeros(1), np.ones((1, 2)), .01, .001)
            return w
        self.assertTrue(run(['cue', 'reward'])[0] < 0 < run(['reward', 'cue'])[0])
        self.assertEqual(run(['cue', 'reward'])[1], 0)

    def test_what_each_reward_does_to_a_generation(self):
        got = np.zeros((8, 4))
        got[1, 0], got[2, 1], got[3, 2], got[4:6, 3] = 5, 5, 5, (9, 3)
        points, heirs, gone = flies.shape(got, np.array([.6, 1, .5, .5]))
        self.assertEqual((points[1], points[3], points[0]), (.6, -.5, 0))
        self.assertEqual((heirs[2], heirs[0]), (5, 1))
        self.assertEqual(list(np.flatnonzero(gone)), [4, 5])
        self.assertFalse(flies.shape(got, np.zeros(4))[2].any())

    def test_a_fly_without_cells_is_untouched_by_a_wired_grid(self):
        g, _, _ = rewards.wire(self.g, self.items, self.config)
        w = np.random.default_rng(2).normal(0, 1, (5, flies.SIZE))
        plain, wired = flies.simulate(w, self.g, 0, 600), flies.simulate(w, g, 0, 600)
        np.testing.assert_array_equal(plain['daily'], wired['daily'])
        grown = np.stack([flies.grow(x, 3) for x in w])
        np.testing.assert_allclose(flies.simulate(grown, g, 0, 600)['daily'], plain['daily'])
        self.assertEqual(flies.exam(w[0], self.g)['gain'], flies.exam(w[0], g)['gain'])

    def test_a_held_moment_is_what_gets_rewarded(self):
        g = dict(self.g, pay=np.zeros((*self.g['close'].shape, 4)))
        w = np.zeros((2, flies.SIZE))
        w[0, -1], w[1, -1] = 9, -9
        g['pay'][100, 0, 0] = .7
        np.testing.assert_allclose(flies.simulate(w, g, 80, 120)['fed'][:, 0], [.7, 0])

    def test_changing_the_circuit_keeps_what_a_cell_learned(self):
        a, b, c = [['rsi', 'under', 30]], [['macd', 'up']], [['trend', 'up', 20]]
        w = np.arange(flies.SIZE+2*flies.HIDDEN, dtype=float)
        moved = rewards.rewire(w, [a, b], [c, b])
        cut = flies.SEEN*flies.HIDDEN
        np.testing.assert_array_equal(moved[:cut], w[:cut])
        self.assertFalse(moved[cut:cut+flies.HIDDEN].any())
        np.testing.assert_array_equal(moved[cut+flies.HIDDEN:cut+2*flies.HIDDEN], w[cut+flies.HIDDEN:cut+2*flies.HIDDEN])
        np.testing.assert_array_equal(rewards.rewire(w, [a, b], []), np.r_[w[:cut], w[cut+2*flies.HIDDEN:]])

    def test_a_friday_wish_is_filled_on_monday(self):
        items = {'TLT': dict(kind='bond', name='채권', rows=prices(300, 4, start=date(2025, 1, 1), week=True)), 'KRW-T0': dict(kind='alt', name='x', rows=prices(420, 1))}
        g = assets.grid(items)
        j = g['keys'].index('TLT')
        friday = next(i for i, d in enumerate(g['days']) if i > 100 and date.fromisoformat(d).weekday() == 4 and g['open'][i, j])
        g['cue'] = np.zeros((*g['close'].shape, 1))
        g['cue'][friday, j] = 1
        w = flies.grow(np.zeros(flies.SIZE), 1)
        w[flies.SEEN*flies.HIDDEN] = 5                                 # first hidden cell listens to the wired cell
        w[-flies.HIDDEN-1], w[-1] = 9, -3
        log = flies.simulate(w[None], g, 90, 200, True)['log']
        self.assertEqual([r[3] for r in log[:1]], ['BUY'])
        self.assertEqual(log[0][0], next(d for i, d in enumerate(g['days']) if i > friday and g['open'][i, j]))


class Words(unittest.TestCase):
    now = rewards.blank()['rows']

    def lines(self, text, **k):
        out = wiring.design(text, self.now, 20, **k)
        return [(signals.label(r['signal']), r['output'], r['channel'], r['level']) for r in out['rows']], out

    def test_designs(self):
        got, _ = self.lines('내부자가 사고 10% 벌면 번식 80, 20% 잃으면 사망')
        self.assertEqual(got, [('내부자 매수 공시', 10, 'breed', 80), ('내부자 매수 공시', -20, 'death', 80)])
        got, _ = self.lines('거래량 급증이면 5% 식량, 10% 번식, 5% 손실은 고통')
        self.assertEqual([(o, c) for _, o, c, _ in got], [(5, 'food'), (10, 'breed'), (-5, 'pain')])
        got, _ = self.lines('RSI 25 이하에서 20% 오르면 식량 90 추가해줘')
        self.assertEqual((len(got), got[-1]), (5, ('RSI 25 이하', 20, 'food', 90)))
        got, out = self.lines('52주 신고가 돌파하면 한달 뒤 30% 오르면 번식 최대로')
        self.assertEqual((got[-1], out['days']), (('52주 최고가 돌파', 30, 'breed', 100), 20))

    def test_edits(self):
        self.assertEqual(self.lines('2번 사망으로 바꿔줘')[0][1][2], 'death')
        self.assertEqual(self.lines('1번 -10% 고통 강도 40')[0][0][1:], (-10, 'pain', 40))
        self.assertEqual(len(self.lines('3번 지워줘')[0]), 3)
        self.assertEqual({x[3] for x in self.lines('전부 세기 50으로')[0]}, {50})
        self.assertEqual([x[3] for x in self.lines('고통이랑 사망 모두 100으로')[0]], [60, 85, 100, 100])
        self.assertEqual(self.lines('10일 뒤 기준으로 바꿔줘')[1]['days'], 10)
        self.assertEqual(self.lines('처음으로 되돌려줘')[0], [(signals.label(r['signal']), r['output'], r['channel'], r['level']) for r in self.now])
        for text in ('안녕', '어제 산 거 팔아줘', '9번 지워', '비밀번호는 1234', 'https://a.b 보고 해줘', '', 'x'*400):
            with self.assertRaises(MarketError):
                wiring.design(text, self.now, 20)

    def test_characters(self):
        for text in ('손실을 정말 싫어하는 초파리로 만들어줘', '단타용으로 설계해줘', '공격적으로', '오래 들고 가는 초파리', '남들이 겁먹고 다 팔 때 사는 초파리', '조용히 모으는 스타일', '바다처럼 잔잔한 시장에서만 움직이게'):
            got, out = self.lines(text)
            self.assertEqual(out['how'], 'rule')
            self.assertTrue(any(o > 0 for _, o, _, _ in got) and any(o < 0 for _, o, _, _ in got), text)

    def test_the_local_model_is_checked(self):
        good = dict(about='nature', days=10, paths=[dict(signal='wild', output=-10, reward='food', level=900), dict(signal='trend_up', output=15, reward='breed', level=70), dict(signal='wild', output=-10, reward='pain', level=5)])
        with patch('engine.conversation.local_json', return_value=good):
            got, out = self.lines('구름처럼 흘러가는 느낌으로', model=True)
            self.assertEqual((out['how'], out['days'], got), ('model', 10, [('변동성 확대', -10, 'pain', 100), ('20일 상승 추세', 15, 'breed', 70)]))
        for bad in (None, dict(good, about='order'), dict(good, about='other'), dict(good, paths=[dict(signal='rm -rf', output=5, reward='food', level=5)]), dict(paths=3), 'x'):
            with patch('engine.conversation.local_json', return_value=bad), self.assertRaises(MarketError):
                wiring.design('구름처럼 흘러가는 느낌으로', self.now, 20, True)
        with patch('engine.conversation.local_json', return_value=dict(signal='calm')):
            self.assertEqual(wiring.understand('바다가 잔잔할 때', True), dict(signal=[['wild', 'under']], label='변동성 축소', guess=True))
        with patch('engine.conversation.local_json', side_effect=AssertionError('must stay local rules')):
            with self.assertRaises(MarketError):
                wiring.understand('뉴스에 전쟁이 나오면', True)


class Filings(unittest.TestCase):
    def test_reads_a_year_and_keeps_only_real_trades(self):
        import io
        import polars as pl
        out = io.BytesIO()
        pl.DataFrame(dict(ticker=['OXY', 'OXY', 'OXY', 'NVDA', None], knowledge_day=[date(2025, 3, 4), date(2025, 3, 5), date(2025, 3, 6), date(2025, 3, 4), date(2025, 3, 4)],
                          buy_notional_usd=[50_000., 500., 20_000., 0., 9e9], sell_notional_usd=[None, 0., 90_000., 7e6, 0.], is_cluster_buy=[False, True, True, False, True], extra=[1]*5)).write_parquet(out)
        name = insiders.FOLDER+'2025/part-000.parquet'
        with tempfile.TemporaryDirectory() as folder, patch('engine.sources.Client.get', side_effect=lambda url, limit=0: json.dumps([dict(path=name), dict(path='../x.parquet')]).encode() if '/api/' in url else out.getvalue()) as get:
            book = insiders.Insiders(folder)
            got = book.load(['OXY', 'NVDA', 'AAPL'], '2025', '2025')
            self.assertEqual(got, dict(OXY=[('2025-03-04', 'buy'), ('2025-03-06', 'buy'), ('2025-03-06', 'sell'), ('2025-03-06', 'cluster')], NVDA=[('2025-03-04', 'sell')], AAPL=[]))
            calls = get.call_count
            book.load(['OXY'], '2025', '2025')
            self.assertEqual((calls, get.call_count), (2, 2))
        with tempfile.TemporaryDirectory() as folder, patch('engine.sources.Client.get', side_effect=OSError), self.assertRaises(MarketError):
            insiders.Insiders(folder).load(['OXY'], '2025', '2025')


class InTheArena(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        items = dict(world(), NVDA=dict(kind='stock', name='엔비디아', rows=prices(480, 8, week=True)), OXY=dict(kind='stock', name='옥시덴털', rows=prices(480, 9, week=True, wobble=.03)))
        self.items = items
        for p in (patch('engine.demo.create', return_value=league.new_league(toss.trading_day())), patch.object(assets, 'fetch', side_effect=AssertionError('network')), patch.object(arena, 'FLIES', 40),
                  patch.object(insiders, 'SHARES', {'OXY': '옥시덴털'}), patch.object(assets.Assets, 'days', lambda s, k, age=0: items[k]['rows']),
                  patch.object(assets.Assets, 'catalog', lambda s, kinds: {k: (x['kind'], x['name']) for k, x in items.items() if x['kind'] in kinds and k != 'OXY'}),
                  patch.object(assets.Assets, 'now', lambda s, keys: {k: (items[k]['rows'][-1][1], '2027-12-31') for k in keys}), patch.object(toss.Toss, '_send', side_effect=AssertionError('broker'))):
            p.start()
            self.addCleanup(p.stop)
        self.app = service.Service(self.folder.name, toss.Toss({}))
        self.addCleanup(self.app.close)
        self.arena = self.app.arena
        self.load = patch.object(insiders.Insiders, 'load', autospec=True, side_effect=lambda s, keys, first, last=None: {k: [(r[0], 'buy') for r in items[k]['rows'][65::7]] for k in keys})
        self.filed = self.load.start()
        self.addCleanup(self.load.stop)

    def apply(self, rows, **k):
        now = self.arena.handle(dict(action='circuit'))
        return self.arena.handle(dict(action='applyCircuit', rows=rows, days=5, enabled=True, rev=now['rev'], **k))

    def test_off_until_applied(self):
        seen = self.arena.handle(dict(action='circuit'))
        self.assertEqual((seen['enabled'], len(seen['rows']), seen['rev']), (False, 4, 0))
        v = self.arena.test(['alt'], 9)
        self.assertEqual((v['reward'], v['cues'], len(v['w'])), (None, None, flies.SIZE))
        self.filed.assert_not_called()

    def test_applied_circuit_is_used_kept_and_read_live(self):
        rows = [rewards.path('Finviz 내부거래 검색', 5, 'food', 90), rewards.path('3일 연속 하락', -5, 'death', 60)]
        self.assertTrue(self.apply(rows)['enabled'])
        with self.assertRaises(MarketError):
            self.arena.handle(dict(action='applyCircuit', rows=rows, days=5, enabled=True, rev=0))
        v = self.arena.test(['alt', 'stock'], 12)
        self.assertEqual((len(v['w']), v['cues']['days'], len(v['reward']['rows'])), (flies.SIZE+2*flies.HIDDEN, 5, 2))
        self.assertIn('OXY', v['assets'])
        self.assertIn('시냅스 보상회로', v['taught'])
        self.assertGreater(v['reward']['rows'][0]['chances'], 20)
        self.assertTrue(all(0 <= r['caught'] <= r['hits'] and 'at' not in r for r in v['reward']['rows']))
        self.assertEqual([r[0] for r in v['exam']['rules']][:3], ['수수료를 빼고도 이익', '그냥 들고 있기보다 나음', '거래 20번 이상'])
        self.assertEqual(json.loads(self.arena.path.read_text())['circuit']['rows'], rewards.validate(rows, 5))
        # In use, the fly reads the same signals from today's prices and filings.
        names, fresh, _ = self.arena.wishes(np.array(v['w']), v['assets'], {}, {}, v['cues'])
        self.assertEqual({k for k, *_ in fresh}, set(self.items))
        self.filed.side_effect = MarketError('x')
        self.assertEqual({k for k, *_ in self.arena.wishes(np.array(v['w']), v['assets'], {}, {}, v['cues'])[1]}, {k for k in self.items if k.startswith('KRW-')})
        self.filed.side_effect = lambda s, keys, first, last=None: {k: [] for k in keys}
        # The next round starts from it, also with another circuit or none.
        self.arena.data['use'] = v['id']
        self.apply([rewards.path('RSI 30 이하', 5, 'food', 90)])
        two = self.arena.test(['alt', 'stock'], 10)
        self.assertEqual((len(two['w']), two['parent']), (flies.SIZE+flies.HIDDEN, v['n']))
        now = self.arena.handle(dict(action='circuit'))
        self.arena.handle(dict(action='applyCircuit', rows=rows, days=5, enabled=False, rev=now['rev']))
        three = self.arena.test(['alt', 'stock'], 10)
        self.assertEqual((len(three['w']), three['cues']), (flies.SIZE, None))
        self.assertIn('now', three['rivals'])

    def test_a_saved_sentence_is_read_again(self):
        self.apply([rewards.path('매수 오더블록', 5, 'food', 90)])
        saved = json.loads(self.arena.path.read_text())
        saved['circuit']['rows'][0]['signal'] = [['rsi', 'over', 70]]
        self.arena.path.write_text(json.dumps(saved))
        again = arena.Arena(self.app)
        self.assertEqual(again.data['circuit']['rows'][0]['signal'], [['block', 'up']])

    def test_words_change_the_drawing_only(self):
        before = json.dumps(self.arena.data, sort_keys=True)
        now = self.arena.handle(dict(action='circuit'))
        rows = [{k: r[k] for k in ('name', 'signal', 'output', 'channel', 'level')} for r in now['rows']]
        self.assertEqual(len(self.arena.handle(dict(action='design', text='3번 지워줘', rows=rows+[dict(name='', signal=None, output=5, channel='food', level=1)], days=20))['rows']), 3)
        self.assertEqual(self.arena.handle(dict(action='read', name='골든크로스'))['label'], '20일선이 60일선 위로 돌파')
        for bad in (dict(action='read', name=''), dict(action='read'), dict(action='circuit', x=1), dict(action='design', text='3번 지워', rows='x', days=20)):
            with self.assertRaises(MarketError):
                self.arena.handle(bad)
        self.assertEqual(before, json.dumps(self.arena.data, sort_keys=True))
        self.assertFalse(self.app.read('toss')['orders'])


if __name__ == '__main__':
    unittest.main()
