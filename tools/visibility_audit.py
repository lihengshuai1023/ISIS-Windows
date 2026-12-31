"""Recheck MDIS visibility from recorded camera rays and the archived Mercury DEM.

Linux development tool. Uses GDAL and mpmath, no ISIS library. Build
mercury_oracle.cpp separately or let this tool build it in the output folder.
The search is a numerical cross-check, not a proof for arbitrary terrain.
"""
import argparse,hashlib,json,math,random,re,subprocess
from decimal import Decimal,localcontext
from pathlib import Path
from osgeo import gdal
import mpmath as mp

def require(ok,msg):
    if not ok:raise ValueError(msg)

def digest(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def outline(file):
    """Recompute a planar centroid from the closed ISIS footprint without GEOS."""
    rows=[s.split() for s in file.read_text().splitlines()]
    with localcontext() as c:
        c.prec=75
        points=[list(map(Decimal,s[1:])) for s in rows if s[0]=='vertex']
        x,y=zip(*points,strict=True)
        require(len(points)==6 and points[0]==points[-1] and len(set(zip(x,y)))==5,'Unexpected outline')
        require(points==[list(map(Decimal,s[3:]))for s in rows if s[0]=='sample'],'Vertex input')
        area2=cx=cy=Decimal(0)
        for (a,b),(u,v) in zip(points,points[1:]):
            k=a*v-u*b
            area2+=k
            cx+=(a+u)*k
            cy+=(b+v)*k
        centroid=[cx/(3*area2),cy/(3*area2)]
        reference,=[list(map(Decimal,s[1:]))for s in rows if s[0]=='center']
        errors=[abs(a-b)for a,b in zip(centroid,reference,strict=True)]
        require(max(errors)<Decimal('1e-12'),'Centroid differs')
        envelope=list(map(float,[min(x),max(x),min(y),max(y)]))
        expected=[221.554687500,262.514600235,12.939321678,26.066279946,242.440761759,19.754752406]
        require(max(abs(a-b)for a,b in zip(expected,envelope+list(map(float,centroid)),strict=True))<1.e-9,
                'Boundary reference differs')
        return dict(vertices=len(points)-1,box=envelope,centroid=list(map(float,centroid)),
                    max_deg=float(max(errors)),sha256=digest(file))

def cusp(ds,ray,expected=False):
    """Resolve a grazing ray on the shared line of two bilinear cells.

    Use the original binary64 camera inputs. Local data and projection
    coefficients come from the archived DEM. Validate both one-sided slopes
    of the clearance at this extremum and sample 1 mm either side.
    """
    i,j=14180,4092
    raw=ds.GetRasterBand(1).ReadAsArray(i-1,j,3,2).tolist()
    require(raw==[[1388,1387,1379],[1342,1341,1333]],'Unexpected crest')
    with mp.workdps(75):
        x,y,z,u,v,w=map(mp.mpf,ray[3:9])
        r=mp.mpf(2439400)
        ox,scale,_,oy,_,_=map(lambda x:mp.mpf(str(x)),ds.GetGeoTransform())
        angle=mp.pi+(ox+(i+mp.mpf('.5'))*scale)/r
        t=(x*mp.tan(angle)-y)/(v-u*mp.tan(angle))
        def gap(dt):
            px,py,pz=x+(t+dt)*u,y+(t+dt)*v,z+(t+dt)*w
            lat=mp.atan2(pz,mp.hypot(px,py))
            lon=mp.atan2(py,px)%(2*mp.pi)
            row=(oy-lat*r)/scale-mp.mpf('.5')-j
            col=(r*(lon-mp.pi)-ox)/scale-mp.mpf('.5')-i
            require(abs(col)<1 and 0<=row<=1,'Outside the crest')
            a,b=[(1-abs(col))*c+abs(col)*(hi if col>0 else lo) for lo,c,hi in raw]
            return 1000*mp.sqrt(px*px+py*py+pz*pz)-(r+(1-row)*a+row*b)
        mid=gap(0)
        before,after=gap(-mp.mpf('1.e-6')),gap(mp.mpf('1.e-6'))
        eps=mp.mpf('1.e-20')
        slopes=[(mid-gap(-eps))/(eps*1000),(gap(eps)-mid)/(eps*1000)]
        require(min(before,after)>abs(mid) and slopes[0]<0<slopes[1] and
                (mid<=0)==expected,'Crest check failed')
        return dict(post=[i,j],values=raw,clearance_m=mp.nstr(mid,30),
                    sides_1mm_m=list(map(float,[before,after])),slopes=list(map(float,slopes)),
                    digits=75,hit=expected)

def crest_controls(ds):
    cases=Path(__file__).resolve().parents[1]/'src/MercuryCrest.inc'
    records=[]
    for line in cases.read_text().splitlines():
        if line.startswith('//'):continue
        row=re.fullmatch(r'\s*\{([^{}]+)\},',line)
        require(row,'Invalid crest record')
        *direction,hit=map(float,row[1].split(','))
        require(len(direction)==6 and hit in (0,1),'Invalid direction')
        records.append(dict(ray=direction,**cusp(ds,[None,None,hit,*direction],bool(hit))))
    require(len({tuple(r['ray'])for r in records})==len(records)==3 and
            sum(r['hit']for r in records)==1,'Changed crest cases')
    return dict(sha256=digest(cases),records=records)

def read_rays(name):
    rows=[list(map(float,line.split()))for line in name.read_text().splitlines()]
    require(len(rows)==len({tuple(r[:2])for r in rows}) and rows,'Empty or repeated rays')
    for r in rows:
        require(len(r)>=9 and r[2] in (0,1) and len(r)==9+3*r[2] and all(map(math.isfinite,r)),'Invalid ray')
    return rows

def solve(ds,rows,folder,*,stream=False):
    code=Path(__file__).with_name('mercury_oracle.cpp')
    exe=folder/'oracle'
    subprocess.run(['g++','-std=c++17','-O3','-ffp-contract=off','-Wall','-Wextra','-Werror',
                    code,'-o',exe],check=True)
    path=folder/'binary64.txt'
    # The C++ reader takes long doubles. Recover each supplied binary64
    # exactly before widening it, even at nearly tangent grid edges.
    with path.open('w',encoding='ascii')as f:
        for r in rows:
            f.write(' '.join(format(x,'.26g') for x in r)+'\n')
    shape=ds.GetSpatialRef()
    band=ds.GetRasterBand(1)
    tr=ds.GetGeoTransform()
    require(band.ComputeRasterMinMax()==(-5382,4497),'Wrong range')
    header=[ds.RasterXSize,ds.RasterYSize,tr[0],tr[3],tr[1],band.GetOffset(),band.GetScale(),
            shape.GetSemiMajor(),shape.GetProjParm('central_meridian'),4497*band.GetScale()+band.GetOffset()]
    dest=folder/'envelope.dat'
    with dest.open('wb') as out, subprocess.Popen([exe,path],stdin=subprocess.PIPE,stdout=out) as worker:
        worker.stdin.write((' '.join(map(str,header))+'\n').encode())
        for y in range(0,ds.RasterYSize,256):
            tile=band.ReadAsArray(0,y,ds.RasterXSize,min(256,ds.RasterYSize-y))
            worker.stdin.write(tile.astype('<i2',copy=False).tobytes())
        worker.stdin.close()
        require(worker.wait()==0,'Search process failed')
    if stream:return dest
    return [list(map(float,x.split())) for x in dest.read_text().splitlines()]

def compare(rows,reference):
    hits=miss=extra=0
    delta=[]
    for i,(ray,ref) in enumerate(zip(rows,reference,strict=True),1):
        require(i==ref[0],'Out of order')
        if bool(ref[1])!=bool(ray[2]):
            if ray[2]:extra+=1
            else:miss+=1
        elif ray[2]:
            hits+=1
            diff=math.dist(ray[9:12],point(ray,ref))*1000
            delta.append((diff,ray[:2]))
    peak,pixel=max(delta)
    return dict(hits=hits,false_hits=extra,lost_hits=miss,max_m=peak,pixel=pixel,
                over_10um=sum(d>1.e-5 for d,p in delta),over_1m=sum(d>1 for d,p in delta),
                over_1km=sum(d>1000 for d,p in delta))

def point(ray,ref):
    direction=ray[6:9]
    dt=ref[6]/1000/math.hypot(*direction)
    return [x+v*dt for x,v in zip(ray[3:6],direction,strict=True)]

def verify_cases(rows,reference):
    cases=Path(__file__).resolve().parents[1]/'src/MercuryHits.inc'
    lookup={tuple(r[:2]):(r,f)for r,f in zip(rows,reference,strict=True)}
    selected=[]
    for line in cases.read_text().splitlines():
        if line.startswith('//'):continue
        m=re.fullmatch(r'\s*\{([^{}]+)\},',line)
        require(m,'Invalid first-hit case')
        x,y,hit,a,b,c=map(float,m[1].split(','))
        ray,ref=lookup[x,y]
        require(hit==ref[1],'Unexpected hit state')
        if hit:require(math.dist(point(ray,ref),[a,b,c])<1.e-10,'Changed reference point')
        else:require(a==b==c==0,'Unexpected sky coordinate')
        selected.append((x,y,hit))
    require(len(selected)==len(set(selected))==24 and sum(r[2]for r in selected)==20,'Changed fixed sample')
    return dict(count=24,hits=20,sky=4,sha256=digest(cases))

def run(kit,rays,output,old,linux,polygon,uniform=False):
    gdal.UseExceptions()
    output.mkdir(parents=True,exist_ok=False)
    meta=json.loads((kit/'tests/plan.json').read_bytes())['diagnosis']['limb']
    dem=kit/meta['data']
    require(digest(dem)==meta['dem_sha256'],'DEM changed')
    ds=gdal.Open(str(dem))
    rows=read_rays(rays)
    refs=solve(ds,rows,output)
    result=dict(count=len(rows),sha256=digest(rays),dem=meta['dem_sha256'],
                solver=digest(Path(__file__).with_name('mercury_oracle.cpp')),
                first_hits=sum(int(r[1])for r in refs),sky=sum(int(not r[1])for r in refs),
                revised=compare(rows,refs),outline=outline(polygon))
    if uniform:
        rng=random.Random(20261230)
        positions=([.5+4*(x+rng.random()),.5+4*(y+rng.random())]for y in range(256) for x in range(256))
        require(all(row[:2]==xy for row,xy in zip(rows,positions,strict=True)),'Wrong stratified sample')
        result['uniform']=dict(seed=20261230,tile=4,rows=256,columns=256)
    else:
        result['trials']=verify_cases(rows,refs)
    require(not any(result['revised'][name] for name in ('false_hits','lost_hits','over_10um')),'Revised sight lines differ')
    result['extended_delta_m']=max(r[7]for r in refs)
    result['max_abs_height_m']=max(r[9]for r in refs)
    result['crest_controls']=crest_controls(ds)
    result['unresolved_sky']=[]
    for row,ref in zip(rows,refs,strict=True):
        if not ref[1] and ref[5]:
            require(row[:2]==[191.9002366325754,.78285547898869379],'Unexpected unresolved ray')
            result['unresolved_sky'].append(cusp(ds,row))
    for name,path in (('original',old),('linux',linux)):
        other=read_rays(path)
        require(all(a[:2]+a[3:9]==b[:2]+b[3:9] for a,b in zip(rows,other,strict=True)),'Different camera inputs')
        result[name]=dict(sha256=digest(path),**compare(other,refs))
        if name=='linux':
            require(not any(result[name][k]for k in ('false_hits','lost_hits','over_10um')),'Linux control failed')
            diffs=[1000*math.dist(a[9:],b[9:])for a,b in zip(rows,other,strict=True)]
            result['platforms']=dict(different_coordinates=sum(d!=0 for d in diffs),max_m=max(diffs))
    (output/'result.json').write_text(json.dumps(result,indent=1,allow_nan=False)+'\n')
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--uniform',action='store_true',help='A separate 256 by 256 stratified sample')
    for name in ('kit','rays','output','old','linux','polygon'):p.add_argument(name,type=Path)
    a=p.parse_args()
    print(json.dumps(run(**vars(a)),indent=1))
