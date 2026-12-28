"""Check the ordered help fields, printed defaults and choices of each ISIS application."""
import collections,csv,hashlib,io,re

def digest(data):
    return hashlib.sha256(data.encode('utf-8')).hexdigest()

def parse(text):
    fields=[]
    for line in text.splitlines():
        hit=re.fullmatch(r'[ \t]*([A-Za-z0-9_/]+)[ \t]*=[ \t]*(.*)',line)
        if hit:fields.append([hit[1],hit[2]])
        elif line.strip():
            if not fields or not line[0].isspace():raise ValueError('Unexpected help text')
            before=fields[-1][1]
            # ISIS PVL long words wrap using a trailing hyphen.
            fields[-1][1]=(before[:-1] if before.endswith('-') else before+' ')+line.strip()
    if not fields or any(not value for _,value in fields):raise ValueError('Incomplete parameter values')
    if len(set(k.upper()for k,v in fields))!=len(fields):raise ValueError('Duplicate parameter')
    return fields

def measure(plan,row,text):
    app=row['app']
    expected=plan.get('help_parameters',{}).get('commands',{}).get(app)
    if expected is None or row['status']!='PASS':return
    result=row['help_parameters']=dict(sha256=digest(text))
    try:
        result['fields']=parse(text)
        if result['fields']!=expected['fields']:raise ValueError('Parameter names, values or order differ from Linux')
        if result['sha256']!=expected['sha256']:raise ValueError('Help output formatting differs from Linux')
    except ValueError as error:
        row.update(status='FAIL',reason=str(error)+' for '+app,detail=text[-1400:])
        return
    row['checks']+=len(result['fields'])

def validate(plan,row):
    expected=plan.get('help_parameters',{}).get('commands',{}).get(row['app'])
    if expected is None:return
    observed=row['help_parameters']
    if (row.get('help_status')!='PASS' or row['exit']!=0 or
        observed['sha256']!=expected['sha256'] or observed['fields']!=expected['fields']):
        raise ValueError('Inconsistent parameter output for '+row['app'])

def table(plan,records):
    expected=plan['help_parameters']['commands']
    known={r['id']:r for r in records}
    if set(expected)!=set(plan['forms']):raise ValueError('Different form and command inventories')
    stream=io.StringIO(newline='')
    writer=csv.writer(stream,delimiter='\t',lineterminator='\r\n')
    writer.writerow(['命令','参数来源','序号','Linux 参数名','本次参数名','Linux 默认值和选项','本次默认值和选项',
                     '字段比较','整段帮助比较','Linux 帮助 SHA-256','本次帮助 SHA-256'])
    counts=collections.Counter()
    fields=collections.Counter()
    aliases=collections.Counter()
    for app,spec in sorted(expected.items()):
        row=known.get('CLI-'+app,{})
        if row.get('status')in ('PASS','REVIEW'):validate(plan,row)
        observed=row.get('help_parameters',{})
        actual=observed.get('fields',[])
        original=spec['fields']
        state=('NOT_RUN' if not observed else 'IDENTICAL' if observed['sha256']==spec['sha256'] and
               actual==original else 'DIFFERENT')
        counts[state]+=1
        source=plan['forms'][app]
        for idx in range(max(len(original),len(actual))):
            ref=original[idx]if idx<len(original)else ['','']
            got=actual[idx]if idx<len(actual)else ['','']
            result='NOT_RUN' if not observed else 'IDENTICAL' if ref==got else 'DIFFERENT'
            (fields if source==app else aliases)[result]+=1
            writer.writerow([app,source,idx+1,ref[0],got[0],ref[1],got[1],result,state,spec['sha256'],observed.get('sha256','')])
    return dict(commands=dict(counts),parameters=dict(fields),proxy=dict(aliases),
                expected=plan['help_parameters']['count']),stream.getvalue().encode('utf-8-sig')

def brief(data):
    return (f"命令帮助中的参数名、默认值和选项与 Linux 一致 {data['parameters'].get('IDENTICAL',0):,}/{data['expected']:,} 项。"
            f"isisui 转发 stats 帮助另有 {data['proxy'].get('IDENTICAL',0)} 项一致。详见 parameters.tsv。")

def save(dest,plan,records):
    info,data=table(plan,records)
    (dest/'parameters.tsv').write_bytes(data)
    return info

def check(dest,plan,records,claimed):
    if 'help_parameters'not in plan:return claimed is None
    info,body=table(plan,records)
    f=dest/'parameters.tsv'
    return (info==claimed and f.is_file() and not f.is_symlink() and f.stat().st_size==len(body)
            and f.read_bytes()==body)
