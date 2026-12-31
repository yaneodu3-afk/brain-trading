"""Read publisher-supplied text and issuer releases only. No credentials or arbitrary URLs."""
from datetime import datetime,timedelta,timezone
from html.parser import HTMLParser
import html
import re
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from .sources import Unavailable

PR='https://www.prnewswire.com'
RELEASES={'LLY':'eli-lilly-and-company','ABBV':'abbvie','PFE':'pfizer-inc','AMGN':'amgen'}
PAGES={'blogs.nvidia.com':('/blog/',), 'nvidianews.nvidia.com':('/news/','/releases/'),
       'www.apple.com':('/newsroom/',), 'blogs.microsoft.com':('/blog/',),
       'news.samsung.com':('/kr/',), 'www.prnewswire.com':('/news-releases/',)}
VOID={'br','img','meta','link','hr','input','source','wbr','area','base','col','embed','track','param'}


def permitted(url):
    if not isinstance(url,str) or len(url)>1400 or not url.isascii() or re.search(r'[\x00-\x20\\]',url):
        return False
    try:
        p=urlsplit(url)
        return bool(p.scheme=='https' and p.netloc in PAGES and p.path.startswith(PAGES[p.netloc])
                    and not p.fragment and '..' not in p.path and not re.search('%2f|%2e',p.path,re.I))
    except ValueError:
        return False


def release_cards(c,key,now):
    if key not in RELEASES:
        return []
    page=c.get(PR+'/news/'+RELEASES[key]+'/',2_000_000).decode('utf-8','replace')
    results=[]
    for link,dt,title,intro in re.findall(
        r'<a\s+class="newsreleaseconsolidatelink[^"]*"\s+href="(/news-releases/[^"]+\.html)"[^>]*>'
        r'(?:(?!</a>).)*?<h3>\s*<small>([^<]+)</small>\s*(.*?)\s*</h3>\s*<p[^>]*>(.*?)</p>',page,re.S):
        try:
            stamp=datetime.strptime(dt.strip(),'%b %d, %Y, %H:%M ET').replace(tzinfo=ZoneInfo('America/New_York')).astimezone(timezone.utc)
        except ValueError:
            continue
        if not timedelta(0)<=now-stamp<=timedelta(days=30) or not permitted(PR+link):
            continue
        if key=='LLY' and not re.search(r'\b(lilly|LLY)\b',title+' '+intro,re.I):
            continue
        if re.search(r'\b(aprueba|pastilla|première|comunicado|medicamento|société|communiqué)\b',title,re.I):
            continue
        results.append((PR+link,stamp.isoformat(),html.unescape(title),html.unescape(intro)))
    return results


class Body(HTMLParser):
    def __init__(self):
        super().__init__()
        self.frames=[]
        self.chunks=[]
        self.parts=[]

    def flush(self):
        text=' '.join(''.join(self.chunks).split())
        self.chunks.clear()
        if text and (not self.parts or self.parts[-1]!=text):
            self.parts.append(text)

    def handle_starttag(self,name,attrs):
        if name=='br':
            self.chunks.append(' ')
        if name in VOID:
            return
        cls=set((dict(attrs).get('class') or '').split())
        _,enabled,skip=self.frames[-1] if self.frames else ('',False,False)
        area=bool(cls&{'release-body','entry-content','pagebody-copy','article-content',
                        'article__content','article-body','post-content','news-content','pressrelease-body','post-body'})
        skip=skip or name in ('script','style','nav','iframe','noscript','svg','form','footer','aside','button','template') or bool(cls&{'sharedaddy','social','related-posts','wp-caption-text'})
        if area or name in ('p','h2','h3','li'):
            self.flush()
        self.frames.append((name,area or enabled,skip))

    def handle_endtag(self,name):
        for j in range(len(self.frames)-1,-1,-1):
            if self.frames[j][0]==name:
                if name in ('p','div','h2','h3','li','section','tr'):
                    self.flush()
                if name in ('td','th'):
                    self.chunks.append(' ')
                del self.frames[j:]
                break

    def handle_data(self,data):
        if self.frames and self.frames[-1][1] and not self.frames[-1][2]:
            self.chunks.append(data)


def read_page(c,url):
    if not permitted(url):
        raise Unavailable('공개 본문 경로를 확인할 수 없습니다.')
    raw=c.get(url,5_000_000)
    parser=Body()
    parser.feed(raw.decode('utf8','replace'))
    parser.close()
    parser.flush()
    content='\n\n'.join(parser.parts)
    if len(content)<160 or len(content)>190_000:
        raise Unavailable('발행사 공개 본문을 확인할 수 없습니다.')
    return content

