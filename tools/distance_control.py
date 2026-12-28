"""Check the complete directed-pair reports from cnetstats on the Clementine network."""
import sys,os,hashlib,shutil,json,tempfile,time,subprocess,csv,argparse,math
from pathlib import Path
WIN=os.name=='nt'
trials=[('meters',50000),('meters',10000),('pixels',350)]

def read(path):return json.loads(path.read_bytes())
def digest(file):
    with file.open('rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()

def probe(kit,val,dest):
    sys.path.insert(0,str(kit/'tests'))
    from run_suite import environment
    media=read(val/'class-index.json')['cases']['ControlNetFilter']['media']
    with tempfile.TemporaryDirectory(prefix='distance-',ignore_cleanup_errors=True) as name:
        work=Path(name)
        if WIN:
            env=environment(work,True)
        else:
            env=dict(os.environ,HOME=work.as_posix(),ISISDATA=(kit/'data').as_posix(),
                     TEMPORARY=work.as_posix(),SPICEQL_CACHE_DIR=(work/'cache').as_posix())
        env['ISISTESTDATA']=work.as_posix()
        for k,rec in media.items():
            destfile=work/k
            destfile.parent.mkdir(exist_ok=True,parents=True)
            source=val.parent/rec['path'] if rec['path'].startswith('validation/') else kit/rec['path']
            shutil.copyfile(source,destfile)
            if digest(destfile)!=rec['sha256']:raise ValueError('Input changed '+k)
        box=work/'isis/src/base/unitTestData/cnet'
        cmd=Path(env['ISISROOT'])/'bin'/('cnetstats.exe' if WIN else 'cnetstats')
        lib=Path(env['ISISROOT'])/('bin/isis.dll' if WIN else 'lib/libisis.so')
        evidence=dict(exe=digest(cmd),library=digest(lib),inputs={k:v['sha256']for k,v in media.items()},tests={})
        for units,maximum in trials:
            key=units+str(maximum)
            (box/'test.def').write_text('Object = Filters\n  Group = Point_Distance\n    MaxDistance = '+str(maximum)+
               '\n    Units = '+units+'\n  End_Group\nEnd_Object\nEnd\n',encoding='ascii',newline='\n')
            target=box/(key+'.csv')
            started=time.monotonic()
            subprocess.run([cmd,'fromlist=serialNum.lis','cnet=cnetbin2.net','filter=yes','deffile=test.def',
                            'flatfile='+target.name],cwd=box,env=env,check=True,timeout=1500)
            seconds=round(time.monotonic()-started,3)
            records=[]
            pairs=0
            with target.open(encoding='utf-8-sig',newline='') as f:
                for line in csv.reader(f):
                    row=[item.strip()for item in line if item.strip()]
                    if not row:continue
                    if not records:
                        if 'Point#Distance' not in row[-1]:raise ValueError('Unexpected headers '+str(row))
                    else:
                        for text in row[7:]:
                            name,value=text.rsplit('#',1)
                            if not name or name==row[0] or not 0<=float(value)<=maximum:raise ValueError(text)
                            pairs+=1
                    records.append(row)
            if not pairs:raise ValueError('No directed pairs')
            print(key,len(records)-1,pairs,'pairs',seconds,'seconds',flush=True)
            evidence['tests'][key]=dict(seconds=seconds,records=records,pairs=pairs)
        dest.write_text(json.dumps(evidence,indent=1,allow_nan=False)+'\n',encoding='utf8')

def compare(linux,windows):
    if (linux['pairs']!=windows['pairs'] or len(linux['records'])!=len(windows['records']) or
            not linux['records'] or not linux['pairs'] or linux['records'][0]!=windows['records'][0]):
        raise ValueError('Control point report shape changed')
    changed=checked=0
    worst=0
    seen=set()
    for left,right in zip(linux['records'][1:],windows['records'][1:]):
        if len(left)!=len(right) or len(left)<8 or left[:7]!=right[:7] or left[0] in seen:
            raise ValueError('Point details changed or repeated')
        seen.add(left[0])
        with_point=set()
        for u,v in zip(left[7:],right[7:]):
            orig,x=u.rsplit('#',1)
            new,y=v.rsplit('#',1)
            if not orig or orig!=new or orig==left[0] or orig in with_point:
                raise ValueError('Changed or repeated pair identifier')
            with_point.add(orig)
            xval,yval=float(x),float(y)
            if not all(math.isfinite(n) and n>=0 for n in (xval,yval)):raise ValueError('Invalid distance')
            checked+=1
            if u!=v:changed+=1
            worst=max(worst,abs(xval-yval))
    if checked!=linux['pairs']:raise ValueError('Missing distance measurements')
    return dict(points=len(seen),pairs=checked,different_fields=changed,max_abs=worst)

def audit(kit,folder,prior_kit=None):
    base=read(folder/'distance-linux.json')
    pe=read(folder/'distance-windows.json')
    controls=read(kit/'validation/linux-replay.json')['inputs']['programs']
    media=read(kit/'validation/class-index.json')['cases']['ControlNetFilter']['media']
    if (base['library']!=controls['libisis.so'] or base['exe']!=controls['cnetstats'] or
        pe['library']!=digest(kit/'bin/isis.dll') or pe['exe']!=digest(kit/'bin/cnetstats.exe') or
        pe['inputs']!=base['inputs'] or pe['inputs']!={k:v['sha256'] for k,v in media.items()}):
        raise ValueError('Control point source mismatch')
    summaries={}
    for units,maximum in trials:
        key=units+str(maximum)
        linux=base['tests'][key]
        windows=pe['tests'][key]
        summaries[key]=compare(linux,windows)
    evidence=dict(scope='Linux and Wine cnetstats. Compare point identifiers, data and all distances in order, disregarding empty CSV fields and whitespace at field boundaries. Times include startup and may vary with host load.',summary=summaries,linux=base,wine=pe)
    if prior_kit is not None:
        previous=read(folder/'distance-prior.json')
        if (previous['inputs']!=base['inputs'] or previous['library']!=digest(prior_kit/'bin/isis.dll')
            or previous['exe']!=digest(prior_kit/'bin/cnetstats.exe') or previous['exe']!=pe['exe']
            or previous['library']==pe['library']):
            raise ValueError('Previous comparison needs the same inputs and executable, with its previous library')
        delta={key:compare(previous['tests'][key],pe['tests'][key]) for key in summaries}
        evidence.update(previous_wine=previous,before_after=delta)
    return evidence
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('kit',type=Path)
    p.add_argument('dest',type=Path)
    p.add_argument('--validation',type=Path)
    args=p.parse_args()
    probe(args.kit.resolve(),(args.validation or args.kit/'validation').resolve(),args.dest.resolve())
