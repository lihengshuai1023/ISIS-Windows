"""Validate the actual content of raw exports, detached image files, control
networks and text products. Each Linux measurement is tied to the same recipe.
Generic public comparisons are supplementary and retain their own verdict.
"""
import collections,csv,hashlib,io,math,re,zipfile
from pathlib import Path
from package_identity import filehash
import export_labels

def digest(data):return hashlib.sha256(data).hexdigest()

def kind(name):
    ext=Path(name).suffix.lower()
    if ext=='.net':return 'CNET'
    if ext in ('.raw','.img'):return 'BINARY'
    if ext in ('.lis','.txt','.xml','.pvl','.1','.xsd','.csv','.db'):return 'TEXT'
    raise ValueError('Unknown product format')

def pvl(body):
    # Output from cnetbin2pvl uses PVL line continuations, even for a serial
    # number. Retain both record order and all data fields including flags.
    lines=[]
    for s in body.splitlines():
        line=s.strip()
        if not line or line.startswith('#'):continue
        if re.match(r'^[a-zA-Z_0-9]+\s*=',line) or line.lower()in ('end','end_group','end_object'):
            lines.append(line)
        elif lines:
            if lines[-1].endswith('-'):lines[-1]=lines[-1][:-1]+line
            else:lines[-1]+=' '+line
        else:raise ValueError('Malformed PVL continuation')
    out=[]
    for line in lines:
        if '='not in line:
            out.append(line)
            continue
        key,value=[piece.strip()for piece in line.split('=',1)]
        if key in ('UserName','LastModified','Created','DateTime'):value='@runtime@'
        if key=='ChooserName':
            # Some apps embed their absolute executable path as the chooser.
            path=value.strip('"').replace('\\','/')
            if '/bin/' in path or re.fullmatch(r'[\w-]+\.exe',path,re.I):
                value=re.sub(r'(?i)\.exe$','',path.rsplit('/',1)[-1])
        out.append(key+'='+value)
    if (out[:1]!=['Object=ControlNetwork'] or out[-2:]!=['End_Object','End']
        or out.count('End_Object')!=1+out.count('Object=ControlPoint')
        or out.count('End_Group')!=out.count('Group=ControlMeasure')):
        raise ValueError('Malformed control network structure')
    return out

def database(body,root):
    body=re.sub(r'-\r?\n[ \t]+','',body.replace('\\','/'))
    prefix=str(root).replace('\\','/').rstrip('/')+'/' if root else ''
    def replace_file(match):
        value=match[2].strip().strip('"')
        if prefix and value.startswith(prefix):return match[1]+'@data@/'+value[len(prefix):]
        if re.match(r'(?i)(/|[a-z]:/)',value):raise ValueError('Unexpected database root')
        return match[0]
    body=re.sub(r'(?m)^([ \t]*(?:File|SpacecraftClockKernel|LeapsecondKernel)[ \t]*=[ \t]*)([^\n]+)$',replace_file,body)
    body,n=re.subn(r'(?m)^([ \t]*RunTime[ \t]*=[ \t]*)\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d$',r'\1@runtime@',body)
    if n!=1:raise ValueError('Missing kernel database timestamp')
    return body

def exact_text(name):
    return name in export_labels.LABELS or name.lower().endswith(('.csv','.xsd','.db'))

def canonical(name,body,root=None,companion=None):
    if kind(name)=='CNET':lines=pvl(body)
    else:
        # Preserve line order, names, text, and all numbers. Ignore the
        # generation date of the PDS4 label, leaving observation times intact.
        if name.lower().endswith('.xml'):
            if name in export_labels.LABELS:
                body=export_labels.canonical(name,body,companion)
                body,n=re.subn(r'(?<=<modification_date>)\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?=</modification_date>)','@date@',body)
                if n!=1:raise ValueError('Missing export timestamp')
            else:body=re.sub(r'(?<=<modification_date>)\d{4}-\d\d-\d\d(?=</modification_date>)','@date@',body)
        if name.lower().endswith('.db'):body=database(body,root)
        if name.lower().endswith('.lis'):body=body.replace('\\','/')
        lines=[s.rstrip()for s in body.splitlines()]
        if name=='checkLowCoverage.txt':
            # ControlNet::GetCubeSerials takes QHash keys, for which ordering
            # varies. Keep the original file digest and every row unchanged.
            rows=[line.split('\t')for line in lines]
            if (not rows or any(len(row)!=3 or not row[1] or not math.isfinite(float(row[2]))for row in rows)
                or len({row[1]for row in rows})!=len(rows)):raise ValueError('Invalid low coverage rows')
            lines=sorted(lines,key=lambda line:line.split('\t')[1])
        if name.lower().endswith('.pvl') and name!='diff.pvl':
            # Lists of fitted coefficients wrap at different columns.
            lines=[' '.join(' '.join(lines).split())]
    return ('\n'.join(lines)+'\n').encode('utf8')

def serial_order(text):
    return [line.split('\t')[1]for line in text.splitlines()]

def details(data,mode):
    lines=data.decode('utf8').splitlines()
    result=dict(canonical=digest(data),lines=len(lines))
    if mode=='CNET':
        result.update(points=lines.count('Object=ControlPoint'),measures=lines.count('Group=ControlMeasure'))
    return result

# IDs and serial numbers must stay exact even if they are all digits.
number=re.compile(r'(?<![\w.])([-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?)(?![\w.])')
identifiers=('NetworkId=','TargetName=','PointId=','SerialNumber=','ChooserName=','Description=',
             'AprioriXYZSourceFile=','AprioriRadiusSourceFile=')
def compare_data(reference,observed,mode):
    if reference==observed:return dict(status='IDENTICAL')
    import itertools
    first=None
    max_abs=0.
    count=changed=over=0
    ref=reference.decode('utf8').splitlines()
    got=observed.decode('utf8').splitlines()
    for n,(x,y)in enumerate(itertools.zip_longest(ref,got),1):
        if x==y:continue
        changed+=1
        reason=None
        if x is None or y is None:reason='length'
        elif mode=='EXACT':reason='text'
        elif mode=='CNET' and x.startswith(identifiers):reason='identifier'
        else:
            l=number.split(x)
            r=number.split(y)
            if l[::2]!=r[::2] or len(l)!=len(r):reason='text'
            else:
                for j in range(1,len(l),2):
                    if l[j]==r[j]:continue
                    a,b=float(l[j]),float(r[j])
                    if not math.isfinite(a) or not math.isfinite(b):raise ValueError('Invalid numeric output')
                    diff=abs(a-b)
                    max_abs=max(max_abs,diff)
                    count+=1
                    if (re.fullmatch(r'[+-]?\d+',l[j]) and re.fullmatch(r'[+-]?\d+',r[j]) or
                        not math.isclose(a,b,rel_tol=2e-8,abs_tol=1e-7)):
                        over+=1
                        if not reason:reason='number'
                        if first is None:first=dict(line=n,reason=reason,expected=l[j][:48],got=r[j][:48])
        if reason and not first:
            # Keep the location without duplicating local scratch paths.
            first=dict(line=n,reason=reason)
            if mode=='CNET' and x and '=' in x:first['field']=x.split('=',1)[0][:60]
    result=dict(status='DIFFERENT'if first else 'CLOSE',changed_lines=changed,changed_numbers=count,outside=over,max_abs=max_abs)
    if first:result['first']=first
    return result

def payload(bundle,sha):
    if not re.fullmatch(r'[a-f0-9]{64}',sha):raise ValueError('Invalid expected product key')
    if bundle.getinfo(sha).file_size>160*2**20:raise ValueError('Reference too large')
    body=bundle.read(sha)
    if digest(body)!=sha:raise ValueError('Product archive changed')
    return body

def same_bytes(a,b):
    return dict(status='IDENTICAL' if a['sha256']==b['sha256'] and a['bytes']==b['bytes'] else 'DIFFERENT')

def measure(name,ref,work,env,log,bundle):
    from driver import below
    from file_network import view,compare_public
    path=below(work,name)
    if not path.is_file()or path.is_symlink():raise ValueError('Missing file '+name)
    answer=dict(sha256=filehash(path),bytes=path.stat().st_size)
    mode=kind(name)
    if mode=='BINARY':answer['linux']=same_bytes(answer,ref)
    else:
        raw=view(work,name,env,log) if mode=='CNET' else path.read_text(encoding='utf-8-sig')
        if name in export_labels.LABELS:answer['companion']=export_labels.inspect(path)
        body=canonical(name,raw,env.get('ISISDATA'),answer.get('companion'))
        answer.update(details(body,mode))
        answer['linux']=compare_data(payload(bundle,ref['canonical']),body,'EXACT' if exact_text(name)else mode)
        if name=='checkLowCoverage.txt':
            answer['order']=serial_order(raw)
            answer['reordered']=answer['order']!=ref['order']
    if 'public'in ref:
        source=ref['public']
        answer['public']=compare_public(work,name,env,log,payload(bundle,source['sha256'])) if mode=='CNET' else same_bytes(answer,source)
    return answer

def validate(specs,record):
    products=record.get('file_outputs',{})
    if specs.keys()!=products.keys():raise ValueError('Incomplete file comparisons')
    different=[]
    for name,reference in specs.items():
        mode=kind(name)
        row=products[name]
        if not re.fullmatch('[0-9a-f]{64}',row['sha256'])or row['bytes']<0:raise ValueError('File identity missing')
        verdict=row['linux']
        if mode=='BINARY':
            if verdict!=same_bytes(reference,row):raise ValueError('Incorrect byte comparison')
        else:
            if not re.fullmatch('[0-9a-f]{64}',row['canonical']):raise ValueError('Missing normalized identity')
            exact=row['canonical']==reference['canonical']
            if (verdict['status']=='IDENTICAL')!=exact:raise ValueError('Invalid text identity result')
            for k in (('lines','points','measures')if mode=='CNET'else ('lines',)):
                if row[k]<0 or row[k]!=reference[k] and verdict['status']!='DIFFERENT':
                    raise ValueError('Unexpected network or table dimensions')
            if exact and verdict!=dict(status='IDENTICAL'):raise ValueError('Contradictory difference counts')
            if not exact and (verdict['status']not in ('CLOSE','DIFFERENT') or
                not 1<=verdict['changed_lines']<=max(reference['lines'],row['lines']) or
                not 0<=verdict['outside']<=verdict['changed_numbers'] or
                verdict['status']=='CLOSE' and (verdict['outside'] or verdict['changed_numbers']<1) or
                not math.isfinite(verdict['max_abs']) or verdict['max_abs']<0 or
                ('first'in verdict)!=(verdict['status']=='DIFFERENT')):raise ValueError('Inconsistent text differences')
        if exact_text(name) and verdict['status']=='CLOSE':raise ValueError('Expected an exact text comparison')
        if name in export_labels.LABELS:
            base=reference['companion']
            current=row['companion']
            export_labels.validate(name,base)
            export_labels.validate(name,current)
            same=all(base[k]==current[k] for k in ('name','declared','samples','lines','declared_samples','declared_lines',
                                                   'offset','image_sha256','status'))
            if not same or current['status']!='VERIFIED':different.append(name)
        if name=='checkLowCoverage.txt' and (row['reordered']!=(row['order']!=reference['order'])
                or verdict['status']!='DIFFERENT' and sorted(row['order'])!=sorted(reference['order'])):
            raise ValueError('Inconsistent coverage row order')
        if ('public'in row)!=('public'in reference):raise ValueError('Missing public control')
        if 'public'in row:
            answer=row['public']
            if mode=='CNET':
                if answer['status']not in ('IDENTICAL','DIFFERENT')or bool(answer.get('reason'))!=(answer['status']=='DIFFERENT'):
                    raise ValueError('Inconsistent cnetdiff report')
            elif answer!=same_bytes(reference['public'],row):raise ValueError('Incorrect public byte comparison')
        if verdict['status']=='DIFFERENT' and name not in different:different.append(name)
    return different

def evaluate(refs,record,work,env,log,archive):
    with zipfile.ZipFile(archive)as bundle:
        record['file_outputs']={name:measure(name,ref,work,env,log,bundle)for name,ref in refs.items()}
    errors=validate(refs,record)
    record['checks']+=len(refs)
    if errors and record['status']=='PASS':
        record.update(status='REVIEW',reason=('Stock CaSSIS template references an archive .img and fixed dimensions'
                                              if errors[0]=='cassis.xml' and record['file_outputs']['cassis.xml']['companion']['status']=='LEGACY_REFERENCE'
                                              else 'Output differs from Linux '+errors[0]))
    for name in errors:
        item=record['file_outputs'][name]
        result=item['linux']
        if name in export_labels.LABELS and result['status']=='IDENTICAL':
            data=item['companion']
            record.setdefault('differences',[]).append(dict(key='/file_outputs/'+name+'/companion',
                expected=dict(name=data['name'],samples=data['samples'],lines=data['lines'],image_sha256=refs[name]['companion']['image_sha256']),
                got=dict(name=data['declared'],samples=data['declared_samples'],lines=data['declared_lines'],image_sha256=data['image_sha256'])))
            continue
        if len(record.setdefault('differences',[]))<20:
            record['differences'].append(dict(key='/file_outputs/'+name,expected='Same content as Linux',
                                              got=str(result)[:200]))

def table(plan,records):
    known={row['id']:row for row in records}
    by_type=collections.defaultdict(collections.Counter)
    official=collections.Counter()
    paired=collections.Counter()
    limits=collections.Counter()
    actual=collections.Counter()
    available=images=0
    target=io.StringIO(newline='')
    writer=csv.writer(target,delimiter='\t',lineterminator='\r\n')
    writer.writerow(['测试编号','产物','类别','本次对 Linux','本次字节数','控制点','量测','差异行','首处差异类型',
                     'Linux 对公开参考','本次对公开参考','公开核对方式','本次 SHA-256','Linux 文件 SHA-256','公开文件 SHA-256','公开来源','低覆盖清单顺序变化','附件核对','标签所指文件','实际文件',
                     '标签列数','标签行数','实际列数','实际行数','像元起始偏移','附件字节数','附件 MD5','影像区 SHA-256','Linux 影像区 SHA-256'])
    for key,files in sorted(plan['file_references'].items()):
        record=known.get(key,{})
        if record.get('status') in ('PASS','REVIEW'):validate(files,record)
        for name,ref in files.items():
            mode=kind(name)
            row=record.get('file_outputs',{}).get(name,{})
            value=row.get('linux',{})
            status=value.get('status','NOT_RUN')
            by_type[mode][status]+=1
            origin=ref.get('public')
            left=right=method=''
            if origin:
                available+=1
                left=origin['linux']['status']
                right=row.get('public',{}).get('status','NOT_RUN')
                method='cnetdiff' if mode=='CNET' else 'SHA-256'
                official[right]+=1
                paired[left+' / '+right]+=1
            if mode=='CNET':
                for col in ('points','measures'):
                    limits[col]+=ref[col]
                    actual[col]+=row.get(col,0)
            if name.lower().endswith('.raw') and status=='IDENTICAL':images+=1
            extra=row.get('companion',{})
            writer.writerow([key,name,mode,status,row.get('bytes',''),row.get('points',''),row.get('measures',''),
                             value.get('changed_lines',''),value.get('first',{}).get('reason',''),left,right,method,
                             row.get('sha256',''),ref['sha256'],(origin or {}).get('sha256',''),(origin or {}).get('source',''),row.get('reordered',''),
                             *[extra.get(k,'') for k in ('status','declared','name','declared_samples','declared_lines','samples','lines',
                                                         'offset','bytes','md5','image_sha256')],ref.get('companion',{}).get('image_sha256','')])
    summary=dict(counts={k:dict(v)for k,v in by_type.items()},reference=dict(limits),measured=dict(actual),raw_exact=images,
                 public=available,public_counts=dict(official),pairs=dict(paired))
    return summary,target.getvalue().encode('utf-8-sig')

def save(dest,plan,records):
    stats,body=table(plan,records)
    (dest/'outputs.tsv').write_bytes(body)
    return stats

def check(dest,plan,records,declared):
    if not plan.get('file_references'):return declared is None
    stats,body=table(plan,records)
    file=dest/'outputs.tsv'
    return (stats==declared and file.is_file() and not file.is_symlink() and file.stat().st_size==len(body)
            and file.read_bytes()==body)
