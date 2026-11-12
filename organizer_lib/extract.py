"""Bounded text extraction. Source data is never executed."""
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import zipfile
from xml.etree import ElementTree as ET
from .common import Fault

TEXT = {'.md', '.markdown', '.txt', '.rst', '.csv', '.tsv', '.json', '.jsonl', '.yaml', '.yml', '.toml', '.ini', '.cfg', '.log', '.xml', '.html', '.css', '.js', '.jsx', '.ts', '.tsx', '.py', '.rb', '.go', '.rs', '.java', '.c', '.h', '.cpp', '.sh', '.sql', '.lua', '.luau', '.svg', '.ipynb'}
TEXT.update({'.mjs', '.cjs', '.bas'})
CODE = {'.py', '.js', '.jsx', '.mjs', '.cjs', '.bas', '.ts', '.tsx', '.rb', '.go', '.rs', '.java', '.c', '.h', '.cpp', '.sh', '.sql', '.lua', '.luau'}
SECRET = re.compile(r'-----BEGIN [A-Z ]*PRIVATE KEY-----|\bAKIA[A-Z0-9]{16}\b|\b(?:ghp_|sk-proj-)[A-Za-z0-9_-]{20,}')


def extract(data, suffix, limits):
    if suffix in TEXT or not suffix:
        try:
            text = data.decode('utf-8')
        except UnicodeError as e:
            raise Fault('UNSUPPORTED', 'Only UTF-8 text is supported; original remains linked.') from e
        if '\0' in text:
            raise Fault('UNSUPPORTED', 'Binary content in text candidate.')
        notes = ['UTF-8 text preserved exactly; no newline or whitespace normalization.']
    elif suffix in ('.docx', '.pdf'):
        # Isolate parsers under a timeout; output goes to a temporary file, not an unbounded PIPE.
        with tempfile.TemporaryFile() as source, tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
            source.write(data)
            source.seek(0)
            try:
                run = subprocess.run([sys.executable, '-m', 'organizer_lib.extract', suffix,
                                      str(limits['max_extracted_chars'])], stdin=source,
                                     stdout=output, stderr=errors,
                                     cwd=Path(__file__).resolve().parent.parent,
                                     timeout=limits['extract_seconds'])
            except subprocess.TimeoutExpired as e:
                raise Fault('EXTRACT_TIMEOUT', 'Extraction timed out; original retained.') from e
            output.seek(0)
            raw = output.read(limits['max_extracted_chars'] * 6 + 8193)
            if len(raw) > limits['max_extracted_chars'] * 6 + 8192:
                raise Fault('EXTRACT_LIMIT', 'Extractor exceeded output limit.')
            try:
                result = json.loads(raw)
            except (ValueError, UnicodeError) as e:
                raise Fault('EXTRACT_FAILED', 'Extractor exited without a valid result.') from e
            if run.returncode or 'error' in result:
                raise Fault(result.get('code', 'EXTRACT_FAILED'), result.get('error', 'Extractor failed.'))
            text, notes = result['text'], result['notes']
    else:
        raise Fault('UNSUPPORTED', 'No extractor for this format; retain original reference.')
    if len(text) > limits['max_extracted_chars']:
        raise Fault('EXTRACT_LIMIT', 'Text exceeds max_extracted_chars.')
    if SECRET.search(text):
        raise Fault('SECRET', 'Credential-like content excluded; no content persisted.')
    return text, notes


def binary_extract(data, suffix, cap):
    if suffix == '.pdf':
        try:
            from pypdf import PdfReader
        except ImportError as e:
            raise Fault('DEPENDENCY', 'PDF extraction needs the pinned requirements in .venv.') from e
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise Fault('ENCRYPTED', 'Encrypted PDF not processed.')
        parts = []
        count = 0
        for page in reader.pages:
            text = page.extract_text() or ''
            count += len(text) + 2
            if count > cap:
                raise Fault('EXTRACT_LIMIT', 'PDF text exceeds extraction limit.')
            parts.append(text)
        text = '\n\n'.join(parts)
        if not text.strip():
            raise Fault('NO_TEXT', 'No extractable PDF text; OCR is not implemented.')
        return text, ['PDF text in page order, pages separated by two newlines; layout, reading order, tables, images and OCR are not guaranteed.']
    ns = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if sum(i.file_size for i in z.infolist()) > cap * 12:
            raise Fault('EXTRACT_LIMIT', 'Expanded DOCX exceeds extraction limit.')
        raw = z.read('word/document.xml')
    if b'<!DOCTYPE' in raw or b'<!ENTITY' in raw:
        raise Fault('UNSUPPORTED', 'XML entities/DTD not accepted.')
    root = ET.fromstring(raw)
    body = root.find(ns + 'body')
    if body is None:
        raise Fault('EXTRACT_FAILED', 'DOCX has no document body.')
    def paragraph(node):
        return ''.join((n.text or '') if n.tag == ns+'t' else '\t' if n.tag == ns+'tab' else '\n' if n.tag in (ns+'br', ns+'cr') else '' for n in node.iter())
    parts = []
    for node in body:
        if node.tag == ns+'p':
            parts.append(paragraph(node))
        elif node.tag == ns+'tbl':
            for row in node.findall(ns+'tr'):
                parts.append('\t'.join('\n'.join(paragraph(p) for p in cell.findall(ns+'p')) for cell in row.findall(ns+'tc')))
    text = '\n'.join(parts) + '\n'
    return text, ['DOCX main-body paragraphs in order; table cells tab-separated, rows newline-separated. Styles, merged-cell geometry, headers, footnotes, comments, images and tracked-change semantics are not preserved; consult original.']


if __name__ == '__main__':
    try:
        import resource
        cap = int(sys.argv[2])
        resource.setrlimit(resource.RLIMIT_FSIZE, (cap * 6 + 8192, cap * 6 + 8192))
        # Parser memory is bounded on hosts supporting RLIMIT_AS; macOS enforcement varies.
        memory_note = None
        try:
            current_soft, current_hard = resource.getrlimit(resource.RLIMIT_AS)
            bound = 1_500_000_000 if current_hard == resource.RLIM_INFINITY else min(1_500_000_000, current_hard)
            resource.setrlimit(resource.RLIMIT_AS, (bound, current_hard))
        except (ValueError, OSError):
            memory_note = 'OS address-space limit unavailable; timeout, expanded-size and output bounds still apply.'
        text, notes = binary_extract(sys.stdin.buffer.read(), sys.argv[1], cap)
        if memory_note:
            notes.append(memory_note)
        if len(text) > cap:
            raise Fault('EXTRACT_LIMIT', 'Extracted text exceeds configured limit.')
        print(json.dumps({'text': text, 'notes': notes}, ensure_ascii=False))
    except Exception as e:
        print(json.dumps({'code': e.code if isinstance(e, Fault) else 'EXTRACT_FAILED',
                          'error': e.message if isinstance(e, Fault) else 'Malformed or unsupported binary document.'}))
        sys.exit(2)
