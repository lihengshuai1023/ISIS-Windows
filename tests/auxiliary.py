"""Exercise Python front ends with real files in per-case working directories."""
import hashlib,json,re,shutil
from pathlib import Path

def mockup(root,data,samples,call,require):
    source=Path.cwd()/'Real input'
    dest=Path.cwd()/'Mock data'
    paths=['base/kernels/lsk/naif0012.tls','base/kernels/lsk/catalog.db','base/kernels/lsk/sample.bin']
    base=source/'base/kernels/lsk'
    base.mkdir(parents=True)
    shutil.copyfile(data/paths[0],source/paths[0])
    (source/paths[1]).write_bytes(b'Object = LeapSeconds\nEnd_Object\nEnd\n')
    (source/paths[2]).write_bytes(bytes(range(256))*17)
    log=Path('manifest.json')
    call('python','-B','-I','-X','utf8',str(root/'bin/isisdata_mockup.py'),'--isisdata',str(source),
         '--outpath',str(dest),'--ghostdir','@data@','--hasher','sha256','--saveconfig','--tojson',str(log))
    info=json.loads(log.read_bytes())['inventory']
    require(info['files_count']==len(paths) and info['missing_count']==0,'Incomplete file list')
    for name in paths:
        obj=next(item for item in info['files'] if item['source']=='@data@/'+name)
        original=(source/name).read_bytes()
        require(len(original)==obj['filesize'] and obj['sha256hash']==hashlib.sha256(original).hexdigest(),
                'Incorrect file metadata')
        if name.endswith('.bin'):
            require(json.loads((dest/name).read_bytes())==obj,'Mock file contents')
        else:require(original==(dest/name).read_bytes(),'Expected original config or leap second file')
    return {'files':len(paths),'hashes':True}

def segments(root,data,samples,call,require):
    cmd=root/'bin/findFeaturesSegment.py'
    import os
    cache=Path(os.environ['SPICEQL_CACHE_DIR'])
    cache.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(root/'etc/SpiceQL/spiceqldb.hdf',cache/'spiceqldb.hdf')
    # Official overlapping, map-projected Mariner 10 images. The reference
    # SIFT test independently validates all of their control measures.
    names=['0166613_crop_equi.cub','0027399_crop_equi.cub']
    plan=json.loads((root/'tests/plan.json').read_bytes())
    scene=next(c for c in plan['cases'] if c['id']=='S-keypoints-warp-sift')
    for cube in names:
        tag=scene['inputs']['input/'+cube]
        require(tag.startswith('@samples@/fixtures/'),'Unrecognized sample file')
        shutil.copyfile(samples/tag[10:],cube)
    call('python','-I','-B','-X','utf8','-u',str(cmd),'match='+names[0],'from='+names[1],
         'algorithm=sift','maxthreads=1','onet=ties.net','tolist=images.lis',
         'nl=150','maxpoints=1000','geomsource=none','debug=true')
    outfile=Path('ties.net')
    require(outfile.is_file() and outfile.stat().st_size>65536,'No segment control network')
    require(set(Path(p).name for p in Path('images.lis').read_text().splitlines())==set(names),'Missing images')
    call('cnetbin2pvl','from=ties.net','to=ties.pvl')
    result=Path('ties.pvl').read_text(encoding='utf8')
    require(re.search(r'(?i)TargetName\s*=\s*Mercury\b',result),'Incorrect target for merged network')
    n=len(re.findall(r'(?im)^\s*Object\s*=\s*ControlPoint\b',result))
    from products import control_points
    from comparison import compare
    observed=control_points(Path('ties.pvl'))
    expected=json.loads((root/'tests/segment-reference.json').read_bytes())
    require(len(observed)==len(expected)==n,'Missing or additional segmented points '+str(n))
    checks,issues=compare(expected,observed)
    require(not issues,'Segmented point mismatch '+str(issues[:2]))
    require(len(Path('ties.segmented.lis').read_text().splitlines())==2,'Both overlapping segment networks must be merged')
    return {'points':n,'target':'Mercury','images':len(names),'segments':4,'networks':2,'compared':checks}
