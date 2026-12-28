"""Report the original textdiff results separately from the portability
checks. A successful numeric check does not imply identical character data.
"""
import collections,csv,io,math,re,zipfile
from pathlib import Path
from package_identity import filehash

def mode(spec):
    return {'hash':'SHA-256','merge':'cnetdiff'}.get(spec['action'],'textdiff')

def validate_one(ref,item):
    method=mode(ref)
    status=item['status']
    if status=='ERROR':raise ValueError('Unresolved supplemental execution')
    if not re.fullmatch('[a-f0-9]{64}',item['sha256'])or item['bytes']<0:raise ValueError('Missing file evidence')
    if ('filter'in ref)!=('unfiltered_sha256'in item and 'unfiltered_bytes'in item):
        raise ValueError('Missing unfiltered comparison')
    if 'filter'in ref and (not re.fullmatch('[a-f0-9]{64}',item['unfiltered_sha256'])
            or item['unfiltered_bytes']<0):raise ValueError('Invalid original comparison')
    exact=ref['sha256']==item['sha256']
    if exact and item['bytes']!=ref['bytes']:raise ValueError('Conflicting product size')
    if method=='SHA-256':
        if status!=('IDENTICAL'if exact else 'DIFFERENT'):raise ValueError('Conflicting binary comparison')
    elif method=='cnetdiff':
        if status not in ('IDENTICAL','DIFFERENT')or (status=='DIFFERENT')!=bool(item.get('reason')):
            raise ValueError('Invalid merge comparison')
    else:
        if not re.fullmatch('[a-f0-9]{64}',item['normalized']):raise ValueError('Missing text digest')
        if (ref['normalized']==item['normalized'])!=item['same_text']:raise ValueError('Different text identity')
        if exact and not item['same_text']:raise ValueError('Identical file with different text')
        if status not in ('WITHIN','DIFFERENT','LINES','WORDS','VALUE_TYPE'):raise ValueError('Invalid textdiff status')
        if item['exit']!=int(status!='WITHIN'):raise ValueError('Check textdiff exit status')
        if status in ('WITHIN','DIFFERENT'):
            x=item['maximum']
            if not math.isfinite(x)or x<0 or (x<=float(ref['tolerance']['value']))!=(status=='WITHIN'):
                raise ValueError('Check textdiff threshold')
        if item['same_text'] and status!='WITHIN':raise ValueError('Identical text failed original comparator')

def validate(specs,record):
    actual=record.get('public_text',{})
    if actual.keys()!=specs.keys():raise ValueError('Incomplete text comparison')
    for leaf,ref in specs.items():validate_one(ref,actual[leaf])

def evaluate(kit,case,specs,record,folder,env,log):
    from text_execution import collect
    with zipfile.ZipFile(kit/'validation/public-text.zip')as bundle:
        products=collect(kit,case,specs,folder,env,log,bundle)
    record['public_text']=products
    failed=[k for k,r in products.items() if r['status']=='ERROR']
    if failed:
        record.update(workflow_status=record['status'],status='FAIL',reason='Public output check failed for '+failed[0])
    else:validate(specs,record)

def table(plan,records):
    values={r['id']:r for r in records}
    counts=collections.defaultdict(collections.Counter)
    pairs=collections.Counter()
    snapshot=collections.Counter()
    available=checked=exact=normalized=0
    stream=io.StringIO(newline='')
    writer=csv.writer(stream,delimiter='\t',lineterminator='\r\n')
    writer.writerow(['测试编号','公开参考产物','取值步骤','核对方式','Linux 对公开参考','本次对公开参考',
        '本次与公开参考字节相同','本次与公开参考统一换行后相同','本次与 Linux 统一换行后相同','绝对容差','容差来源',
        'Linux 最大数字差','本次最大数字差','本次退出码','本次原始 SHA-256','Linux 原始 SHA-256','公开 SHA-256','公开来源','参考文件来源',
        '后处理','后处理前本次 SHA-256','后处理前 Linux SHA-256'])
    for key,group in sorted(plan['text_products'].items()):
        result=values.get(key,{})
        if result.get('status') in ('PASS','REVIEW'):validate(group,result)
        for leaf,ref in sorted(group.items()):
            available+=1
            left=ref['linux']
            right=result.get('public_text',{}).get(leaf,{})
            method=mode(ref)
            text=method=='textdiff'
            status=right.get('status','NOT_RUN')
            counts[method][status]+=1
            repo=ref.get('collection')=='snapshot'
            if repo:snapshot[status]+=1
            pairs[left['status']+' / '+status]+=1
            seen='sha256'in right
            if seen:
                checked+=1
                exact+=right['sha256']==ref['sha256']
                normalized+=int(right.get('same_text',False))
            def flag(test):return ('一致' if test else '不同')if seen else ''
            writer.writerow([key,leaf,ref['action'],method,left['status'],status,flag(right.get('sha256')==ref['sha256']),
                flag(right.get('same_text'))if text else '',flag(right.get('normalized')==left.get('normalized'))if text else '',
                ref['tolerance']['value']if text else '',ref['tolerance']['origin']if text else '',
                left.get('maximum',''),right.get('maximum',''),right.get('exit',''),right.get('sha256',''),
                left['sha256'],ref['sha256'],ref['source'],'源码快照' if repo else 'USGS 通用档案',
                ref.get('filter',''),right.get('unfiltered_sha256',''),left.get('unfiltered_sha256','')])
    summary=dict(available=available,checked=checked,byte_exact=exact,same_text=normalized,
                 methods={k:dict(v)for k,v in counts.items()},pairs=dict(pairs),snapshot=dict(snapshot))
    return summary,stream.getvalue().encode('utf-8-sig')

def save(dest,plan,records):
    stats,body=table(plan,records)
    (dest/'ancillary.tsv').write_bytes(body)
    return stats

def check(dest,plan,records,declared):
    if not plan.get('text_products'):return declared is None
    stats,body=table(plan,records)
    file=dest/'ancillary.tsv'
    return (stats==declared and file.is_file() and not file.is_symlink() and file.stat().st_size==len(body)
            and file.read_bytes()==body)
