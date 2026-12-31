"""The one-week task never uses a real account, including in these tests."""
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from engine import league, market, market_paper, practice, service, toss, weekly, week_research as discovery
from engine.sources import Unavailable

START=datetime.fromisoformat('2026-12-26T15:11:00+09:00')


def listing(key='100003'):
    return dict(ticker=key+'.KS',symbol=key,name='가상기업',votes=7,market='KR')


def sample(t):
    return dict(symbol='100003.KS',currency='KRW',type='EQUITY',
        bars=[['2026-12-23',20000,20100,19900,100],['2026-12-24',20000,20100,19900,100]],
        asOf=t.isoformat())


class WeeklyTest(unittest.TestCase):
    def setUp(self):
        root=tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        def fake(*a,**kw):
            stub=patch(*a,**kw)
            self.addCleanup(stub.stop)
            return stub.start()
        self.now=fake('engine.toss.now',return_value=START)
        fake('engine.demo.create',return_value=league.new_league(toss.trading_day()))
        broker=fake('engine.toss.Toss._send',side_effect=AssertionError('broker contact'))
        self.addCleanup(broker.assert_not_called)
        self.app=service.Service(root.name,toss.Toss({}))
        self.addCleanup(self.app.db.close)
        self.addCleanup(self.app.meter.db.close)
        self.original=self.app.read('toss')
        self.week=self.app.week
        self.macro=dict(live=True,exposure=.7,regime='테스트',risk=[])
        self.app.insights.economy=lambda:self.macro
        self.short=fake('engine.week_research.shortlist',return_value=([listing()],{'KR':dict(total=10)}))
        self.research=fake('engine.week_research.analyze',return_value=None)
        self.series=sample(START)
        self.week.prices.get=lambda k:self.series

    def tearDown(self):
        self.assertEqual(self.original,self.app.read('toss'))
        self.assertIsNone(self.app.read(market_paper.MODE))
        self.assertIsNone(self.app.auto)

    def start(self):
        return self.week.handle(dict(action='start',amount=20_000_000))

    def status(self):
        return self.week.handle(dict(action='status'))

    def queue(self):
        self.week.refresh()
        s=self.app.read(weekly.MODE)
        s['pending']=dict(after='2026-12-26',symbol='100003',qty=100,side='BUY',price='20000',
                          reserve=2000400,flyId=1,reason='test',period='2026Q3')
        self.app.save(s)

    def test_isolated_single_book_whole_shares_only(self):
        self.assertFalse(self.status()['open'])
        for p in [dict(amount=10000),dict(amount=20_000_000,symbols=['NVDA']),
                  dict(amount=20_000_000,mode='toss'),dict(amount=20_000_000,fractional=True)]:
            with self.assertRaises(market.MarketError):
                self.week.handle(dict(action='start',**p))
        s=self.start()
        self.assertEqual((s['flies'],s['cash'],s['spent'],s['orders']),(8,20_000_000,0,[]))
        self.assertEqual(datetime.fromisoformat(s['ends'])-START,timedelta(days=7))
        with self.assertRaises(market.MarketError):
            self.start()
        for action in ('deposit','submit','extend','approve','withdraw','clear','order'):
            with self.assertRaises(market.MarketError):
                self.week.handle(dict(action=action))
        self.assertEqual(weekly.Weekly(self.app).handle(dict(action='status')),s)

    def test_daily_refresh_missing_financials_prevents_order(self):
        self.start()
        for _ in range(2):
            self.week.refresh()
        self.assertEqual(self.short.call_count,1)
        s=self.status()
        self.assertEqual(s['checks'],2)
        self.assertEqual(s['rows'][0]['steps'],8)
        self.assertNotEqual(s['rows'][0]['done'],8)
        self.assertIsNone(s['pending'])
        self.assertEqual(s['daily'],[['2026-12-26',20_000_000,20_000_000,0]])
        self.now.return_value+=timedelta(days=1)
        self.week.refresh()
        self.assertEqual(self.short.call_count,2)

    def test_real_planner_to_paper_fill_without_mocking_principles(self):
        # Synthetic price and research fixture, real league, rules, ranking and ledger.
        book=league.new_league('2026-01-02',20_000_000,weekly.MODE)
        practice.seed(book)
        t,_=practice.advance(book)
        self.now.return_value=t.replace(hour=17)
        x=book['stocks']['100003']
        self.series['bars']=x['bars'][:]
        def research(folder,s,stock,active):
            for k in ('research','dossier','auto','feed','forecasts'):
                stock[k]=x[k]
            stock['feed']['checked']=self.now.return_value.isoformat()
        self.research.side_effect=research
        self.start()
        self.week.refresh()
        s=self.status()
        self.assertIsNotNone(s['pending'],s)
        self.assertEqual(s['rows'][0]['done'],8)
        self.assertLessEqual(s['reserved'],4_000_000)
        self.assertEqual(s['pending']['qty'],int(s['pending']['qty']))
        self.assertEqual(s['orders'],[])
        self.now.return_value+=timedelta(days=1)
        self.series['bars'].append(['2026-01-06',1200,1225,1190,300])
        self.week.refresh()
        self.week.refresh()
        v=self.status()
        self.assertEqual(len(v['orders']),1)
        self.assertLessEqual(v['spent'],4_000_000)
        self.assertEqual(v['equity'],v['cash']+v['value'])

    def test_expiry_cancels_unfilled_and_preserves_final_nav(self):
        self.start()
        self.queue()
        self.now.return_value+=timedelta(days=2)
        self.series['bars'].append(['2026-12-28',18000,20100,17900,100])
        self.week.refresh()
        s=self.status()
        self.assertEqual(s['spent'],1_800_360)
        self.assertEqual(s['held'],{'100003':100})
        book=self.app.read(weekly.MODE)
        book['pending']=dict(symbol='100003',side='SELL',qty=100,price='18000',reserve=0,flyId=1,after='2026-12-28')
        self.app.save(book)
        self.now.return_value=START+timedelta(days=7)
        self.week.refresh()
        v=self.status()
        self.assertTrue(v['finished'])
        self.assertTrue(v['paused'])
        self.assertIsNone(v['pending'])
        self.assertEqual(v['equity'],s['equity'])
        self.assertEqual(v['held'],s['held'])
        self.now.return_value+=timedelta(days=2)
        self.week.refresh()
        self.assertEqual(self.status(),v)
        with self.assertRaises(market.MarketError):
            self.week.handle(dict(action='resume',id=v['id']))

    def test_pausing_cancels_does_not_move_deadline_or_replace_book(self):
        a=self.start()
        self.queue()
        b=self.week.handle(dict(action='pause',id=a['id']))
        self.assertIsNone(b['pending'])
        self.now.return_value+=timedelta(days=3)
        self.week.refresh()
        self.assertEqual(self.status(),b)
        with self.assertRaises(market.MarketError):
            self.week.handle(dict(action='resume',id=a['id']))
        c=self.week.handle(dict(action='resume',id=b['id']))
        self.assertEqual(a['ends'],c['ends'])

    def test_advance_past_week_during_network_cannot_write(self):
        a=self.start()
        self.research.side_effect=lambda *args:setattr(self.now,'return_value',START+timedelta(days=7))
        self.week.refresh()
        result=self.status()
        self.assertTrue(result['finished'])
        self.assertEqual(result['checks'],0)
        self.assertEqual(a['cash'],result['cash'])

    def test_cold_restart_after_deadline_never_backfills(self):
        self.start()
        self.queue()
        self.now.return_value+=timedelta(days=9)
        self.series['bars'].append(['2026-12-28',18000,20100,17900,100])
        again=weekly.Weekly(self.app)
        again.refresh()
        self.assertTrue(self.status()['finished'])
        self.assertEqual(self.status()['orders'],[])

    def test_missing_one_quote_keeps_other_candidates(self):
        self.start()
        self.short.return_value=([listing(),listing('000101')],{'KR':dict(total=2)})
        self.week.refresh()
        result=self.status()
        self.assertEqual(len(result['rows']),2)
        self.assertIn('종가',result['rows'][1]['reason'])
        self.assertEqual(self.research.call_count,1)

    def test_stale_series_does_not_execute(self):
        self.start()
        self.queue()
        self.series['bars'].append(['2026-12-28',18000,20100,17900,100])
        self.series['cached']=True
        self.now.return_value+=timedelta(days=2)
        self.week.refresh()
        self.assertEqual(self.status()['spent'],0)
        self.assertTrue(self.status()['pending'])

    def test_pause_race_discards_stale_change(self):
        a=self.start()
        def pause(*args):
            self.week.handle(dict(action='pause',id=a['id']))
        self.research.side_effect=pause
        self.week.refresh()
        self.assertTrue(self.status()['paused'])
        self.assertEqual(self.status()['checks'],0)


class PublicResearchTest(unittest.TestCase):
    def test_report_row_by_row_reconciliation(self):
        def row(d,side,qty):
            cells=[side,d,'보통주','1,200',qty,'900','80,000','-','-']
            return '<TR>'+''.join('<TD>'+v+'</TD>' for v in cells)+'</TR>'
        valid=row('2026년 12월 10일','장내매도(-)','-300')
        old=row('2026년 06월 24일','장내매도(-)','-300')
        self.assertEqual(discovery.public_trades(old+valid,START.date()),[['2026-12-10',-300]])
        self.assertEqual(discovery.public_trades(old,START.date()),[])
        for bad in ['-299','-','부족']:
            with self.assertRaises(Unavailable):
                discovery.public_trades(row('2026년 12월 10일','장내매도(-)',bad),START.date())

    def test_no_double_counting_corrected_public_reports(self):
        r1='20261209000448'
        r2='20261209000475'
        with tempfile.TemporaryDirectory() as root:
            c=discovery.sources.Client(root,{})
            c.table=lambda *a:[dict(stock_code='100003',corp_name='기업',rcept_no=x,rcept_dt='20261209',
                report_nm=('[기재정정]' if x==r2 else '')+'임원ㆍ주요주주특정증권등소유상황보고서') for x in [r1,r2]]
            table='<TR><TD>장내매수</TD><TD>2026년12월8일</TD><TD>보통주</TD><TD>0</TD><TD>7</TD><TD>7</TD></TR>'
            with patch.object(discovery,'transaction_section',return_value=(table,[r1,r2])) as read:
                for _ in range(2):
                    a,reason,links=discovery.insider_evidence(c,listing(),START.date(),lambda:True)
                    self.assertEqual(a,'매수')
                    self.assertIn('7주',reason)
                    self.assertEqual(links,[r2])
                read.assert_called_once_with(c,r2,'기업')

    def test_rank_uses_data_no_static_symbol_priority(self):
        c=discovery.sources.Client('.',{})
        def table(name):
            if name=='metadata/corpList':
                return [dict(종목코드=str(100000+i),회사명='기업'+str(i),업종='화학',시장구분='유가') for i in range(10)]
            return [dict(stockCode=str(100000+i),marketCap=1000000-i,per=i+1,pbr=1,current=10,
                         snapshotAt='2026-12-23') for i in range(10)]
        c.table=table
        result=discovery.screen(c,'KR',START.date(),weekly.fresh(START)['flies'])
        self.assertEqual(result['total'],10)
        self.assertEqual(result['rows'][0]['symbol'],'100000')
        self.assertEqual(result['rows'][0]['votes'],8)

    def test_held_pending_do_not_rotate_out(self):
        s=weekly.fresh(START)
        s['round']=5
        s['candidates']=[listing('111111'),listing('222222')]
        s['flies'][0]['positions']['111111']=10
        s['pending']=dict(symbol='222222')
        rows=[listing(str(300000+i)) for i in range(15)]
        def screen(c,region,*args):
            if region=='US':
                raise Unavailable()
            return dict(rows=rows,total=15)
        with patch.object(discovery,'screen',side_effect=screen),patch.object(discovery,'coverage',return_value=(rows,6)):
            selected,_=discovery.shortlist(s,'.',START.date())
        self.assertEqual(len(selected),6)
        self.assertTrue({'111111','222222'}<={x['symbol'] for x in selected})
