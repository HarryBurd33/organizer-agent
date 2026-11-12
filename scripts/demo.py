"""Create an isolated synthetic corpus and exercise the documented CLI procedure."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

PROJECT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(PROJECT))
from tests.fixtures import make_fixture


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--output',required=True,help='New empty fixture/evidence directory')
    a=p.parse_args(); target=Path(a.output).resolve()
    if target.exists():
        raise SystemExit('Refusing existing demo output; use a fresh directory.')
    path=make_fixture(target)
    evidence=[]
    def call(*args):
        run=subprocess.run([sys.executable,str(PROJECT/'organizer.py'),'--config',str(path),*args],capture_output=True,text=True)
        response=json.loads(run.stdout)
        evidence.append({'command':list(args),'exit_code':run.returncode,'response':response,'payload_characters':len(run.stdout),'payload_bytes':len(run.stdout.encode())})
        if run.returncode:
            raise RuntimeError(response)
        return response
    call('inventory'); build=call('compile'); call('validate')
    for query in ['QZ-731 bypass','orchid watering log']:
        found=call('search',query,'--max-chars','1800')
        call('read',found['results'][0]['id'],'--generation',found['generation'],'--max-chars','3000')
    unchanged=call('compile')
    (target/'sources/engineering/new.md').write_text('# New input\nFOLLOWUP-CHECK-415: confirm changed-input reuse.\n')
    updated=call('compile'); call('validate'); call('search','FOLLOWUP-CHECK-415')
    lib=target/'sources/generated-library'
    current=json.loads((lib/'CURRENT.json').read_text())
    baseline=(lib/'generations'/current['generation']/'topics/engineering.md').read_bytes()
    report={'kind':'actual CLI fixture run, not real user files','events':evidence,
            'engineering_compilation_bytes':len(baseline),'engineering_compilation_characters':len(baseline.decode()),
            'unchanged_status':unchanged['status'],'changed_generation':updated['generation']!=build['generation']}
    (target/'evidence.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'evidence':str(target/'evidence.json'),'events':len(evidence),'baseline_bytes':len(baseline)}))


if __name__=='__main__':main()
