"""Add a separately identified forward-edge trial without changing ordinary ISIS."""
import json,sys
from pathlib import Path
from raster_kit import dump,read,write,a,filehash
from layout import build,repo
from osgeo import gdal
from pixels import freeze
from warp_review import require

def prepare(kit,folder):
    require(kit.is_relative_to(repo/'dist') and kit.name=='ISIS-Full-Test','Local staging only')
    gdal.UseExceptions()
    gdal.SetConfigOption('GDAL_PAM_ENABLED','NO')
    meta=read(kit/'release.json')
    require(meta['round']==10 and filehash(kit/'bin/isis.dll')==filehash(folder/'native/control/isis.dll'),
            'Expected unmodified default DLL')
    edge=kit/'validation/patch-edge'
    launch=a/'launchers/round10'
    def copy(p,path):
        dest=edge/path
        dest.parent.mkdir(parents=True,exist_ok=True)
        write(dest,p.read_bytes())
    for fn in ('IsisPreferences','TestPreferences','isis_version.txt','ale_version.txt',
               'appdata/templates/maps/sinusoidal.map','appdata/translations/NaifErrors.trn',
               'bin/xml/cam2map.xml','bin/cam2map.exe'):
        copy(kit/fn,fn)
    for pattern in ('lib/*.plugin','appdata/templates/labels/*','3rdParty/plugins/platforms/*offscreen*','etc/**/*'):
        for p in kit.glob(pattern):
            if p.is_file():copy(p,p.relative_to(kit))
    copy(folder/'native/isis.dll','bin/isis.dll')
    copy(launch/'edge_check.py','edge_check.py')
    info={}
    checks=read(folder/'others29/edgefinal-audit.json')
    require(filehash(a/'src/ForwardEdge.inc')==filehash(folder/'edgefinal/refine.inc'),'Edge code changed')
    for key in ('T-mocproc-case01','T-mocproc-case02'):
        linux=folder/'edgefinal'/(key+'-linux')
        trial=freeze(linux/'out.cub',edge/'pixels')
        changes=read(linux/'delta.json')
        other=read(folder/'edgefinal'/(key+'-returned')/'delta.json')
        require(changes==other and all(old<-1.e30 and abs(new)<1.e30 for x,y,old,new in changes),
                'Changed pixels disagree')
        audit=[r for r in checks if r['key']==key]
        require(len(audit)==2 and all(not r['anomalies'] and r['confirmed']==len(changes) and
                r['min_margin']>1.e-7 and r['max_back_error']<1.e-7 for r in audit),'Unverified recovery')
        require(next(r['sha256'] for r in audit if r['mode']=='linux')==trial['sha256'],'Unverified output')
        info[key]=dict(pixels=trial,restored=[[x,y,new] for x,y,old,new in changes])
    files={p.relative_to(edge).as_posix():filehash(p) for p in sorted(edge.rglob('*'))
           if p.is_file() and p!=edge/'control.json'}
    dump(edge/'control.json',dict(release=meta['id'],files=files,tests=info,source=filehash(a/'src/ForwardEdge.inc')))
    meta['edge_sha256']=filehash(edge/'control.json')
    dump(kit/'release.json',meta)
    write(kit.parent/'Run-Review-29.cmd',(launch/'Run-Review-29-root.cmd').read_text().replace('\n','\r\n').encode('ascii'))
    print(meta['edge_sha256'],len(files))
if __name__=='__main__':prepare(*(Path(s).resolve()for s in sys.argv[1:]))
