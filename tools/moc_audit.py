"""Independent check of the 480 x 480 public MGS MOC-WA camera trace.
Coordinates are in km, radii and differences in metres. The trace source is
validation/diagnostics/moc/camtest.cpp, separate from the production binary.
"""
from pathlib import Path
import argparse,hashlib,json
import numpy as np
from osgeo import gdal
gdal.UseExceptions()

def sha(path):
    with path.open('rb') as file:return hashlib.file_digest(file,'sha256').hexdigest()

def measure(dem,trace,product):
    ds=gdal.Open(str(dem))
    gt=ds.GetGeoTransform()
    if gt[2]!=0 or gt[4]!=0 or gt[1]!=463.0836 or gt[5]!=-gt[1]:
        raise ValueError('Expected the 0005 MOLA radius grid')
    b=ds.GetRasterBand(1)
    a=np.loadtxt(trace)
    if a.shape!=(230400,11) or not np.all(np.isfinite(a[:,:8])):
        raise ValueError('Incomplete MOC camera trace')
    if not np.array_equal(np.unique((a[:,1]-1)*480+a[:,0]),np.arange(1,230401)):
        raise ValueError('Missing or repeated input camera coordinate')
    xyz=a[:,5:8]*1000.
    r=np.linalg.norm(xyz,axis=1)
    lat,lon=a[:,3:5].T
    # ISIS planetary radius map, simple cylindrical, centre longitude 180.
    # Coordinates in the GDAL transform reference the corner of the pixel.
    x=((lon-180)*np.pi/180*3396190-gt[0])/gt[1]-.5
    y=(lat*np.pi/180*3396190-gt[3])/gt[5]-.5
    model=np.empty_like(x)
    for region in (lon>180,lon<=180):
        xx,yy=x[region],y[region]
        ix,iy=np.floor(xx).astype('i4'),np.floor(yy).astype('i4')
        dx,dy=xx-ix,yy-iy
        z=b.ReadAsArray(int(ix.min()),int(iy.min()),int(np.ptp(ix)+2),int(np.ptp(iy)+2))
        ix-=ix.min()
        iy-=iy.min()
        if min(z[iy,ix].min(),z[iy,ix+1].min(),z[iy+1,ix].min(),z[iy+1,ix+1].min())<=-32753:
            raise ValueError('Special pixel in camera test DEM sample')
        raw=(1-dx)*(1-dy)*z[iy,ix]+dx*(1-dy)*z[iy,ix+1]+(1-dx)*dy*z[iy+1,ix]+dx*dy*z[iy+1,ix+1]
        model[region]=raw*b.GetScale()+b.GetOffset()
    raster=gdal.Open(str(product)).ReadAsArray().astype('<f4')
    if raster.shape!=(480,480):raise ValueError('Expected the complete camtest product')
    residual=r-model
    details=dict(trace_sha256=sha(trace),camtest_pixel_sha256=hashlib.sha256(raster.tobytes()).hexdigest(),
                 median_abs_radial_residual_m=float(np.median(abs(residual))),
                 maximum_abs_radial_residual_m=float(np.max(abs(residual))))
    return a,residual,details

def audit(dem,linux,before,after):
    def trace(folder,output):return measure(dem,folder/'camera.trace',folder/output)
    base,u,ref=trace(linux,'trace.cub')
    data={'points':len(base),'dem':dem.name,'dem_sha256':sha(dem),
          'probe':'MGS MOC-WA public cube1.cub, camtest, Linux vs native x64 via Wine',
          'method':'norm(body-fixed XYZ) minus bilinearly interpolated MOLA radius, metres. '
                   'Difference of the two signed residuals at matching image coordinates. '
                   'This is a supplementary diagnostic, not an absolute geolocation error.',
          'linux':ref}
    for tag,folder in [('before',before),('after',after)]:
        a,v,info=trace(folder,'err.cub')
        if not np.array_equal(base[:,:2],a[:,:2]):raise ValueError('Different source coordinates')
        dif=abs(u-v)
        i=int(np.argmax(dif))
        info.update(input_epoch_mismatches=int(np.count_nonzero(base[:,2]!=a[:,2])),
                    residual_difference_over_1mm=int(np.count_nonzero(dif>.001)),
                    max_abs_residual_difference_m=float(dif[i]),largest_difference_sample_line=base[i,:2].astype(int).tolist())
        data[tag]=info
    return data
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('dem','linux','before','after','output'):p.add_argument(k,type=Path)
    args=p.parse_args()
    info=audit(args.dem,args.linux,args.before,args.after)
    args.output.parent.mkdir(exist_ok=True,parents=True)
    args.output.write_text(json.dumps(info,allow_nan=False,indent=1)+'\n')
    print(info['after'])
