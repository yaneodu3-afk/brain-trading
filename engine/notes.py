"""Read a person's own investing notes on this Mac. Text is data: it is matched, never executed or sent anywhere."""
import base64
import csv
import hashlib
import html
import io
import re
import zipfile
from datetime import date

KINDS = ('.txt', '.md', '.markdown', '.csv', '.html', '.htm')
MAX_TEXT = 1_500_000
MAX_FILES = 300

STYLE = ['추세', '가치', '방어', '실적']
STYLES = [
    r'추세|모멘텀|돌파|신고가|상승세|눌림목|골든\s?크로스|정배열|주도주|급등|추격|momentum|breakout',
    r'저평가|적정\s?가|적정주가|안전마진|가치투자|내재가치|밸류에이션|싸게|저렴|(?<![A-Za-z])PER(?![A-Za-z])|(?<![A-Za-z])PBR(?![A-Za-z])|undervalued|valuation',
    r'손절|리스크|위험\s?관리|분산|변동성|현금\s?비중|방어|원금|(?<![A-Za-z])MDD(?![A-Za-z])|안정적|잃지|stop[- ]?loss',
    r'실적|매출|영업\s?이익|순이익|(?<![A-Za-z])ROE(?![A-Za-z])|성장률|현금흐름|해자|경쟁력|재무|펀더멘[탈털]|earnings|fundamental',
]
# Index in the 25-value network input. See watch.INPUTS.
SIGHT = [
    ('RSI', r'(?<![A-Za-z])RSI(?![A-Za-z])|과매수|과매도', [11]), ('거래량', r'거래량|거래대금|수급|volume', [8]),
    ('이동평균', r'이동평균|이평|\d+일선|정배열|역배열|골든\s?크로스|데드\s?크로스', [9, 10]),
    ('고점 대비 위치', r'신고가|고점\s?대비|전고점|52주', [12]), ('단기 등락', r'단타|스캘핑|데이\s?트레이딩|스윙|단기', [0, 1, 2]),
    ('장기 추세', r'장기\s?(?:투자|보유|추세)|장투|몇\s?년', [3, 4, 5]), ('변동성', r'변동성|출렁|급등락', [6, 7]),
    ('이익 대비 가격', r'(?<![A-Za-z])PER(?![A-Za-z])|이익\s?대비', [13]), ('자산 대비 가격', r'(?<![A-Za-z])PBR(?![A-Za-z])|청산가치', [14]), ('ROE', r'(?<![A-Za-z])ROE(?![A-Za-z])|자본\s?수익', [16]),
    ('매출 성장', r'매출', [19]), ('순이익 성장', r'순이익|영업\s?이익|실적', [20]),
]
OMIT = r'(?:안|못)\s?(?:보|확인|지키|했|하고|해서)|없이|무시|소홀|않고|놓쳤|놓침'
AVOID = r'하지\s?말|말자|말\s?것|금지|피하|피한|피할|자제|안\s?(?:한다|산다|산|함|하기)|않는다|않기|줄이|후회|실수|실패|뇌동|물렸|물림|손실'
DATE = re.compile(r'(?<!\d)(20\d\d|\d\d)\s?[-./년]\s?(\d{1,2})\s?[-./월]\s?(\d{1,2})(?:일)?(?!\d)')


class NoteError(ValueError):
    pass


def decode(raw):
    if raw.startswith((b'\xff\xfe', b'\xfe\xff')):
        return raw.decode('utf-16', 'replace')
    try:
        return raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        return raw.decode('cp949', 'replace')


def plain(name, raw):
    text = decode(raw).replace('\0', '')
    low = name.lower()
    if low.endswith(('.html', '.htm')):
        text = re.sub(r'(?is)<(script|style|head)\b.*?</\1\s*>', ' ', text)
        text = html.unescape(re.sub(r'<[^>]+>', ' ', re.sub(r'(?i)<(?:br|/p|/li|/h\d|/tr|/div)\b[^>]*>', '\n', text)))
    if low.endswith('.csv'):
        return table(text)
    return text


def table(text):
    """A Notion database export becomes one line per row, with its column names kept."""
    try:
        rows = list(csv.reader(io.StringIO(text)))[:5000]
    except csv.Error:
        return text
    if len(rows) < 2:
        return text
    head = [h.strip() for h in rows[0]]
    return '\n'.join(' · '.join(f'{h}: {v.strip()}' for h, v in zip(head, row) if v.strip()) for row in rows[1:])


def unzip(raw, depth=0):
    out, total = [], 0
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            entries = [i for i in z.infolist() if not i.is_dir() and '__MACOSX' not in i.filename]
            if len(entries) > MAX_FILES*3:
                raise NoteError('압축 파일에 든 파일이 너무 많습니다.')
            for i in entries:
                low = i.filename.lower()
                nested = low.endswith('.zip') and depth == 0
                if not (low.endswith(KINDS) or nested) or i.flag_bits & 1:
                    continue
                room = 24_000_000-total
                with z.open(i) as f:
                    data = f.read(room+1)
                if len(data) > room:
                    raise NoteError('압축을 풀면 용량이 너무 큽니다. 나눠서 올려 주세요.')
                total += len(data)
                if nested:
                    out += unzip(data, 1)
                else:
                    out.append(plain(i.filename, data))
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, EOFError):
        raise NoteError('압축 파일을 열지 못했습니다.') from None
    return out[:MAX_FILES]


def gather(text, files):
    if not isinstance(text, str) or not isinstance(files, list) or len(files) > 30:
        raise NoteError('붙여 넣은 내용과 파일 수를 확인하세요.')
    parts = [text]
    for f in files:
        if not isinstance(f, dict) or set(f) != {'name', 'data'} or not all(isinstance(v, str) for v in f.values()):
            raise NoteError('파일 형식을 확인하세요.')
        try:
            raw = base64.b64decode(f['data'], validate=True)
        except ValueError:
            raise NoteError('파일을 읽지 못했습니다.') from None
        low = f['name'].lower()
        if low.endswith('.zip'):
            parts += unzip(raw)
        elif low.endswith(KINDS):
            parts.append(plain(low, raw))
        else:
            raise NoteError('txt, md, csv, html 파일과 노션에서 내보낸 zip을 넣을 수 있습니다. PDF나 워드는 글을 복사해 붙여 넣어 주세요.')
    whole = '\n'.join(parts)
    if len(whole) > MAX_TEXT:
        raise NoteError('기록이 너무 깁니다. 150만 자 이내로 나눠서 넣어 주세요.')
    if len(whole.strip()) < 20:
        raise NoteError('투자 기록을 20자 이상 넣어 주세요.')
    return whole


def sentences(text):
    out = []
    for line in text.splitlines():
        line = re.sub(r'^\s*(?:(?:[>#*\-•·☐☑✅]+|\d{1,2}[.)]|\[[ xX]\])\s+)+', '', line)
        for s in re.split(r'(?<=[.!?。])\s+|(?<=[다요음함임])\.\s*', re.sub(r'\*\*|__|`', '', line)):
            s = ' '.join(s.split())
            if 5 <= len(s):
                out.append(s[:400])
    return out[:20000]


def direction(s):
    """'실적을 안 보고 샀다가 손실' teaches the opposite of '급등주 추격은 하지 말자'."""
    if re.search(OMIT, s):
        return 1
    return -1 if re.search(AVOID, s) else 1


def number(s, pattern, lo, hi, pick=1):
    m = re.search(pattern, s, re.I)
    if not m:
        return None
    v = float(m[pick])
    return v if lo <= v <= hi else None


def rules(s):
    """Only numbers with an unmistakable unit and subject. A date or a price must never become a rule."""
    out = {}
    def put(key, v):
        if v is not None:
            out[key] = v
    if re.search('손절', s):
        put('stop', number(s, r'손절[^.%\d]{0,14}[-−–]?\s?(\d{1,2}(?:\.\d)?)\s?%', 1, 50) or
            number(s, r'[-−–]?\s?(\d{1,2}(?:\.\d)?)\s?%[^.%\d]{0,14}손절', 1, 50))
    if re.search(r'익절|수익\s?실현|목표\s?수익', s):
        put('take', number(s, r'(?:익절|수익\s?실현|목표\s?수익률?)[^.%\d]{0,14}\+?\s?(\d{1,3}(?:\.\d)?)\s?%', 2, 300) or
            number(s, r'\+?\s?(\d{1,3}(?:\.\d)?)\s?%[^.%\d]{0,14}(?:익절|수익\s?실현)', 2, 300))
    put('position', number(s, r'(?:종목당|한\s?종목(?:에|당)?|종목별)[^.%\d]{0,16}(\d{1,3})\s?%', 2, 100))
    put('cash', number(s, r'현금[^.%\d]{0,12}(\d{1,2})\s?%', 1, 95))
    if 'RSI' in s.upper():
        put('rsiBuy', number(s, r'RSI[^.\d]{0,12}(?:\d+일\s?)?(\d{2})\s?(?:이하|밑|아래|미만)', 10, 60))
        put('rsiSell', number(s, r'RSI[^.\d]{0,12}(?:\d+일\s?)?(\d{2})\s?(?:이상|위|넘|초과)', 55, 95))
    v = number(s, r'거래량[^.\d]{0,18}(\d{3})\s?%', 110, 900)
    put('volume', v/100 if v else number(s, r'거래량[^.\d]{0,18}(\d(?:\.\d)?)\s?배', 1.1, 9))
    put('slots', number(s, r'(?:보유\s?)?종목\s?(?:수)?(?:은|는|을|를)?\s?(?:최대\s?)?(\d{1,2})\s?개', 1, 10) or number(s, r'(\d{1,2})\s?개?\s?종목(?:만|\s?이내|\s?이하|까지|으로)', 1, 10))
    if '분할' in s:
        put('split', number(s, r'(\d)\s?(?:회|번|차례)', 2, 5) or number(s, r'분할[^.\d]{0,8}(\d)', 2, 5))
    if re.search(r'단타|데이\s?트레이딩|스캘핑', s):
        out['pace'] = 1
    elif '스윙' in s:
        out['pace'] = 5
    elif re.search(r'장기\s?(?:투자|보유)|장투', s):
        out['pace'] = 20
    if direction(s) < 0:
        # '단타는 하지 말자' is not a plan to day-trade. Numeric limits still hold.
        out.pop('pace', None)
    return out


def day_of(s):
    m = DATE.search(s)
    if not m:
        return None
    try:
        y = int(m[1])
        d = date(y if y > 99 else 2000+y, int(m[2]), int(m[3]))
        return d.isoformat() if date(2015, 1, 1) <= d <= date.today() else None
    except ValueError:
        return None


def trade(s, find):
    """One dated line naming one company and a side."""
    when = day_of(s)
    if not when:
        return None
    names = find(s)
    buy, sell = re.search(r'매수|샀|진입|\bbuy\b', s, re.I), re.search(r'매도|팔았|청산|익절|손절|\bsell\b', s, re.I)
    if len(names) != 1 or not (buy or sell):
        return None
    m = re.search(r'(?:수익률|손익률|수익|손실|결과)[^.%\d+\-−]{0,8}([+\-−]?)\s?(\d{1,3}(?:\.\d{1,2})?)\s?%', s) or \
        re.search(r'([+\-−])\s?(\d{1,3}(?:\.\d{1,2})?)\s?%', s)
    result = None
    if m and float(m[2]) <= 300:
        lost = m[1] in ('-', '−') or (not m[1] and re.search('손실', m[0]))
        result = float(m[2])/100*(-1 if lost else 1)
    return dict(day=when, symbol=names[0], side='SELL' if sell and not (buy and result is None) else 'BUY', result=result)


def read(text, find):
    """Sentences that carry evidence, plus dated trades. Everything else is dropped here."""
    evidence, trades, seen = [], [], set()
    lines = sentences(text)
    for s in lines:
        t = trade(s, find)
        if t and t not in trades and len(trades) < 400:
            trades.append(t)
        style = [i for i, p in enumerate(STYLES) if re.search(p, s, re.I)]
        sight = [i for i, (_, p, _) in enumerate(SIGHT) if re.search(p, s, re.I)]
        found = rules(s)
        if not (style or sight or found) or s in seen:
            continue
        seen.add(s)
        evidence.append(dict(id=hashlib.sha1(s.encode()).hexdigest()[:12], text=s[:160], style=style, sight=sight, rules=found,
                             sign=direction(s), strength=2 if re.search(r'원칙|반드시|항상|절대|꼭|중요', s) else 1))
    # Principles first, then sentences that carry the most information.
    evidence.sort(key=lambda e: (-e['strength'], -len(e['rules']), -len(e['style'])-len(e['sight'])))
    return dict(evidence=evidence[:400], trades=trades, lines=len(lines), chars=len(text))
