from pathlib import Path
from contextlib import contextmanager
from types import SimpleNamespace
from unittest import TestCase, mock
from tempfile import TemporaryDirectory
import copy, hashlib, http.client, json, os, random, sqlite3, stat, subprocess, sys, threading, unittest, unicodedata
from folioferry import core
from folioferry.ledger import Desk, Problem, fingerprint, noreplace
from folioferry.localui import server

def rule(folder='Out', filename='{name}', patterns=None, title='Route'):
    return {'title': title, 'patterns': patterns or ['*.txt'], 'folder': folder, 'filename': filename}

def windows_entry_metadata(st, *, attrs=None, zero_ids=True):
    """Model the documented Windows DirEntry.stat result, not a Windows filesystem."""
    if attrs is None:
        attrs = getattr(st, 'st_file_attributes', stat.FILE_ATTRIBUTE_ARCHIVE if stat.S_ISREG(st.st_mode) else stat.FILE_ATTRIBUTE_DIRECTORY)
    return SimpleNamespace(st_mode=st.st_mode, st_ino=0 if zero_ids else st.st_ino,
        st_dev=0 if zero_ids else st.st_dev, st_nlink=0 if zero_ids else st.st_nlink,
        st_file_attributes=attrs, st_size=st.st_size, st_mtime=st.st_mtime, st_mtime_ns=st.st_mtime_ns)

@contextmanager
def windows_scan(*reparse_names):
    real_scandir = os.scandir

    @contextmanager
    def scan(path):
        with real_scandir(path) as entries:
            def fake(entry):
                st = windows_entry_metadata(entry.stat(follow_symlinks=False))
                if entry.name in reparse_names:
                    st.st_file_attributes |= stat.FILE_ATTRIBUTE_REPARSE_POINT

                def read(*, follow_symlinks):
                    if follow_symlinks:
                        raise AssertionError('Do not follow links while scanning a source.')
                    return st
                return SimpleNamespace(name=entry.name, path=entry.path, stat=read)
            yield map(fake, entries)
    with mock.patch('folioferry.core.os.scandir', scan):
        yield

class DeskCase(TestCase):

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.top = Path(tmp.name).resolve()
        self.root = self.top / 'Incoming'
        self.root.mkdir()
        self.home = self.top / 'state'
        self.d = Desk(self.root, self.home)

    def put(self, name, body=b'example'):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(body)
        return p

    def rows(self):
        return {r['name']: r for r in self.d.preview()['rows']}

    def file(self):
        self.put('memo.txt')
        self.d.save_rules([rule()])
        return self.d.apply(self.d.preview()['id'], ['memo.txt'])

    def test_preview_creates_no_state_or_folders(self):
        self.put('memo.pdf')
        before = set(self.root.iterdir())
        p = self.d.preview()
        self.assertEqual(before, set(self.root.iterdir()))
        self.assertFalse(self.home.exists())
        self.assertEqual(p['rows'][0]['status'], 'ready')
        self.assertEqual(p['id'], self.d.preview()['id'])

    def test_windows_scan_identity_roundtrip(self):
        # All DirEntry identities are zero on Windows; path lstat must recover
        # the actual identity, without admitting hard links or collisions.
        memo = self.put('Memo.PDF', b'fictional memo')
        self.put('blocked.pdf', b'new')
        self.put('Documents/blocked.pdf', b'keep')
        self.put('keep.txt')
        self.put('.hidden.pdf')
        self.put('busy.partial')
        linked = self.put('linked.pdf')
        os.link(linked, self.root / 'linked-copy.pdf')
        with windows_scan():
            p = self.d.preview()
            rows = {r['name']: r for r in p['rows']}
            self.assertEqual((p['hidden'], p['folders']), (1, 1))
            self.assertEqual(rows['Memo.PDF']['status'], 'ready')
            self.assertEqual(rows['Memo.PDF']['signature'], core.signature(memo.lstat()))
            self.assertEqual(p['id'], self.d.preview()['id'])
            self.assertEqual(rows['blocked.pdf']['status'], 'blocked')
            self.assertEqual(rows['keep.txt']['status'], 'left')
            self.assertEqual(rows['busy.partial']['status'], 'excluded')
            for n in ('linked.pdf', 'linked-copy.pdf'):
                self.assertEqual(rows[n]['status'], 'excluded')
            self.assertFalse(self.home.exists())
            with self.assertRaisesRegex(Problem, 'not ready'):
                self.d.apply(p['id'], ['linked.pdf'])
            b = self.d.apply(p['id'], ['Memo.PDF'])
            self.assertEqual(b['items'][0]['status'], 'moved')
            self.assertEqual((self.root / 'Documents/Memo.PDF').read_bytes(), b'fictional memo')
            self.assertEqual((self.root / 'Documents/blocked.pdf').read_bytes(), b'keep')
            self.assertEqual(self.d.undo(b['id'])['items'][0]['status'], 'undone')
            self.assertEqual(memo.read_bytes(), b'fictional memo')

    def test_windows_scan_reparse_and_unavailable_identity_remain_ineligible(self):
        # A listing's reparse-point refusal must not be overridden by a later
        # path stat. A refreshed stat can also be risky or still lack identity.
        for name in ('enumerated.pdf', 'refreshed.pdf', 'no-identity.pdf', 'vanished.pdf', 'safe.pdf'):
            self.put(name)
        real_lstat = os.lstat

        def lstat(path, *args, **kwargs):
            actual = real_lstat(path, *args, **kwargs)
            path = Path(path)
            if path.parent == self.root:
                if path.name == 'enumerated.pdf':
                    raise AssertionError('Reparse point in directory listing must not be refreshed.')
                if path.name == 'refreshed.pdf':
                    return windows_entry_metadata(actual, attrs=stat.FILE_ATTRIBUTE_REPARSE_POINT, zero_ids=False)
                if path.name == 'no-identity.pdf':
                    return windows_entry_metadata(actual)
                if path.name == 'vanished.pdf':
                    raise FileNotFoundError('Simulated disappearance during scan')
            return actual

        with windows_scan('enumerated.pdf'), mock.patch('folioferry.core.os.lstat', lstat):
            rows = self.rows()
            for name in ('enumerated.pdf', 'refreshed.pdf', 'no-identity.pdf'):
                self.assertEqual(rows[name]['status'], 'excluded')
                self.assertIsNone(rows[name]['signature'])
            self.assertEqual(rows['vanished.pdf']['status'], 'blocked')
            self.assertIsNone(rows['vanished.pdf']['signature'])
            self.assertEqual(rows['safe.pdf']['status'], 'ready')
            self.assertTrue(rows['safe.pdf']['signature'][1])

    def test_source_scope(self):
        self.put('.hidden.pdf')
        self.put('nested/other.pdf')
        self.put('memo.crdownload')
        p = self.d.preview()
        self.assertEqual((p['hidden'], p['folders']), (1, 1))
        self.assertEqual([(x['name'], x['status']) for x in p['rows']], [('memo.crdownload', 'excluded')])

    def test_rule_order_shadow_and_date(self):
        p = self.put('Invoice Camera.PDF')
        os.utime(p, (1704067200, 1704067200))
        r = self.rows()[p.name]
        self.assertEqual(r['destination'], 'Billing/2024/01/Invoice Camera.PDF')
        self.assertEqual(r['shadow'], ['Reading desk'])

    def test_templated_slug_and_extension(self):
        self.d.save_rules([rule('Day/{day}', '{slug}{ext}')])
        self.put('Scope  Ä.txt')
        self.assertRegex(self.rows()['Scope  Ä.txt']['destination'], 'Day/\\d{2}/scope-ä\\.txt')

    def test_many_to_one(self):
        self.d.save_rules([rule('Out', 'same.txt')])
        self.put('a.txt')
        self.put('b.txt')
        self.assertEqual([r['status'] for r in self.rows().values()], ['blocked', 'blocked'])

    def test_alias(self):
        self.put('Memo.PDF')
        self.put('documents/mEmO.Pdf')
        self.assertEqual(self.rows()['Memo.PDF']['status'], 'blocked')

    def test_nfc_alias(self):
        self.put('Résumé.pdf')
        self.put('Documents/' + unicodedata.normalize('NFD', 'Résumé.pdf'))
        self.assertEqual(self.rows()['Résumé.pdf']['status'], 'blocked')

    def test_parent_conflict_and_shared_alias(self):
        self.d.save_rules([rule('', 'Abc', ['a.txt'], 'A'), rule('Abc', '{name}', ['b.txt'], 'B')])
        self.put('a.txt')
        self.put('b.txt')
        self.assertTrue(all((r['status'] == 'blocked' for r in self.rows().values())))
        self.d.save_rules([rule('Abc', '{name}', ['a.txt'], 'A'), rule('ABC', '{name}', ['b.txt'], 'B')])
        self.assertTrue(all((r['status'] == 'blocked' for r in self.rows().values())))

    def test_blocked_parents(self):
        self.d.save_rules([rule()])
        self.put('a.txt')
        self.put('Out')
        self.assertEqual(self.rows()['a.txt']['status'], 'blocked')

    def test_unmatched_noop(self):
        self.put('a.txt')
        self.assertEqual(self.rows()['a.txt']['status'], 'left')
        self.d.save_rules([rule('')])
        self.assertEqual(self.rows()['a.txt']['status'], 'left')

    def test_unsafe_paths_rejected(self):
        for s in ('../outside', '/tmp', '~/../../foo', 'x//y', 'NUL.foo', 'folder.', 'folder ', 'foo:bar', 'x\\back', 'con', 'COM¹', 'BAD*', 'x/{stem.attr}', 'x/{year!s}', 'x/{month:04}', '{0}'):
            with self.subTest(s=s), self.assertRaises(Problem):
                self.d.save_rules([rule(s)])

    def test_reject_bad_sources(self):
        if os.name == 'nt':
            self.skipTest('Some names cannot be created on Windows')
        for n in ['CON.txt', 'foo:bar.txt']:
            self.put(n)
        self.assertTrue(all((r['status'] == 'blocked' for r in self.rows().values())))

    def test_rule_shape(self):
        for r in [None, [{}], [rule(), rule()], [rule(patterns=['a/b'])], [rule(filename='{who}')], [rule(title='')], [rule()] * 101]:
            with self.subTest(r=str(r)[:20]), self.assertRaises(Problem):
                self.d.save_rules(r)

    def test_symlink_and_hardlink_rejected(self):
        self.put('a.pdf')
        os.link(self.root / 'a.pdf', self.root / 'other.pdf')
        self.assertEqual(self.rows()['a.pdf']['status'], 'excluded')
        try:
            (self.root / 'linked.pdf').symlink_to(self.root / 'a.pdf')
        except OSError:
            self.skipTest('Symbolic links not available')
        self.assertEqual(self.rows()['linked.pdf']['status'], 'excluded')

    def test_parent_symlink_rejected(self):
        self.put('c.pdf')
        outside = self.top / 'outside'
        outside.mkdir()
        try:
            (self.root / 'Documents').symlink_to(outside, target_is_directory=True)
        except OSError:
            self.skipTest('Symbolic links not available')
        self.assertEqual(self.rows()['c.pdf']['status'], 'blocked')
        self.assertFalse(list(outside.iterdir()))

    def test_moved_state_survives_restart(self):
        b = self.file()
        self.assertEqual(b['items'][0]['status'], 'moved')
        self.assertFalse((self.root / 'memo.txt').exists())
        self.assertEqual((self.root / 'Out/memo.txt').read_bytes(), b'example')
        other = Desk(self.root, self.home)
        self.assertEqual(other.history()[0]['moved'], 1)
        self.assertEqual(other.rules(), [rule()])
        other.undo(b['id'])
        self.assertEqual((self.root / 'memo.txt').read_bytes(), b'example')
        self.assertTrue((self.root / 'Out').is_dir())
        self.assertEqual(other.history()[0]['undone'], 1)
        with self.assertRaises(Problem):
            other.undo(b['id'])

    def test_stale_list_or_rule(self):
        self.put('a.pdf')
        p = self.d.preview()
        self.put('b.pdf')
        with self.assertRaisesRegex(Problem, 'stale'):
            self.d.apply(p['id'], ['a.pdf'])
        p = self.d.preview()
        self.d.save_rules([])
        with self.assertRaisesRegex(Problem, 'stale'):
            self.d.apply(p['id'], ['a.pdf'])
        self.assertFalse((self.root / 'Documents').exists())

    def test_edit_blocks_whole_undo_even_preserved_mtime(self):
        self.d.save_rules([rule()])
        self.put('a.txt')
        self.put('b.txt')
        b = self.d.apply(self.d.preview()['id'], ['a.txt', 'b.txt'])
        p = self.root / 'Out/a.txt'
        st = p.stat()
        p.write_bytes(b'revised')
        os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))
        with self.assertRaises(Problem):
            self.d.undo(b['id'])
        self.assertFalse((self.root / 'b.txt').exists())
        self.assertEqual(p.read_bytes(), b'revised')

    def test_restore_conflict(self):
        b = self.file()
        self.put('memo.txt', b'new')
        with self.assertRaises(Problem):
            self.d.undo(b['id'])
        self.assertEqual((self.root / 'memo.txt').read_bytes(), b'new')
        self.assertEqual((self.root / 'Out/memo.txt').read_bytes(), b'example')

    def test_noreplace_even_during_race(self):
        self.put('a.txt', b'first')
        self.put('b.txt', b'existing')
        with self.assertRaises(OSError):
            noreplace(self.root / 'a.txt', self.root / 'b.txt')
        self.assertEqual((self.root / 'a.txt').read_bytes(), b'first')
        self.assertEqual((self.root / 'b.txt').read_bytes(), b'existing')

    def test_mid_move_exception_tracks_partial_batch(self):
        self.d.save_rules([rule()])
        self.put('a.txt')
        self.put('b.txt')

        def fail(src, dst):
            if src.name == 'b.txt':
                raise OSError('simulated busy volume')
            noreplace(src, dst)
        with mock.patch('folioferry.ledger.noreplace', fail), self.assertRaisesRegex(Problem, 'Stopped'):
            self.d.apply(self.d.preview()['id'], ['a.txt', 'b.txt'])
        h = self.d.history()[0]
        self.assertEqual((h['moved'], h['skipped']), (1, 1))
        self.d.undo(h['id'])
        self.assertTrue((self.root / 'a.txt').exists())

    def test_process_interruption_after_rename(self):
        self.d.save_rules([rule()])
        self.put('a.txt')
        self.put('b.txt')

        def stop(src, dst):
            noreplace(src, dst)
            raise KeyboardInterrupt
        with mock.patch('folioferry.ledger.noreplace', stop), self.assertRaises(KeyboardInterrupt):
            self.d.apply(self.d.preview()['id'], ['a.txt', 'b.txt'])
        h = self.d.reconcile()[0]
        self.assertEqual((h['moved'], h['skipped'], h['inspect']), (1, 1, 0))
        self.d.undo(h['id'])
        self.assertTrue((self.root / 'b.txt').exists())

    def test_unknown_recovery_doesnt_guess(self):
        b = self.file()
        with self.d.connection() as c:
            c.execute("UPDATE moves SET status='moving'")
        self.put('memo.txt', b'replacement')
        self.assertEqual(self.d.reconcile()[0]['inspect'], 1)
        with self.assertRaises(Problem):
            self.d.undo(b['id'])
        self.assertEqual((self.root / 'memo.txt').read_bytes(), b'replacement')

    def test_recreated_root_does_not_inherit_old_journal(self):
        b = self.file()
        self.root.rename(self.top / 'old-intake')
        self.root.mkdir()
        self.put('memo.txt', b'new')
        with self.assertRaisesRegex(Problem, 'replaced'):
            self.d.undo(b['id'])
        new = Desk(self.root, self.home)
        self.assertEqual(new.history(), [])
        self.assertEqual((self.root / 'memo.txt').read_bytes(), b'new')

    def test_interrupted_undo_after_rename(self):
        b = self.file()

        def stop(src, dst):
            noreplace(src, dst)
            raise KeyboardInterrupt
        with mock.patch('folioferry.ledger.noreplace', stop), self.assertRaises(KeyboardInterrupt):
            self.d.undo(b['id'])
        h = self.d.reconcile()[0]
        self.assertEqual((h['undone'], h['inspect']), (1, 0))
        self.assertEqual((self.root / 'memo.txt').read_bytes(), b'example')

    def test_force_concurrent_writer_rejected(self):
        with self.d.lock(), self.assertRaises(Problem):
            self.d.save_rules([])

    def test_forbid_state_in_input(self):
        with self.assertRaises(Problem):
            Desk(self.root, self.root / 'app')

    def test_reject_invalid_selection(self):
        self.put('memo.pdf')
        self.put('keep.txt')
        p = self.d.preview()
        for names in ([], ['memo.pdf', 'memo.pdf'], ['../x'], ['keep.txt'], 'memo.pdf'):
            with self.subTest(names=names), self.assertRaises(Problem):
                self.d.apply(p['id'], names)

    def test_seeded_catalog_boundaries_and_bytes(self):
        rng = random.Random(114337)
        files = {f"sample {i:04}.{rng.choice(['txt', 'pdf', 'png', 'csv'])}": rng.randbytes(64) for i in range(503)}
        for n, data in files.items():
            self.put(n, data)
        p = self.d.preview()
        select = [x['name'] for x in p['rows'] if x['status'] == 'ready' and rng.randrange(2)]
        b = self.d.apply(p['id'], select)
        self.assertEqual(len(b['items']), len(select))
        for r in b['items']:
            self.assertEqual((self.root / r['dst']).read_bytes(), files[r['src']])
        self.d.undo(b['id'])
        self.assertEqual({p.name: p.read_bytes() for p in self.root.iterdir() if p.is_file()}, files)

    def test_read_only_browser_requests(self):
        self.put('receipt.pdf')
        s, url = server(self.d)
        t = threading.Thread(target=s.serve_forever)
        t.start()
        self.addCleanup(lambda: (s.shutdown(), t.join(), s.server_close()))

        def req(method, path, obj=None, auth=True, extra=None):
            c = http.client.HTTPConnection('127.0.0.1', s.server_port)
            headers = {'Content-Type': 'application/json', 'Origin': url.split('/#')[0]}
            if auth:
                headers['X-Folio-Session'] = url.split('#')[1]
            headers.update(extra or {})
            c.request(method, path, json.dumps(obj) if obj is not None else None, headers)
            r = c.getresponse()
            data = r.read()
            c.close()
            return (r.status, data)
        self.assertEqual(req('GET', '/')[0], 200)
        self.assertEqual(req('GET', '/api/desk', auth=False)[0], 403)
        self.assertEqual(req('GET', '/api/desk', extra={'Host': 'untrusted.invalid'})[0], 403)
        x = json.loads(req('GET', '/api/desk')[1])
        payload = {'plan': x['plan']['id'], 'names': ['receipt.pdf']}
        self.assertEqual(req('POST', '/api/apply', payload, extra={'Origin': 'https://example.org'})[0], 403)
        h, b = req('POST', '/api/apply', payload)
        self.assertEqual(h, 200)
        b = json.loads(b)
        h, d = req('GET', '/api/batch/' + b['id'])
        self.assertEqual(json.loads(d)['items'][0]['status'], 'moved')
        h, d = req('POST', '/api/undo', {'batch': b['id']})
        self.assertEqual((h, json.loads(d)['items'][0]['status']), (200, 'undone'))
        self.assertEqual(req('POST', '/api/apply', {'plan': 'bad', 'names': ['receipt.pdf']})[0], 409)

    def test_cli_entrypoint(self):
        self.put('paper.pdf', b'x')
        args = [sys.executable, '-m', 'folioferry', '--state', str(self.home)]

        def go(*a):
            return subprocess.run(args + list(a), capture_output=True, text=True)
        plan = go('plan', str(self.root))
        self.assertEqual(plan.returncode, 0, plan.stderr)
        p = json.loads(plan.stdout)
        b = go('apply', str(self.root), '--confirm', p['id'], '--file', 'paper.pdf')
        self.assertEqual(b.returncode, 0, b.stderr)
        bid = json.loads(b.stdout)['id']
        self.assertEqual(go('apply', str(self.root), '--confirm', p['id'], '--file', 'paper.pdf').returncode, 2)
        self.assertEqual(json.loads(go('history', str(self.root)).stdout)[0]['id'], bid)
        self.assertEqual(go('undo', str(self.root), bid).returncode, 0)
        self.assertEqual((self.root / 'paper.pdf').read_bytes(), b'x')
if __name__ == '__main__':
    unittest.main()
