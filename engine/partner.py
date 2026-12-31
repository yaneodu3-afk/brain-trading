"""Transport to an operator's approved brokerage adapter, NOT a public Toss endpoint.

No adapter or credentials ship with this single-user app. The API contract is
ours. The institution must own the cash account, approval and execution limits.
"""
import http.client
import json
import os
import ssl
import stat
from pathlib import Path
from urllib.parse import urlsplit

import certifi


class FundingError(ValueError):
    """Only user-facing, non-sensitive messages belong in this exception."""


def require(condition, message="금융기관 확인이 필요합니다. 새로운 주문은 보류합니다."):
    if not condition:
        raise FundingError(message)


def private_file(path):
    path = Path(path)
    meta = path.lstat()
    require(path.is_absolute() and stat.S_ISREG(meta.st_mode)
            and meta.st_uid == os.getuid() and not meta.st_mode & 0o077)
    return path


def hostname(value):
    url = urlsplit(value)
    require(url.scheme == 'https' and url.hostname and url.netloc == url.hostname
            and value == 'https://' + url.hostname and url.hostname.isascii())
    return url.hostname


class Gateway:
    """Server-controlled mTLS connection. The browser cannot provide a URL or a receipt."""
    def __init__(self, settings):
        self.name = settings['name']
        require(isinstance(self.name, str) and 0 < len(self.name.strip()) <= 40)
        self.server = hostname(settings['gateway'])
        self.approval = hostname(settings['approval'])
        self.context = ssl.create_default_context(cafile=certifi.where())
        self.context.load_cert_chain(settings['certificate'], private_file(settings['privateKey']), password='')

    def call(self, operation, intent, **payload):
        require(operation in ('begin','verify','market','submit','reconcile'))
        body = json.dumps(dict(intent=intent, **payload), allow_nan=False).encode()
        conn = http.client.HTTPSConnection(self.server, context=self.context, timeout=8)
        try:
            conn.request('POST', '/brain/v1/' + operation, body, {'Content-Type':'application/json'})
            response = conn.getresponse()
            require(response.status == 200)
            data = json.loads(response.read(512_001))
            require(isinstance(data,dict) and data.get('intent') == intent)
            return data
        finally:
            conn.close()

    def approval_url(self, value):
        url = urlsplit(value)
        require(url.scheme == 'https' and url.netloc == self.approval and url.hostname == self.approval
                and not url.fragment and value.startswith('https://' + self.approval + '/')
                and '\\' not in value and not any(ord(c) < 33 for c in value))
        return value


def configured_gateway():
    # Institutional deployment only. A missing/broken config must never enable deposits.
    path = os.environ.get('BRAIN_PARTNER_FILE')
    if path:
        try:
            return Gateway(json.loads(private_file(path).read_text()))
        except (OSError, ValueError, KeyError, TypeError):
            return None
    return None
