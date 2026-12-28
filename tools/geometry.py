"""Additional per-mission navigation, interpolation and feature tests."""
from custom import *
from more import inputs
def geometry():
    fixtures={c['id']:c for c in json.loads((build/'official_cases.json').read_bytes())}
    net=fixtures['T-cnet2dem-default']
    for method in ['NaturalNeighborRadius','FrankeNelsonRadius','ShepardsRadius']:
        case('dem-'+method,'cnet2dem',net['inputs'],[
             'cnet2dem cnet=input/truthNet.net to=terrain.cub map=input/truthMap.map search=both algorithm='+method,
             'stats from=terrain.cub to=stats.pvl'],['terrain.cub','stats.pvl'])
    for name in ('warp','cnet'):
        upstream=fixtures['T-coreg-'+name]
        args=upstream['steps'][-1][1:3]
        for detector in ['sift','orb']:
            case('keypoints-'+name+'-'+detector,'findfeatures',upstream['inputs'],
                 [['findfeatures',*args,'algorithm='+detector,'maxthreads=1','onet=tiepoints.net','tolist=images.lis','geomsource=none','maxpoints=1000'],
                  'cnetbin2pvl from=tiepoints.net to=points.pvl'],['images.lis','tiepoints.net','points.pvl'],timeout=480)
            if name=='cnet':
                # Same acquisition and same CCD serial number, two bands. ISIS
                # must reject duplicate measures after successful matching.
                plan[-1].update(kind='negative',steps=plan[-1]['steps'][:1],required=[],
                    expected_error={'exit':3,'pattern':'SerialNumber is not unique','absent':[]},
                    matches=[r'ValidPairs\s*=\s*1'])
    follow=['campt from=scene.cub to=location.pvl','camstats from=scene.cub to=summary.pvl']
    for theme,source,ingest in [
        ('MGS',inputs('mgs/mocproc/case01','ab102401.img'),'moc2isis from=ab102401.img to=scene.cub'),
        ('Viking2',inputs('viking/vik2isis/imq','f319b18.imq'),'vik2isis from=f319b18.imq to=scene.cub'),
        ('Viking1',{'scene.cub':'camstats/camstats-default.cub'},''),
        ('Hayabusa2',{'raw.fit':'hyb2onc2isis/hyb2_onc_20151203_000006_w2f_l2a.fit'},'hyb2onc2isis from=raw.fit to=scene.cub')]:
        steps=([ingest] if ingest else [])+['spiceinit from=scene.cub shape=ellipsoid']+follow
        if theme=='Hayabusa2':
            # W2 wide field during the Earth swing-by. The boresight is off the limb.
            steps=steps[:-2]+['skypt from=scene.cub sample=512 line=512 to=sky.pvl']
        case('geom-'+theme,'spiceinit',source,steps,['sky.pvl'] if theme=='Hayabusa2' else ['location.pvl','summary.pvl'],kind='navigation',timeout=480)
    for f,path in inputs('messenger/mdisedrinfo/multi','*.cub').items():
        # Off-limb Venus flyby and sky images need a celestial pointing query.
        center={'EN0089576657M.cub':512,'EW0061073619F.cub':256}.get(f)
        check=[f'skypt from=scene.cub sample={center} line={center} to=sky.pvl'] if center else follow
        case('geom-MDIS-'+Path(f).stem,'spiceinit',{'scene.cub':path},['spiceinit from=scene.cub shape=ellipsoid']+check,
             ['sky.pvl'] if center else ['location.pvl','summary.pvl'],kind='navigation',timeout=480)
    for c in json.loads((build/'more_cases.json').read_bytes()):
        if not c['id'].startswith('S-themis-') or 'RDR' not in c['id']:continue
        cube='product.odd.cub' if '-V' in c['id'] else 'product.cub'
        steps=[c['steps'][0],['spiceinit','from='+cube,'shape=ellipsoid'],'campt from='+cube+' to=location.pvl']
        case('geom-'+c['id'][2:],'spiceinit',c['inputs'],steps,['location.pvl'],kind='navigation',timeout=480)
if __name__=='__main__':
    geometry()
    finish('missions')
