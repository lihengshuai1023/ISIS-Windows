"""Supplemental file and band-selection probes on private copies of the fixtures.

Use the same inputs on both hosts. Raw upstream unit test verdicts remain separate.
"""
import hashlib, json, math, os, re, shutil, subprocess, zipfile
from pathlib import Path

def require(condition, message):
    if not condition:
        raise ValueError(message)

def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()

def files(root):
    return root/'samples/upstream/lronacpho',root/'validation/cpp-data.zip'

def run(root, work, env, amended=None):
    import numpy as np
    from osgeo import gdal
    command=Path(env['ISISROOT'])/'bin'
    work.mkdir()
    observed={}
    rejected={}
    sources={}
    def invoke(app,*args,reject=None):
        folder=amended if amended and app in ('spicefit','appjit','lronacpho','jitterfit','isisexport') else command
        program=folder/(app+('.exe' if os.name=='nt' else ''))
        job=subprocess.run([str(program),*args],env=env,cwd=work,stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=180)
        text=job.stdout.decode('utf8','replace')
        message=app+' '+str(args[:2])+' exit '+str(job.returncode)+' '+text[-780:]
        if reject:
            key,code,phrases=reject
            require(job.returncode==code and all(k in text for k in phrases) and
                    '**PROGRAMMER ERROR**' not in text,message)
            rejected[key]=code
        else:
            require(job.returncode==0 and '**ERROR**' not in text,message)

    lro,bundle=files(root)
    for name,local in [('M143947267L.cal.echo.crop.cub','source.cub'),('NAC_PHO_LROC_Empirical.0001.pvl','model.pvl')]:
        shutil.copyfile(lro/name,work/local)
        sources[local]=digest(work/local)
    with zipfile.ZipFile(bundle) as archive:
        for name,local in [('simulated_clipper_eis_nac_rolling_shutter_1500_750.cub','main.cub'),
                           ('simulated_clipper_eis_nac_rolling_shutter_checkline_750.cub','check.cub'),
                           ('S046mos1400x2250.def','registration.def')]:
            (work/local).write_bytes(archive.read('data/jitterfit/'+name))
            sources[local]=digest(work/local)

    observed['sources']=sources
    # The source is opened read/write by jitterfit. Never operate on the kit itself.
    params=['from=main.cub','from2=check.cub','deffile=registration.def','scale=1.0',
            'coefficientto=拟合 系数.csv','residualto=拟合 残差.csv','to2=统计 参数.pvl']
    invoke('jitterfit',*params,'to=missing/report.csv',reject=('unwritable',4,['Cannot write TO','report.csv']))
    require(digest(work/'main.cub')==sources['main.cub'] and not (work/'missing/report.csv').exists(),
            'Unwritable registration target altered the cube')
    invoke('jitterfit',*params,'to=配准 结果.csv')
    def matrix(name,rows,columns):
        text=(work/name).read_text(encoding='utf8').splitlines()
        require(len(text)==rows+1 and text[0].startswith('#'),name+' shape')
        values=[[float(s) for s in line.split(',')] for line in text[1:]]
        require(all(len(v)==columns and all(map(math.isfinite,v))for v in values),name+' values')
        return values

    reg=matrix('配准 结果.csv',60,10)
    fit=matrix('拟合 系数.csv',3,2)
    residual=matrix('拟合 残差.csv',60,7)
    stats=dict((key,int(value)) for key,value in re.findall(r'(?m)^[ \t]*(\w+)\s*=\s*(\d+)\s*$',
               (work/'统计 参数.pvl').read_text(encoding='utf8')))
    require([stats[k] for k in ('Total','Successful','Failure')]==[60,42,18] and
            sum(row[9] for row in reg)==stats['Successful'],'Wrong registration totals')
    with (work/'main.cub').open('rb') as fp:
        label=fp.read(65536).decode('ascii','replace')
    labels=[]
    for column,key in enumerate(['JitterLineCoefficients','JitterSampleCoefficients']):
        field=re.search(key+r'\s*=\s*\(([^)]+)\)',label)
        require(field is not None,'Missing '+key)
        values=list(map(float,field[1].split(',')))
        require(len(values)==3 and all(math.isclose(v,row[column],rel_tol=1e-12,abs_tol=1e-20)
                    for v,row in zip(values,fit)),'CSV and cube coefficients differ: '+key)
        labels.append(values)
    observed['jitterfit']=dict(registration=reg,coefficients=fit,labels=labels,residuals=residual,statistics=stats)

    # A real 400 x 400 NAC cutout and its 2014 PVL, with controlled angles in degrees.
    for n in (10,50,60,80):
        invoke('makecube','samples=400','lines=400','bands=1','pixels=value','value='+str(n),'to=b%d.cub'%n)
    for file,order in [('angles.cub',[60,10,50]),('more.cub',[80,50,60,10])]:
        (work/'angles.lis').write_text(''.join('b%d.cub\n'%v for v in order),encoding='ascii',newline='\n')
        invoke('cubeit','fromlist=angles.lis','to='+file)
    invoke('makecube','samples=400','lines=399','bands=3','pixels=value','value=20','to=tiny.cub')
    args=['from=source.cub','phopar=model.pvl']
    for key,choice,warning in [
         ('partial','angles.cub+1,2','exactly 3 bands'),
         ('unspecified','more.cub','exactly 3 bands'),
         ('line_count','tiny.cub','number of lines'),
         ('out_of_range','angles.cub+1,2,4','outside the input cube')]:
        output=key+'.cub'
        invoke('lronacpho',*args,'backplane='+choice,'to='+output,reject=(key,2,[warning]))
        require(not (work/output).exists(),key+' created an invalid product')
    def readcube(name):
        ds=gdal.Open(str(work/name),gdal.GA_ReadOnly)
        require(ds is not None and (ds.RasterXSize,ds.RasterYSize,ds.RasterCount)==(400,400,1),'Bad image size')
        return ds.ReadAsArray()

    # Independent ratio of two exponentials in the provided LROC empirical calibration.
    # The constant A0 cancels. The normal incidence/emission/phase is 30/0/30.
    cos=lambda degrees:math.cos(math.radians(degrees))
    scale=math.exp(-0.0112862*(30-60)-0.8084603*(1-cos(10))+1.3248888*(cos(30)-cos(50)))
    raw=readcube('source.cub')
    require(np.all((raw>0) & (raw<1)),'Unexpected special pixels in NAC reference')
    expected=(raw.astype('float64')*scale).astype('<f4')
    images={}
    for name,choice in [('plain','angles.cub'),('selection','more.cub+3,4,2')]:
        invoke('lronacpho',*args,'backplane='+choice,'to='+name+'.cub')
        product=readcube(name+'.cub')
        require(np.array_equal(product,expected),name+' differs from independent LROC model')
        images[name]=hashlib.sha256(product.astype('<f4').tobytes()).hexdigest()
    observed['lronacpho']=dict(samples=int(expected.size),products=images)

    invoke('makecube','samples=17','lines=14','bands=1','pixels=value','value=9','to=example.cub')
    (work/'items.lis').write_bytes(b'other.cub\n')
    (work/'jitter.txt').write_bytes(b'0 1 1\n')
    invoke('appjit','fromlist=items.lis','master=example.cub','jitterfile=jitter.txt',
           reject=('missing_master',2,['example.cub','not included','items.lis']))
    invoke('spicefit','from=example.cub',reject=('camera',2,['Unable to fit pointing for','example.cub','camera model']))
    invoke('isisexport','from=example.cub','to=example-label.xml',
           reject=('template',2,['Cannot automatically determine','example.cub','TEMPLATE']))
    require(not any((work/('example-label.'+s)).exists()for s in ('xml','cub')),'Failed template left output')
    observed['rejected']=rejected
    return observed

def compare(control,actual):
    from inventory import signature
    reference=control['results']
    require(control['signature']==signature(reference),'Damaged IO comparison')
    for key in ('sources','lronacpho','rejected'):
        require(actual[key]==reference[key],'Unexpected IO probe result '+key)
    data=actual['jitterfit']
    expected=reference['jitterfit']
    require(set(data)==set(expected) and data['statistics']==expected['statistics'],'Registration summary differs')
    summary={}
    for field in ('registration','residuals','coefficients','labels'):
        values=data[field]
        baseline=expected[field]
        require(len(values)==len(baseline),field+' row count')
        total=0
        largest=0.0
        for i,(row,original) in enumerate(zip(values,baseline)):
            require(len(row)==len(original),field+' column count')
            for j,(num,ref) in enumerate(zip(row,original)):
                require(type(num) in (float,int) and math.isfinite(num),field+' value')
                if field=='registration' and j in (0,1,9):
                    equal=num==ref
                else:
                    equal=math.isclose(num,ref,rel_tol=1e-11,abs_tol=1e-18 if field in ('coefficients','labels') else 1e-12)
                require(equal,f'{field} [{i+1},{j+1}] expected {ref}, got {num}')
                largest=max(largest,abs(num-ref))
                total+=1
        summary[field]={'values':total,'max_abs':largest}
    return summary

def validate(plan,row):
    if row['id']!='CHECK-filesystem' or not plan.get('optional_io'):
        return
    details=row['details']['optional_io']
    summary=compare(plan['optional_io'],details['measurements'])
    require(details['comparison']==summary,'Missing optional-parameter comparison')
