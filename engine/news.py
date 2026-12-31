"""Syndicated text, public metadata and allowlisted public issuer releases."""
import hashlib
import html
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone,timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit, urlencode
from xml.etree import ElementTree as XML

from .sources import Client,Unavailable
from . import edition, reader, watch

DOMAINS={'CNBC':'cnbc.com','WSJ':'wsj.com','Seeking Alpha':'seekingalpha.com',
         'Investing.com':'investing.com','TipRanks':'tipranks.com','Finviz':'finviz.com'}
IR={'NVDA':'https://nvidianews.nvidia.com/releases.xml','AAPL':'https://www.apple.com/newsroom/rss-feed.rss',
    '005930':'https://news.samsung.com/kr/feed','MSFT':'https://blogs.microsoft.com/feed/'}
LABELS={'LLY':'Eli Lilly','NVDA':'Nvidia','AAPL':'Apple','MSFT':'Microsoft','AMZN':'Amazon','TSLA':'Tesla','GOOGL':'Alphabet',
        'META':'Meta Platforms','005930':'삼성전자','000660':'SK하이닉스','035420':'네이버','005380':'현대차'}
ENGLISH={'005930':'Samsung Electronics','000660':'SK hynix','005380':'Hyundai Motor','035420':'Naver',
         '035720':'Kakao','051910':'LG Chem','373220':'LG Energy Solution','000270':'Kia Motors'}
PHOTO_HOSTS=('images.wsj.net','iprsoftwaremedia.com','img.kr.news.samsung.com','www.apple.com',
             'content-media.investing.com','static.seekingalpha.com','image.cnbcfm.com','i0.wp.com')
RISK=re.compile(r'cash (?:crunch|burn|shortfall|squeeze|crisis)|liquidity (?:risk|crisis|shortfall|concerns?|crunch)|'
                r'going concern|(?:debt|loan|bond) default|miss(?:es|ed) (?:debt|interest) payment|insolven|bankrupt|'
                r'(?:negative|plunging) (?:free )?cash flow|(?:free )?cash flow (?:plunges|turns negative|collapses)|'
                r'유동성\s*(?:위기|위험|부족|악화)|자금난|현금\s*(?:고갈|부족|소진)|현금흐름\s*(?:악화|적자|급감)|부도|상환\s*불이행|회생절차|파산\s*신청|계속기업.{0,12}불확실',re.I)
NEGATED=re.compile(r'\b(?:avoid(?:s|ed)?|avert(?:s|ed)?|no|not|without|denies|rules out|resolved|debunked|refutes)\b|해소|모면|벗어|부인|사실무근|(?:위기|우려|위험|부족|문제).{0,6}없|아니다',re.I)
OTHER=re.compile(r'\b(?:suppliers?|partners?|customers?|clients?|competitors?|rivals?|vendors?|contractors?|lenders?|investors?|buyers?)\b|협력사|납품사|공급사|경쟁사|고객사|거래처|협력업체|투자사|자회사',re.I)
URGENT=re.compile(r'\bbreaking\b|trading halt|files for bankruptcy|resigns|fraud charges|delist|긴급|속보|거래\s*정지|상장폐지|사임|횡령',re.I)
IMPORTANT=re.compile(r'earnings|guidance|profit|revenue|merger|acqui[rs]|downgrade|upgrade|dividend|buyback|forecast|'
                     r'outlook|tariff|lawsuit|investigat|chips? ban|유상증자|실적|잠정|영업이익|매출|합병|인수|수주|배당|자사주|전망|규제|공급계약',re.I)


def plain(value):
    value=html.unescape(value or '')
    return ' '.join(html.unescape(re.sub(r'<[^>]+>',' ',value)).split())


def when(value):
    try:
        dt=parsedate_to_datetime(value)
    except (TypeError,ValueError,OverflowError):
        dt=datetime.fromisoformat(value.replace('Z','+00:00'))
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def alert(title,summary=''):
    body=title+' '+summary
    hit=RISK.search(body)
    risk=hit.group(0) if hit and not NEGATED.search(body[max(0,hit.start()-45):hit.end()+35]) else ''
    rank=2 if risk or URGENT.search(title) else 1 if IMPORTANT.search(body) else 0
    return rank,risk


def attributed(title,summary,phrase,key,name):
    """Require a nearby and explicit corporate subject before using an alert for a sale."""
    if not phrase:
        return False
    body=title+'\n'+summary
    for sentence in re.split(r'[.!?。\n]',body):
        place=sentence.casefold().find(phrase.casefold())
        if place<0 or NEGATED.search(sentence) or OTHER.search(sentence):
            continue
        if re.search(r'\b(?:if|could|would|may|might|rumou?rs?)\b|가정|가능성|루머|만약',sentence,re.I):
            continue
        before=sentence[max(0,place-72):place]
        for label in terms(key,name):
            pattern=re.escape(label)
            if label.isascii():
                pattern=r'(?<![A-Za-z0-9])'+pattern+r'(?![A-Za-z0-9])'
            if re.search(pattern,before,re.I if len(label)>2 else 0):
                return True
    return False


def photo(node):
    for child in node.iter():
        attr=child.attrib
        if child.tag.split('}')[-1] not in ('thumbnail','content','enclosure','link','image'):
            continue
        url=attr.get('url') or (attr.get('href') if attr.get('rel')=='enclosure' else None)
        if url:
            parts=urlsplit(url)
            if parts.scheme=='https' and parts.hostname in PHOTO_HOSTS and not parts.username:
                return url[:1500]
    return ''


def terms(key,name):
    label=LABELS.get(key) or re.split(r'\s+(?:inc\.?|corp\.?|corporation|ltd\.?|company|plc)\b',name,flags=re.I)[0].strip(', ')
    return list(dict.fromkeys([key,*([ENGLISH[key]] if key in ENGLISH else []),label or key]))


def parse(raw,source,key,name,now,targeted=False,aggregated=False):
    if b'<!ENTITY' in raw:
        raise Unavailable('피드 형식 확인 필요')
    root=XML.fromstring(raw)
    if root.tag.split('}')[-1] not in ('rss','feed','RDF'):
        raise Unavailable('피드 미제공')
    hits=[]
    for node in root.findall('.//{*}item') or root.findall('{*}entry'):
        tags={x.tag.split('}')[-1]:x.text or '' for x in node if x.text and x.text.strip()}
        title=plain(tags.get('title'))[:320]
        try:
            dt=when(tags.get('pubDate') or tags.get('published') or tags.get('updated') or '')
        except (ValueError,OverflowError):
            continue
        if not title or not timedelta(0)<=now-dt<=timedelta(days=30):
            continue
        if aggregated:
            publisher=node.find('{*}source')
            if publisher is None:
                continue
            host=urlsplit(publisher.get('url','')).hostname or ''
            domain=DOMAINS[source]
            if host!=domain and not host.endswith('.'+domain):
                continue
            title=title.removesuffix(' - '+plain(publisher.text))
        full='' if aggregated else plain(tags.get('encoded') or tags.get('content'))
        intro='' if aggregated else plain(tags.get('description') or tags.get('summary'))
        summary=(full if len(full)>len(intro) else intro)[:100000]
        page=''
        if source=='기업 IR' and not aggregated:
            for url in [tags.get('link'),*[x.get('href') for x in node.findall('{*}link') if x.get('rel') in (None,'alternate')]]:
                if reader.permitted(url):
                    page=url
                    break
        if summary.lower().strip(' .')==title.lower().strip(' .'):
            summary=''
        if key=='AAPL' and re.search(r'Apple (?:Rush|Hospitality|Bank|REIT)|Big Apple',title,re.I) and 'AAPL' not in title:
            continue
        if aggregated and re.search(r'\b(?:options chain|financials - the wall street|historical data|stock quote|stock price today)\b',title,re.I):
            continue
        if not targeted and not any(re.search((r'(?<![A-Za-z0-9])'+re.escape(t)+r'(?![A-Za-z0-9])')
                if t.isascii() else re.escape(t),title+' '+summary,re.I if len(t)>2 else 0) for t in terms(key,name)):
            continue
        rank,risk=alert(title,summary)
        hits.append(dict(source=source,title=title,text=summary,date=dt.isoformat(timespec='seconds'),
                         image=photo(node),rank=rank,risk=risk,page=page,
                         kind='기업 원문' if page else '피드 본문' if len(full)>550 else '공개 요약' if summary else '제목'))
    return hits


if edition.PUBLIC:
    DOMAINS.pop('Seeking Alpha')


def retrieve(c,source,key,name,now):
    primary={'WSJ':'https://feeds.content.dowjones.io/public/rss/RSSMarketsMain',
             'CNBC':'https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=100003114',
             'Investing.com':'https://www.investing.com/rss/news_25.rss',
             '기업 IR':IR.get(key)}
    if not key.isdigit() and not edition.PUBLIC:
        primary['Seeking Alpha']=f'https://seekingalpha.com/api/sa/combined/{key}.xml'
    rows=[]
    success=False
    if source=='기업 IR' and key in reader.RELEASES:
        try:
            for url,stamp,title,intro in reader.release_cards(c,key,now):
                rank,risk=alert(title,intro)
                rows.append(dict(source=source,title=title,text=intro,date=stamp,image='',rank=rank,risk=risk,
                                 page=url,kind='기업 원문'))
            success=bool(rows)
        except (ValueError,Unavailable):
            pass
    if primary.get(source):
        try:
            watch.emit('news', source+' · '+name, '기업의 자금 조달과 현금흐름을 위협할 소식이 있는지 피드를 조회합니다.', source=source, state='start')
            rows=parse(c.get(primary[source],4_000_000),source,key,name,now,source in ('기업 IR','Seeking Alpha'))
            success=True
        except Exception:
            pass
    if source in DOMAINS and len(rows)<5:
        subject=terms(key,name)[-1].replace('"','')
        language='ko' if key.isdigit() and source=='Investing.com' else 'en-US'
        if language=='en-US' and not subject.isascii():
            subject=ENGLISH.get(key,name)
        param={'q':f'"{subject}" site:{DOMAINS[source]} when:30d','hl':language,
               'gl':'KR' if language=='ko' else 'US','ceid':'KR:ko' if language=='ko' else 'US:en'}
        try:
            watch.emit('news',param['q'],'최근 30일 보도를 추가 검색해 해당 기업의 현금흐름 위험과 보도 범위를 확인합니다.',source=source,state='start')
            raw=c.get('https://news.google.com/rss/search?'+urlencode(param),2_500_000)
            rows.extend(parse(raw,source,key,name,now,False,True))
            success=True
        except Exception:
            pass
    found=sorted(rows,key=lambda r:(bool(r['risk']),r['rank']==2,r['date']),reverse=True)[:18]
    if primary.get(source) or source in DOMAINS or success:
        watch.emit('news',source+' · '+name,'기업명이 일치하는 기사에서 유동성 위험 표현을 찾습니다.',
                   f'관련 자료 {len(found)}건' if success else '조회 실패 · 판단 자료에서 제외',source=source,
                   titles=[[r['title'][:160],str(r.get('date',''))[:10],(r.get('risk') or '')[:60]] for r in found[:4]],
                   state='ok' if success else 'wait')
    return found,success


def collect(cache,stock,now,additional=()):
    key,name=stock['symbol'],stock['name']
    now=now.astimezone(timezone.utc)
    sources=['기업 IR',*DOMAINS]
    def get(source):
        return retrieve(Client(cache,{}),source,key,name,now)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results=list(pool.map(watch.worker(get),sources))
    reports=stock.get('dossier',{}).get('sources',[])
    rows=list(additional)
    for x in reports:
        stamp=when(x['date'])
        if timedelta(0)<=now-stamp<=timedelta(days=30):
            rank,risk=alert(x['title'])
            rows.append(dict(source='기업 IR',date=stamp.isoformat(),title=name+' · '+x['title'],
                         text='',image='',rank=rank,risk=risk,filing=True))
    status={r['source']:'확인' for r in additional}
    for source,(items,ok) in zip(sources,results):
        rows+=items
        status[source]='확인' if items else ('관련 기사 없음' if ok else '연결 대기')
    if any(row.get('filing') for row in rows) and status['기업 IR']!='확인':
        status['기업 IR']='공시 확인'
    unique={}
    for r in rows:
        norm=re.sub(r'[\W_]+','',r['title'].lower())
        def strength(item):
            return bool(item.get('page')),len(item['text'])
        if norm and (norm not in unique or strength(unique[norm])<strength(r)):
            r['id']=hashlib.sha256((key+norm).encode()).hexdigest()[:14]
            unique[norm]=r
    items=sorted(unique.values(),key=lambda r:(r['rank']==2,bool(r.get('page') or r.get('kind')=='피드 본문'),r['date'],r['rank']),reverse=True)
    # The classifier is a warning screen, not a claim that the world is free of risk.
    recent=[r for r in items if now-when(r['date'])<=timedelta(days=7)]
    flags=[r for r in items if r['risk']]
    for r in flags:
        r['attributed']=attributed(r['title'],r['text'],r['risk'],key,name)
    risks=[r for r in flags if r['attributed']]
    coverage=len({r['source'] for r in recent if not r.get('filing')})
    complete=coverage>=2 and any(r['text'] for r in recent)
    return dict(revision=2,items=items,sources=status,coverage=coverage,checked=now.isoformat(timespec='seconds'),
                risk='위험 감지' if risks else '주체 확인 필요' if flags else '미감지' if complete else '판단 자료 부족',
                evidence=[dict(title=r['title'],id=r['id'],date=r['date'],source=r['source'],phrase=r['risk'],
                               attributed=r['attributed']) for r in (risks or flags)[:5]])

