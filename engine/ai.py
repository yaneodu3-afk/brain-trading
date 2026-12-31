"""A real AI service for the two things a member may say in words: the reward circuit and the eight seats' settings.

The member brings their own Anthropic key and pays for it. Sent out: the sentence, the drawing it is about, the last few exchanges. Never sent: accounts,
balances, orders, names, other keys. What comes back is a draft that passes the same checks as one drawn by hand.
"""
from pathlib import Path
import json
import os
import re
import subprocess
import threading

from . import rewards, signals, team as T, usage
from .market import MarketError, check

ROOT = Path(__file__).resolve().parents[1]
PYTHON = Path(os.environ.get('BRAIN_AI_PYTHON') or ROOT/'.venv-ai'/'bin'/'python')
MODEL, PRICE = 'claude-opus-5-6', (4., 20.)         # dollars for a million tokens in and out, December 2026
KEY = re.compile(r'sk-ant-[A-Za-z0-9_\-]{20,240}')
WHY = dict(key='키가 맞지 않습니다. 앤트로픽 콘솔에서 만든 키를 다시 붙여 넣으세요.', model='이 키로는 Claude Opus 5.6을 쓸 수 없습니다. 콘솔에서 권한을 확인하세요.',
           busy='AI 서비스가 붐빕니다. 잠시 뒤 다시 하세요.', credit='앤트로픽 계정에 남은 금액이 없습니다. 콘솔에서 충전하세요.', network='AI 서비스에 닿지 못했습니다. 인터넷 연결을 확인하세요.',
           server='AI 서비스에 문제가 있습니다. 잠시 뒤 다시 하세요.', refusal='AI가 이 부탁에는 답하지 않았습니다. 다르게 적어 주세요.', unfinished='AI의 답을 끝까지 받지 못했습니다. 다시 보내 주세요.',
           request='AI 서비스가 요청을 받지 않았습니다. 다시 보내 주세요.')
WAYS = dict(insider=('buy', 'sell', 'cluster'), rsi=('under', 'over'), volume=('under', 'over'), cross=('up', 'down'), line=('under', 'over'), edge=('high', 'low'),
            run=('up', 'down'), move=('up', 'down'), macd=('up', 'down'), block=('up', 'down'), wild=('over', 'under'), trend=('up', 'down'))
NUMBERS = dict(rsi=1, volume=1, cross=2, line=1, edge=1, run=1, move=2, trend=1)


def thing(**properties):
    return dict(type='object', properties=properties, required=list(properties), additionalProperties=False)


def words(*values):
    return dict(type='string', enum=list(values))


CIRCUIT = thing(understood=dict(type='boolean'), reply=dict(type='string'), days=dict(type='integer', enum=list(rewards.DAYS)), rows=dict(type='array', items=thing(
    signals=dict(type='array', items=thing(kind=words(*WAYS), way=words(*dict.fromkeys(w for v in WAYS.values() for w in v)), n1=dict(type='number'), n2=dict(type='number'))),
    output=dict(type='integer', enum=list(rewards.OUT)), reward=words(*rewards.LEVELS), level=dict(type='integer'))))
BRAIN = thing(understood=dict(type='boolean'), reply=dict(type='string'), seats=dict(type='array', items=thing(
    seat=words(*T.KEYS), on=dict(type='boolean'), voice=dict(type='integer'), off=dict(type='array', items=dict(type='integer')))))
FLY = thing(understood=dict(type='boolean'), reply=dict(type='string'), rewards=dict(type='array', items=thing(action=dict(type='string'), level=dict(type='integer'))),
            edges=dict(type='array', items=thing(**{'from': dict(type='string'), 'to': dict(type='string'), 'weight': dict(type='number')})))
MANNER = ('답은 정해진 JSON으로만 한다. reply에는 무엇을 어떻게 바꿨는지 사용자에게 한국어 존댓말로 한두 문장, 쉬운 말로 적는다. 수익을 약속하거나 특정 종목을 권하지 않는다. '
          '부탁이 이 화면에서 할 수 없는 일(주문, 송금, 종목 추천, 잡담)이면 understood를 false로 하고, 지금 설정을 그대로 돌려주고, reply에 여기서 할 수 있는 일을 알려 준다. '
          '사용자의 말이 막연하면 가장 그럴듯한 뜻으로 해석해 그리고, 어떻게 해석했는지 reply에 적는다. 손대라고 하지 않은 부분은 그대로 둔다.')


def ask_circuit():
    return ('너는 초파리 모의 매매 앱의 보상회로를 그린다. 회로는 선 1~10개이고, 선 하나는 입력 신호 → 그 뒤의 수익률 → 보상이다.\n'
            '입력 신호(signals)는 1~3개를 묶을 수 있고 모두 켜져야 한다. kind와 way, 숫자는 다음과 같다. 숫자가 없는 것은 0으로 채운다.\n'
            '- insider: 미국 주식의 내부자 공시. buy 매수, sell 매도, cluster 세 명 이상 매수\n- rsi: under/over, n1=값 1~99\n- volume: 거래량이 평소의 n1배(0.1~20) under/over\n'
            '- block: 오더블록. 강하게 움직이기 직전의 반대 캔들 구간에 값이 되돌아온 날. up 매수 오더블록, down 매도 오더블록\n- cross: n1일선이 n2일선을 up/down 돌파, n1<n2<=252\n- line: 종가가 n1일선(2~252) over/under\n- edge: n1일(5~252) 최고가 돌파 high, 최저가 이탈 low\n'
            '- run: n1일(2~15) 연속 up/down\n- move: n1일(1~60) 동안 n2%(1~90) 이상 up/down\n- macd: up/down 전환\n- wild: 변동성 확대 over, 축소 under\n- trend: n1일(5~120) 추세 up/down\n'
            'output은 신호 다음 거래일에 산 뒤 days거래일 동안의 수익률(%)이다. 양수는 그 이상 벌면, 음수는 그 넘게 잃으면.\n'
            'reward: food 식량(점수를 더함), breed 번식(자손을 늘림), pain 고통(점수를 깎음), death 사망(자손을 못 남김). level은 세기 0~100.\n'
            '같은 신호와 같은 output을 두 번 쓰지 않는다. 뉴스, 실적, 금리는 입력으로 쓸 수 없으니 부탁받으면 가장 가까운 시세 신호로 바꾸고 그렇게 했다고 알린다.\n'+MANNER)


def ask_brain():
    desks = '\n'.join(f"- {k}: {name}, {role}. 입력 번호: "+', '.join(f'{i}={x}' for i, x in enumerate(inputs)) for k, name, role, inputs in T.SEATS)
    return ('너는 초파리 열여섯 마리로 된 매매 팀의 설정을 바꾼다. 자리마다 켜고 끄기(on), 목소리 크기(voice 0~200, 보통 100), 보지 않을 입력의 번호(off)를 정한다.\n'+desks+'\n'
            'judge는 다른 자리들의 의견을 모아 정하는 자리라 voice는 늘 100으로 둔다. 자리마다 입력을 하나 이상 남겨야 하고, judge 말고 적어도 한 자리는 켜 두어야 한다. '
            '코인만 거래하면 filings는 볼 자료가 없다. 모든 자리를 돌려준다.\n'+MANNER)


def ask_fly(role):
    return (f'너는 매매 팀의 초파리 한 마리({role} 자리)의 작은 신경망을 고친다. 신호는 입력(i) → 중간(m) → 매수 의견(vote)으로 흐른다. 선의 세기 weight는 -1~1이고 의견은 양수면 찬성, 음수면 반대다.\n'
            '입력 하나가 의견을 미는 힘은 여덟 갈래의 (입력→중간)×(중간→vote)를 더한 것이다. 어떤 입력을 더 믿게 하려면 그 입력에서 나가는 여덟 선을 같은 배수로 키우고, 덜 믿게 하려면 같은 배수로 줄인다.\n'
            'rewards는 모든 초파리가 함께 쓰는 보상회로다. level은 -3(가장 싫어함)~3(가장 좋아함)이고, 바꾸면 이 초파리가 아니라 다음에 배우는 초파리부터 달라진다. 손실을 싫어하게 해 달라는 부탁은 결과가 마이너스인 줄의 level을 낮춘다. rewards를 바꿨으면 이 점을 reply에 적는다.\n'
            'edges와 rewards에는 바꿀 것만 담는다. 이름은 지금 설정에 있는 것만 그대로 쓴다. 없는 입력(예: 뉴스 기사)을 부탁받으면 이 자리에 무엇이 있는지 알려 준다.\n'+MANNER.replace('지금 설정을 그대로 돌려주고', '바꿀 것을 비우고'))


class Ai:
    def __init__(self, folder, python=PYTHON, base=''):
        self.path, self.python, self.base = Path(folder)/'ai-key.json', Path(python), base
        self.lock = threading.Lock()
        self.key, self.saved, self.spent, self.count, self.talks = '', False, 0., 0, {}
        try:
            key = json.loads(self.path.read_text())['key']
            if KEY.fullmatch(key):
                self.key, self.saved = key, True
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def ready(self):
        return bool(self.key) and self.python.is_file()

    def view(self):
        return dict(connected=bool(self.key), installed=self.python.is_file(), saved=self.saved, model='Claude Opus 5.6', spent=round(self.spent, 4), count=self.count)

    def _call(self, **ask):
        try:
            p = subprocess.run([str(self.python), '-I', '-B', str(ROOT/'engine'/'ai_worker.py')], input=json.dumps(dict(ask, base=self.base)), capture_output=True, text=True, timeout=170,
                               env=dict(PATH='/usr/bin:/bin', LANG='en_US.UTF-8', HOME='/var/empty'))
            out = json.loads(p.stdout.rsplit('\n@@', 1)[1])
        except (OSError, subprocess.SubprocessError, IndexError, ValueError):
            raise MarketError(WHY['server']) from None
        used = out.get('used')
        if used:
            self.spent += (used['input']*PRICE[0]+used['output']*PRICE[1])/1e6
            self.count += 1
        check(out['ok'], WHY.get(out.get('why'), WHY['server']))
        return out

    def handle(self, p):
        action = p.get('action')
        fields = dict(status=(), connect=('key', 'remember'), disconnect=())
        check(action in fields and set(p) == {'action', *fields[action]}, '입력을 확인하세요.')
        if action == 'connect':
            check(self.python.is_file(), 'AI 연결 도구가 아직 설치되지 않았습니다. README의 ‘진짜 AI 연결’을 보세요.')
            key = p['key'].strip() if isinstance(p['key'], str) else ''
            check(KEY.fullmatch(key), '앤트로픽 콘솔에서 만든 키는 sk-ant-로 시작합니다. 다시 붙여 넣으세요.')
            check(type(p['remember']) is bool, '입력을 확인하세요.')
            with self.lock:
                self._call(key=key, do='check')
                self.key, self.saved, self.talks = key, p['remember'], {}
                if p['remember']:
                    fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                    with os.fdopen(fd, 'w') as f:
                        json.dump(dict(key=key), f)
                    os.chmod(self.path, 0o600)
                else:
                    self.path.unlink(missing_ok=True)
        elif action == 'disconnect':
            with self.lock:
                self.key, self.saved, self.talks = '', False, {}
                self.path.unlink(missing_ok=True)
        return self.view()

    def _talk(self, topic, system, schema, text, current):
        with self.lock:
            past = self.talks.get(topic, [])
            messages = [m for q, a in past for m in (dict(role='user', content=q), dict(role='assistant', content=a))]
            messages.append(dict(role='user', content='지금 설정:\n'+json.dumps(current, ensure_ascii=False)+'\n\n부탁:\n'+text))
            usage.record('claude')
            answer = self._call(key=self.key, do='ask', system=system, messages=messages, schema=schema)['answer']
            self.talks[topic] = (past+[(text, str(answer.get('reply', ''))[:600])])[-6:]
            return answer

    def circuit(self, text, rows, days):
        """Words -> rows for the reward circuit. Everything is checked again; a line that does not hold up is left out and said so."""
        now = [dict(signals=[dict(kind=a[0], way=a[1], n1=a[2] if len(a) > 2 else 0, n2=a[3] if len(a) > 3 else 0) for a in r['signal']], output=r['output'], reward=r['channel'], level=r['level']) for r in rows]
        out = self._talk('circuit', ask_circuit(), CIRCUIT, text, dict(days=days, rows=now))
        made, lost = [], 0
        for r in out['rows'][:rewards.MAX]:
            atoms = []
            for s in r['signals'][:signals.MOST]:
                n = [s['n1'], s['n2']][:NUMBERS.get(s['kind'], 0)]
                atoms.append([s['kind'], s['way'], *(float(v) if s['kind'] == 'volume' else int(v) for v in n)])
            row = rewards.path(signals.label(atoms), r['output'], r['reward'], max(0, min(100, int(r['level']))), atoms) if signals.valid(atoms) else None
            if row and not any(x['signal'] == atoms and x['output'] == row['output'] for x in made):
                made.append(row)
            else:
                lost += 1
        check(made, WHY['unfinished'])
        return dict(understood=bool(out['understood']), reply=out['reply'][:600], days=out['days'] if out['days'] in rewards.DAYS else days, rows=made, lost=lost)

    def brain(self, text, config):
        """Words -> settings of the eight seats."""
        now = [dict(seat=k, **config[k]) for k in T.KEYS]
        out = self._talk('brain', ask_brain(), BRAIN, text, now)
        new = {k: dict(c, off=list(c['off'])) for k, c in config.items()}
        for s in out['seats']:
            off = sorted({i for i in s['off'] if 0 <= i < T.WIDTH[s['seat']]})
            new[s['seat']] = dict(on=bool(s['on']), voice=100 if s['seat'] == 'judge' else max(0, min(200, int(s['voice']))), off=off if len(off) < T.WIDTH[s['seat']] else config[s['seat']]['off'])
        check(T.valid(new) and any(c['on'] for k, c in new.items() if k != 'judge'), WHY['unfinished'])
        return dict(understood=bool(out['understood']), reply=out['reply'][:600], config=new)

    def fly(self, text, ident, role, circuit):
        """Words -> changed lines of one fly. The caller checks every name and number again."""
        now = dict(nodes={n['id']: n['label'] for n in circuit['nodes']}, edges=[[e['from'], e['to'], e['weight']] for e in circuit['edges']], rewards=circuit['rewards'])
        out = self._talk('fly '+ident, ask_fly(role), FLY, text, now)
        return dict(understood=bool(out['understood']), reply=out['reply'][:600], rewards={r['action']: r['level'] for r in out['rewards']}, edges=out['edges'])
