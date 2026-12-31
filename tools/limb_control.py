"""Independent first-intersection controls for the MESSENGER limb fixture.

Use the sight lines from the original Linux MDIS camera, ignoring its
intersection result. Read the uncompressed, little-endian tiled ISIS DEM
directly. This is specific to the bundled equirectangular Mercury DEM.
Distances are in km. The one-metre sampling is an empirical cross-check
on these rays, not an assertion about all possible profiles.
"""
from pathlib import Path
import gzip,hashlib,json,math,struct
import numpy as np

DEM='data/base/dems/MSGR_DEM_USG_EQ_I_V02_prep.cub'
FRAME='tests/mercury.cub.gz'

def digest(path):
    with path.open('rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()

class Mercury:
    def __init__(self,source):
        with source.open('rb') as f:
            header=f.read(2048)
            f.seek(-16,2)
            self.low,self.high=struct.unpack('<dd',f.read(16))
        if ((self.low,self.high)!=(2434.018,2443.897) or
            not all(x in header for x in (b'SignedWord',b'Lsb',b'65537',b'2439400.0',
                  b'Equirectangular',b'562',b'823',b'23042',b'11522',b'665.24315270546',
                  b'7664266.3623196',b'3832465.8027362'))):
            raise ValueError('Unexpected Mercury DEM geometry')
        self.raw=np.memmap(source,dtype='<i2',offset=65536,mode='r',shape=(14,41,823,562))

    def values(self,x,y):
        if not ((x>=0)&(x<23042)&(y>=0)&(y<11522)).all():raise ValueError('Outside grid')
        a=self.raw[y//823,x//562,y%823,x%562].astype('float64')
        if a.min()<-32752:raise ValueError('Missing relief data')
        return a

    def clearance(self,p):
        x,y,z=p
        lon=np.arctan2(y,x)%(2*np.pi)
        lat=np.arctan2(z,np.hypot(x,y))
        # Coordinates relative to the first pixel centre.
        i=((lon-np.pi)*2439400+7664266.3623196)/665.24315270546-.5
        j=(3832465.8027362-lat*2439400)/665.24315270546-.5
        u,v=i.astype('int64'),j.astype('int64')
        a,b=i-u,j-v
        h=(1-b)*((1-a)*self.values(u,v)+a*self.values(u+1,v))
        h+=b*((1-a)*self.values(u,v+1)+a*self.values(u+1,v+1))
        return np.sqrt((p*p).sum(axis=0))*1000-2439400-h

    def first(self,ray):
        o=np.array(ray[2:5])
        d=np.array(ray[5:8])
        d=d/np.linalg.norm(d)
        center=-float(d@o)
        r=np.linalg.norm(o+center*d)
        if center<=0 or r<self.low:raise ValueError('Expected a grazing ray')
        if r>self.high:return None,0
        half=math.sqrt(self.high**2-r**2)
        start,end=center-half,center+half
        t=np.linspace(start,end,int(math.ceil(1000*(end-start)))+1)
        alt=self.clearance(o[:,None]+d[:,None]*t)
        ids=np.flatnonzero((alt[:-1]>0)&(alt[1:]<=0))
        if len(ids)==0:
            if alt.min()<.01:raise ValueError('Near tangency requires further refinement')
            return None,0
        k=ids[0]
        a,b=t[k],t[k+1]
        for _ in range(64):
            m=(a+b)/2
            if m==a or m==b:break
            if self.clearance(o+m*d)>0:a=m
            else:b=m
        t=(a+b)/2
        if abs(self.clearance(o+t*d))>1.e-6:raise ValueError('Unresolved root')
        return float(t),len(ids)

def calculate(dem,inputs):
    surface=Mercury(dem)
    seen=set()
    rays=[]
    for fields in inputs:
        ray=list(fields[:8])
        if len(ray)!=8 or not all(map(math.isfinite,ray)):raise ValueError('Invalid camera data')
        if tuple(ray[:2]) in seen:raise ValueError('Repeated direction')
        seen.add(tuple(ray[:2]))
        t,n=surface.first(ray)
        rays.append(ray+[t,n])
    if (len(rays)!=331 or sum(t[-1]>0 for t in rays)!=239 or
        sum(t[-1]>1 for t in rays)!=54):
        raise ValueError('Unexpected Mercury first-intersection set')
    return rays

def prepare(kit,lab):
    label=lab/'stock/footprintCube.cub'
    data=label.read_bytes()
    if (len(data)!=1114352 or b'MDIS-NAC' not in data or b'MSGR_DEM_USG_EQ_I_V02_prep.cub' not in data
          or any(v in data for v in (b'/home/',b'Z:/',b'/run/media/'))):
        raise ValueError('Unrecognized MESSENGER test fixture')
    packed=lab/'mercury.cub.gz'
    packed.write_bytes(gzip.compress(data,mtime=0))
    lines=(lab/'ray-grid-stock/output').read_text().splitlines()
    inputs=[]
    for line in lines:
        s=line.split()
        if s[0]!='test':raise ValueError('Wrong fixture record')
        # Ignore both the old hit flag and the old intercept.
        inputs.append(list(map(float,s[1:3]+s[4:10])))
    records=calculate(kit/DEM,inputs)
    record=dict(frame=FRAME,data=DEM,sha256=digest(label),compressed=digest(packed),
                dem_sha256=digest(kit/DEM),rays=records)
    (lab/'control.json').write_text(json.dumps(record,allow_nan=False,indent=1))
    return record

def audit(kit,ref):
    if (ref['frame']!=FRAME or ref['data']!=DEM or digest(kit/FRAME)!=ref['compressed'] or
        digest(kit/DEM)!=ref['dem_sha256'] or
        hashlib.sha256(gzip.decompress((kit/FRAME).read_bytes())).hexdigest()!=ref['sha256']):
        raise ValueError('Changed MESSENGER scene')
    actual=calculate(kit/DEM,ref['rays'])
    if actual!=ref['rays']:raise ValueError('Changed Mercury first-intersection controls')
    return dict(count=len(actual),hits=sum(t[-1]>0 for t in actual),
                multiple=sum(t[-1]>1 for t in actual))

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kit',type=Path)
    parser.add_argument('lab',type=Path)
    args=parser.parse_args()
    print('First intersections computed',len(prepare(args.kit,args.lab)['rays']))
