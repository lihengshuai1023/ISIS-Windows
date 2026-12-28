"""Bind an independent CTX radiometric check to the five Linux raster streams."""
from pathlib import Path
import sys,json
from layout import a,build,linux
sys.path.insert(0,str(a/'tests'))
import ctx_check as ctx
from inventory import signature
from package_identity import filehash
dest=build/'ctx-reference.json'

def profile(root,plan):
    case,=[c for c in plan['cases'] if c['id']==ctx.KEY]
    paths=[a/'tests/ctx_check.py',Path(__file__),linux/'lib/libisis.so',linux/'lib/libcore.so',
           *[linux/'bin'/p for p in sorted(set(step[0]for step in case['steps']))]]
    assets=['mro/calibration/'+x for x in (ctx.LUT,*ctx.FLATS.values())]+[
        'base/kernels/lsk/naif0012.tls']
    name,=case['inputs'].values()
    if not name.startswith('@samples@/') or filehash(root/'samples'/name.split('/',1)[1])!=ctx.EDR:
        raise ValueError('Unexpected CTX input')
    return dict(scripts={p.name:filehash(p)for p in paths},inputs={k:filehash(root/'data'/k)for k in assets},
                products=case['pixels'],commands=case['steps'])

def attach(root,plan):
    r=json.loads(dest.read_bytes())
    if r['profile']!=profile(root,plan) or r['signature']!=signature(r['values']):
        raise ValueError('Recheck the independent CTX calibration')
    ctx.validate_reference(r['values'])
    return r

def main(root,folder):
    from pixels import scan
    from osgeo import gdal
    gdal.UseExceptions()
    plan=json.loads((root/'tests/plan.json').read_bytes())
    current=profile(root,plan)
    if len(current['products'])!=5:raise ValueError('Expected five CTX rasters')
    for name,expected in current['products'].items():
        if scan(folder/name)!=expected:raise ValueError('Reference pixels changed in '+name)
    values=ctx.check(root,folder)
    ctx.validate_reference(values)
    dest.write_text(json.dumps(dict(values=values,profile=current,signature=signature(values)),
                    indent=1,allow_nan=False)+'\n',encoding='utf8')
    print('Independent CTX control',attach(root,plan)['values'])
if __name__=='__main__':main(*(Path(p).resolve(strict=True)for p in sys.argv[1:]))
