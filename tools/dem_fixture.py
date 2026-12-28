"""A radius DEM for Mars, separate from the unmodified upstream DemCube test."""
from layout import out
import math, struct
from stage import update

def create(folder):
    # Retain the projection, byte order, offsets, table schema and dimensions of
    # the upstream fixture. Real pixels in ISIS carry absolute values on read.
    label=(folder/'crater.cub').read_bytes()[:65536]
    assert all(s in label for s in (b'Type       = Real',b'ByteOrder  = Lsb',
        b'StartByte   = 65537',b'StartByte = 105537',b'TileLines   = 100',
        b'TileSamples = 100',b'Name      = ShapeModelStatistics'))
    assert label.count(b'Base       = 3396000.0')==1
    label=label.replace(b'Base       = 3396000.0',b'Base       = 0.0000000')
    # Synthetic relief with a narrow ridge and a wide basin. Sampled in
    # quarter metres, exactly representable as IEEE float at the Mars radius.
    pixels=[]
    for y in range(100):
        for x in range(100):
            ridge=3600*math.exp(-0.5*(((x-64)/6)**2+((y-56)/18)**2))
            basin=1200*math.exp(-0.5*(((x-32)/12)**2+((y-43)/13)**2))
            pixels.append(3392000+round(4*(ridge-basin))/4)
    table=struct.pack('<dd',min(pixels)/1000,max(pixels)/1000)
    update(folder/'mars-radius.cub',label+struct.pack('<10000f',*pixels)+table)
    print('Mars radius, metres',min(pixels),max(pixels))
if __name__=='__main__':create(out/'samples/network')
