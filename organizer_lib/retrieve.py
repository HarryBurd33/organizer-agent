"""Small search responses and resumable dependency-aware section reads."""
from collections import deque
import json
import re
import unicodedata
from .common import Fault, encoded
from .library import open_generation, read_body, source_fresh, inventory, key


def budget(c, value):
    if value < 512 or value > c['limits']['max_response_chars']:
        raise Fault('BUDGET', f'max_chars must be 512..{c["limits"]["max_response_chars"]}; units are Unicode characters including the entire JSON line.')
    return value


def meta(db, ident):
    row = db.execute('SELECT meta FROM sections WHERE id=?', (ident,)).fetchone()
    if row is None:
        raise Fault('NOT_FOUND', 'Unknown section ID; use search to obtain an ID.')
    return json.loads(row[0])


def search(c, query, limit=5, offset=0, max_chars=3000, generation=None):
    cap = budget(c, max_chars)
    if not isinstance(query, str) or not query.strip() or len(query) > 1000:
        raise Fault('QUERY', 'Supply 1..1000 characters of search text.')
    if not 0 <= limit <= 50 or offset < 0:
        raise Fault('INPUT', 'Search limit is 0..50; offset is nonnegative.')
    terms = re.findall(r'\w+', unicodedata.normalize('NFC', query))
    if not terms:
        raise Fault('QUERY', 'Query needs searchable letters or numbers.')
    expr = ' AND '.join('"' + t.replace('"', '""') + '"' for t in terms)
    gid, folder, manifest, sums, db = open_generation(c, generation)
    verified = set()
    try:
        count = db.execute('SELECT count(*) FROM search WHERE search MATCH ?', (expr,)).fetchone()[0]
        rows = db.execute('SELECT id FROM search WHERE search MATCH ? ORDER BY bm25(search), id LIMIT ? OFFSET ?', (expr, limit, offset)).fetchall()
        response = {'status': 'ok' if count else 'no_match', 'generation': gid, 'matches': count,
                    'results': [], 'next_offset': offset if count > offset else None}
        for row in rows:
            s = meta(db, row[0])
            source_fresh(c, s)
            # Check compiled range before exposing an ID as current.
            read_body(folder, sums, s, verified)
            entry = {k:s[k] for k in ('id','title','description','source','path','part','parts','topic')}
            response['results'].append(entry)
            response['next_offset'] = offset + len(response['results']) if count > offset + len(response['results']) else None
            if len(encoded(response)) > cap:
                response['results'].pop()
                response['next_offset'] = offset + len(response['results'])
                if not response['results']:
                    raise Fault('BUDGET_TOO_SMALL', 'First result metadata does not fit; raise max_chars.')
                break
        return response
    finally:
        db.close()


def read_section(c, ident, max_chars=6000, generation=None, cursor=None):
    cap = budget(c, max_chars)
    gid, folder, manifest, sums, db = open_generation(c, generation)
    verified = set()
    try:
        queue, seen, plan, unresolved = deque([ident]), set(), [], set()
        while queue:
            item = queue.popleft()
            if item in seen:
                continue
            if len(seen) >= c['limits']['max_dependencies'] + 1:
                raise Fault('DEPENDENCY_LIMIT', 'Required section closure exceeds max_dependencies; narrow task or explicitly raise the limit.')
            seen.add(item)
            s = meta(db, item)
            plan.append(s)
            unresolved.update(s['unresolved_dependencies'])
            queue.extend(s['dependencies'])
        index, char = 0, 0
        if cursor:
            try:
                cg, ci, index, char = cursor.split(':')
                index, char = int(index), int(char)
            except (ValueError, AttributeError) as e:
                raise Fault('CURSOR', 'Invalid cursor; use only the returned next_cursor.') from e
            if cg != gid or ci != ident:
                raise Fault('STALE_GENERATION', 'Cursor belongs to a different generation/section; repeat search.')
            if not 0 <= index < len(plan) or char < 0:
                raise Fault('CURSOR', 'Cursor is outside the dependency plan.')
        result = {'status': 'ok', 'generation': gid, 'root_id': ident, 'sections': [],
                  'unresolved_dependencies': sorted(unresolved), 'complete': False,
                  'requires_previous_pages': bool(cursor), 'bundle_end': False, 'next_cursor': None}
        if len(encoded(result)) > cap:
            raise Fault('BUDGET_TOO_SMALL', 'Dependency diagnostics do not fit; raise max_chars.')
        while index < len(plan):
            s = plan[index]
            source_fresh(c, s)
            body = read_body(folder, sums, s, verified)
            if char > len(body):
                raise Fault('CURSOR', 'Cursor is beyond section content.')
            item = {'id': s['id'], 'title': s['title'], 'source': s['source'], 'path': s['path'],
                    'source_hash': s['source_hash'], 'original_uri': s['original_uri'],
                    'line_start': s['line_start'], 'start_char': char, 'end_char': char,
                    'extraction_notes': s['extraction_notes'], 'section_end': False, 'content': ''}
            def proposal(n):
                end = char + n
                finished = end == len(body)
                next_index, next_char = (index+1, 0) if finished else (index, end)
                done = next_index == len(plan)
                entry = dict(item, content=body[char:end], end_char=end, section_end=finished)
                return dict(result, sections=result['sections']+[entry],
                            bundle_end=done, complete=done and not cursor and not unresolved,
                            next_cursor=None if done else f'{gid}:{ident}:{next_index}:{next_char}')
            # Finishing a section shortens its cursor, especially at the end of
            # the bundle. Only the partial-section proposals grow monotonically.
            remaining = len(body) - char
            # JSON string encoding cannot shorten the content itself.
            if remaining <= cap:
                complete = proposal(remaining)
                if len(encoded(complete)) <= cap:
                    result = complete
                    index, char = index+1, 0
                    continue
            lo, hi, best = 0, min(remaining - 1, cap), None
            while lo <= hi:
                n = (lo+hi)//2
                candidate = proposal(n)
                if len(encoded(candidate)) <= cap:
                    best, lo = candidate, n+1
                else:
                    hi = n-1
            if best is None or best['sections'][-1]['end_char'] == char:
                if not result['sections']:
                    raise Fault('BUDGET_TOO_SMALL', 'Section metadata plus content cannot fit; raise max_chars.')
                break
            result = best
            break
        return result
    finally:
        db.close()


def validate(c):
    gid, folder, manifest, sums, db = open_generation(c)
    verified = set()
    try:
        current = inventory(c)
        expected = {(key(x), x.get('sha256')) for x in manifest['files']}
        actual = {(key(x), x.get('sha256')) for x in current}
        if expected != actual:
            raise Fault('STALE_SOURCE', 'Inventory changed since compilation; compile again.')
        for s in manifest['sections']:
            source_fresh(c, s)
            read_body(folder, sums, s, verified)
            indexed = meta(db, s['id'])
            if indexed != s:
                raise Fault('STALE_INDEX', 'Manifest and section index disagree.')
            for dependency in s['dependencies']:
                meta(db, dependency)
        if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise Fault('STALE_INDEX', 'SQLite integrity check failed.')
        return {'status': 'valid', 'generation': gid, 'files': len(current), 'sections': len(manifest['sections']),
                'unresolved_dependency_count': sum(len(s['unresolved_dependencies']) for s in manifest['sections'])}
    finally:
        db.close()
