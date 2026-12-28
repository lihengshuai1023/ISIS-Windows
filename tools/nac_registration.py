"""Independent full-frame vs crop and CSPICE checks for real LRO NAC products."""
from data import *
import shutil,re,math,hashlib
from ale_window import reference
from pathlib import Path
import struct
def header(path):
    with path.open('rb') as stream:return stream.read(65536).split(b'\0')[0].decode('latin1')
def number(s,name):
    return float(re.search(r'(?m)^\s*'+name+r'\s*=\s*([-+0-9.eE]+)',s)[1])
def tables(file):
    indices={}
    with file.open('rb') as stream:
        for body in re.findall(r'(?ms)^Object = Table\r?\n(.*?)^End_Object',header(file)):
            name=re.search(r'Name\s*=\s*(\w+)',body)[1]
            off,n=int(number(body,'StartByte'))-1,int(number(body,'Bytes'))
            stream.seek(off)
            data=stream.read(n)
            assert len(data)==n
            indices[name]=[int(number(body,'Records')),hashlib.sha256(data).hexdigest()]
    return indices
def point(text):
    return {k:number(text,k) for k in ('Sample','Line','PlanetocentricLatitude','PositiveEast360Longitude',
            'NorthAzimuth','EphemerisTime','LocalRadius') if re.search(r'(?m)^\s*'+k+r'\s*=',text)}
def probe(name):
    site=reference()
    path=build/'geometry'/name
    path.mkdir(exist_ok=True,parents=True)
    environment=env()
    for k in ('PYTHONPATH','PYTHONHOME'):environment.pop(k,None)
    for d in ('cache','home','tmp'):(path/d).mkdir(exist_ok=True)
    shutil.copyfile(out/'etc/SpiceQL/spiceqldb.hdf',path/'cache/spiceqldb.hdf')
    environment.update(HOME=str(path/'home'),SPICEQL_CACHE_DIR=str(path/'cache'),OMP_NUM_THREADS='1',TEMPORARY=str(path/'tmp'))
    def run(key,command,adjust=False):
        log=path/(key+'.log')
        record=path/(key+'.cmd')
        if not record.exists() or record.read_text()!=command:
            args=command.split()
            r=subprocess.run(args,cwd=path,env={**environment,**({'PYTHONPATH':str(site)} if adjust else {})},
                             stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=3800)
            log.write_bytes(r.stdout)
            if r.returncode!=0:raise RuntimeError((key,r.returncode,r.stdout[-550:]))
            update(record,command)
        print(name,key,'ok',flush=True)
        return log.read_text()
    original=demo/(name+'.IMG')
    crop=demo/(name+'.cub')
    if not (path/'crop.cub').exists():shutil.copyfile(crop,path/'crop.cub')
    label=header(crop)
    def coord(v,b):
        first=number(label,'AlphaStarting'+v)
        last=number(label,'AlphaEnding'+v)
        return first+(b-0.5)*(last-first)/number(label,'Beta'+v+'s')
    run('crop-init','spiceinit from=crop.cub shape=system',True)
    beta=point(run('crop-pt','campt from=crop.cub'))
    run('ingest','lronac2isis from='+str(original)+' to=raw.cub')
    run('parent-init','spiceinit from=raw.cub shape=system')
    x=coord('Sample',beta['Sample'])
    y=coord('Line',beta['Line'])
    alpha=point(run('parent-pt',f'campt from=raw.cub sample={x:.12f} line={y:.12f}'))
    full_tables=tables(path/'raw.cub')
    crop_tables=tables(path/'crop.cub')
    ht=header(path/'crop.cub')
    start=number(ht,'SpkTableStartTime')
    end=number(ht,'SpkTableEndTime')
    result={'parent':alpha,'crop':beta,'start':start,'end':end,'table_matches':{k:v==crop_tables[k] for k,v in full_tables.items()}}
    print(result,flush=True)
    update(path/'compare.json',json.dumps(result,indent=1))
    assert start<beta['EphemerisTime']<end
    assert len(full_tables)==4 and full_tables==crop_tables
    assert len(alpha)>=6
    assert all(math.isclose(alpha[k],beta[k],rel_tol=0,abs_tol=1e-6) for k in alpha if k not in ('Sample','Line','NorthAzimuth'))
    return result
if __name__=='__main__':
    for name in sys.argv[1:] or ('M181073012LE','M181058717LE'):probe(name)
