"""Pure routing, portable pathname checks, and a no-write preview."""
from __future__ import annotations
import datetime as dt
import fnmatch
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import string
import unicodedata

class Problem(ValueError):
    """Something that needs attention before this request can continue."""
DEFAULT = [dict(title='Billing papers', patterns=['*invoice*.pdf', '*receipt*.pdf'], folder='Billing/{year}/{month}', filename='{name}'), dict(title='Reading desk', patterns=['*.pdf', '*.epub', '*.docx', '*.odt'], folder='Documents', filename='{name}'), dict(title='Photographs', patterns=['*.jpg', '*.jpeg', '*.png', '*.heic', '*.webp'], folder='Pictures/{year}/{month}', filename='{name}'), dict(title='Data exports', patterns=['*.csv', '*.tsv', '*.xlsx'], folder='Exports/{year}', filename='{name}')]
INCOMPLETE = {'.part', '.crdownload', '.download', '.partial', '.tmp'}
TOKENS = {'name', 'stem', 'ext', 'slug', 'year', 'month', 'day'}
RESERVED = re.compile('^(?:CON|PRN|AUX|NUL|CONIN\\$|CONOUT\\$|(?:COM|LPT)[1-9¹²³])(?:\\..*)?$', re.I)

def cf(s):
    return unicodedata.normalize('NFC', s).casefold()

def encode(obj):
    return json.dumps(obj, ensure_ascii=True, sort_keys=True, separators=(',', ':')).encode('ascii')

def digest(obj):
    return hashlib.sha256(encode(obj)).hexdigest()

def leaf(s):
    if not isinstance(s, str) or not s or s in ('.', '..') or s.startswith('.') or s.endswith(('.', ' ')) or (len(s.encode('utf-8')) > 240) or any((ord(c) < 32 or ord(c) == 127 or c in '<>:"/\\|?*' for c in s)) or RESERVED.fullmatch(s):
        raise Problem(f'Not a portable file or folder name: {s!r}')
    return s

def template(s):
    if not isinstance(s, str) or not 1 <= len(s) <= 240:
        raise Problem('A template must be between 1 and 240 characters.')
    try:
        for _, key, spec, conv in string.Formatter().parse(s):
            if key is not None and (key not in TOKENS or spec or conv):
                raise Problem(f'Unsupported placeholder in {s!r}')
        leaf(s.format_map(dict.fromkeys(TOKENS, 'sample')))
    except (ValueError, KeyError, IndexError) as e:
        raise Problem(f'Invalid template {s!r}: {e}') from e
    return s

def validate(rules):
    if not isinstance(rules, list) or len(rules) > 100:
        raise Problem('Use a list of at most 100 rules.')
    seen = set()
    for i, r in enumerate(rules, 1):
        if not isinstance(r, dict) or set(r) != {'title', 'patterns', 'folder', 'filename'}:
            raise Problem(f'Rule {i}: expected title, patterns, folder and filename.')
        title, pats, folder = (r['title'], r['patterns'], r['folder'])
        if not isinstance(title, str) or not title.strip() or len(title) > 100 or (cf(title) in seen):
            raise Problem(f'Rule {i}: use a short, unique title.')
        seen.add(cf(title))
        if not isinstance(pats, list) or not 1 <= len(pats) <= 30 or any((not isinstance(p, str) or not p or len(p) > 160 or ('/' in p) or ('\\' in p) or ('\x00' in p) for p in pats)):
            raise Problem(f'Rule {i}: one to thirty filename patterns (no paths).')
        if not isinstance(folder, str) or len(folder) > 320 or len(folder.split('/')) > 8:
            raise Problem(f'Rule {i}: destination has at most eight folder levels.')
        if folder:
            for part in folder.split('/'):
                template(part)
        template(r['filename'])
    return rules

def risky(st):
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, 'st_file_attributes', 0) & 1024)

def regular(st):
    return stat.S_ISREG(st.st_mode) and (not risky(st)) and (st.st_nlink == 1) and (st.st_ino != 0)

def signature(st):
    return [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns]

def checked_root(root):
    # Reject links/junctions on the selected path before resolving any of them.
    root = Path(os.path.abspath(root))
    for item in [*reversed(root.parents), root]:
        s = item.lstat()
        if risky(s) or not stat.S_ISDIR(s.st_mode):
            raise Problem('Choose a real folder, not a link or junction.')
    if root == root.parent:
        raise Problem('Choose an intake folder, not the entire drive.')
    return root

def route(name, stamp, rules):
    matched = [r for r in rules if any((fnmatch.fnmatchcase(cf(name), cf(p)) for p in r['patterns']))]
    if not matched:
        return ('', '', [])
    r = matched[0]
    p = Path(name)
    t = dt.datetime.fromtimestamp(stamp, dt.timezone.utc)
    vals = dict(name=name, stem=p.stem, ext=p.suffix, slug=re.sub('[^\\w]+', '-', p.stem, flags=re.UNICODE).strip('-').lower() or 'file', year=f'{t.year:04}', month=f'{t.month:02}', day=f'{t.day:02}')
    parts = [leaf(s.format_map(vals)) for s in r['folder'].split('/') if s] + [leaf(r['filename'].format_map(vals))]
    return ('/'.join(parts), r['title'], [o['title'] for o in matched[1:]])

def destcheck(root, rel, cache=None):
    parent = root
    for i, part in enumerate(rel.split('/')):
        leaf(part)
        if cache is not None and parent in cache:
            index = cache[parent]
        else:
            try:
                names = os.listdir(parent)
            except FileNotFoundError:
                return
            index = {}
            for n in names:
                index.setdefault(cf(n), []).append(n)
            if cache is not None:
                cache[parent] = index
        matches = index.get(cf(part), [])
        if not matches:
            return
        if len(matches) != 1 or matches[0] != part:
            raise Problem(f'Case or Unicode alias already exists: {part}')
        if i == rel.count('/'):
            raise Problem('Destination already exists.')
        parent = parent / part
        s = parent.lstat()
        if risky(s) or not stat.S_ISDIR(s.st_mode):
            raise Problem(f'Destination parent is not a regular folder: {part}')
        if s.st_dev != root.stat().st_dev:
            raise Problem('Destination crosses a filesystem boundary.')

def preview(root, rules):
    root = checked_root(root)
    validate(rules)
    rows = []
    cache = {}
    wanted = {}
    hidden = 0
    dirs = 0
    with os.scandir(root) as entries:
        for e in entries:
            name = e.name
            if name.startswith('.'):
                hidden += 1
                continue
            item = dict(name=name, destination='', rule='', shadow=[], status='left', reason='No matching rule.', signature=None)
            try:
                st = e.stat(follow_symlinks=False)
                # Windows DirEntry.stat leaves st_ino, st_dev and st_nlink at zero.
                # Refresh an otherwise ordinary candidate by path without following
                # links; keep the initial reparse-point refusal and recheck the
                # refreshed metadata with regular() below (including hard links).
                if stat.S_ISREG(st.st_mode) and not risky(st) and (not st.st_ino or not st.st_nlink):
                    st = os.lstat(e.path)
                if stat.S_ISDIR(st.st_mode) and (not risky(st)):
                    dirs += 1
                    continue
                if not regular(st):
                    item.update(status='excluded', reason='Link, special file, or unavailable file identity.')
                elif Path(name).suffix.lower() in INCOMPLETE:
                    item.update(status='excluded', reason='Looks like an incomplete download.')
                else:
                    leaf(name)
                    item['signature'] = signature(st)
                    dest, rule, shadow = route(name, st.st_mtime, rules)
                    item.update(destination=dest, rule=rule, shadow=shadow)
                    if dest:
                        if dest == name:
                            item.update(reason='Already named correctly.')
                        else:
                            wanted.setdefault(tuple(map(cf, dest.split('/'))), []).append(item)
                            destcheck(root, dest, cache)
                            item.update(status='ready', reason='First matching rule.' if shadow else 'Matches this rule.')
            except (OSError, ValueError, OverflowError) as ex:
                item.update(status='blocked', reason=str(ex))
            rows.append(item)
    # Reject conflicting files AND parent/file and alternative folder-spelling conflicts.
    components = {}
    for key, items in wanted.items():
        for item in items:
            bits = item['destination'].split('/')
            for n in range(1, len(bits) + 1):
                components.setdefault(key[:n], set()).add(tuple(bits[:n]))
    parents = {k[:i] for k in wanted for i in range(1, len(k))}
    for key, items in wanted.items():
        reason = None
        if len(items) > 1:
            reason = 'Multiple inputs would have the same destination.'
        if any((len(components[key[:n]]) > 1 for n in range(1, len(key) + 1))):
            reason = 'Inconsistent spelling of a shared destination.'
        if any((key[:n] in wanted for n in range(1, len(key)))) or key in parents:
            reason = 'A proposed file is also needed as a folder.'
        if reason:
            for item in items:
                item.update(status='blocked', reason=reason)
    rows.sort(key=lambda x: (cf(x['name']), x['name']))
    doc = dict(root=str(root), rows=rows, hidden=hidden, folders=dirs)
    return {**doc, 'id': digest([str(root), rules, rows])}
