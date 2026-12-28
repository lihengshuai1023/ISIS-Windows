"""Expose each explicit local spiceinit invocation and the distinct web checks.

Keep process exit, whole workflow and service outcomes separate. In a pipeline a
later step or its pixel comparison can fail even after successful initialization.
"""
import csv,io
from collections import Counter

SERVICES={'WEB-loopback':'本机 spiceserver 回环选核',
          'WEB-USGS':'USGS 远程选核',
          'WEB-SpiceQL':'SpiceQL 远程查询 MRO 核',
          'WEB-Terrain':'远程火星 DEM 与地面坐标'}
def analyze(plan,records):
    events=[]
    shapes={}
    for case in plan['cases']:
        if case['kind']=='negative':continue
        key=case['id']
        record=records.get(key,{})
        calls=[row for row in case.get('steps',[]) if not row[0].startswith('@')]
        expected=[item[0] for item in calls]
        returned=record.get('steps',[])
        if 'spiceinit' not in expected:continue
        for index,step in enumerate(calls):
            if step[0]!='spiceinit':continue
            args={k.lower():v for k,eq,v in (a.partition('=') for a in step[1:]) if eq}
            shape=args.get('shape','default').lower()
            group=shapes.setdefault(shape,Counter())
            status='NOT_RUN'
            code=None
            if index<len(returned):
                if [v['tool'] for v in returned[:index+1]]!=expected[:index+1]:status='ORDER_MISMATCH'
                else:
                    code=returned[index].get('exit')
                    status='EXIT_0' if code==0 else 'ERROR' if code is not None else 'NO_EXIT'
            group[status]+=1
            events.append(dict(id=key,step=index+1,shape=shape,input=args.get('from',''),model=args.get('model',''),
                    ck=args.get('ck',''),exit=code,state=status,workflow=record.get('status','NOT_RUN')))
    services={key:records.get(key,{}).get('status','NOT_RUN') for key in SERVICES
              if key!='WEB-Terrain' or key in plan.get('ground',{})}
    return dict(scope='Explicit spiceinit commands in non-negative local workflows. EXIT_0 is a process return code only. Dedicated service tests and full workflow results are reported separately.',
                shapes={k:dict(v)for k,v in sorted(shapes.items())},calls=events,services=services)

def table_content(report):
    table=io.StringIO(newline='')
    writer=csv.writer(table,delimiter='\t',lineterminator='\r\n')
    writer.writerow(['流程编号','步骤','形状模式','输入影像','用户地形文件','指定姿态核','spiceinit 退出码','启动执行结果','整条流程判定'])
    for row in report['calls']:
        writer.writerow([row[k]for k in ('id','step','shape','input','model','ck','exit','state','workflow')])
    writer.writerow([])
    writer.writerow(['服务检查编号','检查内容','整条流程判定'])
    for key,status in report['services'].items():writer.writerow([key,SERVICES[key],status])
    return table.getvalue().encode('utf-8-sig')

def save(folder,report):
    (folder/'spiceinit.tsv').write_bytes(table_content(report))

def check(folder,report,expected):
    path=folder/'spiceinit.tsv'
    body=table_content(report)
    return (report==expected and path.is_file() and not path.is_symlink()
            and path.stat().st_size==len(body) and path.read_bytes()==body)

def brief(report):
    total=len(report['calls'])
    done=sum(row['state']=='EXIT_0' for row in report['calls'])
    values='，'.join(f"{k} {v.get('EXIT_0',0)}/{sum(v.values())}"for k,v in report['shapes'].items())
    lines=[f"本地处理流程显式调用 spiceinit，正常退出 {done}/{total} 次。{values}。",
           '该计数只检查命令退出码。影像、标定及后续步骤的判定以整条流程为准。']
    for key,status in report['services'].items():lines.append('    '+SERVICES[key]+'    '+status)
    return lines
