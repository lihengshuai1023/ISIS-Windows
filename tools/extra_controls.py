"""Audit the separate offline-resume and public download checks. No device access."""
from pathlib import Path
import re,json
from review import readrun
from inventory import readplan
from package_identity import filehash

def read(file):return json.loads(file.read_bytes())

def recovery(kit,base,original,simulation):
    proof=read(base)
    plan,digest=readplan(kit)
    version=read(kit/'release.json')['id']
    if (proof['plan_sha256']!=digest or proof['build']!=version or not proof['offline'] or
        not proof['platform'].startswith('Wine ')):
        raise ValueError('Recovery evidence is from another release')
    first=proof['original']
    second=proof['continued']
    if first==second or not all(re.fullmatch(r'\d{8}-\d{6}Z-[a-f0-9]{8}',s)for s in [first,second]):
        raise ValueError('Invalid batch identifiers')
    before=original/first
    partial=simulation/first
    after=simulation/second
    report={}
    for folder,key in ((before,'first'),(partial,'damaged'),(after,'continued')):
        value=readrun(folder,plan,digest,version)
        if (not value['offline'] or value['platform']!=proof['platform'] or value['selected']!=21 or
            filehash(folder/'results.jsonl')!=proof[key+'_sha256']):
            raise ValueError('Recovery inputs changed '+key)
        if key=='damaged':
            if (value['finished'] or set(value['pending'])!=set(proof['intentionally_invalid']) or
                set(value['pending'])!={'CLI-campt','T-cnettable-append'} or
                not any('UnicodeDecodeError' in v for v in value['consistency']) or
                'Damaged record CLI-campt' not in value['consistency']):
                raise ValueError('Missing controlled interruption')
        elif (not value['finished'] or value['counts']!=proof['counts'] or
            value['consistency']!=[str(len(value['unselected']))+' package cases were not selected']):
            raise ValueError('Incomplete filtered test '+key)
        report[key]=value
    old=report['first']
    resumed=report['continued']
    if (old['reused_ids'] or resumed['resumed_from']!=first or sorted(resumed['reused_ids'])!=proof['reused']
        or len(proof['reused'])!=13 or len(set(proof['reused']))!=13):
        raise ValueError('Invalid reused record list')
    def rows(path):
        return {v['id']:v for v in map(json.loads,(path/'results.jsonl').read_bytes().splitlines())}
    initial,current=rows(before),rows(after)
    if (initial.keys()!=current.keys() or any(current[k]!=initial[k]for k in proof['reused'])
        or any(current[k]['status']!=initial[k]['status']for k in current)
        or {k:r['status']for k,r in current.items() if k not in proof['reused']}!=proof['repeat']
        or any(proof['repeat'].get(k)!='PASS'for k in proof['intentionally_invalid'])
        or {k for k,r in current.items() if r['status']=='SKIP'}!={'WEB-USGS','WEB-SpiceQL','WEB-Terrain'}
        or current['WEB-loopback']['status']!='PASS'):
        raise ValueError('Unexpected results after resume')
    return proof

def download(kit,folder,log):
    # Only the small public leap-seconds kernel was requested. The real
    # service transfer is separate from the test suite's local rclone copy.
    name='base/kernels/lsk/naif0012.tls'
    path=folder/name
    local=kit/'data'/name
    files=[p for p in folder.rglob('*') if p.is_file()]
    config=kit/'etc/isis/rclone.conf'
    text=log.read_text(errors='replace')
    if (files!=[path] or path.stat().st_size!=5257 or path.read_bytes()!=local.read_bytes() or
        'asc_s3:asc-isisdata/usgs_data/base/' not in config.read_text() or
        not re.search(r'Transferred:\s+1 / 1,\s+100%',text) or
        'INFO  : kernels/lsk/naif0012.tls: Copied (new)' not in text):
        raise ValueError('Unverified public leap-seconds kernel')
    inputs=['bin/downloadIsisData.cmd','bin/downloadIsisData.py','bin/rclone.exe','etc/isis/rclone.conf']
    return dict(scope='Separate live public USGS S3 CLI check under Wine. Only one requested object. Does not count towards the three live service tests in Run-All.cmd.',
        arguments=['base','destination','-n','1','--include=/kernels/lsk/naif0012.tls','--max-depth=3','--log-level=INFO',
                   '--max-size=8Ki','--max-transfer=16Ki','--cutoff-mode=hard','--retries=1','--low-level-retries=2',
                   '--contimeout=20s','--timeout=45s'],
        files={k:filehash(kit/k) for k in inputs},key=name,bytes=path.stat().st_size,sha256=filehash(path),
        bundled_sha256=filehash(local),progress_log_sha256=filehash(log))

def barscale(kit,prefix,applications):
    """Supplement the disabled examples, without claiming an original truth comparison."""
    from layout import src,a
    import shlex
    linux,win=(read(prefix.with_name(prefix.name+mode)/'result.json') for mode in ('linux','wine'))
    replay=read(kit/'validation/linux-replay.json')['inputs']['programs']
    if (linux['stock']!=replay['barscale'] or linux['exe']!=applications['profile']['amended']['barscale']
        or linux['lib']!=replay['libisis.so'] or linux['crop']!=replay['crop'] or
        win['stock']!=win['exe'] or win['exe']!=filehash(kit/'bin/barscale.exe')
        or win['crop']!=filehash(kit/'bin/crop.exe') or win['lib']!=filehash(kit/'bin/isis.dll')
        or linux['inputs']!=win['inputs'] or win['inputs']!=dict(
              mercury=filehash(kit/'samples/upstream/photomet/EN0213240738M.lev1.cub'),
              mars=filehash(kit/'samples/network/cube1map.cub'))
        or linux['script']!=win['script'] or linux['script']!=filehash(a/'tools/barscale_control.py')):
        raise ValueError('Outdated barscale controls')
    makefile=src/'src/base/apps/barscale/tsts/padctr/Makefile'
    former=makefile.read_text().split('# OLD TEST COMMANDS:')[1].replace('#','').replace('\\',' ')
    params=shlex.split(former.split('>&')[0])[3:]
    crop=shlex.split(former.split('crop from=')[1].split('>')[0])[2:]
    trials=win['trials']
    if (linux['trials']!=trials or set(trials)!={'padctr','ontop'}
        or params!=trials['padctr']['parameters'][2:] or crop!=trials['padctr']['crop_parameters'][2:]
        or trials['padctr']['crop']['shape']!=[541,512] or trials['padctr']['unmodified']!=512*512
        or trials['ontop']['output']['shape']!=[484,547] or trials['ontop']['changed']<100):
        raise ValueError('Recheck supplemental barscale results')
    return dict(scope='Independent trials on temporary copies. Reuse the commented padctr parameters and '
                'same-named MDIS input from the photomet fixtures. The overlay is a related exercise on the '
                'packaged Mars map with different geometry. No old upstream image or interactive comparison assumed.',
                source=filehash(makefile),linux=linux,wine=win)
