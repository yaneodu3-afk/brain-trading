"""Who may open which book on this Mac. Each member has a separate folder, and nothing here leaves the computer.

Only an ID and one-way hashes are kept. There is no e-mail or phone number, so a recovery code stands in for a reset link.
"""
from datetime import datetime
from pathlib import Path
import hashlib
import hmac
import os
import re
import secrets
import shutil
import sqlite3
import threading
import time
import unicodedata

from . import toss

MOST = 12
IDLE = 30*86400            # signed out after 30 days without use
TRIES = 5
LETTERS = '23456789ABCDEFGHJKLMNPQRSTUVWXYZ'   # 32 letters that are hard to misread
COST = (15, 8, 3)          # scrypt: 32 MiB, about 0.13 s on an Apple chip
NAME = re.compile(r'[0-9A-Za-z가-힣._-]{2,16}')
COMMON = ('password', 'qwerty', '12345678', '11111111', 'asdfasdf', 'brain', 'iloveyou')
LEAVE = '회원 탈퇴'


class MemberError(ValueError):
    """The message is written here and is safe to show."""


def check(ok, message):
    if not ok:
        raise MemberError(message)


def called(value):
    check(isinstance(value, str) and len(value) <= 64, '아이디를 확인하세요.')
    value = unicodedata.normalize('NFC', value).strip()
    check(NAME.fullmatch(value), '아이디는 한글, 영문, 숫자로 2~16자까지 쓸 수 있습니다. 띄어쓰기는 쓸 수 없습니다.')
    return value


def strong(value, name=''):
    check(isinstance(value, str) and 8 <= len(value) <= 128, '비밀번호는 8자 이상으로 정하세요.')
    plain = value.casefold()
    check(len(set(plain)) >= 4 and not any(plain.startswith(x) and len(plain) < len(x)+4 for x in COMMON) and
          (not name or plain.strip('0123456789!') != name.casefold()),
          '너무 짐작하기 쉬운 비밀번호입니다. 다른 것으로 정하세요.')
    return value


def scramble(value, salt, n, r, p):
    value = unicodedata.normalize('NFC', value).encode()
    return hashlib.scrypt(value, salt=salt, n=2**n, r=r, p=p, maxmem=2**27, dklen=32)


def seal(value):
    salt = secrets.token_bytes(16)
    return '$'.join(['scrypt', *map(str, COST), salt.hex(), scramble(value, salt, *COST).hex()])


def matches(value, sealed):
    if not isinstance(value, str) or len(value) > 128:
        value = ''
    _, n, r, p, salt, answer = sealed.split('$')
    return hmac.compare_digest(scramble(value, bytes.fromhex(salt), int(n), int(r), int(p)), bytes.fromhex(answer))


def new_code():
    text = ''.join(secrets.choice(LETTERS) for _ in range(20))
    return '-'.join(text[i:i+4] for i in range(0, 20, 4))


def typed_code(value):
    """Spaces, dashes and small letters are typing differences, not mistakes."""
    return re.sub('[^0-9A-Z]', '', value.upper()) if isinstance(value, str) and len(value) <= 64 else ''


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


class Members:
    def __init__(self, base, make, clock=time.time, keep=False):
        """make(folder, keeps_old) starts one member's books. Create this before any book, so an existing one is noticed."""
        self.base = Path(base)
        self.make = make
        self.clock = clock
        self.lock = threading.RLock()     # the member list
        self.work = threading.Lock()      # one password check at a time: memory use stays small and guesses cannot overlap
        self.boot = threading.RLock()     # opening and closing books
        self.running = {}
        self.misses = {}
        self.blank = seal(secrets.token_hex(16))
        old = keep or (self.base/'engine.sqlite3').exists()
        path = self.base/'members.sqlite3'
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        os.chmod(path, 0o600)
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.execute('PRAGMA secure_delete=ON')
        with self.db:
            for sql in ('facts(key TEXT PRIMARY KEY, value TEXT NOT NULL)',
                        'members(id TEXT PRIMARY KEY, name TEXT NOT NULL, key TEXT NOT NULL UNIQUE, secret TEXT NOT NULL, '
                        'code TEXT NOT NULL, home TEXT NOT NULL UNIQUE, created TEXT NOT NULL)',
                        'sessions(digest TEXT PRIMARY KEY, member TEXT NOT NULL, until INTEGER NOT NULL)',
                        'gone(home TEXT PRIMARY KEY)'):
                self.db.execute('CREATE TABLE IF NOT EXISTS '+sql)
            self.db.execute("INSERT OR IGNORE INTO facts VALUES ('old',?)", ('1' if old else '0',))
        self.old = self.db.execute("SELECT value FROM facts WHERE key='old'").fetchone()[0] == '1'
        for row in self.db.execute('SELECT home FROM gone').fetchall():
            self._erase(row['home'])

    # ---- books ----
    def folder(self, home):
        return self.base/'members'/home if home else self.base

    def open(self, home):
        with self.boot:
            if home not in self.running:
                folder = self.folder(home)
                if home:
                    # Public filings and prices are the same for everybody. Everything personal stays in this folder.
                    (self.base/'public').mkdir(mode=0o700, exist_ok=True)
                    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
                    link = folder/'public'
                    if not link.is_symlink() and not link.exists():
                        link.symlink_to('../../public', target_is_directory=True)
                self.running[home] = self.make(folder, not home)
            return self.running[home]

    def service(self, member):
        with self.boot:
            with self.lock:
                row = self.db.execute('SELECT home FROM members WHERE id=?', (member['id'],)).fetchone()
            check(row, '회원 정보를 찾지 못했습니다.')
            return self.open(row['home'])

    def resume(self):
        """After a restart, every member's practice account keeps running without anyone signing in."""
        with self.lock:
            homes = [r['home'] for r in self.db.execute('SELECT home FROM members ORDER BY created,rowid') if r['home']]
        for home in ['']*self.old+homes:
            try:
                self.open(home)
            except Exception as exc:
                print('회원 장부 열기 보류', type(exc).__name__, flush=True)

    def _erase(self, home):
        if not re.fullmatch('[0-9a-f]{32}', home):
            return
        folder = self.base/'members'/home
        shutil.rmtree(folder, ignore_errors=True)    # removes the link to the shared prices, not the prices
        if not folder.exists():
            with self.lock, self.db:
                self.db.execute('DELETE FROM gone WHERE home=?', (home,))

    # ---- sessions ----
    def _enter(self, ident):
        token = secrets.token_urlsafe(32)
        with self.lock, self.db:
            self.db.execute('DELETE FROM sessions WHERE until<=?', (int(self.clock()),))
            self.db.execute('INSERT INTO sessions VALUES (?,?,?)', (digest(token), ident, int(self.clock()+IDLE)))
        return token

    def who(self, token):
        if not isinstance(token, str) or not re.fullmatch(r'[\w-]{20,100}', token, re.ASCII):
            return None
        now = int(self.clock())
        with self.lock:
            row = self.db.execute('SELECT m.id,m.name,m.home,m.created,s.digest,s.until FROM sessions s '
                                  'JOIN members m ON m.id=s.member WHERE s.digest=? AND s.until>?', (digest(token), now)).fetchone()
            if not row:
                return None
            if row['until'] < now+IDLE-86400:
                with self.db:
                    self.db.execute('UPDATE sessions SET until=? WHERE digest=?', (now+IDLE, row['digest']))
        return dict(id=row['id'], name=row['name'], created=row['created'], old=not row['home'])

    def leave(self, token):
        if isinstance(token, str):
            with self.lock, self.db:
                self.db.execute('DELETE FROM sessions WHERE digest=?', (digest(token),))

    # ---- passwords ----
    def _verify(self, key, column, value):
        """Unknown IDs take as long and answer the same as a wrong password."""
        with self.work:
            count, until = self.misses.get(key, (0, 0))
            left = int(until-self.clock())+1
            check(until <= self.clock(), f'여러 번 틀려 잠시 막았습니다. {left}초 뒤에 다시 하세요.')
            with self.lock:
                row = self.db.execute('SELECT * FROM members WHERE key=?', (key,)).fetchone()
            if matches(value, row[column] if row else self.blank) and row:
                self.misses.pop(key, None)
                return row
            if len(self.misses) > 500:
                self.misses = {k: v for k, v in self.misses.items() if v[1] > self.clock()}
            count += 1
            self.misses[key] = (count, self.clock()+min(900, 60*2**(count-TRIES)) if count >= TRIES else 0)
            return None

    def _row(self, member):
        with self.lock:
            row = self.db.execute('SELECT * FROM members WHERE id=?', (member['id'],)).fetchone()
        check(row, '회원 정보를 찾지 못했습니다.')
        return row

    def _confirm(self, member, password):
        row = self._row(member)
        check(self._verify(row['key'], 'secret', password), '지금 비밀번호가 맞지 않습니다.')
        return row

    def count(self):
        with self.lock:
            return self.db.execute('SELECT COUNT(*) FROM members').fetchone()[0]

    def inherits(self):
        """The first person to join on a Mac that already has records takes those records over."""
        with self.lock:
            return self.old and not self.db.execute("SELECT 1 FROM members WHERE home=''").fetchone()

    def join(self, name, password):
        name = called(name)
        strong(password, name)
        key, code = name.casefold(), new_code()
        with self.work:
            secret, spare = seal(password), seal(typed_code(code))
        ident = secrets.token_hex(16)
        with self.lock:
            check(not self.db.execute('SELECT 1 FROM members WHERE key=?', (key,)).fetchone(), '이미 쓰고 있는 아이디입니다.')
            check(self.count() < MOST, f'이 Mac에는 {MOST}명까지 가입할 수 있습니다.')
            home = '' if self.inherits() else secrets.token_hex(16)
            with self.db:
                self.db.execute('INSERT INTO members VALUES (?,?,?,?,?,?,?)',
                                (ident, name, key, secret, spare, home, toss.now().astimezone(toss.KST).isoformat(timespec='seconds')))
        return self._enter(ident), code

    def login(self, name, password):
        wrong = '아이디나 비밀번호가 맞지 않습니다.'
        try:
            key = called(name).casefold()
        except MemberError:
            raise MemberError(wrong) from None
        row = self._verify(key, 'secret', password)
        check(row, wrong)
        return self._enter(row['id'])

    def _reset(self, ident, **values):
        with self.lock, self.db:
            for column in ('secret', 'code'):
                if column in values:
                    self.db.execute(f'UPDATE members SET {column}=? WHERE id=?', (values[column], ident))
            if 'secret' in values:
                self.db.execute('DELETE FROM sessions WHERE member=?', (ident,))

    def recover(self, name, code, password):
        wrong = '아이디나 복구 코드가 맞지 않습니다.'
        try:
            name = called(name)
        except MemberError:
            raise MemberError(wrong) from None
        strong(password, name)
        row = self._verify(name.casefold(), 'code', typed_code(code))
        check(row, wrong)
        fresh = new_code()
        with self.work:
            secret, spare = seal(password), seal(typed_code(fresh))
        self._reset(row['id'], secret=secret, code=spare)   # a used code never works twice
        return self._enter(row['id']), fresh

    def change(self, member, old, new):
        strong(new, member['name'])
        row = self._confirm(member, old)
        check(old != new, '지금과 다른 비밀번호를 정하세요.')
        with self.work:
            secret = seal(new)
        self._reset(row['id'], secret=secret)
        return self._enter(row['id'])

    def recode(self, member, password):
        row = self._confirm(member, password)
        code = new_code()
        with self.work:
            spare = seal(typed_code(code))
        self._reset(row['id'], code=spare)
        return code

    def remove(self, member, password, confirm):
        check(confirm == LEAVE, '탈퇴를 확인하세요.')
        row = self._confirm(member, password)
        home = row['home']
        check(home, '이 Mac에 원래 있던 기록을 이어받은 회원이라 앱에서는 지우지 않습니다.')
        with self.boot:
            with self.lock, self.db:
                self.db.execute('INSERT OR IGNORE INTO gone VALUES (?)', (home,))
                self.db.execute('DELETE FROM sessions WHERE member=?', (row['id'],))
                self.db.execute('DELETE FROM members WHERE id=?', (row['id'],))
            app = self.running.pop(home, None)
            if app:
                app.close()
            self._erase(home)

    # ---- the member screen ----
    def handle(self, member, token, p):
        """Returns (answer, new cookie or None, '' to clear it)."""
        action = p.pop('action', None)
        asks = dict(status=(), join=('name', 'password'), login=('name', 'password'), logout=(),
                    recover=('name', 'code', 'password'), change=('old', 'password'), recode=('password',),
                    remove=('password', 'confirm'))
        check(isinstance(action, str) and action in asks and set(p) == set(asks[action]), '입력을 확인하세요.')
        if action == 'join':
            token, code = self.join(p['name'], p['password'])
            return dict(self.view(self.who(token)), code=code), token
        if action == 'login':
            token = self.login(p['name'], p['password'])
            return self.view(self.who(token)), token
        if action == 'recover':
            token, code = self.recover(p['name'], p['code'], p['password'])
            return dict(self.view(self.who(token)), code=code), token
        if action == 'logout':
            self.leave(token)
            return self.view(None), ''
        if action == 'status' or not member:
            check(action == 'status', '먼저 로그인하세요.')
            return self.view(member), None
        if action == 'change':
            return self.view(member), self.change(member, p['old'], p['password'])
        if action == 'recode':
            return dict(self.view(member), code=self.recode(member, p['password'])), None
        self.remove(member, p['password'], p['confirm'])
        return self.view(None), ''

    def view(self, member):
        if not member:
            return dict(member=None, count=self.count(), inherits=self.inherits())
        return dict(member=dict(name=member['name'], created=member['created'], old=member['old']),
                    saved=self.service(member).summary())

    def close(self):
        with self.boot:
            for app in self.running.values():
                app.close()
            self.running.clear()
            self.db.close()
