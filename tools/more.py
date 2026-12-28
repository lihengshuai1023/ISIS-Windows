"""Mission workflows which use a companion label, file list, or generated imagery."""
from custom import *
def inputs(path,glob='*'):
    mission,app,scenario=path.split('/')
    d=w/'official/isis/src'/mission/'apps'/app/'tsts'/scenario/'input'
    items={p.name:p for p in sorted(d.glob(glob)) if p.is_file()}
    if not items:raise FileNotFoundError(d)
    return items
def scenes():
    for band in ['SE','SC']:
        case('shadowcam-ingest-'+band,'shadowcam2isis',{'input.cub':f'shadowcam/M013049982{band}.crop.cub'},
             ['shadowcam2isis from=input.cub to=output.cub','stats from=output.cub to=summary.pvl'],['output.cub','summary.pvl'])
        if band=='SC':
            plan[-1].update(kind='negative',steps=plan[-1]['steps'][:1],required=[],expected_error={'exit':1,'pattern':'is calibrated, no need to run shadowcam2isis','absent':['output.cub']})
    for t in ['color','methane','fullccd']:
        d=inputs('juno/junocam2isis/'+t)
        label=next(k for k in d if k.endswith('.LBL'))
        case('juno-'+t,'junocam2isis',d,['junocam2isis from='+label+' to=output.cub fullccd='+('yes' if t=='fullccd' else 'no')])
    d=inputs('lro/lrowacpho/default')
    for ch in ['vis','uv']:
        names=['wac0000983c.'+ch+'.'+i+'.cal.cub' for i in ('even','odd')]
        sources={n:d[n] for n in names}
        for j,name in enumerate(names):
            case('wac-pho-'+ch+'-'+str(j),'lrowacpho',{name:d[name],'test.pvl':d['test.pvl']},
                 ['lrowacpho from='+name+' to=phot.cub phopar=test.pvl'],['phot.cub'])
        case('wac-frame-'+ch,'framestitch',sources,['framestitch even='+names[0]+' odd='+names[1]+' to=out.cub frameheight='+('14' if ch=='vis' else '4')+' num_lines_overlap=2'],['out.cub'])
    files=inputs('mro/hiccdstitch/shiftdef','*.cub')
    case('red-ccd','hiccdstitch',files,['hiccdstitch fromlist=list.lis to=combined.cub placement=placement.pvl'],
         ['combined.cub','placement.pvl'],write={'list.lis':'\n'.join(files)+'\n'})
    for dataset in ['cassiniISSNAC','clementineUVVIS','messenger','galileoSSI','orexMapCam','orexPolyCam','viking']:
        files=inputs('socet/socetframesettings/'+dataset,'*.cub')
        for idx,(name,source) in enumerate(files.items()):
            case('socet-'+dataset+'-'+str(idx),'socetframesettings',{name:source},
                 ['socetframesettings from='+name+' to=settings.txt ss_project=PROJECT ss_img_loc=TEST ss_input_path=images ss_cam_calib_path=cameras'],
                 ['settings.txt'])
            if name=='20170923T000306S549_map_iofL2b_V002.cub':
                # Legacy Earth flyby cube has obsolete version 1 of the MapCam model.
                # The 2019 MapCam test above is retained as a positive control.
                plan[-1].update(kind='negative',required=[],expected_error={'exit':1,'pattern':'camera model for this cube is out of date|camera model used to create a camera for this cube is out of date','absent':[]})
    for t in ('small_proj','wide_proj'):
        for j,(key,where) in enumerate(inputs('base/desmile/'+t).items()):
            path='@data@/newhorizons/calibration/NHSmileDefinitionNew.cub'
            case('smile-'+t+'-'+str(j),'desmile',{key:where},
                 ['desmile from='+key+' to=spec.cub smiledef='+path+' objective='+path],['spec.cub'],timeout=1200)
    d=inputs('near/msi2isis/bilinear')
    case('near-msi','msi2isis',d,['msi2isis from='+next(k for k in d if k.endswith('.lbl'))+' to=msi.cub interp=bilinear'],['msi.cub'])
    for t in ['default','radiance']:
        for name,where in inputs('galileo/gllssical/'+t).items():
            case('gll-'+name.split('.')[0],'gllssical',{name:where},['gllssical from='+name+' to=cal.cub units='+('radiance' if t=='radiance' else 'iof')],['cal.cub'])
    d=inputs('base/ringscam2map/default')
    case('ring-plane','ringscam2map',d,['ringscam2map from=v1496720128_1_vis_cal.cub map=planar.map to=rings.cub'],['rings.cub'])
    for kind in ['singleframe','multiframe']:
        d=inputs('tgo/tgocassisstitch/'+kind)
        case('cassis-'+kind,'tgocassisstitch',d,['tgocassisstitch fromlist=list.lis outputprefix=cassis'+(' cubename=frame' if kind=='singleframe' else '')],
            write={'list.lis':'\n'.join(d)+'\n'})
        if kind=='multiframe':plan[-1]['windows_filenames']=True
    for j,(name,where) in enumerate(inputs('tgo/tgocassisunstitch/default').items()):
        case('cassis-split-'+str(j),'tgocassisunstitch',{'image.cub':where},['tgocassisunstitch from=image.cub outputprefix=out'])
        if j==0:plan[-1]['reference_fix']='tgocassisunstitch'
    d=inputs('apollo/apollopanstitcher/default','AS*.cub')
    case('apollo-pan-stitch','apollopanstitcher',d,['apollopanstitcher file_base=AS15_P_0177R10 to=reduced8.cub microns=50'],
         ['reduced8.cub'],timeout=1200)
    rem=next(iter(inputs('apollo/apolloremrx/default').values()))
    for cmd in ['apolloremrx from=up.cub to=out.cub','apollofindrx from=up.cub patternsize=101 deltax=4 deltay=4','apollowarp from=up.cub to=out.cub']:
        app=cmd.split()[0]
        case('metric-'+app,app,{'up.cub':rem},[cmd,'catlab from=up.cub to=labels.pvl'],['labels.pvl'],timeout=600)
        if app=='apollofindrx':
            plan[-1].update(reference_fix=app,refined_grid='labels.pvl',
                            visible_mark_indices=[11*i+j for i in range(5) for j in range(6,11)])
    case('dtm-Ares','hidtmgen',{'dtm.cub':'hidtmgen/dtm/Ares4_Marth_Crater_3557E_126N_ngate_03_lowres.cub','params.pvl':'hidtmgen/dtmOnly/params.pvl'},
         ['hidtmgen dtm=dtm.cub paramspvl=params.pvl outputdir=output'])
    for t in ['calculator','csvreader','csvwriter']:
        d=inputs('base/isisminer/'+t)
        case('miner-'+t,'isisminer',d,['isisminer config='+t+'_test.conf parameters=inputdir:.@outputdir:output'])
    for t in ('ir','vis'):
        for name,path in inputs('odyssey/thmproc/'+t,'*.QUB').items():
            case('themis-'+path.stem,'thmproc',{name:path},['thmproc from='+name+' to=product.cub mapping=no shape=ellipsoid'])
    for i in ['0','1']:
        case('moc-'+i,'interestcube',{'source.cub':'@samples@/network/cube1.cub',
             'def.def':next(iter(inputs('base/interestcube/'+('gradient' if i=='0' else 'forstner'),'*.pvl').values()))},
             ['interestcube from=source.cub to=interest.cub pvl=def.def'],['interest.cub'])
    d={'image1.cub':'@samples@/network/image1.cub.gz','image2.cub':'@samples@/network/image2.cub.gz',
        'lidar.csv':'lidarObservationPair/lidarPoints.csv'}
    for flavor in ('test','json'):
        case('lola-'+flavor,'lrolola2isis',d,['lrolola2isis from=lidar.csv cubes=cubes.lis to=lidar.json outputtype='+flavor+
             ' threshold=10 point_range_sigma=10 point_latitude_sigma=10 point_longitude_sigma=10 point_radius_sigma=10 pointid=Lidar????'],
             ['lidar.json'],write={'cubes.lis':'image1.cub\nimage2.cub\n'},timeout=360)
if __name__=='__main__':
    scenes()
    finish('more')
