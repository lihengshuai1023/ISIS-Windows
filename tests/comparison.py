"""Shared tolerances for native and reference data. No platform dependencies."""
import math
def compare(expected,actual):
    checks=0
    diffs=[]
    def record(key,exp,got):
        if len(diffs)<20:diffs.append({'key':key,'expected':str(exp)[:200],'got':str(got)[:200]})
    def walk(key,a,b):
        nonlocal checks
        if isinstance(a,dict):
            if not isinstance(b,dict):record(key,'object',b);return
            for k,v in a.items():
                if k not in b:record(key+'/'+k,v,None);continue
                walk(key+'/'+k,v,b[k])
        elif isinstance(a,list):
            if not isinstance(b,list) or len(a)!=len(b):record(key,a,b);return
            for i,(v,u) in enumerate(zip(a,b)):walk(key+'/'+str(i),v,u)
        else:
            checks+=1
            if isinstance(a,float) and isinstance(b,(float,int)):
                rel,ab=(2e-6,2e-6) if '/raster/' in key else (2e-8,1e-7)
                if '/pointing/epochs/' in key:rel,ab=0.0,1e-6
                if '/gml/' in key or '/overlap/' in key:rel,ab=0.0,1e-9
                if '/radiometry/' in key:rel,ab=1e-12,1e-12
                if '/encoding/' in key or key.endswith('/nodata'):rel,ab=0.0,0.0
                if '/kernel/' in key:
                    rel,ab=(0.0,1e-6) if '/epochs/' in key or '/coverage/' in key else (2e-13,1e-9)
                if math.isclose(a,b,rel_tol=rel,abs_tol=ab):return
            elif a==b:return
            record(key,a,b)
    walk('',expected,actual)
    return checks,diffs
