"""Run only binaries from the GCC examples directory against the bundled Linux reference."""
import os,sys,tempfile,json,shutil
from pathlib import Path
sdk=Path(__file__).resolve().parent
kit=Path(sys.executable).resolve().parents[1]
sys.path.insert(0,str(kit/'tests'))
from run_suite import environment,platform_name
from package_identity import filehash

def main():
    out=sdk/'out'
    if not out.is_dir():raise RuntimeError('Run Build-Examples.cmd first')
    dll=filehash(kit/'bin/isis.dll')
    if dll!=json.loads((sdk/'sdk-info.json').read_bytes())['isis.dll']:
        raise ValueError('The SDK is from a different ISIS build')
    cases={c['id']:c for c in json.loads((kit/'tests/plan.json').read_bytes())['cases']}
    log={'platform':platform_name(),'library':dll,'commands':[],'checks':0,'differences':[]}
    result=out/'test.json'
    result.write_text(json.dumps(dict(log,status='STARTED')),encoding='utf-8')
    with tempfile.TemporaryDirectory(prefix='sdk-') as folder,os.add_dll_directory(str(kit/'bin')):
        scene=Path(folder)
        env=environment(scene,True)
        os.environ.update(env)
        from driver import run_process
        from checks import inspect_file,compare,radiometry
        (scene/'cache').mkdir()
        shutil.copyfile(kit/'etc/SpiceQL/spiceqldb.hdf',scene/'cache/spiceqldb.hdf')
        def command(tool,*args):
            exe=out/(tool+'.exe')
            row=run_process([str(exe),*args],scene,env,600)
            (out/(tool+'.log')).write_text(row.pop('text'),encoding='utf-8')
            row.update(app=tool,sha256=filehash(exe))
            log['commands'].append(row)
            print(tool,'exit',row['exit'],flush=True)
            if row['exit']:raise ValueError('Check out/'+tool+'.log')
        def check(key,path,expected):
            expected_fields=cases[key]['reference']['files'][expected]
            actual=inspect_file(scene/path)
            if 'radiometry' in expected_fields:actual['radiometry']=radiometry(scene/path)
            if path=='scene.cub':log['camera']=actual.get('labels',{})
            count,diffs=compare(expected_fields,actual)
            if count<10:raise ValueError('Insufficient measurements for '+key)
            log['checks']+=count
            log['differences'].extend(diffs)
        def sample(key,source):
            prefix,rel=cases[key]['inputs'][source].split('/',1)
            if prefix!='@samples@' or '..' in Path(rel).parts:raise ValueError(source)
            src=(kit/'samples'/rel).resolve(strict=True)
            if not src.is_relative_to(kit/'samples'):raise ValueError(source)
            return src
        shutil.copyfile(sample('T-stats-default','input/isisTruth.cub'),scene/'truth.cub')
        command('stats','from=truth.cub','to=stats.pvl')
        check('T-stats-default','stats.pvl','output/stats.pvl')
        shutil.copyfile(sample('S-CTX-system','scene.cub'),scene/'scene.cub')
        command('spiceinit','from=scene.cub','shape=system')
        command('campt','from=scene.cub','to=ground.pvl')
        check('S-CTX-system','ground.pvl','ground.pvl')
        check('S-CTX-system','scene.cub','scene.cub')
    log['status']='REVIEW' if log['differences'] else 'PASS'
    result.write_text(json.dumps(log,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    print(log['status'],log['checks'],'checks,',len(log['differences']),'differences. See out/test.json')
    return int(log['status']!='PASS')
if __name__=='__main__':sys.exit(main())
