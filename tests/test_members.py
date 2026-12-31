"""Members: hashes only, separate books, and no door without a session. Offline."""
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app as web
from engine import league, members, service, toss, usage
from engine.members import MemberError, Members

GOOD, OTHER = 'honey-wing-42', 'amber-seal-77'


class Base(unittest.TestCase):
    old = False

    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)
        for p in (patch('engine.demo.create', return_value=league.new_league(toss.trading_day())),
                  patch.object(toss.Toss, '_send', side_effect=AssertionError('broker contact')),
                  patch.object(members, 'COST', (4, 8, 1)), patch.object(usage, '_current', None)):
            p.start()
            self.addCleanup(p.stop)
        if self.old:
            before = service.Service(self.root, keys=None)
            before.account.handle(dict(action='open', name='예전 통장', amount=3_000_000))
            before.db.close()
        self.t = time.time()
        self.people = self.load()
        self.addCleanup(lambda: self.people.close())

    def load(self):
        return Members(self.root, lambda folder, old: service.Service(folder, keys=None), lambda: self.t)

    def say(self, wanted, call, *args):
        with self.assertRaisesRegex(MemberError, wanted):
            call(*args)


class Passwords(Base):
    def test_only_hashes_are_written(self):
        token, code = self.people.join('광현', GOOD)
        self.assertRegex(code, r'^([2-9A-HJ-NP-Z]{4}-){4}[2-9A-HJ-NP-Z]{4}$')
        for f in self.root.rglob('*'):
            if f.is_file():
                raw = f.read_bytes()
                for secret in (GOOD, token, code, code.replace('-', '')):
                    self.assertNotIn(secret.encode(), raw, f.name)
        self.assertEqual((self.root/'members.sqlite3').stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.people.who(token)['name'], '광현')

    def test_names_and_weak_passwords(self):
        for bad in ('', 'a', 'x'*17, 'a b', '<b>x', '../etc', 'a\n', None, 5, 'ㄱㄱ'):
            self.say('아이디', self.people.join, bad, GOOD)
        for bad in ('1234567', '12345678', 'aaaaaaaaa', 'password1', 'x'*129, None):
            self.say('비밀번호', self.people.join, 'fly', bad)
        self.say('짐작', self.people.join, 'fruitfly', 'Fruitfly123')
        self.people.join('Fly', GOOD)
        self.say('이미', self.people.join, 'fLY', GOOD)
        self.people.login('fly', GOOD)
        self.people.join('가나', GOOD)
        self.people.login('\u1100\u1161\u1102\u1161', GOOD)   # the same two syllables, typed as separate letters

    def test_wrong_answers_look_the_same_and_slow_down(self):
        self.people.join('fly', GOOD)
        for name in ('fly', 'nobody'):
            for _ in range(members.TRIES):
                self.say('^아이디나 비밀번호가 맞지 않습니다.$', self.people.login, name, OTHER)
            self.say('60초|61초', self.people.login, name, GOOD)
        self.t += 62
        self.say('맞지 않습니다', self.people.login, 'fly', OTHER)
        self.say('1[12]\\d초', self.people.login, 'fly', GOOD)
        self.t += 125
        self.people.login('fly', GOOD)
        self.assertNotIn('fly', self.people.misses)

    def test_sessions_end(self):
        token, _ = self.people.join('fly', GOOD)
        self.t += members.IDLE-10
        self.assertTrue(self.people.who(token))       # use extends it
        self.t += members.IDLE-10
        self.assertTrue(self.people.who(token))
        self.t += members.IDLE+1
        self.assertIsNone(self.people.who(token))
        a, b = self.people.login('fly', GOOD), self.people.login('fly', GOOD)
        self.people.leave(a)
        self.assertIsNone(self.people.who(a))
        self.assertTrue(self.people.who(b))
        for bad in (None, '', 'x', "' OR 1=1 --"+'x'*20, 'x'*5000, '가'*30):
            self.assertIsNone(self.people.who(bad))

    def test_change_and_recover(self):
        first, code = self.people.join('fly', GOOD)
        me = self.people.who(first)
        self.say('지금 비밀번호', self.people.change, me, OTHER, 'third-wing-9')
        fresh = self.people.change(me, GOOD, OTHER)
        self.assertIsNone(self.people.who(first))
        self.say('맞지', self.people.login, 'fly', GOOD)
        self.say('복구 코드', self.people.recover, 'fly', 'AAAA-AAAA-AAAA-AAAA-AAAA', GOOD)
        back, code2 = self.people.recover('FLY', ' '+code.lower().replace('-', ' '), GOOD)
        self.assertIsNone(self.people.who(fresh))
        self.assertTrue(self.people.who(back))
        self.assertNotEqual(code, code2)
        self.say('복구 코드', self.people.recover, 'fly', code, OTHER)
        code3 = self.people.recode(self.people.who(back), GOOD)
        self.say('복구 코드', self.people.recover, 'fly', code2, OTHER)
        self.people.recover('fly', code3, OTHER)
        self.people.login('fly', OTHER)


    def test_old_hashes_still_open_after_the_cost_changes(self):
        self.people.join('fly', GOOD)
        with patch.object(members, 'COST', (5, 8, 2)):
            self.people.login('fly', GOOD)
            self.assertTrue(members.matches(OTHER, members.seal(OTHER)))
        self.assertIsNone(members.scramble.__defaults__)


class Books(Base):
    def test_everyone_has_a_separate_folder(self):
        a = self.people.who(self.people.join('a1', GOOD)[0])
        b = self.people.who(self.people.join('b1', GOOD)[0])
        one, two = self.people.service(a), self.people.service(b)
        self.assertIsNot(one, two)
        self.assertIs(one, self.people.service(a))
        one.account.handle(dict(action='open', name='첫 통장', amount=5_000_000))
        self.assertFalse(two.account.handle(dict(action='status'))['open'])
        self.assertEqual(one.summary()['account']['put'], 5_000_000)
        self.assertIsNone(two.summary()['account'])
        self.assertEqual(one.research_cache.resolve(), two.research_cache.resolve())
        self.assertNotEqual(one.personal.path, two.personal.path)
        self.assertNotIn('accountHash', json.dumps(one.export()))
        self.assertEqual(one.export()['books']['account_paper']['name'], '첫 통장')
        self.assertFalse((self.root/'engine.sqlite3').exists())
        # After a restart the same person finds the same book.
        self.people.close()
        self.people = self.load()
        self.people.resume()
        self.assertEqual(len(self.people.running), 2)
        self.assertEqual(self.people.service(a).summary()['account']['name'], '첫 통장')

    def test_leaving_erases_one_person_only(self):
        a = self.people.who(self.people.join('a1', GOOD)[0])
        token = self.people.join('b1', GOOD)[0]
        b = self.people.who(token)
        self.people.service(a), self.people.service(b).account.handle(dict(action='open', name='둘째', amount=20_000))
        (self.root/'public'/'prices.json').write_text('shared')
        self.assertEqual(len(list((self.root/'members').iterdir())), 2)
        self.say('탈퇴를', self.people.remove, b, GOOD, '')
        self.say('지금 비밀번호', self.people.remove, b, OTHER, members.LEAVE)
        self.people.remove(b, GOOD, members.LEAVE)
        self.assertIsNone(self.people.who(token))
        self.assertEqual(len(list((self.root/'members').iterdir())), 1)
        self.assertEqual((self.root/'public'/'prices.json').read_text(), 'shared')
        self.assertTrue(self.people.service(a).summary())
        self.say('맞지', self.people.login, 'b1', GOOD)
        self.say('찾지 못', self.people.service, b)
        self.assertEqual(self.people.db.execute('SELECT COUNT(*) FROM gone').fetchone()[0], 0)

    def test_an_interrupted_erase_finishes_later_and_unknown_folders_stay(self):
        folder = self.root/'members'/('a'*32)
        stranger = self.root/'members'/('b'*32)
        folder.mkdir(parents=True), stranger.mkdir()
        with self.people.db:
            self.people.db.execute('INSERT INTO gone VALUES (?)', ('a'*32,))
            self.people.db.execute('INSERT INTO gone VALUES (?)', ('../public',))
        self.people.close()
        self.people = self.load()
        self.assertFalse(folder.exists())
        self.assertTrue(stranger.exists())

    def test_loops_stop_after_close(self):
        token, _ = self.people.join('a1', GOOD)
        app = self.people.service(self.people.who(token))
        jobs = [threading.Thread(target=x.pump, daemon=True) for x in (app.paper, app.week, app.account, app.personal)]
        jobs.append(threading.Thread(target=app.research_pump, daemon=True))
        [j.start() for j in jobs]
        app.close()
        [j.join(5) for j in jobs]
        self.assertFalse([j for j in jobs if j.is_alive()])

    def test_the_key_file_belongs_to_the_first_records_only(self):
        keys = self.root/'keys'
        keys.write_text('DART_API_KEY=mine\nTOSS_CLIENT_ID=id\nTOSS_CLIENT_SECRET=secret\n')
        keys.chmod(0o600)
        with patch.dict(os.environ, {'FMP_API_KEY': 'env', 'TOSS_CLIENT_ID': 'env'}):
            mine, guest = service.Service(self.root/'x', keys=keys), service.Service(self.root/'y', keys=None)
        self.assertTrue(mine.broker.configured)
        self.assertEqual(mine.providers()['DART_API_KEY'], 'mine')
        self.assertFalse(guest.broker.configured)
        with patch.dict(os.environ, {'FMP_API_KEY': 'env'}):
            self.assertFalse(any(guest.providers().values()))
            self.assertFalse(guest.paper.providers())
        with self.assertRaisesRegex(ValueError, '키가 없습니다'):
            guest.reload_keys(guest.read('toss'))
        self.assertTrue(mine.update('toss', 'usage', {}))
        with self.assertRaisesRegex(ValueError, '처음 가입한'):
            guest.update('toss', 'usage', {})
        mine.close(), guest.close()


    def test_two_market_checks_at_a_time(self):
        apps = [self.people.service(self.people.who(self.people.join(f'p{i}', GOOD)[0])) for i in range(5)]
        for a in apps:
            a.account.handle(dict(action='open', name='통장', amount=1_000_000))
        now, most, gate = [], [], threading.Lock()

        def slow(book):
            with gate:
                now.append(1)
                most.append(len(now))
            time.sleep(.05)
            with gate:
                now.pop()
            raise RuntimeError('offline')
        with patch('builtins.print'), patch('engine.weekly.Weekly.evaluate', side_effect=slow):
            jobs = [threading.Thread(target=a.account.refresh) for a in apps]
            [j.start() for j in jobs]
            [j.join(10) for j in jobs]
        self.assertEqual((len(most), max(most)), (5, 2))


class Inherit(Base):
    old = True

    def test_first_member_takes_over_what_was_here(self):
        self.assertTrue(self.people.inherits())
        a = self.people.who(self.people.join('a1', GOOD)[0])
        b = self.people.who(self.people.join('b1', GOOD)[0])
        self.assertEqual((a['old'], b['old']), (True, False))
        self.assertEqual(self.people.service(a).summary()['account']['name'], '예전 통장')
        self.assertIsNone(self.people.service(b).summary()['account'])
        self.say('지우지 않습니다', self.people.remove, a, GOOD, members.LEAVE)
        self.people.remove(b, GOOD, members.LEAVE)
        self.assertEqual(self.people.service(a).summary()['account']['name'], '예전 통장')
        c = self.people.who(self.people.join('c1', GOOD)[0])
        self.assertFalse(c['old'])

    def test_records_run_before_anyone_joins(self):
        self.people.resume()
        self.assertEqual(list(self.people.running), [''])


class Door(Base):
    def setUp(self):
        super().setUp()
        self.server = web.ThreadingHTTPServer(('127.0.0.1', 0), web.Handler)
        self.server.host = f'127.0.0.1:{self.server.server_port}'
        self.server.token, self.server.members = 'check', self.people
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def ask(self, path, body=None, cookie='', **headers):
        c = HTTPConnection('127.0.0.1', self.server.server_port, timeout=20)
        if cookie:
            headers['Cookie'] = 'other=1; '+web.COOKIE+'='+cookie
        if body is None:
            c.request('GET', path, headers=headers)
        else:
            headers = {'Origin': 'http://'+self.server.host, 'Content-Type': 'application/json', 'X-Engine-Token': 'check', **headers}
            c.request('POST', path, json.dumps(body), headers)
        r = c.getresponse()
        data = r.read()
        c.close()
        kind = r.getheader('Content-Type') or ''
        return r, json.loads(data) if 'json' in kind else data

    def enter(self, name):
        r, d = self.ask('/api/member', dict(action='join', name=name, password=GOOD))
        self.assertEqual(r.status, 200, d)
        line = r.getheader('Set-Cookie')
        for word in ('HttpOnly', 'SameSite=Strict', 'Path=/'):
            self.assertIn(word, line)
        token = re.match(web.COOKIE+'=([^;]+)', line)[1]
        self.assertNotIn(token, json.dumps(d))
        return token

    def test_nothing_personal_without_a_session(self):
        token = self.enter('a1')
        for bad in ('', 'x'*43, token[:-1]):
            for path in ('/api/state?mode=toss', '/api/state?mode=demo', '/papers/wiring.pdf', '/api/member/data'):
                r, d = self.ask(path, cookie=bad)
                self.assertEqual((r.status, d['login']), (401, True), path)
            for path in ('/api/action', '/api/connection', '/api/invest', '/api/market', '/api/week', '/api/account', '/api/observe', '/api/brain', '/api/arena', '/api/sec', '/api/cash'):
                r, d = self.ask(path, dict(action='status', mode='toss'), bad)
                self.assertEqual((r.status, d['login']), (401, True), path)
            for action in ('change', 'recode', 'remove'):
                extra = dict(change=dict(old=GOOD, password=OTHER), recode=dict(password=GOOD), remove=dict(password=GOOD, confirm=members.LEAVE))[action]
                self.assertEqual(self.ask('/api/member', dict(extra, action=action), bad)[0].status, 400)
        self.assertEqual(self.ask('/api/account', dict(action='status'), token)[0].status, 200)

    def test_another_site_cannot_ask(self):
        for headers in (dict(Origin='http://127.0.0.1:3000'), {'X-Engine-Token': 'x'}, dict(Host='evil.example')):
            self.assertEqual(self.ask('/api/member', dict(action='status'), **headers)[0].status, 403)
        self.assertEqual(self.ask('/api/member', dict(action='status', extra=1))[0].status, 400)
        self.assertEqual(self.ask('/api/member', dict(action=['join']))[0].status, 400)

    def test_pages_lead_to_the_door(self):
        for path in ('/', '/week', '/me', '/account', '/connect'):
            r, _ = self.ask(path, **{'Sec-Fetch-Mode': 'navigate'})
            self.assertEqual((r.status, r.getheader('Location')), (303, '/join' if path == '/' else '/join?next='+path))
        # The Mac launcher compares this file byte for byte before it opens the browser.
        r, data = self.ask('/week')
        self.assertEqual((r.status, data), (200, (web.ROOT/'web'/'week.html').read_bytes()))
        self.assertEqual(self.ask('/join', **{'Sec-Fetch-Mode': 'navigate'})[0].status, 200)
        token = self.enter('a1')
        self.assertEqual(self.ask('/week', cookie=token, **{'Sec-Fetch-Mode': 'navigate'})[0].status, 200)

    def test_localhost_moves_to_the_right_name(self):
        port = self.server.host.split(':')[1]
        r, _ = self.ask('/cash?x=1', Host='localhost:'+port)
        self.assertEqual((r.status, r.getheader('Location')), (307, 'http://'+self.server.host+'/cash?x=1'))
        for host, path in (('evil.example', '/cash'), ('localhost:1', '/cash'), ('localhost.evil.example:'+port, '/cash')):
            self.assertEqual(self.ask(path, Host=host)[0].status, 403)
        # Whatever the path looks like, it stays on this Mac.
        self.assertTrue(self.ask('//evil.example/x', Host='localhost:'+port)[0].getheader('Location').startswith('http://'+self.server.host+'/'))
        self.assertEqual(self.ask('/api/cash', dict(action='status'), Host='localhost:'+port)[0].status, 403)

    def test_two_people_never_see_each_other(self):
        a, b = self.enter('a1'), self.enter('b1')
        _, mine = self.ask('/api/account', dict(action='open', name='에이', amount=7_000_000), a)
        self.assertEqual(self.ask('/api/account', dict(action='status'), b)[1]['open'], False)
        self.assertEqual(self.ask('/api/account', dict(action='pause', id=mine['id']), b)[0].status, 400)
        r, data = self.ask('/api/member/data', cookie=a)
        self.assertIn('attachment', r.getheader('Content-Disposition'))
        self.assertEqual((data['member']['name'], data['books']['account_paper']['name']), ('a1', '에이'))
        self.assertNotIn('account_paper', self.ask('/api/member/data', cookie=b)[1]['books'])
        r, d = self.ask('/api/member', dict(action='logout'), a)
        self.assertIn('Max-Age=0', r.getheader('Set-Cookie'))
        self.assertIsNone(d['member'])
        self.assertEqual(self.ask('/api/account', dict(action='status'), a)[0].status, 401)
        self.assertEqual(self.ask('/api/account', dict(action='status'), b)[0].status, 200)


class Start(unittest.TestCase):
    def test_the_real_program_starts_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            p = subprocess.Popen([sys.executable, '-u', str(web.ROOT/'app.py'), '--port', '0', '--state-dir', folder],
                                 stdout=subprocess.PIPE, text=True, env={k: v for k, v in os.environ.items() if not k.startswith('TOSS_')})
            try:
                port = int(p.stdout.readline().strip().rsplit(':', 1)[1])
                c = HTTPConnection('127.0.0.1', port, timeout=20)
                c.request('GET', '/api/state?mode=toss')
                self.assertEqual(c.getresponse().status, 401)
                c.close()
            finally:
                p.terminate()
                p.wait(10)
                p.stdout.close()


if __name__ == '__main__':
    unittest.main()
