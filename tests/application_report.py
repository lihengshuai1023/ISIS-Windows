"""Per-command index of recorded results. Count each related workflow just once.

A failure in a multi-step pipeline is not attributed to each application.
Keep negative tests separate so they cannot stand in for a successful run.
"""
from collections import Counter
import csv,io,hashlib
from inventory import inventory,GUI,SCRIPTS

statuses=('PASS','REVIEW','FAIL','SKIP','NOT_RUN')
helpers={'downloadIsisData':'CHECK-download','isisdata_mockup':'CHECK-mockup',
         'findFeaturesSegment':'CHECK-segments'}
services={'WEB-loopback':('spiceinit','spiceserver','campt'),
          'WEB-USGS':('spiceinit','campt'),'WEB-Terrain':('spiceinit','campt')}

def associations(plan):
    positive={k:set() for k in list(plan['apps'])+sorted(SCRIPTS)}
    negative={k:set() for k in positive}
    for c in inventory(plan):
        name=c['id']
        if name.startswith('UI-') and c['app'] in positive:
            positive[c['app']].add(name)
        for app in {'CHECK-jpeg':('std2isis',),'CHECK-equalizer':('equalizer',)}.get(name,()):
            if app in positive:positive[app].add(name)
        for app in services.get(name,()):
            if app in positive:positive[app].add(name)
        if 'steps' in c:
            for step in c['steps']:
                app=step[0]
                if app in plan['apps']:
                    (negative if c['kind']=='negative' else positive)[app].add(name)
    for k,name in helpers.items():positive[k].add(name)
    return positive,negative

def render(plan,records):
    values={}
    for row in records:
        if row['id'] in values or row['status'] not in statuses[:-1]:raise ValueError('Invalid command record')
        values[row['id']]=row['status']
    def status(key):return values.get(key,'NOT_RUN')
    positive,negative=associations(plan)
    out=io.StringIO(newline='')
    writer=csv.writer(out,delimiter='\t',lineterminator='\r\n')
    writer.writerow(['命令名','文件','模块','类型','启动检查','相关流程数',*statuses,
                     '预期拒绝检查数','预期拒绝通过数','未通过或未运行的相关流程','预期拒绝检查中待查看的项目'])
    totals={}
    for name in sorted(positive):
        script=name in SCRIPTS
        section='scripts' if script else 'apps'
        summary=totals.setdefault(section,dict(total=0,launch=Counter(),exercised=0,complete=0))
        launch=status(('SCRIPT-' if script else 'CLI-')+name)
        summary['total']+=1
        summary['launch'][launch]+=1
        related=positive[name]
        counts=Counter(status(key) for key in related)
        if launch=='PASS' and counts['PASS']:
            summary['exercised']+=1
            if counts['PASS']==len(related):summary['complete']+=1
        def attention(items):
            return '  '.join(status(k)+' '+k for k in sorted(items) if status(k)!='PASS')
        label='hyb2oncal' if name=='hyb2onccal' else name
        kind='脚本' if script else '窗口' if name in GUI else '本机服务' if name=='spiceserver' else '处理流程'
        module='Python' if script else plan['apps'][name]['module']
        rejected=negative[name]
        writer.writerow([label,name+('.cmd' if script else '.exe'),module,kind,launch,len(related),
                        *[counts[k] for k in statuses],len(rejected),sum(status(k)=='PASS' for k in rejected),
                        attention(related),attention(rejected)])
    data=out.getvalue().encode('utf-8-sig')
    totals['sha256']=hashlib.sha256(data).hexdigest()
    return data,totals

def save(root,plan,records):
    contents,summary=render(plan,records)
    (root/'commands.tsv').write_bytes(contents)
    return summary

def check(root,plan,records,summary):
    if summary is None and 'classes' not in plan:return True
    contents,expected=render(plan,records)
    target=root/'commands.tsv'
    return summary==expected and target.is_file() and target.stat().st_size==len(contents) and target.read_bytes()==contents
