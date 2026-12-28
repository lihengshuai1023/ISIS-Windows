"""Test a mapped kit with a separate Windows temp directory containing Chinese text and spaces."""
from pathlib import Path
import argparse,hashlib,json,os,subprocess,tempfile,sys

IDS=(
    'CHECK-SpiceQL',
    'CHECK-bindings',
    'CHECK-download',
    'CHECK-equalizer',
    'CHECK-external-index',
    'CHECK-filesystem',
    'CHECK-jpeg',
    'CHECK-mockup',
    'CHECK-plugins',
    'CHECK-segments',
    'CHECK-unicode',
    'CLI-campt',
    'CLI-hyb2onccal',
    'CLI-spiceinit',
    'CLI-stats',
    'CPP-BlobTests',
    'CPP-PvlKeywordTests',
    'OBJ-Mariner10Camera',
    'OBJ-NaifDskShape',
    'OBJ-RosettaVirtisCamera',
    'OBJ-TextFile',
    'OBJ-UserInterface',
    'S-Apollo15-system',
    'S-CTX-cam2map',
    'S-CTX-user',
    'S-ShadowCam-system',
    'S-model-marsLineScanProj',
    'S-network-cnetstats',
    'T-cnet2dem-default',
    'T-cnettable-append',
    'WEB-loopback',
)
PROFILE={'non_ascii':True,'space':True,'separate_drive':True,'kit_at_drive_root':True}

def read(file):return json.loads(file.read_bytes())

SAMPLES=('S-CTX-P01-chain','S-HiRISE-pair-real','T-cnettable-append')

def sample_files(kit,case_id):
    case,=[c for c in read(kit/'tests/plan.json')['cases'] if c['id']==case_id]
    catalog=read(kit/'validation/science-data.json')
    return {name:catalog[value.replace('@samples@/','samples/')][1] for name,value in case['inputs'].items()}

def copy_trial(kit,parent,env):
    records={}
    for key in SAMPLES:
        dest=parent/('拷贝 数据 '+key)
        cmd=[sys.executable,'-I','-B','-X','utf8',str(kit/'tests/copy_samples.py'),key,str(dest)]
        subprocess.run(cmd,cwd=kit,env=env,check=True)
        repeat=subprocess.run(cmd,cwd=kit,env=env,capture_output=True)
        if repeat.returncode!=1 or b'Choose a new folder' not in repeat.stderr:
            raise ValueError('Expected refusal to overwrite the example files')
        records[key]={}
        for file in dest.rglob('*'):
            if file.is_file():
                with file.open('rb') as src:
                    records[key][file.relative_to(dest).as_posix()]=hashlib.file_digest(src,'sha256').hexdigest()
        if records[key]!=sample_files(kit,key):
            raise ValueError('Wrong named sample set for '+key)
    return records

def trial(kit,results):
    if os.name!='nt' or kit.parent!=Path(kit.anchor) or kit.name!='ISIS-Full-Test':
        raise ValueError('Use a mapped Windows drive and a separate scratch area')
    if not Path(sys.executable).samefile(kit/'bin/python.exe'):
        raise ValueError('Use the Windows kit python')
    results.mkdir()
    selected=results/'ids.txt'
    selected.write_text('\n'.join(IDS)+'\n',encoding='utf8')
    # Wine can overwrite TMP/TEMP inherited from the Linux process. Set the
    # variables in the child of a running Windows process and check the actual
    # path selected by tempfile inside the test runner.
    with tempfile.TemporaryDirectory(prefix='影像 验证-') as area:
        parent=Path(area)
        if parent.drive.lower()==kit.drive.lower():
            raise ValueError('Expected a local temporary drive separate from the test kit')
        env=dict(os.environ,TMP=area,TEMP=area,TMPDIR=area,ISIS_NONINTERACTIVE='1')
        samples=copy_trial(kit,parent,env)
        (results/'samples.json').write_text(json.dumps(samples,sort_keys=True),encoding='utf8')
        cmd=[env['COMSPEC'],'/d','/c',str(kit/'Run-Offline.cmd'),'--headless','--keep-logs',
              '--jobs','2','--ids',str(selected),'--results',str(results)]
        proc=subprocess.run(cmd,cwd=kit,env=env,check=False,stdin=subprocess.DEVNULL)
    run=results/(results/'LATEST.txt').read_text().strip()
    meta=read(run/'run.json')
    if not meta.get('finished') or meta['work_profile']!=PROFILE or sorted(meta['tests'])!=list(IDS):
        raise ValueError('Incomplete or unexpected localization test')
    print('Windows working-directory checks',meta['work_profile'],meta['counts'],flush=True)
    return proc.returncode

def audit(kit,results):
    from review import readrun
    from inventory import readplan
    from package_identity import filehash
    plan,tag=readplan(kit)
    ident=(results/'LATEST.txt').read_text().strip()
    run=results/ident
    meta=read(run/'run.json')
    release=read(kit/'release.json')['id']
    report=readrun(run,plan,tag,release)
    if (not report['platform'].startswith('Wine ') or not report['offline'] or not report['finished']
        or report['pending'] or report['reused_ids'] or report['reported']!=len(IDS) or
        report['consistency']!=[str(len(report['unselected']))+' package cases were not selected'] or
        meta['work_profile']!=PROFILE or sorted(meta['tests'])!=list(IDS)):
        raise ValueError('Missing or inconsistent Windows localization evidence')
    rows={r['id']:r['status'] for r in map(json.loads,(run/'results.jsonl').read_bytes().splitlines())}
    if sorted(rows)!=list(IDS):raise ValueError('Wrong localization test list')
    samples=read(results/'samples.json')
    if samples!={key:sample_files(kit,key) for key in SAMPLES}:raise ValueError('Sample extraction mismatch')
    return dict(samples=samples,scope='Additional offline subset under Wine. Not a physical USB or Windows hardware test.',
                work_profile=PROFILE,release=release,plan=tag,run=ident,counts=report['counts'],cases=rows,
                script=filehash(Path(__file__)),journal=filehash(run/'results.jsonl'))

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kit',type=Path)
    parser.add_argument('results',type=Path)
    args=parser.parse_args()
    sys.exit(trial(args.kit.resolve(),args.results.resolve()))
