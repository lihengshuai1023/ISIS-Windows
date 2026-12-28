"""Exercise the 3-image MGS control-network fixture from NetworkFixtures.cpp."""
from custom import *
def networks():
    scenes={f'cube{i}.cub':f'@samples@/network/cube{i}.cub' for i in range(1,4)}
    plain={**scenes,'in.net':'threeImageNetwork/controlnetwork.net'}
    files={'cubes.lis':'\n'.join(scenes)+'\n'}
    files['seeder.def']='Object = AutoSeed\n  Group=PolygonSeederAlgorithm\n    Name=Grid\n    MinimumThickness=0.0\n    MinimumArea=1000\n    XSpacing=24000\n    YSpacing=24000\n    PixelsFromEdge=20.0\n  End_Group\nEnd_Object\nEnd\n'
    for command in ['cnetstats fromlist=cubes.lis cnet=in.net create_point_stats=true point_stats_file=points.csv',
                    'cnetcheck fromlist=cubes.lis cnet=in.net prefix=check',
                    'cnetextract cnet=in.net onet=out.net noignore=true',
                    'cnetedit cnet=in.net onet=out.net unlock=yes ignore=no delete=no',
                    'cnetwinnow fromlist=cubes.lis cnet=in.net onet=out.net file_prefix=changes',
                    'cnetcombinept cnetbase=in.net cnetfrom=in.net onet=out.net logfile=events.csv',
                    'pointreg fromlist=cubes.lis cnet=in.net deffile=@samples@/upstream/threeImageNetwork/autoRegTemplate.def onet=out.net flatfile=report.csv',
                    'jigsaw fromlist=cubes.lis cnet=in.net onet=out.net camera_angles_sigma=0.01 file_prefix=bundle_',
                    'findimageoverlaps fromlist=cubes.lis overlaplist=overlaps.lis',
                    'overlapstats fromlist=cubes.lis overlaplist=@samples@/upstream/threeImageNetwork/threeImageOverlaps.lis detail=full to=stats.txt',
                    'autoseed fromlist=cubes.lis deffile=@root@/appdata/templates/autoseed/grid.def overlaplist=@samples@/upstream/threeImageNetwork/threeImageOverlaps.lis onet=out.net networkid=MGS pointid=PID????? description=Test',
                    'mosrange fromlist=cubes.lis to=out.map projection=sinusoidal',
                    'getsn from=cube1.cub to=serial.txt',
                    'cam2cam from=cube1.cub match=cube2.cub to=registered.cub',
                    'camtest from=cube1.cub to=err.cub',
                    'camdev from=cube1.cub to=geo.cub',
                    'skymap from=cube1.cub to=sky.cub',
                    'skypt from=cube1.cub sample=240 line=240 to=point.pvl',
                    'noproj from=cube1.cub to=camera.cub',
                    'photrim from=cube1.cub to=filtered.cub',
                    'grid from=cube1.cub to=grid.cub mode=ground']:
        app=command.split()[0]
        steps=[command]
        if app=='cnetwinnow':
            steps=['jigsaw fromlist=cubes.lis cnet=in.net onet=adjusted.net camera_angles_sigma=0.01 file_prefix=bundle_',command.replace('cnet=in.net','cnet=adjusted.net')]
        if app=='autoseed':steps=[command.replace('@root@/appdata/templates/autoseed/grid.def','seeder.def')]
        if app=='findimageoverlaps':steps=['footprintinit from=cube3.cub sinc=30 linc=30',command]
        if 'onet=out.net' in command:steps+=['cnetbin2pvl from=out.net to=out.pvl']
        case('network-'+app,app,plain,steps,write=files if app=='autoseed' else {'cubes.lis':files['cubes.lis']},kind='network-fixture',timeout=300)
    maps={f'map{i}.cub':f'@samples@/network/cube{i}map.cub' for i in range(1,4)}
    for command in ['map2map from=map1.cub map=map2.cub to=resampled.cub defaultrange=map',
                    'map2cam from=map1.cub match=cube1.cub to=camera.cub',
                    'maptrim from=map1.cub to=trimmed.cub',
                    'mapmos from=map1.cub mosaic=new.cub create=true',
                    'barscale from=map1.cub to=scale.cub padimage=true rightlimit=5',
                    'grid from=map1.cub to=grid.cub mode=ground']:
        app=command.split()[0]
        case('maps-'+app,app,{**maps,'cube1.cub':scenes['cube1.cub']},[command],kind='network-fixture')
    case('wac-phomap','lrowacphomap',{'input.cub':'lrowacphomap/M1181493219CE.vis.odd.reduced.cub',
          'back.cub':'lrowacphomap/back.reduced.cub','hapke.pvl':'lrowacphomap/hapke_full_reformatted.pvl',
          'param.cub':'lrowacphomap/1x1_70NS_7b_wbhs_albflt_grid_geirist_tcorrect.reduced.cub'},
         ['lrowacphomap from=input.cub+1 to=phot.cub backplane=back.cub phoalgo=hapke.pvl phoparcube=param.cub'],['phot.cub'])
    case('ale-ctx','noproj',{'ctx.cub':ctx},['spiceinit from=ctx.cub shape=ellipsoid','noproj from=ctx.cub to=ideal.cub'],['ideal.cub'])
    case('export-nac','isisexport',{'nac.img':'lronac/nacl.img'},['lronac2isis from=nac.img to=nac.cub',
            'isisexport from=nac.cub to=product.xml template=@root@/appdata/export/LROCNacEdr.tpl'],['product.xml','product.cub'])
    case('export-cassis','isisexport',{'image.'+ext:'tgoCassis/CAS-MCO-2016-11-26T22.50.27.381-BLU-03005-B1.'+ext for ext in ['dat','xml']},
         ['tgocassis2isis from=image.xml to=image.cub','isisexport from=image.cub to=cassis.xml template=@root@/appdata/export/TGOCaSSIS.tpl'],['cassis.xml'])
if __name__=='__main__':
    networks()
    finish('networks')
