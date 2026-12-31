"""Build a supplemental reference solely from two independent Linux ISIS runs.

The rate run uses stock Linux APPJIT with an externally computed coefficient.
Keep both profiles, image summaries, raw raster streams and post-fit checks.
"""
from pathlib import Path
import json,shutil,sys,hashlib,math,struct,re,tempfile
from layout import a,linux
sys.path.insert(0,str(a/'tests'))
from package_identity import filehash
from inventory import readplan
from hirise_trace import flat,files,orientation,one
from jitter_pitch import KEY,overlap
from pixels import freeze,scan
from text_capture import environment

def load(path):
    return json.loads(path.read_bytes())

def stamp(binary):
    """Read exact ET values. The CSV display rounds them to five decimal places."""
    with binary.open('rb')as f:
        label=f.read(65536)
        section=next(x for x in re.findall(rb'(?ms)^Object = Table\s+(.+?)^End_Object',label)
                     if re.search(rb'Name\s*=\s*InstrumentPointing\b',x))
        names=re.findall(rb'(?m)^\s*Name\s*=\s*(\w+)',section)
        if (names!=[b'InstrumentPointing',b'J2000Q0',b'J2000Q1',b'J2000Q2',b'J2000Q3',b'ET']
                or b'Lsb' not in section):raise ValueError('Unknown pointing format')
        first=int(re.search(rb'StartByte\s*=\s*(\d+)',section)[1])
        size=int(re.search(rb'Bytes\s*=\s*(\d+)',section)[1])
        f.seek(first-1)
        epochs=[r[-1]for r in struct.iter_unpack('<5d',f.read(size))]
    if len(epochs)!=1701 or not all(t<u for t,u in zip(epochs,epochs[1:])):
        raise ValueError('Non-monotonic time')
    return epochs

def model(fixed):
    epochs=stamp(next(fixed.glob('*RED5*copy*.cub')))
    first,last=epochs[0],epochs[-1]
    seconds=(first+last)*.5-first
    priors=[flat(fixed/j)for j in files]
    line_rate=priors[0]['seconds_per_line']
    if not math.isclose(seconds,(len(epochs)-1)*line_rate/2,abs_tol=1e-8):
        raise ValueError('Unverified line rate')
    args=orientation(priors,fixed/'run/print.prt')
    rate=args['appjit_pitch_and_yaw'][0]
    return dict(master_epochs=len(epochs),first=first,last=last,normalization_seconds=seconds,
                derived_nominal=(len(epochs)-1)*line_rate/2,coefficient_rad=seconds*rate,**args)

def prepare(kit,fixed,physical,dest):
    plan,_=readplan(kit)
    if dest.exists():raise FileExistsError(dest)
    dest.mkdir(parents=True)
    original=plan['precision']
    if filehash(fixed/'record.json')!=original['independent']['linux']['fixed']['record']:
        raise ValueError('Wrong legacy control')
    math_input=model(fixed)
    if (float((physical/'run/rate-used.txt').read_text().split('=')[1])!=math_input['coefficient_rad'] or
        [flat(physical/n)['rows']for n in files]!=[flat(fixed/n)['rows']for n in files]):
        raise ValueError('Inputs or registration changed')
    log=(physical/'run/print.prt').read_text()
    for keyword,value in [('PITCHRATE',math_input['coefficient_rad']),('YAW',math_input['appjit_pitch_and_yaw'][1])]:
        printed=float(one(log,r'^[ \t]*'+keyword+r'[ \t]*=[ \t]*([-+\deE.]+)'))
        if abs(printed-value)>abs(value)*2.e-13:raise ValueError('Unexpected '+keyword)
    record=load(physical/'record.json')
    if record['id']!=KEY or not all(s['exit']==0 for s in record['steps']):
        raise ValueError('Invalid Linux reference')
    control=dict(model=math_input,default='legacy',opt_in='rate',reference=record['observed'],
                 record=filehash(physical/'record.json'),images_from='Linux ISIS 10.0.0',
                 pixels={},streams={})
    for n,item in record['pixels'].items():
        r=freeze(physical/'run'/n,dest/'pitch')
        if any(item[k]!=v for k,v in r.items()):raise ValueError('Incorrect source raster')
        name=r['sha256'][:2]+'/'+r['sha256']+'.gz'
        control['streams'][name]=filehash(dest/'pitch'/name)
        control['pixels'][n]=r
    if len(control['pixels'])!=4:raise ValueError('Missing image')
    for mode,parent in [('legacy',fixed),('rate',physical)]:
        with tempfile.TemporaryDirectory(dir=dest)as td:
            wd=Path(td)
            for sub in ('cache','home/.Isis','tmp','input','output'):(wd/sub).mkdir(parents=True)
            shutil.copyfile(kit/'etc/SpiceQL/spiceqldb.hdf',wd/'cache/spiceqldb.hdf')
            definition='input/hijitreg.p0745.s1570.def'
            shutil.copyfile(parent/'run'/definition,wd/definition)
            for name in original['strips']:
                img=parent/'run'/name
                if mode=='legacy' and scan(img)['sha256']!=original['stable'][KEY][name]['sha256']:
                    raise ValueError('Wrong input to the registration control')
                shutil.copyfile(img,wd/name)
            env=environment()
            env.update(HOME=str(wd/'home'),TEMPORARY=str(wd/'tmp'),TMPDIR=str(wd/'tmp'),
                       SPICEQL_CACHE_DIR=str(wd/'cache'))
            control[mode]=overlap(wd,plan,linux/'bin/hijitreg',env)
            for p in wd.glob('post-*.flat'):shutil.copyfile(p,dest/(mode+'-'+p.name))
            print(mode,[r['registered'] for r in control[mode]['pairs']],
                  [r['offset']for r in control[mode]['pairs']],flush=True)
    if (any(x['registered']for x in control['legacy']['pairs'])
        or not all(x['registered'] and max(map(abs,x['offset']))<1 for x in control['rate']['pairs'])):
        raise ValueError('Improved registration not reproduced')
    (dest/'pitch.json').write_text(json.dumps(control,indent=1,allow_nan=False)+'\n')
    return control

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('kit','fixed','physical','dest'):p.add_argument(name,type=Path)
    args=p.parse_args()
    prepare(args.kit,args.fixed,args.physical,args.dest)
