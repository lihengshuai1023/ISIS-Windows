"""Index each generic reference file exactly once in the native-run ledger.
The comparison methods are intentionally distinct. The 10 manual, deferred
and dummy folders are identified directly from the unexecutable make tests.
"""
import collections,re,sys
from pathlib import Path
from layout import a,build,src
sys.path.insert(0,str(a/'tests'))
from inventory import signature
from public_text import mode
from package_identity import filehash
from official_report import messages,compare_messages
from public_control import read
from text_routes import base

def origin(key,item):
    return dict(app=key.split('/')[4],bytes=item['bytes'],sha256=item['sha256'])

def message_group(unit,leaf,cases):
    selected=[c for c in cases if c.get('expected_error')or c.get('warnings_by_step')or
              unit.endswith('autoregtemplate/tsts/errors')]
    # Only the last cam2map call is present in error.txt. The original
    # recipe truncates error_temp.txt between the two invocations.
    if unit.endswith('cam2map/tsts/errors'):
        make=(src.parent/unit/'Makefile').read_text()
        if len(selected)!=2 or make.count('> $(OUTPUT)/error_temp.txt;')!=2:raise ValueError('Check cam2map recipe')
        return selected[1:]
    if unit.endswith('cnetmerge/tsts/error'):
        if len(selected)!=3 or not re.fullmatch('error[1-3][.]txt',leaf):raise ValueError('Unexpected report')
        return [selected[int(leaf[5])-1]]
    if unit.endswith('cnet2dem/tsts/errors'):
        if len(selected)!=3 or not re.fullmatch('error[A-C][.]txt',leaf):raise ValueError('Unexpected report')
        return [selected[ord(leaf[5])-65]]
    if not selected:raise ValueError('Unrecognized public product '+unit+'/'+leaf)
    return selected

def remainder(plan,entries,source,strict=True):
    by_name=collections.defaultdict(list)
    for case in plan['cases']:
        if case.get('source'):by_name[case['source']].append(case)
    assigned=set()
    for key in sorted(set(source)-entries.keys()):
        unit,leaf=key.split('/truth/')
        item=source[key]
        data=origin(key,item)
        file=base/'cache'/item['etag']
        if filehash(file)!=item['sha256']:raise ValueError('Changed original reference')
        if not by_name[unit]:
            if item['bytes']>256 or not leaf.endswith('.txt'):raise ValueError('Unexpected manual test '+unit)
            entries[key]=dict(data,via='manual',method='manual',tests=[],linux='MANUAL')
            continue
        group=message_group(unit,leaf,by_name[unit])
        actual=[]
        tests=[]
        for case in group:
            trial=case['id']
            if trial in assigned:raise ValueError('One log assigned more than once '+trial)
            assigned.add(trial)
            tests.append(trial)
            path=build/'replay'/(trial+'.log')
            text=path.read_text(encoding='utf8')
            if strict:
                import json
                result=read(path.with_suffix('.json'))
                if result['status']!='PASS' or result['id']!=trial or result['profile']!=signature(read(build/'replay/reference-profile.json')):
                    raise ValueError('Stale application log '+trial)
                for step in case['steps']:
                    if not step[0].startswith('@') and json.dumps(step,ensure_ascii=False)+'\n' not in text:
                        raise ValueError('Different command in diagnostic '+trial)
            actual.extend(messages(text))
        expected=messages(file.read_text(encoding='utf8'))
        if not expected or not actual:raise ValueError('Empty message reference '+key)
        entries[key]=dict(data,via='messages',method='messages',tests=tests,expected=expected,control=actual,
                          linux=compare_messages(expected,actual))
    return sorted(assigned)

def prepare(plan,root):
    from public_run import audit as published
    _,measurements=published(root,build/'public-linux70')
    all_sources=read(base/'inventory.json')['files']
    roster={}
    def add(key,name,entry,method,via,sha,source,status):
        if source in roster or all_sources[source]['sha256']!=sha:raise ValueError('Invalid product '+source)
        data=origin(source,all_sources[source])
        roster[source]=dict(data,method=method,via=via,tests=[key],name=name,linux=status)
    for key,group in plan['published'].items():
        for name,entry in group.items():
            result=measurements[key]['published'][name]['cubediff']
            add(key,name,entry,'cubediff','published',entry['file_sha256'],entry['source'],result['status'])
    for key,group in plan['text_products'].items():
        for name,entry in group.items():
            if entry.get('collection')=='snapshot':continue
            add(key,name,entry,mode(entry),'public_text',entry['sha256'],entry['source'],entry['linux']['status'])
    for key,group in plan['file_references'].items():
        for name,data in group.items():
            if 'public'not in data:continue
            pub=data['public']
            if pub['source'] in roster:
                if (roster[pub['source']]['method']!='textdiff' or roster[pub['source']]['tests']!=[key]
                    or roster[pub['source']]['sha256']!=pub['sha256']):raise ValueError('Unexpected overlap')
                continue
            method='cnetdiff' if name.endswith('.net')else'SHA-256'
            add(key,name,pub,method,'file_outputs',pub['sha256'],pub['source'],pub['linux']['status'])
    plan['message_cases']=remainder(plan,roster,all_sources)
    plan['official_products']=roster
    return audit(plan)

def audit(plan):
    index=read(base/'inventory.json')
    outputs=plan['official_products']
    methods=collections.Counter(r['method']for r in outputs.values())
    if outputs.keys()!=index['files'].keys()or methods!={'cubediff':620,'cnetdiff':44,'textdiff':450,'SHA-256':47,
                    'messages':43,'manual':10}:raise ValueError('Incomplete generic product roster '+str(methods))
    units={k.split('/truth/')[0]for k in outputs}
    in_source=[e['source'] for group in plan['text_products'].values() for e in group.values()
               if e.get('collection')=='snapshot']
    combined=units|{k.split('/truth/')[0]for k in in_source}
    expected={f.parent.relative_to(src.parent).as_posix()for f in (src/'src').glob('*/apps/*/tsts/*/Makefile')}
    if len(units)!=629 or len(expected)!=630 or combined!=expected or len(set(in_source)&set(outputs))!=4:
        raise ValueError('Reference data does not cover all application test folders')
    known=set()
    ids={c['id']for c in plan['cases']}
    for key,entry in outputs.items():
        if any(entry[k]!=v for k,v in origin(key,index['files'][key]).items()):raise ValueError('Wrong product identity')
        if not set(entry['tests'])<=ids:raise ValueError('Missing workflow')
        if entry['via']=='messages':
            if compare_messages(entry['expected'],entry['control'])!=entry['linux']:raise ValueError('Wrong Linux category')
            known.update(entry['tests'])
        if (entry['via']=='manual')!= (not entry['tests']):raise ValueError('No execution target '+key)
    if sorted(known)!=plan['message_cases']or len(known)!=110:raise ValueError('Wrong diagnostic mapping')
    return dict(methods=dict(methods),files=len(outputs),workflows_with_logs=len(known),
                archive_folders=len(units),combined_folders=len(combined),source_files=len(in_source),
                index_sha256=signature(outputs),source_sha256=filehash(base/'inventory.json'))
