"""Exercise JPEG import and equalization beyond the upstream disabled assertions.

Use native front ends and unpack the corresponding original C++ data in a
fresh working directory. Never alter a test or its classification.
"""
import hashlib,json,math,os,re,shutil,struct,subprocess,sys,zipfile
from pathlib import Path

JPEG='data/stdFormatImages/rgb.jpg'
TRIO=('I00824006RDR.lev2.cub','I01523019RDR.lev2.cub','I02609002RDR.lev2.cub')
SELENE=tuple('MVA_2B2_01_'+name+'.lev2.cub' for name in
       ('02362S119E3542','02362S125E3542','03862S121E3536','03862S127E3536','04195S120E3541','04195S125E3541'))
INPUTS=(JPEG,)+tuple('data/equalizer/'+item for item in TRIO+SELENE)
COMMANDS=[
    ['std2isis','from=rgb.jpg','to=rgb.cub'],
    ['equalizer','fromlist=three.lis','process=calculate','solvemethod=sparse','outstats=three.pvl'],
    ['equalizer','fromlist=six.lis','process=calculate','solvemethod=sparse','outstats=six.pvl'],
    ['equalizer','fromlist=six.lis','process=apply','instats=six.pvl','tolist=applied.lis'],
    ['equalizer','fromlist=six.lis','process=both','solvemethod=sparse','outstats=both.pvl','tolist=both.lis']]
ERROR='Unable to normalize overlaps. The number of overlaps and holds must be greater than the number of input images'
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def jpeg_shape(data):
    if not data.startswith(b'\xff\xd8'):raise ValueError('Missing SOI marker')
    offset=2
    while offset+4<=len(data):
        prefix,code,size=struct.unpack_from('>BBH',data,offset)
        if prefix!=255 or size<2 or size+offset+2>len(data) or code in (0xda,0xd9):break
        if code==0xc0:
            bits,height,width,channels=struct.unpack_from('>BHHB',data,offset+4)
            if bits==8 and size==8+3*channels:return [channels,height,width]
            break
        offset+=2+size
    raise ValueError('Expected an 8-bit baseline JPEG')

def image(ds):
    b=ds.GetRasterBand(1)
    raw=ds.ReadAsArray()
    return raw,dict(shape=list(raw.shape),dtype=str(raw.dtype),offset=b.GetOffset(),scale=b.GetScale(),
                    map=list(ds.GetGeoTransform()),nodata=b.GetNoDataValue(),pixels=hashlib.sha256(raw.tobytes()).hexdigest())

def read_pvl(file,names,bands,valid):
    body=file.read_text(encoding='utf8')
    primary,*overlaps=body.split('Object = OverlapStatistics')
    values=[]
    for group in primary.split('Group = Normalization')[1:]:
        norm=group.split('End_Group')[0]
        name=re.search(r'FileName\s*=\s*(\S+)',norm)[1]
        coefficients=[]
        for n,parts in re.findall(r'Band(\d+)\s*=\s*\(([^)]+)\)',norm):
            data=[float(v)for v in parts.split(',')]
            if len(data)!=3 or int(n)!=1+len(coefficients):raise ValueError('Unexpected band coefficients')
            coefficients.append(data)
        if len(coefficients)!=(bands if valid else 0):raise ValueError('Unexpected number of corrections')
        values.append((name,coefficients))
    if [k for k,_ in values]!=list(names):raise ValueError('Wrong correction order')
    edges=[]
    for group in overlaps:
        edge=[re.search(key+r'\s*=\s*(\S+)',group)[1]for key in ('File1','File2')]
        statuses=re.findall(r'\bValidOverlap\s*=\s*(\w+)',group)
        if (len(set(edge))!=2 or not set(edge)<=set(names) or statuses!=['true']*bands or
                edge in edges or edge[::-1]in edges):raise ValueError('Review overlap structure')
        edges.append(edge)
    has=re.search(r'HasCorrections\s*=\s*(\w+)',primary)[1]
    count=int(re.search(r'\bValidOverlaps\s*=\s*(\d+)',primary)[1])
    if (has!=str(valid).lower() or count!=len(edges)*bands or
        (len(edges)>=len(names))!=valid):raise ValueError('Unexpected overlap count or correction status')
    return dict(bands=bands,valid=count,pairs=edges,has_corrections=valid,coefficients=dict(values))

def verify_rasters(folder,solution):
    import numpy as np
    from osgeo import gdal
    results=[]
    for i,src in enumerate(SELENE):
        def load(key):return image(gdal.Open(str(folder/key),gdal.GA_ReadOnly))
        initial,base=load(src)
        applied,target=load(f'applied{i}.cub')
        combined,both=load(f'both{i}.cub')
        if (base['shape'][0]!=5 or base['dtype']!='int16' or base['offset']!=0 or base['scale']!=0.013 or
            base['nodata']!=-32768 or any(v!=target[k] or v!=both[k]for k,v in base.items() if k!='pixels')):
            raise ValueError('Unexpected input or output layout for '+src)
        unchanged=initial==-32768
        if np.any((initial<-32752)&~unchanged):raise ValueError('Unexpected special value')
        # Convert raw signed words to calibrated values, evaluate the formula
        # from the printed PVL, then quantize once onto the output grid.
        gain,offset,mean=np.asarray(solution['coefficients'][src]).T[:,:,None,None]
        scaled=initial.astype('float64')*base['scale']
        corrected=((scaled-mean)*gain+mean+offset)/target['scale']
        expected=np.where(unchanged,initial,np.rint(corrected))
        errors=int(np.count_nonzero(applied!=expected))
        combined_errors=int(np.count_nonzero(combined!=applied))
        valid=int(np.count_nonzero(~unchanged))
        if not valid or np.any(expected[~unchanged]<-32752) or np.any(expected[~unchanged]>32767):
            raise ValueError('Out of range correction')
        item=dict(name=src,input=base,applied=target,both=both,valid=valid,null=int(initial.size)-valid,
                  changed=int(np.count_nonzero(initial!=applied)),formula_differences=errors,
                  combined_differences=combined_errors)
        results.append(item)
        print(src,'valid',valid,'formula',errors,'both',combined_errors,flush=True)
    return results


def run(root,dest,task,env):
    """Run in a fresh directory. The input ZIP belongs to this release."""
    from osgeo import gdal
    import numpy as np
    gdal.UseExceptions()
    dest.mkdir(parents=True,exist_ok=False)
    env=dict(env,HOME=str(dest),TEMPORARY=dest.as_posix(),TMPDIR=str(dest),TEMP=str(dest),TMP=str(dest),
             SPICEQL_CACHE_DIR=(dest/'cache').as_posix(),PWD=str(dest))
    (dest/'cache').mkdir()
    shutil.copyfile(root/'etc/SpiceQL/spiceqldb.hdf',dest/'cache/spiceqldb.hdf')
    if task=='jpeg':
        inputs=INPUTS[:1]
        commands=COMMANDS[:1]
    elif task=='equalizer':
        inputs=INPUTS[1:]
        commands=COMMANDS[1:]
        for key,names in [('three',TRIO),('six',SELENE),('applied',[f'applied{i}.cub'for i in range(6)]),
                          ('both',[f'both{i}.cub'for i in range(6)])]:
            (dest/(key+'.lis')).write_text(''.join(k+'\n'for k in names),encoding='ascii')
    else:raise ValueError('Unknown image check')
    with zipfile.ZipFile(root/'validation/cpp-data.zip')as z:
        for name in inputs:(dest/Path(name).name).write_bytes(z.read(name))
    def files():return {name:sha(dest/Path(name).name)for name in inputs}
    proof=dict(inputs=files(),commands=commands,exits=[])
    for i,(name,*args) in enumerate(commands):
        app=Path(env['ISISROOT'])/'bin'/(name+('.exe' if os.name=='nt'else ''))
        r=subprocess.run([str(app),*args],cwd=dest,env=env,stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=1400)
        if task=='equalizer' and i==0:
            if r.returncode not in (1,2) or ERROR.encode()not in r.stdout:
                raise ValueError(('Unexpected rejection',r.returncode,r.stdout[-700:]))
        elif r.returncode:raise ValueError((r.returncode,r.stdout[-700:]))
        proof['exits'].append(r.returncode)
        print(name,i,r.returncode,flush=True)
    if task=='jpeg':
        dims=jpeg_shape((dest/'rgb.jpg').read_bytes())
        decoded,ref=image(gdal.Open(str(dest/'rgb.jpg')))
        raw,data=image(gdal.Open(str(dest/'rgb.cub')))
        with (dest/'rgb.cub').open('rb')as stream:label=stream.read(2048).split(b'\0',1)[0]
        if (dims!=data['shape'] or dims!=ref['shape'] or data['dtype']!='float32' or ref['dtype']!='uint8'
            or not re.search(rb'Name\s*=\s*\(Red, Green, Blue\)',label)):
            raise ValueError('Incorrect dimensions or channel layout')
        proof['jpeg']=dict(header=dims,reference=ref,cube=data,changes=int(np.count_nonzero(decoded!=raw)),
                           sums=[int(np.sum(b))for b in raw])
    else:
        proof['insufficient']=read_pvl(dest/'three.pvl',TRIO,10,False)
        proof['sparse']=read_pvl(dest/'six.pvl',SELENE,5,True)
        if proof['sparse']!=read_pvl(dest/'both.pvl',SELENE,5,True):raise ValueError('Different statistics')
        proof['products']=verify_rasters(dest,proof['sparse'])
    if proof['inputs']!=files():raise ValueError('Test inputs changed')
    return proof

def check_reference(task,ref):
    if task=='jpeg':
        if (ref['commands']!=COMMANDS[:1] or ref['exits']!=[0] or set(ref['inputs'])!={JPEG}
                or ref['jpeg']['header']!=[3,200,200] or ref['jpeg']['changes']!=0
                or any(ref['jpeg'][key]['shape']!=[3,200,200]for key in ('cube','reference'))):
            raise ValueError('Unexpected JPEG reference')
    elif task=='equalizer':
        base=ref['insufficient']
        extended=ref['sparse']
        images=ref['products']
        if (ref['commands']!=COMMANDS[1:] or set(ref['inputs'])!=set(INPUTS[1:]) or ref['exits']!=[1,0,0,0]
            or base['has_corrections'] or base['bands']!=10 or base['valid']!=20 or len(base['pairs'])!=2
            or not extended['has_corrections'] or extended['bands']!=5 or extended['valid']!=30 or len(extended['pairs'])!=6
            or [img['name']for img in images]!=list(SELENE)
            or sum(img['valid']for img in images)!=11840311 or sum(img['null']for img in images)!=905689
            or any(img['formula_differences'] or img['combined_differences'] or img['applied']!=img['both']
                   or not img['changed'] or math.prod(img['input']['shape'])!=img['valid']+img['null'] for img in images)):
            raise ValueError('Unexpected equalizer reference')
    else:raise ValueError('Unknown image reference')

def compare(task,ref,observed):
    """No tolerance for pixel hashes, filenames, graph, counts, or calibration.

    The SPARSE solves use different floating-point linear algebra libraries.
    Compare the serialized PVL coefficients separately from the actual rasters.
    """
    check_reference(task,ref)
    if observed.keys()!=ref.keys() or observed['inputs']!=ref['inputs'] or observed['commands']!=ref['commands']:
        raise ValueError('Wrong input or command')
    if observed['exits']!=ref['exits']:raise ValueError('Unexpected process status')
    if task=='jpeg':
        exact=observed['jpeg']==ref['jpeg']
        return dict(exact_pixels_and_metadata=exact,ok=exact)
    sparse=observed['sparse']
    base=ref['sparse']
    if (sparse.keys()!=base.keys() or set(sparse['coefficients'])!=set(SELENE)
        or [row['name']for row in observed['products']]!=list(SELENE)):
        raise ValueError('Missing image or band corrections')
    maxima=[0.,0.,0.]
    for key in SELENE:
        actual=sparse['coefficients'][key]
        expected=base['coefficients'][key]
        if len(actual)!=5 or len(expected)!=5:raise ValueError('Missing coefficients')
        for values,targets in zip(actual,expected):
            if len(values)!=3 or len(targets)!=3:raise ValueError('Malformed correction')
            for k,(x,y) in enumerate(zip(values,targets)):
                if type(x)not in (int,float) or not math.isfinite(x):raise ValueError('Invalid coefficient')
                maxima[k]=max(maxima[k],abs(x-y))
    graph=(observed['insufficient']==ref['insufficient'] and
           all(sparse[key]==base[key]for key in base if key!='coefficients'))
    exact=observed['products']==ref['products']
    limits=[1e-11,1e-11,1e-11]
    return dict(identical_overlap_graph=graph,exact_pixels_and_metadata=exact,coefficients=90,maximum_absolute=maxima,
                abs_tol=limits,ok=graph and exact and all(x<=y for x,y in zip(maxima,limits)))

def validate(plan,row):
    key=row['id']
    if key not in ('CHECK-jpeg','CHECK-equalizer'):return
    task=key.removeprefix('CHECK-')
    detail=row['details']
    ref=plan['image_exercises']['results'][task]
    verdict=compare(task,ref,detail['observed'])
    if (row['app']!=task or verdict!=detail['comparison'] or row['status']!=('PASS' if verdict['ok']else 'REVIEW')):
        raise ValueError('Inconsistent supplemental image verdict '+key)

def brief(records):
    tests={row['id']:row for row in records if row.get('status')=='PASS'}
    lines=[]
    if 'CHECK-jpeg' in tests:
        jpeg=tests['CHECK-jpeg']['details']['observed']['jpeg']
        bands,height,width=jpeg['header']
        lines.append(f"JPEG 的文件头和立方体均为 {width}×{height}×{bands}，与 GDAL 解码和 Linux 对照的 {width*height*bands:,} 个波段像元全部相同。")
    if 'CHECK-equalizer' in tests:
        proof=tests['CHECK-equalizer']['details']
        products=proof['observed']['products']
        valid=sum(img['valid']for img in products)
        nulls=sum(img['null']for img in products)
        error=max(proof['comparison']['maximum_absolute'])
        lines.extend(["三幅 THEMIS 影像每个波段仅有两组有效重叠，不指定固定影像时按预期拒绝求解。",
            f"另用六幅 KAGUYA 影像和六组有效重叠测试匀色，90 个校正系数的最大绝对差为 {error:.3g}。",
            f"分步计算、一次计算、独立公式和 Linux 结果逐像元一致，含 {valid:,} 个有效值和 {nulls:,} 个空值。"])
    return lines
