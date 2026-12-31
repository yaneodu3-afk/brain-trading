"""Read a person's own trade history and turn it into something a fly can copy. Names, account numbers and amounts of money are never kept."""
from datetime import date
import base64
import csv
import io
import re
import zipfile
from xml.etree import ElementTree

import numpy as np

from .market import MarketError, check

LEAST = 20
HEAD = dict(day=('체결일시', '체결시간', '체결일', '거래일시', '거래일자', '거래일', '거래시간', '주문시간', '주문일시', '주문일', '매매일', '일시', '날짜', '일자', 'date', 'time', 'datetime'),
            name=('종목코드', '종목명', '종목', '코인', '마켓', '자산', '상품명', 'symbol', 'ticker', 'market', 'pair', 'code', 'name'),
            side=('매매구분', '거래구분', '주문구분', '구분', '종류', '거래종류', '매수매도', '거래유형', '유형', 'side', 'type', 'action'),
            qty=('체결수량', '거래수량', '수량', 'quantity', 'qty', 'amount', 'shares', 'filled'),
            price=('체결단가', '체결가격', '체결가', '거래단가', '단가', '가격', 'price'))
FILES = ('.csv', '.tsv', '.txt', '.xlsx')


def workbook(raw):
    """First sheet of an xlsx file as text rows. Formulas and macros are not run."""
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names = {i.filename: i for i in z.infolist()}
        check(sum(i.file_size for i in names.values()) <= 60_000_000, '엑셀 파일이 너무 큽니다.')
        ns = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'

        def tree(name):
            text = z.read(name)
            check(b'<!DOCTYPE' not in text[:2000] and b'<!ENTITY' not in text, '엑셀 파일 형식을 확인하세요.')
            return ElementTree.fromstring(text)
        shared = []
        if 'xl/sharedStrings.xml' in names:
            shared = [''.join(t.text or '' for t in s.iter(ns+'t')) for s in tree('xl/sharedStrings.xml').iter(ns+'si')]
        sheet = min((n for n in names if re.fullmatch(r'xl/worksheets/sheet\d+\.xml', n)), key=lambda n: int(re.search(r'\d+', n)[0]), default=None)
        check(sheet, '엑셀 시트를 찾지 못했습니다.')
        rows = []
        for row in tree(sheet).iter(ns+'row'):
            cells = {}
            for c in row.iter(ns+'c'):
                col = 0
                for ch in re.match('[A-Z]+', c.get('r', 'A'))[0]:
                    col = col*26+ord(ch)-64
                v = c.find(ns+'v')
                text = ''.join(t.text or '' for t in c.iter(ns+'t')) if c.get('t') == 'inlineStr' else (v.text if v is not None else '')
                cells[col-1] = shared[int(text)] if c.get('t') == 's' and text else text or ''
            rows.append([cells.get(i, '') for i in range(min(60, max(cells, default=-1)+1))])
            if len(rows) > 50_000:
                break
        return rows


def table(name, raw):
    if name.lower().endswith('.xlsx'):
        try:
            return workbook(raw)
        except (zipfile.BadZipFile, KeyError, ValueError, IndexError, ElementTree.ParseError) as exc:
            if isinstance(exc, MarketError):
                raise
            raise MarketError('엑셀 파일을 읽지 못했습니다. CSV로 저장해서 넣어 주세요.') from None
    for code in ('utf-8-sig', 'cp949', 'utf-16'):
        try:
            text = raw.decode(code)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise MarketError('글자를 읽지 못했습니다. CSV(UTF-8)로 저장해서 넣어 주세요.')
    lines = text[:6_000_000].splitlines()
    mark = max('\t,;|', key=lambda m: sum(line.count(m) for line in lines[:30]))
    return list(csv.reader(lines, delimiter=mark))[:50_000]


def columns(rows):
    """Find the heading row. Brokers put a title or an account line above it."""
    for i, row in enumerate(rows[:40]):
        cells = [re.sub(r'[\s_()\[\]/·]+', '', str(c)).lower() for c in row]
        found = {}
        for key, words in HEAD.items():
            for w in words:
                j = next((n for n, c in enumerate(cells) if c == w), None)
                if j is None and len(w) > 2:
                    j = next((n for n, c in enumerate(cells) if w in c and n not in found.values()), None)
                if j is not None and j not in found.values():
                    found[key] = j
                    break
        if {'day', 'name', 'side'} <= found.keys():
            return i, found
    raise MarketError('날짜, 종목, 매수·매도 칸을 찾지 못했습니다. 첫 줄에 ‘날짜, 종목, 구분’ 제목이 있는지 확인하세요.')


def when(text):
    text = str(text).strip()
    m = re.search(r'(20\d\d)\D{0,3}(\d{1,2})\D{1,3}(\d{1,2})', text) or re.match(r'(20\d\d)(\d\d)(\d\d)', text)
    try:
        if m:
            return date(*map(int, m.groups())).isoformat()
        if re.fullmatch(r'\d{5}(\.\d+)?', text):       # a spreadsheet's own day number
            return date.fromordinal(date(1899, 12, 30).toordinal()+int(float(text))).isoformat()
    except ValueError:
        pass
    return None


def way(text):
    t = str(text).strip().lower()
    if re.search('취소|정정|거부|입금|출금|배당|이자|입고|출고', t):
        return None
    if re.search('매수|구매|^buy|^bid$|^b$', t):
        return 'BUY'
    if re.search('매도|판매|^sell|^ask$|^s$', t):
        return 'SELL'
    return None


def find(text, names):
    """names: {what a file may call it: price key}"""
    t = re.sub(r'\s+', '', str(text)).upper()
    if not t:
        return None
    m = re.fullmatch(r"'?A?(\d{6})(?:\.K[SQ])?", t)
    if m:
        return names.get(m[1])
    m = re.fullmatch(r'KRW[-/]([A-Z0-9]+)|([A-Z0-9]+)[-/]?KRW', t)
    if m:
        return names.get('KRW-'+(m[1] or m[2]))
    if t in names:
        return names[t]
    m = re.search(r'\(?(?:A)?(\d{6})\)?', t)
    if m and m[1] in names:
        return names[m[1]]
    m = re.search(r'\(([A-Z.]{1,8}|KRW-[A-Z0-9]+)\)', t)
    return names.get(m[1]) if m else None


def read(files, names):
    """Returns only [day, price key, side], oldest first."""
    check(isinstance(files, list) and 1 <= len(files) <= 10, '파일을 1~10개 넣어 주세요.')
    out, unknown, skipped = set(), {}, 0
    order = []
    for f in files:
        check(isinstance(f, dict) and set(f) == {'name', 'data'} and all(isinstance(v, str) for v in f.values()), '파일 형식을 확인하세요.')
        check(f['name'].lower().endswith(FILES), 'CSV, TSV, TXT, XLSX 파일을 넣어 주세요.')
        try:
            raw = base64.b64decode(f['data'], validate=True)
        except ValueError:
            raise MarketError('파일을 읽지 못했습니다.') from None
        rows = table(f['name'], raw)
        top, at = columns(rows)
        for n, row in enumerate(rows[top+1:]):
            if len(row) <= max(at[k] for k in ('day', 'name', 'side')) or not any(str(c).strip() for c in row):
                continue
            day, side = when(row[at['day']]), way(row[at['side']])
            if not day or not side or day > date.today().isoformat():
                skipped += 1
                continue
            key = find(row[at['name']], names)
            if not key:
                label = re.sub(r'\s+', ' ', str(row[at['name']])).strip()[:20]
                unknown[label] = unknown.get(label, 0)+1
                continue
            item = (day, key, side)
            if item not in out:      # several fills of one order on one day are one decision
                out.add(item)
                order.append(item)
    order.sort(key=lambda r: (r[0], r[2] == 'BUY'))
    return dict(trades=[list(r) for r in order], unknown=sorted(unknown.items(), key=lambda x: -x[1])[:8], skipped=skipped)


def lesson(g, trades):
    """Positions the person held on every closed day, next to what a fly would have seen."""
    from .flies import path_state
    day = {d: i for i, d in enumerate(g['days'])}
    rows = []
    for j, key in enumerate(g['keys']):
        mine = [(d, s) for d, k, s in trades if k == key]
        if not mine:
            continue
        open_days = np.flatnonzero(g['open'][:, j])
        if not len(open_days):
            continue
        stamp = [g['days'][i] for i in open_days]
        pos = np.zeros(len(open_days))
        for d, s in mine:
            i = int(np.searchsorted(stamp, d))
            if i < len(pos):
                pos[i:] = s == 'BUY'
        last = max(d for d, _ in mine)
        first = min(d for d, _ in mine)
        lo = max(0, int(np.searchsorted(stamp, first))-20)
        hi = min(len(pos), int(np.searchsorted(stamp, last))+(20 if not pos[-1] else 1))
        held, gain = path_state(pos, g['close'][open_days, j])
        # Yesterday's close decides today's trade, exactly as in the arena.
        for i in range(max(lo, 1), hi):
            rows.append((stamp[i], g['x'][open_days[i-1], j], held[i], gain[i-1]*held[i], pos[i], pos[i] != held[i]))
    rows.sort(key=lambda r: r[0])
    return rows


def copy(g, trades, seed=5):
    """Train on the older part, then ask how often the copy would have done what the person did next."""
    from .flies import imitate, think
    rows = lesson(g, trades)
    check(len(rows) >= 60 and sum(r[5] for r in rows) >= LEAST//2, f'배울 매매가 모자랍니다. 시세가 있는 종목의 매매가 {LEAST}번쯤 있어야 합니다.')
    x, held, gain, want, moved = (np.array([r[i] for r in rows], float) for i in (1, 2, 3, 4, 5))
    # A day on which the person acted says more than a day of doing nothing.
    weight = 1+moved*min(12., (len(moved)-moved.sum())/max(1., moved.sum()))
    cut = int(len(rows)*.75)

    def like(w, a, b):
        p = np.array([think(w[None], x[i:i+1].astype(np.float32), held[None, i:i+1], gain[None, i:i+1])[0, 0] for i in range(a, b)])
        mine = np.where(held[a:b] > 0, p > .45, p > .55)
        rates = [float((mine[m] == want[a:b][m]).mean()) for m in (moved[a:b] > 0, moved[a:b] == 0) if m.any()]
        return sum(rates)/len(rates), int(moved[a:b].sum())
    trial = imitate(x[:cut], held[:cut], gain[:cut], want[:cut], weight[:cut], seed, 900)
    same, asked = like(trial, cut, len(rows))
    final = imitate(x, held, gain, want, weight, seed, 900)
    buys = sum(s == 'BUY' for *_, s in trades)
    return final, dict(days=len(rows), trades=len(trades), buys=buys, sells=len(trades)-buys, first=trades[0][0], last=trades[-1][0],
                       alike=round(same, 3), asked=asked, assets=len({k for _, k, _ in trades}))
