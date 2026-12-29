import argparse
import json
from pathlib import Path
import sys
import tempfile
from . import __version__
from .core import Problem
from .ledger import Desk
from .localui import launch

def sample(where):
    root = where / 'Incoming'
    root.mkdir()
    for name, data in {'invoice-1048.pdf': b'Fake example invoice', 'receipt-cafe.pdf': b'Fictional receipt', 'Site photo 06.jpg': b'Fictional photograph', 'Volunteer-hours.csv': b'date,hours\n2026-01-03,2\n', 'Kitchen notes.txt': b'Keep this here', 'handbook.pdf': b'Version 2', 'book.epub.part': b'Incomplete example'}.items():
        (root / name).write_bytes(data)
    (root / 'Documents').mkdir()
    (root / 'Documents' / 'handbook.pdf').write_bytes(b'Existing version')
    return Desk(root, where / 'State')

def main(argv=None):
    p = argparse.ArgumentParser(prog='folioferry', description='Review, route and undo a flat intake folder; no overwrites or automatic deletion.')
    p.add_argument('--version', action='version', version=__version__)
    p.add_argument('--state', type=Path, help='private state directory outside the intake folder')
    sp = p.add_subparsers(dest='cmd', required=True)
    for name in ('demo', 'desk', 'plan', 'apply', 'history', 'show', 'undo', 'rules', 'reconcile'):
        q = sp.add_parser(name)
        if name != 'demo':
            q.add_argument('folder', type=Path)
        if name in ('demo', 'desk'):
            q.add_argument('--no-browser', action='store_true')
            q.add_argument('--port', type=int, default=0)
        if name == 'apply':
            q.add_argument('--confirm', required=True, help='exact SHA-256 preview ID')
            q.add_argument('--file', action='append', required=True, help='ready input basename, repeat as needed')
        if name in ('undo', 'show'):
            q.add_argument('batch')
        if name == 'rules':
            q.add_argument('--import-json', type=Path, help='load a saved set of rules')
    a = p.parse_args(argv)
    try:
        if a.cmd == 'demo':
            tmp = Path(tempfile.mkdtemp(prefix='folioferry-demo-')).resolve()
            print(f'Synthetic demo; files remain in {tmp} after exit.', flush=True)
            launch(sample(tmp), a.no_browser, a.port)
            return 0
        d = Desk(a.folder, a.state)
        if a.cmd == 'desk':
            launch(d, a.no_browser, a.port)
            return 0
        if a.cmd == 'plan':
            x = d.preview()
        elif a.cmd == 'apply':
            x = d.apply(a.confirm, a.file)
        elif a.cmd == 'history':
            x = d.history()
        elif a.cmd == 'show':
            x = d.batch(a.batch)
        elif a.cmd == 'undo':
            x = d.undo(a.batch)
        elif a.cmd == 'reconcile':
            x = d.reconcile()
        elif a.cmd == 'rules':
            x = d.save_rules(json.loads(a.import_json.read_text(encoding='utf-8'))) if a.import_json else d.rules()
        print(json.dumps(x, indent=2, ensure_ascii=True))
        return 0
    except (ValueError, OSError) as e:
        print('FolioFerry:', e, file=sys.stderr)
        return 2
if __name__ == '__main__':
    sys.exit(main())
