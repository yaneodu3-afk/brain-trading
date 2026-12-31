"""Read-only research clients. No account, order or browser credentials."""
import hashlib
import io
import json
import os
import re
import ssl
import tempfile
import time
import zipfile
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from . import usage
from urllib.request import build_opener, Request, HTTPSHandler, HTTPRedirectHandler

HF='https://huggingface.co/datasets/eddmpython/dartlab-data'
FMP='https://financialmodelingprep.com/stable/'
DART='https://opendart.fss.or.kr/api/'


class Unavailable(Exception):
    pass


def settings(path):
    keys=('DART_API_KEY','FMP_API_KEY')
    values={}
    if path.exists() and not path.stat().st_mode & 0o077:
        for line in path.read_text().splitlines():
            k,sep,v=line.partition('=')
            if sep and k.strip() in keys:
                values[k.strip()]=v.strip().strip("\"'")
    return {k:os.environ.get(k) or values.get(k,'') for k in keys}


class Redirects(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        host=urlsplit(newurl)
        if (urlsplit(req.full_url).hostname!='huggingface.co' or host.scheme!='https'
            or not (host.hostname=='huggingface.co' or (host.hostname or '').endswith(('.hf.co','.huggingface.co')))):
            raise Unavailable('허용되지 않은 경로')
        return super().redirect_request(req,fp,code,msg,headers,newurl)


class Client:
    def __init__(self,folder,keys):
        self.folder=Path(folder)
        self.folder.mkdir(mode=0o700,parents=True,exist_ok=True)
        self.keys=keys
        self.sec=self.prices=None   # The seven-day and practice books attach SEC filings and closing prices.
        self.errors=[]
        self.last=0

    def get(self,url,limit=12_000_000):
        usage.record(usage.provider(url))
        time.sleep(max(0,.22-(time.monotonic()-self.last)))
        self.last=time.monotonic()
        try:
            import certifi
            ctx=ssl.create_default_context(cafile=certifi.where())
            opener=build_opener(Redirects(),HTTPSHandler(context=ctx))
            headers={} if urlsplit(url).hostname=='fred.stlouisfed.org' else {'User-Agent':'AdamSmithEngine/1.1'}
            with opener.open(Request(url,headers=headers),timeout=18) as res:
                raw=res.read(limit+1)
                if len(raw)>limit:
                    raise Unavailable('자료 크기 초과')
                return raw
        except HTTPError as exc:
            raise Unavailable(f'HTTP {exc.code}') from None
        except ImportError:
            raise Unavailable('설치 파일로 다시 실행하세요.') from None
        except Exception:
            raise Unavailable('자료 연결 실패') from None

    def table(self,name,field=None,match=None,fields=None):
        """The cache contains only public Parquet, never authenticated responses."""
        import polars as pl
        if not re.fullmatch(r'[A-Za-z0-9_./-]+',name) or '..' in name:
            raise Unavailable('자료 경로 오류')
        fn=self.folder/(hashlib.sha256(name.encode()).hexdigest()+'.parquet')
        if not fn.exists() or time.time()-fn.stat().st_mtime>6*3600:
            raw=self.get(f'{HF}/resolve/main/{name}.parquet',65_000_000)
            if not (raw.startswith(b'PAR1') and raw.endswith(b'PAR1')):
                raise Unavailable('공개 데이터 형식 오류')
            with tempfile.NamedTemporaryFile(dir=self.folder,delete=False) as tmp:
                tmp.write(raw)
            os.replace(tmp.name,fn)
        frame=pl.scan_parquet(fn)
        if field:
            frame=frame.filter(pl.col(field)==match)
        if fields:
            frame=frame.select(fields)
        return frame.collect().to_dicts()

    def fmp(self,path,**query):
        key=self.keys.get('FMP_API_KEY')
        if not key:
            raise Unavailable('FMP 미연결')
        data=json.loads(self.get(FMP+path+'?'+urlencode(dict(query,apikey=key))))
        if not isinstance(data,list):
            raise Unavailable('접근 권한 또는 응답 확인 필요')
        return data

    def dart(self,path,**query):
        key=self.keys.get('DART_API_KEY')
        if not key:
            raise Unavailable('OpenDART 미연결')
        return self.get(DART+path+'?'+urlencode(dict(query,crtfc_key=key)))

    def document(self,receipt):
        with zipfile.ZipFile(io.BytesIO(self.dart('document.xml',rcept_no=receipt))) as z:
            files=[f for f in z.infolist() if f.filename.lower()==receipt+'.xml' and f.file_size<=8_000_000]
            if len(files)!=1:
                raise Unavailable('원문 대조 필요')
            raw=z.read(files[0])
            try:
                return raw.decode('utf-8')
            except UnicodeDecodeError:
                return raw.decode('cp949')

    def optional(self,label,fn,*args,**kwargs):
        try:
            return fn(*args,**kwargs)
        except Exception as exc:
            # A third-party exception can include a credential or a full request URL.
            msg=str(exc) if isinstance(exc,Unavailable) else '응답 형식 확인 필요'
            if len(self.errors)<18:
                self.errors.append(label+' · '+msg)
            return None
