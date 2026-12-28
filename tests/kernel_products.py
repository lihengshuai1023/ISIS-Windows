"""Read generated CK/SPK files through the shared native CSPICE library."""
import math,threading
lock=threading.Lock()
def inspect_kernel(path):
    # CSPICE DAF search state is global to this process. Serialize just
    # the local product reads, not the tools in their own subprocesses.
    with lock:
        import spiceypy as spice
        name=str(path.resolve())
        is_ck=path.suffix.lower()=='.bc'
        objects=list(map(int,spice.ckobj(name) if is_ck else spice.spkobj(name)))
        if not objects:raise ValueError('Empty spacecraft kernel')
        segments=[]
        handle=spice.dafopr(name)
        try:
            spice.dafbfs(handle)
            while spice.daffna():
                times,ids=spice.dafus(spice.dafgs(),2,6)
                if len(segments)>=4096:raise ValueError('Unexpected number of DAF segments')
                lo,hi=map(int,ids[-2:])
                n=hi-lo+1
                if n<1 or not all(math.isfinite(float(t)) for t in times):
                    raise ValueError('Invalid DAF descriptor')
                # Address differences are expected for comment areas. Inspect
                # the double-precision data records relative to each segment.
                span=min(14,n)
                samples=[]
                for i in range(9):
                    a=lo+(n-span)*i//8
                    samples.extend(float(x) for x in spice.dafgda(handle,a,a+span-1))
                if not all(map(math.isfinite,samples)):raise ValueError('Invalid DAF data')
                segments.append(dict(id=list(map(int,ids[:4])),epochs=list(map(float,times)),
                                     words=n,records=samples))
        finally:spice.dafcls(handle)
        coverage={}
        for obj in objects:
            intervals=spice.ckcov(name,obj,False,'SEGMENT',0.0,'SCLK') if is_ck else spice.spkcov(name,obj)
            coverage[str(obj)]=list(map(float,intervals))
            if not coverage[str(obj)]:raise ValueError('Empty kernel coverage interval')
        return dict(segments=segments,coverage=coverage)
