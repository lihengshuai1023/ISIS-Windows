"""Generate versioned Linux references for the supplemental import and equalization exercises."""
import hashlib,json,os,sys,tempfile,zipfile
from pathlib import Path
from layout import a,build,linux,w
sys.path.insert(0,str(a/'tests'))
from inventory import signature
from image_exercises import INPUTS,check_reference,run,sha

def profile(kit):
    return {p.name:sha(p)for p in [Path(__file__),a/'tests/image_exercises.py',linux/'bin/std2isis',
            linux/'bin/equalizer',linux/'lib/libisis.so',kit/'validation/cpp-data.zip']}

def attach(kit):
    record=json.loads((build/'image-exercises.json').read_bytes())
    if record['files']!=profile(kit) or record['signature']!=signature(record['results']):
        raise ValueError('Recompute the Linux image checks')
    sources={}
    for key in ('jpeg','equalizer'):
        ref=record['results'][key]
        check_reference(key,ref)
        sources.update(ref['inputs'])
    with zipfile.ZipFile(kit/'validation/cpp-data.zip')as z:
        if sources!={key:hashlib.sha256(z.read(key)).hexdigest()for key in INPUTS}:
            raise ValueError('Image fixtures differ from the original C++ data')
    return record

def main(kit):
    entries={}
    with tempfile.TemporaryDirectory(prefix='images-',dir=w/'scratch')as area:
        env=dict(os.environ,ISISROOT=str(linux),ISISDATA=str(kit/'data'))
        for name in ('jpeg','equalizer'):
            entries[name]=run(kit,Path(area)/name,name,env)
            check_reference(name,entries[name])
    record=dict(files=profile(kit),results=entries,signature=signature(entries))
    (build/'image-exercises.json').write_bytes((json.dumps(record,indent=1,allow_nan=False)+'\n').encode())
    if attach(kit)!=record:raise ValueError('Bad image reference')
    print('Linux image checks',record['signature'])
if __name__=='__main__':main(Path(sys.argv[1]).resolve())
