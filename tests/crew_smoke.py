"""Disposable server for the eight-fly pages. Made-up prices, random flies, a real recruiting round in the worker, no broker, no user data."""
from datetime import date
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import threading
from unittest.mock import patch

sys.path[:0]=[str(Path(__file__).resolve().parents[1]),str(Path(__file__).resolve().parent)]
import numpy as np
from app import Handler,ThreadingHTTPServer
from engine import assets,cash,floor,insiders,league,recruit,rewards,service,team,toss
from test_arena import prices

PAGE=os.environ.get('CREW_PAGE','crew')
KINDS=[('KRW-BTC','btc','비트코인'),('KRW-ETH','alt','이더리움'),('KRW-TRX','alt','트론'),('KRW-DOGE','meme','도지코인'),('TLT','bond','미국 국채 20년 이상'),('HYG','bond','미국 고수익 회사채'),('IEF','bond','미국 국채 7~10년'),
       ('SPY','stock','S&P 500 ETF'),('NVDA','stock','엔비디아'),('AAPL','stock','애플')]
ITEMS={k:dict(kind=kind,name=name,rows=prices(620,i+1,start=date(2025,4,1),wobble=.03)) for i,(k,kind,name) in enumerate(KINDS)}
with tempfile.TemporaryDirectory() as folder, ThreadingHTTPServer(('127.0.0.1',0),Handler) as server, \
        patch('engine.demo.create',return_value=league.new_league(toss.trading_day())), patch.object(assets,'fetch',side_effect=AssertionError('network')), \
        patch.object(insiders,'SHARES',{}), patch.object(insiders.Insiders,'load',lambda s,keys,first,last=None:{k:[(r[0],'buy') for r in ITEMS[k]['rows'][70::9]] for k in keys}), \
        patch.object(assets.Assets,'catalog',lambda s,kinds:{k:(x['kind'],x['name']) for k,x in ITEMS.items() if x['kind'] in kinds}), \
        patch.object(assets.Assets,'days',lambda s,k,age=0:ITEMS[k]['rows']), patch.object(assets.Assets,'now',lambda s,keys:{k:(ITEMS[k]['rows'][-1][1],'2027-12-31') for k in keys}), \
        patch.object(recruit,'LAB',Path('/nowhere')), patch.object(recruit,'SECONDS',3), patch.object(recruit,'EVERY',40), patch.object(floor,'TRIAL',9), patch.object(recruit,'power',return_value=(False,100)), \
        patch.object(cash.Cash,'where',lambda s:dict(address='203.0.113.7')), patch.object(toss.Toss,'_send',side_effect=AssertionError('broker contact')) as broker:
    server.engine=app=service.Service(folder,toss.Toss({}))
    office=app.arena.office
    office.arena.assets.folder.mkdir(parents=True,exist_ok=True)
    for k,x in ITEMS.items():(office.arena.assets.folder/(k.replace('.','_')+'.json')).write_text(json.dumps(x['rows']))
    if PAGE=='floor':      # the office page starts with eight at their desks and a reward circuit
        rng=np.random.default_rng(3)
        for i,k in enumerate(team.KEYS):office.data['seats'][k]=dict(id=f'fly{i}',name='가나다라마바사아자차카타파하거너'[i]+'람',seat=k,w=[round(float(v),4) for v in rng.normal(0,.6,team.size(k))],born=recruit.stamp(),passes=0,exams=[],notes={},sat=recruit.stamp())
        office.data['seats']['forecast']['w'][:2*team.HIDDEN]=[0.]*2*team.HIDDEN      # taught without the forecast, so it does not wait for one
        app.arena.data['circuit']=dict(rewards.blank(),enabled=True)
    server.host='127.0.0.1:'+str(server.server_port)
    server.token='crew-ui-offline-test'
    threading.Thread(target=server.serve_forever,daemon=True).start()
    threading.Thread(target=office.pump,daemon=True).start()
    try:
        subprocess.run(['node',f'tests/{PAGE}_ui.cjs'],env=dict(os.environ,CREW_ROOT='http://'+server.host),check=True)
        broker.assert_not_called()
        assert not app.read('toss')['orders'] and not app.read(cash.MODE)
        assert office.ready() and team.valid(office.data['config'])
    finally:
        server.shutdown()
        app.close()
