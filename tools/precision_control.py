"""Seal independent Linux area-weight controls for three HiRISE workflows.
Do not change original baselines. Require the independently calculated crop
to match the previously sealed signed-word bilinear reference exactly.
"""
import gzip,hashlib,json
import numpy as np
from osgeo import gdal
from pixels import scan,freeze,blob
from package_identity import filehash
from precision_review import JITTER
from hirise_trace import first_pass

def prepare(F,B,K,dest,plan):
    gdal.UseExceptions()
    workspace=B/'prec123'
    out=dest/'tests/precision'
    cases={x['id']:x for x in plan['cases']}
    names=sorted(k for k in cases[JITTER[0]]['pixels']if '_RED' in k)
    assert len(names)==3
    result={k:{}for k in JITTER}
    witnesses={}
    refs={}
    for mode in ['stock','fixed']:
        trial=workspace/mode
        row=json.loads((trial/'record.json').read_bytes())
        assert row['id']==JITTER[0] and row['status'] in ('PASS','REVIEW')
        observed=row['observed']['files']
        first=first_pass(trial,trial/'run/print.prt')
        refs[mode]=dict(log=filehash(trial/'log'),record=filehash(trial/'record.json'),
            margin=first['solution']['margin'],selected=first['solution']['selected'],appjit=first['appjit'],images={})
        for i,name in enumerate(names):
            full=trial/'run'/name
            info=scan(full)
            assert info['sha256']==row['pixels'][name]['sha256']
            ds=gdal.Open(str(full),gdal.GA_ReadOnly)
            assert (ds.RasterXSize,ds.RasterYSize,ds.RasterCount)==(20000,1700,1)
            data=ds.GetRasterBand(1).ReadAsArray()
            assert data.dtype==np.int16
            shape=cases[JITTER[2]]['reference']['files'][name]['raster']['shape']
            assert shape==[20000,995,1]
            # Fixed by the jitter time interval, not searched in the raster.
            code=hashlib.sha256(data[705:1700].tobytes()).hexdigest()
            cropped=cases[JITTER[2]]['pixels'][name]
            assert code==cropped['sha256']==cases[JITTER[2]]['dem_pair']['pixels'][name]['sha256']
            assert blob(K/'validation/pixels',code).is_file()
            trace=trial/'run'/('trace-'+full.name+'.raw')
            values=np.fromfile(trace,dtype='<f8').reshape(-1,6)
            # QuadTree computes the padded last tile. Those rows are never
            # written to the cube. Check all in-bounds rows and only those.
            assert np.isfinite(values).all()
            values=values[(values[:,1]<=data.shape[0]) & (values[:,0]<=data.shape[1])]
            x,y,z=values[:,0].astype(int),values[:,1].astype(int),values[:,5]
            assert len(values)>0 and np.isfinite(values).all()
            assert np.all((x>=1)&(x<=20000)&(y>=1)&(y<=1700))
            assert len(np.unique((y-1)*20000+x))==len(x)
            assert np.all(np.abs(z-np.floor(z)-.5)<.002)
            assert np.array_equal(data[y-1,x-1],np.copysign(np.floor(abs(z)+.5),z))
            refs[mode]['images'][name]=dict(full=info,crop=code,rows=len(values),trace=filehash(trace))
            if mode=='stock':continue
            assert info==refs['stock']['images'][name]['full']
            assert freeze(full,out)==info
            witness=out/('boundary'+str(i)+'.gz')
            witness.write_bytes(gzip.compress(values.tobytes(),compresslevel=5,mtime=0))
            witnesses[name]=filehash(witness)
            for key in JITTER:
                encoding=observed[name]['encoding']
                assert encoding==cases[key]['reference']['files'][name]['encoding']
                crop=key!=JITTER[0]
                result[key][name]=dict(sha256=code if crop else info['sha256'],shape=shape[:2] if crop else [20000,1700],
                                       encoding=encoding,first_line=706 if crop else 1)
    assert refs['stock']['appjit']==refs['fixed']['appjit']
    report=dict(linux=refs,source=filehash(workspace/'bilinear/oracle.cpp'),
                overlay=filehash(workspace/'bilinear/libreferencewarp.so'),boundaries=witnesses,
                dem=filehash(workspace/'dem/libdem.so'))
    (out/'controls.json').write_text(json.dumps(report,indent=1)+'\n',encoding='utf8')
    return dict(strips=names,stable=result,independent=report)
