"""Exercise scientific review gates with copies of real observations.

No changes to a test plan, platform verdict, report, tolerance or control.
The input must contain the investigated cases and their supplemental checks.
"""
from pathlib import Path
import argparse,copy,datetime,json,sys
from layout import a
sys.path.insert(0,str(a/'tests'))
from inventory import readplan,inventory,signature
import diagnosis as di
import science_review as sr
import class_dates
from class_compare import compare,checksum

def require(ok,message):
    if not ok:raise ValueError(message)

def scenarios(plan,case,row):
    """Also exercise a same-day output and a process spanning midnight."""
    source=plan['diagnosis']['science_checks']['pds4']
    original=class_dates._TAG.search(source)[1]
    date=datetime.date.fromisoformat(original)
    answers=[]
    for shift in (0,1):
        obj=copy.deepcopy(row)
        info=obj['details']
        info.pop('date_only',None)
        end=date+datetime.timedelta(days=shift)
        days=iter([original]*7+[end.isoformat()]*18)
        text=class_dates._TAG.sub(lambda m:m[0].replace(m[1],next(days)),source)
        start=datetime.datetime.combine(date,datetime.time(23,59,58),tzinfo=datetime.timezone.utc)
        info['date_window']=class_dates.window(start,start+datetime.timedelta(seconds=5 if shift else 1),text)
        info['cross']=compare(source,text,dict(abs_tol=case['abs_tol'],exclusions=[]))
        info['normalized']=info['output']=checksum(text)
        obj['status']='REVIEW' if shift else 'PASS'
        obj['checks']=1+info['cross']['checks']
        class_dates.replay(source,case,obj)
        answers.append('midnight' if shift else 'same_day')
    return answers

def validate(kit,folder,partial=False):
    plan,sha=readplan(kit)
    cases={c['id']:c for c in inventory(plan)}
    meta=json.loads((folder/'run.json').read_bytes())
    require(meta['plan_sha256']==sha and meta['release']==json.loads((kit/'release.json').read_bytes())['id'],
            'Different runtime or plan')
    require(meta['finished'],'Unfinished batch')
    records={}
    for ln in (folder/'results.jsonl').read_bytes().splitlines():
        row=json.loads(ln)
        require(row.pop('digest')==signature(row),'Damaged observation')
        require(row['id'] not in records,'Repeated measurement')
        records[row['id']]=row
    report,sheet=di.evaluate(plan,records.values())
    require(report==meta['diagnosis'] and (folder/'diagnosis.tsv').read_bytes()==sheet,
            'Cannot reproduce recorded verdicts')
    controls=di.review_ids(plan)
    if not partial:
        require(set(controls+di.REGRESS)<=set(records),'Missing investigated case or regression')
    require({*sr.TESTS,class_dates.KEY}<=set(records),'Missing C++ or date control')
    ok=[]
    def reject(key,tag,mutate):
        probe=copy.deepcopy(records[key])
        mutate(probe)
        try:di.assess(plan,cases,probe)
        except (ValueError,TypeError,KeyError,IndexError,StopIteration):
            ok.append([key,tag])
            return
        raise ValueError('Missed deliberate change in '+key+' / '+tag)
    def flip(d,k):d[k]='0'*64 if d[k]!='0'*64 else '1'*64
    for key in controls:
        if key not in records:continue
        row=records[key]
        require(report['rows'][key]['control']=='MATCH','Investigate '+key)
        reject(key,'incomplete measurement',lambda x:x.update(checks=0))
        if key in sr.TESTS:
            sr.verify_control(plan,row,folder/'logs')
            reject(key,'no independent result',lambda x:x.pop('control_cpp'))
            reject(key,'wrong control program',lambda x:flip(x['control_cpp'],'exe'))
            reject(key,'extra control test',lambda x:x['control_cpp']['ids'].append('Added.Test'))
            reject(key,'control process failure',lambda x:x['control_cpp'].update(exit=1))
            reject(key,'missing original assertions',lambda x:x.pop('assertions'))
            for name in sr.TESTS[key]:
                def failed(x):
                    ctrl=x['control_cpp']
                    child=name+'Control'
                    ctrl['cpp'][child]='FAIL'
                    ctrl.update(issues={child:'failure'},assertions={child:['failure']},exit=1,status='REVIEW')
                reject(key,'control failed '+name,failed)
                reject(key,'extra failure '+name,lambda x:x['assertions'][name].append('an unexpected failure'))
                for i in range(len(row['assertions'][name])):
                    reject(key,'drop '+name+' '+str(i),lambda x:x['assertions'][name].pop(i))
                    def change(z):
                        lines=z['assertions'][name]
                        # Preserve the short excerpt even for a changed first assertion.
                        lines[i]=lines[i].replace('evaluates to ','evaluates to 2',1).replace('Which is: ','Which is: 8',1)
                        z['issues'][name]=lines[0][:900]
                    reject(key,'alter '+name+' '+str(i),change)
            if key==di.CAMSTATS:
                reject(key,'bad radius',lambda x:x['observations']['radii'].__setitem__(271,0))
                reject(key,'missing ray',lambda x:x['observations']['limb'].pop())
            if key==di.SHADOW:
                reject(key,'different shadow',lambda x:flip(next(iter(x['observations']['shadow']['pixels'].values())),'sha256'))
        if key in (di.CLIPPER,di.VIR):
            reject(key,'camera ray changed',lambda x:next(iter(x['observations'].values())).pop())
        if key in di.GEOMETRY:
            reject(key,'different output',lambda x:flip(next(iter(x['pixels'].values())),'sha256'))
            reject(key,'missing paired data',lambda x:x['dem_pair']['pixels'].popitem())
        if key in di.BASEMAP:
            reject(key,'different stdev',lambda x:x['diagnostic_values'].__setitem__(0,0))
        if key==di.CASSIS:
            reject(key,'real data on edge',lambda x:next(iter(x['pixels'].values()))['common_grid'].update(trailing_nulls=1))
        if key==di.MOSAIC:
            reject(key,'real data on edge',lambda x:x['details']['linux_grid'].update(border_nulls=1))
        if key==di.DRIVER:
            reject(key,'missing transaction',lambda x:x['observations'].pop('database'))
        if key in di.JITTER:
            reject(key,'missing historical site',lambda x:next(v for v in x['stable_images'].values() if v['prior'])['prior'].pop())
            reject(key,'unexpected default mode',lambda x:x.update(pitch_mode='rate'))
            reject(key,'missing epoch',lambda x:x['observed']['files']['output/cktable.csv']['pointing']['epochs'].pop())
        if key==class_dates.KEY:
            reject(key,'date outside window',lambda x:x['details']['date_window']['dates'].__setitem__(0,'2000-01-01'))
            reject(key,'other XML changed',lambda x:flip(x['details'],'output'))
            reject(key,'missing tag',lambda x:x['details']['date_window']['dates'].pop())
            reject(key,'extra tag',lambda x:x['details']['date_window']['dates'].append('2000-01-01'))
            reject(key,'wrong timezone',lambda x:x['details']['date_window'].update(zone='local'))
    dates=scenarios(plan,cases[class_dates.KEY],records[class_dates.KEY])
    return dict(batch=folder.name,release=meta['release'],plan=sha,positive=report['counts'],
                rejected=len(ok),checks=ok,date_cases=dates)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kit',type=Path)
    parser.add_argument('batch',type=Path)
    parser.add_argument('--partial',action='store_true')
    args=parser.parse_args()
    print(json.dumps(validate(args.kit,args.batch,args.partial),indent=1))
