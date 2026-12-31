"""The Claude connection against a pretend server on this Mac. No real key, nothing leaves the computer."""
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import json
import os
import stat
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine import ai, rewards, signals, team
from engine.market import MarketError

KEY = 'sk-ant-test-'+'a'*40


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, body, status=200):
        raw = json.dumps(body).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        self.server.seen.append((self.path, dict(self.headers), None))
        if KEY not in (self.headers.get('x-api-key'), self.headers.get('Authorization', '').removeprefix('Bearer ')):
            return self.send(dict(type='error', error=dict(type='authentication_error', message='invalid x-api-key')), 401)
        self.send(dict(type='model', id=ai.MODEL, display_name='Claude Opus 5.6', created_at='2026-12-01T00:00:00Z'))

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        self.server.seen.append((self.path, dict(self.headers), body))
        status, answer, stop = self.server.answer
        if status != 200:
            return self.send(dict(type='error', error=dict(type='error', message=answer)), status)
        self.send(dict(id='msg_1', type='message', role='assistant', model=ai.MODEL, stop_reason=stop, stop_sequence=None, content=[dict(type='text', text=json.dumps(answer, ensure_ascii=False))],
                       usage=dict(input_tokens=1000, output_tokens=500)))


@unittest.skipUnless(ai.PYTHON.is_file(), '.venv-ai is not installed')
class Claude(unittest.TestCase):
    def setUp(self):
        self.server = HTTPServer(('127.0.0.1', 0), Fake)
        self.server.seen, self.server.answer = [], (200, {}, 'end_turn')
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.ai = ai.Ai(self.folder, base=f'http://127.0.0.1:{self.server.server_port}')

    def connect(self, remember=False):
        return self.ai.handle(dict(action='connect', key=KEY, remember=remember))

    def test_key(self):
        for bad in ('', 'hello', 'sk-ant-short', KEY+'\n; rm', 5):
            with self.assertRaises(MarketError):
                self.ai.handle(dict(action='connect', key=bad, remember=False))
        with self.assertRaisesRegex(MarketError, '키가 맞지'):
            self.ai.handle(dict(action='connect', key=KEY+'x', remember=True))
        self.assertFalse(self.ai.ready() or os.listdir(self.folder))
        self.assertTrue(self.connect()['connected'])
        self.assertEqual(os.listdir(self.folder), [])
        self.assertTrue(self.connect(True)['saved'])
        path = Path(self.folder)/'ai-key.json'
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertTrue(ai.Ai(self.folder).ready())
        self.assertNotIn(KEY, json.dumps(self.ai.view()))
        self.assertFalse(self.ai.handle(dict(action='disconnect'))['connected'] or path.exists())

    def test_circuit(self):
        self.connect()
        rows = rewards.blank()['rows']
        self.server.answer = (200, dict(understood=True, reply='공포에 사도록 그렸어요.', days=10, rows=[
            dict(signals=[dict(kind='rsi', way='under', n1=25, n2=0), dict(kind='volume', way='over', n1=2.5, n2=0)], output=10, reward='breed', level=90),
            dict(signals=[dict(kind='rsi', way='up', n1=25, n2=0)], output=10, reward='food', level=50),
            dict(signals=[dict(kind='edge', way='low', n1=60, n2=0)], output=-20, reward='death', level=150)]), 'end_turn')
        out = self.ai.circuit('남들이 겁먹을 때 사게 해줘', rows, 20)
        self.assertEqual([(signals.label(r['signal']), r['output'], r['channel'], r['level']) for r in out['rows']], [('RSI 25 이하 + 거래량 평소의 2.5배 이상', 10, 'breed', 90), ('60일 최저가 이탈', -20, 'death', 100)])
        self.assertEqual((out['days'], out['lost']), (10, 1))
        rewards.validate(out['rows'], out['days'])
        path, headers, body = self.server.seen[-1]
        self.assertEqual((body['model'], body['fallbacks'], body['output_config']['effort']), (ai.MODEL, 'default', 'medium'))
        self.assertEqual(body['output_config']['format']['type'], 'json_schema')
        self.assertIn('server-side-fallback-2026-07-01', headers.get('anthropic-beta', ''))
        self.assertFalse({'temperature', 'tool_choice'} & set(body))
        self.assertNotIn(KEY, json.dumps(body))
        self.assertAlmostEqual(self.ai.view()['spent'], .014)
        self.ai.circuit('조금 더 세게', rows, 20)
        said = [m['role'] for m in self.server.seen[-1][2]['messages']]
        self.assertEqual(said, ['user', 'assistant', 'user'])

    def test_brain(self):
        self.connect()
        self.server.answer = (200, dict(understood=True, reply='뉴스 위험을 껐어요.', seats=[dict(seat='risk', on=False, voice=100, off=[]), dict(seat='chart', on=True, voice=500, off=[1, 99]), dict(seat='judge', on=True, voice=5, off=[])]), 'end_turn')
        out = self.ai.brain('뉴스는 쉬고 차트를 최대로', team.settings())['config']
        self.assertEqual((out['risk']['on'], out['chart'], out['judge']['voice'], out['pick']), (False, dict(on=True, voice=200, off=[1]), 100, dict(on=True, voice=100, off=[])))
        self.assertTrue(team.valid(out))
        self.server.answer = (200, dict(understood=True, reply='', seats=[dict(seat=k, on=k == 'judge', voice=100, off=[]) for k in team.KEYS]), 'end_turn')
        with self.assertRaises(MarketError):
            self.ai.brain('다 꺼', team.settings())

    def test_every_failure_says_what_to_do(self):
        self.connect()
        for answer, words in (((401, 'x', ''), '키가 맞지'), ((400, 'Your credit balance is too low', ''), '충전'), ((400, 'bad', ''), '받지 않았습니다'), ((403, 'x', ''), '권한'), ((200, {}, 'refusal'), '다르게'),
                              ((200, {}, 'max_tokens'), '끝까지'), ((200, {}, 'schema_enforcement_failed'), '끝까지')):
            self.server.answer = answer
            with self.assertRaisesRegex(MarketError, words):
                self.ai.circuit('x', rewards.blank()['rows'], 20)
        self.ai.base = 'http://127.0.0.1:9'
        with self.assertRaisesRegex(MarketError, '인터넷'):
            self.ai.circuit('x', rewards.blank()['rows'], 20)


if __name__ == '__main__':
    unittest.main()
