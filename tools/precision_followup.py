"""Audit the fifth-round control data against the archived Windows journal.

Read-only. No executable test case or expected result is generated here.
"""
import argparse,gzip,json,struct,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tests'))
from inventory import readplan,inventory,signature
from package_identity import filehash
from precision_review import JITTER,encode
from radius_control import analyze

def read(p):
    return json.loads(p.read_bytes())

def audit(previous,batch,candidate,linux):
    plan,sha=readplan(previous)
    updated,token=readplan(candidate)
    old=read(previous/'release.json')
    new=read(candidate/'release.json')
    run=read(batch/'run.json')
    if (not run['finished'] or run.get('reused_ids') or not run['platform'].startswith('Windows ')
        or run['release']!=old['id'] or run['plan_sha256']!=sha or old['plan_sha256']!=sha
        or token!=new['plan_sha256'] or new['id']==old['id']):
        raise ValueError('Inconsistent package identity or journal')
    rows={}
    for data in (batch/'results.jsonl').read_bytes().splitlines():
        r=json.loads(data)
        if r['id'] in rows or r.pop('digest')!=signature(r) or r['status']!='REVIEW':
            raise ValueError('Unexpected return record')
        rows[r['id']]=r
    if len(rows)!=18 or set(rows)!=set(plan['review_ids']):raise ValueError('Selection changed')
    if inventory(plan)!=inventory(updated):raise ValueError('Test changed')
    extra=dict(updated['precision'])
    optics=extra.pop('optics')
    radii=extra.pop('corrected_radii')
    sites=extra.pop('prior_spots')
    if dict(updated,precision=extra)!=plan:
        raise ValueError('Baseline, plan, or earlier controls changed')
    for i,n in enumerate(extra['strips']):
        src=candidate/'tests/precision'/('boundary'+str(i)+'.gz')
        if filehash(src)!=extra['independent']['boundaries'][n]:raise ValueError('Changed witness data')
        lookup={(int(x),int(y)):v for x,y,*v in struct.iter_unpack('<6d',gzip.decompress(src.read_bytes()))}
        for key in JITTER:
            r=rows[key]['stable_images'][n]
            origin=extra['stable'][key][n]['first_line']
            actual=[]
            for pt in r['positions']:
                xy=(pt['sample'],pt['line']+origin-1)
                if lookup[xy]!=pt['linux'] or abs(encode(pt['windows'][3])-encode(pt['linux'][3]))!=1:
                    raise ValueError('Bad historical rounding record')
                actual.append(list(xy))
            if not (len(actual)==r['over']==r['boundary']==(4,3,2)[i] and sorted(actual)==sites[n]):
                raise ValueError('Incomplete historical sites')
    if filehash(candidate/'tests/precision-probe.exe')!=optics['native']:
        raise ValueError('Wrong diagnostic executable')
    if filehash(Path(__file__).resolve().parents[1]/'src/precision_probe.cpp')!=optics['source']:
        raise ValueError('Probe source changed')
    for name,v in optics['cameras'].items():
        c=extra['cameras'][name]
        if c['sha256']!=v['sha256'] or c['points']!=[p[:2]for p in v['rows']]:
            raise ValueError('Different input or coordinates')
    if radii['stream']!=analyze(linux.read_bytes()):raise ValueError('Different input radii')
    return dict(cases=len(inventory(plan)),sites=sum(map(len,sites.values())),
                camera_points=sum(len(x['rows'])for x in optics['cameras'].values()),
                radius_count=radii['stream']['n'],release=new['id'],source_batch=run['id'])

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('previous','batch','candidate','linux_radii'):p.add_argument(name,type=Path)
    args=p.parse_args()
    print(json.dumps(audit(args.previous,args.batch,args.candidate,args.linux_radii)))
