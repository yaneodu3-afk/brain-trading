"""How the exchanges see this Mac. They let a key in by its public IPv4 address, never by 127.0.0.1."""
import http.client
import ipaddress
import socket
import ssl

import certifi

ASK = 'checkip.amazonaws.com'


def four(address, timeout=None, source=None):
    """Connect over IPv4. A key registered with an IPv4 address is refused when the same Mac arrives over IPv6."""
    host, port = address
    try:
        found = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)
    except OSError:
        found = []
    problem = OSError('no route')
    for *_, target in found:
        try:
            return socket.create_connection(target[:2], timeout, source)
        except OSError as exc:
            problem = exc
    if found:
        raise problem
    return socket.create_connection(address, timeout, source)


def connection(host, timeout=10):
    conn = http.client.HTTPSConnection(host, timeout=timeout, context=ssl.create_default_context(cafile=certifi.where()))
    conn._create_connection = four
    return conn


def public():
    """The number to register. The answer comes from a plain look-up that carries nothing about the member."""
    conn = connection(ASK, 8)
    try:
        conn.request('GET', '/', headers={'User-Agent': 'BrainTrading'})
        res = conn.getresponse()
        text = res.read(64).decode('ascii', 'replace').strip()
        if res.status != 200:
            return ''
        ip = ipaddress.ip_address(text)
        return text if ip.version == 4 and ip.is_global else ''
    except (OSError, http.client.HTTPException, ValueError):
        return ''
    finally:
        conn.close()
