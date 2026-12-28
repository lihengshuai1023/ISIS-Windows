"""Map each upstream Makefile to the native cases that call the target application.
This is invocation coverage. It does not assert full GUI or shell-script equivalence.
"""
from layout import *
from stage import update
from collections import defaultdict,Counter
import re,hashlib,sys
def coverage(root):
    plan=json.loads((root/'tests/plan.json').read_bytes())
    bydir=defaultdict(list)
    byapp=defaultdict(list)
    for c in plan['cases']:
        if c['kind']=='object-test':continue
        if 'source' in c:bydir[c['source']].append(c)
        if c['kind']!='negative':
            for name in sorted({step[0] for step in c['steps'] if not step[0].startswith('@')}):
                byapp[name].append(c['id'])
    if plan.get('image_exercises'):
        byapp['equalizer'].append('CHECK-equalizer')
        byapp['std2isis'].append('CHECK-jpeg')
    byapp['spiceserver'].append('WEB-loopback')
    byapp['spiceinit'].extend(['WEB-loopback','WEB-USGS'])
    if 'WEB-Terrain' in plan['ground']:byapp['spiceinit'].append('WEB-Terrain')
    gui={'qmos','qnet','qview','qtie','ipce','cneteditor'}
    if set(plan['apps'])-set(byapp)!=gui:
        raise ValueError('Review applications without successful-path cases')
    for name in gui:
        byapp[name].append('CLI-'+name)
        if name=='qview':byapp[name].append('UI-qview-apollo')
        elif plan.get('gui_trials'):byapp[name].append('UI-'+name+'-data')
    if plan.get('ipce_project'):byapp['ipce'].append('UI-ipce-project')
    byapp['spiceinit'].append('UI-spiceinit')
    byapp['stats'].append('UI-stats')
    notes={'apollowarp':'S-metric-apollowarp','barscale':'S-maps-barscale',
           'camtest':'S-process-camtest','m3loc2net':'S-m3loc-forwardDescending'}
    folders={}
    appcalls=0
    types=Counter()
    for file in sorted(src.glob('src/*/apps/*/tsts/*/Makefile')):
        key=file.parent.relative_to(src.parent).as_posix()
        name=file.parents[2].name
        text=re.sub(r'\\[ \t]*\r?\n',' ',file.read_text())
        body='\n'.join(s for s in text.splitlines() if not s.strip().startswith('#'))
        num=len(re.findall(r'\$(?:\(APPNAME\)|\{APPNAME\})\s+(?=\S)',body))
        if re.search(r'(?m)^\s*'+re.escape(name)+r'(?:\s|$)',body):raise ValueError('Review literal command in '+key)
        rows=bydir.pop(key,[])
        calls=sum(step[0]==name for c in rows for step in c['steps'])
        if calls!=num:raise ValueError((key,num,calls))
        entry=dict(app=name,source_sha256=hashlib.sha256(file.read_bytes()).hexdigest(),
                   upstream_app_calls=num,planned_app_calls=calls,tests=[c['id'] for c in rows])
        if calls:
            entry['mode']='invocations'
        else:
            entry['mode']='manual-or-placeholder'
            entry['related_test']=byapp[name][-1] if name in gui else notes[name]
            if entry['related_test'] not in byapp[name]:raise ValueError(key)
        appcalls+=num
        types[entry['mode']]+=1
        folders[key]=entry
    if bydir or len(folders)!=630 or types['manual-or-placeholder']!=10 or appcalls!=906:
        raise ValueError('Source inventory mismatch')
    stats=dict(folders=len(folders),executable=types['invocations'],manual=types['manual-or-placeholder'],app_calls=appcalls,
               applications=len(byapp),with_data_or_service=len(byapp)-len(gui),gui=sorted(gui))
    result=dict(summary=stats,scope='Target APPNAME invocations only. Inputs or output paths, parameters and shell postprocessing may differ. No full interactive GUI or upstream truth equivalence is claimed.',
                folders=folders,tests_per_app=dict(sorted(byapp.items())))
    update(root/'validation/upstream-coverage.json',json.dumps(result,indent=1)+'\n')
    print('Coverage',stats,flush=True)
    return result
if __name__=='__main__':coverage(Path(sys.argv[1]) if len(sys.argv)>1 else out)
