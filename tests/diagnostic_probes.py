"""Capture extra observations from the installed native library, without changing upstream results."""
import gzip,math
import shutil
from driver import process,run_process
from package_identity import filehash
from precision_review import CAMERAS

CAMSTATS='CPP-FunctionalTestsCamstats'
SHADOW='CPP-FunctionalTestsShadow'
DRIVER='OBJ-DatabaseFactory'

def capture(kit,folder,env,plan,row):
    key=row['id']
    if row.get('status') not in ('PASS','REVIEW'):return
    if key=='R-hijitter-default' and 'pitch' in plan['diagnosis']:
        import jitter_pitch
        jitter_pitch.capture(kit,folder,env,plan,row)
        return
    if key not in (CAMSTATS,SHADOW,DRIVER) and key not in CAMERAS:return
    result=row['observations']={}
    control=plan['diagnosis']
    program=kit/'tests/diagnostic-probe.exe'
    if filehash(program)!=control['native']:raise ValueError('Changed scientific probe')

    def run(path,task):
        output=path/'check.out'
        if output.exists():raise ValueError('Stale probe output')
        reply=run_process([str(program),task],path,env,180)
        if reply['exit'] or not output.is_file():
            raise ValueError('Probe '+task+' failed '+str(reply['exit'])+' '+reply['text'][-180:])
        if not 0<output.stat().st_size<1024*1024:raise ValueError('Invalid measurement file size')
        return output.read_text(encoding='ascii').splitlines()

    if key in CAMERAS:
        for name in CAMERAS[key]:
            # precision_review previously verified and unpacked this camera.
            path=folder/('inverse-'+name)
            if filehash(path/'frame.cub')!=plan['precision']['cameras'][name]['sha256']:
                raise ValueError('Changed camera input')
            result[name]=run(path,'directions')
    elif key==DRIVER:
        result['database']=run(folder,'database')
    elif key==SHADOW:
        # Same DemCube profile, time and SPK. This also measures every output
        # pixel against the separately built Linux application with no cache.
        case=next(c for c in plan['cases'] if c['id']=='S-terrain-shadow')
        result['shadow']=process(case,folder/'time-case',env,case['reference'])
    elif key==CAMSTATS:
        for task in ('terrain','radii'):
            path=folder/('check-'+task)
            path.mkdir()
            shutil.copyfile(kit/control['scene'],path/'frame.cub')
            if filehash(path/'frame.cub')!=control['scene_sha256']:raise ValueError('Frame changed')
            rows=run(path,task)
            if task=='terrain':
                result[task]=rows
                continue
            values=[]
            for i,line in enumerate(rows):
                x,y,v=line.split()
                if (int(x),int(y))!=(1+i%100,1+i//100) or not math.isfinite(float(v)):
                    raise ValueError('Unexpected radius sample')
                values.append(float(v))
            if len(values)!=10000:raise ValueError('Incomplete radius samples')
            result[task]=values
        if 'limb' in control:
            ref=control['limb']
            path=folder/'check-limb'
            path.mkdir()
            packed=kit/'tests/mercury.cub.gz'
            if filehash(packed)!=ref['compressed']:raise ValueError('Changed Mercury input')
            with gzip.open(packed,'rb') as stream:
                data=stream.read(1114353)
            if len(data)!=1114352:raise ValueError('Incomplete Mercury cube')
            (path/'frame.cub').write_bytes(data)
            if filehash(path/'frame.cub')!=ref['sha256']:raise ValueError('Changed Mercury camera')
            (path/'measure.txt').write_text(''.join(f"{r[0]:.17g} {r[1]:.17g}\n" for r in ref['rays']),
                                          encoding='ascii')
            result['limb']=run(path,'limb')
