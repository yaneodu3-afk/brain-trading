"""Paper research that never sends an order: proposals, trials, points, reviews, audits. One SQLite file, safe to stop at any moment.

Grown from FlyCloud's fly.py (paper books, 75/25 split, equal budget). A worker proposes how much of an asset to hold, 0 to 1. Every valid proposal is
tried alone and with others on the next stretch. Points (FP) buy more trials for whoever earned them and nothing else: they never reach a real order.
"""
from collections import defaultdict
from statistics import mean, pstdev
import hashlib
import hmac
import itertools
import json
import math
import sqlite3

from .markets import FEE, STALE, public_before

WORKERS, JUDGES = .75, .25
SIZE = 3                 # flies in one trial at most
BUDGET = 60              # trials one asset can carry at once; the rest waits in line
FRESH = .25              # part of the budget kept for proposals nobody has tried
SAMPLE = 30              # reviews or trials before anybody is judged
HOLDOUT = 5              # every fifth stretch is never used for picking, only for confirming
SCHEMA = '''
create table if not exists agents(id text primary key, role text, status text default 'active', gen integer, born integer, why text default '');
create table if not exists facts(source text, key text, hash text, public_at integer, seen_at integer, payload text, primary key(source,key,hash));
create table if not exists proposals(id text primary key, symbol text, kind text, form text, weight real, rule text, t integer, status text, why text default '', tries integer default 0, fails integer default 0);
create table if not exists authors(proposal text, agent text, primary key(proposal,agent));
create table if not exists quotes(symbol text, t integer, seen integer, price real, state text, primary key(symbol,t));
create table if not exists stretches(id integer primary key, symbol text, kind text, opened integer, price real, closed integer, last real, holdout integer, unique(symbol,opened));
create table if not exists trials(stretch integer, ids text, weight real, net real, base real, excess real, votes text, primary key(stretch,ids));
create table if not exists points(stretch integer, agent text, sort text, amount real, primary key(stretch,agent,sort));
create table if not exists reviews(rater text, target text, about text, score integer, verdict text, t integer, primary key(rater,target,about));
create table if not exists audits(id integer primary key, agent text, reason text, evidence text, opened integer, closed integer, result text);
create table if not exists meta(key text primary key, value text);
'''


def connect(path):
    db = sqlite3.connect(path, timeout=15, isolation_level=None)
    db.execute('pragma journal_mode=wal')
    db.execute('pragma synchronous=full')
    db.executescript(SCHEMA)
    return db


class Held:
    """with Held(db): everything inside is written together or not at all."""
    def __init__(self, db):
        self.db = db

    def __enter__(self):
        self.db.execute('begin immediate')

    def __exit__(self, kind, *_):
        self.db.execute('rollback' if kind else 'commit')


def number(v):
    return type(v) in (int, float) and math.isfinite(v)


class Lab:
    def __init__(self, path, secret=b'', size=SIZE, budget=BUDGET, every=0):
        self.db, self.size, self.budget, self.every = connect(path), size, budget, every      # every: seconds one trial lasts at least, since both legs are paid each time
        got = self.db.execute("select value from meta where key='salt'").fetchone()
        if not got:
            self.db.execute("insert into meta values('salt',?)", (hashlib.sha256(secret or str(id(self)).encode()+hashlib.sha256(str(path).encode()).digest()).hexdigest(),))
            got = self.db.execute("select value from meta where key='salt'").fetchone()
        self.salt = got[0].encode()

    # ---- who ----
    def join(self, agent, role, t, gen=1):
        self.db.execute('insert or ignore into agents(id,role,gen,born) values(?,?,?,?)', (agent, role, gen, t))

    def active(self, role=None):
        return [r[0] for r in self.db.execute("select id from agents where status='active'"+(' and role=?' if role else '')+' order by id', (role,) if role else ())]

    def retire(self, agent, why, status='retired'):
        """Takes the right to run away. Everything this one ever did stays readable."""
        self.db.execute('update agents set status=?, why=? where id=?', (status, why, agent))

    # ---- facts and proposals ----
    def fact(self, source, key, public_at, seen_at, payload):
        """The first version stays. A later correction is another row with its own time."""
        text = json.dumps(payload, sort_keys=True, ensure_ascii=False)
        h = hashlib.sha256(text.encode()).hexdigest()[:16]
        self.db.execute('insert or ignore into facts values(?,?,?,?,?,?)', (source, key, h, public_at, seen_at, text))
        return h

    def propose(self, agent, symbol, kind, form, weight, t, rule=None, facts=()):
        """Every valid proposal is registered. The same proposal from two flies is one trial with two authors. Returns its id, or raises with the reason."""
        row = self.db.execute('select role,status from agents where id=?', (agent,)).fetchone()
        if not row or row[1] != 'active':
            raise ValueError('실행 권한이 없는 직원입니다.')
        if kind not in FEE or form not in ('technical', 'quant', 'quality', 'dissent') or not number(weight) or not 0 <= weight <= 1:
            raise ValueError('제안의 형식이 맞지 않습니다.')
        for source, key, h in facts:
            f = self.db.execute('select public_at,seen_at from facts where source=? and key=? and hash=?', (source, key, h)).fetchone()
            if not f or not public_before(dict(public_at=f[0], seen_at=f[1]), t):
                raise ValueError('판단할 때 아직 공개되지 않았거나 공개 시점을 모르는 자료입니다.')
        weight = round(weight, 2)
        text = json.dumps(rule or {}, sort_keys=True, ensure_ascii=False)
        ident = hashlib.sha256(f'{symbol}|{weight}|{text}|{t}'.encode()).hexdigest()[:20]
        with Held(self.db):
            waiting = self.db.execute("select id from proposals where symbol=? and weight=? and rule=? and status='queued'", (symbol, weight, text)).fetchone()
            ident = waiting[0] if waiting else ident             # said again while still in line: the same proposal, not a longer line
            self.db.execute("insert or ignore into proposals(id,symbol,kind,form,weight,rule,t,status) values(?,?,?,?,?,?,?,'queued')", (ident, symbol, kind, form, weight, text, t))
            self.db.execute('insert or ignore into authors values(?,?)', (ident, agent))
        return ident

    def authors(self, ident):
        return [r[0] for r in self.db.execute('select agent from authors where proposal=? order by agent', (ident,))]

    # ---- a new price closes one stretch and opens the next ----
    def step(self, symbol, kind, price, t, seen, state, judges=()):
        """judges: {name: f(weight) -> does this trial beat the usual strategy?}, asked before the next price is known. Returns the closed stretch or None."""
        if kind not in FEE or not number(price) or price <= 0 or type(t) is not int or seen < t or state == 'open' and seen-t > (1200 if kind == 'stock' else STALE):
            raise ValueError('쓸 수 없는 시세입니다.')
        with Held(self.db):
            last = self.db.execute('select t from quotes where symbol=? order by t desc limit 1', (symbol,)).fetchone()
            if last and t <= last[0]:
                return None
            self.db.execute('insert into quotes values(?,?,?,?,?)', (symbol, t, seen, price, state))
            if state != 'open':
                return None                     # closed, halted or resting: an open trial waits, a new one does not start
            now = self.db.execute('select id,price,opened,holdout from stretches where symbol=? and closed is null', (symbol,)).fetchone()
            if now and t-now[2] < self.every:
                return None
            if now:
                self._close(now, kind, price, t)
            self._open(symbol, kind, price, t, dict(judges))
            return now[0] if now else None

    def _close(self, now, kind, price, t):
        ident, start, _, holdout = now
        base = price/start-1-FEE[kind]*(1+price/start)       # both legs paid
        rows = self.db.execute('select ids,weight,votes from trials where stretch=?', (ident,)).fetchall()
        excess = {}
        for ids, w, _ in rows:
            excess[ids] = w*base-.5*base                     # the usual strategy holds half, over the same time at the same cost
            self.db.execute('update trials set net=?, base=?, excess=? where stretch=? and ids=?', (w*base, .5*base, excess[ids], ident, ids))
        self.db.execute('update stretches set closed=?, last=? where id=?', (t, price, ident))
        weight = dict(self.db.execute('select id,weight from proposals where id in (select value from trials, json_each(trials.ids) where stretch=?)', (ident,)))
        for p in weight:
            alone = excess.get(json.dumps([p]))
            self.db.execute("update proposals set status='done', tries=tries+1, fails=fails+? where id=?", (int(alone is not None and alone <= 0), p))
        pool = max(0., mean(excess.values()))*10_000 if excess else 0.       # one budget for all trials: nobody picks the winner afterwards
        if not pool:
            return
        credit = defaultdict(float)
        for ids, w, _ in rows:
            ids_ = json.loads(ids)
            for p in ids_:
                rest = [weight[q] for q in ids_ if q != p]
                credit[p] += max(0., w*base-(mean(rest) if rest else .5)*base)
        total = sum(credit.values())
        sort = 'holdout' if holdout else 'provisional'
        for p, v in credit.items() if total else ():
            who = [a for a in self.authors(p) if self.db.execute('select role from agents where id=?', (a,)).fetchone() == ('worker',)]      # a judge's dissent is tried like any other, but judges are paid as judges
            for a in who:
                self._pay(ident, a, sort, WORKERS*pool*v/total/len(who))
        votes = [(json.loads(v), excess[ids]) for ids, _, v in rows if v]
        names = sorted({j for v, _ in votes for j in v} & set(self.active('judge')))
        for j in names:
            hits = sum(v[j] == (x > 0) for v, x in votes if j in v and x)
            self._pay(ident, j, sort, JUDGES/len(names)*pool*hits/len(votes))

    def _pay(self, stretch, agent, sort, amount):
        """The key is the stretch, the agent and the sort, so the same work is never paid twice, also after a restart."""
        if amount > 0 and self.db.execute("select 1 from agents where id=? and status='active'", (agent,)).fetchone():
            self.db.execute('insert into points values(?,?,?,?) on conflict do update set amount=max(amount,excluded.amount)', (stretch, agent, sort, amount))

    def _open(self, symbol, kind, price, t, judges):
        n = self.db.execute('select count(*) from stretches where symbol=?', (symbol,)).fetchone()[0]
        chosen = self._queue(symbol, t)
        if not chosen:
            return
        ident = self.db.execute('insert into stretches(symbol,kind,opened,price,holdout) values(?,?,?,?,?)', (symbol, kind, t, price, int(n % HOLDOUT == HOLDOUT-1))).lastrowid
        weight = dict(chosen)
        groups = [c for k in range(1, self.size+1) for c in itertools.combinations(sorted(weight), k)][:self.budget]
        for c in groups:
            w = mean(weight[p] for p in c)
            votes = {j: bool(f(w)) for j, f in judges.items()}
            self.db.execute('insert into trials(stretch,ids,weight,votes) values(?,?,?,?)', (ident, json.dumps(list(c)), w, json.dumps(votes)))
        self.db.executemany("update proposals set status='running' where id=?", [(p,) for p in weight])

    def _queue(self, symbol, t):
        """Who is tried next. A quarter of the room goes to proposals of flies hardly tried so far, the rest by points earned; nothing is thrown away."""
        rows = self.db.execute("select id,weight,t from proposals where symbol=? and status='queued' order by t,id", (symbol,)).fetchall()
        n = next(k for k in range(1, 200) if sum(math.comb(k+1, j) for j in range(1, self.size+1)) > self.budget)
        if len(rows) <= n:
            return [(p, w) for p, w, _ in rows]
        fp, tried = self.points(), dict(self.db.execute('select agent,count(*) from authors join proposals on id=proposal where tries>0 group by agent'))
        def least(p):
            return min((tried.get(a, 0) for a in self.authors(p)), default=0)
        new = sorted(rows, key=lambda r: (least(r[0]), r[2], r[0]))[:max(1, round(n*FRESH))]
        rest = sorted((r for r in rows if r not in new), key=lambda r: (-max((fp.get(a, 0) for a in self.authors(r[0])), default=0), r[2], r[0]))
        return [(p, w) for p, w, _ in new+rest[:n-len(new)]]

    # ---- points ----
    def points(self, sort=None):
        """Provisional points are for the search budget. Confirmed ones are given by confirm()."""
        return dict(self.db.execute('select agent,sum(amount) from points where sort'+('=?' if sort else "!='void'")+' group by agent', (sort,) if sort else ()))

    def confirm(self, agent, usual):
        """Confirmed points: only from stretches kept aside, against the running strategy over the same time, cost and exposure, with no deeper fall.

        usual: {stretch: exposure of the running strategy, 0 to 1}. Returns what was found; pays once per stretch.
        """
        rows = self.db.execute("select s.id,s.symbol,p.weight,t.base*2 from stretches s join trials t on t.stretch=s.id join proposals p on t.ids=json_array(p.id) join authors a on a.proposal=p.id "
                               "where a.agent=? and s.holdout=1 and s.closed is not null order by s.closed,s.id", (agent,)).fetchall()
        tried = self.db.execute('select count(*),coalesce(sum(fails),0) from proposals join authors on id=proposal where agent=? and tries>0', (agent,)).fetchone()
        used = [(s, w*m, usual[s]*m, w, usual[s]) for s, _, w, m in rows if s in usual]
        out = dict(agent=agent, samples=len(used), searched=tried[0], failed=tried[1], confirmed=0.)
        if len(used) < SAMPLE:
            return dict(out, verdict='보류', why=f'표본 {len(used)}개, {SAMPLE}개부터 판단')
        mine, theirs, a, b = zip(*[(x[1], x[2], x[3], x[4]) for x in used])
        if abs(mean(a)-mean(b)) > .15:
            scale = mean(b)/mean(a) if mean(a) else 0.            # the same exposure before comparing
            mine = [x*min(scale, 3.) for x in mine]
        gap = [x-y for x, y in zip(mine, theirs)]
        # The more was tried, the higher the bar: one lucky idea among many is expected.
        bar = (1.65+.35*math.log10(max(1, tried[0])))*pstdev(gap)/len(gap)**.5
        out.update(excess=sum(gap), bar=bar*len(gap), fall=fall(mine), usual_fall=fall(theirs))
        if mean(gap) <= bar or fall(mine) < fall(theirs):
            return dict(out, verdict='미지급', why='미사용 구간에서 비용을 뺀 초과 성과나 낙폭이 기준에 못 미침')
        with Held(self.db):
            for (s, *_), g in zip(used, gap):
                if g > 0:
                    self._pay(s, agent, 'confirmed', g*10_000)
        return dict(out, verdict='지급', confirmed=self.points('confirmed').get(agent, 0.), why='기준 통과')

    # ---- people judging people ----
    def _mask(self, agent):
        return hmac.new(self.salt, agent.encode(), hashlib.sha256).hexdigest()[:16]

    def review(self, rater, target, about, score, verdict, t):
        """Kept under a mask: who wrote it cannot be read from the table. The same rater counts once per case."""
        if rater == target or score not in range(1, 6) or verdict not in ('accept', 'reject'):
            raise ValueError('평가 형식이 맞지 않습니다.')
        self.db.execute('insert or ignore into reviews values(?,?,?,?,?,?)', (self._mask(rater), target, about, score, verdict, t))

    def wrong_rejections(self, judge):
        """How often a proposal this judge turned down went on to beat the usual strategy when it was tried anyway."""
        rows = self.db.execute("select t.excess from reviews r join trials t on t.ids=json_array(r.about) where r.rater=? and r.verdict='reject' and t.excess is not null", (self._mask(judge),)).fetchall()
        if len(rows) < SAMPLE:
            return dict(judge=judge, samples=len(rows), verdict='보류')
        wrong = mean(x[0] > 0 for x in rows)
        return dict(judge=judge, samples=len(rows), wrong=wrong, verdict='오판 많음' if wrong > .6 else '정상')

    def inspect(self, t):
        """Signs of a deal or of cheating. Whoever is found loses the right to run at once and an audit is opened; nothing is deleted."""
        found = []
        masks = {self._mask(a): a for a in self.active()}
        pair = defaultdict(list)
        for r, target, score in self.db.execute('select rater,target,score from reviews'):
            if r in masks:
                pair[masks[r], target].append(score)
        every = [s for v in pair.values() for s in v]
        for (a, b), s in pair.items():
            back = pair.get((b, a), [])
            if a < b and len(s) >= 10 and len(back) >= 10 and mean(s) >= 4.8 and mean(back) >= 4.8 and mean(every) < 4.2:
                found += [(x, '서로에게만 최고점을 준 두 사람', dict(pair=[a, b], given=[mean(s), mean(back)], everybody=round(mean(every), 2))) for x in (a, b)]
        votes = defaultdict(dict)
        for s, ids, v in self.db.execute("select stretch,ids,votes from trials where excess is not null and votes!='{}'"):
            for j, x in json.loads(v).items():
                votes[j][s, ids] = x
        for a, b in itertools.combinations(sorted(votes), 2):
            both = votes[a].keys() & votes[b].keys()
            if len({s for s, _ in both}) >= SAMPLE and all(votes[a][k] == votes[b][k] for k in both) and len({votes[a][k] for k in both}) == 2:
                found += [(x, '언제나 똑같이 투표한 심사위원', dict(pair=[a, b], cases=len(both))) for x in (a, b)]
        for a, total in self.points('provisional').items():
            real = self.db.execute('select coalesce(sum(10000*max(0,(select avg(excess) from trials where stretch=s.id))),0) from stretches s where s.holdout=0').fetchone()[0]
            if total > real*WORKERS+1e-6:
                found.append((a, '번 것보다 많은 포인트', dict(points=total, most=real*WORKERS)))
        for a, why, proof in found:
            if self.db.execute("select status from agents where id=?", (a,)).fetchone() == ('active',):
                with Held(self.db):
                    self.retire(a, why, 'quarantined')
                    self.db.execute('insert into audits(agent,reason,evidence,opened) values(?,?,?,?)', (a, why, json.dumps(proof, ensure_ascii=False), t))
        return [f[:2] for f in found]

    def audit(self, ident, auditor, result, t):
        """Only somebody who is not part of the case may close it."""
        agent, proof = self.db.execute('select agent,evidence from audits where id=? and closed is null', (ident,)).fetchone()
        if auditor == agent or auditor in json.loads(proof).get('pair', []) or auditor not in self.active() or result not in ('cleared', 'confirmed'):
            raise ValueError('이 사건을 감사할 수 없습니다.')
        with Held(self.db):
            self.db.execute('update audits set closed=?, result=? where id=?', (t, f'{result} by {self._mask(auditor)}', ident))
            if result == 'cleared':
                self.db.execute("update agents set status='active', why='' where id=?", (agent,))
            else:
                self.db.execute("update points set sort='void' where agent=? and sort='provisional'", (agent,))

    # ---- the next generation ----
    def breed(self, t, keep=4):
        """The best are combined, and a share of the room is handed to somebody new. Returns {new fly: its parents}."""
        fp = {a: v for a, v in self.points().items() if a in self.active('worker')}
        gen = self.db.execute('select coalesce(max(gen),0) from agents').fetchone()[0]+1
        best = sorted(fp, key=lambda a: (-fp[a], a))[:keep]
        out = {f'g{gen}-{i}': pair for i, pair in enumerate(itertools.combinations(best, 2))}
        out.update({f'g{gen}-new{i}': () for i in range(max(1, round(len(out)*FRESH/(1-FRESH))))})
        for a in out:
            self.join(a, 'worker', t, gen)
        return out

    def report(self):
        q = self.db.execute
        return dict(provisional=self.points('provisional'), holdout=self.points('holdout'), confirmed=self.points('confirmed'), queue=dict(q('select status,count(*) from proposals group by status')),
                    latest=[dict(symbol=s, traded=t, seen=v, state=x) for s, t, v, x in q('select symbol,t,seen,state from quotes q where t=(select max(t) from quotes where symbol=q.symbol)')],
                    stretches=dict(zip(('all', 'closed'), q('select count(*),count(closed) from stretches').fetchone())), agents=dict(q('select status,count(*) from agents group by status')),
                    audits=q('select count(*) from audits where closed is null').fetchone()[0])


def fall(returns):
    e = peak = 1.
    low = 0.
    for x in returns:
        e *= 1+x
        peak = max(peak, e)
        low = min(low, e/peak-1)
    return low
