"""REST client for the official Toss Securities Open API 1.2.32. No browser sessions or wallet keys."""
import http.client
import json
import os
import re
import time
import zlib
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode, quote
from zoneinfo import ZoneInfo

from . import edition, route, usage
from .rules import CURRENCY, symbol_ok

KST = ZoneInfo('Asia/Seoul')
ET = ZoneInfo('America/New_York')
HOST='openapi.tossinvest.com'


def now():
    return datetime.now(KST)


def trading_day(t=None):
    # Both regular sessions finish before 07:00 KST the next morning.
    return ((t or now()).astimezone(KST)-timedelta(hours=7)).date().isoformat()


def decimal(value):
    try:
        n=Decimal(str(value))
        if n.is_finite() and 0<=n<=Decimal('1e20'):
            return n
    except InvalidOperation:
        pass
    raise ValueError('금액·수량을 확인하세요.')


class BrokerError(ValueError):
    pass


class ClosedMarket(BrokerError):
    """Only skip this exchange. Other exchange sessions are independent."""


class Rejected(BrokerError):
    """Explicit client-side rejection by the exchange."""


class Unreachable(BrokerError):
    """No answer arrived. For an order this means unknown, never refused."""


LIMIT = 4_000_000


def unpack(raw, encoding):
    """The token endpoint compresses its answer even when asked not to. Never expand past the same limit."""
    encoding = (encoding or '').strip().lower()
    if encoding in ('', 'identity') and raw[:2] != b'\x1f\x8b':
        return raw
    if encoding not in ('', 'identity', 'gzip', 'x-gzip', 'deflate'):
        raise ValueError('encoding')
    try:
        z = zlib.decompressobj(47)   # gzip or zlib header
        out = z.decompress(raw, LIMIT)
    except zlib.error:
        raise ValueError('encoding') from None
    if not z.eof or z.unconsumed_tail:
        raise ValueError('length')
    return out


def environment(path):
    values={}
    if path.exists():
        if path.stat().st_mode & 0o077:
            raise ValueError('키 파일 권한을 제한하세요. chmod 600 .env')
        for line in path.read_text().splitlines():
            key,sep,v=line.partition('=')
            if sep and key.strip().startswith('TOSS_'):
                values[key.strip()]=v.strip().strip('"').strip("'")
    for key,value in os.environ.items():
        if key.startswith('TOSS_'):
            values[key]=value
    return values


class Toss:
    def __init__(self, env):
        self.client=env.get('TOSS_CLIENT_ID','')
        self.secret=env.get('TOSS_CLIENT_SECRET','')
        self.seq=env.get('TOSS_ACCOUNT_SEQ','')
        self.capital=int(env.get('TOSS_SLEEVE_KRW') or 1000000)
        self.limit=int(env.get('TOSS_ORDER_LIMIT_KRW') or 0)
        if self.capital<=0 or not 0<=self.limit<=self.capital:
            raise ValueError('토스 설정의 기준 자본과 주문 한도를 확인하세요.')
        self.enabled=not edition.PUBLIC and env.get('TOSS_LIVE')=='YES' and self.limit>0 and self.capital>0
        self.configured=bool(self.client and self.secret)
        self.token,self.expires='',0
        self.account=None
        self.account_no=None

    def _send(self, method, path, headers, body=None):
        usage.record('toss')
        # One TLS request only. A redirect, timeout or ambiguity must not re-submit an order.
        conn=route.connection(HOST)
        try:
            conn.request(method,path,body,headers)
            res=conn.getresponse()
            raw=res.read(LIMIT)
            status=res.status
        except (OSError,http.client.HTTPException):
            raise Unreachable('토스증권에 연결하지 못했습니다. 인터넷 연결을 확인하세요.') from None
        finally:
            conn.close()
        try:
            obj=json.loads(unpack(raw,res.getheader('Content-Encoding')))
        except ValueError:
            # Keep the status. An unreadable refusal is still a refusal, and says which kind.
            if status in (401,403,429):
                raise Rejected(f'토스증권 {status} · unreadable') from None
            raise BrokerError(f'토스증권 응답을 읽지 못했습니다. (응답 {status})') from None
        if not isinstance(obj,dict):
            raise BrokerError('토스증권 응답 형식을 확인하세요.')
        if not 200<=status<300:
            e=obj.get('error',{})
            code=e.get('code') if isinstance(e,dict) else e
            code=code if isinstance(code,str) and re.fullmatch('[a-zA-Z0-9_-]{1,64}',code) else 'request-error'
            # Toss says which half of a refused key was wrong. Only that word is kept, never the sentence.
            half=re.search(r'\b(client_id|client_secret)\b',str(obj.get('error_description',''))) if code=='invalid_client' else None
            code+='-'+half[1] if half else ''
            issue=Rejected if status in (400,401,403,404,422,429) else BrokerError
            raise issue(f'토스증권 {status} · {code}')
        return obj

    def request(self, path, params=None, *, body=None, account=False):
        if not self.configured:
            raise BrokerError('토스증권 API 키를 로컬 .env에 설정하세요.')
        if time.monotonic()>=self.expires:
            self._authorize()
        headers={'Authorization':'Bearer '+self.token,'Accept':'application/json'}
        if account:
            if not self.account:
                raise BrokerError('연결된 계좌가 없습니다.')
            headers['X-Tossinvest-Account']=str(self.account)
        uri='/api/v1/'+path+('?'+urlencode(params) if params else '')
        data=None
        if body is not None:
            headers['Content-Type']='application/json'
            data=json.dumps(body,allow_nan=False).encode()
        res=self._read(uri,headers) if body is None else self._send('POST',uri,headers,data)
        if res.get('result') is None:
            raise BrokerError('토스증권 결과가 누락됐습니다.')
        return res['result']

    def _read(self,uri,headers):
        """Only a lookup may be repeated. An order goes out once, whatever the answer."""
        for attempt in range(3):
            try:
                return self._send('GET',uri,headers)
            except Rejected as exc:
                code=str(exc).split(' ')[1]
                if attempt==2 or code not in ('401','429'):
                    raise
                if code=='429':
                    time.sleep(1.2)
                    continue
                if attempt:
                    raise
                # One client has one valid token. Another program using the same key revokes ours.
                self.expires=0
                self._authorize()
                headers=dict(headers,Authorization='Bearer '+self.token)

    def _authorize(self):
        form=urlencode(dict(grant_type='client_credentials',client_id=self.client,client_secret=self.secret))
        auth=self._send('POST','/oauth2/token',{'Content-Type':'application/x-www-form-urlencoded'},form)
        if not auth.get('access_token'):
            raise BrokerError('토스 인증 실패')
        self.token=auth['access_token']
        self.expires=time.monotonic()+int(auth['expires_in'])-90

    def identify(self):
        accs=[x for x in self.request('accounts') if x['accountType']=='BROKERAGE' and
              (not self.seq or str(x['accountSeq'])==self.seq)]
        if len(accs)!=1:
            raise BrokerError('종합매매 계좌를 한 개 선택하도록 TOSS_ACCOUNT_SEQ를 확인하세요.')
        self.account=accs[0]['accountSeq']
        self.account_no=accs[0]['accountNo']
        return '•••• '+self.account_no[-4:]

    def power(self,currency):
        r=self.request('buying-power',{'currency':currency},account=True)
        if r.get('currency')!=currency:
            raise BrokerError('주문 통화 불일치')
        return decimal(r['cashBuyingPower'])

    def assets(self):
        rows=self.request('holdings',account=True)['items']
        return dict(cash={c:float(self.power(c)) for c in ('KRW','USD')},
                    holdings=[{k:row[k] for k in ['symbol','name','currency','quantity','averagePurchasePrice','lastPrice']} for row in rows])

    def fx(self):
        r=self.request('exchange-rate',{'baseCurrency':'USD','quoteCurrency':'KRW'})
        fx=decimal(r['midRate'])
        if r['baseCurrency']!='USD' or r['quoteCurrency']!='KRW' or fx<=0:
            raise BrokerError('환율을 확인하세요.')
        return float(fx)

    def prices(self,symbols):
        if not symbols:
            return {}
        rates=self.request('prices',{'symbols':','.join(symbols)})
        data={p['symbol']:p for p in rates}
        if set(data)!=set(symbols):
            raise BrokerError('일부 종목의 시세를 조회할 수 없습니다.')
        for name,market in symbols.items():
            if data[name]['currency']!=CURRENCY[market] or decimal(data[name]['lastPrice'])<=0:
                raise BrokerError('종목 통화·가격 확인 필요')
        return data

    def fetch_stock(self,symbol,market):
        if not symbol_ok(market,symbol):
            raise ValueError('시장과 종목코드가 맞지 않습니다.')
        rows=self.request('stocks',{'symbols':symbol})
        if len(rows)!=1 or rows[0]['symbol']!=symbol or rows[0]['currency']!=CURRENCY[market] or rows[0]['status']!='ACTIVE':
            raise BrokerError('거래 가능한 종목을 찾지 못했습니다.')
        params=dict(symbol=symbol,interval='1d',count=200,adjusted='true')
        bars={}
        for _ in range(2):
            page=self.request('candles',params)
            for b in page['candles']:
                if b['currency']!=CURRENCY[market]:
                    raise BrokerError('일봉 통화가 일치하지 않습니다.')
                d=b['timestamp'][:10]
                bars[d]=[d]+[float(decimal(b[k])) for k in ('closePrice','highPrice','lowPrice','volume')]
            if not page.get('nextBefore'):
                break
            params.update(before=page['nextBefore'],count=60)
        return dict(symbol=symbol,market=market,name=rows[0]['name'],bars=[bars[d] for d in sorted(bars)[-260:]])

    def preflight(self, stock,side,qty,price):
        m,sym=stock['market'],stock['symbol']
        current=now()
        zone=KST if m=='KR' else ET
        today=current.astimezone(zone).date().isoformat()
        day=self.request('market-calendar/'+m,{'date':today})['today']
        session=((day.get('integrated') or {}) if m=='KR' else day).get('regularMarket')
        if day['date']!=today or not session or not (datetime.fromisoformat(session['startTime'])<=current<datetime.fromisoformat(session['endTime'])):
            raise ClosedMarket('정규장 시간에만 새 지정가 주문을 접수합니다.')
        q=self.prices({sym:m})[sym]
        if not q.get('timestamp') or not -5 <= (now()-datetime.fromisoformat(q['timestamp'])).total_seconds()<=120:
            raise BrokerError('최근 2분 내 체결 시세가 없습니다.')
        last=decimal(q['lastPrice'])
        if abs(price/last-1)>Decimal('.03'):
            raise BrokerError('지정가가 최근 시세와 3% 넘게 차이 납니다.')
        fx=decimal(self.fx()) if m=='US' else Decimal(1)
        if side=='BUY':
            if price*qty>self.power(CURRENCY[m]):
                raise BrokerError('현금 매수 가능 금액을 초과합니다.')
            if price*qty*fx>self.limit:
                raise BrokerError('1회 매수 한도를 초과합니다.')
        else:
            v=self.request('sellable-quantity',dict(symbol=sym),account=True)
            if decimal(v['sellableQuantity'])<qty:
                raise BrokerError('토스증권의 매도 가능 수량을 초과합니다.')
        return float(last),float(fx)

    def create(self,item):
        body=dict(symbol=item['symbol'],side=item['side'],orderType='LIMIT',timeInForce='DAY',
                  price=item['price'],quantity=str(item['qty']),clientOrderId=item['id'])
        result=self.request('orders',account=True,body=body)
        if not result.get('orderId') or result.get('clientOrderId')!=item['id']:
            raise BrokerError('주문 응답을 대조하세요.')
        return result['orderId']

    def detail(self,order_id):
        return self.request('orders/'+quote(order_id,safe=''),account=True)

    def cancel(self,order_id):
        return self.request('orders/'+quote(order_id,safe='')+'/cancel',account=True,body={})['orderId']

