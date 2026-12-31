"""Open-access discovery. Research questions are local, only fixed public search terms leave this Mac."""
from datetime import date
import json
import re
import xml.etree.ElementTree as ET
from urllib.parse import urlencode

from . import league, sources

REST = 'https://www.ebi.ac.uk/europepmc/webservices/rest/'
BUCKET = 'https://pmc-oa-opendata.s3.amazonaws.com/'
ID = re.compile(r'PMC[1-9]\d{3,8}')
MAX_XML = 4_000_000
TOPICS = {
    'entry': ('진입 시점', ('technical trading', 'relative strength index', 'trading rules'), 1),
    'trend': ('추세 전환', ('moving average', 'moving averages', 'trading rules'), 0),
    'flow': ('거래량 확인', ('on balance volume', 'trading volume', 'technical indicators'), 3),
    'risk': ('급락과 반등', ('momentum', 'trend following', 'reversal'), 2),
}


def question(book, past):
    """Revisit a problem only after exploring other available lines of inquiry."""
    rows = [s for s in book['stocks'].values() if s['symbol'] not in book.get('issues', {})
            and (s.get('analysis') or {}).get('tech')]
    candidates = {}
    for x in rows:
        a, name = x['analysis'], x['name']
        t = a['tech']
        if a.get('buy') and t['signal'] == '매도':
            candidates.setdefault('entry', f'{name}의 기업 분석은 매수 검토인데 차트는 매도예요. 진입 시점을 구분할 근거를 찾습니다.')
        if abs(t['returns'][2]) > .08:
            candidates.setdefault('risk', f"{name}의 20거래일 등락이 {t['returns'][2]:+.1%}예요. 추세 지속과 반전을 구분할 근거를 찾습니다.")
        if t['volume'] < 1:
            candidates.setdefault('flow', f"{name}의 거래량이 20일 평균의 {t['volume']:.2f}배예요. 거래량이 추세를 뒷받침하는지 살펴봅니다.")
    candidates['trend'] = '단기 가격 변화가 지속되는지 확인하려고 이동평균 교차 전략을 찾습니다.'
    candidates.setdefault('entry', '후보 종목의 단기 과열과 침체를 구분할 진입 조건을 찾습니다.')
    # Cover distinct questions, then rotate back to the most urgent one.
    topic = min(candidates, key=lambda t: (past.count(t), list(candidates).index(t)))
    label, words, style = TOPICS[topic]
    fly = max(league.alive(book), key=lambda f: f['weights'][style])
    return dict(topic=topic, label=label, words=list(words), why=candidates[topic], fly=fly['name'])


def search(client, words):
    terms = ' OR '.join('TITLE_ABS:"'+v+'"' for v in words)
    q = ('OPEN_ACCESS:Y AND IN_EPMC:Y AND LANG:eng AND '
         '(TITLE:"stock" OR TITLE:"trading" OR TITLE:"equity" OR TITLE:"NASDAQ") AND ('+terms+')')
    payload = json.loads(client.get(REST+'search?'+urlencode(dict(query=q, pageSize=20, format='json')), 350_000))
    found = {}
    for p in payload['resultList']['result'][:20]:
        key = p.get('pmcid', '')
        title = ' '.join((p.get('title') or '').split())
        kind = (p.get('pubType') or '').lower()
        if (not ID.fullmatch(key) or p.get('isOpenAccess') != 'Y' or p.get('inEPMC') != 'Y'
                or re.search('retract|withdraw|correction|preprint|erratum|editorial', kind+' '+title, re.I)
                or re.search('bitcoin|crypto|forex|currency|futures|medical|health|review', title, re.I)
                or not re.search(r'\b(stock|stocks|trading|nasdaq\w*|equities)\b', title, re.I)):
            continue
        try:
            when = date.fromisoformat(p['firstPublicationDate'])
            if when > date.today():
                continue
        except (ValueError, TypeError, KeyError):
            continue
        # Prefer empirical evaluations of explicit rules over price forecasting alone.
        score = sum(t in title.lower() for t in words) * 3
        score += 3*bool(re.search('technical trading rules?|vma trading|moving averages?',title,re.I))
        score += 2*bool(re.search('stock markets?|nasdaq|stock exchang',title,re.I))
        score += bool(re.search('performance|profitability|momentum|strateg',title,re.I))
        found[key] = dict(id=key, title=title[:360], date=when.isoformat(), rank=score,
                          doi=(p.get('doi') or '')[:120], authors=(p.get('authorString') or '')[:200],
                          journal=(p.get('journalTitle') or '')[:110])
    return sorted(found.values(), key=lambda x:-x['rank'])


def text(node):
    return ' '.join(''.join(node.itertext()).split()) if node is not None else ''


def parse(raw, paper):
    # Only JATS prose. No PDF scripts, entities, includes, external DTD, attachments or code execution.
    if len(raw) > MAX_XML or b'\0' in raw or re.search(br'<!ENTITY|<!DOCTYPE[^>]*\[',raw,re.I):
        raise ValueError('XML')
    doc = ET.fromstring(raw.decode('utf-8-sig'))
    meta = doc.find('front/article-meta')
    if (doc.tag != 'article' or doc.get('article-type') not in ('research-article','brief-report')
            or meta is None or doc.find('body') is None or doc.find('.//retracted-article') is not None
            or any('retract' in str(x.attrib).lower() for x in doc.iter('related-article'))):
        raise ValueError('본문 형식')
    ids = {x.get('pub-id-type'):text(x) for x in meta.findall('article-id')}
    if (ids.get('pmcid', 'PMC'+ids.get('pmc','')) != paper['id']
            or paper.get('doi') and ids.get('doi','').casefold() != paper['doi'].casefold()):
        raise ValueError('서지 정보')
    license_text = ET.tostring(meta.find('permissions'),encoding='unicode') if meta.find('permissions') is not None else ''
    license_match = re.search(r'creativecommons.org/(licenses/by(?:-sa)?|publicdomain/zero)/(\d\.\d)/',license_text)
    if not license_match:
        raise ValueError('공개 라이선스 미확인')
    lines = []
    def visit(node, title, depth=0):
        if depth>18:
            raise ValueError('절 구조')
        for child in node:
            if child.tag == 'sec':
                visit(child,text(child.find('title'))[:150] or title,depth+1)
            elif child.tag == 'p':
                # Remove tables, captions and formula markup from the signal evidence.
                def prose(el):
                    yield el.text or ''
                    for sub in el:
                        if sub.tag not in ('table-wrap','fig','disp-formula','inline-formula','code','supplementary-material'):
                            yield from prose(sub)
                        yield sub.tail or ''
                s = ' '.join(''.join(prose(child)).split())
                if s:
                    lines.append([title,s])
    visit(doc.find('body'),'본문')
    size = sum(len(x[1]) for x in lines)
    if len(lines) < 4 or not 600 <= size < 750_000:
        raise ValueError('본문 분량')
    return lines, 'https://'+license_match[0]


def download(client, paper):
    key = paper['id']
    if not ID.fullmatch(key):
        raise ValueError('PMCID')
    code = key+'.1'
    try:
        raw = client.get(f'{BUCKET}{code}/{code}.xml',MAX_XML)
    except sources.Unavailable:
        raw = client.get(REST+key+'/fullTextXML',MAX_XML)
    lines, license_url = parse(raw,paper)
    return raw, lines, license_url


def extract(lines):
    """Whitelist numeric signal definitions found in method prose, never execute downloaded instructions."""
    signals = {}
    specs = {
        'rsi': ('RSI 과매도', '급락 후 가격이 회복되는 구간을 찾기 위해', 1),
        'macd': ('MACD 전환', '가격의 단기 방향이 바뀌는 순간을 찾기 위해', 0),
        'obv': ('누적 거래량 전환', '가격 움직임에 거래량이 동반되는지 확인하기 위해', 3),
        'ma': ('이동평균 교차', '일시적인 반등과 지속되는 상승을 구분하기 위해', 0),
    }
    for i,(heading,s) in enumerate(lines):
        if re.search('references|literature review|background|related work',heading,re.I):
            continue
        if not re.search(r'\b(buy|buying|long position)\b',s,re.I) or re.search(r'\b(no|never|not|avoid) (?:a |to )?buy',s,re.I):
            continue
        if not re.search(r'\b(sell|selling|close|exit)\b',s,re.I):
            continue
        local = ' '.join(p for h,p in lines[max(0,i-6):i+7] if h==heading)
        def add(kind, params, rule, **details):
            title,reason,style = specs[kind]
            slug = kind+'-'+'-'.join(map(str,params))
            signals.setdefault(slug,dict(key=slug,kind=kind,title=title,reason=reason,style=style,
                                        params=list(params),rule=rule,section=heading,paragraph=i+1,**details))
        m = re.search(r'\bbuy\b.{0,145}?\bRSI\s*<\s*(\d{1,2})\b.{0,180}?\bsell\b.{0,150}?\bRSI\s*>\s*(\d{1,2})\b',s,re.I)
        if m:
            lo,hi = map(int,m.groups())
            period = re.search(r'(?:standard value for .?N1.? is |(\d\d?)[ -]day RSI\b)',local,re.I)
            n = re.search(r'standard value for .?N1.? is (\d{1,2})\b',local,re.I)
            span = int(n[1]) if n else int(period[1]) if period and period[1] else None
            if span and 3<=span<=60 and 5<=lo<=45 and 55<=hi<=95:
                add('rsi',[span,lo,hi], f'{span}일 RSI가 {lo} 미만이면 진입하고 {hi} 초과면 청산')
        if re.search(r'buy.{0,160}MACD crosses above.{0,35}signal line.{0,160}sell.{0,160}MACD crosses below',s,re.I):
            n = re.search(r'(\d+) days \(N1\), (\d+) days \(N2\) and (\d+) days \(N3\)',local,re.I)
            if n:
                a,b,c = map(int,n.groups())
                if 2<=a<b<=100 and 2<=c<=35:
                    add('macd',[a,b,c],f'MACD({a}·{b})가 {c}일 신호선을 상향 돌파하면 진입하고 하향 돌파하면 청산')
        if re.search(r'buy.{0,180}OBV (?:line )?crosses above.{0,35}EMA.{0,180}sell.{0,180}OBV (?:line )?crosses below',s,re.I):
            n = re.search(r'standard value for .?N1.? is (\d{1,2}) days',local,re.I)
            if n and 2<=int(n[1])<=60:
                add('obv',[int(n[1])],f'OBV가 {n[1]}일 지수이동평균을 상향 돌파하면 진입하고 하향 돌파하면 청산')
        if re.search(r'buy.{0,100}golden cross.{0,100}sell.{0,100}(?:dead|death) cross',s,re.I):
            window = ' '.join(p for _,p in lines[max(0,i-8):i+22])
            m = re.search(r'(\d{1,2})-day and (\d{1,3})-day (?:MAs|moving averages)\b',window,re.I)
            if m and 2<=int(m[1])<int(m[2])<=100:
                a,b = map(int,m.groups())
                add('ma',[a,b],f'{a}일선이 {b}일선을 상향 돌파하면 진입하고 하향 돌파하면 청산')
    return list(signals.values())[:6]
