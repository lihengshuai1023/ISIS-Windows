"""Independent, bounded first-intersection checks on small orbital camera grids.

The LOLA and MOLA fixtures have positive hits throughout. Every measured
position and ray must agree across implementations before interpreting
output differences. Distances and pixel resolutions use metres.
"""
from pathlib import Path
import subprocess
import numpy as np
from visibility_audit import digest,require


def check_grid(folder,paths,shape,model_data,solver_source,analyze):
    folder.mkdir(parents=True,exist_ok=False)
    data,model=model_data
    lines,samples=shape
    size=lines*samples
    code=folder/'oracle.cpp'
    code.write_text(solver_source)
    exe=folder/'oracle'
    subprocess.run(['g++','-std=c++17','-ffp-contract=off','-O3','-Wall','-Wextra','-Werror',code,'-o',exe],check=True)
    report=dict(model=model,solver=digest(code),results={})
    require(set(paths)=={'old_linux','new_linux','old_windows','new_windows'},'Missing platform')
    start=None
    for label,file in paths.items():
        rays=np.loadtxt(file,dtype=np.float64)
        require(rays.shape==(size,14) and np.all(np.isfinite(rays)) and np.all(rays[:,2]==1) and
                np.all(rays[:,12:]>0) and
                np.array_equal(rays[:,0],np.arange(size)%samples+1) and
                np.array_equal(rays[:,1],np.arange(size)//samples+1),'Missing or invalid sight line')
        if start is None:start=rays[:,:9]
        require(np.array_equal(rays[:,:9],start),'Different camera input')
        coords=folder/(label+'.txt')
        np.savetxt(coords,rays[:,:12],fmt='%.26g')
        result=folder/(label+'.dat')
        with result.open('wb') as out:subprocess.run([exe,coords],input=data,stdout=out,check=True)
        ref=np.loadtxt(result,dtype=np.longdouble)
        require(ref.shape==(size,10) and np.all(np.isfinite(ref)) and
                np.array_equal(ref[:,0],np.arange(1,size+1)) and np.all(ref[:,1:3]==1) and
                np.all(ref[:,6]>0) and np.all(ref[:,7:]>=0) and
                np.all(ref[:,8]<1.e-5) and np.all(ref[:,9]<1.e-6),'Unverified ray')
        delta=ref[:,7]
        entry=dict(sha256=digest(file),positions=len(delta),max_m=float(delta.max()),
                   rms_m=float(np.sqrt(np.mean(delta**2))),max_in_pixels=float(np.max(delta/rays[:,12])),
                   over_1mm=int(np.sum(delta>.001)),over_1cm=int(np.sum(delta>.01)),
                   max_residual_m=float(ref[:,9].max()),max_search_interval_m=float(ref[:,8].max()))
        analyze(label,rays,delta,entry)
        report['results'][label]=entry
    return report
