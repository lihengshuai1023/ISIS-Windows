"""Confirm a change confined to the PDS4 XML modification date without ignoring it.

The test already records SHA-256 of its entire UTF-8 transcript, including
whitespace and excluded fields. Reconstruct one candidate transcript using
only the first reported date and verify the whole transcript hash.
"""
import datetime,json,re,zipfile
from class_compare import checksum

KEY='OBJ-ProcessExportPds4'
_TAG=re.compile(r'<modification_date>([0-9]{4}-[0-9]{2}-[0-9]{2})</modification_date>')

def candidate(original,row):
    info=row.get('details',{})
    compare=info.get('cross',{})
    if (row.get('status')!='REVIEW' or row.get('exit')!=0 or info.get('linux_exit')!=0 or
        compare.get('status')!='DIFFERENT' or info.get('linux_sha256')!=checksum(original)):return None
    first=compare.get('first',{})
    tags=[_TAG.fullmatch(str(first.get(k))) for k in ('expected','observed')]
    if not all(tags):return None
    old,new=[tag[1] for tag in tags]
    try:
        for day in (old,new):datetime.date.fromisoformat(day)
    except ValueError:return None
    if old==new:return None
    before=tags[0][0]
    count=original.count(before)
    if not count or compare.get('errors')!=count:return None
    target=original.replace(before,tags[1][0])
    digest=checksum(target)
    if digest!=info.get('normalized') or digest!=info.get('output'):return None
    return dict(case=KEY,original=old,observed=new,occurrences=count,
                source_sha256=info['linux_sha256'],observed_sha256=digest,bytes=len(target.encode('utf8')),
                status=row['status'])

def analyze(root,records):
    row=records.get(KEY)
    if not root or not row or row.get('status')!='REVIEW':return None
    with zipfile.ZipFile(root/'validation/class-linux.zip')as z:
        ref=json.loads(z.read('ProcessExportPds4.json'))
    return candidate(ref['text'],row)

def brief(data):
    if data is None:return []
    return [f"ProcessExportPds4 的 {data['occurrences']} 处 modification_date 从 {data['original']} 变为 {data['observed']}。"
            f"仅替换该日期即可复现整份 {data['bytes']:,} 字节输出的 SHA-256，仍保留 REVIEW。"]

def window(start,end,text):
    return dict(start=start.isoformat(),end=end.isoformat(),zone='UTC0',dates=_TAG.findall(text))

def replay(original,case,row):
    """Replay all dates including a possible midnight. No other edits allowed."""
    from class_compare import compare
    from class_trials import verify
    verify(case,row)
    d=row['details']
    w=d['date_window']
    start,end=(datetime.datetime.fromisoformat(w[k]) for k in ('start','end'))
    if (case['id']!=KEY or row['exit']!=0 or d['linux_exit']!=0 or d['upstream']['status']!='MATCH'
        or w['zone']!='UTC0' or any(v.utcoffset()!=datetime.timedelta(0) for v in (start,end))
        or not 0<=(end-start).total_seconds()<=case['timeout']+5):
        raise ValueError('PDS4 进程或计时异常')
    old=_TAG.findall(original)
    current=w['dates']
    if (len(current)!=25 or len(old)!=25 or len(set(old))!=1 or
        checksum(original)!=case['linux_sha256'] or current!=sorted(current) or
        any(not start.date()<=datetime.date.fromisoformat(v)<=end.date() or
            datetime.date.fromisoformat(v).isoformat()!=v for v in current)):
        raise ValueError('PDS4 修改日期与运行时段不符')
    dates=iter(current)
    rebuilt=_TAG.sub(lambda m: m[0].replace(m[1],next(dates)),original)
    if (d['normalized']!=d['output'] or d['output']!=checksum(rebuilt) or
        d['cross']!=compare(original,rebuilt,dict(abs_tol=case['abs_tol'],exclusions=[])) or
        d.get('date_only')!=candidate(original,row)):
        raise ValueError('PDS4 全文或日期以外内容发生变化')
    return f"25 处日期与运行时段相符，重建整份 {len(rebuilt.encode('utf8')):,} 字节输出的 SHA-256 一致"
