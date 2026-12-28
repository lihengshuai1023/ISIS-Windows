"""Assemble a relocatable set of public camera, kernel, calibration and DEM fixtures."""
from layout import *
from stage import update
from runtime import copy
import subprocess,sys,re
source=Path(os.environ.get('PLANETARY_DATA',Path.home()/'ISIS_DATA')).resolve()
kit=Path(os.environ.get('ISIS_NAC_SAMPLES', repo/'dist/isis-windows-usb-0.3/ISIS-Spice-Test'))
data=out/'data'
samples=out/'samples'
archive=w/'assets'
demo=samples/'nac'
home=w/'linhome'
wd=w/'lintest'
for p in (data,samples,demo,home/'cache',wd):p.mkdir(exist_ok=True,parents=True)

def env():
    return {**os.environ, 'ISISROOT':str(linux),'ISISDATA':str(data),
        'HOME':str(home),'USER':'ISIS-validation','HOST':'reference','SPICEROOT':str(data),'ALESPICEROOT':str(data),
        'CONDA_PREFIX':str(linux),'LD_LIBRARY_PATH':str(linux/'lib'),
        'PATH':str(linux/'bin')+':/usr/bin:/bin','OPENBLAS_NUM_THREADS':'1',
        'SPICEQL_CACHE_DIR':str(home/'cache'),'QT_QPA_PLATFORM':'offscreen','PYTHONDONTWRITEBYTECODE':'1'}
def subset(tree,dest,accept=lambda p:True):
    assert tree.is_dir(),tree
    for f in sorted(tree.rglob('*')):
        if f.is_file() and not f.is_symlink() and accept(f.relative_to(tree)):
            copy(f,dest/f.relative_to(tree))
def rolling(name,folder,mask,prefix='kernels',sclk=None):
    k=data/name/'kernels'
    result=k/folder/(prefix+'.0001.db')
    args=['kerneldbgen','to='+str(result),'type='+folder,'recondir=$'+name+'/kernels/'+folder,'reconfilter='+mask,'lsk=$base/kernels/lsk/naif0012.tls']
    if sclk:args+=['sclk=$'+name+'/kernels/sclk/'+sclk]
    job=subprocess.run(args,env=env(),cwd=wd,capture_output=True)
    if job.returncode: raise RuntimeError((args,job.stderr.decode()[:400],job.stdout.decode()[-350:]))
    s=result.read_text().replace(str(data/name),'$'+name)
    assert 'Group = Selection' in s and 'File' in s and '/home/' not in s,(args,s[:800])
    update(result,s)
    print(result.relative_to(out),s.count('Group = Selection'),flush=True)

def common():
    subset(source/'base/kernels',data/'base/kernels',lambda p:not p.name.startswith('SAVE') and p.suffix not in ('.log','.bak'))
    copy(kit/'kernels/kplo/de430.bsp',data/'base/kernels/spk/de430.bsp')
    copy(kit/'kernels/kplo/pck00010.tpc',data/'base/kernels/pck/pck00010.tpc')
    subset(source/'base/dems',data/'base/dems',lambda p:p.name in ('kernels.0001.db','ldem_128ppd_Mar2011_clon180_radius_pad.cub'))
    # KernelDb::dem() looks for the object "Dem". The local data set labels
    # it "ShapeModel", silently falling back to ellipsoid on an unmodified build.
    label=(source/'base/dems/kernels.0001.db').read_text().replace('Object = ShapeModel','Object = Dem')
    update(data/'base/dems/kernels.0001.db',label)
    subset(source/'lro',data/'lro')
    subset(source/'kplo',data/'kplo',lambda p: not any(q in p.parts for q in ['ck','spk','index_backups']) and p.suffix not in ('.log','.bak'))
    subset(source/'apollo15',data/'apollo15',lambda p:'calibration' not in p.parts)
    for key in ('lro','kplo'):
        for folder,suffix in [('ck','bc'),('spk','bsp')]:
            for p in (kit/'kernels'/key).glob('*.'+suffix):
                if not p.name.startswith(('lro','kplo')):continue
                copy(p,data/key/'kernels'/folder/p.name)
    subset(archive/'lro/kernels',data/'lro/kernels',lambda p:p.suffix=='.conf' or p.parts[0] in ('sclk','tspk'))
    rolling('lro','ck','lrosc_*.bc','moc_kernels','lro_clkcor_2026307_v00.tsc')
    rolling('lro','ck','lrolc_*.bc','lroc_kernels','lro_clkcor_2026307_v00.tsc')
    rolling('lro','spk','lrorg_*.bsp')
    rolling('kplo','ck','kplo_sc_*.bc','kernels','kplo_sclkscet_v939.tsc')
    rolling('kplo','spk','kplo_d_*.bsp')
    subset(src/'tests/data',samples/'upstream',lambda p:'mockup' not in p.parts and '.git' not in p.parts)
    for p in (kit/'data').iterdir():
        if p.name.startswith(('M181','M013')) and p.suffix.lower() in ('.cub','.img'):copy(p,demo/p.name)
    print('Common data staged',flush=True)

def mars():
    subset(archive/'mro/kernels',data/'mro/kernels',lambda p:p.parts[0] not in ('ck','spk') or p.suffix in ('.bsp','.bc','.conf'))
    copy(kit/'kernels/kplo/pck00010.tpc',data/'mro/kernels/pck/pck00010.tpc')
    copy(archive/'base/kernels/spk/mar097.bsp',data/'base/kernels/spk/mar097.bsp')
    rolling('mro','ck','mro_sc_*.bc','kernels','MRO_SCLKSCET.00105.65536.tsc')
    rolling('mro','spk','mro_psp*.bsp')

if __name__=='__main__':
    if '--mars' not in sys.argv:common()
    if '--lunar' not in sys.argv:mars()
