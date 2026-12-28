"""Linux per-segment SIFT reference independent of the Python segment merger."""
from layout import *
import sys,shutil,subprocess,tempfile
sys.path.insert(0,str(a/'tests'))
from products import control_points
from data import env
from stage import update

def gather(d):
    expected={}
    for n in (1,2):
        reference=d/f'{n}-{n}.pvl'
        if not (d/f'{n}-{n}.corrected.ovr').stat().st_size:raise ValueError('Expected a nonempty overlap')
        points=control_points(reference)
        print('Linux segment',n,len(points),flush=True)
        for key,measures in points.items():
            for m in measures:
                assert 0.5<=m['Line']<=150.5 and 0.5<=m['Sample']<=300.5
                m['Line']+=150*(n-1)
                m.setdefault('SampleResidual',0.0)
                m.setdefault('LineResidual',0.0)
            expected[key+f'_{n}_from_images_segment{n}']=measures
    assert len(expected)==291
    update(build/'segment-reference.json',json.dumps(expected,sort_keys=True,allow_nan=False)+'\n')

def create(d):
    source=next(c for c in json.loads((build/'missions_cases.json').read_bytes()) if c['id']=='S-keypoints-warp-sift')
    e=env()
    e.update(HOME=str(w/'linhome'),SPICEQL_CACHE_DIR=str(w/'linhome/cache'))
    for k in ('PYTHONPATH','DISPLAY','WAYLAND_DISPLAY'):e.pop(k,None)
    def run(tool,*args,empty=False):
        path=build/'reference-tools' if tool=='findimageoverlaps' else linux/'bin'
        r=subprocess.run([path/tool,*args],cwd=d,env=e,timeout=900,capture_output=True,text=True)
        if empty:
            assert r.returncode==2 and 'No overlaps were found' in r.stderr+r.stdout
        elif r.returncode:raise ValueError((tool,r.returncode,(r.stdout+r.stderr)[-1200:]))
    segments=[]
    for file,path in sorted(source['inputs'].items()):
        if not file.endswith('.cub'):continue
        cube=d/Path(file).name
        shutil.copyfile(path,cube)
        run('segment','from='+cube.name,'nl=150','overlap=0')
        pair=sorted(d.glob(cube.stem+'.segment*.cub'))
        assert len(pair)==2
        for seg in pair:run('footprintinit','from='+seg.name)
        segments.append(pair)
    for i,im in enumerate(segments[0],1):
        for j,match in enumerate(segments[1],1):
            key=f'{i}-{j}'
            (d/(key+'.lis')).write_text(im.name+'\n'+match.name+'\n')
            run('findimageoverlaps','fromlist='+key+'.lis','overlaplist='+key+'.corrected.ovr',empty=i!=j)
            if i!=j:continue
            run('findfeatures','from='+im.name,'match='+match.name,'algorithm=sift','maxthreads=1',
                'onet='+key+'.net','tolist='+key+'-out.lis','geomsource=none','maxpoints=1000')
            run('cnetbin2pvl','from='+key+'.net','to='+key+'.pvl')
    gather(d)

if __name__=='__main__':
    with tempfile.TemporaryDirectory(dir=w/'scratch') as folder:create(Path(folder))
