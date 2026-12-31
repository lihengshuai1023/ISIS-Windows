"""Assemble supplemental v6 controls exclusively from Linux measurements and input geometry.

Run relief_control.py with the GDAL-enabled reference interpreter before this step.
The high precision ellipsoid calculation uses mpmath on the Linux build host.
The journal and Windows runner need only Python's standard library for the comparisons.
"""
from pathlib import Path
import gzip,hashlib,json,math,statistics,struct,sys
import mpmath as mp
from layout import a,build
sys.path.insert(0,str(a/'tests'))
from package_identity import filehash
from diagnosis import BASEMAP,CASSIS,JITTER,terrain

def read(name):return json.loads(name.read_bytes())

def pitch_inputs(plan,pitch,blobs):
    """Check the time basis and uncompress every Linux control before deployment."""
    ctrl=plan['precision']
    source=ctrl['independent']['linux']['fixed']
    model=pitch['model']
    rate=model['appjit_pitch_and_yaw'][0]
    factor=(model['first']+model['last'])*.5-model['first']
    if (pitch['default']!='legacy' or pitch['opt_in']!='rate' or model['master_epochs']!=1701 or
        not 0<factor==model['normalization_seconds'] or
        abs(factor-model['derived_nominal'])>1.e-8 or model['coefficient_rad']!=rate*factor or
        any(model[k]!=v for k,v in source['appjit'].items()) or
        pitch['reference']['files']['output/cktable.csv']['rows']!=1702 or
        [v['registered'] for v in pitch['legacy']['pairs']]!=[0,0] or
        len(pitch['rate']['pairs'])!=2 or
        not all(v['registered']>0 and max(map(abs,v['offset']))<1 for v in pitch['rate']['pairs'])):
        raise ValueError('Incorrect pitch-rate control')
    strips=ctrl['strips']
    if set(pitch['pixels'])!=set(strips)|{'output/red5.cub'}:
        raise ValueError('Incomplete pitch-rate images')
    wanted={}
    for name,record in pitch['pixels'].items():
        tag=record['sha256']
        rel=tag[:2]+'/'+tag+'.gz'
        wanted[rel]=filehash(blobs/rel)
        count=34000000 if name in strips else 3481600
        if record['samples']!=count or record['types']!=['<i2']:
            raise ValueError('Wrong HiRISE data type or dimensions')
        with gzip.open(blobs/rel,'rb') as f:
            digest=hashlib.sha256()
            size=0
            while block:=f.read(1048576):
                size+=len(block)
                digest.update(block)
        if digest.hexdigest()!=tag or size!=2*count:
            raise ValueError('Incorrect pitch-rate raster')
    if (wanted!=pitch['streams'] or len(wanted)!=4 or
        {x.relative_to(blobs).as_posix() for x in blobs.rglob('*') if x.is_file()}!=set(wanted)):
        raise ValueError('Unexpected pitch-rate streams')
    return dict(epochs=model['master_epochs'],streams=len(wanted),seconds=factor,
                default=pitch['default'],opt_in=pitch['opt_in'],registered=[v['registered'] for v in pitch['rate']['pairs']])

def ellipsoid(fields):
    """Closest positive root for an external observer. Preserve each input's binary64 value."""
    with mp.workdps(90):
        axes,origin,ray,point=([mp.mpf(v) for v in fields[i:i+3]] for i in (2,5,8,11))
        aa=sum((u/r)**2 for u,r in zip(ray,axes))
        bb=sum(u*v/r**2 for u,v,r in zip(ray,origin,axes))
        cc=sum((u/r)**2 for u,r in zip(origin,axes))-1
        if not bb<0 or not cc>0 or not bb*bb>aa*cc:raise ValueError('Missing forward intersection')
        t=cc/(-bb+mp.sqrt(bb*bb-aa*cc))
        q=[u+t*v for u,v in zip(origin,ray)]
        if abs(sum((u/r)**2 for u,r in zip(q,axes))-1)>mp.mpf('1e-75'):raise ValueError('Invalid surface')
        lat=mp.degrees(mp.atan2(q[2],mp.sqrt(q[0]**2+q[1]**2)))
        lon=mp.degrees(mp.atan2(q[1],q[0]))%360
        return dict(measured=fields,angles=[float(lat),float(lon)],
                    error_deg=[float(fields[-2]-lat),float(fields[-1]-lon)],
                    error_m=float(1000*mp.sqrt(sum((u-v)**2 for u,v in zip(point,q)))))

def camera_data(folder,plan):
    # The three old assertions are recorded for cross-checking the failure message.
    anchors={('Nac',1,1000):-11.765071602269636,('Wac',3580,1024):-48.907947401273326,
             ('Vir',128,29):10.0318264323263371}
    data={}
    for name,ref in plan['precision']['optics']['cameras'].items():
        lines=(folder/name/'linux.out').read_text().splitlines()
        if filehash(folder/name/'frame.cub')!=ref['sha256']:raise ValueError('Camera input changed')
        results=[]
        for line,expect in zip(lines,ref['rows'],strict=True):
            words=line.split()
            values=list(map(float,words[1:]))
            if words[0]!='Ellipsoid' or len(values)!=16 or not all(map(math.isfinite,values)) or (
                    values[:2]+values[-2:]!=expect[:4]):raise ValueError('Different Linux camera measurement')
            record=ellipsoid(values)
            record['old']=anchors.get((name,*values[:2]))
            if record['error_m']>1.e-6:raise ValueError('Reference departs from ellipsoid by over a micrometre')
            results.append(record)
        data[name]=results
    if sum(map(len,data.values()))!=13:raise ValueError('Incomplete camera data')
    return data

def prepare(kit,lab,plan):
    from hirise_trace import flat,files
    ctrl=plan['precision']
    scene='samples/upstream/camstats/camstats-default.cub'
    probe=lab/'probes/diagnostic-probe.exe'
    data=dict(version=1,native=filehash(probe),source=filehash(a/'src/diagnostic_probe.cpp'),
              linux=filehash(probe.with_suffix('')),scene=scene,scene_sha256=filehash(kit/scene),
              axes=camera_data(lab/'cc',plan),relief=read(lab/'relief.json'))
    data['limb']=read(lab/'mercury/control.json')
    if (filehash(lab/'mercury/mercury.cub.gz')!=data['limb']['compressed'] or
        filehash(kit/'data/base/dems/MSGR_DEM_USG_EQ_I_V02_prep.cub')!=data['limb']['dem_sha256']):
        raise ValueError('Changed Mercury inputs')
    data['radii']={}
    for key in BASEMAP:
        raw=read(lab/'radii'/(key+'-rays.json'))
        prior=ctrl['corrected_radii']['cases'][key]
        if (raw['id']!=key or raw['pixels']!=prior['pixels'] or len(raw['measurements'])!=3 or
            any(abs(r['exact']-x)>1e-9 for r,x in zip(raw['measurements'],prior['values'],strict=True))):
            raise ValueError('Linux THEMIS replay changed')
        data['radii'][key]=raw['measurements']
    tx=lab/'cc/radii'
    if filehash(tx/'frame.cub')!=data['scene_sha256']:raise ValueError('Wrong radius fixture')
    values=[]
    digest=hashlib.sha256()
    for i,s in enumerate((tx/'linux.out').read_text().splitlines()):
        x,y,r=s.split()
        if (int(x),int(y))!=(1+i%100,1+i//100):raise ValueError('Bad sampling grid')
        values.append(float(r))
        digest.update(struct.pack('<iid',int(x),int(y),float(r)))
    radius=ctrl['corrected_radii']['stream']
    if (len(values)!=10000 or digest.hexdigest()!=radius['sha256'] or
        statistics.stdev(values)!=radius['exact']):raise ValueError('Incorrect Linux radius reference')
    data['sample_m']=values
    terrain(data['relief'],(lab/'cc/terrain/reference.out').read_text().splitlines())
    ref=read(lab/'matrix'/(CASSIS+'-g.json'))
    if ref['pixels']!={n:e['versus_original'] for n,e in ctrl['cassis'].items()}:
        raise ValueError('Grid control changed')
    data['cassis']=ref['observed']
    full=build/'prec123/fixed'
    if filehash(full/'record.json')!=ctrl['independent']['linux']['fixed']['record']:
        raise ValueError('Unverified Linux HiRISE trial')
    data['full']=read(full/'record.json')['observed']
    data['registration']=[flat(full/n)['rows'] for n in files]
    if sum(map(len,data['registration']))!=35:raise ValueError('Incomplete Linux registration')
    stats=read(lab/'stat6/stats.json')
    crop=next(c for c in plan['cases'] if c['id']==JITTER[2])
    for name in ctrl['strips']:
        for key,ref in zip(JITTER[:2],(data['full'],crop['reference']),strict=True):
            observed=stats[name][key]
            if (observed['stats']!=ref['files'][observed['stat']] or
                observed['reference']['sha256']!=ctrl['stable'][key][name]['sha256']):
                raise ValueError('Fresh crop or statistics differ')
    pitch=data['pitch']=read(lab/'rate-control/pitch.json')
    rate=lab/'hi/physical'
    if (filehash(rate/'record.json')!=pitch['record'] or
        read(rate/'record.json')['observed']!=pitch['reference'] or
        [flat(rate/n)['rows'] for n in files]!=data['registration'] or
        read(lab/'model-input.json')!=pitch['model']):
        raise ValueError('Wrong Linux APPJIT inputs, registration or outputs')
    info=read(rate/'summary.json')
    name=ctrl['strips'][0]
    pitch['public']=info['public'][name]
    if (info['record']!=pitch['record'] or pitch['public']['sha256']!=pitch['pixels'][name]['sha256']
        or pitch['public']['status']!='DIFFERENT'):
        raise ValueError('Missing comparison to archived RED4')
    pitch_inputs(plan,pitch,lab/'rate-control/pitch')
    return data


def audit_package(kit,previous=None):
    """Recheck controls from a trusted local distribution, without reading a returned run."""
    from inventory import inventory,readplan
    from package_identity import runtime_digest
    from diagnosis import review_ids,REGRESS
    from relief_control import reference
    plan,digest=readplan(kit)
    release=read(kit/'release.json')
    if (digest!=release['plan_sha256'] or runtime_digest(kit)!=release['runtime_sha256'] or
        release['id']!='isis-10.0.0-asp4-win64-'+release['runtime_sha256']):
        raise ValueError('Runtime or plan digest changed')
    data=plan['diagnosis']
    ctrl=plan['precision']
    ids=(kit/'tests/precision-ids.txt').read_text(encoding='ascii').splitlines()
    selected=review_ids(plan)
    if len(ids)!=len(selected)+len(REGRESS) or ids!=plan['review_ids'] or set(ids)!=set(selected+REGRESS):
        raise ValueError('Invalid selection')
    if 'science_checks' in data:
        from science_stage import controls
        if data['science_checks']!=controls(kit):raise ValueError('Extended test reference changed')
    if previous:
        old,old_digest=readplan(previous)
        if 'science_checks' in data and 'diagnosis' in old:
            old['diagnosis']['science_checks']=data['science_checks']
            old['review_ids']+=list(selected[-2:])
            prior_matches=old=={k:v for k,v in plan.items() if k!='terrain_controls'}
            if 'terrain_controls' in plan:
                terrain=plan['terrain_controls']
                if (terrain['pvl']!=filehash(kit/'bin/pvl-check.exe') or
                    set(terrain['sources'])!={'pvl_lifetime.py','pvl_windows.py','pvl_lifetime_test.cpp','terrain_checks.py'} or
                    any(filehash(a/'tools'/k)!=v for k,v in terrain['sources'].items())):
                    raise ValueError('Invalid terrain or memory test inputs')
        else:prior_matches={k:v for k,v in plan.items() if k!='diagnosis'}==old
        if (read(previous/'release.json')['plan_sha256']!=old_digest or
                not prior_matches):
            raise ValueError('Original workflow or reference changed')
    for path,key in [(kit/'tests/diagnostic-probe.exe','native'),
                     (a/'src/diagnostic_probe.cpp','source'),(kit/data['scene'],'scene_sha256')]:
        if filehash(path)!=data[key]:raise ValueError('Probe or camera input differs')
    samples=data['sample_m']
    rows=hashlib.sha256()
    for i,r in enumerate(samples):
        rows.update(struct.pack('<iid',1+i%100,1+i//100,r))
    radius=ctrl['corrected_radii']['stream']
    if (len(samples)!=10000 or rows.hexdigest()!=radius['sha256'] or
            statistics.stdev(samples)!=radius['exact']):
        raise ValueError('Radius control changed')
    for key in BASEMAP:
        values=ctrl['corrected_radii']['cases'][key]['values']
        if len(values)!=3 or any(abs(r['exact']-v)>1e-9 for r,v in zip(data['radii'][key],values,strict=True)):
            raise ValueError('THEMIS statistics changed')
    axes=data['axes']
    if set(axes)!=set(ctrl['optics']['cameras']):raise ValueError('Missing camera')
    for name,records in axes.items():
        optics=ctrl['optics']['cameras'][name]
        for record,known in zip(records,optics['rows'],strict=True):
            values=record['measured']
            if values[:2]+values[-2:]!=known[:4]:raise ValueError('Camera reference changed')
            current=ellipsoid(values)
            if current['error_m']>1.e-6 or any(record[k]!=v for k,v in current.items()):
                raise ValueError('Ellipsoid control changed')
    relief=reference(kit)
    if data['relief']!=relief:raise ValueError('MOLA first-intersection reference changed')
    from limb_control import audit as audit_limb
    return dict(plan=digest,inventory=len(inventory(plan)),previous_checked=bool(previous),
                mercury=audit_limb(kit,data['limb']),
                pitch=pitch_inputs(plan,data['pitch'],kit/'tests/pitch'),
                investigations=len(selected),regressions=len(REGRESS),radii=len(samples),
                camera_positions=sum(map(len,axes.values())),profile_posts=relief['posts'],
                rays=len(relief['traces']),hits=sum(y is not None for _,_,y in relief['traces']))


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description='Audit the local scientific controls before deployment')
    parser.add_argument('kit',type=Path)
    parser.add_argument('--previous',type=Path,help='Previous local kit for unchanged-plan verification')
    opts=parser.parse_args()
    print(json.dumps(audit_package(opts.kit,opts.previous),indent=1))
