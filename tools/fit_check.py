"""Independent least-squares diagnostic for the upstream Lunar-Lambert fixture.
Run with the Linux ISIS Python after reference_tools.py phoemplocal --diagnostic.
"""
from data import *
import tempfile,subprocess,re
import numpy as np
def one(exe,cwd,args):
    result=subprocess.run([exe,*args],capture_output=True,env=env(),cwd=cwd,check=True)
    body=result.stdout.decode()
    return {k:float(v) for k,v in re.findall(r'(?m)^\s*(LimbDarkeningParameter|BestFitMultiplier|RMSErrorOfFit)\s*=\s*(\S+)',body)}
def check():
    case=next(c for c in json.loads((build/'official_cases.json').read_bytes()) if c['id']=='T-phoemplocal-case01')
    step=case['steps'][0]
    with tempfile.TemporaryDirectory(dir=w/'scratch') as name:
        folder=Path(name)
        (folder/'output').mkdir()
        stock=one(linux/'bin/phoemplocal',folder,step[1:])
        stable=one(build/'reference-tools/grid/phoemplocal',folder,step[1:])
        grid=np.loadtxt(folder/'geometry.tsv')
    assert grid.shape==(5151,3)
    incidence,emission,y=grid.T
    a=np.cos(np.deg2rad(incidence))
    mu=np.cos(np.deg2rad(emission))
    keep=(a>0)&(mu>0)&(incidence!=90)&(emission!=90)
    a=np.where(keep,a,0)
    b=np.where(keep,a*(2/(a+mu)-1),0)
    # f(L) = A + L B, so the scale and scale*L may be found independently
    # as two coefficients using SVD rather than a scalar minimizer.
    x=np.column_stack([a,b])
    (gain,product),_,rank,_=np.linalg.lstsq(x,y,rcond=None)
    assert rank==2
    exact=float(product/gain)
    result={'grid_points':len(y),'SVD':{'LimbDarkeningParameter':exact,'BestFitMultiplier':float(gain),
            'RMSErrorOfFit':float(np.sqrt(np.mean((y-x@[gain,product])**2)))},'stock':stock,'direct_residuals':stable}
    for k in ['stock','direct_residuals']:
        result[k]['absolute_error']=abs(result[k]['LimbDarkeningParameter']-exact)
    print(json.dumps(result,indent=1))
    update(build/'fit-check.json',json.dumps(result,indent=1)+'\n')
    assert result['direct_residuals']['absolute_error']<result['stock']['absolute_error']
if __name__=='__main__':check()
