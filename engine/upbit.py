"""The member's own Upbit account. Keys live in this process's memory only, and nothing here can withdraw."""
from decimal import Decimal
from urllib.parse import unquote, urlencode
import base64
import hashlib
import hmac
import http.client
import json
import re
import time
import uuid

from . import route

HOST = 'api.upbit.com'
LEAST = 5000
WORDS = {'no_authorization_ip': '업비트 키에 등록한 주소와 지금 인터넷 주소가 다릅니다. 이 화면에 보이는 ‘거래소에 등록할 주소’를 업비트의 Open API 관리에서 허용 IP로 등록하세요.',
         'invalid_access_key': 'Access Key가 맞지 않습니다. 다시 복사해 넣으세요.', 'jwt_verification': 'Secret Key가 맞지 않습니다. 다시 복사해 넣으세요.',
         'expired_access_key': '기한이 지난 키입니다. 업비트에서 새 키를 만드세요.', 'out_of_scope': '이 키에 필요한 권한이 없습니다. 자산조회, 주문조회, 주문하기를 켜세요.',
         'insufficient_funds_bid': '업비트의 원화가 모자랍니다.', 'insufficient_funds_ask': '업비트에 팔 코인이 모자랍니다.', 'market_offline': '지금 거래가 멈춘 코인입니다.'}


class UpbitError(Exception):
    """An answer that does not settle what happened."""


class Refused(UpbitError):
    """Upbit said no. The code is one of its published names."""
    def __init__(self, code):
        self.code = code
        super().__init__(WORDS.get(code, '업비트가 요청을 거절했습니다. ('+code+')'))


def b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b'=').decode()


class Upbit:
    def __init__(self, access, secret):
        self.access, self._secret = access, secret

    def __repr__(self):
        return 'Upbit(…)'

    def _token(self, query):
        claims = dict(access_key=self.access, nonce=str(uuid.uuid4()))
        if query:
            claims.update(query_hash=hashlib.sha512(query.encode()).hexdigest(), query_hash_alg='SHA512')
        text = b64(b'{"alg":"HS512","typ":"JWT"}')+'.'+b64(json.dumps(claims, separators=(',', ':')).encode())
        return text+'.'+b64(hmac.new(self._secret.encode(), text.encode(), hashlib.sha512).digest())

    def _send(self, method, path, headers, body=None):
        """One TLS request, no redirect and no repeat."""
        conn = route.connection(HOST)
        try:
            conn.request(method, path, body, headers)
            res = conn.getresponse()
            return res.status, res.read(2_000_000)
        except (OSError, http.client.HTTPException):
            raise UpbitError('업비트에 연결하지 못했습니다.') from None
        finally:
            conn.close()

    def call(self, method, path, params=None):
        query = unquote(urlencode(params, doseq=True)) if params else ''
        headers = {'Authorization': 'Bearer '+self._token(query), 'Accept': 'application/json'}
        body = None
        if method == 'POST':
            headers['Content-Type'] = 'application/json'
            body = json.dumps(params).encode()
        elif params:
            path += '?'+urlencode(params, doseq=True)
        status, raw = self._send(method, '/v1/'+path, headers, body)
        try:
            data = json.loads(raw)
        except ValueError:
            raise UpbitError(f'업비트 응답을 읽지 못했습니다. ({status})') from None
        if 200 <= status < 300:
            return data
        code = (data.get('error') or {}).get('name') if isinstance(data, dict) else None
        code = str(code) if re.fullmatch(r'[A-Za-z0-9_.-]{1,60}', str(code or '')) else f'status_{status}'
        # A timeout or a server fault leaves an order in doubt. A plain refusal does not.
        raise Refused(code) if status in (400, 401, 403, 404, 422, 429) else UpbitError(f'업비트 서버 오류 ({status})')

    def balances(self):
        return {x['currency']: Decimal(x['balance']) for x in self.call('GET', 'accounts')}

    def verify(self):
        """Can look and can order, and cannot see withdrawals."""
        money = self.balances()
        try:
            self.call('GET', 'withdraws', dict(limit=1))
        except Refused as exc:
            if exc.code != 'out_of_scope':
                raise
        else:
            raise Refused('withdraw_allowed')
        try:
            self.call('POST', 'orders/test', dict(market='KRW-BTC', side='bid', ord_type='price', price=str(LEAST)))
        except Refused as exc:
            if exc.code == 'out_of_scope' or exc.code.startswith(('no_auth', 'invalid_access', 'jwt')):
                raise
        return money

    def order(self, item):
        body = dict(market=item['key'], side='bid' if item['side'] == 'BUY' else 'ask')
        body.update(dict(ord_type='price', price=str(item['krw'])) if item['side'] == 'BUY' else dict(ord_type='market', volume=item['qty']))
        data = self.call('POST', 'orders', dict(body, identifier=item['id']))
        if data.get('market') != item['key'] or data.get('side') != body['side'] or not data.get('uuid'):
            raise UpbitError('주문 응답이 맞지 않습니다.')
        return data['uuid']

    def look(self, item):
        """None when Upbit has never seen this order."""
        try:
            d = self.call('GET', 'order', dict(uuid=item['brokerId']) if item['brokerId'] else dict(identifier=item['id']))
        except Refused as exc:
            if exc.code == 'order_not_found':
                return None
            raise
        if d['market'] != item['key'] or d['side'] != ('bid' if item['side'] == 'BUY' else 'ask'):
            raise UpbitError('다른 주문이 조회됐습니다.')
        return dict(id=d['uuid'], done=d['state'] in ('done', 'cancel'), qty=Decimal(d['executed_volume']),
                    money=sum((Decimal(t['funds']) for t in d.get('trades', [])), Decimal(0)), fee=Decimal(d.get('paid_fee') or 0))
