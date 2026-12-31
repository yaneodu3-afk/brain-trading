"""SEC filings through edgartools. It lives in its own Python (.venv-sec) so that its packages cannot change the flies' arithmetic."""
from datetime import date, timedelta
from pathlib import Path
import json
import os
import re
import subprocess
import tempfile
import threading
import time

from . import usage
from .sources import Unavailable

ROOT = Path(__file__).resolve().parents[1]
PYTHON = ROOT/'.venv-sec'/'bin'/'python'
ONE = threading.Lock()
MAIL = re.compile(r'[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63})+')

# SEC's industry code, grouped the way the eleven sector funds are.
SECTOR = ((100, 999, 'Consumer Defensive'), (1000, 1299, 'Basic Materials'), (1300, 1399, 'Energy'), (1400, 1499, 'Basic Materials'),
          (1500, 1799, 'Industrials'), (2000, 2199, 'Consumer Defensive'), (2200, 2399, 'Consumer Cyclical'), (2400, 2499, 'Basic Materials'),
          (2500, 2599, 'Consumer Cyclical'), (2600, 2699, 'Basic Materials'), (2700, 2799, 'Communication Services'),
          (2833, 2836, 'Healthcare'), (2840, 2844, 'Consumer Defensive'), (2800, 2899, 'Basic Materials'), (2900, 2999, 'Energy'),
          (3000, 3099, 'Consumer Cyclical'), (3100, 3199, 'Consumer Cyclical'), (3200, 3399, 'Basic Materials'), (3400, 3569, 'Industrials'),
          (3570, 3579, 'Technology'), (3580, 3629, 'Industrials'), (3630, 3659, 'Consumer Cyclical'), (3660, 3679, 'Technology'),
          (3680, 3699, 'Technology'), (3711, 3716, 'Consumer Cyclical'), (3700, 3799, 'Industrials'), (3812, 3812, 'Industrials'),
          (3820, 3829, 'Technology'), (3840, 3851, 'Healthcare'), (3900, 3999, 'Consumer Cyclical'), (4000, 4799, 'Industrials'),
          (4800, 4899, 'Communication Services'), (4900, 4999, 'Utilities'), (5000, 5099, 'Industrials'), (5122, 5122, 'Healthcare'),
          (5140, 5199, 'Consumer Defensive'), (5331, 5331, 'Consumer Defensive'), (5400, 5499, 'Consumer Defensive'),
          (5912, 5912, 'Consumer Defensive'), (5200, 5999, 'Consumer Cyclical'), (6324, 6324, 'Healthcare'), (6500, 6599, 'Real Estate'),
          (6798, 6798, 'Real Estate'), (6000, 6799, 'Financial Services'), (7000, 7299, 'Consumer Cyclical'),
          (7310, 7319, 'Communication Services'), (7370, 7379, 'Technology'), (7800, 7999, 'Communication Services'),
          (8000, 8099, 'Healthcare'), (8700, 8799, 'Industrials'))


def sector_of(sic):
    n = int(sic)
    return next((name for lo, hi, name in SECTOR if lo <= n <= hi), None)


def atomic(dest, value):
    dest.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile('w', dir=dest.parent, delete=False, encoding='utf-8') as tmp:
        json.dump(value, tmp, ensure_ascii=False, allow_nan=False)
    os.replace(tmp.name, dest)


class Contact:
    """The address a member chose to show SEC. Kept in that member's folder and sent to sec.gov only."""
    def __init__(self, folder):
        self.path = Path(folder)/'sec-contact.json'

    def get(self):
        try:
            value = json.loads(self.path.read_text())['mail']
            return value if MAIL.fullmatch(value) else ''
        except (OSError, ValueError, KeyError, TypeError):
            return ''

    def set(self, value):
        value = value.strip() if isinstance(value, str) else None
        if value is None or len(value) > 120 or value and not MAIL.fullmatch(value):
            raise ValueError('이메일 주소를 확인하세요. 비워 두면 보내지 않습니다.')
        if value:
            atomic(self.path, dict(mail=value))
            os.chmod(self.path, 0o600)
        else:
            self.path.unlink(missing_ok=True)


class Sec:
    def __init__(self, cache, python=PYTHON):
        self.cache = Path(cache)
        self.folder = self.cache/'sec'
        self.contact = Contact(self.cache.parent)
        self.python = Path(python)

    def ready(self):
        return self.python.is_file()

    def ask(self, **request):
        if not self.ready():
            raise Unavailable('SEC 도구 미설치')
        usage.record('press')
        env = dict(PATH='/usr/bin:/bin', HOME=str(self.folder), LANG='en_US.UTF-8')
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        with ONE:   # SEC allows ten requests a second for everybody on this Mac together.
            try:
                p = subprocess.run([str(self.python), '-I', '-B', str(ROOT/'engine'/'sec_worker.py')], env=env, cwd=self.folder,
                                   input=json.dumps(dict(request, folder=str(self.folder/'edgar'))), capture_output=True, text=True, timeout=150)
            except (OSError, subprocess.TimeoutExpired):
                raise Unavailable('SEC 응답 대기') from None
        try:
            out = json.loads(p.stdout.rsplit('\n@@', 1)[1])
        except (IndexError, ValueError):
            raise Unavailable('SEC 응답 형식') from None
        if not out['ok']:
            raise Unavailable('SEC 자료 확인 실패')
        return out['data']

    def saved(self, name, hours, make):
        dest = self.folder/name
        try:
            if time.time()-dest.stat().st_mtime < hours*3600:
                return json.loads(dest.read_text())
        except (OSError, ValueError):
            pass
        value = make()
        atomic(dest, value)
        return value

    def facts(self, cik):
        return self.saved(f'facts-{int(cik)}.json', 12, lambda: self.ask(do='facts', cik=int(cik)))

    def industries(self, ciks):
        """Industry codes hardly ever change. Look each filer up once, then keep it."""
        dest = self.folder/'industries.json'
        try:
            known = json.loads(dest.read_text())
        except (OSError, ValueError):
            known = {}
        want = [str(int(c)) for c in ciks if str(int(c)) not in known]
        for i in range(0, len(want), 160):
            part = want[i:i+160]
            found = self.ask(do='profiles', ciks=part)
            known.update({c: found.get(c, ['', '']) for c in part})
            atomic(dest, known)
        return {c: known[str(int(c))] for c in ciks if known.get(str(int(c)), [''])[0]}

    def insiders(self, cik, day):
        contact = self.contact.get()
        if not contact:
            raise Unavailable('SEC 연락처를 적으면 내부자 거래를 받습니다')
        since = (day-timedelta(days=190)).isoformat()
        data = self.saved(f'insiders-{int(cik)}-{day}.json', 12, lambda: self.ask(do='insiders', cik=int(cik), since=since, contact=contact))
        trades = []
        for when, code, shares, _ in data['rows']:
            if shares > 0 and day-timedelta(days=183) <= date.fromisoformat(when) <= day:
                trades.append((when, shares if code == 'P' else -shares))
        return trades


def complete(rows, extra):
    """Add net income and equity that a filer reports under another name, only where the usual line is missing in that same filing."""
    first = {'NetIncomeLoss': ('NetIncomeLossAvailableToCommonStockholdersBasic', 'ProfitLoss'),
             'StockholdersEquity': ('StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest',)}
    out = list(rows)
    cik = next((r.get('cik') for r in rows), None)
    for tag, others in first.items():
        have = {(r['accn'], str(r.get('start') or ''), str(r['end'])) for r in rows if r['tag'] == tag}
        for other in (tag, *others):
            found = [r for r in extra if r['tag'] == other and r['unit'] == 'USD' and r['fy'] and r['fp']]
            for r in found:
                key = (r['accn'], r.get('start') or '', r['end'])
                if key not in have:
                    have.add(key)
                    out.append(dict(r, tag=tag, namespace='us-gaap', cik=cik))
    return out
