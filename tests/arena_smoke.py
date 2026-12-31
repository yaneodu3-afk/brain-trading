"""Disposable private server for the arena and circuit pages. Made-up prices and filings, no broker, no user data."""
from datetime import date
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import threading
from unittest.mock import patch

sys.path[:0]=[str(Path(__file__).resolve().parents[1]),str(Path(__file__).resolve().parent)]
from app import Handler,ThreadingHTTPServer
from engine import arena,assets,insiders,league,service,toss
from test_arena import prices

ITEMS={k:dict(kind=kind,name=name,rows=prices(520,i+1,start=date(2025,7,1),wobble=.03)) for i,(k,kind,name) in enumerate(
    [('KRW-BTC','btc','비트코인'),('KRW-ETH','alt','이더리움'),('KRW-DOGE','meme','도지코인'),('TLT','bond','미국 국채 20년 이상'),('NVDA','stock','엔비디아')])}
with tempfile.TemporaryDirectory() as folder, ThreadingHTTPServer(('127.0.0.1',0),Handler) as server, \
        patch('engine.demo.create',return_value=league.new_league(toss.trading_day())), patch.object(assets,'fetch',side_effect=AssertionError('network')), \
        patch.object(arena,'FLIES',48), patch.object(arena,'MINUTES',.25), \
        patch.object(assets.Assets,'catalog',lambda s,kinds:{k:(x['kind'],x['name']) for k,x in ITEMS.items() if x['kind'] in kinds}), \
        patch.object(assets.Assets,'days',lambda s,k,age=0:ITEMS[k]['rows']), \
        patch.object(assets.Assets,'now',lambda s,keys:{k:(ITEMS[k]['rows'][-1][1],'2027-12-31') for k in keys}), \
        patch.object(insiders,'SHARES',{'NVDA':'엔비디아'}), \
        patch.object(insiders.Insiders,'load',lambda s,keys,first,last=None:{k:[(r[0],'buy') for r in ITEMS[k]['rows'][70::9]] for k in keys}), \
        patch('engine.conversation.local_json',return_value=None), \
        patch.object(arena.Arena,'names',lambda s:{**{k:k for k in ITEMS},'BTC':'KRW-BTC'}), \
        patch.object(toss.Toss,'_send',side_effect=AssertionError('broker contact')) as broker:
    server.engine=app=service.Service(folder,toss.Toss({}))
    server.host='127.0.0.1:'+str(server.server_port)
    server.token='arena-ui-offline-test'
    threading.Thread(target=server.serve_forever,daemon=True).start()
    threading.Thread(target=app.arena.pump,daemon=True).start()
    rows=['날짜,종목,구분']+[f"{ITEMS['KRW-BTC']['rows'][i][0]},{k},{'매수' if n%2 else '매도'}" for k in ('KRW-BTC','KRW-ETH') for n,i in enumerate(range(70,500,18),1)]
    csv=Path(folder)/'내 거래.csv'
    csv.write_text('\n'.join(rows),encoding='cp949')
    try:
        subprocess.run(['node',f"tests/{os.environ.get('PAGE','arena')}_ui.cjs"],env=dict(os.environ,ARENA_ROOT='http://'+server.host,ARENA_FILE=str(csv)),check=True)
        broker.assert_not_called()
        assert not app.read('toss')['orders'] and not app.read(arena.MODE)
    finally:
        server.shutdown()
        app.close()
