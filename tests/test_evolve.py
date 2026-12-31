"""The part that changes itself: forward pretend trading, papers that compete, revision at a new high, overhaul thirty percent below it. Offline."""
from pathlib import Path
from unittest.mock import patch
import json
import random
import sys
import unittest

import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
from engine import arena, assets, evolve, recruit, school, team
import test_team


def cut(items, day):
    return {k: dict(x, rows=[r for r in x['rows'] if r[0] <= day]) for k, x in items.items()}


class Forward(test_team.Arithmetic):
    def test_day_by_day_equals_all_at_once_and_starts_at_nothing(self):
        t, days = test_team.eight(5), self.g['days']
        whole = team.simulate(self.g, 500, 640, config=self.config, **team.lineup(t, self.sense, self.config))
        b = dict(evolve.book(), day=days[500], born=days[500])
        for end in (501, 502, 509, 510, 560, 639):          # looked at whenever the office happens to be open
            items = cut(self.items, days[end])
            g = assets.grid(items)
            self.assertEqual(g['days'][-1], days[end])
            b = evolve.forward(b, t, g, team.senses(g, items, self.filings), self.config)
        self.assertAlmostEqual(b['equity'], float(np.prod(1+whole['daily'][:, 0])), 6)
        self.assertEqual((b['closes'], b['day'], len(b['marks'])), (139, days[639], 139))
        self.assertEqual(evolve.forward(b, t, g, team.senses(g, items, self.filings), self.config), b)          # the same close is never counted twice
        new = evolve.forward(evolve.book(), t, self.g, self.sense, self.config)
        self.assertEqual((new['equity'], new['closes'], new['day']), (1., 0, days[-1]))         # the past earns nothing

    def test_papers_ask_only_about_days_nobody_trains_on(self):
        P = school.periods(self.g)
        for look in evolve.LOOKS:
            s = school.stretches(self.g, dict(evolve.FIRST, look=look))
            self.assertEqual(len(s), 3)
            self.assertTrue(all(P['choose'][1] <= a < b <= P['duel'][0] for a, b in s) and all(x[1] <= y[0] for x, y in zip(s, s[1:])), look)
        hold = {look: sum(float(np.prod(1+school.flies.hold(self.g, *x))) for x in school.stretches(self.g, dict(evolve.FIRST, look=look))) for look in ('fall', 'rise')}
        self.assertLessEqual(hold['fall'], hold['rise'])
        t = test_team.eight(2)
        for p in evolve.fresh()['papers']:
            self.assertTrue(np.isfinite(school.grade(p, 'chart', t['chart'], t, self.g, self.sense, self.config)))
            card = school.exam(2, 'chart', t['chart'], t, self.g, self.sense, self.config, p)
            self.assertEqual(card['passed'], all(ok for _, ok in card['rules']))

    def test_every_way_of_teaching_works(self):
        for program in evolve.PROGRAMS:
            w, notes = school.train('chart', {}, self.g, self.sense, self.config, [], .3, np.random.default_rng(1), program=program)
            self.assertTrue(np.isfinite(w).all() and len(w) == team.size('chart') and notes['tested'], program)


class Papers(unittest.TestCase):
    def setUp(self):
        self.e = evolve.valid(evolve.fresh())
        self.ids = [p['id'] for p in self.e['papers']]
        for i, p in enumerate(self.ids):
            self.e['rosters'][p] = {k: dict(id=f'{i}{k}', name=k, w=[0.], score=0.) for k in team.KEYS}

    def books(self, **gain):
        return {p: dict(evolve.book(), equity=1+gain.get(f'p{i}', 0), closes=30, day='2027-02-01') for i, p in enumerate(self.ids)}

    def main(self, equity, peak, closes=30):
        return dict(evolve.book(), equity=equity, peak=peak, closes=closes, day='2027-02-01')

    def test_nothing_changes_without_a_new_close(self):
        e, what = evolve.settle(self.e, self.books(p1=.5), self.main(1.2, 1.2, 0))
        self.assertEqual((what, [p['id'] for p in e['papers']], e['log']), ('', self.ids, []))

    def test_a_new_high_drops_the_worst_and_copies_the_best(self):
        e, what = evolve.settle(self.e, self.books(p0=.10, p1=-.2, p2=.05, p3=.02), self.main(1.1, 1.1), random.Random(1))
        self.assertEqual((what, e['revised'], e['log'][-1]['kind']), ('', 1, 'high'))
        self.assertNotIn(self.ids[1], [p['id'] for p in e['papers']])
        new = next(p for p in e['papers'] if p['id'] not in self.ids)
        self.assertEqual((new['parent'], new['gen'], e['books'][new['id']]['closes']), (self.ids[0], 2, 0))
        self.assertNotEqual(evolve.genes(new), evolve.genes(e['papers'][0]))
        self.assertEqual(e['rosters'][new['id']], e['rosters'][self.ids[0]])
        evolve.valid(e)
        # Below the old high nothing is revised again.
        e2, _ = evolve.settle(e, {}, self.main(1.05, 1.1, 31))
        self.assertEqual(e2['revised'], 1)

    def test_the_better_line_up_takes_over_only_when_clearly_ahead(self):
        e, what = evolve.settle(self.e, self.books(p0=.01, p2=.03), self.main(.99, 1.))
        self.assertEqual((what, e['lead']), ('', self.ids[0]))
        few = self.books(p2=.5)
        few[self.ids[2]]['closes'] = evolve.LEAST-1
        self.assertEqual(evolve.settle(e, few, self.main(.99, 1., 31))[1], '')
        e, what = evolve.settle(e, self.books(p0=.01, p2=.2), self.main(.98, 1., 32))
        self.assertEqual((what, e['lead']), ('lead', self.ids[2]))

    def test_thirty_percent_down_changes_everything(self):
        self.assertEqual(evolve.settle(self.e, {}, self.main(.92, 1.3))[1], '')         # -29.2%
        e, what = evolve.settle(self.e, {}, self.main(.91, 1.3, 31))                    # -30%
        self.assertEqual((what, e['overhauls'], e['times'], e['program']), ('ruin', 1, 2, 'breed'))
        self.assertFalse(set(self.ids) & {p['id'] for p in e['papers']} or any(e['rosters'].values()) or e['main']['closes'])
        seen = [e['program']]
        for _ in range(3):
            e = evolve.overhaul(e, '2027-03-01')
            seen.append(e['program'])
        self.assertEqual(set(seen), set(evolve.PROGRAMS))

    def test_grades_fill_each_line_up_on_its_own(self):
        fly = dict(id='new', name='새파리', w=[1.])
        evolve.grade(self.e, 'chart', fly, {self.ids[0]: .1, self.ids[1]: -.1})
        self.assertEqual([self.e['rosters'][p]['chart']['id'] for p in self.ids], ['new', '1chart', '2chart', '3chart'])


class Desk(test_team.Desk):
    def ask(self, seat, evo, main=None, day='2027-01-05', **more):
        r = dict(cards=[], duels=[], w=[0.]*team.size(seat), notes=dict(tested=1), card=self.card(False), synergy=dict(pairs=[], share={}), record={}, duel=['a', 'b'], forecast=True, day=day, review=None,
                 books={p['id']: dict(evolve.book(), closes=1) for p in evo['papers']}, main=main or dict(evolve.book(), closes=1), grades={p['id']: .1 for p in evo['papers']}, **more)
        self.n += 1
        ask = dict(seat=seat, applicant=dict(fly=f'f{self.n}', name=f'파리{self.n}'), config=self.office.config())
        with patch.object(self.office, '_ask', return_value=ask), patch.object(self.office, '_run', return_value=r):
            self.office.round()

    def fill(self):
        for k in recruit.FIRST:
            self.round(k, False)
        return self.office.data

    def test_the_old_eight_are_kept_aside(self):
        old = dict(v=1, on=True, gone=['x'], seats={k: None for k in 'abcdefgh'})
        self.office.path.write_text(json.dumps(old))
        again = recruit.Office(self.app, self.app.arena)
        self.assertEqual((again.fault, again.data['v'], again.data['on'], again.data['gone'], len(again.data['seats'])), ('', 2, True, ['x'], 16))
        self.assertEqual(json.loads(again.path.with_name('team-eight.json').read_text()), old)

    def test_everybody_leaves_and_every_desk_is_taught_again(self):
        d = self.fill()
        ids = {f['id'] for f in d['seats'].values()}
        self.ask('chart', d['evo'], dict(evolve.book(), equity=.65, peak=1., closes=9))
        self.assertEqual(([f for f in d['seats'].values() if f], sorted(d['hire']), d['waiting'], d['evo']['overhauls']), ([], sorted(team.KEYS), [], 1))
        self.assertFalse(self.office.ready())
        self.assertTrue(ids and self.office.view()['evo']['log'][-1]['kind'] == 'ruin')
        json.loads(self.office.path.read_text())

    def test_the_leading_line_up_sits_down(self):
        d = self.fill()
        e, best = d['evo'], d['evo']['papers'][2]['id']
        e['rosters'][best] = {k: dict(id='b'+k, name='나'+k, w=[0.]*team.size(k), score=9.) for k in team.KEYS}
        with patch.object(evolve, 'leader', return_value=best):
            self.ask('pick', e)
        self.assertEqual({f['id'] for f in d['seats'].values()}, {'b'+k for k in team.KEYS})
        self.assertTrue(self.office.ready())


for made, base in ((Forward, test_team.Arithmetic), (Desk, test_team.Desk)):
    for name in [n for n in dir(base) if n.startswith('test_') and n not in vars(made)]:
        setattr(made, name, None)

if __name__ == '__main__':
    unittest.main()
