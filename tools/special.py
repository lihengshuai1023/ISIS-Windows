"""Cross-mission, generated and calibration tests, including positive and negative cases."""
from more import *
import struct
def missions():
    # Synthetic detached PDS3 scan with a non-constant unsigned 16-bit ramp. This
    # exercises the metric importer when no film code can be detected.
    f=w/'custom-inputs/AS15-M-0001.IMG'
    f.parent.mkdir(exist_ok=True,parents=True)
    update(f,struct.pack('<65536H',*(i%4096 for i in range(65536))))
    label='''PDS_VERSION_ID = PDS3
RECORD_TYPE = FIXED_LENGTH
RECORD_BYTES = 512
FILE_RECORDS = 256
^IMAGE = "AS15-M-0001.IMG"
START_TIME = 1971-08-01T14:58:03.780
TARGET_NAME = MOON
INSTRUMENT_ID = METRIC
SPACECRAFT_NAME = "APOLLO 15"
OBJECT = IMAGE
  LINES = 256
  LINE_SAMPLES = 256
  SAMPLE_TYPE = LSB_UNSIGNED_INTEGER
  SAMPLE_BITS = 16
  BANDS = 1
  BAND_STORAGE_TYPE = BAND_SEQUENTIAL
END_OBJECT = IMAGE
END
'''
    case('apollo-metric-import','apollo2isis',{f.name:f},['apollo2isis from=AS15-M-0001.LBL to=metric.cub',
          'stats from=metric.cub to=stats.pvl','catlab from=metric.cub to=labels.pvl'],['metric.cub','stats.pvl','labels.pvl'],
          write={'AS15-M-0001.LBL':label},kind='synthetic')
    metric={'in.cub':'@samples@/network/apolloMetric.cub.gz'}
    case('apollo-flatfield','apollocal',metric,['apollocal from=in.cub to=cal.cub',
          'crop from=cal.cub to=patch.cub sample=100 line=100 nsamples=620 nlines=620','stats from=patch.cub to=stats.pvl'],
          ['cal.cub','patch.cub','stats.pvl'],kind='synthetic',timeout=1200)
    case('apollo-grid','apollofindrx',metric,['apollofindrx from=in.cub','catlab from=in.cub to=reseaus.pvl'],
          ['reseaus.pvl'],kind='synthetic',timeout=600)
    case('terrain-shadow','shadow',{'crater.cub':'@samples@/network/crater.cub'},
         ['shadow from=crater.cub to=shadows.cub sunpositionsource=time time=1977-07-09T15:05:53 spk=@data@/base/kernels/spk/mar097.bsp',
          'stats from=shadows.cub to=statistics.pvl'],['shadows.cub','statistics.pvl'],kind='synthetic')
    case('terrain-shadow-matched','shadow',{'crater.cub':'@samples@/network/crater.cub','mars.cub':'@samples@/network/cube1.cub'},
         ['shadow from=crater.cub to=shadow.cub match=mars.cub','stats from=shadow.cub to=shade.pvl'],['shadow.cub','shade.pvl'],kind='synthetic')
    # The upstream DemCube test uses Type=Real and nonzero Base. Keep
    # that stress case, and exercise physical radii independently of it.
    for preset,hour in [('BALANCED','07'),('ACCURATE','07'),('ACCURATE','15')]:
        case('terrain-Mars-'+preset+'-'+hour,'shadow',{'dem.cub':'@samples@/network/mars-radius.cub'},
             ['stats from=dem.cub to=radii.pvl',
              'shadow from=dem.cub to=shade.cub sunpositionsource=time time=1977-07-09T'+hour+
              ':05:53 spk=@data@/base/kernels/spk/mar097.bsp preset='+preset,
              'stats from=shade.cub to=shade.pvl'],
             ['radii.pvl','shade.cub','shade.pvl'],kind='synthetic')
        plan[-1]['radius_check']=[3390800,3395579.25,10000]
    for item in plan:
        if item['app']=='shadow':item['reference_fix']='shadow'
    case('CTX-stats-outputs','camstats',{'scene.cub':'mroCtxImage/ctxTestImage.cub'},
         ['spiceinit from=scene.cub shape=system',
          'camstats from=scene.cub to=report.pvl sinc=21 linc=21 attach=true',
          'camstats from=scene.cub to=radius.csv format=flat sinc=21 linc=21',
          'camstats from=scene.cub to=radius.csv format=flat append=yes sinc=21 linc=21',
          'caminfo from=scene.cub to=attached.pvl camstats=true usecamstatstbl=yes',
          'tabledump from=scene.cub name=CameraStatistics to=embedded.csv'],
         ['report.pvl','attached.pvl','radius.csv','embedded.csv'],kind='navigation',timeout=300)
    plan[-1]['reference_fix']='camstats'
    case('terrain-package','dempack',{},['dempack from=@data@/base/dems/kernels.0001.db to=dems.xml'],['dems.xml'])
    case('cassini-bodies','csspckgen',{},['csspckgen to=pck.db'],['pck.db'])
    net=inputs('control/cnethist/case01','*jigged.pvl')
    case('histogram-residuals','cnethist',net,['cnethist cnet='+next(iter(net))+' to=hist.txt bin_width=0.1'],['hist.txt'])
    for n,src0 in enumerate([{'source.cub':'@samples@/network/cube1.cub'},{'source.cub':'mroKernels/mroHiriseProj.cub'}]):
        case('map-geoloc-'+str(n),'nocam2map',src0,
            ['phocube from=source.cub+1 to=geometry.cub phase=no emission=no incidence=no latitude=yes longitude=yes',
             'nocam2map from=source.cub+1 latcube=geometry.cub+1 loncube=geometry.cub+2 to=geolocated.cub target=Mars sinc=20 linc=20 map=user.map'+(' pixres=ppd resolution=1000' if n==1 else '')],
            ['geolocated.cub'],timeout=400,write={'user.map':'Group=Mapping\n TargetName=Mars\n ProjectionName=Sinusoidal\n LongitudeDomain=180\n LongitudeDirection=PositiveEast\n LatitudeType=Planetocentric\nEnd_Group\nEnd\n'})
    for mode,parts,ny,nulls in (('single',[0],32,0),('contiguous',[0,1],64,0),('gap',[0,2],68,256)):
        files={'scan'+str(i)+'.cub':'@samples@/network/scan'+str(i)+'.cub' for i in parts}
        case('clipper-stitch-'+mode,'eisstitch',files,['eisstitch fromlist=list.lis to=stitch.cub',
            'stats from=stitch.cub to=stitch.pvl','catlab from=stitch.cub to=labels.pvl'],
            ['stitch.cub','stitch.pvl','labels.pvl'],write={'list.lis':'\n'.join(files)+'\n'},kind='synthetic',timeout=90)
        plan[-1]['known_raster']={'stitch.cub':[64,ny,1,ny*64-nulls]}
        if len(parts)>1:plan[-1]['reference_fix']='eisstitch'
    for t in ('forwardDescending','reverseAscending'):
        d={p.name:'chan1m32isis/'+t+'/'+p.name for p in (u/'chan1m32isis'/t).glob('*') if p.is_file()}
        if not d:continue
        k=next(n for n in d if n.endswith('.LBL'))
        case('m3loc-'+t,'m3loc2net',d,['chan1m32isis from='+k+' to=m3.cub loc=loc.cub',
            'm3loc2net from=m3.cub loc=loc.cub onet=locations.net sampleinc=10 lineinc=2 networkid=M3 pointid=P?????',
            'cnetbin2pvl from=locations.net to=points.pvl'],['locations.net','points.pvl'])
    vik=inputs('viking/vik2isis/imq')
    case('viking-2-cal','vikcal',vik,['vik2isis from=f319b18.imq to=raw.cub','vikcal from=raw.cub to=cal.cub'],['raw.cub','cal.cub'])
    case('viking-raw','vikcal',inputs('viking/vikclean/default'),['vikcal from=f348b26.cub to=cal.cub'],['cal.cub'])
    case('moc-unprocessed','mocproc',inputs('mgs/mocproc/case01'),['mocproc from=ab102401.img to=processed.cub calibration=false mapping=false shape=ellipsoid',
         'campt from=processed.cub to=ground.pvl'],['processed.cub','ground.pvl'])
    case('residual-screen','cnethist',{'network.net':'threeImageNetwork/controlnetwork.net'},
         ['cnethist cnet=network.net to=histogram.txt bin_width=0.1'],kind='negative')
    plan[-1].update(expected_warning=r'1 or fewer measures with residual\s+data',matches=[r'Class\s+=\s+"USER ERROR"'])
if __name__=='__main__':
    missions()
    finish('special')
