"""Revisit the commented barscale trials separately from active upstream cases."""
from pathlib import Path
import os,sys,hashlib,subprocess,shutil,json
def sha(p):
    with p.open('rb')as fp:return hashlib.file_digest(fp,'sha256').hexdigest()
def run(root,dest):
    win=os.name=='nt'
    dest.mkdir(parents=True,exist_ok=False)
    script=Path(__file__).resolve()
    if win:
        sys.path.insert(0,str(root/'tests'))
        import run_suite
        run_suite.ROOT=root
        run_suite.BIN=root/'bin'
        handle=os.add_dll_directory(str(root/'bin'))
        env=run_suite.environment(dest,True)
        os.environ.update(env)
        original=root/'bin/barscale.exe'
        program=original
        library=root/'bin/isis.dll'
    else:
        env=dict(os.environ,HOME=str(dest),ISISDATA=str(root/'data'),TEMPORARY=str(dest),
                 TMPDIR=str(dest),SPICEQL_CACHE_DIR=str(dest/'cache'),PWD=str(dest))
        original=Path(env['ISISROOT'])/'bin/barscale'
        program=Path.cwd()/'build/reference-tools/barscale'
        library=Path(env['ISISROOT'])/'lib/libisis.so'
    (dest/'cache').mkdir()
    shutil.copyfile(root/'etc/SpiceQL/spiceqldb.hdf',dest/'cache/spiceqldb.hdf')
    from osgeo import gdal
    import numpy as np
    gdal.UseExceptions()
    crop=Path(env['ISISROOT'])/'bin'/('crop.exe' if win else 'crop')
    evidence=dict(exe=sha(program),stock=sha(original),lib=sha(library),crop=sha(crop),script=sha(script),inputs={},trials={})
    images=[('mercury',root/'samples/upstream/photomet/EN0213240738M.lev1.cub'),
            ('mars',root/'samples/network/cube1map.cub')]
    for key,src in images:
        shutil.copyfile(src,dest/(key+'.cub'))
        evidence['inputs'][key]=sha(src)
    def call(app,terms,log):
        p=subprocess.run([str(app),*terms],cwd=dest,env=env,stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=650)
        (dest/(log+'.log')).write_bytes(p.stdout)
        if p.returncode:raise ValueError((p.returncode,p.stdout[-640:]))
    def get(name):
        dataset=gdal.Open(str(dest/(name+'.cub')),gdal.GA_ReadOnly)
        return dataset.ReadAsArray()
    def summary(a):
        return dict(shape=list(a.shape),dtype=str(a.dtype),pixel_hash=hashlib.sha256(a.tobytes()).hexdigest())
    cases=[
      ('padctr','mercury','rightlimit=20000 rightsegs=4 textloc=below background=black pixres=user line=267 sample=254 units=meter leftlimit=10000 leftsegs=2 padimage=yes placement=center barheight=20 textheight=15'),
      ('ontop','mars','rightlimit=100 rightsegs=2 cornerline=110 cornersample=20 textloc=below background=white pixres=center units=kilometer leftlimit=0 padimage=false barheight=20 textheight=15')]
    for trial,src,args in cases:
        terms=['from='+src+'.cub','to='+trial+'.cub',*args.split()]
        call(program,terms,trial)
        scene=get(src)
        image=get(trial)
        item=dict(parameters=terms,original=summary(scene),output=summary(image))
        if trial=='padctr':
            if scene.shape!=(512,512) or image.shape[1]!=512 or image.shape[0]<=541:
                raise ValueError((trial,scene.shape,image.shape))
            if not np.array_equal(image[:512],scene):raise ValueError('Pad changed original data')
            changed=image[512:]
            terms='from=padctr.cub to=padctr_crop.cub sample=1 nsamples=512 sinc=1 line=1 nlines=541 linc=1'.split()
            call(crop,terms,'crop')
            subset=get('padctr_crop')
            if subset.shape!=(541,512) or not np.array_equal(subset,image[:541]):raise ValueError('Crop mismatch')
            item.update(crop=summary(subset),crop_parameters=terms,unmodified=scene.size)
        else:
            if scene.shape!=image.shape:raise ValueError('Overlay changed image dimensions')
            y,x=np.where(scene!=image)
            if not len(x) or min(x)<19 or min(y)<109:raise ValueError('Missing or misplaced overlay')
            item.update(changed=len(y),box=[int(v)+1 for v in (min(x),min(y),max(x),max(y))],
                        unmodified=scene.size-len(y))
            changed=image[y,x]
        codes,counts=np.unique(changed,return_counts=True)
        if len(codes)!=2:raise ValueError('Expected a two-tone scale bar, got '+str(len(codes)))
        item.update(levels=[dict(value=float(v),count=int(n))for v,n in zip(codes,counts)])
        evidence['trials'][trial]=item
        print(trial,item['output'],item.get('box'),item['levels'],flush=True)
    for key,path in images:
        if sha(dest/(key+'.cub'))!=sha(path):raise ValueError('Source changed')
    (dest/'result.json').write_bytes(json.dumps(evidence,indent=1,allow_nan=False).encode())
if __name__=='__main__':run(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve())
