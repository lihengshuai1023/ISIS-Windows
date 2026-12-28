"""Collect the text products selected at build time. These are additional
diagnostics. Task recipes are data only and never executed by a shell.
"""
import datetime,hashlib,json,math,re,sys,tempfile
from pathlib import Path
from driver import run_process,below
from file_network import command,compare_public
from file_outputs import digest,payload
from package_identity import filehash

TOOLS=('catlab','cathist','catoriglab','tabledump','campt')
TABLES=('InstrumentPointing','InstrumentPosition','BodyRotation','SunPosition',
        'Fiducial Measurement','VIRHouseKeeping')

def call(tool,args,root,env,report):
    if tool not in (*TOOLS,'cnetmerge','lo2isis','cubediff'):raise ValueError('Unsupported label tool')
    job=command(tool,args,root,env,report)
    if job['exit']:raise ValueError(tool+' exit '+str(job['exit']))

def extract_log(case,position,log):
    # driver saves a JSON line with the arguments before each command.
    body=log.read_text(encoding='utf8')
    boundaries={}
    cursor=0
    indices=[i for i,step in enumerate(case['steps']) if not step[0].startswith('@')]
    for i in indices:
        marker=json.dumps(case['steps'][i],ensure_ascii=False)+'\n'
        at=body.find(marker,cursor)
        if at<0 or at and body[at-1]!='\n':raise ValueError('Missing log marker '+case['id'])
        cursor=at+len(marker)
        boundaries[i]=[at,cursor]
    offset=indices.index(position)
    start=boundaries[position][1]
    end=boundaries[indices[offset+1]][0]-1 if offset+1<len(indices)else len(body)
    segment=body[start:end]
    if len(segment)>=90000:raise ValueError('Truncated console output')
    return segment

def convert(text,action):
    if action=='basenames':return ''.join(line.replace('\\','/').rsplit('/',1)[-1]+'\n'for line in sorted(text.splitlines(),key=lambda item:item.replace('\\','/').rsplit('/',1)[-1]))
    if action=='mdis_names':return re.sub(r'(?m)^.*input[/\\]','',text)
    if action in ('decimal5','decimal7','decimal9','decimal12'):
        limit=int(action.removeprefix('decimal'))
        return re.sub(r'(\d\.\d{'+str(limit)+r'})\d*',r'\1',text)
    if action=='coefficients':return re.sub('[# ]','',text)
    if action=='input_paths':
        return re.sub(r'(?m)(?:[A-Za-z]:)?/[^\r\n]*/input/','input/',text.replace('\\','/'))
    if action=='statistics':
        return re.sub(r'(\d*\.\d{11})\d*',r'\1',re.sub(r'(?m)^.*[/\\][^,]*isisTruth\.cub','PATH',text))
    if action=='point_table':
        text=re.sub(r'(?m),[^,\n]*\.cub,',',file.cub,',text,count=0)
        text=re.sub(r'(\d+\.\d)\d+',r'\1',text)
        today=datetime.date.today().isoformat()
        return re.sub(today+r'T[0-2]\d:[0-5]\d:[0-5]\d','date',text)
    if action=='pds4':
        text=re.sub(r'(Product_Observational|FSW_HEADER|PEHK_HEADER|modification_date)[^\n]*>',r'\1>',text)
        text=re.sub(r'(<description>Created PDS4 output product from ISIS cube|ISIS version)[^\n]*<',r'\1.<',text)
        return text
    raise ValueError('Unknown text conversion '+action)

def materialize(case,spec,work,temp,env,console,log):
    action=spec['action']
    prefix=temp.relative_to(work).as_posix()+'/'
    name=spec.get('path')
    if name:
        if name not in case['reference']['files']:raise ValueError('Unlisted output '+name)
        path=below(work,name)
        if not path.is_file()or path.is_symlink():raise ValueError('Missing output '+name)
    if action in TOOLS:
        args=['from='+name,'to='+prefix+'label.txt']
        if action=='tabledump':
            if spec['name']not in TABLES:raise ValueError('Unlisted table')
            args+=['name='+spec['name']]
        if action=='campt':
            for key in ('line','sample'):
                if not math.isfinite(float(spec[key])):raise ValueError('Invalid coordinate')
                args.append(key+'='+spec[key])
        call(action,args,work,env,log)
        data=(temp/'label.txt').read_bytes()
        if 'head'in spec:
            if not 1<=spec['head']<=256:raise ValueError('Invalid line limit')
            data=b''.join(data.splitlines(keepends=True)[:spec['head']])
        return data
    if action in ('stdout','camtest','errors'):
        text=console[spec['step']]
        if action=='camtest':
            match=re.search(r'(?ims)^[ \t]*Group\s*=\s*CamTestResults\s+.*?^[ \t]*End_Group[ \t]*(?:\n|$)',text)
            if not match:raise ValueError('Missing CamTestResults')
            text=match[0]
        if action=='errors':
            text='\n'.join(line for line in text.splitlines()if not any(
                k in line for k in ('Processed','Reading Control Points','Adding Control Points to Network')))+'\n'
        if case['app'] in ('stats','ringsmappt'):
            text='\n'.join(line for line in text.splitlines() if 'Processed' not in line and 'stats:' not in line)+'\n'
        return text.encode('utf8')
    if action=='merge':
        if case['id']!='T-cnetsplit-splitAndMerge':raise ValueError('Unexpected merge')
        call('cnetmerge',['inputtype=cnets','base=output/outsplit01.net','cnet2=output/outsplit02.net',
                          'networkid=autoseed','description=cnetsplit','onet='+prefix+'combined.net'],work,env,log)
        return (temp/'combined.net').read_bytes()
    if action=='reimport':
        if case['id']!='T-lopdsgen-reexport':raise ValueError('Unexpected reimport')
        call('lo2isis',['from='+name,'to='+prefix+'copy.cub'],work,env,log)
        call('cubediff',['from=input/3133_h1.cub','from2='+prefix+'copy.cub','to='+prefix+'diff.txt'],work,env,log)
        return (temp/'diff.txt').read_bytes()
    if action=='fits_header':
        with path.open('rb')as f:data=f.read(2880)
        if len(data)!=2880:raise ValueError('Truncated FITS header')
        return data
    if path.stat().st_size>32*2**20:raise ValueError('Oversize text product')
    if action in ('output','rename'):return path.read_bytes()
    return convert(path.read_text(encoding='utf8',errors='strict'),action).encode('utf8')

def recipe_filter(data,kind):
    """Translate the remaining Makefile filters, without invoking a shell.

    These filters apply only to the supplementary textdiff input. Preserve
    the digest before filtering as well as the result used by textdiff.
    """
    text=data.decode('utf8').replace('\r\n','\n')
    if kind=='network_histogram':
        text=re.sub(r'/[^,\n]*/([^,/\n]*\.net)',r'\1',text.replace('\\','/'))
        text=re.sub(r'(\d+\.\d{5})\d+',r'\1',text)
        today=datetime.date.today().isoformat()
        text=re.sub(today+r'T[0-2]\d:[0-5]\d:[0-5]\d','date',text)
    elif kind=='shadowtau_field':
        # Exactly the one legacy field and one digit specified by this test.
        text=re.sub(r'(816A02,.*35312)\d',r'\1',text)
    elif kind=='completion':
        text=re.sub(r'(?<=F:)(?:[A-Za-z]:)?/.*/','',text.replace('\\','/')).strip()+'\n'
    elif kind=='residual_paths':
        text=re.sub(r'(?m)(^|,|: )(?:[A-Za-z]:)?[^,:\n]+/([^,/:\n]*\.(?:net|cub))',r'\1\2',text.replace('\\','/'))
    elif kind=='decimal10':
        text=re.sub(r'(\d+\.\d{10})\d+',r'\1',text)
    else:raise ValueError('Unexpected test filter')
    return text.encode('utf8')

def native_text(job):
    text=job['text']
    code=job['exit']
    common=dict(exit=code)
    if code in (0,1):
        m=re.search(r'(?m)^Max observed absolute error: (\S+)\s*$',text)
        if m and math.isfinite(float(m[1])):
            return dict(common,status='WITHIN' if code==0 else 'DIFFERENT',maximum=float(m[1]))
        if code==1:
            if 'ERROR: Files have different number of lines.'in text:return dict(common,status='LINES')
            if 'ERROR: Lines have different number of words.'in text:return dict(common,status='WORDS')
            if 'ValueError: could not convert string to float:'in text:return dict(common,status='VALUE_TYPE')
    return dict(common,status='ERROR')

def compare_text(kit,temp,observed,source,control,env,log):
    (temp/'original.txt').write_bytes(source)
    (temp/'actual.txt').write_bytes(observed)
    tool=kit/'tests/upstream_textdiff.py'
    # Invoke the original comparison in its own interpreter, so sys.argv and
    # global state are never shared with simultaneous tests.
    cmd=[sys.executable,'-I','-B','-X','utf8',str(tool),'original.txt','actual.txt','-abs_err',control]
    job=run_process(cmd,temp,env,180)
    result=native_text(job)
    if log and result['status']!='WITHIN':
        with log.open('a',encoding='utf8')as f:
            f.write('Original textdiff exit '+str(job['exit'])+'\n'+job['text'][:1200]+'\n')
    return result

def one(kit,case,spec,work,env,console,log,archive):
    action=spec['action']
    if action=='hash':
        path=below(work,spec['path'])
        if spec['path']not in case['reference']['files']or path.is_symlink():raise ValueError('Unknown output')
        code=filehash(path)
        return dict(sha256=code,bytes=path.stat().st_size,status='IDENTICAL'if code==spec['sha256']else'DIFFERENT')
    original=payload(archive,spec['sha256'])
    if log:
        with log.open('a',encoding='utf8')as f:f.write('\nAdditional comparison '+spec['source']+'\n')
    with tempfile.TemporaryDirectory(dir=work,prefix='label-',ignore_cleanup_errors=True)as tmp:
        temp=Path(tmp)
        actual=materialize(case,spec,work,temp,env,console,log)
        unfiltered={}
        if 'filter'in spec:
            unfiltered=dict(unfiltered_sha256=digest(actual),unfiltered_bytes=len(actual))
            actual=recipe_filter(actual,spec['filter'])
        data=dict(sha256=digest(actual),bytes=len(actual),**unfiltered)
        if action=='merge':
            compared=compare_public(work,(temp/'combined.net').relative_to(work).as_posix(),env,log,original)
            return dict(data,**compared)
        compared=compare_text(kit,temp,actual,original,spec['tolerance']['value'],env,log)
        data.update(normalized=digest(actual.replace(b'\r\n',b'\n')),
                    same_text=actual.replace(b'\r\n',b'\n')==original.replace(b'\r\n',b'\n'))
        return dict(data,**compared)

def collect(kit,case,specs,work,env,log,bundle):
    measured={}
    console={spec['step']:extract_log(case,spec['step'],log)for spec in specs.values() if 'step'in spec}
    for key,spec in specs.items():
        try:measured[key]=one(kit,case,spec,work,env,console,log,bundle)
        except Exception as exc:
            import traceback
            if log:
                with log.open('a',encoding='utf8')as f:f.write('\n'+traceback.format_exc()+'\n')
            measured[key]=dict(status='ERROR',reason=(type(exc).__name__+' '+str(exc).splitlines()[0])[:200])
    return measured
