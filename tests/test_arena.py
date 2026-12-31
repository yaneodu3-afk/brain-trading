"""Ten-minute arena, habits from a file, coins and bonds, SEC filings. Offline and without orders."""
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch
import base64
import io
import json
import sys
import tempfile
import time
import unittest
import zipfile

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine import arena, assets, flies, habits, league, sec, service, toss, week_research
from engine.market import MarketError
from engine.sources import Unavailable


def prices(n=700, seed=1, drift=.0005, wobble=.02, start=date(2025, 1, 1), week=False):
    rng = np.random.default_rng(seed)
    out, p, d = [], 100., start
    while len(out) < n:
        if not week or d.weekday() < 5:
            p *= float(np.exp(rng.normal(drift, wobble)))
            out.append([d.isoformat(), p, p*1.01, p*.99, float(rng.integers(100, 900))])
        d += timedelta(days=1)
    return out


def world(n=700, week=False, **k):
    return {f'KRW-T{i}': dict(kind='alt', name=f'시험{i}', rows=prices(n, i+1, week=week, **k)) for i in range(4)}


def upload(text, name='a.csv', code='utf-8'):
    raw = text if isinstance(text, bytes) else text.encode(code)
    return [dict(name=name, data=base64.b64encode(raw).decode())]


class NoPeeking(unittest.TestCase):
    def test_the_past_does_not_change_when_the_future_does(self):
        items = world()
        cut = 500
        other = json.loads(json.dumps(items))
        for x in other.values():
            for r in x['rows'][cut:]:
                r[1:4] = [v*3 for v in r[1:4]]
                r[4] *= 9
        a, b = assets.grid(items), assets.grid(other)
        np.testing.assert_array_equal(a['x'][:cut], b['x'][:cut])
        w = np.random.default_rng(0).normal(0, 1, (6, flies.SIZE))
        one, two = flies.simulate(w, a, 0, 700, True), flies.simulate(w, b, 0, 700, True)
        np.testing.assert_allclose(one['daily'][:cut], two['daily'][:cut])
        self.assertEqual([r for r in one['log'] if r[0] < a['days'][cut]], [r for r in two['log'] if r[0] < a['days'][cut]])
        self.assertGreater(len(one['log']), 20)

    def test_a_decision_is_paid_at_the_next_close(self):
        g = assets.grid({'KRW-T0': dict(kind='alt', name='x', rows=prices(400, 2, wobble=.03))})
        w = np.zeros((1, flies.SIZE))
        w[0, -1] = 9                    # always wants to own
        run = flies.simulate(w, g, 100, 400, True)
        self.assertEqual(run['log'][0][0], g['days'][101])
        c = g['close'][:, 0]
        self.assertAlmostEqual(run['daily'][1, 0], -.0015*.2)
        self.assertAlmostEqual(run['daily'][2, 0], .2*(c[102]/c[101]-1))
        self.assertEqual(run['trades'][0], 1)
        w[0, -1] = -9
        self.assertFalse(flies.simulate(w, g, 100, 400)['daily'].any())

    def test_breeding_never_reads_the_exam_days(self):
        g = assets.grid(world())
        a, b, c, n = flies.split(g)
        self.assertTrue(a < b < c < n)
        with patch.object(flies, 'simulate', wraps=flies.simulate) as run:
            flies.breed(g, [], 32, 5, generations=3)
        self.assertTrue(run.call_args_list)
        self.assertTrue(all(call.args[3] <= c for call in run.call_args_list))

    def test_each_generation_sees_another_part(self):
        g = assets.grid({f'KRW-T{i}': dict(kind='alt', name='x', rows=prices(700, i)) for i in range(10)})
        a, b, c, _ = flies.split(g)
        with patch.object(flies, 'simulate', wraps=flies.simulate) as run:
            flies.breed(g, [], 32, 9, generations=6)
        learning = [k.args for k in run.call_args_list if len(k.args[0]) == 32]
        self.assertEqual(len(learning), 12)                       # itself and a shaken copy
        self.assertTrue(all(len(x[1]['keys']) == 6 and a <= x[2] < x[3] <= b for x in learning))
        self.assertGreater(len({(tuple(x[1]['keys']), x[2]) for x in learning}), 4)
        self.assertFalse(np.array_equal(learning[0][0], learning[1][0]))
        whole = [k.args for k in run.call_args_list if len(k.args[0]) == 24]
        self.assertTrue(all(len(x[1]['keys']) == 10 and (x[2], x[3]) == (b, c) for x in whole))

    def test_shut_markets_do_not_trade_or_move(self):
        items = dict(world(), TLT=dict(kind='bond', name='채권', rows=prices(480, 9, week=True)))
        g = assets.grid(items)
        j = g['keys'].index('TLT')
        w = np.random.default_rng(3).normal(0, 1, (20, flies.SIZE))
        log = [r for r in flies.simulate(w, g, 0, 600, True)['log'] if r[2] == 'TLT']
        self.assertTrue(log)
        self.assertTrue(all(date.fromisoformat(r[0]).weekday() < 5 for r in log))
        sat = next(i for i, d in enumerate(g['days'][100:], 100) if date.fromisoformat(d).weekday() == 5)
        self.assertEqual(g['close'][sat, j], g['close'][sat-1, j])

    def test_exam_is_strict(self):
        g = assets.grid(world(drift=0))
        w = np.random.default_rng(1).normal(0, .5, flies.SIZE)
        one, ten = flies.exam(w, g), flies.exam(w, g, 10)
        self.assertEqual(one['gain'], ten['gain'])
        self.assertIn('10%', one['rules'][3][0])
        self.assertIn('1%', ten['rules'][3][0])
        self.assertEqual(flies.luck(np.zeros(200)), 1)
        self.assertGreater(flies.luck(np.random.default_rng(0).normal(0, .01, 300)), .05)
        self.assertLess(flies.luck(np.full(300, .001)), .01)

    def test_never_more_than_five_things(self):
        g = assets.grid({f'KRW-T{i}': dict(kind='alt', name='x', rows=prices(400, i)) for i in range(9)})
        w = np.zeros((1, flies.SIZE))
        w[0, -1] = 9
        log = flies.simulate(w, g, 100, 400, True)['log']
        self.assertEqual(len(log), 5)


class Habits(unittest.TestCase):
    names = {'005930': '005930.KS', '삼성전자': '005930.KS', 'KRW-BTC': 'KRW-BTC', 'BTC': 'KRW-BTC', '비트코인': 'KRW-BTC', 'NVDA': 'NVDA'}

    def test_broker_files(self):
        kr = '계좌번호,123-45-678901\n이름,홍길동\n\n체결일자,종목명,매매구분,체결수량,체결단가,거래금액\n2026.01.05,삼성전자,현금매수,10,"71,000",710000\n2026.01.09,삼성전자,현금매도,10,72000,720000\n2026.01.09,삼성전자,매수취소,1,1,1\n2026-01-10,이상한회사,매수,1,1,1\n'
        for code in ('utf-8-sig', 'cp949'):
            r = habits.read(upload(kr, code=code), self.names)
            self.assertEqual(r['trades'], [['2026-01-05', '005930.KS', 'BUY'], ['2026-01-09', '005930.KS', 'SELL']])
            self.assertEqual((r['unknown'], r['skipped']), ([('이상한회사', 1)], 1))
            self.assertNotIn('678901', json.dumps(r, ensure_ascii=False))
        up = '체결시간\t코인\t마켓\t종류\t거래수량\n2026-02-01 03:04:05\tBTC\tKRW\t매수\t0.1\n2026-02-03 03:04:05\tBTC\tKRW\t매도\t0.1\n'
        self.assertEqual(len(habits.read(upload(up, 'u.tsv'), self.names)['trades']), 2)
        en = 'Date,Symbol,Side,Qty\n20260301,NVDA,BUY,1\n20260305,NVDA,SELL,1\n2099-01-01,NVDA,BUY,1\n'
        self.assertEqual([t[2] for t in habits.read(upload(en), self.names)['trades']], ['BUY', 'SELL'])

    def test_workbook(self):
        ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
        words = ['거래일', '종목', '구분', '삼성전자(005930)', '매수']
        out = io.BytesIO()
        with zipfile.ZipFile(out, 'w') as z:
            z.writestr('xl/sharedStrings.xml', f'<sst {ns}>'+''.join(f'<si><t>{w}</t></si>' for w in words)+'</sst>')
            z.writestr('xl/worksheets/sheet1.xml', f'<worksheet {ns}><sheetData><row><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c><c r="C1" t="s"><v>2</v></c></row>'
                       '<row><c r="A2"><v>46027</v></c><c r="B2" t="s"><v>3</v></c><c r="C2" t="s"><v>4</v></c></row></sheetData></worksheet>')
        self.assertEqual(habits.read(upload(out.getvalue(), 'x.xlsx'), self.names)['trades'], [['2026-01-05', '005930.KS', 'BUY']])
        bad = io.BytesIO()
        with zipfile.ZipFile(bad, 'w') as z:
            z.writestr('xl/worksheets/sheet1.xml', '<!DOCTYPE a [<!ENTITY b "c">]><worksheet/>')
        for raw, name in ((bad.getvalue(), 'x.xlsx'), (b'not a zip', 'x.xlsx'), (b'a,b\n1,2', 'x.csv'), (b'x', 'x.exe')):
            with self.assertRaises(MarketError):
                habits.read(upload(raw, name), self.names)

    def test_a_clear_habit_is_copied(self):
        items = world(600, wobble=.03)
        g = assets.grid(items)
        trades = []
        for j, k in enumerate(g['keys']):       # buys after a deep fall, sells after a strong rise
            held = False
            for t in range(80, 600):
                low = g['x'][t-1, j, 2]
                if not held and low < -.45 or held and low > .35:
                    held = not held
                    trades.append([g['days'][t], k, 'BUY' if held else 'SELL'])
        trades.sort()
        self.assertGreater(len(trades), 30)
        w, stat = habits.copy(g, trades)
        self.assertEqual(w.shape, (flies.SIZE,))
        self.assertGreater(stat['alike'], .7)
        with self.assertRaisesRegex(MarketError, '모자랍니다'):
            habits.copy(g, trades[:4])


class Run(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.items = world(500, wobble=.03)
        for p in (patch('engine.demo.create', return_value=league.new_league(toss.trading_day())), patch.object(assets, 'fetch', side_effect=AssertionError('network')),
                  patch.object(toss.Toss, '_send', side_effect=AssertionError('broker')), patch.object(arena, 'FLIES', 32),
                  patch.object(assets.Assets, 'catalog', lambda s, kinds: {k: (x['kind'], x['name']) for k, x in self.items.items()}),
                  patch.object(assets.Assets, 'days', lambda s, k, age=0: self.items[k]['rows']),
                  patch.object(assets.Assets, 'now', lambda s, keys: {k: self.price(k) for k in keys})):
            p.start()
            self.addCleanup(p.stop)
        self.app = service.Service(root.name, toss.Toss({}))
        self.addCleanup(self.app.close)
        self.a = self.app.arena
        self.later = 1

    def price(self, k):
        r = self.items[k]['rows'][-1]
        return r[1], (date.fromisoformat(r[0])+timedelta(days=self.later)).isoformat()

    def ready(self):
        v = self.a.test(['alt'], 12)
        return self.a.handle(dict(action='use', id=v['id']))

    def test_whole_round(self):
        s = self.a.handle(dict(action='status'))
        self.assertEqual((s['running'], s['result'], s['book'], s['minutes']), (False, None, None, 10))
        with self.assertRaisesRegex(MarketError, '먼저 시험'):
            self.a.handle(dict(action='open', amount=1_000_000))
        for bad in ([], ['x'], ['alt', 'alt'], 'alt'):
            with self.assertRaises(MarketError):
                self.a.handle(dict(action='start', kinds=bad))
        self.a.start(['alt'], seconds=12)
        with self.assertRaisesRegex(MarketError, '이미'):
            self.a.handle(dict(action='start', kinds=['alt']))
        for _ in range(300):
            if not self.a.running:
                break
            time.sleep(.1)
        s = self.a.handle(dict(action='status'))
        self.assertEqual((s['issue'], len(s['result']['rules']), s['result']['n']), ('', 4, 1))
        self.assertEqual(s['use'], '')              # a test alone changes nothing
        self.assertGreaterEqual(s['result']['flies'], 32)
        self.assertNotIn('"w"', json.dumps(s))
        s = self.a.handle(dict(action='use', id=s['result']['id']))
        again = arena.Arena(self.app)
        self.assertEqual(again.data['use'], s['use'])

    def test_the_second_round_starts_from_the_version_in_use(self):
        self.ready()
        with patch.object(flies, 'breed', wraps=flies.breed) as b:
            v = self.a.test(['alt'], 12)
        np.testing.assert_allclose(b.call_args.args[1][0], self.a.version()['w'])
        self.assertEqual((v['n'], v['parent'], v['exam']['attempts']), (2, 1, 2))
        self.assertIn('now', v['rivals'])
        self.assertEqual(self.a.version()['n'], 1)

    def test_alone_it_changes_only_after_passing(self):
        self.ready()
        first = self.a.data['use']
        real = flies.exam

        def card(ok, gain):
            def mark(w, g, n=1):
                return dict(real(w, g, n), passed=ok, gain=gain if n > 1 else -.5)
            return mark
        with patch.object(flies, 'exam', card(False, .5)):
            self.a.test(['alt'], 10, auto=True)
        self.assertEqual(self.a.data['use'], first)
        with patch.object(flies, 'exam', card(True, .5)):
            v = self.a.test(['alt'], 10, auto=True)
        self.assertEqual(self.a.data['use'], v['id'])
        self.assertTrue(self.a.version(first))      # the old one stays, to go back to

    def test_book_money_adds_up(self):
        self.ready()
        w = np.zeros(flies.SIZE)
        w[-1] = 9
        self.a.version()['w'] = arena.lean(w)
        self.a.handle(dict(action='open', amount=1_000_000))
        self.later = 0
        self.a.tick()
        b = self.app.read(arena.MODE)
        self.assertEqual((len(b['held']), len(b['orders'])), (0, 4))        # decided at a close, waits for the next price
        self.later = 1
        self.a.tick()
        b = self.app.read(arena.MODE)
        self.assertEqual(len(b['held']), 4)
        spent = sum(h['cost'] for h in b['held'].values())
        self.assertEqual(b['cash']+spent, 1_000_000)
        self.assertTrue(all(h['cost'] <= 200_000 for h in b['held'].values()))
        self.assertLess(self.a.equity(b), 1_000_000)
        checks = b['checks']
        w[-1] = -9
        self.a.version()['w'] = arena.lean(w)
        self.a.handle(dict(action='use', id=self.a.data['use']))
        self.a.tick()
        b = self.app.read(arena.MODE)
        self.assertEqual((len(b['held']), b['checks']), (0, checks+1))
        self.assertTrue(990_000 < b['cash'] < 1_000_000)
        self.assertEqual(sum(x['profit'] for x in b['log'] if x['side'] == 'SELL'), b['cash']-1_000_000)
        s = self.a.handle(dict(action='pause', id=b['id']))
        with self.assertRaises(MarketError):
            self.a.handle(dict(action='close', id=s['book']['id'], confirm='x'))
        self.assertIsNone(self.a.handle(dict(action='close', id=s['book']['id'], confirm='모의 장부 지우기'))['book'])
        self.assertFalse(self.app.read('toss')['orders'])

    def test_learning_keeps_the_fly_and_not_the_file(self):
        g = assets.grid(self.items)
        rows = ['계좌,99-88-777', '날짜,종목,구분,금액']
        for j, k in enumerate(g['keys']):
            held = False
            for t in range(80, 500):
                low = g['x'][t-1, j, 2]
                if not held and low < -.4 or held and low > .3:
                    held = not held
                    rows.append(f"{g['days'][t]},{k},{'매수' if held else '매도'},123456789")
        with patch.object(arena.Arena, 'names', lambda s: {k: k for k in self.items}), patch.object(habits, 'date', wraps=date) as d:
            d.today.return_value = date(2030, 1, 1)
            d.side_effect = date
            s = self.a.handle(dict(action='learn', files=upload('\n'.join(rows))))
        self.assertGreater(s['habit']['alike'], .5)
        saved = self.a.path.read_text()
        for secret in ('99-88-777', '123456789'):
            self.assertNotIn(secret, saved)
        v = self.a.test(['alt'], 10)
        self.assertTrue(v['habit'])
        self.assertIn('mine', v['rivals'])
        self.assertIsNone(self.a.handle(dict(action='forget'))['habit'])


class Filings(unittest.TestCase):
    def test_sectors_and_other_names(self):
        for code, name in (('3674', 'Technology'), ('6331', 'Financial Services'), ('3531', 'Industrials'), ('2834', 'Healthcare'), ('1311', 'Energy'), ('4911', 'Utilities'), ('6798', 'Real Estate')):
            self.assertEqual(sec.sector_of(code), name)
        self.assertIsNone(sec.sector_of('9995'))
        base = dict(cik='1', namespace='us-gaap', unit='USD', fy=2026, fp='Q3', form='10-Q', filed='2026-11-01', start='2026-01-01', end='2026-09-30', accn='a')
        extra = [dict(base, tag='ProfitLoss', val=5), dict(base, tag='NetIncomeLossAvailableToCommonStockholdersBasic', val=4)]
        out = sec.complete([dict(base, tag='Revenues', val=9)], extra)
        self.assertEqual([r['val'] for r in out if r['tag'] == 'NetIncomeLoss'], [4])
        self.assertEqual(len(sec.complete([dict(base, tag='NetIncomeLoss', val=7)], extra)), 1)      # a reported line is never replaced

    def test_contact_is_sent_only_when_given(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            fake = root/'python'
            fake.write_text('#!/bin/sh\ncat > "$HOME/asked.json"\nprintf \'x\\n@@{"ok":true,"data":{"rows":[["2026-12-01","P",100,"a"],["2026-12-02","S",30,"b"],["2020-01-01","P",9,"c"]],"filings":3}}\'\n')
            fake.chmod(0o755)
            s = sec.Sec(root/'public', fake)
            with self.assertRaisesRegex(Unavailable, '연락처'):
                s.insiders('1', date(2026, 12, 30))
            self.assertFalse((root/'public'/'sec'/'asked.json').exists())
            for bad in ('x', 'a@b', 'a b@c.de', 'a@b.c\nX: y', 5):
                with self.assertRaises(ValueError):
                    s.contact.set(bad)
            s.contact.set('someone@example.com')
            self.assertEqual((root/'sec-contact.json').stat().st_mode & 0o777, 0o600)
            self.assertEqual(s.insiders('1', date(2026, 12, 30)), [('2026-12-01', 100), ('2026-12-02', -30)])
            self.assertEqual(json.loads((root/'public'/'sec'/'asked.json').read_text())['contact'], 'someone@example.com')
            s.contact.set('')
            self.assertEqual(s.contact.get(), '')

    def test_refusing_feed_is_gone(self):
        text = Path(week_research.__file__).read_text()
        self.assertNotIn('mk.co.kr', text)
        self.assertIn('hankyung.com', text)


if __name__ == '__main__':
    unittest.main()
