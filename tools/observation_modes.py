"""Additional observing modes using five CaSSIS frames, two HiRISE CCDs and the full CTX sample.

Build these from the original upstream test descriptions before materializing.
Both upstream regressions keep their original parameters and verdicts.
"""
from layout import build,json
from stage import update

def prepare():
    cases={c['id']:c for c in json.loads((build/'official_cases.json').read_bytes())}
    cassis=cases['T-tgocassismos-default']['inputs']
    if len(cassis)!=5 or not all(k.endswith('_equi.cub') for k in cassis):
        raise ValueError('Expected five projected CaSSIS frames')
    mosaic=dict(id='S-CaSSIS-beneath',app='tgocassismos',kind='science',
                inputs=cassis,steps=[['@list','input/*.cub','output/mosaic.lis'],
                    ['tgocassismos','fromlist=output/mosaic.lis','to=output/tgocassismos.cub',
                    'priority=beneath','grange=user','minlat=-12.70','maxlat=-12.40',
                    'minlon=175.55','maxlon=176.05']],
                required=['output/tgocassismos.cub','output/tgocassismos_tracking.cub'])
    source=cases['T-hijitter-withCrop']['inputs']
    frames=['input/PSP_007556_2010_RED'+str(n)+'.balance.cropped.cub' for n in (4,5)]
    jitter='input/PSP_007556_2010.cropped.txt'
    regdef='input/hijitreg.p0745.s1570.def'
    pair=dict(id='S-HiRISE-pair-real',app='hijitter',kind='science',
              inputs={name:source[name] for name in [*frames,jitter,regdef]},
              steps=[['cubeatt','from='+frames[0],'to=red4.cub+real'],
                     ['cubeatt','from='+frames[1],'to=red5.cub+real'],
                     ['hijitter','fromlist=files.lis','master=5','jitter='+jitter,
                      'regdef='+regdef,'crop=true','tolist=out.lis']],
              write={'files.lis':'red4.cub\nred5.cub\n',
                     'out.lis':'output/red4.cub\noutput/red5.cub\n'},
              timeout=1800,stable_warp=True,required=['output/red4.cub','output/red5.cub'])
    ctx_source=cases['T-mroctx2isis-default']['inputs']
    edr='input/P01_001473_2479_XI_67N185W.img'
    if list(ctx_source)!=[edr]:raise ValueError('Expected the original P01 CTX observation')
    ctx=dict(id='S-CTX-P01-chain',app='mroctx2isis',kind='science',timeout=1200,
        inputs=ctx_source,steps=[
        ['mroctx2isis','from='+edr,'to=raw.cub'],
        ['spiceinit','from=raw.cub','shape=system','attach=true'],
        ['ctxcal','from=raw.cub','to=iof.cub'],
        ['ctxcal','from=raw.cub','to=p01.cub','flatfile=@data@/mro/calibration/ctxFlatFiles/P01.flat.cub'],
        ['ctxevenodd','from=iof.cub','to=balanced.cub'],
        ['campt','from=balanced.cub','to=ground.pvl'],
        ['cam2map','from=balanced.cub','to=projected.cub','pixres=mpp','resolution=25'],
        ['stats','from=projected.cub','to=summary.pvl']],
        required=['raw.cub','iof.cub','p01.cub','balanced.cub','ground.pvl','projected.cub','summary.pvl'])
    update(build/'observations_cases.json',json.dumps([mosaic,pair,ctx],indent=1)+'\n')

if __name__=='__main__':prepare()
