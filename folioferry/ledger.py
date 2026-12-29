"""Reviewed moves, durable intent, conservative reconciliation. No replace or copy-delete."""
from __future__ import annotations
from contextlib import contextmanager
import ctypes
import datetime as dt
import errno
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat
import sys
import uuid
from .core import DEFAULT, Problem, checked_root, destcheck, digest, leaf, preview, regular, risky, signature, validate

def noreplace(src, dst):
    if os.name == 'nt':
        # Windows os.rename is fail-if-destination-exists, unlike POSIX rename.
        return os.rename(src, dst)
    api = ctypes.CDLL(None, use_errno=True)
    if sys.platform.startswith('linux') and hasattr(api, 'renameat2'):
        rc = api.renameat2(-100, os.fsencode(src), -100, os.fsencode(dst), 1)
    elif sys.platform == 'darwin' and hasattr(api, 'renamex_np'):
        rc = api.renamex_np(os.fsencode(src), os.fsencode(dst), 4)
    else:
        raise Problem('This system has no supported no-overwrite rename. Nothing moved.')
    if rc:
        e = ctypes.get_errno()
        raise OSError(e, os.strerror(e), str(dst))

def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')

def pathin(root, rel):
    parts = rel.split('/')
    for s in parts:
        leaf(s)
    candidate = root
    for part in parts[:-1]:
        candidate /= part
        if candidate.exists() or candidate.is_symlink():
            st = candidate.lstat()
            if risky(st) or not stat.S_ISDIR(st.st_mode) or st.st_dev != root.stat().st_dev:
                raise Problem('Parent folder changed.')
    return root.joinpath(*parts)

def fingerprint(p):
    st = p.lstat()
    if not regular(st):
        raise Problem(f'Not an ordinary single-link file: {p.name}')
    h = hashlib.sha256()
    with p.open('rb') as stream:
        before = os.fstat(stream.fileno())
        if signature(before) != signature(st) or not regular(before):
            raise Problem('File changed before fingerprinting.')
        while (block := stream.read(1024 * 1024)):
            h.update(block)
        if signature(os.fstat(stream.fileno())) != signature(st):
            raise Problem('File changed during fingerprinting.')
    if signature(p.lstat()) != signature(st):
        raise Problem('File changed after fingerprinting.')
    return (signature(st), h.hexdigest())

def matches(p, sig, sha):
    try:
        return fingerprint(p) == (sig, sha)
    except (OSError, Problem):
        return False

def default_home():
    return Path(os.environ.get('LOCALAPPDATA', Path.home() / 'AppData' / 'Local') if os.name == 'nt' else os.environ.get('XDG_STATE_HOME', Path.home() / '.local/state')) / 'FolioFerry'

class Desk:

    def __init__(self, root, home=None):
        self.root = checked_root(root)
        st = self.root.stat()
        self.identity = (st.st_dev, st.st_ino)
        if not st.st_ino:
            raise Problem('This folder does not expose a stable file identity.')
        home = Path(home or default_home()).absolute()
        if home == self.root or self.root in home.parents:
            raise Problem('Keep application state outside the intake folder.')
        self.dir = home / digest([str(self.root), self.identity])[:32]
        if self.dir in self.root.parents or self.root == self.dir:
            raise Problem('Application state cannot be the intake folder.')
        self.db = self.dir / 'ledger.sqlite3'

    def check_root(self):
        checked_root(self.root)
        st = self.root.stat()
        if (st.st_dev, st.st_ino) != self.identity:
            raise Problem('The selected intake folder was replaced. Reopen it explicitly.')

    def create_state(self):
        self.dir.mkdir(mode=448, parents=True, exist_ok=True)

    @contextmanager
    def lock(self):
        self.create_state()
        with (self.dir / 'writer.lock').open('a+b') as f:
            if os.name == 'nt':
                import msvcrt
                if f.tell() == 0:
                    f.write(b'1')
                    f.flush()
                f.seek(0)
                try:
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                except OSError as e:
                    raise Problem('Another FolioFerry operation is in progress.') from e
            else:
                import fcntl
                try:
                    fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError as e:
                    raise Problem('Another FolioFerry operation is in progress.') from e
            yield

    @contextmanager
    def connection(self):
        self.create_state()
        db = sqlite3.connect(self.db, timeout=3, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            db.executescript("\n            PRAGMA synchronous=FULL;\n            CREATE TABLE IF NOT EXISTS rules (pk INTEGER PRIMARY KEY CHECK(pk=1), json TEXT NOT NULL);\n            CREATE TABLE IF NOT EXISTS batches (id TEXT PRIMARY KEY, started TEXT NOT NULL);\n            CREATE TABLE IF NOT EXISTS moves (batch TEXT NOT NULL, n INTEGER NOT NULL, src TEXT NOT NULL, dst TEXT NOT NULL,\n                    sig TEXT NOT NULL, sha TEXT NOT NULL, status TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', PRIMARY KEY(batch,n));\n            ")
            yield db
        finally:
            db.close()

    def rules(self):
        if self.db.exists():
            with self.connection() as c:
                row = c.execute('SELECT json FROM rules WHERE pk=1').fetchone()
            if row:
                return validate(json.loads(row[0]))
        return json.loads(json.dumps(DEFAULT))

    def save_rules(self, rules):
        validate(rules)
        with self.lock(), self.connection() as c:
            c.execute('INSERT OR REPLACE INTO rules VALUES(1,?)', (json.dumps(rules, ensure_ascii=True),))
        return rules

    def preview(self):
        self.check_root()
        return preview(self.root, self.rules())

    def recover(self, c):
        self.check_root()
        # A process may stop immediately before/after a successful atomic rename.
        # Never infer ownership from a path alone, and never move during inspection.
        for row in list(c.execute("SELECT * FROM moves WHERE status IN ('moving','returning','planned')")):
            status = row['status']
            note = ''
            if status == 'planned':
                new = 'skipped'
                note = 'Prior run stopped before this move.'
            else:
                try:
                    a, b = (pathin(self.root, row['src']), pathin(self.root, row['dst']))
                    sig = json.loads(row['sig'])
                    sha = row['sha']
                    if matches(b, sig, sha) and (not os.path.lexists(a)):
                        new = 'moved'
                    elif matches(a, sig, sha) and (not os.path.lexists(b)):
                        new = 'undone' if status == 'returning' else 'skipped'
                    else:
                        new = 'uncertain'
                        note = 'File identity or paths disagree; inspect manually.'
                except (OSError, Problem):
                    new = 'uncertain'
                    note = 'Cannot establish which path holds the original.'
            c.execute('UPDATE moves SET status=?,note=? WHERE batch=? AND n=?', (new, note, row['batch'], row['n']))

    def apply(self, plan_id, selection):
        if not isinstance(selection, list) or not selection or any((not isinstance(s, str) for s in selection)) or (len(set(selection)) != len(selection)):
            raise Problem('Choose one or more distinct ready files.')
        with self.lock(), self.connection() as c:
            self.recover(c)
            p = self.preview()
            if p['id'] != plan_id:
                raise Problem('Preview is stale. Refresh and review the changed files or rules.')
            by = {r['name']: r for r in p['rows']}
            if any((s not in by or by[s]['status'] != 'ready' for s in selection)):
                raise Problem('Selection contains a file that is not ready.')
            order = sorted(selection, key=lambda n: (n.casefold(), n))
            staged = []
            for name in order:
                row = by[name]
                src = pathin(self.root, name)
                sig, sha = fingerprint(src)
                if sig != row['signature']:
                    raise Problem('Source changed since preview. Refresh.')
                if sig[0] != self.root.stat().st_dev:
                    raise Problem('Source crosses a filesystem boundary.')
                staged.append((name, row['destination'], sig, sha))
            batch = uuid.uuid4().hex[:16]
            c.execute('BEGIN IMMEDIATE')
            c.execute('INSERT INTO batches VALUES (?,?)', (batch, now()))
            c.executemany("INSERT INTO moves(batch,n,src,dst,sig,sha,status) VALUES (?,?,?,?,?,?,'planned')", [(batch, i, a, b, json.dumps(sig), sha) for i, (a, b, sig, sha) in enumerate(staged, 1)])
            c.execute('COMMIT')
            try:
                for i, (a, b, sig, sha) in enumerate(staged, 1):
                    self.check_root()
                    src, dst = (pathin(self.root, a), pathin(self.root, b))
                    destcheck(self.root, b)
                    if not matches(src, sig, sha):
                        raise Problem('Source was replaced or edited.')
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    destcheck(self.root, b)
                    c.execute("UPDATE moves SET status='moving' WHERE batch=? AND n=?", (batch, i))
                    noreplace(src, dst)
                    c.execute("UPDATE moves SET status='moved' WHERE batch=? AND n=?", (batch, i))
            except (OSError, Problem) as ex:
                self.recover(c)
                c.execute('UPDATE moves SET note=? WHERE batch=? AND n=?', (str(ex), batch, i))
                raise Problem(f'Stopped batch {batch}: {ex}. Check History before continuing.') from ex
        return self.batch(batch)

    def history(self):
        if not self.db.exists():
            return []
        with self.connection() as c:
            return [dict(b) for b in c.execute("SELECT batches.id,started,count(n) total,\n                sum(status='moved') moved,sum(status='undone') undone,\n                sum(status IN ('uncertain','moving','returning','planned')) inspect,\n                sum(status='skipped') skipped FROM batches JOIN moves ON batches.id=moves.batch\n                GROUP BY batches.id ORDER BY batches.rowid DESC")]

    def batch(self, batch):
        if not self.db.exists():
            raise Problem('Batch not found.')
        with self.connection() as c:
            b = c.execute('SELECT * FROM batches WHERE id=?', (batch,)).fetchone()
            if not b:
                raise Problem('Batch not found.')
            return {**dict(b), 'items': [dict(i) for i in c.execute('SELECT n,src,dst,status,note FROM moves WHERE batch=? ORDER BY n', (batch,))]}

    def reconcile(self):
        with self.lock(), self.connection() as c:
            self.recover(c)
        return self.history()

    def undo(self, batch):
        with self.lock(), self.connection() as c:
            self.recover(c)
            rows = list(c.execute("SELECT * FROM moves WHERE batch=? AND status='moved' ORDER BY n DESC", (batch,)))
            if not rows:
                raise Problem('No confirmed moves to undo.')

            def verify(r):
                self.check_root()
                dst, src = (pathin(self.root, r['dst']), pathin(self.root, r['src']))
                destcheck(self.root, r['src'])
                if not matches(dst, json.loads(r['sig']), r['sha']):
                    raise Problem(f"Edited, replaced or missing: {r['dst']}. Nothing overwritten.")
                return (dst, src)
            for r in rows:
                verify(r)
            for r in rows:
                dst, src = verify(r)
                c.execute("UPDATE moves SET status='returning' WHERE batch=? AND n=?", (batch, r['n']))
                try:
                    noreplace(dst, src)
                except OSError as e:
                    self.recover(c)
                    raise Problem(f'Undo stopped: {e}. See History.') from e
                c.execute("UPDATE moves SET status='undone',note='' WHERE batch=? AND n=?", (batch, r['n']))
        return self.batch(batch)
