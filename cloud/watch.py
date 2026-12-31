"""A second pair of eyes. It runs as its own service and only reads: when the research or the app falls silent, or prices stop, it says so, and again when they return.

    python3 -m cloud.watch DATA [--once]
"""
from pathlib import Path
import json
import os
import socket
import sqlite3
import sys
import time
import urllib.request

LATE = dict(heart=int(os.getenv('LATE_HEART', '300')), coin=int(os.getenv('LATE_COIN', '600')))


def look(folder, now, port=None):
    """What is wrong right now: {name: sentence}."""
    folder, bad = Path(folder), {}
    try:
        beat = float((folder/'heartbeat').read_text())
    except (OSError, ValueError):
        beat = 0
    if now-beat > LATE['heart']:
        bad['heart'] = f'연구 프로그램이 {int((now-beat)//60)}분째 움직이지 않습니다.' if beat else '연구 프로그램이 아직 돌지 않습니다.'
    try:
        db = sqlite3.connect(f"file:{folder/'lab.db'}?mode=ro", uri=True, timeout=5)
        rows = db.execute("select symbol,max(seen),state from quotes where symbol like 'UPBIT:%' group by symbol").fetchall()
        db.close()
        old = [s for s, seen, _ in rows if now-seen > LATE['coin']]
        if not rows or len(old) == len(rows):
            bad['feed'] = '코인 시세가 들어오지 않습니다.'
        elif old:
            bad['quiet'] = '시세가 멈춘 코인이 있습니다.'         # its own name: one quiet coin must not hide that everything went silent
    except sqlite3.Error:
        bad['db'] = '연구 기록을 열지 못했습니다.'
    if port:
        try:
            socket.create_connection(('127.0.0.1', port), 3).close()
        except OSError:
            bad['app'] = '브레인 트레이딩 앱이 답하지 않습니다. 실제 매매도 멈춰 있을 수 있습니다.'
    return bad


def tell(folder, text, now, hook=''):
    """Always written down; also sent when the owner set an address of their own for it."""
    with open(Path(folder)/'alerts.jsonl', 'a', encoding='utf-8') as f:
        f.write(json.dumps(dict(t=int(now), text=text), ensure_ascii=False)+'\n')
        f.flush()
        os.fsync(f.fileno())
    print(text, flush=True)
    if hook.startswith('https://'):
        try:
            urllib.request.urlopen(urllib.request.Request(hook, data=text.encode(), headers={'Content-Type': 'text/plain; charset=utf-8'}), timeout=8).close()
        except OSError as exc:
            print('경보를 보내지 못함', type(exc).__name__, flush=True)


def turn(folder, before, now, port=None, hook=''):
    bad = look(folder, now, port)
    for k in bad.keys()-before.keys():
        tell(folder, '문제: '+bad[k], now, hook)
    for k in before.keys()-bad.keys():
        tell(folder, '회복: '+before[k], now, hook)
    if bad != before:
        tmp = Path(folder)/'watch.tmp'
        tmp.write_text(json.dumps(bad, ensure_ascii=False), encoding='utf-8')
        os.replace(tmp, Path(folder)/'watch.json')
    return bad


def remembered(folder):
    """What was already told before this process started, so a restart neither repeats a problem nor forgets to say it is over."""
    try:
        d = json.loads((Path(folder)/'watch.json').read_text(encoding='utf-8'))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


if __name__ == '__main__':
    folder, seen = sys.argv[1], remembered(sys.argv[1])
    while True:
        seen = turn(folder, seen, time.time(), int(os.getenv('APP_PORT', '0')) or None, os.getenv('ALERT_URL', ''))
        if '--once' in sys.argv:
            raise SystemExit(bool(seen))
        time.sleep(60)
