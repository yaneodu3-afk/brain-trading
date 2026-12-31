"""Loopback-only onboarding. Keys and account choices never enter a league book."""
from __future__ import annotations

import math
import secrets
import threading
import time
from decimal import Decimal

from . import edition, toss


class ConnectionIssue(ValueError):
    """Only these messages can be shown on the credentials page."""


class LocalConnection:
    def __init__(self, engine):
        self.engine = engine
        self.pending = None
        self.timer = None
        self.session = None
        self.cap = 0
        self.orders_before = 0

    def _forget(self, nonce=None):
        with self.engine.lock:
            if nonce is not None and (not self.pending or self.pending[0] != nonce):
                return
            if self.timer:
                self.timer.cancel()
            self.timer = self.pending = None

    def remaining(self, book):
        """Reserve submitted buy principal, including unknown orders. A sale never refills it."""
        if not self.session or not self.cap:
            return None
        count = len(book['orders']) - self.orders_before
        if count < 0:
            return 0
        used = 0
        for order in book['orders'][:count]:
            if order['side'] != 'BUY' or order['status'] == 'REJECTED':
                continue
            qty = order['filled'] if order['status'] == 'CANCELED' else order['qty']
            used += math.ceil(Decimal(order['price']) * qty * Decimal(str(order['fx'])))
        return max(0, self.cap - used)

    def _status(self, book):
        app = self.engine
        cash = (app.assets or {}).get('cash', {}) if app.connected else {}
        return dict(connected=app.connected, mask=app.mask, session=self.session,
                    configured=app.broker.configured, paused=book['paused'], enabled=app.broker.enabled,
                    active=bool(app.auto), limit=app.broker.limit, cash=cash, cap=self.cap,
                    remaining=self.remaining(book), stale=bool(app.last_error))

    def _discover(self, book, p):
        self._forget()
        keys = {}
        for field, key in [('clientId', 'TOSS_CLIENT_ID'), ('clientSecret', 'TOSS_CLIENT_SECRET')]:
            value = p.get(field)
            if not isinstance(value, str) or not 1 <= len(value.strip()) <= 1024 or any(
                    not 33 <= ord(ch) <= 126 for ch in value.strip()):
                raise ConnectionIssue('Client ID와 Client Secret을 공백 없이 입력하세요.')
            keys[key] = value.strip()
        candidate = toss.Toss(dict(keys, TOSS_SLEEVE_KRW=book['capital']))
        rows = candidate.request('accounts')
        choices = {}
        for item in rows:
            if item.get('accountType') != 'BROKERAGE':
                continue
            seq, no = str(item.get('accountSeq', '')), str(item.get('accountNo', ''))
            if seq.isdigit() and no.isdigit() and len(no) >= 4:
                choices[secrets.token_urlsafe(16)] = (seq, no)
        if not choices:
            raise ConnectionIssue('이 키로 조회할 수 있는 종합매매 계좌가 없습니다.')
        nonce = secrets.token_urlsafe(18)
        self.pending = nonce, time.monotonic() + 120, candidate, choices
        self.timer = threading.Timer(120, self._forget, args=(nonce,))
        self.timer.daemon = True
        self.timer.start()
        return dict(ticket=nonce, accounts=[dict(id=k, mask='•••• ' + x[1][-4:]) for k,x in choices.items()])

    def _select(self, book, p):
        app = self.engine
        data = self.pending
        if not data or data[0] != p.get('ticket') or time.monotonic() >= data[1]:
            raise ConnectionIssue('계좌 선택 시간이 만료됐습니다. 다시 인증하세요.')
        choice = data[3].get(p.get('choice'))
        if not choice:
            raise ConnectionIssue('목록에서 인증한 계좌를 선택하세요.')
        self._forget()
        candidate = data[2]
        candidate.seq, candidate.account_no = choice
        candidate.account = int(candidate.seq)
        app.check_identity(book, candidate)
        assets = candidate.assets()
        # Do not swap the active credentials until both identity and balance are verified.
        book['paused'] = True
        app.save(book)
        app.preview.clear()
        app.mask = '•••• ' + candidate.account_no[-4:]
        app.broker, app.assets = candidate, assets
        app.connected, app.last_error = True, ''
        self.session = secrets.token_urlsafe(18)
        self.cap = 0
        return self._status(book)

    def _unlock(self, book, p):
        if edition.PUBLIC:
            raise ConnectionIssue(edition.ORDERS)
        app = self.engine
        if app.cash.armed:
            raise ConnectionIssue('시험장의 실전 매매가 켜져 있습니다. 먼저 멈추세요.')
        budget = p.get('budget')
        if type(budget) is not int or not 0 < budget <= book['capital']:
            raise ConnectionIssue('개체별 기준 자본 이내의 원 단위 매수 예산을 입력하세요.')
        if p.get('allowOrders') is not True or self.cap or not book['paused']:
            raise ConnectionIssue('현재 계좌와 예산의 주문 잠금 해제를 직접 확인하세요.')
        app.refresh(book)
        cash = app.assets['cash']
        available = toss.decimal(cash['KRW'])
        if available < budget and cash['USD'] > 0:
            available += toss.decimal(cash['USD']) * toss.decimal(app.broker.fx())
        if budget > available:
            raise ConnectionIssue('현금 매수 가능 금액이 예산보다 적습니다. 입금 후 잔고를 갱신하거나 예산을 줄이세요.')
        if any(o['status'] in ('SUBMITTING','UNKNOWN') for o in book['orders']):
            raise ConnectionIssue('접수 여부를 확인하지 못한 주문이 있습니다. 먼저 주문 내역을 대조하세요.')
        book['paused'] = False
        app.save(book)
        self.orders_before = len(book['orders'])
        self.cap = budget
        app.broker.limit = budget
        app.broker.enabled = True
        app.preview.clear()
        return self._status(book)

    def _disconnect(self, book):
        app = self.engine
        if app.cash.armed:
            raise ConnectionIssue('시험장의 실전 매매를 먼저 멈추세요.')
        book['paused'] = True
        app.save(book)
        app.halt.set()
        app.preview.clear()
        self._forget()
        self.session, self.cap, self.orders_before = None, 0, 0
        app.broker = toss.Toss({'TOSS_SLEEVE_KRW': book['capital']})
        app.mask = app.last_error = ''
        app.assets, app.connected = None, False
        return self._status(book)

    def handle(self, p):
        app = self.engine
        with app.lock:
            book = app.read('toss')
            action = p.get('action')
            if action == 'status':
                return self._status(book)
            if action == 'forget':
                if isinstance(p.get('ticket'),str):
                    self._forget(p['ticket'])
                return {}
            if app.auto:
                raise ConnectionIssue('자동매매를 먼저 중지하세요.')
            if action in ('discover', 'select'):
                if app.connected:
                    raise ConnectionIssue('이미 연결된 계좌가 있습니다. 먼저 연결을 해제하세요.')
                if action == 'discover':
                    return self._discover(book, p)
                return self._select(book, p)
            if not app.connected or not self.session or self.session != p.get('session'):
                raise ConnectionIssue('연결 상태가 바뀌었습니다. 페이지를 새로고침하세요.')
            if action == 'balance':
                app.assets = app.broker.assets()
            elif action == 'unlock':
                return self._unlock(book, p)
            elif action == 'disconnect':
                return self._disconnect(book)
            elif action == 'lock':
                book['paused'] = True
                app.save(book)
                app.preview.clear()
                app.halt.set()
            else:
                raise ConnectionIssue('알 수 없는 연결 요청입니다.')
            return self._status(book)

