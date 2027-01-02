"""Check native MOC outputs against the corrected Linux solver and camera trace.

The ordinary workflow still compares with the historical and published images.
The extra check covers all rasters, including the calibration and range control.
"""
from comparison import compare
from inventory import pixel_consistency,signature
from science_review import require
import raster_recheck

def restored(image,control):
    from osgeo import gdal
    import numpy as np
    ds=gdal.Open(str(image),gdal.GA_ReadOnly)
    spec=control['reference']['files'][control['name']]['raster']
    require([ds.RasterXSize,ds.RasterYSize,ds.RasterCount]==spec['shape'] and
            ds.RasterCount==1 and ds.GetRasterBand(1).DataType==gdal.GDT_Float32,
            'MOC 输出范围或类型改变')
    a=ds.ReadAsArray()
    ds=None
    points=control['restored']
    require(points and len({(x,y) for x,y,_ in points})==len(points) and
            all(1<=x<=a.shape[1] and 1<=y<=a.shape[0] for x,y,_ in points),'MOC 恢复清单无效')
    return [[x,y,float(a[y-1,x-1])] for x,y,_ in points]

def capture(root,folder,plan,row,dest):
    """Call after terrain_review.capture and before releasing the working files."""
    key=row['id']
    control=plan['moc_default'][key]
    if key in plan['terrain_controls']['linux_pixels']:
        require('raster_recheck' in row and not row.get('terrain_error'),'缺少地形像元对照')
    else:
        raster_recheck.capture(root,folder,control['pixels'],row,dest)
    target=dest/'images'/key/control['name']
    row['moc_default']=dict(restored=restored(target,control))

def assess(root,plan,row,dest,deep=False):
    """Validate steps, both directions of scalar checks and each stored pixel."""
    key=row['id']
    control=plan['moc_default'][key]
    case,=[c for c in plan['cases'] if c['id']==key]
    require(signature(case)==control['original_case'] and row['app']==case['app'] and row['kind']==case['kind']
            and row['status'] in ('PASS','REVIEW') and not row.get('terrain_error')
            and not row.get('moc_error'),'MOC 用例或执行状态异常')
    require([s['tool'] for s in row['steps']]==[s[0] for s in case['steps'] if not s[0].startswith('@')]
            and all(s['exit']==0 for s in row['steps']),'MOC 执行步骤不完整')
    n,changes=compare(control['reference'],row['observed'])
    m,extra=compare(row['observed'],control['reference'])
    require(n==m==control['fields'] and not changes and not extra,'MOC 输出字段与 Linux 对照不符')
    refs=control['pixels']
    detail=raster_recheck.assess(key,refs,row,dest)
    items={k:v['pixels'] for k,v in row['raster_recheck'].items()}
    require(not pixel_consistency(refs,items),'MOC 影像记录与基准不符')
    points=row['moc_default']['restored']
    require(points==control['restored'],'MOC 恢复位置或采样值与独立反算不符')
    if deep:
        folder=dest/'images'/key
        for name,ref in refs.items():
            require(raster_recheck.measure(folder/name,root/'validation/round8/pixels',ref)==items[name],
                    'MOC 留存影像与逐像元记录不符 '+name)
        require(restored(folder/control['name'],control)==points,'MOC 留存影像的恢复点不符')
    return f'{n} 个字段符合 Linux 修正版，{len(points)} 个边缘恢复点逐个符合独立反算，'+detail
