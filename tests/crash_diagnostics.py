"""Isolate failing Windows processes without replacing the original group record."""
import collections,traceback
from package_identity import filehash
from cpp_records import verify

# Access violation, illegal instruction, heap corruption, stack overflow
# and fail-fast / security-cookie termination. Do not retry timeouts.
EXCEPTIONS={0xc0000005,0xc000001d,0xc0000374,0xc00000fd,0xc0000409}

def needed(case,row):
    rc=row.get('exit')
    return (case['kind']=='upstream-cpp' and len(case['ids'])>1 and row.get('status')=='FAIL'
            and type(rc) is int and (rc&0xffffffff) in EXCEPTIONS)

def filename(case,index):
    return f"{case['id']}.isolated-{index:03d}.log"

def run(root,case,parent,env,logs):
    from cpp_trials import Workspace,run_group
    results={}
    workspace=None
    for i,key in enumerate(case['ids'],1):
        target=logs/filename(case,i)
        try:
            if workspace is None:workspace=Workspace(parent,root/'validation/cpp-data.zip')
            trial=run_group(root/'validation/isis-tests.exe',workspace,env,
                root/'etc/SpiceQL/spiceqldb.hdf',case['group'],[key],target,case['timeout'])
            if trial['status']!='FAIL':verify(dict(case,ids=[key]),trial)
        except Exception:
            workspace=None
            with target.open('a',encoding='utf8') as fp:fp.write(traceback.format_exc())
            trial=dict(ids=[key],group=case['group'],status='ERROR',checks=0)
        trial['log_sha256']=filehash(target)
        results[key]=trial
    return results

def validate(case,row,logs):
    if not needed(case,row):
        if 'isolated' in row:raise ValueError('Unexpected isolated test results')
        return
    items=row['isolated']
    if (set(items)!=set(case['ids']) or 'cpp' in row or row['group']!=case['group']
            or row['ids']!=case['ids'] or row['checks']!=0):
        raise ValueError('Unexpected original group result or isolated case list')
    for i,key in enumerate(case['ids'],1):
        item=items[key]
        log=logs/filename(case,i)
        if (item['ids']!=[key] or item['group']!=case['group'] or log.is_symlink()
                or not log.is_file() or log.stat().st_size>64*2**20 or filehash(log)!=item['log_sha256']):
            raise ValueError('Changed isolated log or test name '+key)
        if item['status'] in ('FAIL','ERROR'):
            if item['checks']!=0 or 'cpp' in item:raise ValueError('Unexpected crash checks')
        else:verify(dict(case,ids=[key]),item)

def brief(row):
    counts=collections.Counter(v['status'] for v in row['isolated'].values())
    detail='  '.join(f'{s} {counts[s]}' for s in sorted(counts))
    lines=[f"    原组异常退出 0x{row['exit']&0xffffffff:08X}。独立进程复跑结果    {detail}。保留原组失败。"]
    for i,key in enumerate(row['ids'],1):
        trial=row['isolated'][key]
        if trial['status']!='PASS':
            lines.append(f"        {trial['status']}    {key}    logs/{filename(row,i)}")
    return lines
