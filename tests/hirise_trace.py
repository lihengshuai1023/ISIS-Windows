"""Record the first pass in the disposable test workspace, independently of acceptance."""
import math,re
from package_identity import filehash

files=['first4-5.flat','first5-6.flat']
parts=['noproj.files.lis%d.cub'%i for i in range(1,4)]
line_spacing=(584,-600)
def one(text,expression):
    v=re.findall(expression,text,re.M)
    if len(v)!=1:raise ValueError('Expected one '+expression)
    return v[0]

def flat(path):
    text=path.read_text(encoding='utf8')
    n,trials=map(int,one(text,r'Total Registers:\s*(\d+) of (\d+)'))
    rates=[float(v)for v in re.findall(r'LineRate:\s*([\d.]+)',text)]
    if rates!=[0.00009550]*2 or trials!=25:raise ValueError('Check line time or registration grid')
    offsets=[float(one(text,r'Average '+k+r' Offset:\s*([+\-\d.]+)'))for k in ('Sample','Line')]
    fields=[x.split()for x in text.splitlines()if x.strip() and not x.lstrip().startswith('#')]
    if fields[0][:9]!=['FromTime','FromSamp','FromLine','MatchTime','MatchSamp','MatchLine','RegSamp','RegLine','RegCorr']:
        raise ValueError('Unexpected registration table')
    values=[[float(v)for v in row[:9]]for row in fields[1:]]
    rows={str(int(v[2])):v for v in values}
    if len(rows)!=n or n!=len(values) or any(len(v)!=9 for v in rows.values()):raise ValueError('Incomplete measurements')
    for j in (0,1):
        mean=math.fsum(x[1+j]-x[6+j]for x in values)/n
        # Column values and averages were independently rounded to 4 decimals.
        if abs(mean-offsets[j])>1.01e-4:raise ValueError('Misinterpreted offsets')
    return dict(registered=n,candidates=trials,seconds_per_line=rates[0],offset=offsets,
                rows=rows,sha256=filehash(path))

def orientation(tables,log):
    rate=tables[0]['seconds_per_line']
    pitch=math.fsum(1.e-6*t['offset'][1]/(k*rate)/len(tables) for k,t in zip(line_spacing,tables))
    yaw=math.fsum(math.atan(t['offset'][0]/k)/len(tables)for k,t in zip(line_spacing,tables))
    text=log.read_text(encoding='utf8',errors='replace')
    pair=[float(one(text,r'^[ \t]*'+key+r'[ \t]*=[ \t]*([-+\deE.]+)'))for key in ('PITCHRATE','YAW')]
    if any(not math.isclose(x,y,rel_tol=2e-13,abs_tol=1.e-18)for x,y in zip(pair,(pitch,yaw))):
        raise ValueError('Recomputed pointing differs from appjit parameters')
    return dict(line_spacings=list(line_spacing),pitch_radians_per_second=pitch,yaw_radians=yaw,
                appjit_pitch_and_yaw=pair)

def change(a,b):
    rows1=a['rows']
    rows2=b['rows']
    if rows1.keys()!=rows2.keys():raise ValueError('Different registration locations')
    values=[]
    for key0,v in rows1.items():
        w=rows2[key0]
        if v[1:3]!=w[1:3] or v[4:6]!=w[4:6]:raise ValueError('Chip centers moved')
        ds=w[6]-v[6]
        dl=w[7]-v[7]
        if ds or dl:values.append(dict(line=int(key0),sample_change=ds,line_change=dl))
    return sorted(values,key=lambda x:-math.hypot(x['sample_change'],x['line_change']))

def read_chips(folder,row):
    from osgeo import gdal
    gdal.UseExceptions()
    out=[]
    for filename,width,height,u,v in [(parts[1],17,70,row[1],row[2]),(parts[2],9,45,row[4],row[5])]:
        ds=gdal.Open(str(folder/filename),gdal.GA_ReadOnly)
        band=ds.GetRasterBand(1)
        if (ds.RasterCount!=1 or band.DataType!=gdal.GDT_Int16 or band.GetScale()<=0
            or int(u)!=u or int(v)!=v):raise ValueError('Check the registration encoding or center')
        col=int(u)-1-(width-1)//2
        line=int(v)-1-(height-1)//2
        data=band.ReadAsArray(col,line,width,height)
        if data.shape!=(height,width) or data.min()<-32752:raise ValueError('Special value in diagnostic chips')
        out.append(dict(file=filename,top_left=[col+1,line+1],offset=band.GetOffset(),scale=band.GetScale(),
                        encoded_samples=data.tolist()))
        band=ds=None
    return out

def recalculate(chips,row):
    """Pearson correlation is invariant to the two positive affine DN scales."""
    search,pattern=[d['encoded_samples']for d in chips]
    if [len(search),len(search[0]),len(pattern),len(pattern[0])]!=[70,17,45,9]:raise ValueError('Different chip dimensions')
    def standardize(values):
        values=list(values)
        mean=math.fsum(values)/len(values)
        x=[v-mean for v in values]
        norm=math.hypot(*x)
        return [v/norm for v in x]
    target=standardize(v for r in pattern for v in r)
    def score(y,x):
        samples=standardize(v for r in search[y:y+45]for v in r[x:x+9])
        return math.fsum(u*v for u,v in zip(target,samples,strict=True))
    field={(x,y):score(y,x)for x in range(9)for y in range(26)}
    bx,by=max(field,key=field.get)
    peak=field[bx,by]
    edge=max([0.]+[field[bx+x,by+y]for x in range(-2,3)for y in range(-2,3)
                   if max(abs(x),abs(y))==2 and (bx+x,by+y)in field])
    limit=edge+.2*(peak-edge)
    selected=set()
    queue=[(bx,by)]
    while queue:
        pos=queue.pop()
        if pos in selected or field.get(pos,-1)<limit:continue
        selected.add(pos)
        x,y=pos
        queue.extend(((x+1,y),(x-1,y),(x,y+1),(x,y-1)))
    if not selected:raise ValueError('Empty centroid')
    x0,y0=chips[0]['top_left']
    origin=[x0+4,y0+22]
    xy=[math.fsum(point[i]*field[point]for point in selected)/math.fsum(field[p]for p in selected)+origin[i]for i in (0,1)]
    if abs(peak-row[8])>5.1e-7 or any(abs(x-y)>5.1e-5 for x,y in zip(xy,row[6:8])):
        raise ValueError('Could not reproduce reported correlation and position')
    mask={(x-bx,y-by):value for (x,y),value in field.items()if abs(x-bx)<=2 and abs(y-by)<=2}
    return dict(best=[bx+origin[0],by+origin[1]],peak=peak,edge_max=edge,centroid_threshold=limit,
                candidate_score=mask[1,1],margin=mask[1,1]-limit,selected=len(selected),
                cells=sorted([[x-bx,y-by]for x,y in selected]),weighted_position=xy,reported=row[6:9],
                surface=[[mask.get((x,y)) for x in range(-2,3)]for y in range(-2,3)])

def first_pass(folder,log):
    tables=[flat(folder/name)for name in files]
    row=tables[1]['rows']['986']
    chips=read_chips(folder,row)
    return dict(images={f:filehash(folder/f)for f in parts},tables=tables,
                appjit=orientation(tables,log),chips=chips,solution=recalculate(chips,row))

def capture(work):
    data={}
    for name in files+parts:
        found=list(work.rglob(name))
        if len(found)!=1:
            data.setdefault('missing_or_duplicate',[]).append(name)
            continue
        p=found[0]
        data.setdefault('paths',{})[name]=p.relative_to(work).as_posix()
        if name in files:data.setdefault('raw',{})[name]=p.read_text(encoding='utf8',errors='replace')[:65536]
    try:
        data['tables']=[flat(work/data['paths'][name])for name in files]
        folder=(work/data['paths'][parts[1]]).parent
        data['images']={name:filehash(work/data['paths'][name])for name in parts}
        row=data['tables'][1]['rows']['986']
        data['chips']=read_chips(folder,row)
        data['solution']=recalculate(data['chips'],row)
    except Exception as exc:
        data['chip_error']=str(exc)[:500]
    try:
        data['appjit']=orientation(data['tables'],work/'print.prt')
    except Exception as exc:
        data['orientation_error']=str(exc)[:500]
    return data

