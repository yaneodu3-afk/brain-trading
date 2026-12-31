#!/usr/bin/env python3
"""Local web application for the people who share one Mac. Only explicit, same-origin POST requests can change state."""
import argparse
import fcntl
import json
import os
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer as BaseServer
from urllib.parse import urlsplit,parse_qs

from engine.service import Service, ROOT
from engine import toss
from engine.connection import ConnectionIssue
from engine.members import IDLE, MemberError, Members
from engine.partner import FundingError, configured_gateway
from engine.market import MarketError
from engine.notes import NoteError
from engine.rules import FIELDS, STEPS, SOURCES
from engine.news import PHOTO_HOSTS

ASSETS={'/join':('join.html','text/html'),'/join.js':('join.js','text/javascript'),'/me':('me.html','text/html'),
        '/synapse':('synapse.html','text/html'),'/synapse.js':('synapse.js','text/javascript'),'/synapse.css':('synapse.css','text/css'),
        '/me.js':('me.js','text/javascript'),'/seal.js':('seal.js','text/javascript'),'/member.css':('member.css','text/css'),'/session.js':('session.js','text/javascript'),
        '/address.js':('address.js','text/javascript'),'/address.css':('address.css','text/css'),
        '/observe':('observe.html','text/html'),'/observe.css':('observe.css','text/css'),
        '/observe.js':('observe.js','text/javascript'),'/circuit.js':('circuit.js','text/javascript'),'/office.js':('office.js','text/javascript'),'/crew.js':('crew.js','text/javascript'),'/crew.css':('crew.css','text/css'),'/school.js':('school.js','text/javascript'),
        '/week':('week.html','text/html'),'/week.css':('week.css','text/css'),'/week.js':('week.js','text/javascript'),
        '/arena':('arena.html','text/html'),'/arena.css':('arena.css','text/css'),'/arena.js':('arena.js','text/javascript'),
        '/cash':('cash.html','text/html'),'/cash.css':('cash.css','text/css'),'/cash.js':('cash.js','text/javascript'),
        '/account':('account.html','text/html'),'/account.css':('account.css','text/css'),'/account.js':('account.js','text/javascript'),
        '/market':('market.html','text/html'),'/market.css':('market.css','text/css'),
        '/market.js':('market.js','text/javascript'),
        '/invest':('invest.html','text/html'),'/invest.css':('invest.css','text/css'),
        '/invest.js':('invest.js','text/javascript'),
        '/connect':('connect.html','text/html'),'/connect.js':('connect.js','text/javascript'),
        '/connect.css':('connect.css','text/css'),'/':('index.html','text/html'),'/app.js':('app.js','text/javascript'),
        '/style.css':('style.css','text/css'),'/art.js':('art.js','text/javascript'),
        '/extras.js':('extras.js','text/javascript'),'/studies.js':('studies.js','text/javascript'),
        '/studio.css':('studio.css','text/css'),'/studio.js':('studio.js','text/javascript'),
        '/neural.js':('neural.js','text/javascript'),
        '/mybrain.js':('mybrain.js','text/javascript'),'/mybrain.css':('mybrain.css','text/css'),'/male-cns.png':('male-cns.png','image/png'),
        '/fly.svg':('fly.svg','image/svg+xml'),'/cash-office.js':('cash-office.js','text/javascript'),
        **{'/office/'+name:('office/'+name,'text/css' if name.endswith('.css') else 'text/javascript') for name in
           ('src/office.css','src/office.js','src/scene.js','src/circuit.js','src/review.js','src/brain.js','vendor/three.module.js','vendor/three.core.js',
            'vendor/GLTFLoader.js','vendor/BufferGeometryUtils.js','vendor/SkeletonUtils.js')},
        **{'/office/'+name:('office/'+name,{'jpg':'image/jpeg','png':'image/png','gltf':'model/gltf+json','bin':'application/octet-stream'}[name.rpartition('.')[2]]) for name in
           ('brain/neurons.bin','brain/surface.bin','brain/branches.bin',*(f'people/p{i}{end}' for i in range(6) for end in ('.gltf','.bin','-body.jpg','-head.jpg','-hair.png') if (i,end)!=(4,'-hair.png')))}}


COOKIE='brain_member'


class ThreadingHTTPServer(BaseServer):
    request_queue_size=32
    members=None   # main() always sets this. Without it the one book in `engine` is open, as in the offline page tests.


class Handler(BaseHTTPRequestHandler):
    cookie=None

    def log_message(self,*args):
        pass

    def enter(self):
        """Find whose book this request may use. Nobody's, unless a valid session says so."""
        self.member=self.token=self.engine=self.cookie=None
        if self.server.members is None:
            self.engine=self.server.engine
            return True
        for part in self.headers.get('Cookie','').split(';'):
            key,_,value=part.strip().partition('=')
            if key==COOKIE:
                self.token=value
        self.member=self.server.members.who(self.token)
        return bool(self.member)

    def open_book(self):
        """Answers for itself and returns False when the book cannot be opened."""
        try:
            if self.member:
                self.engine=self.server.members.service(self.member)
            return True
        except Exception as exc:
            print('회원 장부 열기 오류',type(exc).__name__,flush=True)
            self.json({'error':'기록을 열지 못했습니다. 기존 파일은 그대로 있습니다. 앱을 다시 열어 보세요.'},503)
            return False

    def refuse(self):
        return self.json({'error':'로그인이 필요합니다.','login':True},401)

    def send_bytes(self,data,kind,status=200,name=''):
        self.send_response(status)
        if self.cookie is not None:
            age=IDLE*12 if self.cookie else 0
            self.send_header('Set-Cookie',f'{COOKIE}={self.cookie}; Path=/; Max-Age={age}; HttpOnly; SameSite=Strict')
        if name:
            self.send_header('Content-Disposition','attachment; filename="'+name+'"')
        self.send_header('Content-Type', kind+'; charset=utf-8')
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','private, max-age=86400' if kind in ('image/png','image/jpeg','model/gltf+json','application/octet-stream') else 'no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        photo=' '.join('https://'+host for host in PHOTO_HOSTS)
        policy=(f"default-src 'self'; img-src 'self' {photo}; object-src 'none'; style-src 'self' 'unsafe-inline'; "
                "frame-src https://www.tradingview-widget.com; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        if urlsplit(self.path).path in ('/connect','/api/connection','/invest','/api/invest','/market','/api/market','/week','/api/week','/account','/api/account','/observe','/api/observe','/arena','/api/arena','/api/team','/api/ai','/api/sec','/cash','/api/cash',
                                       '/synapse','/join','/me','/api/member','/api/member/data'):
            policy=("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
                    "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            self.send_header('Cross-Origin-Opener-Policy','same-origin')
            self.send_header('Cross-Origin-Resource-Policy','same-origin')
        self.send_header('Content-Security-Policy',policy)
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError,ConnectionResetError):
            pass

    def json(self,value,status=200):
        self.send_bytes(json.dumps(value,ensure_ascii=False,allow_nan=False).encode(),'application/json',status)

    def allowed(self):
        return self.headers.get('Host')==self.server.host

    def do_GET(self):
        # The same Mac under its other name. Only this exact name moves on; any other host is still refused.
        if self.headers.get('Host')=='localhost:'+self.server.host.rpartition(':')[2] and self.path.startswith('/') and not self.path.startswith('//'):
            self.send_response(307)
            self.send_header('Location','http://'+self.server.host+self.path.split('\r')[0].split('\n')[0])
            self.send_header('Cache-Control','no-store')
            self.send_header('Content-Length','0')
            return self.end_headers()
        if not self.allowed():
            return self.json({'error':'로컬 주소를 확인하세요.'},403)
        url=urlsplit(self.path)
        known=self.enter()
        if url.path in ASSETS:
            name,kind=ASSETS[url.path]
            # The files hold no personal data. A person opening a page is sent to sign in first; the launcher's check is not.
            if not known and kind=='text/html' and url.path!='/join' and self.headers.get('Sec-Fetch-Mode')=='navigate':
                self.send_response(303)
                self.send_header('Location','/join' if url.path=='/' else '/join?next='+url.path)
                self.send_header('Cache-Control','no-store')
                self.send_header('Content-Length','0')
                return self.end_headers()
            return self.send_bytes((ROOT/'web'/name).read_bytes(),kind)
        if url.path in ('/papers/wiring.pdf','/papers/network.pdf','/api/state','/api/member/data'):
            if not known:
                return self.refuse()
            if not self.open_book():
                return
        if url.path=='/api/member/data' and self.member:
            data=dict(service='Brain trading',member=dict(name=self.member['name'],created=self.member['created']),**self.engine.export())
            return self.send_bytes(json.dumps(data,ensure_ascii=False,allow_nan=False,indent=1).encode(),'application/json',name='brain-trading-my-data.json')
        if url.path in ('/papers/wiring.pdf','/papers/network.pdf'):
            path=self.engine.observation.papers.path(url.path.split('/')[-1][:-4])
            if not path.is_file() or path.is_symlink():
                return self.json({'error':'저장된 논문이 없습니다.'},404)
            import shutil
            with path.open('rb') as handle:
                self.send_response(200)
                self.send_header('Content-Type','application/pdf')
                self.send_header('Content-Disposition','attachment; filename="'+path.name+'"')
                self.send_header('Content-Length',str(os.fstat(handle.fileno()).st_size))
                self.send_header('Cross-Origin-Resource-Policy','same-origin')
                self.send_header('X-Content-Type-Options','nosniff')
                self.end_headers()
                try:
                    shutil.copyfileobj(handle,self.wfile)
                except (BrokenPipeError,ConnectionResetError):
                    pass
            return
        if url.path in ('/docs/overview.svg','/docs/features.html'):
            return self.send_bytes((ROOT/url.path[1:]).read_bytes(),'image/svg+xml' if url.path.endswith('svg') else 'text/html')
        if url.path=='/api/config':
            return self.json(dict(token=self.server.token,fields=FIELDS,steps=STEPS,sources=SOURCES))
        if url.path=='/api/state':
            mode=parse_qs(url.query).get('mode',['demo'])[0]
            if mode in ('demo','toss'):
                return self.json(self.engine.view(mode))
        self.json({'error':'해당 경로가 없습니다.'},404)

    def connection_action(self):
        # Same loopback Host, Origin and per-process anti-CSRF checks as order requests.
        if self.client_address[0]!='127.0.0.1' or not self.server.host.startswith('127.0.0.1:'):
            return self.json({'error':'이 Mac의 전용 화면에서 연결하세요.'},403)
        try:
            length=int(self.headers.get('Content-Length','0'))
            if not 0<length<=({'/api/observe':48_000,'/api/brain':24_000_000,'/api/arena':17_000_000}.get(self.path,8192)):
                return self.json({'error':'입력 길이를 확인하세요.'},400)
            data=json.loads(self.rfile.read(length))
            if not isinstance(data,dict):
                return self.json({'error':'입력 형식을 확인하세요.'},400)
            if self.path=='/api/member':
                return self.member_action(data)
            if self.path=='/api/observe':
                try:
                    return self.json(self.engine.observation.handle(data))
                except Exception:
                    return self.json({'error':'관찰 자료를 확인할 수 없습니다. 후보와 요청을 다시 확인해 주세요.'},400)
            if self.path=='/api/brain':
                try:
                    return self.json(self.engine.personal.handle(data))
                except NoteError as exc:
                    return self.json({'error':str(exc)},400)
                except Exception:
                    return self.json({'error':'기록을 처리하지 못했습니다. 파일을 나누거나 글을 직접 붙여 넣어 주세요.'},400)
            if self.path=='/api/cash':
                try:
                    return self.json(self.engine.cash.handle(data))
                except MarketError as exc:
                    return self.json({'error':str(exc)},400)
                except Exception as exc:
                    print('실전 요청 오류',type(exc).__name__,flush=True)
                    return self.json({'error':'거래소의 답을 확인하지 못했습니다. 다시 누르기 전에 아래 주문 기록을 먼저 확인하세요.'},503)
            if self.path=='/api/sec':
                try:
                    return self.json(self.engine.sec_contact(data))
                except ValueError as exc:
                    return self.json({'error':str(exc)},400)
            if self.path in ('/api/market','/api/week','/api/account','/api/arena','/api/team','/api/ai'):
                try:
                    engine=self.engine
                    controller={'/api/week':engine.week,'/api/account':engine.account,'/api/arena':engine.arena,'/api/team':engine.arena.office,'/api/ai':engine.ai}.get(self.path,engine.paper)
                    return self.json(controller.handle(data))
                except MarketError as exc:
                    return self.json({'error':str(exc)},400)
                except Exception:
                    return self.json({'error':'시세와 결과를 검증하지 못했습니다. 종목과 기간을 다시 확인하세요.'},503)
            if self.path=='/api/invest':
                try:
                    return self.json(self.engine.investment.handle(data))
                except FundingError as exc:
                    return self.json({'error':str(exc)},400)
                except Exception:
                    return self.json({'error':'응답을 확인하지 못했습니다. 다시 입금하기 전에 진행 상태를 확인하세요.'},503)
            self.json(self.engine.link.handle(data))
        except toss.BrokerError as exc:
            # Only messages this app wrote, or a status and code it already checked, can appear here.
            text=str(exc)
            code=text.split(' ')[1] if text.startswith('토스증권 ') and text.split(' ')[1].isdigit() else ''
            msg={'400':'인증 요청이 거절됐습니다. Client ID와 Client Secret을 서로 바꿔 넣지 않았는지 확인하고 다시 붙여 넣으세요.',
                 '401':'토스증권에 없는 Client ID입니다. 주소 문제는 아닙니다. 토스증권 웹의 설정 → Open API에서 Client ID 옆의 복사 단추로 다시 복사해 넣으세요.' if text.endswith('client_id') else
                       'Client ID는 맞는데 Client Secret이 다릅니다. 주소 문제는 아닙니다. Secret을 복사 단추로 다시 복사해 넣고, 잃어버렸다면 토스증권 웹에서 새로 발급받으세요.' if text.endswith('client_secret') else
                       'Client ID나 Client Secret이 다르거나 키가 꺼져 있습니다. 주소 문제는 아닙니다. 토스증권 웹의 설정 → Open API에서 복사 단추로 두 값을 다시 복사해 넣으세요.',
                 '403':'등록되지 않은 인터넷 주소(IP)에서 접속했습니다. 이 화면에 보이는 ‘거래소에 등록할 주소’를 토스증권 웹의 설정 → Open API → 허용 IP 관리에 등록하세요.',
                 '404':'계좌를 찾지 못했습니다. 토스증권에서 종합매매 계좌를 확인하세요.',
                 '429':'조회 한도에 도달했습니다. 1분 뒤 다시 시도하세요.'}.get(code)
            if not msg:
                msg=f'토스증권 서버에 문제가 있습니다. 잠시 뒤 다시 시도하세요. (응답 {code})' if code.startswith('5') else text[:120]
            self.json({'error':msg},400)
        except Exception as exc:
            msg=str(exc) if isinstance(exc,ConnectionIssue) else '계좌 또는 잔고를 확인하지 못했습니다. 토스증권 설정과 등록한 계좌를 확인하세요.'
            self.json({'error':msg},400)

    def member_action(self,data):
        if self.server.members is None:
            return self.json({'error':'회원 기능이 꺼져 있습니다.'},404)
        try:
            answer,self.cookie=self.server.members.handle(self.member,self.token,data)
            return self.json(answer)
        except MemberError as exc:
            return self.json({'error':str(exc)},400)
        except Exception as exc:
            print('회원 요청 오류',type(exc).__name__,flush=True)
            return self.json({'error':'회원 정보를 처리하지 못했습니다. 잠시 뒤 다시 하세요.'},500)

    def do_POST(self):
        if (not self.allowed() or self.headers.get('Origin')!='http://'+self.server.host or
            self.headers.get_content_type()!='application/json' or self.headers.get('X-Engine-Token')!=self.server.token):
            return self.json({'error':'다시 접속해 주세요.'},403)
        if not self.enter() and self.path!='/api/member':
            return self.refuse()
        if self.path!='/api/member' and not self.open_book():
            return
        if self.path in ('/api/connection','/api/invest','/api/market','/api/week','/api/account','/api/observe','/api/brain','/api/member','/api/arena','/api/team','/api/ai','/api/sec','/api/cash'):
            return self.connection_action()
        if self.path!='/api/action':
            return self.json({'error':'해당 작업이 없습니다.'},404)
        try:
            length=int(self.headers.get('Content-Length','0'))
            if not 0<length<=250000:
                raise ValueError('요청 크기 오류')
            p=json.loads(self.rfile.read(length))
            if not isinstance(p,dict) or p.get('mode') not in ('demo','toss'):
                raise ValueError('장부가 올바르지 않습니다.')
            self.json(self.engine.update(p['mode'],p['action'],p))
        except (ValueError,ArithmeticError) as exc:
            self.json({'error':str(exc)[:250]},400)
        except (KeyError,TypeError,AttributeError,IndexError):
            self.json({'error':'입력값 또는 응답 형식을 확인하세요.'},400)
        except Exception:
            self.json({'error':'처리 중 오류가 발생했습니다. 주문은 재전송 전 상태를 먼저 확인하세요.'},500)


def books(folder,keeps_old):
    """One member's own books, already running. Only the records that were here first may use this Mac's key file."""
    service=Service(folder) if keeps_old else Service(folder,keys=None)
    if keeps_old:
        service.investment.gateway=configured_gateway()
    # Never resume real order submission on restart.
    live=service.read('toss')
    live['paused']=True
    service.save(live)
    return service.start()


def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser()
    parser.add_argument('--port',type=int,default=18419)
    parser.add_argument('--state-dir',default='state')
    args=parser.parse_args()
    base=ROOT/args.state_dir
    base.mkdir(exist_ok=True,parents=True)
    lock=(base/'app.lock').open('a')
    try:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit('같은 장부를 사용하는 서버가 실행 중입니다.')
    server=ThreadingHTTPServer(('127.0.0.1',args.port),Handler)
    server.host=f'127.0.0.1:{server.server_port}'
    server.token=secrets.token_urlsafe()
    server.members=Members(base,books,keep=(ROOT/'.env').is_file())
    threading.Thread(target=server.members.resume,daemon=True).start()
    print('애덤 스미스 Engine · http://'+server.host,flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()


if __name__=='__main__':
    main()

