"""The eight seats: same rules as the arena, no look ahead, three different examinations, contests and loss limits. Offline."""
from pathlib import Path
from unittest.mock import patch
import json
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine import assets, cash, flies, league, recruit, school, service, team, toss
from engine.market import MarketError
from test_arena import prices, world


def eight(seed=0, size=.7):
    rng = np.random.default_rng(seed)
    return {k: rng.normal(0, size, team.size(k)) for k in team.KEYS}


class Arithmetic(unittest.TestCase):
    def setUp(self):
        self.items = dict(world(wobble=.03), SPY=dict(kind='stock', name='S&P', rows=prices(480, 7, week=True)), TLT=dict(kind='bond', name='TLT', rows=prices(480, 8, week=True)),
                          OXY=dict(kind='stock', name='OXY', rows=prices(480, 9, week=True, wobble=.03)))
        self.items['KRW-BTC'] = dict(kind='btc', name='BTC', rows=prices(700, 11))
        self.filings = {'OXY': [(r[0], 'buy') for r in self.items['OXY']['rows'][65::9]]}
        self.g = assets.grid(self.items)
        self.sense = team.senses(self.g, self.items, self.filings)
        self.config = team.settings()

    def test_inputs_match_their_names(self):
        for k, _, _, names in team.SEATS:
            if k in self.sense:
                self.assertEqual(self.sense[k].shape, (*self.g['close'].shape, len(names)), k)
                self.assertTrue(np.isfinite(self.sense[k]).all() and np.abs(self.sense[k]).max() <= 1.51, k)
        self.assertTrue(self.sense['filings'].any())

    def test_the_past_does_not_change_when_the_future_does(self):
        cut, other = 500, json.loads(json.dumps(self.items))
        for x in other.values():
            for r in x['rows']:
                if r[0] > self.g['days'][cut]:
                    r[1:4] = [v*3 for v in r[1:4]]
                    r[4] *= 9
        later = team.senses(assets.grid(other), other, self.filings)
        for k in self.sense:
            np.testing.assert_allclose(self.sense[k][:cut+1], later[k][:cut+1], atol=1e-6, err_msg=k)
        t = eight()
        a = team.simulate(self.g, 100, 600, config=self.config, detail=True, **team.lineup(t, self.sense, self.config))
        b = team.simulate(assets.grid(other), 100, 600, config=self.config, detail=True, **team.lineup(t, later, self.config))
        self.assertGreater(len(a['log']), 20)
        day = self.g['days'][cut]
        self.assertEqual([r for r in a['log'] if r[0] <= day], [r for r in b['log'] if r[0] <= day])

    def test_costs_slots_and_waiting_are_the_arenas(self):
        # One seat that always wants everything must trade exactly like the arena's own always-buyer.
        w = np.zeros(team.size('chart'))
        w[-1] = 9
        one = np.zeros((1, flies.SIZE))
        one[0, -1] = 9
        a = team.simulate(self.g, 100, 500, config=self.config, detail=True, **team.lineup({'chart': w}, self.sense, self.config))
        b = flies.simulate(one, self.g, 100, 500, True)
        self.assertEqual(a['trades'][0], b['trades'][0])
        np.testing.assert_allclose(a['daily'][:, 0], b['daily'][:, 0])
        self.assertLessEqual(a['own'].sum(2).max(), 5)
        self.assertFalse(team.simulate(self.g, 100, 300, config=self.config, **team.lineup({}, self.sense, self.config))['daily'].any())

    def test_groups_and_settings(self):
        t = eight(3)
        mask, value = team.coalitions(t, self.g, self.sense, self.config, 300, 600)
        whole = np.log1p(team.simulate(self.g, 300, 600, config=self.config, **team.lineup(t, self.sense, self.config))['daily']).sum()
        self.assertAlmostEqual(value[255], whole)
        names = [*team.SUBJECTS, 'judge']
        for seat in ('risk', 'judge', 'rules'):            # a whole subject leaves together
            off = team.settings()
            for k in team.KEYS:
                if team.SUBJECT.get(k, k) == seat:
                    off[k]['on'] = False
            left = np.log1p(team.simulate(self.g, 300, 600, config=off, **team.lineup(t, self.sense, off))['daily']).sum()
            self.assertAlmostEqual(value[255-(1 << names.index(seat))], left, msg=seat)
        quiet = team.settings()
        quiet['chart']['voice'] = quiet['swing']['voice'] = 0
        self.assertAlmostEqual(np.log1p(team.simulate(self.g, 300, 600, config=quiet, **team.lineup(t, self.sense, quiet))['daily']).sum(), value[255-(1 << names.index('chart'))])
        self.assertTrue(team.valid(quiet))
        for bad in ({}, None, dict(quiet, chart=dict(on=1, voice=1, off=[])), dict(quiet, chart=dict(on=True, voice=300, off=[])), dict(quiet, filings=dict(on=True, voice=9, off=[0, 1, 2])), dict(quiet, x=1), dict(quiet, chart=dict(on=True, voice=5, off=[0, 0]))):
            self.assertFalse(team.valid(bad))

    def test_the_live_decision_is_the_simulated_one(self):
        t, last = eight(5), len(self.g['days'])-1
        line = team.lineup(t, self.sense, self.config)
        row = {k: v[last] for k, v in self.sense.items()}
        for j in range(len(self.g['keys'])):
            me = np.zeros(5)
            me[4] = self.g['x'][last, j, 11]
            p, says, cells = team.look(t, self.config, row, j, me)
            for i, k in enumerate(team.KEYS[:5]):
                self.assertAlmostEqual(says[i], float(line['votes'][k][0, last, j]), 5)
            want = team.weigh(np.array(says)[None, None], me[None, None], t['judge'][None], self.config)[0, 0]
            self.assertAlmostEqual(p, float(want))
            self.assertEqual(set(cells), set(team.KEYS))

    def test_examinations_never_share_days_with_lessons_or_each_other(self):
        P = school.periods(self.g)
        spans = [P['learn'], P['choose'], *P['exam'], P['duel']]
        self.assertTrue(all(a[1] <= b[0] for a, b in zip(spans, spans[1:])))
        self.assertEqual(spans[-1][1], len(self.g['days']))
        seen = []
        real = team.simulate
        with patch.object(team, 'simulate', side_effect=lambda g, a, b, *x, **k: seen.append((a, b)) or real(g, a, b, *x, **k)):
            w, notes = school.train('chart', {}, self.g, self.sense, self.config, [], .6, np.random.default_rng(1))
        self.assertTrue(seen and all(b <= P['choose'][1] for _, b in seen))
        self.assertGreaterEqual(notes['tested'], school.CROWD)
        card = school.exam(2, 'chart', w, {}, self.g, self.sense, self.config)
        self.assertEqual((card['start'], card['number'], len(card['rules'])), (self.g['days'][P['exam'][1][0]], 2, 4))
        self.assertEqual(card['passed'], all(ok for _, ok in card['rules']))

    def test_a_useless_fly_does_not_pass_and_a_tie_changes_nothing(self):
        nobody = np.zeros(team.size('pick'))
        self.assertFalse(any(school.exam(n, 'pick', nobody, eight(2), self.g, self.sense, self.config)['passed'] for n in (1, 2, 3)))
        self.assertFalse(school.duel('pick', nobody, nobody, eight(2), self.g, self.sense, self.config)['won'])

    def test_synergy_adds_up(self):
        t = eight(4)
        y = school.synergy(t, self.g, self.sense, self.config)
        self.assertEqual(set(y['share']), {*team.SUBJECTS, 'judge'})
        if y['tool']:
            self.assertAlmostEqual(sum(y['share'].values()), float(np.log1p(y['total'])), 2)
            self.assertEqual(len(y['pairs']), 28)

    def test_loss_limits_look_only_at_days_since_the_team_sat_down(self):
        t = eight(6)
        self.assertIsNone(school.review(t, self.g, self.sense, self.config, self.g['days'][-2]))
        r = school.review(t, self.g, self.sense, self.config, self.g['days'][-40])
        self.assertEqual(r['days'], 39)
        self.assertTrue(r['fall'] <= 0 and r['worst'] in t)


class Desk(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for p in (patch('engine.demo.create', return_value=league.new_league(toss.trading_day())), patch.object(assets, 'fetch', side_effect=AssertionError('network'))):
            p.start()
            self.addCleanup(p.stop)
        self.app = service.Service(folder.name, toss.Toss({}))
        self.addCleanup(self.app.close)
        self.office = self.app.arena.office
        self.n = 0

    def card(self, ok, number=1):
        return dict(number=number, passed=ok, gain=.1, empty=0., hold=0., changed=9, luck=.05, start='2026-01-01', end='2026-03-01', rules=[['x', ok]])

    def round(self, seat, first=True, cards=(), duels=(), review=None, flock=None, day='2026-12-30'):
        """One worker answer, as the real one would give it."""
        self.n += 1
        d = self.office.data
        ask = dict(seat=seat, applicant=dict(fly=f'f{self.n}', name=f'파리{self.n}'), config=self.office.config())
        r = dict(cards=[list(c) for c in cards], duels=[list(x) for x in duels], w=[0.]*team.size(seat), notes=dict(tested=1), card=self.card(first), synergy=dict(pairs=[], share={}), record={}, duel=['a', 'b'],
                 forecast=True, day=day, review=review)
        if flock:
            r['flock'] = flock
        with patch.object(self.office, '_ask', return_value=ask), patch.object(self.office, '_run', return_value=r):
            self.office.round()
        return d

    def test_from_the_front_desk_to_the_seat(self):
        for k in recruit.FIRST:
            self.assertEqual(self.office._seat(), k)
            self.round(k, False)
        self.assertTrue(self.office.ready())
        self.assertTrue(all(f['passes'] == 0 for f in self.office.data['seats'].values()))
        rev = self.office.data['rev']
        d = self.round('chart')
        a = d['waiting'][0]
        self.assertEqual((a['passes'], a['seat'], d['rev']), (1, 'chart', rev))
        self.round('pick', False, [(a['id'], self.card(True, 2))])
        self.assertEqual((d['waiting'][0]['passes'], d['seats']['chart']['id']), (2, 'f1'))
        self.round('pick', False, [(a['id'], self.card(True, 3))], [(a['id'], dict(won=True, new=.2, old=.1))])
        self.assertEqual((d['seats']['chart']['id'], d['seats']['chart']['passes'], d['waiting'], d['duels']), (a['id'], 3, [], [1, 0]))
        self.assertEqual(d['rev'], rev+1)
        self.assertNotIn('chart', d['bench'])           # the temporary one it replaced had not earned a place on the bench
        self.assertEqual(json.loads(self.office.path.read_text())['seats']['chart']['id'], a['id'])
        # The next challenger loses the contest and waits; a later one fails its second examination and is gone.
        b = self.round('chart')['waiting'][0]
        self.round('pick', False, [(b['id'], self.card(True, 2))])
        self.round('pick', False, [(b['id'], self.card(True, 3))], [(b['id'], dict(won=False, new=.0, old=.1))])
        self.assertEqual((d['seats']['chart']['id'], [x['id'] for x in d['bench']['chart']], d['duels']), (a['id'], [b['id']], [1, 1]))
        c = self.round('risk')['waiting'][0]
        self.round('pick', False, [(c['id'], self.card(False, 2))])
        self.assertEqual(d['waiting'], [])
        self.assertEqual(d['passes'], [3, 2, 2])
        # A better line-up out of flies that all earned a seat.
        self.round('pick', False, flock=dict(picks={k: int(k == 'chart') for k in team.KEYS}, new=.3, old=.1, won=True))
        self.assertEqual((d['seats']['chart']['id'], d['bench']['chart'][0]['id']), (b['id'], a['id']))

    def test_loss_limits(self):
        for k in recruit.FIRST:
            self.round(k, False)
        d, cost = self.office.data, {k: .01 for k in team.KEYS}
        cost['risk'] = -.04
        self.round('pick', False, review=dict(fall=-.03, worst='risk', cost=cost))
        self.assertEqual(d['cut'], {})
        self.round('pick', False, review=dict(fall=-.06, worst='risk', cost=cost))
        self.assertEqual((d['cut'], self.office.config()['risk']['voice'], d['config']['risk']['voice']), ({'risk': .5}, 50, 100))
        self.round('pick', False, review=dict(fall=-.08, worst='risk', cost=cost))
        self.assertIsNone(d['seats']['risk'])
        self.assertEqual((self.office._seat(), self.office.ready()), ('risk', False))
        self.assertEqual([e['kind'] for e in d['journal'] if e['kind'] in ('cut', 'out')], ['cut', 'out'])

    def test_a_round_that_measured_another_team_is_dropped(self):
        self.round('chart', False)
        ask = dict(seat='pick', applicant=dict(fly='x', name='x'), config=self.office.config())
        new = team.settings()
        new['chart']['voice'] = 50

        def turn(_):
            self.office.handle(dict(action='set', config=new))
            return {}
        with patch.object(self.office, '_ask', return_value=ask), patch.object(self.office, '_run', side_effect=turn):
            self.office.round()
        self.assertIsNone(self.office.data['seats']['pick'])

    def test_requests(self):
        for bad in (dict(action='x'), dict(action='set'), dict(action='set', config={}), dict(action='on', on=1), dict(action='status', after='0'), dict(action='say', text='', config=team.settings()),
                    dict(action='say', text='안녕', config=team.settings()), dict(action='say', text='비밀번호 1', config=team.settings()), dict(action='think')):
            with self.assertRaises(MarketError):
                self.office.handle(bad)
        silent = {k: dict(on=k == 'judge', voice=100, off=[]) for k in team.KEYS}
        with self.assertRaises(MarketError):
            self.office.handle(dict(action='set', config=silent))
        for text, seat, want in (('급락 감시는 꺼 줘', 'risk', (False, 100)), ('추세 150', 'chart', (True, 150)), ('코인 시장을 더 크게', 'crypto', (True, 150)), ('추세 규칙은 조용히', 'study', (True, 50)), ('돌파 규칙은 꺼 줘', 'break', (False, 100))):
            c = self.office.handle(dict(action='say', text=text, config=team.settings()))['config']
            self.assertEqual((c[seat]['on'], c[seat]['voice']), want, text)
            self.assertEqual({k: v for k, v in c.items() if k != seat}, {k: v for k, v in team.settings().items() if k != seat})
        self.assertFalse(self.app.read('toss')['orders'] or self.app.read(cash.MODE))

    def test_a_broken_file_is_left_alone(self):
        self.office.path.write_text('{"v":1}')
        again = recruit.Office(self.app, self.app.arena)
        self.assertTrue(again.fault)
        with self.assertRaises(MarketError):
            again.handle(dict(action='on', on=True))
        self.assertEqual(self.office.path.read_text(), '{"v":1}')


if __name__ == '__main__':
    unittest.main()
