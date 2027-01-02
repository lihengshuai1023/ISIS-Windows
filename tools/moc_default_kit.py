"""Build round 11 MOC references from paired Linux projections and camera checks.

Leave historical tests and published USGS products untouched. The pre-edge
reference is the same DEM solver with the forward correction disabled.
"""
from copy import deepcopy
import json,math,shutil,subprocess,sys
from pathlib import Path
from layout import a,build
sys.path.insert(0,str(a/"tests"))
from inventory import readplan,signature
from package_identity import filehash
from science_review import require
from comparison import compare

COUNTS={'T-mocproc-case01':142,'T-mocproc-case02':212,
        'T-cam2map-mpp':3,'T-cam2map-rngmap':5}

def read(path):
    return json.loads(path.read_bytes())

def restoration(old,new,source,trace):
    from osgeo import gdal
    import numpy as np
    def load(p):
        ds=gdal.Open(str(p))
        require(ds.RasterCount==1 and ds.GetRasterBand(1).DataType==gdal.GDT_Float32,'Expected a float image')
        return ds.ReadAsArray(),ds.GetGeoTransform(),ds.GetProjection()
    raw,grid,crs=load(old)
    fixed,grid2,crs2=load(new)
    require(raw.shape==fixed.shape and grid==grid2 and crs==crs2,'Reference grid changed')
    changed=raw.view('<u4')!=fixed.view('<u4')
    require(np.all(raw.view('<u4')[changed]==0xff7ffffb) and np.all(abs(fixed[changed])<1e30),
            'Changed an existing value or wrote a special pixel')
    rows=[[int(x)+1,int(y)+1,float(fixed[y,x])] for y,x in zip(*np.where(changed))]
    # Independent camera reversal starts at the projected lat/lon. Reject
    # solutions outside the sensor and changes unsupported by the source DN.
    src=load(source)[0]
    positions=trace.read_text().splitlines()
    require(len(rows)==len(positions),'Incomplete independent camera trace')
    for (x,y,dn),line in zip(rows,positions):
        pt=list(map(float,line.split()))
        require(len(pt)==13 and pt[:2]==[x,y] and pt[4]==pt[7]==1 and
                math.hypot(*pt[-2:])<1.e-7,'Camera reversal failed')
        s,l=pt[9:11]
        require(min(s-.5,l-.5,src.shape[1]+.5-s,src.shape[0]+.5-l)>1.e-7 and
                float(src[int(l-.5),int(s-.5)])==dn,'Unverified source pixel')
    return rows

def camera_trace(kit,patch,work,i,source,after):
    """Reproduce the supplementary reverse-camera checks for mpp and rngmap."""
    from text_capture import environment
    folder=work/('check'+i)
    for name in ('home/.Isis','tmp','cache'):
        (folder/name).mkdir(parents=True,exist_ok=True)
    for path,n in ((source,'in.cub'),(after,'out.cub'),
                   (kit/'etc/SpiceQL/spiceqldb.hdf','cache/spiceqldb.hdf')):
        shutil.copyfile(path,folder/n)
    sample=read(patch/('done-'+i+'.json'))['different']['output/cam2mapTruth.cub']
    require(sample['total']==len(sample['examples']),'Missing MOC checks')
    (folder/'watch.xy').write_text(''.join(f'{x} {y}\n' for x,y,_,_ in sample['examples']))
    env=environment()
    env.update(ISISDATA=str(kit/'data'),SPICEROOT=str(kit/'data'),ALESPICEROOT=str(kit/'data'),
               SPICEQL_CACHE_DIR=str(folder/'cache'),HOME=str(folder/'home'),TMPDIR=str(folder/'tmp'),
               QT_QPA_PLATFORM='offscreen',LD_PRELOAD=str(build/'round7/c148.so'))
    subprocess.run([build/'round8/moc/nonlinear'],cwd=folder,env=env,check=True)
    return folder/'nonlinear.tsv'

def build_refs(kit,work):
    from osgeo import gdal
    import pixels
    from checks import inspect_file,radiometry
    gdal.UseExceptions()
    gdal.SetConfigOption('GDAL_PAM_ENABLED','NO')
    old,sha=readplan(kit)
    ten=build/'round10'
    patch=ten/'skycheck/patch'
    src=filehash(ten/'edgefinal/refine.inc')
    require(src==filehash(patch/'edgefinal.inc')==filehash(a/'src/ForwardEdge.inc'),'Different edge source')
    cases={c['id']:c for c in old['cases']}
    refs={}
    for key,count in COUNTS.items():
        c=cases[key]
        routed=key.startswith('T-mocproc-')
        if routed:
            base=old['terrain_controls']['workflows'][key]
            ref=deepcopy(base['observed'])
            stream=deepcopy(old['terrain_controls']['linux_pixels'][key])
            name='output/mocprocTruth3.cub'
            before=build/'round8/replay'/(key+'-default')/name
            d=ten/'edgefinal'/(key+'-linux')
            after=d/'out.cub'
            source=d/'in.cub'
            trace=ten/'others29'/key/'edgefinal-linux/nonlinear.tsv'
            require(pixels.scan(source)==stream['output/mocprocTruth2.cub'],'Calibration mismatch')
            require(pixels.scan(after)==read(kit/'validation/patch-edge/control.json')['tests'][key]['pixels'],
                    'Different reference from round 10')
        else:
            i='6' if key.endswith('-mpp') else '7'
            d=patch/('done'+i)
            name='output/cam2mapTruth.cub'
            before=patch/('tb'+i)/name
            after=d/name
            source=d/'input/ab102401.cub'
            trace=camera_trace(kit,patch,work,i,source,after)
            require(filehash(after)==filehash(trace.parent/'out.cub') and
                    filehash(source)==filehash(trace.parent/'in.cub'),'Camera trace inputs differ')
            row=read(d.with_suffix('.json'))
            require(row['id']==key and row['libraries']['edgefinal.so']==filehash(patch/'edgefinal.so')
                    and all(s['exit']==0 for s in row['steps']),'Inconsistent Linux replay')
            stream=deepcopy(c['pixels'])
            ref=deepcopy(c['reference'])
            for other,control in stream.items():
                if other!=name:require(pixels.freeze(d/other,work/'pixels')==control,'Unexpected additional change')
        oldstream=stream[name]
        require(pixels.scan(before)==oldstream,'Wrong pre-edge reference')
        previous=deepcopy(ref['files'][name])
        stream[name]=pixels.freeze(after,work/'pixels')
        item=inspect_file(after)
        item['radiometry']=radiometry(after)
        ref['files'][name]=item
        def without_stats(info):
            tmp=deepcopy(info)
            del tmp['raster']['bands']
            return tmp
        require(without_stats(previous)==without_stats(item),'Unexpected header, label or grid change')
        if not routed:
            require(not compare(ref,row['observed'])[1] and not compare(row['observed'],ref)[1],
                    'Unexpected Linux workflow fields')
        restored=restoration(before,after,source,trace)
        require(len(restored)==count,'Unexpected restored pixels')
        if routed:
            require(restored==read(kit/'validation/patch-edge/control.json')['tests'][key]['restored'],
                    'Unexpected changed locations')
        refs[key]=dict(name=name,reference=ref,pixels=stream,fields=compare(ref,ref)[0],
            restored=restored,pre_edge=oldstream,previous_file=previous,source=src,trace=filehash(trace),
            original_case=signature(c))
        print(key,len(restored),stream[name]['sha256'],flush=True)
    files={p.relative_to(work).as_posix():filehash(p) for p in (work/'pixels').rglob('*.gz')}
    (work/'moc.json').write_text(json.dumps(dict(plan=sha,files=files,tests=refs),indent=1,allow_nan=False)+'\n')

def apply(kit,plan,work):
    """Install controls in a private local staging directory, before sealing."""
    src=read(work/'moc.json')
    refs=src['tests']
    require(set(refs)==set(COUNTS) and 'moc_default' not in plan,'Invalid or repeated MOC setup')
    cases={c['id']:c for c in plan['cases']}
    terrain=plan['terrain_controls']
    for key,entry in refs.items():
        require(entry['original_case']==signature(cases[key]) and
                len(entry['restored'])==COUNTS[key],'Unexpected MOC workflow '+key)
        if key not in terrain['linux_pixels']:continue
        name=entry['name']
        detail=terrain['workflows'][key]
        require(terrain['linux_pixels'][key][name]==entry['pre_edge'] and
                detail['observed']['files'][name]==entry['previous_file'],'Unexpected terrain control')
        entry['previous_stream']=detail['streams'][name]
        detail.update(observed=entry['reference'],fields=entry['fields'],streams=entry['pixels'])
        terrain['linux_pixels'][key]=entry['pixels']
    for name,digest in src['files'].items():
        path=work/name
        require(path.resolve().is_relative_to((work/'pixels').resolve()) and filehash(path)==digest,
                'MOC reference checksum failed')
        target=kit/'validation/round8'/name
        target.parent.mkdir(parents=True,exist_ok=True)
        if not target.exists():shutil.copyfile(path,target)
        require(filehash(target)==digest,'Unexpected raster collision')
    plan['moc_default']=refs

if __name__=='__main__':
    build_refs(Path(sys.argv[1]),Path(sys.argv[2]))
