"""Check isisexport's XML against the BSQ product and record legacy template limitations.
Only generated metadata verified against the actual sibling may be canonicalized.
"""
import hashlib,re,xml.etree.ElementTree as ET
from pathlib import Path

LABELS={'label.xml','product.xml','cassis.xml'}
EXTRA='cassis-bsq.xml'

def inspect(path):
    xml=ET.parse(path)
    product=path.with_suffix('.cub')
    if product.is_symlink() or not product.is_file():raise ValueError('Missing isisexport cube')
    body=product.read_bytes()
    core=body[:4096].split(b'End_Object',1)[0]
    def field(key):
        match=re.search(rb'(?m)^\s*'+key+rb'\s*=\s*(\w+)\s*$',core)
        if not match:raise ValueError('Missing output cube field '+key.decode())
        return match[1]
    samples,lines,bands=(int(field(x)) for x in (b'Samples',b'Lines',b'Bands'))
    offset=int(field(b'StartByte'))-1
    length=samples*lines*bands*4
    if (field(b'Format')!=b'BandSequential' or field(b'Type')!=b'Real' or field(b'ByteOrder')!=b'Lsb'
        or min(samples,lines,offset)<1 or bands!=1 or offset+length>len(body)):raise ValueError('Wrong export BSQ layout')
    area=xml.find('.//{*}File_Area_Observational')
    files=area.findall('{*}File')
    images=area.findall('{*}Array_2D_Image')
    if len(files)!=1 or len(images)!=1:raise ValueError('Wrong number of files or 2D arrays')
    file,arr=files[0],images[0]
    name=file.findtext('{*}file_name')
    size=file.findtext('{*}file_size')
    checksum=file.findtext('{*}md5_checksum')
    axes=arr.findall('{*}Axis_Array')
    dims={x.findtext('{*}axis_name'):int(x.findtext('{*}elements')) for x in axes}
    result=dict(name=product.name,declared=name,samples=samples,lines=lines,offset=offset,bytes=len(body),
                sha256=hashlib.sha256(body).hexdigest(),image_sha256=hashlib.sha256(body[offset:offset+length]).hexdigest())
    if len(axes)!=2 or arr.findtext('{*}axes')!='2' or set(dims)!={'Sample','Line'}:
        raise ValueError('Wrong set of output dimensions')
    result.update(declared_samples=dims['Sample'],declared_lines=dims['Line'])
    if path.name=='cassis.xml' and name and name.endswith('.img'):
        # The stock TGOCaSSIS.tpl refers to the instrument archive name plus
        # .img. Preserve this upstream behavior and flag the absent linkage.
        if (not name or not name.endswith('.img') or size is not None or checksum is not None
            or arr.find('{*}offset')is not None):raise ValueError('Unexpected CaSSIS archive reference')
        result.update(status='LEGACY_REFERENCE')
    else:
        digest=hashlib.md5(body,usedforsecurity=False).hexdigest()
        if (name!=product.name or int(size)!=len(body) or checksum.lower()!=digest or
                int(arr.findtext('{*}offset'))!=offset or int(area.findtext('{*}Header/{*}object_length'))!=offset
                or int(area.findtext('{*}Header/{*}offset'))!=0):raise ValueError('XML does not address the output cube')
        result.update(status='VERIFIED',md5=digest)
    validate(path.name,result)
    return result

def validate(name,data):
    if (name not in LABELS|{EXTRA} or data['name']!=Path(name).with_suffix('.cub').name or
        any(type(data[k])is not int or data[k]<1 for k in ('offset','samples','lines','bytes')) or
        data['offset']+data['samples']*data['lines']*4>data['bytes'] or
        any(not re.fullmatch('[a-f0-9]{64}',data[k])for k in ('sha256','image_sha256'))):
        raise ValueError('Invalid export companion')
    if name=='cassis.xml' and data['status']=='LEGACY_REFERENCE':
        if (data['status']!='LEGACY_REFERENCE' or
            (data['declared_samples'],data['declared_lines'])!=(2048,256) or not re.fullmatch(r'CAS-[a-zA-Z0-9._-]+\.img',data['declared'])
            or 'md5'in data):raise ValueError('Wrong CaSSIS template verdict')
    elif (data['declared_samples'],data['declared_lines'])!=(data['samples'],data['lines']):
        raise ValueError('Array dimensions disagree with the output cube')
    elif data['status']!='VERIFIED' or data['declared']!=data['name'] or not re.fullmatch('[a-f0-9]{32}',data['md5']):
        raise ValueError('Missing XML checksum verification')

def canonical(name,body,data):
    validate(name,data)
    if data['status']=='VERIFIED':
        for key,value in [('file_size',str(data['bytes'])),('md5_checksum',data['md5'])]:
            body,n=re.subn('(<'+key+r'(?: unit="byte")?>)'+re.escape(value)+'(</'+key+'>)',r'\1@verified@\2',body)
            if n!=1:raise ValueError('Unverified XML digest or size')
        body,n=re.subn(r'(?<=<creation_date_time>)\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ(?=</creation_date_time>)','@created@',body)
        if n!=1:raise ValueError('Wrong XML creation timestamp')
    return body
