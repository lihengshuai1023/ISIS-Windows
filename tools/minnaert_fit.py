"""Check the global Minnaert fit independently of GSL's scalar minimizer.

Read the actual Hapke values at the accepted incidence/emission angles of the
upstream fixture. For each phase, eliminate the linear amplitude and solve the
normal equation for K by bisection. This does not change any test tolerance.
"""
import argparse,json,math,re,subprocess,sys,tempfile
from pathlib import Path
from layout import a,src,linux,w,build
sys.path.insert(0,str(a/'tests'))
from package_identity import filehash
from inventory import signature,readplan
from text_capture import environment
from replay import save

key='T-phoempglobal-case01'
name='output/henyey_minnaert_noatm.pvl'
folder=build/'global-fit'
original=src/'src/base/apps/phoempglobal/main.cpp'

def probe():
    # The calculation of the synthetic Hapke image is unchanged.
    code=original.read_text()
    if 'double tolerance = 1e-6;' not in code:raise ValueError('Different optimizer tolerance')
    insert='    lFitParams.emamax = emamaxupdated;'
    if code.count(insert)!=1:raise ValueError('Different phase sampling loop')
    grid="""
    if (iord || sEmpirical != "MINNAERT") throw std::runtime_error("Unexpected model");
    ofstream sampleFile("samples.tsv",ios::app);
    sampleFile.precision(17);
    for(int j=0; j<NL; ++j) for(int i=0; i<NS; ++i) {
      double inc=0, ema=0;
      if (PhaseGetAngles(j,i,lFitParams.phase,inc,ema) &&
          inc >= incmin && inc <= incmax && ema >= emamin && ema <= emamaxupdated) {
        sampleFile << lFitParams.phase << " " << inc << " " << ema << " "
                   << hapkeImgPtr[i][j] << std::endl;
      }
    }
    sampleFile.close();
"""
    path=folder/'phoempglobal.cpp'
    path.write_text(code.replace(insert,insert+'\n'+grid))
    include=linux/'include'
    sub=('','isis','qt6','qt6/QtGui','qt6/QtConcurrent','qt6/QtCore','qt6/QtXml','qt6/QtWidgets',
         'qt6/QtCore5Compat','qt6/QtNetwork','eigen3','tnt','SpiceQL','cspice','geos','csm','opencv4')
    libs='isis core csmapi Qt6Concurrent Qt6Widgets Qt6Gui Qt6Core Qt6Network Qt6Xml xerces-c Qt6Core5Compat gsl geos SpiceQL cspice'
    target=folder/'phoempglobal'
    subprocess.run([linux/'bin/x86_64-conda-linux-gnu-g++','-std=c++20','-O0','-fPIC','-DISIS_LITTLE_ENDIAN=1',
        '-DUSE_UNSTABLE_GEOS_CPP_API','-I'+str(original.parent),*['-I'+str(include/r)for r in sub],path,
        '-L'+str(linux/'lib'),'-Wl,-rpath,'+str(linux/'lib'),*['-l'+lib for lib in libs.split()],'-o',target],
        check=True,cwd=folder)
    return target

def solve(grid):
    import numpy as np
    phases=sorted(set(grid[:,0].tolist()))
    if phases!=list(range(0,171,10)) or grid.shape[1]!=4 or not np.all(np.isfinite(grid)):
        raise ValueError('Different angular grid')
    result=[]
    for phase in phases:
        inc,ema,y=grid[grid[:,0]==phase,1:].T
        mu0=np.cos(np.deg2rad(inc))
        mu=np.cos(np.deg2rad(ema))
        if min(len(inc),float(np.min(mu0)),float(np.min(mu)))<=0:raise ValueError('Invalid cosine')
        logq=np.log(mu0*mu)
        def equation(k):
            x=mu0*np.exp((k-1)*logq)
            gain=np.sum(x*y)/np.sum(x*x)
            residual=y-gain*x
            # The derivative of the squared residual is -2 gain times
            # this sum. The derivative of the gain vanishes at the optimum
            # in the amplitude direction because sum(x residual) is zero.
            return np.sum(x*residual*logq),gain,np.sqrt(np.mean(residual*residual))
        values=np.linspace(0,2,41,dtype=np.longdouble)
        gradient=[equation(k)[0]for k in values]
        changes=[i for i in range(len(values)-1) if gradient[i]>0>=gradient[i+1]]
        if len(changes)!=1 or any(x<0<=y0 for x,y0 in zip(gradient,gradient[1:])):
            raise ValueError('Nonunique gradient bracket '+str(phase))
        i=changes[0]
        lo,hi=values[i],values[i+1]
        for _ in range(55):
            mid=(lo+hi)/2
            if equation(mid)[0]>0:lo=mid
            else:hi=mid
        k=(lo+hi)/2
        derivative,gain,rms=equation(k)
        if not rms<min(equation(k-1.e-6)[2],equation(k+1.e-6)[2]):raise ValueError('No local minimum')
        result.append(dict(phase=int(phase),samples=len(inc),K=float(k),amplitude=float(gain),
                           residual=float(rms),bracket=float(hi-lo)))
    for r in result:r['phase_curve']=r['amplitude']/result[0]['amplitude']
    return result

def provenance(case):
    return dict(source=filehash(Path(__file__)),main=filehash(original),case=signature(case),
                linux=filehash(linux/'bin/phoempglobal'),library=filehash(linux/'lib/libisis.so'),
                model=filehash(src/'src/base/objs/Minnaert/Minnaert.cpp'))

def run(kit):
    import numpy as np
    plan,_=readplan(kit)
    case=next(c for c in plan['cases']if c['id']==key)
    step,=case['steps']
    if step[:2]!=['phoempglobal','to='+name] or not 'model=minnaert'in step:
        raise ValueError('Different global fit case')
    folder.mkdir(exist_ok=True)
    exe=probe()
    with tempfile.TemporaryDirectory(dir=w/'scratch',prefix='minnaert-')as work:
        path=Path(work)
        (path/'output').mkdir()
        env=environment()
        env.update(HOME=work,TEMP=work,TMP=work,TEMPORARY=work,PWD=work,TMPDIR=work)
        with (folder/'diagnostic.log').open('wb') as log:
            subprocess.run([exe,*step[1:]],cwd=path,env=env,check=True,stdout=log,stderr=subprocess.STDOUT,timeout=180)
        data=path/'samples.tsv'
        if not 0<data.stat().st_size<12*2**20:raise ValueError('Size of observation table')
        grid=np.loadtxt(data,dtype=np.longdouble)
        measurements=solve(grid)
        (folder/'samples.tsv').write_bytes(data.read_bytes())
        saved=build/'products75'/key/name
        from numerical_report import parse_fit
        values=parse_fit(saved.read_text())
        if filehash(path/name)!=filehash(saved):raise ValueError('Instrumented fit does not reproduce original')
        for k,f in [('KList','K'),('PhaseCurveList','phase_curve')]:
            diffs=[abs(row[f]-v)for row,v in zip(measurements,values[k])]
            print(k,'maximum',max(diffs),'at',diffs.index(max(diffs))*10,'degrees')
        print('samples',len(grid),'probe output identical to stock',filehash(path/name)==filehash(saved))
        report=dict(profile=provenance(case),grid=filehash(data),diagnostic=filehash(exe),
            stock=values,stock_sha256=filehash(saved),
            synthetic_samples=len(grid),upstream_optimizer_tolerance=1.e-6,phases=measurements,
            scope='No-offset global Minnaert example only. Analytic elimination of amplitude, independent '
                  'root search for the K normal equation, using synthetic Hapke values from Linux. '
                  'This is a diagnostic, not a tolerance on the outputs or on the fitted parameters.')
        save(folder/'measurements.json',report)

def attach(plan):
    from numerical_report import parse_fit
    case=next(c for c in plan['cases']if c['id']==key)
    result=json.loads((folder/'measurements.json').read_bytes())
    expected=build/'products75'/key/name
    if (result['profile']!=provenance(case) or filehash(folder/'samples.tsv')!=result['grid']
        or result['diagnostic']!=filehash(folder/'phoempglobal')
        or filehash(expected)!=result['stock_sha256']
        or result['stock_sha256']!=plan['file_references'][key][name]['sha256']
        or parse_fit(expected.read_text())!=result['stock']):
        raise ValueError('Unconfirmed Minnaert reference')
    sequence=result['phases']
    if ([r['phase']for r in sequence]!=list(range(0,171,10))or
        sum(r['samples']for r in sequence)!=result['synthetic_samples']or
        any(r['samples']<=0 or not 0<=r['bracket']<1.e-14 or
            not all(math.isfinite(v)for v in r.values()) for r in sequence)):
        raise ValueError('Invalid Minnaert calculation')
    plan['minnaert']=result
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('kit',type=Path)
    args=p.parse_args()
    run(args.kit.resolve())
