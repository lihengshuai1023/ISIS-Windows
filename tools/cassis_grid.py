"""Measure the last row and source IDs of the CaSSIS mosaic and tracking cube.

Run the unmodified Linux front end, once with the project's independent
grid rounding implementation. Compare this output with both the original
reference and the actual images from the full Wine batch. Do not recategorize
a size mismatch as an upstream success.
"""
import sys,json,os,tempfile
from pathlib import Path
from layout import a,linux,build
sys.path.insert(0,str(a/'tests'))
from package_identity import filehash
from inventory import readplan,signature
KEY='T-tgocassismos-default'
CUBES=('output/tgocassismos.cub','output/tgocassismos_tracking.cub')

def scope(kit):
    plan,digest=readplan(kit)
    case=next(row for row in plan['cases'] if row['id']==KEY)
    ledger=json.loads((kit/'validation/linux-replay.json').read_bytes())['inputs']
    release=json.loads((kit/'release.json').read_bytes())
    override=build/'reference-tools/dem/libgrid.so'
    if (digest!=release['plan_sha256'] or filehash(override)!=ledger['alternate']['dem/libgrid.so']
        or filehash(linux/'lib/libisis.so')!=ledger['programs']['libisis.so'] or
        any(filehash(linux/'bin'/k)!=ledger['programs'][k]for k in ('tgocassismos','automos'))):
        raise ValueError('Projection controls changed')
    if set(case['pixels'])!=set(CUBES) or len(case['inputs'])!=5:raise ValueError('Unexpected CaSSIS workflow')
    originals={}
    for k in CUBES:
        src=case['reference']['files'][k]
        public=plan['published'][KEY][k]
        current=dict(src['radiometry'])
        published=dict(public['radiometry'])
        local_names=current.pop('input_images',[])
        public_names=published.pop('input_images',[])
        changes=[]
        for before,after in zip(public_names,local_names,strict=True):
            if any(before[field]!=after[field]for field in ('code','serial')):
                raise ValueError('Different observation order in published table')
            if before!=after:changes.append(dict(code=before['code'],serial=before['serial'],
                                                public=before['image'],linux=after['image']))
        if (case['pixels'][k]['sha256']!=public['pixels']['sha256'] or current!=published
            or src['raster']['shape']!=public['geometry']['shape']
            or src['raster']['geotransform']!=public['geometry']['transform']):
            raise ValueError('Published product differs from Linux reference')
        originals[k]=dict(file_sha256=public['file_sha256'],pixels_sha256=public['pixels']['sha256'],
                          different_source_names=changes)
    for raw in case['inputs'].values():
        src=kit/'samples'/raw.removeprefix('@samples@/')
        if filehash(src)!=src.name:raise ValueError('Input frame mismatch')
    return case,dict(build=release['id'],plan=digest,case=signature(case),control=ledger['alternate']['dem/libgrid.so'],
                     script=filehash(Path(__file__)),driver=filehash(kit/'tests/driver.py'),public=originals)

def probe(kit,out):
    from driver import process
    from pixels import scan
    case,ident=scope(kit)
    env=dict(os.environ,ISISDATA=str(kit/'data'),ISIS_SAMPLES=str(kit/'samples'),
             ISIS_VALIDATION_DB=str(kit/'etc/SpiceQL/spiceqldb.hdf'),OMP_NUM_THREADS='1',
             LD_PRELOAD=str(build/'reference-tools/dem/libgrid.so'))
    if Path(env['ISISROOT']).resolve()!=linux.resolve():raise ValueError('Linux reference root mismatch')
    with tempfile.TemporaryDirectory(prefix='cassis-grid-',dir=build)as tmp:
        folder=Path(tmp)
        reply=process(case,folder,env,case['reference'],linux_replay=kit/'validation/pixels')
        if reply['status'] not in ('REVIEW','PASS'):raise ValueError(str(reply)[:500])
        measurements={}
        for k in CUBES:
            stat=reply['observed']['files'][k]
            grid=stat['raster']
            raw=scan(folder/k)
            result=reply['pixels'][k]
            measurements[k]=dict(origin=grid['geotransform'],shape=grid['shape'],samples=raw['samples'],
                sha256=raw['sha256'],radiometry=stat['radiometry'],versus_original=result)
            print(k,grid['shape'],raw['sha256'][:16],result.get('common_grid',{}),flush=True)
    out.write_text(json.dumps(dict(ident=ident,measurements=measurements),allow_nan=False,indent=1)+'\n')

def audit(kit,path,row):
    case,ident=scope(kit)
    evidence=json.loads(path.read_bytes())
    if (ident!=evidence['ident'] or set(evidence['measurements'])!=set(CUBES) or row['id']!=KEY):
        raise ValueError('Unrelated CaSSIS control')
    match={}
    for k in CUBES:
        ref=case['reference']['files'][k]
        target=evidence['measurements'][k]
        details=target['versus_original']
        grid=details['common_grid']
        nx,ny,nb=ref['raster']['shape']
        if (target['shape']!=[nx,ny-1,1] or target['origin']!=ref['raster']['geotransform']
            or target['radiometry']!=ref['radiometry'] or details['status']!='FORMAT'
            or details['types']!=case['pixels'][k]['types'] or details['sha256']!=target['sha256']
            or target['samples']!=nx*(ny-1) or target['samples']!=details['samples'] or nb!=1
            or grid!=dict(width=nx,lines=ny-1,reference_lines=ny,reference_prefix_sha256=target['sha256'],
                         raw_differences=0,trailing_pixels=nx,trailing_nulls=nx)):
            raise ValueError('Review the Linux boundary calculation for '+k)
        trial=row.get('observed',{}).get('files',{}).get(k,{})
        shape=trial.get('raster',{})
        match[k]=dict(dimensions=shape.get('shape')==target['shape'],
                      origin=shape.get('geotransform')==target['origin'],
                      metadata=trial.get('radiometry')==target['radiometry'],
                      full_resolution_and_border=row.get('pixels',{}).get(k)==details)
    return dict(evidence,wine=match,matches_wine=all(all(r.values())for r in match.values()),
                status=row['status'],scope='Five projected frames, two products. Compare each product with its own native geometry. Reference refers to stock Linux, control refers to the one grid rounding change in tools/dem_reference.py. Report differing source names without modifying them. Neither the size discrepancy nor the published file comparison is waived.')

def report(info):
    main=info['measurements'][CUBES[0]]
    grid=main['versus_original']['common_grid']
    tracked=info['ident']['public'][CUBES[1]]
    return [
        f"CaSSIS 拼接与来源编号图分别核对。Linux 原版在两者末尾各有一行 {grid['trailing_nulls']:,} 个空值。只修正网格取整后，每份公共区域 {main['samples']:,} 个像元与原版逐字节相同。",
        ('Wine 的两份结果与修正取整的 Linux 输出在栅格尺寸、原点、标定和像元上均相同。' if info['matches_wine'] else
         'Wine 与修正取整的 Linux 输出仍有差异。')+f"原测试状态为 {info['status']}。",
        f"公开来源编号图中有 {len(tracked['different_source_names'])} 个输入文件名与 Linux 实测不同，图像序列号与来源编号一致。详细结果见 data-controls.json 中的 cassis_grid。"]

if __name__=='__main__':probe(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve())
