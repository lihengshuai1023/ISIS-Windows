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
