"""Describe WKB equality failures without changing upstream GoogleTest verdicts."""
import hashlib,json,re,struct

STEREO='Isisminer.IsisminerTestStereoPair2'
def ring(wkb):
    data=bytes.fromhex(wkb)
    if len(data)<77 or len(data)>2**20:raise ValueError('Unexpected WKB size')
    endian,shape,count,length=struct.unpack('<BIII',data[:13])
    if (endian,shape,count)!=(1,3,1) or length<4 or len(data)!=13+16*length:
        raise ValueError('Expected one little-endian 2D exterior ring')
    if data[13:29]!=data[-16:]:raise ValueError('Open exterior')
    return data[13:-16]

def difference(text):
    parts=re.findall(r'Which is:\s*"([A-Fa-f0-9]{154,})"',text)
    if len(parts)!=2:raise ValueError('Not a pair of hexadecimal geometries')
    output,reference=map(ring,parts)
    if len(output)!=len(reference):raise ValueError('Different point counts')
    # Compare all 16 raw bytes per point, including the signs of zero. A
    # reversed orientation, different hole, or even a one-bit change fails.
    doubled=output+output
    shift=doubled.find(reference)
    while shift!=-1 and shift%16:shift=doubled.find(reference,shift+1)
    if shift<0:raise ValueError('A coordinate or the traversal order changed')
    return {'vertices':len(output)//16,'rotation':shift//16,
            'wine_or_windows':hashlib.sha256(bytes.fromhex(parts[0])).hexdigest(),
            'upstream':hashlib.sha256(bytes.fromhex(parts[1])).hexdigest()}

def analyze(report):
    failures=[]
    for suite in report['testsuites']:
        for test in suite['testsuite']:
            if suite['name']+'.'+test['name']==STEREO:failures.extend(test.get('failures',[]))
    if not failures:return None
    same=[]
    different=[]
    for index,item in enumerate(failures):
        try:same.append(dict(index=index,**difference(item['failure'])))
        except (ValueError,KeyError) as exc:different.append(dict(index=index,reason=str(exc)))
    return dict(assertions=len(failures),cyclic_only=len(same),others=len(different),
                identical_ordered_vertices=sum(row['vertices'] for row in same),rings=same,other_issues=different,
                method='Compare WKB single-ring polygons, excluding only the closed duplicate endpoint. Require identical coordinate bytes and winding, permitting a cyclic change of the starting point. Preserve every original equality failure.')

def annotate(row,file):
    if row.get('cpp',{}).get(STEREO)!='FAIL':return
    try:
        result=analyze(json.loads(file.read_bytes()))
        if result:row['details']={'wkb':result}
    except (OSError,ValueError,KeyError,TypeError) as exc:
        row['details']={'wkb_error':str(exc)[:160]}

def simple_polygon(line):
    """Only a single closed exterior in the exact MULTIPOLYGON test format."""
    match=re.fullmatch(r'MULTIPOLYGON\s*\(\(\(([^()]{1,32000})\)\)\)',line)
    if not match:raise ValueError('Unexpected shape')
    xy=[p.split() for p in match[1].split(',')]
    if not 4<=len(xy)<=1024 or xy[0]!=xy[-1]:raise ValueError('Unclosed ring')
    if any(len(v)!=2 or not all(re.fullmatch(r'[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?',a)
                               for a in v) for v in xy):raise ValueError('Invalid coordinates')
    return xy[:-1]

def overlap_diagnostic(reference,actual):
    # No reordering of polygons, holes, serial numbers or winding. Identical
    # printed ordinates are required even if numerically within tolerance.
    def split(text):return [v.strip() for v in text.splitlines() if v.strip()]
    one,two=split(reference),split(actual)
    if len(one)!=len(two):return None
    checked=rotated=vertices=0
    for orig,observed in zip(one,two):
        if not orig.startswith('MULTIPOLYGON'):
            if orig!=observed:return None
            continue
        try:
            left=simple_polygon(orig)
            right=simple_polygon(observed)
        except ValueError:return None
        if len(left)!=len(right):return None
        if left!=right:
            if not any(right[i:]+right[:i]==left for i,pt in enumerate(right) if pt==left[0]):return None
            rotated+=1
        vertices+=len(left)
        checked+=1
    if not rotated:return None
    return dict(rings=checked,rotated=rotated,vertices=vertices,method='Exact printed XY, winding and nonempty non-geometry lines. Allow only a cyclic change of ring start.')

def explain_class(key,record,linux,observed):
    if record.get('status')!='REVIEW' or record.get('exit')!=0:return
    info=record['details']
    if key=='ImageOverlapSet':
        diagnosis=overlap_diagnostic(linux,observed)
        if diagnosis:info['wkt']=diagnosis
    elif key=='UpturnedEllipsoidTransverseAzimuthal':
        # Keep the upstream and Linux signed-value comparisons intact. Check
        # the whole output including excluded fields, whitespace and labels.
        cross=info.get('cross',{})
        delta=cross.get('first',{})
        if (cross.get('errors')==1 and delta.get('expected')=='-180.00000'
            and delta.get('observed')=='180.00000'):
            target,number=re.subn(r'(?m)^(Longitude:[ \t]+)-180\.00000$',r'\g<1>180.00000',linux)
            if (number==1 and target==observed and
                hashlib.sha256(target.encode()).hexdigest()==info.get('output')==info.get('normalized') and
                hashlib.sha256(linux.encode()).hexdigest()==info.get('linux_sha256')):
                info['same_meridian']=True
    elif key=='DatabaseFactory':
        one=linux.splitlines()
        two=observed.splitlines()
        if (len(one)==len(two) and [(a,b) for a,b in zip(one,two) if a!=b]==[
                ('Driver available [mysql]: 0','Driver available [mysql]: 1')]):
            info['extra_driver']='mysql'
