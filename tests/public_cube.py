"""Reassemble a published tiled ISIS cube from its original label, padding,
ancillary blobs and the shared lossless raw pixel stream. Check original SHA-256
before opening it in cubediff. Only known attached ISIS layouts are accepted.
"""
import hashlib,re,gzip,math
from pathlib import Path

def pixels_into(buffer,ref,data):
    import numpy as np
    label=bytes(buffer[:1024]).decode('latin1')
    if not label.startswith('Object = IsisCube') or '^Core' in label:raise ValueError('Expected attached ISIS3')
    def value(key):
        m=re.search(r'(?m)^[ \t]*'+key+r'[ \t]*=[ \t]*([^ \r\n\t]+)',label)
        if not m:raise ValueError('Missing core key '+key)
        return m[1]
    nx,ny,nb=[int(value(k)) for k in ('Samples','Lines','Bands')]
    tx,ty=[int(value(k)) for k in ('TileSamples','TileLines')]
    spec=ref['pixels']
    expected={'UnsignedByte':'|u1','SignedWord':'<i2','UnsignedWord':'<u2','UnsignedInteger':'<u4','Real':'<f4'}
    name=expected[value('Type')]
    if (value('Format')!='Tile' or int(value('StartByte'))!=65537 or value('ByteOrder') not in ('Lsb','Msb')
        or min(nx,ny,nb,tx,ty)<1 or [nx,ny,nb]!=ref['geometry']['shape'] or spec['types']!=[name]*nb
        or nx*ny*nb!=spec['samples']):raise ValueError('Unexpected public cube format')
    # Use integer views even for floating point payloads to preserve every bit.
    width=int(name[-1])
    rows,cols=(ny+ty-1)//ty,(nx+tx-1)//tx
    kind='u'+str(width)
    if 65536+nb*rows*cols*tx*ty*width>len(buffer) or len(buffer)>128*2**20:
        raise ValueError('Invalid public core extent')
    dtype=('>' if value('ByteOrder')=='Msb'else '<')+kind
    tiles=np.ndarray((nb,rows,cols,ty,tx),dtype=dtype,buffer=buffer,offset=65536)
    image=tiles.transpose(0,1,3,2,4).reshape(nb,rows*ty,cols*tx)
    core=image[:,:ny,:nx]
    if data is None:core[:]=0
    else:
        if len(data)!=nx*ny*nb*width:raise ValueError('Bad published pixel length')
        core[:]=np.frombuffer(data,dtype='<'+kind).reshape(nb,ny,nx)
    tiles[:]=image.reshape(nb,rows,ty,cols,tx).transpose(0,1,3,2,4)

def reconstruct(archive,ref,blobs):
    from pixels import blob
    sha=ref['file_sha256']
    if not re.fullmatch('[a-f0-9]{64}',sha):raise ValueError('Invalid file key')
    entry=archive.getinfo(sha+'.template')
    if not 65536<entry.file_size<=128*2**20:raise ValueError('Template too large')
    buf=bytearray(archive.read(entry))
    key=ref['pixels']['sha256']
    with gzip.open(blob(blobs,key),'rb')as f:
        pixels=f.read(len(buf)+1)
    if hashlib.sha256(pixels).hexdigest()!=key:raise ValueError('Damaged public sample stream')
    pixels_into(buf,ref,pixels)
    if hashlib.sha256(buf).hexdigest()!=sha:raise ValueError('Reconstructed public cube differs')
    return buf

def parse_report(text):
    def get(key):
        m=re.search(r'(?im)^[ \t]*'+key+r'[ \t]*=[ \t]*([^ \r\n\t]+)',text)
        if not m:raise ValueError('Incomplete cubediff report '+key)
        return m[1].strip('"')
    value=get('Compare')
    if value=='Identical':return dict(status='IDENTICAL',valid=0,special=0,max_dn=0.)
    if value!='Different':raise ValueError('Unknown cubediff outcome')
    return dict(status='DIFFERENT',valid=int(get('ValidPixelDifferences')),special=int(get('SpecialPixelDifferences')),
                max_dn=float(get('MaximumDifference')),first=[int(get(k)) for k in ('Sample','Line','Band')])

def compare_file(folder,env,log,archive,ref,name,blobs,same_shape):
    from driver import run_process,WIN,below
    import tempfile
    actual=below(folder,name)
    if not actual.is_file():return dict(status='NO_RESULT')
    with tempfile.TemporaryDirectory(prefix='usgs-',dir=folder,ignore_cleanup_errors=True)as d:
        work=Path(d)
        file=work/'published.cub'
        file.write_bytes(reconstruct(archive,ref,blobs))
        report=work/'diff.txt'
        tolerance=ref['tolerance']['value']
        cmd=[str(Path(env['ISISROOT'])/'bin'/('cubediff.exe'if WIN else 'cubediff')),
             'from='+file.relative_to(folder).as_posix(),'from2='+name,
             'to='+report.relative_to(folder).as_posix(),'tolerance='+tolerance]
        job=run_process(cmd,folder,env,300)
        text=report.read_text(encoding='utf8',errors='replace') if report.is_file()else ''
        if log:
            with log.open('a',encoding='utf8',newline='\n')as f:
                f.write('\nSupplemental cubediff '+name+' tolerance='+tolerance+'\n')
                f.write(job['text'][-3000:]+'\n'+text[-3000:]+'\n')
        if job['exit'] or not text:
            mismatch=(not same_shape and job['exit'] in (1,2,3) and
                      re.search(r'(?i)(?:dimension|same (?:size|number)|match|samples|lines|bands)',job['text']))
            result=dict(status='GRID_MISMATCH' if mismatch else 'ERROR')
        else:result=parse_report(text)
        return dict(result,exit=job['exit'],seconds=job['seconds'],tolerance=tolerance)

def validate(ref,value,shape):
    status=value['status']
    if status=='NO_RESULT':return
    if ref['tolerance']['value']!=value['tolerance']:raise ValueError('Wrong cubediff tolerance')
    if status=='GRID_MISMATCH':
        if shape or value['exit'] not in (1,2,3):raise ValueError('Inconsistent grid mismatch')
        return
    if status=='ERROR':
        if not isinstance(value['exit'],int):raise ValueError('Missing cubediff status')
        return
    if status not in ('IDENTICAL','DIFFERENT') or value['exit']!=0:raise ValueError('Bad cubediff result')
    n=value['valid']+value['special']
    if (min(value['valid'],value['special'])<0 or n>ref['pixels']['samples'] or
        not math.isfinite(value['max_dn']) or value['max_dn']<0 or (n==0)!=(status=='IDENTICAL')):
        raise ValueError('Inconsistent cubediff counts')
    if n and (len(value['first'])!=3 or any(not 1<=i<=limit for i,limit in zip(value['first'],ref['geometry']['shape']))):
        raise ValueError('Invalid cubediff coordinates')
