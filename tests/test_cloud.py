"""The paper research engine, the approval ledger and the watcher. Synthetic prices and people only; nothing here reaches a venue."""
from pathlib import Path
from statistics import mean
from unittest.mock import patch
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cloud import lab as L, markets as M, policy as P, run, watch

T0 = 1_798_700_000
BTC, DOGE, NVDA = 'UPBIT:KRW:BTC', 'UPBIT:KRW:DOGE', 'TOSS:US:NVDA'
quiet = lambda *a, **k: None


class Base(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)
        self.lab = self.open()
        for i in range(4):
            self.lab.join(f'fly-{i}', 'worker', T0)
        for j in run.JUDGES:
            self.lab.join(j, 'judge', T0)

    def open(self, **k):
        lab = L.Lab(self.dir/'lab.db', **k)
        self.addCleanup(lab.db.close)
        return lab

    def round(self, price, t, weights=(1., .8, .3), symbol=BTC, kind='btc', judges=run.JUDGES):
        for i, w in enumerate(weights):
            if f'fly-{i}' in self.lab.active():
                self.lab.propose(f'fly-{i}', symbol, kind, 'technical', w, t)
        return self.lab.step(symbol, kind, price, t, t, 'open', judges)


class Markets(unittest.TestCase):
    def test_names_and_classes(self):
        self.assertEqual([M.identify(k) for k in ('KRW-BTC', 'KRW-ETH', 'KRW-DOGE', '005930.KS', 'NVDA')],
                         [(BTC, 'btc'), ('UPBIT:KRW:ETH', 'alt'), (DOGE, 'meme'), ('TOSS:KOSPI:005930', 'stock'), (NVDA, 'stock')])
        for bad in ('KRW-NEWCOIN', '', 'nvda', '12345.KS', None):
            with self.assertRaises(M.Unknown):
                M.identify(bad)

    def test_shares_follow_the_exchange_calendar(self):
        day = (T0, T0+23_400)
        self.assertEqual(M.state('stock', T0+100, T0+90, day), 'open')
        self.assertEqual(M.state('stock', day[1], day[1]-1, day), 'closed')             # the bell
        self.assertEqual(M.state('stock', T0-1, T0-60_000, day), 'closed')
        self.assertEqual(M.state('stock', T0+5000, T0-80_000, None), 'closed')          # a holiday has no session
        self.assertEqual(M.state('stock', T0+5000, T0+100, day), 'halted')              # everybody else trades, this one does not

    def test_coins_trade_all_day_and_rest_with_the_exchange(self):
        self.assertEqual(M.state('btc', T0, T0-10, venue_last=T0-1), 'open')
        self.assertEqual(M.state('meme', T0, T0-900, venue_last=T0-1), 'halted')
        self.assertEqual(M.state('meme', T0, T0-900, venue_last=T0-800), 'maintenance')
        self.assertEqual(M.state('btc', T0, T0+60), 'stale')

    def test_one_coin_no_longer_listed_does_not_silence_the_rest(self):
        def get(url):
            if 'market/all' in url:
                return [dict(market='KRW-BTC', market_event=dict(warning=False)), dict(market='KRW-DOGE', market_event=dict(warning=True))]
            self.assertTrue(url.endswith('markets=KRW-BTC'))
            return [dict(market='KRW-BTC', trade_price=1., trade_timestamp=T0*1000)]
        self.assertEqual([r['key'] for r in M.coins(['KRW-BTC', 'KRW-BONK', 'KRW-DOGE'], get)], ['KRW-BTC'])


class Trials(Base):
    def test_only_what_was_public_may_be_used(self):
        h = self.lab.fact('SEC', 'NVDA-4', T0-50, T0-20, dict(buy=1))
        late = self.lab.fact('SEC', 'NVDA-5', T0-50, T0+20, dict(buy=1))         # public, but this server had not got it yet
        blind = self.lab.fact('news', 'x', None, T0-20, dict(text='?'))
        self.assertTrue(self.lab.propose('fly-0', NVDA, 'stock', 'quality', 1., T0, facts=[('SEC', 'NVDA-4', h)]))
        for bad in (('SEC', 'NVDA-5', late), ('news', 'x', blind), ('SEC', 'none', 'h')):
            with self.assertRaisesRegex(ValueError, '공개'):
                self.lab.propose('fly-0', NVDA, 'stock', 'quality', 1., T0, facts=[bad])
        new = self.lab.fact('SEC', 'NVDA-4', T0+500, T0+510, dict(buy=2))        # a correction is another version with its own time
        with self.assertRaises(ValueError):
            self.lab.propose('fly-0', NVDA, 'stock', 'quality', 1., T0, facts=[('SEC', 'NVDA-4', new)])

    def test_alone_and_together_with_the_same_budget(self):
        self.round(100., T0)
        self.assertEqual(self.round(110., T0+60), 1)
        rows = self.lab.db.execute('select ids,net,excess from trials where stretch=1').fetchall()
        self.assertEqual(len(rows), 7)
        best = max(rows, key=lambda r: r[1])
        self.assertAlmostEqual(best[1], .1-.001*2.1)
        fp = self.lab.points('provisional')
        pool = mean(r[2] for r in rows)*10_000
        flies, judges = (sum(v for k, v in fp.items() if k.startswith(p)) for p in ('fly', 'judge'))
        self.assertAlmostEqual(flies, .75*pool)
        self.assertTrue(0 < judges <= .25*pool+1e-9 and not any('fly-2' in k for k in fp))

    def test_a_loss_pays_nobody_and_is_counted(self):
        self.round(100., T0)
        self.round(70., T0+60)
        self.assertEqual(self.lab.points(), {})
        self.assertEqual(self.lab.db.execute('select sum(tries),sum(fails) from proposals').fetchone(), (3, 2))

    def test_the_same_idea_is_one_trial_and_one_reward(self):
        a = self.lab.propose('fly-0', BTC, 'btc', 'technical', .9, T0)
        b = self.lab.propose('fly-1', BTC, 'btc', 'quant', .9, T0)
        self.lab.propose('fly-1', BTC, 'btc', 'quant', .9, T0)
        self.assertEqual((a, self.lab.authors(a)), (b, ['fly-0', 'fly-1']))
        self.lab.step(BTC, 'btc', 100., T0, T0, 'open')
        self.lab.step(BTC, 'btc', 110., T0+60, T0+60, 'open')
        fp = self.lab.points()
        self.assertAlmostEqual(fp['fly-0'], fp['fly-1'])
        self.assertAlmostEqual(sum(fp.values()), .75*.4*(.1-.0021)*10_000)

    def test_dissent_is_tried_but_paid_only_as_a_judge(self):
        p = self.lab.propose('judge-contrary', BTC, 'btc', 'dissent', .9, T0)
        self.lab.step(BTC, 'btc', 100., T0, T0, 'open')
        self.lab.step(BTC, 'btc', 110., T0+60, T0+60, 'open')
        self.assertEqual(self.lab.db.execute('select status,tries from proposals where id=?', (p,)).fetchone(), ('done', 1))
        self.assertEqual(self.lab.points(), {})

    def test_a_queue_when_there_is_no_room(self):
        self.lab.budget = 7                                    # room for three proposals
        for i in range(3):
            self.lab.db.execute("insert into points values(?,'fly-0','provisional',50)", (900+i,))
        old = self.lab.propose('fly-0', BTC, 'btc', 'technical', .5, T0-9)
        self.lab.db.execute("update proposals set status='done',tries=9 where id=?", (old,))
        ids = {i: self.lab.propose(f'fly-{i % 4}', BTC, 'btc', 'technical', round(.1+i/20, 2), T0) for i in range(12)}
        self.lab.step(BTC, 'btc', 100., T0, T0, 'open')
        on = {r[0] for r in self.lab.db.execute("select id from proposals where status='running'")}
        waiting = self.lab.db.execute("select count(*) from proposals where status='queued'").fetchone()[0]
        self.assertEqual((len(on), waiting), (3, 9))
        self.assertTrue(any(self.lab.authors(p) != ['fly-0'] for p in on) and any(self.lab.authors(p) == ['fly-0'] for p in on))
        for i in range(1, 9):
            self.lab.step(BTC, 'btc', 100., T0+i*60, T0+i*60, 'open')
        self.assertEqual({r[0] for r in self.lab.db.execute("select id from proposals where status='done'")}, {old, *ids.values()})     # nobody is forgotten

    def test_repeating_oneself_does_not_lengthen_the_queue(self):
        self.lab.budget = 7
        for i in range(30):
            for k in range(12):
                self.lab.propose(f'fly-{k % 4}', BTC, 'btc', 'technical', round(.1+k/20, 2), T0+i*60)
            self.lab.step(BTC, 'btc', 100., T0+i*60, T0+i*60, 'open')
        self.assertLessEqual(self.lab.db.execute("select count(*) from proposals where status='queued'").fetchone()[0], 12)

    def test_closed_halted_and_old_prices(self):
        self.round(100., T0, symbol=DOGE, kind='meme')
        self.assertIsNone(self.lab.step(DOGE, 'meme', 100., T0+300, T0+1500, 'halted'))
        self.assertEqual(self.lab.db.execute('select count(*) from stretches where closed is null').fetchone()[0], 1)          # the trial waits
        for bad in (dict(price=float('nan')), dict(price=-1.), dict(seen=T0+400), dict(t=T0+9000, seen=T0+9999)):
            with self.assertRaises(ValueError):
                self.lab.step(**{**dict(symbol=DOGE, kind='meme', price=90., t=T0+600, seen=T0+600, state='open'), **bad})
        self.assertIsNone(self.lab.step(DOGE, 'meme', 90., T0+10, T0+10, 'open'))         # out of order
        # The meme coin comes back sixty percent lower: the whole fall is booked, with both costs, and nobody earns.
        self.assertEqual(self.lab.step(DOGE, 'meme', 40., T0+2000, T0+2000, 'open'), 1)
        self.assertAlmostEqual(min(r[0] for r in self.lab.db.execute('select net from trials where stretch=1')), -.6-.0035*1.4)
        self.assertEqual(self.lab.points(), {})

    def test_restart_and_a_reward_paid_twice(self):
        self.round(100., T0)
        self.round(110., T0+60)
        before = self.lab.points()
        with patch.object(self.lab, '_open', side_effect=RuntimeError('power')), self.assertRaises(RuntimeError):
            self.lab.step(BTC, 'btc', 120., T0+120, T0+120, 'open')                       # cut off in the middle: all or nothing
        again = self.open()
        self.assertEqual((again.points(), again.db.execute('select max(t) from quotes').fetchone()[0]), (before, T0+60))
        self.assertIsNone(again.step(BTC, 'btc', 110., T0+60, T0+90, 'open'))
        again._close((1, 100., T0, 0), 'btc', 110., T0+60)                                # the same stretch settled once more
        self.assertEqual(again.points(), before)
        self.assertEqual(again.step(BTC, 'btc', 120., T0+120, T0+120, 'open'), 2)


class Confirmed(Base):
    def play(self, n, gain):
        for i in range(n):
            t = T0+i*60
            self.lab.propose('fly-0', BTC, 'btc', 'technical', .6, t)
            self.lab.step(BTC, 'btc', 100.*(1+gain(i)) if i % 2 else 100., t, t, 'open')

    def test_waits_for_enough_kept_aside_stretches(self):
        self.play(40, lambda i: .01)
        out = self.lab.confirm('fly-0', {i: .5 for i in range(1, 500)})
        self.assertEqual((out['verdict'], self.lab.points('confirmed')), ('보류', {}))
        self.assertGreater(out['searched'], 30)

    def rise(self, weight, price):
        now = 100.
        for i in range(165):
            t = T0+i*60
            self.lab.propose('fly-0', BTC, 'btc', 'technical', weight(i), t)
            self.lab.step(BTC, 'btc', now, t, t, 'open')
            now *= price(i)
        return {r[0]: .5 for r in self.lab.db.execute('select id from stretches where holdout=1 and closed is not null')}

    def test_no_gift_for_simply_holding_more(self):
        usual = self.rise(lambda i: .95, lambda i: 1.02+.001*(i % 3))
        self.assertGreaterEqual(len(usual), L.SAMPLE)
        out = self.lab.confirm('fly-0', usual)
        self.assertEqual((out['verdict'], self.lab.points('confirmed')), ('미지급', {}))

    def test_paid_for_knowing_when(self):
        up = lambda i: i // 5 % 2 == 0
        usual = self.rise(lambda i: .9 if up(i) else .1, lambda i: 1.03+.001*(i % 3) if up(i) else .97)
        out = self.lab.confirm('fly-0', usual)
        self.assertEqual(out['verdict'], '지급')
        self.assertGreater(out['excess'], out['bar'])
        paid = self.lab.points('confirmed')
        self.lab.confirm('fly-0', usual)
        self.assertEqual(self.lab.points('confirmed'), paid)             # asked twice, paid once


class People(Base):
    def test_reviews_are_anonymous_and_count_once(self):
        for _ in range(3):
            self.lab.review('judge-trend', 'fly-0', 'case', 5, 'accept', T0)
        rows = self.lab.db.execute('select * from reviews').fetchall()
        self.assertEqual(len(rows), 1)
        self.assertNotIn('judge-trend', json.dumps(rows))
        with self.assertRaises(ValueError):
            self.lab.review('fly-0', 'fly-0', 'case', 5, 'accept', T0)

    def test_wrong_rejections_against_what_happened(self):
        def cases(n):
            for i in range(n):
                t = T0+i*120
                p = self.lab.propose('fly-0', BTC, 'btc', 'technical', .9, t)
                self.lab.review('judge-contrary', 'fly-0', p, 1, 'reject', t)
                self.lab.step(BTC, 'btc', 100., t, t, 'open')
                self.lab.step(BTC, 'btc', 105., t+60, t+60, 'open')
        cases(5)
        self.assertEqual(self.lab.wrong_rejections('judge-contrary')['verdict'], '보류')
        self.lab.db.executescript('delete from quotes; delete from stretches; delete from trials; delete from proposals; delete from reviews; delete from authors')
        cases(35)
        self.assertEqual(self.lab.wrong_rejections('judge-contrary')['verdict'], '오판 많음')

    def test_a_deal_is_isolated_audited_and_kept_on_record(self):
        for i in range(12):
            for a, b in (('fly-0', 'fly-1'), ('fly-1', 'fly-0')):
                self.lab.review(a, b, f'c{i}', 5, 'accept', T0)
            for a, b in (('fly-2', 'fly-0'), ('fly-3', 'fly-1'), ('fly-2', 'fly-3')):
                self.lab.review(a, b, f'c{i}', 2, 'reject', T0)
        self.assertEqual({a for a, _ in self.lab.inspect(T0)}, {'fly-0', 'fly-1'})
        self.assertEqual(self.lab.active('worker'), ['fly-2', 'fly-3'])
        with self.assertRaisesRegex(ValueError, '권한'):
            self.lab.propose('fly-0', BTC, 'btc', 'technical', 1., T0)
        self.assertEqual(self.lab.db.execute('select count(*) from reviews').fetchone()[0], 60)
        case = self.lab.db.execute("select id from audits where agent='fly-0'").fetchone()[0]
        for bad in ('fly-0', 'fly-1'):
            with self.assertRaises(ValueError):
                self.lab.audit(case, bad, 'cleared', T0)
        self.lab.audit(case, 'judge-calm', 'cleared', T0)
        self.assertIn('fly-0', self.lab.active())
        other = self.lab.db.execute("select id from audits where agent='fly-1'").fetchone()[0]
        with self.assertRaises(ValueError):                      # free again, but still part of the other half of the case
            self.lab.audit(other, 'fly-0', 'cleared', T0)

    def test_judges_who_always_agree(self):
        twins = {'judge-trend': run.JUDGES['judge-trend'], 'judge-contrary': run.JUDGES['judge-trend'], 'judge-calm': run.JUDGES['judge-calm']}
        for i in range(L.SAMPLE+2):
            self.round(100.+i % 2, T0+i*60, judges=twins)
        self.assertEqual({a for a, _ in self.lab.inspect(T0)}, {'judge-trend', 'judge-contrary'})

    def test_points_that_were_never_earned(self):
        self.round(100., T0)
        self.round(110., T0+60)
        self.assertEqual(self.lab.inspect(T0), [])
        self.lab.db.execute("update points set amount=1e6 where agent='fly-0'")
        self.assertEqual([a for a, _ in self.lab.inspect(T0)], ['fly-0'])
        case = self.lab.db.execute('select id from audits').fetchone()[0]
        self.lab.audit(case, 'fly-2', 'confirmed', T0)
        self.assertNotIn('fly-0', self.lab.points())
        self.assertEqual(self.lab.db.execute("select count(*) from points where agent='fly-0' and sort='void'").fetchone()[0], 1)

    def test_a_new_generation_keeps_room_for_new_ideas(self):
        for i, v in enumerate((9, 7, 5, 1)):
            self.lab.db.execute("insert into points values(1,?,'provisional',?)", (f'fly-{i}', v))
        made = self.lab.breed(T0, keep=3)
        self.assertEqual(sorted(v for v in made.values() if v), [('fly-0', 'fly-1'), ('fly-0', 'fly-2'), ('fly-1', 'fly-2')])
        self.assertTrue(any(v == () for v in made.values()) and set(made) <= set(self.lab.active('worker')))


class Money(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:', isolation_level=None)
        self.now = P.midnight(T0)+3600
        P.approve(self.db, P.scope(), self.now)

    def venues(self, toss=10_000, upbit=20_000, now=None, **more):
        one = dict(t=now or self.now, reserved=0, holdings=0, cost=0, reconciled=True)
        return dict(TOSS=dict(one, cash=toss), UPBIT=dict(one, cash=upbit, **more))

    def test_cash_of_both_and_the_approved_sum(self):
        self.assertEqual(P.allowance(self.db, self.venues(), self.now, 0), 30_000)
        self.assertEqual(P.allowance(self.db, self.venues(reserved=5_000), self.now, 0), 25_000)
        self.assertEqual(P.allowance(self.db, self.venues(toss=900_000), self.now, 0), 30_000)          # a deposit is not an approval
        with self.assertRaisesRegex(P.Refused, '증액'):
            P.approve(self.db, P.scope(budget=50_000), self.now)
        P.approve(self.db, P.scope(budget=50_000), self.now, P.PHRASE)
        self.assertEqual(P.allowance(self.db, self.venues(toss=900_000), self.now, 0), 50_000)

    def test_both_venues_must_answer_and_agree(self):
        for bad in (dict(UPBIT=self.venues()['UPBIT']), self.venues(reconciled=False), self.venues(t=self.now-91), self.venues(holdings=None)):
            with self.assertRaises(P.Refused):
                P.allowance(self.db, bad, self.now, 0)

    def test_forty_five_percent_in_a_korean_day(self):
        v = lambda worth, now=None, cash=0: self.venues(toss=cash, upbit=0, now=now, holdings=worth, cost=30_000)
        P.allowance(self.db, self.venues(), self.now, 0)
        self.assertEqual(P.allowance(self.db, v(16_501), self.now, 0), 0)
        self.assertFalse(self.db.execute('select * from halted').fetchall())
        with self.assertRaisesRegex(P.Refused, '45%'):
            P.allowance(self.db, v(16_500), self.now, 0)
        for worth, cash in ((40_000, 0), (16_500, 1_000_000)):         # neither a rebound nor money put in opens the day again
            with self.assertRaisesRegex(P.Refused, '45%'):
                P.allowance(self.db, v(worth, cash=cash), self.now, 0)
        late, next_day = P.midnight(self.now)+86_399, P.midnight(self.now)+86_400
        with self.assertRaisesRegex(P.Refused, '45%'):
            P.allowance(self.db, v(20_000, late), late, 0)
        self.assertEqual(P.allowance(self.db, self.venues(now=next_day), next_day, -13_500), 16_500)          # what was lost is not topped up

    def test_only_what_was_approved_and_only_into_a_deep_book(self):
        P.approve(self.db, P.scope(classes=('btc', 'meme')), self.now)
        deep = dict(orderbook_units=[dict(ask_price=100.1, ask_size=900, bid_price=100., bid_size=900)])
        thin = dict(orderbook_units=[dict(ask_price=100.1, ask_size=10, bid_price=100., bid_size=900), dict(ask_price=108., ask_size=900, bid_price=99., bid_size=900)])
        o = dict(venue='UPBIT', kind='meme', product='spot', krw=6_000)
        self.assertLess(P.permit(self.db, o, 30_000, self.venues(), deep)['cost'], .004)
        for bad, book, words in ((o, thin, '호가가 얕'), (o, None, '호가'), (dict(o, kind='alt'), deep, '승인된'), (dict(o, product='futures'), deep, '승인된'), (dict(o, venue='BINANCE'), deep, '승인된'), (dict(o, krw=20_001), deep, '쓸 수 있는')):
            with self.assertRaisesRegex(P.Refused, words):
                P.permit(self.db, bad, 30_000, self.venues(), book)


class Service(Base):
    def rows(self, price, t, **more):
        return lambda keys: [dict(key='KRW-BTC', price=price, traded=t, session=None, venue_last=t), dict(key='KRW-DOGE', price=1., traded=t-more.get('late', 0), session=None, venue_last=t)]

    def share(self, key):
        return dict(key=key, price=10., traded=T0-90_000, session=(T0-90_000, T0-66_600), venue_last=None)

    def test_opinions_become_trials_and_a_broken_feed_is_noticed(self):
        (self.dir/'inbox').mkdir()
        (self.dir/'inbox'/'ideas.json').write_text(json.dumps(dict(t=T0-60, items={'KRW-BTC': dict(chart=.8, filings=-.2, crypto=.4)})))
        go = lambda coins, now: run.cycle(self.lab, self.dir, now, coins, self.share, quiet)
        self.assertEqual(go(self.rows(100., T0), T0)['KRW-BTC'], 'open')
        self.assertEqual({r[0] for r in self.lab.db.execute('select form from proposals')}, {'technical', 'quality', 'quant', 'dissent'})
        self.assertEqual(go(self.rows(103., T0+60, late=900), T0+60), {'KRW-BTC': 'open', 'KRW-DOGE': 'halted', **{k: 'closed' for k in run.SHARES}})
        self.assertTrue(self.lab.points())

        def down(_):
            raise OSError
        n = self.lab.db.execute('select count(*) from stretches').fetchone()[0]
        go(down, T0+120)
        self.assertEqual(self.lab.db.execute('select count(*) from stretches').fetchone()[0], n)
        (self.dir/'heartbeat').write_text(str(T0+60))
        self.assertEqual(watch.look(self.dir, T0+100), {})
        with patch('builtins.print'):
            bad = watch.turn(self.dir, {}, T0+2000)
            self.assertEqual(set(bad), {'heart', 'feed'})
            (self.dir/'heartbeat').write_text(str(T0+2050))
            go(self.rows(104., T0+2050), T0+2050)
            self.assertEqual(watch.turn(self.dir, bad, T0+2060), {})
        said = [json.loads(x)['text'][:2] for x in (self.dir/'alerts.jsonl').read_text().splitlines()]
        self.assertEqual(said, ['문제', '문제', '회복', '회복'])

    def test_one_quiet_coin_does_not_hide_a_dead_feed_and_a_restart_forgets_nothing(self):
        (self.dir/'heartbeat').write_text(str(T0))
        put = lambda s, t: self.lab.db.execute('insert into quotes values(?,?,?,1.,?)', (s, t, t, 'open'))
        put(BTC, T0)
        put(DOGE, T0-5000)
        with patch('builtins.print'):
            bad = watch.turn(self.dir, watch.remembered(self.dir), T0)
            self.assertEqual(set(bad), {'quiet'})
            (self.dir/'heartbeat').write_text(str(T0+900))
            self.assertEqual(set(watch.turn(self.dir, watch.remembered(self.dir), T0+900)), {'feed'})         # another process
            put(BTC, T0+950)
            put(DOGE, T0+950)
            self.assertEqual(watch.turn(self.dir, watch.remembered(self.dir), T0+960), {})
        said = [json.loads(x)['text'] for x in (self.dir/'alerts.jsonl').read_text().splitlines()]
        self.assertEqual([x[:2] for x in said], ['문제', '문제', '회복', '회복'])
        self.assertIn('코인 시세가 들어오지', said[1])

    def test_it_has_no_way_to_order(self):
        for f in (ROOT/'cloud').glob('*.py'):
            text = f.read_text(encoding='utf-8').lower()
            for word in ('api_key', 'secret_key', 'jwt', '/v1/orders', 'authorization', 'from engine', 'import engine'):
                self.assertNotIn(word, text, f.name)

    def test_the_process_goes_on_where_it_was_killed(self):
        code = 'import sys;sys.path.insert(0,sys.argv[1]);from cloud.lab import Lab\nl=Lab(sys.argv[2]);t=int(sys.argv[3])\nl.join("a","worker",t);l.propose("a","UPBIT:KRW:BTC","btc","quant",1.0,t)\nprint(l.step("UPBIT:KRW:BTC","btc",float(sys.argv[4]),t,t,"open"),flush=True)\nimport os;os.kill(os.getpid(),9)'
        out = [subprocess.run([sys.executable, '-B', '-c', code, str(ROOT), str(self.dir/'k.db'), str(T0+i*60), str(100+10*i)], capture_output=True, text=True, env=dict(os.environ)).stdout.strip() for i in range(3)]
        self.assertEqual(out, ['None', '1', '2'])


if __name__ == '__main__':
    unittest.main()
