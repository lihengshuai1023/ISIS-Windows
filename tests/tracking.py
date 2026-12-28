"""Read the single-band tiled UInt32 tracking cubes written by ISIS.

These three test products store source-image numbers, not intensities. GDAL
in the current distribution does not expose the IsisCube UnsignedInteger
type. Read just this attached layout. Validate source IDs against InputImages.
"""
from pathlib import Path
import math,re,struct
import numpy as np

def is_tracking(path):
    return Path(path).name.casefold().endswith('_tracking.cub')

def one(body,pattern):
    items=re.findall(pattern,body,re.M|re.S)
    if len(items)!=1:raise ValueError('Ambiguous or absent ISIS tracking label '+pattern[:38])
    return items[0]

def field(body,name):
    return one(body,r'^[ \t]*'+name+r'[ \t]*=[ \t]*([^ \r\n\t]+)')

def section(body,kind,name):
    return one(body,r'^[ \t]*'+kind+r'[ \t]*=[ \t]*'+name+r'[ \t]*\r?\n(.*?)^[ \t]*End_'+kind+r'\b')

class Tracking:
    def __init__(self,path):
        self.path=Path(path)
        with self.path.open('rb')as f:
            label=f.read(65536).split(b'\0')[0].decode('utf-8')
            if not label.startswith('Object = IsisCube') or '^Core' in label:raise ValueError('Expected attached ISIS cube')
            core=section(label,'Object','Core')
            pixels=section(core,'Group','Pixels')
            dims=section(core,'Group','Dimensions')
            if (field(pixels,'Type')!='UnsignedInteger' or field(pixels,'ByteOrder')!='Lsb' or
                    field(core,'Format')!='Tile' or field(dims,'Bands')!='1' or
                    float(field(pixels,'Base'))!=0 or float(field(pixels,'Multiplier'))!=1):
                raise ValueError('Expected a single UInt32 tracking band')
            nx,ny,tx,ty=map(int,[field(dims,'Samples'),field(dims,'Lines'),
                                   field(core,'TileSamples'),field(core,'TileLines')])
            if not (1<=tx<=nx<=100000 and 1<=ty<=ny<=100000 and nx*ny<=50000000):
                raise ValueError('Unexpected tracking image dimensions')
            self.start=int(field(core,'StartByte'))-1
            self.nx,self.ny,self.tx,self.ty=nx,ny,tx,ty
            self.columns=(nx+tx-1)//tx
            self.rows=(ny+ty-1)//ty
            size=self.rows*self.columns*ty*tx*4
            if self.start<65536 or self.start+size>self.path.stat().st_size:raise ValueError('Invalid core length')
            mp=section(label,'Group','Mapping')
            step=float(field(mp,'PixelResolution'))
            self.transform=[float(field(mp,'UpperLeftCornerX')),step,0.,float(field(mp,'UpperLeftCornerY')),0.,-step]
            self.axes=[float(field(mp,x))for x in ('EquatorialRadius','PolarRadius')]
            self.projection=field(mp,'ProjectionName')
            if step<=0 or any(not math.isfinite(v) for v in self.transform+self.axes):raise ValueError('Bad mapping')
            table=section(label,'Object','Table')
            if field(table.partition('Group')[0],'Name')!='InputImages' or field(table,'ByteOrder')!='Lsb':raise ValueError('Expected InputImages')
            groups=re.findall(r'^[ \t]*Group[ \t]*=[ \t]*Field\b(.*?)^[ \t]*End_Group\b',table,re.M|re.S)
            spec=[(field(g,'Name'),field(g,'Type'),int(field(g,'Size')))for g in groups]
            if ([row[:2] for row in spec]!=[('FileName','Text'),('SerialNumber','Text'),('PixelValue','Integer')]
                or spec[2][2]!=1 or any(not 0<n<=1024 for _,_,n in spec)):raise ValueError('InputImages schema')
            rec=struct.Struct('<%ds%dsI'%(spec[0][2],spec[1][2]))
            n=int(field(table,'Records'))
            offset=int(field(table,'StartByte'))-1
            if (not 0<n<=1024 or rec.size*n!=int(field(table,'Bytes')) or offset<self.start+size or
                offset+rec.size*n>self.path.stat().st_size):raise ValueError('InputImages length or position')
            f.seek(offset)
            self.sources=[]
            def clean(v):return v.split(b'\0')[0].decode('utf-8').rstrip()
            for i in range(n):
                name,serial,code=rec.unpack(f.read(rec.size))
                if code!=3+i or not clean(name) or not clean(serial):raise ValueError('Invalid tracking index')
                self.sources.append(dict(code=code,image=clean(name),serial=clean(serial)))

    def blocks(self):
        rowbytes=self.columns*self.ty*self.tx*4
        with self.path.open('rb')as f:
            f.seek(self.start)
            for j in range(self.rows):
                stripe=np.frombuffer(f.read(rowbytes),dtype='<u4').reshape(self.columns,self.ty,self.tx)
                row=j*self.ty
                data=stripe.transpose(1,0,2).reshape(self.ty,-1)[:self.ny-row,:self.nx]
                if np.any((data!=0)&((data<3)|(data>=3+len(self.sources)))):
                    raise ValueError('Tracking pixel without a matching source image')
                yield 1,row,np.ascontiguousarray(data)

    def raster(self):
        counts=np.zeros(len(self.sources)+3,dtype=np.int64)
        for _,_,stripe in self.blocks():
            counts+=np.bincount(stripe.ravel(),minlength=len(counts))
        if counts.sum()!=self.nx*self.ny:raise ValueError('Tracking sample count')
        return dict(shape=[self.nx,self.ny,1],geotransform=self.transform,
                    bands={'1':dict(type=4,count=int(counts[3:].sum()),background=int(counts[0]),
                                    per_image=counts[3:].tolist())})

    def radiometry(self):
        return dict(bands=[dict(end=1,profile=dict(type=4,scale=1.,offset=0.,nodata=0,unit='Source image ID'))],
                    projection=self.projection,axes=self.axes,metres_per_unit=1.,input_images=self.sources)
