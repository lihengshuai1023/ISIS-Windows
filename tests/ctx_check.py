"""Check the complete P01 CTX observation from packed bytes through radiometry."""
from pathlib import Path
import hashlib,math,struct,json,sys

KEY='S-CTX-P01-chain'
NAME='P01_001473_2479_XI_67N185W'
EDR='3e044705c8f5ff047314c6e8a727f5061d88cd383ec3ba9c93471f8e67f61a3c'
LUT='ctxsqroot_001.lut'
FLATS={'iof':'ctxFlat_0003.cub','p01':'ctxFlatFiles/P01.flat.cub'}
WIDTH=4080
LINES=4096
DARK=16

def require(value,msg):
    if not value:raise ValueError('CTX '+msg)

def check(root,folder):
    import numpy as np,pvl,spiceypy as spice
    from osgeo import gdal
    gdal.UseExceptions()
    source=folder/'input'/(NAME+'.img')
    payload=source.read_bytes()
    require(hashlib.sha256(payload).hexdigest()==EDR,'source digest')
    record=WIDTH+DARK
    require(len(payload)==(LINES+1)*record,'PDS record size')
    pds=pvl.loads(payload[:record].decode('ascii').split('\x00')[0])
    require(pds['RECORD_BYTES']==record and pds['^IMAGE']==2 and
        pds['IMAGE']['LINE_SAMPLES']==record and pds['IMAGE']['LINES']==LINES and
        pds['SAMPLE_FIRST_PIXEL']==480 and pds['SAMPLE_BIT_MODE_ID']=='SQROOT','PDS label')
    packed=np.frombuffer(payload,offset=record,dtype=np.uint8).reshape(LINES,record)
    calib=root/'data/mro/calibration'
    lut=np.loadtxt(calib/LUT,dtype=np.int32)
    require(lut.shape==(256,2) and np.array_equal(lut[:,0],np.arange(256)),'square-root table')
    # Dark samples are expanded before gap filling. No zero is lost here.
    dark=lut[packed[:,:DARK],1]
    mean=dark.reshape(LINES,DARK//2,2).mean(axis=1)
    image=folder/'raw.cub'
    p=pvl.load(str(image))
    cube=p['IsisCube']
    inst=cube['Instrument']
    require(cube['Archive']['ProductId']==NAME and inst['InstrumentId']=='CTX' and
            inst['SpatialSumming']==1 and inst['SampleFirstPixel']==480 and
            inst['StartTime']==pds['START_TIME'] and inst['LineExposureDuration'].value==1.88,'imported label')
    kernels=cube['Kernels']
    require(kernels['ShapeModel']=='$base/dems/molaMarsPlanetaryRadius0005.cub' and
            all(kernels['Instrument'+k+'Quality']=='Reconstructed'for k in ('Position','Pointing')) and
            all(kernels[k][0]=='Table'for k in ('TargetPosition','InstrumentPointing','InstrumentPosition')),
            'shape and attached kernels')
    records={v['Name']:v for v in p.getall('Table')}
    require(set(records)=={'Ctx Prefix Dark Pixels','InstrumentPointing','InstrumentPosition',
                  'BodyRotation','SunPosition'},'attached tables')
    def table(key,n,size):
        entry=records[key]
        require(entry['ByteOrder']=='Lsb' and entry['Records']==n and entry['Bytes']==n*size,
                'table dimensions '+key)
        with image.open('rb') as f:
            f.seek(entry['StartByte']-1)
            data=f.read(entry['Bytes'])
        require(len(data)==entry['Bytes'],'truncated '+key)
        return data
    prefix=np.frombuffer(table('Ctx Prefix Dark Pixels',LINES,DARK*4),dtype='<i4').reshape(LINES,DARK)
    require(np.array_equal(prefix,dark),'dark reference samples')
    # Estimate the Sun vector at the PDS exposure start from the linear
    # J2000 table. The start is slightly earlier than its first line time.
    require(records['SunPosition']['CacheType']=='Linear','sun vector interpolation')
    x,y=struct.iter_unpack('<7d',table('SunPosition',2,56))
    kernel=str(root/'data/base/kernels/lsk/naif0012.tls')
    spice.furnsh(kernel)
    # The source hash fixes UTC and all PDS timing metadata.
    try:et=spice.str2et(inst['StartTime'].strftime('%Y-%m-%dT%H:%M:%S.%f'))
    finally:spice.unload(kernel)
    require(abs(et-217189064.18581638)<1e-6 and abs(x[6]-et)<0.001 and 7.69<y[6]-et<7.71,'ephemeris time')
    t=(et-x[6])/(y[6]-x[6])
    distance=math.hypot(*(x[j]+t*(y[j]-x[j]) for j in range(3)))
    iof=(distance/2.07e8)**2/(3660.5*float(pds['LINE_EXPOSURE_DURATION'].value))
    require(abs(iof-0.000186764430855461)<1e-15,'solar flux scale')
    flat={}
    offset=int(pds['SAMPLE_FIRST_PIXEL'])-38
    for kind,name in FLATS.items():
        ds=gdal.Open(str(calib/name))
        require((ds.RasterXSize,ds.RasterYSize,ds.RasterCount)==(5000,1,1),'flat dimensions')
        flat[kind]=ds.ReadAsArray(offset,0,WIDTH,1).astype(np.float64)
        require(np.all(np.isfinite(flat[kind])) and flat[kind].min()>0,'flat values')
        cal=pvl.load(str(folder/(kind+'.cub')))['IsisCube']['Radiometry']
        used=str(cal['FlatFile']).replace('\\','/')
        require(used.endswith('/'+name) and abs(cal['iof']-iof)<1e-16,'calibration label '+kind)
    inputs={name:gdal.Open(str(folder/(name+'.cub')))for name in ('raw','iof','p01','balanced')}
    for kind,ds in inputs.items():
        require((ds.RasterXSize,ds.RasterYSize,ds.RasterCount)==(WIDTH,LINES,1),'cube dimensions')
        require(ds.GetRasterBand(1).DataType==(gdal.GDT_Int16 if kind=='raw'else gdal.GDT_Float32),'cube data type')
    checks={'raw':0,'iof':0,'p01':0,'balanced':0}
    count=[0,0]
    totals=[[],[]]
    changed=0
    null=np.uint32(0xff7ffffb).view(np.float32)
    for start in range(0,LINES,128):
        codes=packed[start:start+128,DARK:]
        good=codes!=0
        expected=lut[codes,1]
        expected[~good]=-32768
        raw=inputs['raw'].ReadAsArray(0,start,WIDTH,len(codes))
        checks['raw']+=int(np.count_nonzero(raw!=expected))
        corrected=expected.reshape(len(codes),-1,2)-mean[start:start+128,None,:]
        actual={}
        for kind,factor in flat.items():
            pred=(corrected.reshape(len(codes),-1)/factor*iof).astype(np.float32)
            pred[~good]=null
            val=inputs[kind].ReadAsArray(0,start,WIDTH,len(codes))
            checks[kind]+=int(np.count_nonzero(val.view('u4')!=pred.view('u4')))
            actual[kind]=val
        changed+=int(np.count_nonzero(actual['iof']!=actual['p01']))
        for sign in (0,1):
            vals=actual['iof'][:,sign::2][good[:,sign::2]]
            count[sign]+=vals.size
            totals[sign].append(float(vals.sum(dtype=np.float64)))
    odd,even=[math.fsum(v)/n for v,n in zip(totals,count)]
    correction=(even-odd)*0.5
    for start in range(0,LINES,128):
        val=inputs['iof'].ReadAsArray(0,start,WIDTH,128).astype(np.float64)
        val[:,::2]+=correction
        val[:,1::2]-=correction
        pred=val.astype(np.float32)
        pred[packed[start:start+128,DARK:]==0]=null
        product=inputs['balanced'].ReadAsArray(0,start,WIDTH,128)
        checks['balanced']+=int(np.count_nonzero(product.view('u4')!=pred.view('u4')))
    geo=pvl.load(str(folder/'ground.pvl'))['GroundPoint']
    require(geo['Sample']==2040 and geo['Line']==2048 and abs(geo['LocalRadius'].value-3376107.5610257)<0.001,
            'surface radius')
    mapped=folder/'projected.cub'
    mapping=pvl.load(str(mapped))['IsisCube']['Mapping']
    require(mapping['ProjectionName']=='Sinusoidal' and mapping['PixelResolution'].value==25 and
            mapping['TargetName']=='Mars','projection')
    ds=gdal.Open(str(mapped))
    cells=ds.ReadAsArray()
    require(cells.ndim==2 and cells.dtype==np.float32,'map data type')
    valid=int(np.count_nonzero(cells.view('u4')!=0xff7ffffb))
    summary=pvl.load(str(folder/'summary.pvl'))['Results']
    require(summary['ValidPixels']==valid and summary['TotalPixels']==cells.size,'map statistics')
    return dict(source=EDR,product=NAME,shape=[WIDTH,LINES],dark=int(dark.size),pixels=WIDTH*LINES,
        valid=sum(count),changed=changed,errors=checks,flats=FLATS,solar_distance_km=distance,
        scale=iof,even_odd=correction,model=kernels['ShapeModel'].split('/')[-1],
        ground_radius=geo['LocalRadius'].value,mapped=[ds.RasterXSize,ds.RasterYSize],
        projected_valid=valid,metres_per_pixel=25)

ABS={'solar_distance_km':1e-6,'scale':1e-16,'ground_radius':1e-3,'even_odd':1e-13}

def validate_reference(value):
    require(value['source']==EDR and value['product']==NAME and value['flats']==FLATS,'reference inputs')
    require(value['shape']==[WIDTH,LINES] and value['dark']==LINES*DARK and
            value['pixels']==value['valid']==value['changed']==WIDTH*LINES,'reference counts')
    require(value['errors']==dict(raw=0,iof=0,p01=0,balanced=0),'recomputed calibration')
    require(value['model']=='molaMarsPlanetaryRadius0005.cub' and value['metres_per_pixel']==25 and
            value['mapped']==[1160,1107] and value['projected_valid']==989840,'reference map')
    require(all(math.isfinite(value[k]) for k in ABS),'non-finite reference')

def differences(expected,actual):
    validate_reference(expected)
    require(isinstance(actual,dict) and actual.keys()==expected.keys(),'incomplete field set')
    require(isinstance(actual['errors'],dict) and actual['errors'].keys()==expected['errors'].keys()
            and all(type(v)is int and 0<=v<=WIDTH*LINES for v in actual['errors'].values()),'error counts')
    failed=[]
    for key,ref in expected.items():
        v=actual[key]
        if key in ABS:
            require(type(v)in (int,float) and math.isfinite(v),'invalid '+key)
            if abs(v-ref)>ABS[key]:failed.append(key)
        elif type(v)!=type(ref) or v!=ref:failed.append(key)
    return sorted(failed)

def verify(plan,row):
    record=row['ctx_radiometry']
    failed=differences(plan['ctx_radiometry']['values'],record['values'])
    if record['differences']!=failed or (failed and row['status']!='REVIEW'):
        raise ValueError('Inconsistent CTX radiometry result')
    return failed

def evaluate(root,folder,log,env,plan,row):
    # Keep CSPICE and the Python GDAL driver registry private to this case.
    from driver import run_process
    info=run_process([str(root/'bin/python.exe'),'-I','-B','-X','utf8','-u',str(Path(__file__).resolve()),
                      str(root),str(folder)],folder,env,timeout=1200)
    with log.open('a',encoding='utf8',newline='\n') as f:
        f.write('\nIndependent CTX radiometry\n'+info['text'][-6500:]+'\n')
    if info['exit']!=0:
        row.update(workflow_status=row['status'],status='FAIL',reason='CTX radiometry exit '+str(info['exit']),
                   detail=info['text'][-950:])
        return
    actual=json.loads(info['text'].strip().splitlines()[-1])
    failed=differences(plan['ctx_radiometry']['values'],actual)
    row['ctx_radiometry']=dict(values=actual,differences=failed,seconds=info['seconds'])
    if failed:
        if row['status']=='PASS':row.update(status='REVIEW',reason='Independent CTX check '+', '.join(failed))
    verify(plan,row)

if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve()),allow_nan=False),flush=True)
