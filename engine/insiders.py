"""When company insiders bought or sold on the open market, by the day the filing became public.

Finviz shows the same SEC Form 4 filings but does not let programs search them, and SEC asks for a person's address. This reads the public
copy that ZipLime keeps on Hugging Face (Apache-2.0): https://huggingface.co/datasets/ZipLime/insider-trading
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
import json
import os
import re
import tempfile
import threading
import time

from . import sources
from .market import MarketError

SET = 'ZipLime/insider-trading'
FOLDER = 'data/features/knowledge_year='
LEAST = 10_000      # dollars in one day; smaller ones are mostly automatic plans
ONE = threading.Lock()
# US shares with the most insider purchase days over $100,000 in 2022-2024 among those trading $50 million a day or more.
# Picked on filings and trading value only. How their prices went was not looked at.
SHARES = dict(PBF='PBF 에너지', SOFI='소파이', KDP='큐리그 닥터페퍼', COIN='코인베이스', ET='에너지 트랜스퍼', OXY='옥시덴털', DUOL='듀오링고',
              VFC='VF 코퍼레이션', INTC='인텔', CVNA='카바나', CROX='크록스', WSC='윌스콧')


class Insiders:
    def __init__(self, cache):
        self.cache = Path(cache)
        self.folder = self.cache/'insiders'

    def _fresh(self, path, year):
        try:
            age = time.time()-path.stat().st_mtime
        except OSError:
            return False
        return age < (12*3600 if year >= date.today().year else 30*86400)

    def _year(self, year):
        """One year of filings, cut down to the days with a real purchase or sale."""
        import polars as pl
        path = self.folder/f'{year}.parquet'
        if self._fresh(path, year):
            return path
        client = sources.Client(self.cache, {})
        listing = json.loads(client.get(f'https://huggingface.co/api/datasets/{SET}/tree/main/{FOLDER}{year}'))
        names = [x['path'] for x in listing if re.fullmatch(re.escape(FOLDER)+r'20\d\d/part-\d{3}\.parquet', x['path'])]
        if not 1 <= len(names) <= 60:
            raise sources.Unavailable('자료 목록 오류')

        def part(name):
            raw = sources.Client(self.cache, {}).get(f'https://huggingface.co/datasets/{SET}/resolve/main/{name}', 20_000_000)
            if not (raw.startswith(b'PAR1') and raw.endswith(b'PAR1')):
                raise sources.Unavailable('공개 데이터 형식 오류')
            return pl.read_parquet(raw, columns=['ticker', 'knowledge_day', 'buy_notional_usd', 'sell_notional_usd', 'is_cluster_buy'])
        with ThreadPoolExecutor(4) as pool:
            frame = pl.concat(list(pool.map(part, names)))
        frame = (frame.drop_nulls(['ticker', 'knowledge_day'])
                 .select('ticker', pl.col('knowledge_day').cast(pl.String).alias('day'), (pl.col('buy_notional_usd') >= LEAST).fill_null(False).alias('buy'),
                         (pl.col('sell_notional_usd') >= LEAST).fill_null(False).alias('sell'), pl.col('is_cluster_buy').fill_null(False).alias('many'))
                 .filter(pl.col('buy') | pl.col('sell')))
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        with tempfile.NamedTemporaryFile(dir=self.folder, delete=False) as tmp:
            frame.write_parquet(tmp.name)
        os.replace(tmp.name, path)
        return path

    def load(self, tickers, first, last=None):
        """{ticker: [(day it became public, 'buy' | 'sell' | 'cluster'), ...]} from the year of `first` on."""
        import polars as pl
        out = {t: [] for t in tickers}
        if not out:
            return out
        frames = []
        with ONE:
            for year in range(int(first[:4]), (int(last[:4]) if last else date.today().year)+1):
                path = self.folder/f'{year}.parquet'
                try:
                    path = self._year(year)
                except Exception:
                    # An older copy still tells the truth about the days it covers, for a week.
                    if not path.is_file() or time.time()-path.stat().st_mtime > 7*86400 and year >= date.today().year:
                        raise MarketError('내부자 공시를 받지 못했습니다. 인터넷 연결을 확인하고 다시 누르세요.') from None
                frames.append(pl.scan_parquet(path).filter(pl.col('ticker').is_in(list(out))).collect())
        for ticker, day, buy, sell, many in pl.concat(frames).sort('day').iter_rows():
            for on, what in ((buy, 'buy'), (sell, 'sell'), (buy and many, 'cluster')):
                if on:
                    out[ticker].append((day, what))
        return out
