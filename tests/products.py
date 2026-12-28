"""Cross-platform content checks for non-raster ISIS products."""
import collections,hashlib,json,math,re
import xml.etree.ElementTree as ET

def hash_text(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()

def json_data(data):
    # Sample complete geodetic observations, including both image coordinates
    # and their ground position, in stable point-id order.
    if isinstance(data,dict) and isinstance(data.get('points'),list):
        points=sorted(data['points'],key=lambda p:p.get('id',''))
        result={'points':len(points),'measures':sum(len(p.get('measures',())) for p in points),
                'ids':hash_text('\n'.join(p.get('id','') for p in points))}
        if points:
            for i in sorted({0,len(points)//4,len(points)//2,3*len(points)//4,len(points)-1}):
                p=points[i]
                row={k:p[k] for k in ['id','latitude','longitude','radius','range','sigmaRange','time'] if k in p}
                row['measures']=[{k:r[k] for k in ('sample','line','serialNumber') if k in r} for r in p.get('measures',())]
                result[str(i)]=row
        return result
    if isinstance(data,dict):return {'keys':sorted(data.keys())[:60],'total':len(data)}
    return {'type':type(data).__name__,'size':len(data) if isinstance(data,list) else 1}

def cnet_rows(text):
    import csv
    import io
    rows=list(csv.reader(io.StringIO(text)))
    columns=rows[0]
    if columns[:4]!=['ControlPointId','PointType','ChooserName','DateTime'] or columns.count('Filename')!=1:
        raise ValueError('Unexpected cnettable format')
    data=[]
    for line in rows[1:]:
        if not line:continue
        if line==columns or len(line)!=len(columns):raise ValueError('Bad cnettable header or row')
        # An unset control-point date is stamped at run time. Keep the second
        # DateTime column, which holds the original measure epoch.
        if line[2]=='cnettable' and re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d',line[3]):
            line[3]='<runtime>'
        for i,k in enumerate(columns):
            if k in ['Filename','AprioriSurfacePointSourceFile','AprioriRadiusSourceFile']:
                line[i]=line[i].replace('\\','/').split('/')[-1]
            elif i>3 and re.fullmatch(r'[-+]?(\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?',line[i]):
                value=float(line[i])
                if math.isfinite(value):line[i]=value
        data.append(line)
    return {'header':columns,'rows':len(data),'records':data}

def inventory_csv(path):
    """Compare the complete LRO inventory independent of drive, file times and iteration order."""
    import csv
    def relative(s):
        _,marker,tail=s.replace('\\','/').rpartition('/lro/')
        if not marker or any(k in ('','.','..') for k in tail.split('/')):
            raise ValueError('Inventory path is outside lro')
        return 'lro/'+tail
    entries={}
    with path.open('r',encoding='utf-8-sig',newline='') as f:
        rows=csv.reader(f,strict=True)
        header=next(rows)
        if header!='filespec,filepath,exists,file,symlink,target,created,createdet,modified,modifiedet,size'.split(','):
            raise ValueError('Unexpected isisdataeval CSV header')
        for row in rows:
            if len(row)!=len(header):raise ValueError('Malformed inventory row')
            key=relative(row[0])
            if key in entries:raise ValueError('Duplicate inventory key '+key)
            if not all(row[i]=='null' or math.isfinite(float(row[i])) for i in [7,9]) or int(row[10])<0:
                raise ValueError('Invalid inventory timestamps or file size')
            entries[key]=[relative(row[1]),row[2],relative(row[3]),row[4],relative(row[5]),int(row[10])]
    if not entries:raise ValueError('Empty file inventory')
    return {'rows':len(entries),'bytes':sum(row[-1] for row in entries.values()),
            'inventory_sha256':hash_text(json.dumps(entries,sort_keys=True,separators=(',',':')))}

def gml_geometry(source):
    """Check every vertex. A repeated neighbouring point adds a zero-length edge.
    Retain edge order, orientation, closures, total vertex counts and label text.
    """
    root=ET.fromstring(source)
    ns='{http://www.opengis.net/gml}'
    rings=[]
    for ring in root.iter(ns+'LinearRing'):
        node=ring.find(ns+'coordinates')
        if node is None or not node.text:raise ValueError('No GML coordinates')
        points=[]
        raw=node.text.split()
        for pair in raw:
            pt=[float(s) for s in pair.split(',')]
            if len(pt)!=2 or not all(math.isfinite(n) for n in pt):
                raise ValueError('Invalid GML coordinates')
            if not points or pt!=points[-1]:points.append(pt)
        if len(points)<4 or points[0]!=points[-1]:raise ValueError('Unclosed GML ring')
        rings.append(dict(serialized=len(raw),coordinates=points))
    if not rings:raise ValueError('No GML linear rings')
    bounds=[[float(p.findtext(ns+'X')),float(p.findtext(ns+'Y'))] for p in root.iter(ns+'coord')]
    if len(bounds)!=2 or not all(math.isfinite(n) for point in bounds for n in point):
        raise ValueError('Invalid GML envelope')
    return dict(tags=[e.tag for e in root.iter()],ids=[e.text or '' for e in root.iter() if e.tag.endswith('}ID')],
                rings=rings,bounds=bounds)

def content(path):
    if path.name.lower()=='files.csv':
        with path.open('rb') as stream:
            if stream.read(80).startswith(b'filespec,filepath,exists,file,symlink,target,'):
                return inventory_csv(path)
    suffix=path.suffix.lower()
    binary={'.bc','.bsp','.bds','.raw','.dat','.img','.imq','.cub','.tif','.tiff','.png','.jpg','.fits','.qub'}
    size=path.stat().st_size
    with path.open('rb') as stream:
        prefix=stream.read(4*1024**2)
        if suffix in binary:
            result={'bytes':size}
            if suffix not in ('.cub','.bc','.bsp','.bds') and size:
                # Avoid file creation timestamps commonly found in binary headers.
                start=min(size//2,65536)
                stream.seek(start)
                result['payload']=hashlib.sha256(stream.read(131072)).hexdigest()
            return result
    text=prefix.decode('utf8','replace').replace('\r\n','\n').replace('\r','\n')
    if path.name.lower()=='cnetstats.txt' and text.startswith('ControlPointId,'):return cnet_rows(text)
    if suffix=='.gml':return {'gml':gml_geometry(path.read_bytes())}
    if suffix=='.json' and len(prefix)==size:
        try:return {'json':json_data(json.loads(text))}
        except (ValueError,TypeError,KeyError):pass
    if suffix in ('.gml','.xml','.xsd') or text.strip().startswith('<?xml'):
        try:
            root=ET.fromstring(prefix)
            tags=collections.Counter()
            values=[]
            for node in root.iter():
                name=node.tag.rsplit('}',1)[-1]
                tags[name]+=1
                if name=='pack':values.append(node.attrib.get('name',''))
                if name in ('coordinates','posList','pos') and node.text and len(values)<70:
                    for n in node.text.replace(',',' ').split()[:50]:
                        if re.fullmatch(r'[-+0-9.Ee]+',n) and math.isfinite(float(n)):values.append(float(n))
            result={'root':root.tag.rsplit('}',1)[-1],'tags':dict(sorted(tags.items())[:100])}
            if values:result['values']=values[:70]
            return result
        except (ValueError,ET.ParseError):pass
    if b'\x00' in prefix and suffix not in ('.net','.pvl'):
        return {'binary_bytes':size,'first16':prefix[:16].hex()}
    if suffix in ('.net','.pvl','.db','.lis','.lst'):
        text=text.split('\x00')[0]
        text=re.sub(r'-\n\s*','',text)
        struct=collections.Counter(re.findall(r'(?im)^\s*(?:Group|Object)\s*=\s*([a-z_0-9]+)',text))
        keys=re.findall(r'(?im)^\s*([a-z_0-9]+)\s*=',text)
        if keys:
            out={'blocks':dict(sorted(struct.items())[:80]),'keys':dict(sorted(collections.Counter(keys).items())[:100])}
            products=re.findall(r'(?im)^\s*(?:PointId|TargetName|SerialNumber|Results|Status|InstrumentId)\s*=\s*([^\n]+)',text)
            if products:out['identifiers']=hash_text('\n'.join(sorted(v.strip() for v in products)))
            return out
    rows=[r.strip() for r in text.splitlines() if r.strip()]
    # Directory names, clock values and file histories vary across test hosts.
    data=[r for r in rows if not re.match(r'(?i)(?:RunTime|Execution|Date|Version|Time|UserName|Host|Created|StartByte)\b',r)]
    if path.name.lower().endswith('bundleout.txt'):
        data=[r for r in data if not re.match(r'(?i)(?:Total|Error Propagation)\s+Elapsed Time\s*:',r)]
    nums=[]
    for row in data:
        if any(v in row for v in ('\\','/','T00:')):continue
        for token in re.split(r'[, \t=]+',row):
            if re.fullmatch(r'[+-]?(?:[0-9]+[.]?[0-9]*|[.][0-9]+)(?:[Ee][-+]?[0-9]+)?',token):
                v=float(token)
                if math.isfinite(v):nums.append(v)
        if len(nums)>=4000:break
    out={'rows':len(rows)} if size<=len(prefix) else {'sampled':True}
    if nums:
        out['samples']=[nums[round(i*(len(nums)-1)/min(len(nums)-1,40))] for i in range(min(len(nums),41))] if len(nums)>1 else nums
    elif data:
        # Long tabledump records can contain thousands of delimited values
        # without a path. Only try path normalization where a slash exists.
        simplified=[]
        for line in data:
            row=' '.join(line.replace('\\','/').split())
            if '/' in row:
                row=re.sub(r'([a-zA-Z]:)?(?:[^\s,]*/)+([^/,\s]+)',r'\2',row)
            simplified.append(row)
        out['text_sha256']=hash_text('\n'.join(simplified))
    if not rows:out['bytes']=size
    return out

def control_points(path,expected_measures=2):
    """All control points and measures, including subpixel residuals and identifiers."""
    text=path.read_text(encoding='utf8')
    points={}
    def field(body,name):
        key=re.search(r'(?im)^\s*'+name+r'\s*=\s*([^\r\n]+)',body)
        if not key:raise ValueError('Control network is missing '+name)
        return key[1].strip().strip('"')
    for item in re.findall(r'(?ims)^\s*Object\s*=\s*ControlPoint\s+(.*?)^\s*End_Object\b',text):
        key=field(item,'PointId')
        if key in points:raise ValueError('Duplicate point ID')
        measures=[]
        for block in re.findall(r'(?ims)^\s*Group\s*=\s*ControlMeasure\s+(.*?)^\s*End_Group\b',item):
            data={k:field(block,k) for k in ('SerialNumber','MeasureType')}
            for name in ('Sample','Line','SampleResidual','LineResidual','GoodnessOfFit'):
                if name in ('Sample','Line') or re.search(r'(?im)^\s*'+name+r'\s*=',block):
                    data[name]=float(field(block,name).split()[0])
            measures.append(data)
        if not measures or (expected_measures is not None and len(measures)!=expected_measures):
            raise ValueError('Unexpected number of control measures')
        if expected_measures is None:
            if len({m['SerialNumber'] for m in measures})!=len(measures):
                raise ValueError('Repeated serial number in control point')
            if not all(math.isfinite(x) for m in measures for x in m.values() if isinstance(x,float)):
                raise ValueError('Invalid measure coordinate')
        if expected_measures==1:
            for name in ('AprioriX','AprioriY','AprioriZ'):
                measures[0][name]=float(field(item,name).split()[0])
        points[key]=measures
    if not points:raise ValueError('Empty feature network')
    return points

def merge_events(path):
    """QHash and QSet traversal order is unspecified. Check each complete event."""
    import csv
    events={}
    with path.open(encoding='utf-8-sig',newline='') as stream:
        reader=csv.reader(stream,strict=True)
        if next(reader)!=['pointID','startNumMeasures','endNumMeasures','mergedIDs']:
            raise ValueError('Unexpected cnetcombinept log header')
        for key,start,end,merged in reader:
            names=sorted(merged.split())
            if not key or key in events or not names or len(set(names))!=len(names):
                raise ValueError('Invalid cnetcombinept merge entry')
            events[key]=[int(start),int(end),names]
    if not events:raise ValueError('Empty cnetcombinept log')
    return {'count':len(events),'events':dict(sorted(events.items()))}

def overlap_geometry(path):
    """Serial number sets followed by GEOS WKB multipolygons, including holes."""
    from osgeo import ogr
    lines=path.read_text(encoding='utf-8-sig').splitlines()
    if not lines or len(lines)%2:raise ValueError('Incomplete ISIS overlap list')
    data=[]
    for identifiers,wkb in zip(lines[0::2],lines[1::2]):
        serials=sorted(identifiers.split(','))
        if not all(serials) or len(set(serials))!=len(serials):
            raise ValueError('Missing or repeated image in overlap')
        blob=bytes.fromhex(wkb)
        shape=ogr.CreateGeometryFromWkb(blob)
        if not shape or shape.GetGeometryName()!='MULTIPOLYGON' or shape.IsEmpty():
            raise ValueError('Missing multipolygon in overlap')
        if shape.WkbSize()!=len(blob) or shape.GetCoordinateDimension()!=2:
            raise ValueError('Unexpected overlap geometry layout')
        polygons=[]
        for n in range(shape.GetGeometryCount()):
            poly=shape.GetGeometryRef(n)
            rings=[]
            for j in range(poly.GetGeometryCount()):
                ring=poly.GetGeometryRef(j)
                points=[[ring.GetX(i),ring.GetY(i)] for i in range(ring.GetPointCount())]
                if len(points)<4 or points[0]!=points[-1] or not all(math.isfinite(x) for pt in points for x in pt):
                    raise ValueError('Invalid ring in overlap polygon')
                # GEOS can start the same exterior at a different vertex.
                # Rotate the ring, preserving its winding and every edge.
                ringpoints=points[:-1]
                start=min(range(len(ringpoints)),key=ringpoints.__getitem__)
                rings.append(ringpoints[start:]+ringpoints[:start+1])
            if not rings:raise ValueError('Overlap has no exterior')
            polygons.append(rings)
        data.append(dict(serials=serials,polygons=polygons))
    return sorted(data,key=lambda row:row['serials'])
