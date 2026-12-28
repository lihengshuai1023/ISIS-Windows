"""Group native command, positive workflow and standalone class results by source module.

Only use the trusted local plan and class index for names and membership.
Cross-module workflows count once per related module. A base command processing
an MRO cube does not become an MRO command. The separate C++ assertions,
negative tests and helper scripts are reported elsewhere.
"""
from collections import Counter,defaultdict
import csv,json,io,re,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tests'))
from application_report import associations,statuses
from inventory import inventory

def index(kit,plan):
    commands=defaultdict(set)
    classes=defaultdict(set)
    for name,meta in plan['apps'].items():
        module=meta['module']
        if not re.fullmatch('[a-z0-9_]+',module):raise ValueError('Bad application module')
        commands[module].add(name)
    fixtures=json.loads((kit/'validation/class-index.json').read_bytes())['cases']
    expect={c['app'] for c in plan['cases'] if c['kind']=='object-test'}
    if set(fixtures)!=expect:raise ValueError('Class list differs from local package')
    for name,meta in fixtures.items():
        path=meta['folder'].split('/')
        if path[:2]!=['isis','src'] or not re.fullmatch('[a-z0-9_]+',path[2]):
            raise ValueError('Unexpected class module')
        classes[path[2]].add('OBJ-'+name)
    linked,_=associations(plan)
    return {key:(commands[key],classes[key],linked) for key in sorted(commands.keys()|classes.keys())}

def analyze(kit,plan,values):
    def status(key):return values.get(key,'NOT_RUN')
    if set(values.values())-set(statuses):raise ValueError('Unknown status')
    def tally(ids):return dict(Counter(status(k)for k in ids))
    output={}
    for module,(tools,objects,linked)in index(kit,plan).items():
        launched={'CLI-'+name for name in tools}
        workflows={code for name in tools for code in linked[name]}
        run={name for name in tools if status('CLI-'+name)=='PASS' and any(status(k)=='PASS'for k in linked[name])}
        output[module]=dict(commands=sorted(tools),classes=sorted(objects),workflows=sorted(workflows),
            launch=tally(launched),positive=tally(workflows),standalone=tally(objects),
            exercised=len(run),without_positive_pass=sorted(tools-run),
            attention={k:status(k)for k in sorted(launched|objects|workflows)if status(k)!='PASS'})
    return output

def checked(kit,plan,report):
    # Only reconstruct counts from a fully validated journal. In an incomplete
    # run readrun marks every absent, rejected or corrupt record as missing.
    ids={c['id']for c in inventory(plan)}
    missing=set(report['missing'])
    issues={r['id']:r['status']for r in report['issues']}
    if not (missing|issues.keys())<=ids or missing&issues.keys():raise ValueError('Bad module record set')
    values={key:issues.get(key,'PASS')for key in ids-missing}
    if len(values)!=report['reported'] or dict(Counter(values.values()))!=report['counts']:
        raise ValueError('Per-module counts inconsistent with the journal')
    return analyze(kit,plan,values)

def write(dest,modules):
    stream=io.StringIO(newline='')
    out=csv.writer(stream,delimiter='\t',lineterminator='\r\n')
    out.writerow(['上游源码模块','应用数','启动通过','启动且至少一条正向流程通过','正向流程数',
        *['流程 '+k for k in statuses],'独立类测试数',*['类 '+k for k in statuses],
        '应用文件名（不含 .exe）','未同时通过启动和正向检查的应用','独立类测试编号','需查看的编号和状态'])
    for module,r in modules.items():
        out.writerow([module,len(r['commands']),r['launch'].get('PASS',0),r['exercised'],len(r['workflows']),
            *[r['positive'].get(k,0)for k in statuses],len(r['classes']),
            *[r['standalone'].get(k,0)for k in statuses],'  '.join(r['commands']),
            '  '.join(r['without_positive_pass']),'  '.join(r['classes']),
            '  '.join(v+' '+k for k,v in r['attention'].items())])
    (dest/'modules.tsv').write_bytes(stream.getvalue().encode('utf-8-sig'))

def brief(modules):
    count=sum(bool(v['commands']) for v in modules.values())
    extra=len(modules)-count
    return (f"按上游源码目录分组，{count} 个模块含应用程序，另有 {extra} 个模块只列独立类测试。"
            "跨模块流程会分别列入相关模块。模块名不代表输入影像的全部任务。")
