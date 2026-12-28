"""Exercise geometric, numerical, distribution and camera operations on small fixtures."""
from custom import *
def processing():
    scene='camstats/camstats-default.cub'
    mapped='equalizer/I00824006RDR.lev2.cub'
    mono='lronacpho/M143947267L.cal.echo.crop.cub'
    for line in '''algebra from=a.cub from2=a.cub to=b.cub
bandnorm from=a.cub to=b.cub
bandtrim from=a.cub to=b.cub
cubeatt from=a.cub to=b.cub+Real
cubenorm from=a.cub to=b.cub stats=norm.txt
enlarge from=a.cub to=b.cub sscale=1.6 lscale=1.4
explode from=a.cub to=band.cub
fillgap from=a.cub to=b.cub
findgaps from=a.cub to=b.cub log=gaps.txt
gaussstretch from=a.cub to=b.cub
getsn from=a.cub to=serial.txt
grid from=a.cub to=b.cub mode=image sinc=15 linc=20
handmos from=a.cub mosaic=b.cub create=yes nsamples=120 nlines=120 nbands=1
hist from=a.cub to=hist.txt nbins=64
isis2ascii from=a.cub to=ascii.txt
isisexport from=a.cub to=label.xml
median from=a.cub to=b.cub samples=5 lines=5
reduce from=a.cub to=b.cub sscale=2 lscale=2
segment from=a.cub nl=30 overlap=5
stretch from=a.cub to=b.cub pairs=0:2,1:5,255:250
camtest from=a.cub to=errors.cub
camdev from=a.cub to=ground.cub phase=true emission=true
cam2cam from=a.cub match=a.cub to=b.cub
photrim from=a.cub to=b.cub
skypt from=a.cub sample=50 line=50 to=sky.pvl
skymap from=a.cub to=sky.cub
noproj from=a.cub to=b.cub
socetlinescankeywords from=a.cub to=keywords.txt
lronac2pds from=a.cub to=b.img
photomet from=a.cub to=b.cub frompvl=@samples@/upstream/photomet/pvlfile.txt normname=albedo phtname=hapkehen incref=0.0 incmat=0.0 thresh=30.0 albedo=1.0 wh=0.5 hh=0.0'''.splitlines():
        app=line.split()[0]
        image=mapped if app in ('bandnorm','bandtrim','explode') else mono if app in ('lronac2pds','socetlinescankeywords','noproj') else 'photomet/EN0213240738M.lev1.cub' if app=='photomet' else scene
        if app=='isisexport':
            case('process-'+app,app,{'raw.img':'lronac/nacr.img'},['lronac2isis from=raw.img to=a.cub',line],['label.cub','label.xml'])
        elif app=='noproj':
            case('process-'+app,app,{'a.cub':image},[line+' specs=ideal.pvl'],['b.cub'],
                 write={'ideal.pvl':'Object = IdealInstrumentsSpecifications\n  Group = "LUNAR RECONNAISSANCE ORBITER/NACL"\n    DetectorSamples = 5064\n  End_Group\nEnd_Object\nEnd\n'})
        else:case('process-'+app,app,{'a.cub':image},[line])
    for line in '''map2map from=a.cub to=b.cub map=@root@/appdata/templates/maps/equirectangular.map
mappt from=a.cub sample=40 line=120 to=point.pvl
mapmos from=a.cub mosaic=b.cub create=yes
maptrim from=a.cub to=b.cub
barscale from=a.cub to=b.cub rightlimit=2 padimage=true
grid from=a.cub to=b.cub mode=ground'''.splitlines():
        app=line.split()[0]
        if app in ('map2map','mapmos','maptrim','grid'):
            case('map-'+app,app,{'scene.cub':scene},['cam2map from=scene.cub to=a.cub',line],['a.cub','b.cub'])
        else:case('map-'+app,app,{'a.cub':mapped},[line])
    mosaics={f'a{i}.cub':'equalizer/'+n+'.lev2.cub' for i,n in enumerate(['I00824006RDR','I01523019RDR','I02609002RDR'])}
    for line in ('automos fromlist=list.lis mosaic=combined.cub','equalizer fromlist=list.lis holdlist=hold.lis tolist=outputs.lis outstats=equalize.pvl solvemethod=qrd',
                 'noseam fromlist=list.lis to=combined.cub samples=3 lines=3'):
        app=line.split()[0]
        case('mos-'+app,app,mosaics,[line],write={'list.lis':'\n'.join(mosaics)+'\n','hold.lis':'a0.cub\n','outputs.lis':'r1.cub\nr2.cub\nr3.cub\n'})
    case('map2cam','map2cam',{'a.cub':scene},['cam2map from=a.cub to=map.cub','map2cam from=map.cub match=a.cub to=b.cub'],['b.cub'])
    case('phocube-map','nocam2map',{'a.cub':scene},['phocube from=a.cub to=latlon.cub latitude=yes longitude=yes phase=no emission=no incidence=no',
          'nocam2map from=a.cub latcube=latlon.cub+1 loncube=latlon.cub+2 to=b.cub'],['b.cub'])
    case('mro-catalog','kerneldbgen',{},['kerneldbgen to=index.db type=ck recondir=@data@/mro/kernels/ck reconfilter=mro_sc_*.bc lsk=@data@/base/kernels/lsk/naif0012.tls sclk=@data@/mro/kernels/sclk/MRO_SCLKSCET.00105.65536.tsc'],['index.db'])
    case('sumspice','sumspice',{'test.cub':'sumspice/st_2395699394_v.lev0.cub','N2395699394.SUM':'sumspice/N2395699394.SUM'},
        ['sumspice from=test.cub sumfile=N2395699394.SUM update=times tolog=diff.csv'])
    case('ring-mosaic','ringsautomos',{'a.cub':'rings/rings1proj.cub','b.cub':'rings/rings2proj.cub'},
         ['ringsautomos fromlist=files.lis mosaic=combined.cub'],write={'files.lis':'a.cub\nb.cub\n'})
    case('feature-descriptions','findfeatures',{},['findfeatures listall=yes toinfo=algorithms.pvl'],['algorithms.pvl'])
    case('hicubenorm','hicubenorm',{'red.cub':'hicubeit/RE.cub'},['hicubenorm from=red.cub to=normal.cub'])
    case('hicrop','hicrop',{'red.cub':'hical/mroHical.cub'},['hicrop from=red.cub to=cut.cub source=line line=2 nlines=10 ck=@data@/mro/kernels/ck/mro_sc_psp_160119_160125.bc sclk=@data@/mro/kernels/sclk/MRO_SCLKSCET.00105.65536.tsc lsk=@data@/base/kernels/lsk/naif0012.tls'])
    case('Hirise-color','hicolormos',{'red.cub':'mroKernels/mroHiriseProj.cub'},['hicolormos from1=red.cub to=color.cub'])
    case('Hirise-himos','himos',{'red.cub':'mroKernels/mroHiriseProj.cub'},['himos from=images.lis to=mos.cub'],['mos.cub'],write={'images.lis':'red.cub\n'})
    case('kernel-list','isisdataeval',{},['isisdataeval datadir=@data@/lro toinventory=files.csv'])
    case('sd-csv','csv2table',{'a.cub':scene,'sample.csv':'csv2table/test.csv'},
        ['csv2table csv=sample.csv to=a.cub tablename=Test coltypes=(Double,Double,Double,Double,Double,Double)',
         'tabledump from=a.cub name=Test to=result.csv'],['result.csv'])
    for model,label,body in [('orbitalFramer',scene,'Mars'),('ctxLineScan',ctx,'Mars')]:
        path=dep/'usgscsm/tests/data'/(model+'.json')
        case('CSM-'+model,'csminit',{'isd.json':path,'test.cub':label},
             ['csminit from=test.cub isd=isd.json targetname='+body,'campt from=test.cub sample=8 line=8 to=ground.pvl'],['ground.pvl'],kind='navigation')
if __name__=='__main__':
    processing()
    finish('processing')
