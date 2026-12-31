"""The research service: takes in prices and the flies' opinions, runs the trials, and keeps its place in the database. It has no order code and no key.

    python3 -m cloud.run DATA [--once | --report | --proof]
"""
from pathlib import Path
import json
import os
import sys
import time

from . import markets
from .lab import SAMPLE, Lab

COINS = ['KRW-'+c for c in ('BTC', *sorted(markets.ALT), *sorted(markets.MEME))]
SHARES = ['SPY', 'NVDA', 'AAPL', 'MSFT', '005930.KS', '000660.KS']
EVERY = int(os.getenv('TRIAL_SECONDS', '14400'))
FORM = dict(filings='quality', macro='quant', crypto='quant', forecast='quant', rules='quant', stop='quant')
JUDGES = {'judge-trend': lambda w: w >= .5, 'judge-contrary': lambda w: w < .5, 'judge-calm': lambda w: .25 <= w <= .75}


def opinions(folder, now):
    """The sixteen flies' last opinions, written by the app: {asset: {seat: -1 to 1}} with the time they were made. Older than a day is not an opinion any more."""
    try:
        d = json.loads((Path(folder)/'inbox'/'ideas.json').read_text(encoding='utf-8'))
        return d if type(d['t']) is int and 0 <= now-d['t'] <= 86_400 and isinstance(d['items'], dict) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def feed(lab, quote, ideas, now, say=print):
    """One price: propose, vote, close and open. A problem with one asset never stops the others."""
    symbol, kind = markets.identify(quote['key'])
    state = markets.state(kind, now, quote['traded'], quote['session'], quote['venue_last'])
    open_ = lab.db.execute('select opened from stretches where symbol=? and closed is null', (symbol,)).fetchone()
    if state == 'open' and (not open_ or quote['traded']-open_[0] >= lab.every):
        votes = (ideas or {}).get('items', {}).get(quote['key'], {})
        for seat, v in votes.items():
            agent = 'fly-'+seat
            lab.join(agent, 'worker', now)
            try:
                lab.propose(agent, symbol, kind, FORM.get(seat, 'technical'), max(0., min(1., (float(v)+1)/2)), quote['traded'])
            except ValueError as exc:
                say(symbol, agent, exc, flush=True)
        if votes:                   # who disagrees with the flies' middle says what would be better, and that is tried too
            middle = sum((float(v)+1)/2 for v in votes.values())/len(votes)
            for j, f in JUDGES.items():
                lab.join(j, 'judge', now)
                if not f(middle) and j in lab.active('judge'):
                    lab.propose(j, symbol, kind, 'dissent', 1-middle, quote['traded'], rule=dict(against=round(middle, 2)))
    judges = {j: f for j, f in JUDGES.items() if j in lab.active('judge')}
    done = lab.step(symbol, kind, quote['price'], quote['traded'], now, state, judges)
    if done:
        say(symbol, '구간', done, '닫음', time.strftime('%F %T', time.gmtime(now)), 'UTC', flush=True)
    return state


def cycle(lab, folder, now=None, coins=markets.coins, share=markets.share, say=print):
    clock = (lambda: int(time.time())) if now is None else (lambda: now)
    ideas, seen = opinions(folder, clock()), {}
    try:
        rows = coins(COINS)
    except Exception as exc:                   # the venue is down or unreachable: open trials wait, the watcher reports it
        rows = []
        say('코인 시세 실패', type(exc).__name__, flush=True)
    for key in SHARES:
        try:
            rows.append(share(key))
        except Exception as exc:
            say(key, '시세 실패', type(exc).__name__, flush=True)
    for q in rows:
        try:
            seen[q['key']] = feed(lab, q, ideas, clock(), say)
        except ValueError as exc:
            say(q['key'], exc, flush=True)
    for agent, why in lab.inspect(clock()):
        say('격리', agent, why, flush=True)
    return seen


def proof(folder):
    """In the server's own time: what came in last and what was closed last. Reading changes nothing."""
    lab, at = Lab(folder/'lab.db'), lambda t: time.strftime('%m-%d %H:%M:%S', time.gmtime(t+9*3600)) if t else '-'
    d, q = lab.report(), lab.db.execute
    print('서버 시각', at(time.time()), '· 받은 시세', q('select count(*) from quotes').fetchone()[0], '· 구간', d['stretches'], '· 제안', d['queue'], '· 열린 감사', d['audits'])
    print('마지막으로 닫은 구간', at(q('select max(closed) from stretches').fetchone()[0]), '· 잠정 FP', {k: round(v) for k, v in sorted(d['provisional'].items(), key=lambda x: -x[1])[:5]})
    for x in sorted(d['latest'], key=lambda x: -x['seen']):
        print(f"  {x['symbol']:<20} {x['state']:<11} 거래소 {at(x['traded'])}  서버 {at(x['seen'])}")
    try:
        print('최근 경보', *(at(a['t'])+' '+a['text'] for a in map(json.loads, (folder/'alerts.jsonl').read_text(encoding='utf-8').splitlines()[-4:])), sep='\n  ')
    except OSError:
        print('최근 경보 없음')


def main():
    folder = Path(sys.argv[1])
    if '--proof' in sys.argv:
        return proof(folder)
    (folder/'inbox').mkdir(parents=True, exist_ok=True)
    lab = Lab(folder/'lab.db', every=EVERY)
    if '--report' in sys.argv:
        print(json.dumps(dict(lab.report(), sample=SAMPLE, now=int(time.time())), ensure_ascii=False, indent=1))
        return
    while True:
        cycle(lab, folder)
        tmp = folder/'heartbeat.tmp'
        tmp.write_text(str(time.time()))
        os.replace(tmp, folder/'heartbeat')
        if '--once' in sys.argv:
            return
        time.sleep(60)


if __name__ == '__main__':
    main()
