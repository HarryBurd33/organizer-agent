"""Configuration, bounded IO, and explicit local-library ownership."""
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat


class Fault(Exception):
    def __init__(self, code, message):
        self.code, self.message = code, message
        super().__init__(message)


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')) + '\n'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def file_hash(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(65536), b''):
            h.update(block)
    return h.hexdigest()


def json_read(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError) as e:
        raise Fault('INVALID_JSON', f'Cannot read JSON: {path}') from e


def atomic_json(path, value):
    path = Path(path)
    temp = path.with_name(path.name + '.tmp')
    with temp.open('w', encoding='utf-8') as f:
        f.write(encoded(value))
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp, path)


DEFAULT_LIMITS = dict(max_files=2000, max_file_bytes=8_000_000,
                      max_extracted_chars=2_000_000, max_library_bytes=64_000_000,
                      section_chars=6000, extract_seconds=10, max_dependencies=32,
                      max_run_seconds=600, max_response_chars=12000)
IDENT = re.compile(r'^[a-z0-9][a-z0-9-]{0,63}$')


def config_read(path):
    path = Path(path).resolve()
    c = json_read(path)
    if not isinstance(c, dict) or type(c.get('schema_version')) is not int or c.get('schema_version') != 1:
        raise Fault('CONFIG', 'Expected schema_version 1 object.')
    if not isinstance(c.get('sources'), list) or not c['sources']:
        raise Fault('CONFIG', 'Supply an explicit nonempty sources allowlist; no automatic scan.')
    if not isinstance(c.get('limits', {}), dict):
        raise Fault('CONFIG', 'limits must be an object of positive integers.')
    c['limits'] = dict(DEFAULT_LIMITS, **c.get('limits', {}))
    for key, value in c['limits'].items():
        if key not in DEFAULT_LIMITS or isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise Fault('CONFIG', f'Invalid positive integer limit: {key}')
    if c['limits']['section_chars'] < 128:
        raise Fault('CONFIG', 'section_chars must be at least 128.')
    seen = set()
    for source in c['sources']:
        if not isinstance(source, dict) or not isinstance(source.get('id'), str) or not IDENT.fullmatch(source['id']):
            raise Fault('CONFIG', 'Every source needs a lowercase ID.')
        if source['id'] in seen or not isinstance(source.get('path'), str) or not source['path']:
            raise Fault('CONFIG', 'Duplicate source ID or missing source path.')
        seen.add(source['id'])
        p = Path(source['path']).expanduser()
        p = p if p.is_absolute() else path.parent / p
        if p.is_symlink() or not p.is_dir():
            raise Fault('CONFIG', 'Source roots must be existing non-symlink directories.')
        source['path'] = str(p.resolve())
    roots = [Path(s['path']) for s in c['sources']]
    if any(a == b or a in b.parents or b in a.parents for i, a in enumerate(roots) for b in roots[i+1:]):
        raise Fault('CONFIG', 'Source roots must not overlap.')
    if not isinstance(c.get('library'), str) or not c['library']:
        raise Fault('CONFIG', 'A separate library output path is required.')
    p = Path(c['library']).expanduser()
    p = p if p.is_absolute() else path.parent / p
    if p.is_symlink():
        raise Fault('CONFIG', 'Library cannot be a symlink.')
    c['library'] = str(p.resolve())
    if any(Path(c['library']) == r or Path(c['library']) in r.parents for r in roots):
        raise Fault('CONFIG', 'Library must not equal or contain a source root.')
    topics = c.get('topics', [])
    if not isinstance(topics, list):
        raise Fault('CONFIG', 'topics must be a list.')
    names = set()
    for t in topics:
        if not isinstance(t, dict) or not isinstance(t.get('id'), str) or not IDENT.fullmatch(t['id']) or t['id'].startswith('unresolved-'):
            raise Fault('CONFIG', 'Invalid/reserved topic ID.')
        if t['id'] in names or not isinstance(t.get('title'), str) or not t['title'].strip():
            raise Fault('CONFIG', 'Topic IDs must be unique and titles nonempty.')
        names.add(t['id'])
        if not isinstance(t.get('rules', []), list):
            raise Fault('CONFIG', 'Topic rules must be a list.')
        for rule in t.get('rules', []):
            if not isinstance(rule, dict) or not isinstance(rule.get('source'), str) or rule['source'] not in seen or not isinstance(rule.get('glob'), str) or not rule['glob']:
                raise Fault('CONFIG', 'Each topic rule requires a known source ID and nonempty glob.')
    if not isinstance(c.get('dependencies', {}), dict):
        raise Fault('CONFIG', 'dependencies must map source:path to lists of source:path references.')
    for key, values in c.get('dependencies', {}).items():
        if not isinstance(key, str) or not isinstance(values, list) or any(not isinstance(v, str) for v in values):
            raise Fault('CONFIG', 'Invalid dependency map.')
    if not isinstance(c.get('exclude', []), list) or any(not isinstance(p, str) or not p for p in c.get('exclude', [])):
        raise Fault('CONFIG', 'exclude must be a list of nonempty glob strings.')
    c['topics'] = topics
    c['_config'] = str(path)
    return c


def relative_parts(rel):
    p = PurePosixPath(rel)
    if not rel or p.is_absolute() or any(x in ('..', '') for x in p.parts):
        raise Fault('PATH', 'Expected a relative path without traversal.')
    return p.parts


def safe_read(root, rel, limit):
    """Walk directory descriptors without following source symlinks, then cap bytes."""
    parts = relative_parts(rel)
    flags = os.O_RDONLY | os.O_NOFOLLOW
    fd = os.open(root, flags | os.O_DIRECTORY)
    try:
        for part in parts[:-1]:
            child = os.open(part, flags | os.O_DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
        leaf = os.open(parts[-1], flags | os.O_NONBLOCK, dir_fd=fd)
        with os.fdopen(leaf, 'rb') as f:
            before = os.fstat(f.fileno())
            if not stat.S_ISREG(before.st_mode):
                raise Fault('UNSUPPORTED', 'Not a regular file.')
            if not before.st_mode & 0o444:
                raise Fault('UNREADABLE', 'File has no read permission bits.')
            if before.st_size > limit:
                raise Fault('FILE_LIMIT', 'Source exceeds max_file_bytes.')
            data = f.read(limit + 1)
            after = os.fstat(f.fileno())
            if len(data) > limit:
                raise Fault('FILE_LIMIT', 'Source exceeds max_file_bytes.')
            if (before.st_size, before.st_mtime_ns, before.st_ino) != (after.st_size, after.st_mtime_ns, after.st_ino):
                raise Fault('SOURCE_CHANGED', 'Source changed during read; rerun after it settles.')
            return data
    finally:
        os.close(fd)


@contextlib.contextmanager
def library_lock(c):
    lib = Path(c['library'])
    if lib.exists() and not (lib / '.organizer-library').is_file():
        if any(lib.iterdir()):
            raise Fault('OUTPUT', 'Refusing nonempty unmarked library directory.')
    lib.mkdir(parents=True, exist_ok=True)
    for child in lib.iterdir():
        if child.is_symlink():
            raise Fault('OUTPUT', 'Library must not contain symlink entries.')
    fd = os.open(lib / '.writer.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as e:
            raise Fault('BUSY', 'Another writer holds this library; do not retry until it finishes.') from e
        if not (lib / '.organizer-library').exists():
            (lib / '.organizer-library').write_text('organizer-library-v1\n')
        yield lib
    finally:
        os.close(fd)
