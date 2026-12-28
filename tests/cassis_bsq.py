"""Cross-read a freshly ingested framelet and a crop with both ISIS and PDS4.
The optional template is intended for single-band, attached, standard-label,
unprojected tgocassis2isis framelets. It is not an archive conformance checker.
"""
import hashlib,shutil,re,xml.etree.ElementTree as ET
from pathlib import Path
import export_labels
filename='TGOCaSSIS_BSQ.tpl'
sample=Path('upstream/tgoCassis/CAS-MCO-2016-11-26T22.50.27.381-BLU-03005-B1.xml')

def exercise(folder,samples,recipe,call):
    import numpy as np
    from osgeo import gdal
    def read(p,driver):
        ds=gdal.OpenEx(str(p),gdal.OF_RASTER | gdal.OF_READONLY,allowed_drivers=[driver])
        if ds is None or ds.RasterCount!=1:raise ValueError('Cannot read '+driver+' data '+p.name)
        return ds.ReadAsArray()
    for ext in ('.xml','.dat'):
        shutil.copyfile(samples/sample.with_suffix(ext),folder/('frame'+ext))
    call('tgocassis2isis','from=frame.xml','to=frame.cub')
    call('crop','from=frame.cub','to=piece.cub','sample=6','line=3','nsamples=41','nlines=113')
    records={}
    for key,shape in [('frame',(218,64)),('piece',(113,41))]:
        original=folder/(key+'.cub')
        # Each run is made under a new private test directory.
        sub=folder/('checked-'+key)
        sub.mkdir()
        label=sub/export_labels.EXTRA
        product=label.with_suffix('.cub')
        options=['template='+recipe.as_posix()] if recipe is not None else []
        call('isisexport','from='+original.name,'to='+sub.name+'/'+label.name,*options)
        check=export_labels.inspect(label)
        image=read(original,'ISIS3')
        if (image.shape!=shape or not np.array_equal(image,read(product,'ISIS3'))
            or not np.array_equal(image,read(label,'PDS4'))):raise ValueError('PDS4 export does not match input')
        xml=ET.parse(label)
        lid=xml.findtext('.//{*}logical_identifier')
        if lid!='urn:esa:psa:em16_tgo_cas:data_raw:crus_049218_201_0':raise ValueError('Invalid logical identifier '+repr(lid))
        exposure=float(xml.findtext('.//{*}exposure_duration'))
        if exposure!=0.00144:raise ValueError('Exposure time was not preserved')
        local={node.text for node in xml.findall('.//{*}local_identifier')}
        refs={node.text for node in xml.findall('.//{*}local_identifier_reference')}
        if not refs or not refs<=local:raise ValueError('Missing image reference')
        body=export_labels.canonical(label.name,label.read_text(encoding='utf-8-sig'),check)
        body,n=re.subn(r'(?<=<modification_date>)\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?=</modification_date>)','@date@',body)
        if n!=1:raise ValueError('Wrong creation metadata')
        records[key]=dict(pixels=int(image.size),exposure_s=exposure,labels=hashlib.sha256(body.encode()).hexdigest(),
                     offset=check['offset'],image=check['image_sha256'],readers=['ISIS3','PDS4'])
    return records

def validate(plan,row):
    if row.get('id')!='CHECK-export-guard' or not plan.get('cassis_bsq'):return
    data=row['details']
    if (row['status']!='PASS' or row['exit']!=0 or data['preserved']is not True or data['pixels']!=50640 or
        data['offset']!=65536 or data['bytes']<data['offset']+data['pixels']*4 or data['cassis_bsq']!=plan['cassis_bsq']):
        raise ValueError('Export read-back or identity mismatch')
    if plan.get('cassis_auto') and data.get('cassis_auto')!=plan['cassis_bsq']:
        raise ValueError('Automatic CaSSIS template differs from the independent Linux BSQ read-back')
    if plan.get('cassis_named') and (data.get('cassis_named')!=plan['cassis_bsq'] or data.get('custom_template') is not True):
        raise ValueError('Explicit CaSSIS export or custom template control failed')
