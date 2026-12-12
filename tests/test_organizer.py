import copy
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import unicodedata
from unittest.mock import patch
from urllib.parse import unquote

from organizer_lib.common import Fault, config_read, encoded, file_hash
from organizer_lib.extract import extract
from organizer_lib.library import compile_library, inventory, open_generation, read_body, sectionize, resolve_dependencies
from organizer_lib.retrieve import search, read_section, validate
from tests.fixtures import make_fixture

PROJECT=Path(__file__).resolve().parents[1]


class OrganizerTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.base=Path(self.tmp.name)
        self.path=make_fixture(self.base)
        self.c=config_read(self.path)
        self.root=self.base/'sources'

    def tearDown(self):
        self.tmp.cleanup()

    def build(self):
        return compile_library(self.c)

    def test_search_accepts_canonically_equivalent_accents(self):
        composed = 'mémoire'
        decomposed = unicodedata.normalize('NFD', composed)
        normal = self.root / 'composed.txt'
        alternate = self.root / 'decomposed.txt'
        normal.write_text(composed, encoding='utf-8')
        alternate.write_text(decomposed, encoding='utf-8')
        self.build()
        result = search(self.c, composed)
        self.assertEqual({row['path'] for row in result['results']}, {normal.name, alternate.name})
        self.assertEqual(search(self.c, decomposed), result)
        self.assertEqual(alternate.read_bytes(), decomposed.encode('utf-8'))

    def test_exact_budget_returns_complete_final_section(self):
        (self.root / 'solo.txt').write_text('UniqueExactFit ' + 'a' * 230)
        self.build()
        ident = search(self.c, 'UniqueExactFit')['results'][0]['id']
        full = read_section(self.c, ident)
        self.assertTrue(full['complete'])
        self.assertEqual(read_section(self.c, ident, max_chars=len(encoded(full))), full)

    def test_oversized_section_serializes_only_bounded_proposals(self):
        (self.root / 'large.txt').write_text('UniqueLargeSection ' + 'a' * 4096)
        self.build()
        ident = search(self.c, 'UniqueLargeSection')['results'][0]['id']
        cap = 1000

        def encode_with_bound(proposal):
            self.assertTrue(all(len(entry['content']) <= cap for entry in proposal['sections']))
            return encoded(proposal)

        with patch('organizer_lib.retrieve.encoded', side_effect=encode_with_bound):
            page = read_section(self.c, ident, max_chars=cap)
        self.assertLessEqual(len(encoded(page)), cap)
        self.assertTrue(page['sections'][0]['content'])
        self.assertIsNotNone(page['next_cursor'])

    def snapshot(self):
        result={}
        for p in self.root.rglob('*'):
            if not p.is_file() or p.is_symlink() or 'generated-library' in p.parts:
                continue
            mode=p.stat().st_mode & 0o777
            try:
                if not mode & 0o444: p.chmod(0o600)
                result[p.relative_to(self.root).as_posix()]=file_hash(p)
            finally:
                p.chmod(mode)
        return result

    def cli(self,*args):
        run=subprocess.run([sys.executable,str(PROJECT/'organizer.py'),'--config',str(self.path),*args],capture_output=True,text=True)
        self.assertEqual(run.stderr,'')
        return run.returncode,run.stdout,json.loads(run.stdout)

    def test_source_fidelity_binary_grouping_and_provenance(self):
        before=self.snapshot(); self.build(); self.assertEqual(before,self.snapshot())
        gid,folder,m,sums,db=open_generation(self.c); db.close()
        bodies={}
        for s in m['sections']:
            bodies.setdefault(s['path'],''); bodies[s['path']]+=read_body(folder,sums,s)
            self.assertEqual(s['source_hash'],before[s['path']])
        for name,text in bodies.items():
            if Path(name).suffix not in ('.pdf','.docx'):
                self.assertEqual(text,(self.root/name).read_text())
        self.assertEqual(bodies['engineering/manual.docx'],'DOCX-CHECK-731: retain this sentence.\nValve\tV2\n')
        self.assertIn('PDF-CHECK-842: preserve the valve label.',bodies['engineering/manual.pdf'])
        self.assertEqual(bodies['engineering/valve.md'],bodies['engineering/duplicate.md'])
        engineering=(folder/'topics/engineering.md').read_text()
        self.assertIn('Maximum pressure: 4 bar.',engineering); self.assertIn('Maximum pressure: 6 bar.',engineering)
        self.assertNotIn('88-day orbital period',engineering)
        for s in m['sections']:
            topic=(folder/s['topic_file']).read_text()
            self.assertIn('](#'+s['id']+')',topic); self.assertIn('<a id="'+s['id']+'"></a>',topic)
        self.assertEqual(len([s for s in m['sections'] if s['title']=='This is not a heading']),0)
        self.assertEqual(validate(self.c)['status'],'valid')

    def test_selective_cli_retrieval_and_complete_payload_budget(self):
        code,raw,built=self.cli('compile'); self.assertEqual(code,0)
        code,raw,res=self.cli('search','QZ-731 bypass','--max-chars','1800')
        self.assertEqual(code,0); self.assertLessEqual(len(raw),1800); self.assertTrue(res['results'])
        s=res['results'][0]
        code,raw,r=self.cli('read',s['id'],'--generation',res['generation'],'--max-chars','3000')
        self.assertEqual(code,0); self.assertLessEqual(len(raw),3000)
        self.assertIn('QZ-731: close V2 before setting bypass to 7.5 L/min.',raw)
        self.assertNotIn('UNRELATED-BODY-964',raw); self.assertTrue(r['complete'])
        self.assertEqual(search(self.c,'NO-MATCH-9f27')['status'],'no_match')
        self.assertTrue(search(self.c,'DOCX-CHECK-731')['results'])
        self.assertTrue(search(self.c,'Mercury valve')['results'])
        res=search(self.c,'reference',limit=1); self.assertEqual(len(res['results']),1); self.assertIsNotNone(res['next_offset'])
        self.assertNotEqual(res['results'][0]['id'],search(self.c,'reference',limit=1,offset=res['next_offset'])['results'][0]['id'])
        self.assertEqual(search(self.c,'reference',limit=0)['results'],[])

    def test_dependency_cycle_missing_and_paginated_reconstruction(self):
        self.build()
        s=search(self.c,'Follow rules')['results'][0]
        full=read_section(self.c,s['id'],max_chars=12000)
        self.assertTrue(full['complete']); self.assertIn('ASSET-CHECK-582',encoded(full))
        main=search(self.c,'print safe')['results'][0]
        self.assertIn('CODE-DEPENDENCY-145',encoded(read_section(self.c,main['id'],max_chars=12000)))
        missing=search(self.c,'Missing link')['results'][0]
        m=read_section(self.c,missing['id']); self.assertFalse(m['complete']); self.assertIn('fixture:edges/missing-rules.md',m['unresolved_dependencies'])
        cyc=search(self.c,'Cycle A')['results'][0]; self.assertTrue(read_section(self.c,cyc['id'])['complete'])
        ident=search(self.c,'QZ-731 bypass')['results'][0]['id']
        cursor=None; gathered={}; pages=0
        while True:
            r=read_section(self.c,ident,max_chars=1000,cursor=cursor)
            self.assertLessEqual(len(encoded(r)),1000)
            for p in r['sections']:
                self.assertEqual(len(gathered.get(p['id'],'')),p['start_char'])
                gathered[p['id']]=gathered.get(p['id'],'')+p['content']
            pages+=1
            if not r['next_cursor']:
                self.assertTrue(r['bundle_end']); self.assertFalse(r['complete']); break
            cursor=r['next_cursor']; self.assertLess(pages,100)
        whole=read_section(self.c,ident,max_chars=12000)
        self.assertEqual(gathered,{p['id']:p['content'] for p in whole['sections']})
        with self.assertRaises(Fault): read_section(self.c,'bad-id')
        with self.assertRaises(Fault): read_section(self.c,ident,max_chars=0)
        with self.assertRaises(Fault): read_section(self.c,ident,max_chars=999999)
        with self.assertRaises(Fault): read_section(self.c,ident,max_chars=512)

    def test_updates_rename_removal_and_stale_detection(self):
        first=self.build(); old=(Path(self.c['library'])/'CURRENT.json').read_bytes()
        self.assertEqual(self.build()['status'],'unchanged'); self.assertEqual(old,(Path(self.c['library'])/'CURRENT.json').read_bytes())
        ident=search(self.c,'QZ-731 bypass')['results'][0]['id']
        valve=search(self.c,'Mercury valve')['results'][0]
        (self.root/valve['path']).write_text('# New fact\nDifferent valve settings\n')
        with self.assertRaisesRegex(Fault,'source bytes changed'): read_section(self.c,valve['id'])
        (self.root/'engineering/long.md').rename(self.root/'engineering/renamed.md')
        (self.root/'astronomy/mercury.md').unlink()
        (self.root/'engineering/new.md').write_text('# Added\nADDITION-123\n')
        second=self.build(); self.assertNotEqual(first['generation'],second['generation'])
        current=search(self.c,'QZ-731 bypass')['results'][0]
        self.assertEqual(current['id'],ident); self.assertEqual(current['path'],'engineering/renamed.md')
        self.assertEqual(search(self.c,'88-day orbital')['status'],'no_match')
        self.assertTrue(search(self.c,'ADDITION-123')['results'])
        with self.assertRaises(Fault): read_section(self.c,ident,generation=first['generation'])
        validate(self.c)

    def test_interrupt_publication_and_lock(self):
        self.build(); lib=Path(self.c['library']); old=(lib/'CURRENT.json').read_bytes()
        (self.root/'engineering/added.md').write_text('# Addition\nLater addition\n')
        with self.assertRaisesRegex(Fault,'Test interruption'): compile_library(self.c,failpoint='before_publish')
        self.assertEqual(old,(lib/'CURRENT.json').read_bytes())
        self.assertTrue(search(self.c,'QZ-731 bypass')['results'])
        self.build(); validate(self.c)
        with (lib/'.writer.lock').open('r+') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            code,raw,r=self.cli('compile'); self.assertEqual(code,2); self.assertEqual(r['code'],'BUSY')

    def test_limits_and_boundary_exclusions(self):
        result=self.build(); gid,folder,m,sums,db=open_generation(self.c); db.close()
        statuses={x['path']:x['status'] for x in m['files']}
        self.assertEqual(statuses['.env'],'excluded'); self.assertEqual(statuses['edges/escape.txt'],'excluded')
        self.assertEqual(statuses['edges/unreadable.txt'],'unreadable'); self.assertEqual(statuses['edges/unknown.bin'],'unsupported')
        self.assertEqual(statuses['edges/detected-secret.txt'],'excluded')
        full=''.join(p.read_text() for p in (folder/'topics').glob('*.md'))
        for token in ['OUTSIDE-ALLOWLIST-SENTINEL','SECRET-SENTINEL','CACHE-SENTINEL','FAKE-SECRET-MARKER']:
            self.assertNotIn(token,full)
        self.assertFalse((self.root/'CORPUS_EXECUTION_MARKER').exists())
        self.assertTrue(any(x['path']=='generated-library' and x['status']=='excluded' for x in m['files']))
        c=copy.deepcopy(self.c); c['limits']['max_files']=1
        with self.assertRaises(Fault): compile_library(c)
        c=copy.deepcopy(self.c); c['limits']['max_file_bytes']=10
        self.assertTrue(any(x['status']=='deferred' for x in inventory(c)))
        c=copy.deepcopy(self.c); c['limits']['max_library_bytes']=10
        with self.assertRaises(Fault): compile_library(c)
        c=copy.deepcopy(self.c); c['limits']['max_dependencies']=1
        compile_library(c)
        sid=search(c,'Follow rules')['results'][0]['id']
        with self.assertRaises(Fault): read_section(c,sid)
        with patch('organizer_lib.extract.subprocess.run', side_effect=subprocess.TimeoutExpired('extract',1)):
            with self.assertRaisesRegex(Fault,'timed out'): extract(b'fake','.docx',self.c['limits'])
        tiny=dict(self.c['limits'],max_extracted_chars=2)
        with self.assertRaises(Fault): extract(b'large text','.txt',tiny)
        with patch('organizer_lib.library.time.monotonic', side_effect=range(0,100000,1000)):
            with self.assertRaises(Fault): inventory(self.c)

    def test_corruption_bad_input_and_preview(self):
        self.build()
        code,raw,r=self.cli('preview','--source','fixture','--path','engineering/long.md','--max-chars','700')
        self.assertEqual(code,0); self.assertLessEqual(len(raw),700); self.assertIsNotNone(r['next_offset'])
        code,raw,r=self.cli('preview','--source','fixture','--path','../outside.txt'); self.assertEqual(code,2)
        ident=search(self.c,'QZ-731 bypass')['results'][0]['id']
        gid,folder,m,sums,db=open_generation(self.c); db.close()
        with (folder/'topics/engineering.md').open('a') as f:f.write('tamper')
        with self.assertRaisesRegex(Fault,'Compiled file changed'): read_section(self.c,ident)
        empty=json.loads(self.path.read_text()); empty['sources']=[]; self.path.write_text(json.dumps(empty))
        code,raw,r=self.cli('compile'); self.assertEqual(code,2); self.assertEqual(r['code'],'CONFIG')

    def test_fragment_dependencies_and_duplicate_heading_stability(self):
        p=self.root/'engineering/sequence.md'
        p.write_text('# Sequence\nIntro\n## Prerequisites\nSAFETY-CHECK-921: isolate power.\n### Electrical isolation\nSAFETY-NESTED-761: disconnect power.\n## Procedure\nRead [prerequisites](#prerequisites).\n## Step\nORIGINAL-STEP-111\n## Step\nORIGINAL-STEP-222\n')
        self.build()
        procedure=search(self.c,'Read prerequisites')['results'][0]['id']
        response=read_section(self.c,procedure,max_chars=12000)
        self.assertTrue(response['complete']); self.assertIn('SAFETY-CHECK-921',encoded(response))
        self.assertIn('SAFETY-NESTED-761: disconnect power.',encoded(response))
        old_id=search(self.c,'ORIGINAL-STEP-222')['results'][0]['id']
        p.write_text(p.read_text().replace('## Step\nORIGINAL-STEP-111','## Step\nINSERTED-STEP-333\n## Step\nORIGINAL-STEP-111'))
        self.build()
        self.assertEqual(search(self.c,'ORIGINAL-STEP-222')['results'][0]['id'],old_id)
        self.assertIn('ORIGINAL-STEP-222',encoded(read_section(self.c,old_id)))
        self.assertNotIn('INSERTED-STEP-333',encoded(read_section(self.c,old_id)))

    def test_percent_escaped_markdown_paths_keep_filename_delimiters(self):
        folder = self.root / 'edges'
        guide = (
            '# Escaped filename guide\n'
            '[Hash](hash%23notes.md)\n'
            '[Question](query%3Fnotes.md?view=short#pr%C3%A9cautions)\n'
            '[Space](part%20list.md)\n'
            '[Literal escape](literal%2523.md)\n'
            '## Outside the source\n'
            '[Traversal](%2E%2E/%2E%2E/outside.txt)\n'
        )
        fixtures = {
            'escape-guide.md': guide,
            'hash#notes.md': '# Hash reference\nHASH-FILENAME-814\n',
            'query?notes.md': (
                '# Query reference\n'
                '## Précautions\nQUERY-ANCHOR-237\n'
                '### Equipment\nQUERY-NESTED-126\n'
                '## Unrelated\nUNLINKED-SIBLING-641\n'
            ),
            'part list.md': '# Parts\nSPACE-FILENAME-623\n',
            'literal%23.md': '# Literal percent escape\nDECODE-ONCE-962\n',
        }
        for name, body in fixtures.items():
            (folder / name).write_text(body, encoding='utf-8')
        original = self.snapshot()
        self.build()
        results = search(self.c, 'Escaped filename guide')['results']
        guide_id = next(row['id'] for row in results if row['path'] == 'edges/escape-guide.md')
        result = read_section(self.c, guide_id, max_chars=12000)
        self.assertTrue(result['complete'], result['unresolved_dependencies'])
        self.assertEqual(result['unresolved_dependencies'], [])
        body = ''.join(part['content'] for part in result['sections'])
        for marker in ('HASH-FILENAME-814', 'QUERY-ANCHOR-237', 'QUERY-NESTED-126',
                       'SPACE-FILENAME-623', 'DECODE-ONCE-962'):
            self.assertIn(marker, body)
        self.assertNotIn('UNLINKED-SIBLING-641', body)
        outside = search(self.c, 'Outside the source')['results']
        outside_id = next(row['id'] for row in outside if row['title'] == 'Outside the source')
        self.assertEqual(
            read_section(self.c, outside_id)['unresolved_dependencies'],
            ['outside_allowlist:%2E%2E/%2E%2E/outside.txt'],
        )
        self.assertEqual(self.snapshot(), original)

    def test_recompile_repairs_previous_link_index_without_source_edits(self):
        folder = self.root / 'edges'
        (folder / 'legacy-escaped.md').write_text(
            '# Legacy escaped guide\n[Notes](legacy%23notes.md)\n', encoding='utf-8'
        )
        (folder / 'legacy#notes.md').write_text('# Recovered target\nFIXED-LINK-282\n', encoding='utf-8')
        original = self.snapshot()

        def legacy_resolver(config, sections, file_sections):
            # Emulate the old decode-before-split behavior in the synthetic generation.
            for section in sections:
                section['links'] = [unquote(link) for link in section['links']]
            resolve_dependencies(config, sections, file_sections)

        with patch('organizer_lib.library.__version__', '1.0.2'), \
                patch('organizer_lib.library.resolve_dependencies', side_effect=legacy_resolver):
            before = self.build()
        guide_id = search(self.c, 'Legacy escaped guide')['results'][0]['id']
        self.assertFalse(read_section(self.c, guide_id)['complete'])
        after = self.build()
        self.assertNotEqual(before['generation'], after['generation'])
        self.assertGreater(after['reused_extractions'], 0)
        self.assertEqual(search(self.c, 'Legacy escaped guide')['results'][0]['id'], guide_id)
        bundle = read_section(self.c, guide_id)
        self.assertTrue(bundle['complete'])
        self.assertIn('FIXED-LINK-282', encoded(bundle))
        self.assertEqual(self.build()['status'], 'unchanged')
        self.assertEqual(self.snapshot(), original)

    def test_malformed_config_and_inventory_pagination(self):
        original=json.loads(self.path.read_text())
        for change in [{'limits':None},{'exclude':None},{'topics':[{'id':'x','title':'X','rules':None}]},{'sources':[{'id':1,'path':str(self.root)}]}]:
            self.path.write_text(json.dumps(dict(original,**change)))
            code,raw,r=self.cli('compile'); self.assertEqual(code,2); self.assertEqual(r['code'],'CONFIG')
        self.path.write_text(json.dumps(original))
        code,raw,r=self.cli('inventory','--limit','2','--max-chars','700')
        self.assertEqual(code,0); self.assertLessEqual(len(raw),700); self.assertTrue(r['entries']); self.assertIsNotNone(r['next_offset'])
        code,raw,n=self.cli('inventory','--offset',str(r['next_offset']),'--limit','2')
        self.assertEqual(code,0); self.assertNotEqual(r['entries'][0]['path'],n['entries'][0]['path'])
        code,raw,r=self.cli('compile','--max-chars','512','--'+'x'*1400)
        self.assertEqual(code,2); self.assertLessEqual(len(raw),512)

    def test_old_library_exclusion_and_publication_deadline(self):
        self.build()
        c=copy.deepcopy(self.c); c['library']=str(self.root/'second-library')
        compile_library(c)
        gid,folder,m,sums,db=open_generation(c); db.close()
        self.assertFalse(any(x['path'].startswith('generated-library/') for x in m['files']))
        self.assertTrue(any(x['path']=='generated-library' and x['status']=='excluded' for x in m['files']))
        before=(Path(c['library'])/'CURRENT.json').read_bytes()
        c['limits']['max_run_seconds']=1
        clock=[0]
        def delayed(*args):
            result=resolve_dependencies(*args); clock[0]=10; return result
        with patch('organizer_lib.library.time.monotonic',side_effect=lambda:clock[0]), patch('organizer_lib.library.resolve_dependencies',side_effect=delayed):
            with self.assertRaisesRegex(Fault,'time limit'): compile_library(c)
        self.assertEqual(before,(Path(c['library'])/'CURRENT.json').read_bytes())

    def test_script_formats_and_code_examples_are_not_markdown_dependencies(self):
        samples={
            'module.mjs':'export const pick = handlers[name](...args);\n',
            'module.cjs':'module.exports = handlers[name](args);\n',
            'macro.bas':'Sub Example()\n  MsgBox "Reference only"\nEnd Sub\n',
        }
        for name,body in samples.items():(self.root/'code'/name).write_text(body)
        doc='# Code examples\n`[not a link](inline-missing.md)`\n```python\n'+('handlers[name](args)\n'*40)+'[not a link](fenced-missing.md)\n```\nSee [actual rules](actual.md).\n'
        (self.root/'edges/examples.md').write_text(doc)
        (self.root/'edges/actual.md').write_text('# Actual rules\nOnly this is a required reference.\n')
        self.c['limits']['section_chars']=300
        self.build()
        gid,folder,m,sums,db=open_generation(self.c);db.close()
        for name,body in samples.items():
            sections=[s for s in m['sections'] if s['path']=='code/'+name]
            self.assertTrue(sections)
            self.assertEqual(''.join(read_body(folder,sums,s) for s in sections),body)
            self.assertTrue(all(not s['unresolved_dependencies'] and not s['links'] for s in sections))
        examples=[s for s in m['sections'] if s['path']=='edges/examples.md']
        actual={s['id'] for s in m['sections'] if s['path']=='edges/actual.md'}
        self.assertTrue(all(not s['unresolved_dependencies'] for s in examples))
        self.assertTrue(any(actual.intersection(s['dependencies']) for s in examples))


if __name__=='__main__':
    unittest.main()
