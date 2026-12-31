"""Recheck a complete 13-case return and exercise independent rejection paths."""
import collections,copy,json,sys
from pathlib import Path
from review import readplan,readrun
from inventory import inventory
from terrain_review import assess,IDS,SCENES,TGO,PHOTO,VIMS,WRAP,SITE,FIT

def check(kit,folder):
    plan,digest=readplan(kit)
    release=json.loads((kit/'release.json').read_bytes())
    summary=readrun(folder,plan,digest,release['id'],kit=kit)
    errors=[msg for msg in summary['consistency'] if msg!='2037 package cases were not selected']
    if errors or not summary['finished'] or summary['reported']!=13:
        raise ValueError('Unverified batch '+str(errors))
    records={r['id']:r for r in map(json.loads,(folder/'results.jsonl').read_bytes().splitlines())}
    cases={c['id']:c for c in inventory(plan)}
    if set(records)!=set(IDS):raise ValueError('Wrong selection')
    rejected=collections.Counter()
    for key in IDS:
        raw=records[key]
        def evaluate(row):
            return assess(kit,plan,cases[key],row,folder/'logs')
        evaluate(raw)
        def reject(mutator):
            row=copy.deepcopy(raw)
            mutator(row)
            try:evaluate(row)
            except (ValueError,TypeError,IndexError,KeyError):rejected[key]+=1
            else:raise ValueError('Undetected alteration '+key)
        reject(lambda r:r.update(status='FAIL'))
        if key in SCENES:
            reject(lambda r:r['steps'][0].update(exit=1))
            reject(lambda r:r['observed'].pop('files'))
            for name in raw.get('pixels',{}):
                reject(lambda r:r['pixels'][name].update(sha256='0'*64))
        elif key in (PHOTO,TGO):
            reject(lambda r:r['control_cpp'].update(log_sha256='0'*64))
            reject(lambda r:r['control_cpp'].update(exe='0'*64))
            for name in raw['control_cpp']['cpp']:
                reject(lambda r:r['control_cpp']['cpp'].pop(name))
            for name,errors in raw['assertions'].items():
                for i in range(len(errors)):
                    reject(lambda r:r['assertions'][name].pop(i))
                    reject(lambda r:r['assertions'][name].__setitem__(i,errors[i]+' altered'))
        elif key==VIMS[0]:
            reject(lambda r:r['pvl'].update(exit=1))
            reject(lambda r:r['pvl'].update(log='0'*64))
        elif key==SITE:reject(lambda r:r['details'].update(output='0'*64))
        elif key==WRAP:reject(lambda r:r.update(exit=2))
        elif key==FIT:
            for field in ('KList','PhaseCurveList'):
                for i in range(18):
                    reject(lambda r:r['diagnostic_values'][field].__setitem__(i,10.0))
    return dict(id=folder.name,release=release['id'],verdicts=summary['terrain'],
                original=summary['counts'],rejected=dict(rejected),total=sum(rejected.values()))

if __name__=='__main__':
    print(json.dumps(check(*(Path(p) for p in sys.argv[1:])),ensure_ascii=False,indent=1))
