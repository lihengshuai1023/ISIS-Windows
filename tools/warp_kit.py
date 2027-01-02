"""Stage independent controls in a verified private copy of the round 9 kit."""
from pathlib import Path
import sys,secrets
from raster_kit import read,write,dump,readplan,inventory,controls,runtime_digest,filehash,repo,a
from layout import linux,build
from warp_review import IDS,MODES,corner,SKY,CORNER
from comparison import compare
from diagnosis import review_ids
from terrain_review import SCENES,SITE,TGO,PHOTO
from pixels import scan

SCRIPTS=('diagnosis','driver','run_suite','run_report','resume','terrain_review','warp_review','cassis_assertions')
def references(folder,plan,digest):
    items={c['id']:c for c in plan['cases']}
    bindings={'c148.so':filehash(build/'round7/c148.so'),
              'libreferencewarp.so':filehash(build/'reference-tools/bilinear/libreferencewarp.so')}
    out={}
    for key in IDS:
        case=items[key]
        name,=case['pixels']
        out[key]={}
        for mode in MODES:
            path=folder/(key+'-'+('default' if mode=='legacy' else mode))
            row=read(path.with_suffix('.json'))
            control=row['linux_control']
            libraries={k:v for k,v in bindings.items() if mode=='extended' or k=='c148.so'}
            if (row['id']!=key or row['status'] not in ('PASS','REVIEW') or
                    control['libraries']!=libraries or control['plan']!=digest or
                    control['log']!=filehash(path.with_suffix('.log')) or
                    control['program']!=filehash(linux/'bin'/case['app']) or
                    [s['tool'] for s in row['steps'] if s['exit']==0]!=[s[0] for s in case['steps']]):
                raise ValueError('Bad Linux replay '+key+' '+mode)
            px=scan(path/name)
            if px!={k:row['pixels'][name][k] for k in px}:raise ValueError('Wrong Linux image')
            if key==SKY and corner(path/name)!=CORNER[mode]:raise ValueError('Invalid sky coordinate')
            if mode=='legacy':
                ref=case.get('dem_pair',case)
                if px!=ref['pixels'][name] or compare(ref['reference'],row['observed'])[1]:
                    raise ValueError('Legacy output does not reproduce Linux '+key)
            fields,err=compare(row['observed'],row['observed'])
            if not fields or err:raise ValueError(key)
            out[key][mode]=dict(observed=row['observed'],pixels=px,fields=fields,source=control)
        if out[key]['extended']['pixels']==out[key]['legacy']['pixels']:raise ValueError(key)
    return out

def prepare(kit,base,replays):
    from osgeo import gdal
    gdal.UseExceptions()
    gdal.SetConfigOption('GDAL_PAM_ENABLED','NO')
    if kit==base or not kit.is_relative_to(repo/'dist') or kit.name!='ISIS-Full-Test' or any((kit/'results').iterdir()):
        raise ValueError('Separate local copy required')
    plan,digest=readplan(base)
    meta=read(base/'release.json')
    prior=meta['id']
    if meta['round']!=9 or digest!=meta['plan_sha256'] or len(inventory(plan))!=2050 or meta['warp_default']!='extended':
        raise ValueError('Unexpected release')
    if controls(kit)!=plan['diagnosis']['science_checks']:raise ValueError('Changed C++ controls')
    ids=list(dict.fromkeys((*IDS,*review_ids(plan),*SCENES,SITE,PHOTO,TGO)))
    if len(ids)!=29:raise ValueError(ids)
    plan['warp_review']=dict(ids=ids,controls=references(replays,plan,digest))
    if inventory(plan)!=inventory(readplan(base)[0]):raise ValueError('Primary tests changed')
    dump(kit/'tests/plan.json',plan)
    for name in SCRIPTS:
        write(kit/'tests'/(name+'.py'),(a/'tests'/(name+'.py')).read_bytes())
    write(kit/'tests/review-29-ids.txt',(''.join(k+'\r\n' for k in ids)).encode('ascii'))
    for name,path in [('Run-Review-29.cmd',kit),('Run-Review-29-root.cmd',kit.parent)]:
        source=a/'launchers/round10'/name
        write(path/'Run-Review-29.cmd',source.read_text().replace('\n','\r\n').encode('ascii'))
    write(kit.parent/'Run-All.cmd',(base.parent/'Run-All.cmd').read_bytes())
    if (kit/'validation/copy-id.txt').read_bytes()==(base/'validation/copy-id.txt').read_bytes():
        write(kit/'validation/copy-id.txt',('ISIS native Windows USB copy '+secrets.token_hex(24)+'\n').encode('ascii'))
    value=runtime_digest(kit)
    meta.update(round=10,previous_release=prior,plan_sha256=readplan(kit)[1],
                runtime_sha256=value,id='isis-10.0.0-asp4-win64-'+value)
    file=Path('validation/cassis-pixels/case.json')
    cassis=read(base/file)
    if cassis['release']!=prior or meta['cassis_extra_sha256']!=filehash(base/file):raise ValueError('Bad base')
    cassis['release']=meta['id']
    for name,h in cassis['files'].items():
        new=filehash(kit/name)
        if h!=new and name not in {'tests/'+stem+'.py' for stem in SCRIPTS}:raise ValueError(name)
        cassis['files'][name]=new
    dump(kit/file,cassis)
    meta['cassis_extra_sha256']=filehash(kit/file)
    dump(kit/'release.json',meta)
    print(meta['id'],len(ids),meta['plan_sha256'],flush=True)
if __name__=='__main__':prepare(*(Path(x).resolve() for x in sys.argv[1:]))
