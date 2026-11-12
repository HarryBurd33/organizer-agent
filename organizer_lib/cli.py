import argparse
from collections import Counter
from pathlib import Path
import sys
import sqlite3
from .common import Fault, atomic_json, config_read, encoded, library_lock, safe_read
from .extract import extract
from .library import compile_library, inventory, excluded_name
from .retrieve import budget, read_section, search, validate


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Fault('INPUT', message)


def parser():
    p = Parser(description='Manual local library: inventory → preview/topic rules → compile → search → read → validate.')
    p.add_argument('--config', required=True, help='JSON configuration with explicit source roots and separate library')
    sub = p.add_subparsers(dest='command', required=True)
    for command in ('inventory','compile','validate'):
        q = sub.add_parser(command)
        q.add_argument('--max-chars', type=int, default=3000)
        if command == 'inventory':
            q.add_argument('--offset', type=int, default=0)
            q.add_argument('--limit', type=int, default=10)
    q = sub.add_parser('preview')
    q.add_argument('--source', required=True)
    q.add_argument('--path', required=True)
    q.add_argument('--offset', type=int, default=0)
    q.add_argument('--max-chars', type=int, default=3000)
    q = sub.add_parser('search')
    q.add_argument('query')
    q.add_argument('--limit', type=int, default=5)
    q.add_argument('--offset', type=int, default=0)
    q.add_argument('--generation')
    q.add_argument('--max-chars', type=int, default=3000)
    q = sub.add_parser('read')
    q.add_argument('id')
    q.add_argument('--generation')
    q.add_argument('--cursor')
    q.add_argument('--max-chars', type=int, default=6000)
    return p


def run(a):
    c = config_read(a.config)
    cap = budget(c, a.max_chars)
    if a.command == 'inventory':
        if a.offset < 0 or not 0 <= a.limit <= 50:
            raise Fault('INPUT', 'Inventory offset must be nonnegative and limit 0..50.')
        with library_lock(c) as lib:
            files = inventory(c)
            atomic_json(lib / 'inventory.json', {'files': files})
            response = {'status':'inventoried', 'counts':dict(Counter(x['status'] for x in files)),
                        'report':str(lib/'inventory.json'), 'entries':[], 'next_offset':a.offset if a.offset<len(files) else None,
                        'note':'Excluded directories are not enumerated; previews are source data.'}
            for item in files[a.offset:a.offset+a.limit]:
                response['entries'].append({k:v for k,v in item.items() if k in ('source','path','status','bytes','reason')})
                n = a.offset+len(response['entries'])
                response['next_offset'] = n if n<len(files) else None
                if len(encoded(response)) > cap:
                    response['entries'].pop()
                    response['next_offset'] = a.offset+len(response['entries'])
                    if not response['entries']:
                        raise Fault('BUDGET_TOO_SMALL','Inventory metadata does not fit; raise max_chars.')
                    break
            return response
    if a.command == 'compile':
        return compile_library(c)
    if a.command == 'validate':
        return validate(c)
    if a.command == 'search':
        return search(c, a.query, a.limit, a.offset, cap, a.generation)
    if a.command == 'read':
        return read_section(c, a.id, cap, a.generation, a.cursor)
    if a.command == 'preview':
        roots = {s['id']:s['path'] for s in c['sources']}
        if a.source not in roots or a.offset < 0:
            raise Fault('INPUT', 'Unknown source ID or negative offset.')
        if any(excluded_name(x) for x in Path(a.path).parts):
            raise Fault('EXCLUDED', 'Path is excluded by policy.')
        allowed = next((x for x in inventory(c) if x['source'] == a.source and x['path'] == a.path), None)
        if not allowed or allowed['status'] != 'candidate':
            raise Fault('EXCLUDED', 'Path is not an allowed readable candidate.')
        text, notes = extract(safe_read(roots[a.source], a.path, c['limits']['max_file_bytes']), Path(a.path).suffix.lower(), c['limits'])
        if a.offset > len(text):
            raise Fault('INPUT', 'Offset exceeds extracted content.')
        result = {'status':'ok','source':a.source,'path':a.path,'notes':notes,'offset':a.offset,'content':'','next_offset':None}
        lo, hi, best = 0, len(text)-a.offset, None
        while lo <= hi:
            n=(lo+hi)//2
            candidate=dict(result,content=text[a.offset:a.offset+n],next_offset=a.offset+n if a.offset+n<len(text) else None)
            if len(encoded(candidate)) <= cap:
                best, lo = candidate, n+1
            else:
                hi=n-1
        if best is None or (text[a.offset:] and not best['content']):
            raise Fault('BUDGET_TOO_SMALL', 'Preview metadata cannot fit; raise max_chars.')
        return best


def main():
    try:
        a = parser().parse_args()
        result = run(a)
        raw = encoded(result)
        if len(raw) > a.max_chars:
            raise Fault('BUDGET_TOO_SMALL', 'Result metadata exceeds max_chars; raise the limit.')
        sys.stdout.write(raw)
    except (Fault, OSError, ValueError, sqlite3.Error) as e:
        # Never print parser tracebacks, source content or exception reprs into model context.
        error = {'status':'error','code': e.code if isinstance(e, Fault) else 'IO',
                 'message': e.message if isinstance(e, Fault) else 'Local IO or input failure; inspect configuration and permissions.'}
        # Parse failures precede the args object; every diagnostic fits the
        # minimum valid budget, even when it echoes a very long argument.
        error_cap = 512
        if len(encoded(error)) > error_cap:
            error['message'] = 'Input or metadata is too large; inspect the local configuration.'
        sys.stdout.write(encoded(error))
        sys.exit(2)
