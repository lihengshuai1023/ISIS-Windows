"""Additional workflows using the pinned source's public functional test data."""
from layout import *
from stage import update
from supplement import dems
import re,sys
samples=out/'samples'
u=samples/'upstream'
plan=[]
def case(tag,app,inputs,steps,required=(),matches=(),write=None,kind='science',timeout=240):
    restored={}
    for name,path in inputs.items():
        k=str(path)
        if k.startswith(('@data@/','@samples@/')):restored[name]=k
        elif Path(k).is_absolute():restored[name]=k
        else:
            if not (u/k).is_file():raise FileNotFoundError(k)
            restored[name]='@samples@/upstream/'+k
    item=dict(id='S-'+tag,app=app,kind=kind,inputs=restored,steps=[s.split() if isinstance(s,str) else s for s in steps],
        required=list(required),matches=list(matches),timeout=timeout)
    if app in ('barscale','nocam2map'):item['reference_fix']=app
    for op in item['steps']:
        if op[0] in ('camstats','caminfo'):item['reference_fix']=op[0]
    if tag in ('process-isisexport','export-nac'):item['reference_fix']='isisexport'
    if write:item['write']=write
    assert any(s[0]==app for s in item['steps'])
    plan.append(item)

lro='@samples@/nac/M181058717LE.cub'
kplo='shadowcam/M013049982SE.2isis.crop.cub'
apollo='photomet/cropped.cub'
ctx='mroCtxImage/ctxTestImage.cub'
terrain='Group = Mapping\n  ProjectionName = Equirectangular\n  CenterLongitude = 180.0\n  TargetName = Itokawa\n  EquatorialRadius = 274.0\n  PolarRadius = 274.0\n  LatitudeType = Planetocentric\n  LongitudeDirection = PositiveEast\n  LongitudeDomain = 360\n  MinimumLatitude = -60.0\n  MaximumLatitude = 60.0\n  MinimumLongitude = 0.0\n  MaximumLongitude = 360.0\n  Scale = 1.0\n  CenterLatitude = 0.0\nEnd_Group\nEnd\n'
def space():
    for tag,path,body in [('LRO-717',lro,'Moon'),('LRO-012','@samples@/nac/M181073012LE.cub','Moon'),
        ('Apollo15',apollo,'Moon'),('ShadowCam',kplo,'Moon'),('CTX',ctx,'Mars')]:
        for shape in ('system','ellipsoid','user'):
            if shape=='user' and tag not in ('ShadowCam','CTX'):continue
            param=' model=@data@/base/dems/'+dems[body] if shape=='user' else ''
            check=[r'ShapeModel\s*=\s*Null'] if shape=='ellipsoid' else [r'ShapeModel\s*=\s*[^ \r\n]*'+re.escape(dems[body][:15])]
            steps=['spiceinit from=scene.cub shape='+shape+param,'campt from=scene.cub to=ground.pvl']
            case(tag+'-'+shape,'spiceinit',{'scene.cub':path},steps,['ground.pvl'],check,kind='navigation')
            if tag.startswith('LRO-'):
                plan[-1].update(nac_scan=dict(crop='scene.cub',point='ground.pvl'),
                                reference_ale='parent-scan',timeout=900)
    for body,file in [('Apollo15',apollo),('ShadowCam',kplo),('CTX',ctx)]:
        for app,args in [('camrange','to=report.txt'),('caminfo','to=report.pvl camstats=true sinc=25 linc=25'),
                         ('camstats','to=report.pvl sinc=21 linc=21 attach=true'),('footprintinit','sinc=20 linc=20'),
                         ('cam2map','to=map.cub pixres=mpp resolution='+('120' if body=='CTX' else '60')),
                         ('phocube','to=photo.cub latitude=yes longitude=yes phase=yes')]:
            case(body+'-'+app,app,{'scene.cub':file},['spiceinit from=scene.cub shape=system',app+' from=scene.cub '+args],
                 [v.split('=')[1] for v in args.split() if v.startswith('to=')],kind='navigation')
    for app,outfile in [('ckwriter','camera.bc'),('spkwriter','position.bsp')]:
        case(app,app,{'scene.cub':ctx},['spiceinit from=scene.cub shape=ellipsoid',app+' from=scene.cub to='+outfile+' summary=description.txt'],[outfile])
    case('dem-preparation','demprep',{'elevation.cub':'demprep/ulcn2005_lpo_downsampled.cub'},
         ['demprep from=elevation.cub to=padded.cub','stats from=padded.cub to=stats.pvl'],['padded.cub','stats.pvl'])
    for method in ['GRID','RAY']:
        case('Itokawa-'+method,'dsk2isis',{'surface.bds':'dsk2isis/hay_a_amica_5_itokawashape_v1_0_64q.bds'},
             ['dsk2isis from=surface.bds map=body.map to=shape.cub method='+method,'stats from=shape.cub to=summary.pvl'],
             ['shape.cub','summary.pvl'],write={'body.map':terrain})
    for side in ('L','R'):
        case('NAC-'+side,'lronac2isis',{'level0.img':'lronac/nac'+side.lower()+'.img'},['lronac2isis from=level0.img to=raw.cub','stats from=raw.cub to=stats.pvl'],['raw.cub','stats.pvl'])
    for num in ('M181058717LE','M181073012LE'):
        case('NAC-full-'+num,'lronacecho',{'level0.IMG':'@samples@/nac/'+num+'.IMG'},
              ['lronac2isis from=level0.IMG to=raw.cub','spiceinit from=raw.cub shape=system',
               'lronaccal from=raw.cub to=cal.cub','lronacecho from=cal.cub to=echo.cub',
               'stats from=echo.cub to=stats.pvl','campt from=echo.cub to=ground.pvl'],['echo.cub','stats.pvl','ground.pvl'],
               [r'ShapeModel\s*=\s*\$base/dems/ldem_128ppd'],timeout=600)
        # Co-register a crop and its independent full-scene raw ingestion.
        product=plan[-1]
        product['inputs']['region.cub']='@samples@/nac/'+num+'.cub'
        x,y=(2556.0,26124.0) if num=='M181058717LE' else (1842.5,31868.5)
        product['steps'] += [['campt','from=raw.cub',f'sample={x}',f'line={y}','to=parent.pvl'],
                             ['spiceinit','from=region.cub','shape=system'],
                             ['campt','from=region.cub','to=region.pvl']]
        product['required']+=['parent.pvl','region.pvl']
        product.update(nac_scan=dict(crop='region.cub',point='region.pvl',full='raw.cub',control='parent.pvl'),
                       reference_ale='parent-scan',timeout=1200)
    case('Unicode','stats',{'月面 影像.cub':apollo},[['stats','from=月面 影像.cub','to=summary.pvl']],['summary.pvl'],kind='paths')
    case('roundtrip-network','cnetbin2pvl',{'source.net':'CSMNetwork/test.net'},
          ['cnetbin2pvl from=source.net to=first.pvl','cnetpvl2bin from=first.pvl to=second.net','cnetbin2pvl from=second.net to=second.pvl',
           'cnetdiff from=source.net from2=second.net to=diff.pvl'],['first.pvl','second.net','second.pvl'])
    case('network-thinning','cnetthinner',{'source.net':'CSMNetwork/test.net'},['cnetthinner cnet=source.net onet=thin.net maxpoints=10','cnetbin2pvl from=thin.net to=thin.pvl'],['thin.pvl'])
def finish(name):
    assert len(plan)==len({c['id'] for c in plan})
    update(build/(name+'_cases.json'),json.dumps(plan,ensure_ascii=False,indent=1))
    print(name,len(plan),'workflows',len({s[0] for c in plan for s in c['steps'] if not s[0].startswith('@')}),'commands')
if __name__=='__main__':
    space()
    finish('extended')
