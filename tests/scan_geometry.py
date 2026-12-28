"""Independent checks on LRO NAC geometry. No kernels from the cube label are loaded."""
from pathlib import Path
import hashlib,math,re,struct,threading
lock=threading.Lock()
def val(s,k):
    m=re.search(r'(?im)^\s*'+k+r'\s*=\s*([-+0-9.eE]+)',s)
    if not m:raise ValueError('Missing '+k)
    return float(m.group(1))
def tables(file):
    indices={}
    with file.open('rb') as f:
        text=f.read(65536).split(b'\0')[0].decode('latin-1')
        for body in re.findall(r'(?ms)^Object = Table\r?\n(.*?)^End_Object',text):
            k=re.search(r'Name\s*=\s*(\w+)',body)[1]
            if k not in ('InstrumentPointing','InstrumentPosition','SunPosition','BodyRotation'):continue
            offset,length,rows=[int(val(body,v)) for v in ('StartByte','Bytes','Records')]
            if k in indices or offset<65537 or not 0<length<64*2**20 or rows<2:raise ValueError('Malformed SPICE table')
            f.seek(offset-1)
            data=f.read(length)
            if len(data)!=length:raise ValueError('Incomplete SPICE table')
            indices[k]=hashlib.sha256(data).hexdigest()
            if k=='InstrumentPosition':
                start=val(body,'SpkTableStartTime')
                end=val(body,'SpkTableEndTime')
                n=int(val(body,'SpkTableOriginalSize'))
                if length!=rows*56 or 'ByteOrder' not in body or 'Lsb' not in body:raise ValueError('Unexpected LRO state layout')
                states=list(struct.iter_unpack('<7d',data))
    if len(indices)!=4 or not re.search(r'(?im)^\s*Source\s*=\s*ale\s*$',text):raise ValueError('Expected four ALE camera tables')
    if int(val(text,'AlphaLines') if 'AlphaLines' in text else val(text,'Lines'))+1!=n:
        raise ValueError('LROC ephemeris was not computed for the complete parent image')
    if not math.isclose(states[0][-1],start,abs_tol=1e-5,rel_tol=0) or not math.isclose(states[-1][-1],end,abs_tol=1e-5,rel_tol=0):
        raise ValueError('Incorrect first or last SPK time')
    return text,indices,states,start,end,n
def verify(folder,env,config):
    label,indices,states,start,end,n=tables(folder/config['crop'])
    pt=(folder/config['point']).read_text(encoding='utf8')
    if not start<val(pt,'EphemerisTime')<end:raise ValueError('Image epoch is outside the ephemeris cache')
    if any(a[-1]>=b[-1] for a,b in zip(states,states[1:])):raise ValueError('Non-monotonic SPK table')
    # Direct CSPICE states at every stored epoch. 1 mm position and
    # 0.1 mm/s velocity are limits on this independent check only.
    with lock:
        import spiceypy as spice
        bsp=(Path(env['ISISDATA'])/'lro/kernels/spk/lrorg_2011348_2012077_v01.bsp').as_posix()
        spice.furnsh(bsp)
        try:
            for sample in states:
                actual=spice.spkezr('-85',sample[-1],'J2000','NONE','301')[0]
                if any(not math.isclose(value,truth,abs_tol=1e-6 if j<3 else 1e-7,rel_tol=0)
                       for j,(value,truth) in enumerate(zip(sample[:6],actual))):
                    raise ValueError('Instrument state disagrees with the independent spacecraft ephemeris')
        finally:spice.unload(bsp)
    result={'start':start,'end':end,'original_samples':n,'verified_records':len(states),'states_checked':True}
    if 'full' in config:
        full,control,*_=tables(folder/config['full'])
        if indices!=control:raise ValueError('Parent and cropped product SPICE tables differ')
        base=(folder/config['control']).read_text(encoding='utf8')
        fields=['PlanetocentricLatitude','PositiveEast360Longitude','NorthAzimuth','EphemerisTime','LocalRadius']
        for k in fields:
            if not math.isclose(val(base,k),val(pt,k),rel_tol=0,abs_tol=1e-6):raise ValueError('Parent/crop mismatch '+k)
        for axis in ('Sample','Line'):
            lo,hi=val(label,'AlphaStarting'+axis),val(label,'AlphaEnding'+axis)
            expected=lo+(val(pt,axis)-0.5)*(hi-lo)/val(label,'Beta'+axis+'s')
            if abs(val(base,axis)-expected)>1e-8:raise ValueError('Unexpected parent '+axis)
        result.update(matching_tables=sorted(indices),matching_coordinates=fields)
    return result
