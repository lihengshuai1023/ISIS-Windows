"""Developer audit for workflows affected by foreground ray intersection.

Run on a local test batch with preserved outputs. Compare every raster with
the corresponding Linux result using the existing test comparator. A later
batch of the same release can use this evidence only for identical output
streams. This tool never rewrites a baseline, test result or status.
"""
import argparse,json,sys,tempfile
from pathlib import Path
from osgeo import gdal
from layout import a,linux
sys.path.insert(0,str(a/'tests'))
from inventory import readplan
from comparison import compare
from package_identity import filehash
from visibility_audit import require
from lunar_control import validate_workflows
import pixels

SCENES=('T-mocproc-case01','T-mocproc-case02','T-fx-camera',
        'S-Apollo15-camstats','S-Apollo15-caminfo','T-cnettable-append','T-cnettable-default')


def load(path):
    return json.loads(path.read_bytes())


def read_batch(batch,identity):
    info=load(batch/'run.json')
    rows=[json.loads(line) for line in (batch/'results.jsonl').read_bytes().splitlines()]
    lookup={row['id']:row for row in rows}
    require(info['id']==batch.name and info['finished'] and
            info['release']==identity['id'] and info['plan_sha256']==identity['plan_sha256'] and
            info['selected']==info['completed']==len(lookup)==len(rows) and
            set(SCENES)<=set(lookup),'Wrong or incomplete batch')
    return lookup


def verify_record(case,row):
    steps=[s[0] for s in case['steps'] if not s[0].startswith('@')]
    require(row['id']==case['id'] and row['status'] in ('PASS','REVIEW') and
            [s['tool'] for s in row['steps']]==steps and all(s['exit']==0 for s in row['steps']) and
            set(row.get('pixels',{}))==set(case.get('pixels',{})),case['id']+' incomplete execution')


def verify_values(left,right):
    count,diffs=compare(left['observed'],right['observed'])
    reverse,extra=compare(right['observed'],left['observed'])
    require(count>0 and count==reverse and not diffs and not extra,
            left['id']+' different fields '+str((diffs+extra)[:2]))
    return count


def run(kit,original,controls,library,batch,lunar,mola,repeat=None):
    gdal.UseExceptions()
    plan,plan_sha=readplan(kit)
    prev,previous_sha=readplan(original)
    meta=load(kit/'release.json')
    require(meta['plan_sha256']==plan_sha and load(original/'release.json')['id']==meta['base_release']
            and plan['cases']==prev['cases'],'Changed primary references')
    actual=read_batch(batch,meta)
    again=read_batch(repeat,meta) if repeat else None
    cases={c['id']:c for c in plan['cases']}
    results={}
    references={}
    with tempfile.TemporaryDirectory(prefix='raster-replay-',dir=controls.parent) as tmp:
        for key in SCENES:
            case=cases[key]
            folder=controls/(key+'-c')
            ref=load(folder.with_suffix('.json'))
            references[key]=ref
            proof=ref['linux_control']
            require(proof['plan']==previous_sha and proof['libraries']=={library.name:filehash(library)}
                    and proof['program']==filehash(linux/'bin'/case['app']) and
                    proof['log']==filehash(folder.with_suffix('.log')),'Unverified control for '+key)
            row=actual[key]
            for record in (row,ref):verify_record(case,record)
            item=dict(original=row['status'],checked_fields=verify_values(ref,row),
                      reference=filehash(folder.with_suffix('.json')),rasters={})
            if again is not None:
                other=again[key]
                verify_record(case,other)
                item['repeat_fields']=verify_values(ref,other)
                item['repeat_original']=other['status']
            for name,measured in row.get('pixels',{}).items():
                src=folder/name
                dest=batch/'artifacts'/key/name
                control=pixels.freeze(src,Path(tmp))
                require(all(ref['pixels'][name][k]==v for k,v in control.items()),'Changed Linux image')
                evidence=pixels.check(dest,Path(tmp),control)
                require(evidence['status'] in ('EXACT','CLOSE') and evidence['over']==0 and
                        evidence.get('special',0)==0 and
                        all(evidence[k]==measured[k] for k in control),'Changed pixel stream '+key+' '+name)
                if again is not None:
                    require(all(other['pixels'][name][k]==evidence[k] for k in control),
                            'Repeat raster needs a direct comparison '+key+' '+name)
                item['rasters'][name]=dict(evidence,linux=control['sha256'])
            if key.startswith('T-cnettable'):
                table=row['observed']['files']['output/cnetstats.txt']['content']
                data=table['records']
                n=40 if key.endswith('-append') else 20
                require(len(data)==n and len(table['header'])==130 and all(len(r)==130 for r in data)
                        and (n==20 or data[:20]==data[20:]),'Changed control-network table')
                item.update(rows=n,columns=len(table['header']),append=n==40)
            results[key]=item
    moon=load(lunar)
    mars=load(mola)
    for summary,scene in ((moon,'S-Apollo15-camstats'),(mars,'T-fx-camera')):
        model=summary['model']
        require(model['sha256']==filehash(kit/model['name']),'Different DEM '+scene)
        for label in ('new_windows','new_linux'):
            sample=summary['results'][label]
            require(sample.get('oblique',sample)['max_m']<1.e-5,'Incorrect surface intersection')
    return dict(batch=batch.name,repeat=repeat.name if repeat else None,release=meta['id'],
                corrected=results,apollo=validate_workflows(moon,plan,actual,references),
                surface_inputs={'lunar':filehash(lunar),'mola':filehash(mola)},
                mars=mars['results']['new_windows']['oblique'])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('kit','original','controls','library','batch','lunar','mola'):
        parser.add_argument(name,type=Path)
    parser.add_argument('--repeat',type=Path)
    args=parser.parse_args()
    print(json.dumps(run(**vars(args)),allow_nan=False,indent=1))
