"""One row per published generic product. Diagnostic comparison does not
override the result of the test that produced the file.
"""
import collections,csv,hashlib,io,re

def messages(text):
    # Preserve the ordered headings and bodies, not echoed test titles,
    # shell prompts or an incidental run time. No absolute host path is saved.
    entries=[]
    for tag,body in re.findall(r'(?mi)^\*\*([A-Z/ ]*ERROR)\*\*[ \t]*(.*)$',text):
        norm=' '.join(body.replace('\\','/').split())
        entries.append([tag.upper(),hashlib.sha256(norm.encode('utf8')).hexdigest()])
    return entries

def compare_messages(base,actual):
    if len(base)!=len(actual):return 'COUNT'
    if [v[0]for v in base]!=[v[0]for v in actual]:return 'CLASSES'
    if base!=actual:return 'BODY'
    return 'MESSAGES'

def validate(plan,record):
    required=record['id']in plan.get('message_cases',[])
    if required!=('message_log'in record):raise ValueError('Message coverage differs')
    if required:
        values=record['message_log']
        if not isinstance(values,list)or len(values)>200:raise ValueError('Invalid diagnostic list')
        if any(not re.fullmatch('[A-Z/ ]*ERROR',kind) or not re.fullmatch('[0-9a-f]{64}',value)
               for kind,value in values):raise ValueError('Invalid message measurement')

def outcome(spec,records):
    via=spec['via']
    if via=='manual':return 'MANUAL'
    if via=='messages':
        if not all('message_log'in records.get(k,{})for k in spec['tests']):return 'NOT_RUN'
        values=[v for k in spec['tests']for v in records[k]['message_log']]
        return compare_messages(spec['expected'],values)
    row=records.get(spec['tests'][0],{})
    entry=row.get(via,{}).get(spec['name'],{})
    if via=='published':entry=entry.get('cubediff',{})
    if via=='file_outputs':entry=entry.get('public',{})
    return entry.get('status','NOT_RUN')

def table(plan,records):
    by_id={r['id']:r for r in records}
    for record in by_id.values():
        if record['status']in ('PASS','REVIEW'):validate(plan,record)
    output=io.StringIO(newline='')
    writer=csv.writer(output,delimiter='\t',lineterminator='\r\n')
    writer.writerow(['应用','上游测试','公开产物','核对方式','Linux 对公开参考','本次对公开参考','状态分类相同',
        '测试编号','核对对象','公开字节数','公开文件 SHA-256','来源'])
    by_method=collections.defaultdict(collections.Counter)
    pair=collections.Counter()
    different=[]
    for key,spec in sorted(plan['official_products'].items()):
        result=outcome(spec,by_id)
        method=spec['method']
        by_method[method][result]+=1
        pair[spec['linux']+' / '+result]+=1
        same=''
        if result not in ('NOT_RUN','MANUAL'):
            same='是' if spec['linux']==result else '否'
            if same=='否':different.append(key)
        folder,file=key.split('/truth/',1)
        writer.writerow([spec['app'],folder.rsplit('/',1)[1],file,method,spec['linux'],result,same,
                         '  '.join(spec['tests']),spec.get('name',''),spec['bytes'],spec['sha256'],key])
    totals=sum(by_method.values(),collections.Counter())
    summary=dict(available=sum(totals.values()),manual=totals['MANUAL'],not_run=totals['NOT_RUN'],
                 checked=sum(totals.values())-totals['MANUAL']-totals['NOT_RUN']-totals['ERROR']-totals['NO_RESULT'],
                 failed=totals['ERROR']+totals['NO_RESULT'],pairs=dict(pair),changed=different,
                 counts={k:dict(v)for k,v in sorted(by_method.items())})
    return summary,output.getvalue().encode('utf-8-sig')

def save(dest,plan,records):
    stats,body=table(plan,records)
    (dest/'official-files.tsv').write_bytes(body)
    return stats

def check(dest,plan,records,declared):
    if not plan.get('official_products'):return declared is None
    stats,body=table(plan,records)
    file=dest/'official-files.tsv'
    return (stats==declared and file.is_file() and not file.is_symlink() and file.stat().st_size==len(body)
            and file.read_bytes()==body)
