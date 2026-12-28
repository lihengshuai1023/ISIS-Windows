"""Bind a run to its actual binaries, plugins, libraries, resources, scripts and plan."""
import hashlib,json,os,re,time
from pathlib import Path

def filehash(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def runtime_files(root):
    files=set()
    for folder in ('bin','3rdParty','appdata','etc','lib','share','tests','validation/unit-data','validation/class-bin'):
        for current,dirs,listing in os.walk(root/folder):
            dirs[:]=[d for d in dirs if d!='__pycache__']
            for fn in listing:
                if fn.endswith(('.pyc','.pyo')) or fn.casefold() in ('desktop.ini','thumbs.db','.ds_store'):continue
                files.add((Path(current)/fn).relative_to(root).as_posix())
    for f in root.glob('*.cmd'):files.add(f.name)
    files.update(('IsisPreferences','TestPreferences','isis_version.txt','ale_version.txt','validation/model_probe.exe'))
    for name in ('isis-tests.exe','class-index.json','class-fixtures.zip','class-linux.zip','cpp-data.zip','cpp-data.json','cpp-external.json','cpp-missions.json','cpp-orbits.json','cpp-linux.json','science-data.json','published-cubes.zip','outputs.zip','public-text.zip'):
        if (root/'validation'/name).is_file():files.add('validation/'+name)
    return sorted(files)

def runtime_digest(root,show=False,progress=None):
    next_call=0.0
    digest=hashlib.sha256()
    files=runtime_files(root)
    for i,fn in enumerate(files,1):
        if progress and time.monotonic()>=next_call:
            progress()
            next_call=time.monotonic()+35
        if show and i%1500==0:print(f'Checking native files  {i}/{len(files)}',flush=True)
        digest.update((filehash(root/fn)+'  '+fn+'\n').encode('utf8'))
    return digest.hexdigest()

def science_files(root):
    for directory in ('data','samples','validation/pixels','validation/class-data'):
        for path in sorted((root/directory).rglob('*')):
            if path.name.casefold() in ('desktop.ini','thumbs.db','.ds_store'):continue
            if path.is_symlink():raise ValueError('Unexpected link '+str(path))
            if path.is_file():yield path.relative_to(root).as_posix(),path

def science_index(root):
    files={name:[p.stat().st_size,filehash(p)] for name,p in science_files(root)}
    if not files:raise ValueError('Missing scientific inputs')
    index=root/'validation/science-data.json'
    index.write_bytes((json.dumps(files,sort_keys=True,indent=1)+'\n').encode('utf-8'))
    return dict(files=len(files),bytes=sum(v[0] for v in files.values()),sha256=filehash(index))

def check_science(root,deep=False,show=False,progress=None):
    next_call=0.0
    index=root/'validation/science-data.json'
    files=json.loads(index.read_bytes())
    if not files:raise ValueError('Empty science file inventory')
    if show:
        mode='Reading and checking all test data before reusing results' if deep else 'Checking the test data inventory'
        print(mode,'...',flush=True)
    start=0
    for name,p in science_files(root):
        if progress and time.monotonic()>=next_call:
            progress()
            next_call=time.monotonic()+35
        expected=files.pop(name,None)
        if expected is None or expected[0]!=p.stat().st_size or (deep and filehash(p)!=expected[1]):
            raise ValueError('Test data changed: '+name+'. Run Verify-Package.cmd.')
        if show and deep:
            if (start+expected[0])//2**30>start//2**30:
                print('Data verified',round((start+expected[0])/2**30,1),'GiB',flush=True)
            start+=expected[0]
    if files:raise ValueError('Missing test data: '+next(iter(files)))

def identity(root,plan_hash,show=False,resuming=False,progress=None):
    release=root/'release.json'
    if show:print('Checking the programs, libraries and test plan before starting...',flush=True)
    value=runtime_digest(root,show,progress)
    if not release.is_file():return 'development-'+value
    metadata=json.loads(release.read_bytes())
    if metadata['plan_sha256']!=plan_hash:raise ValueError('Damaged test plan')
    if not re.fullmatch(r'isis-10\.0\.0-asp4-win64-[a-f0-9]{64}',metadata['id']):
        raise ValueError('Unrecognized Windows build ID')
    if metadata['runtime_sha256']!=value or metadata['id']!='isis-10.0.0-asp4-win64-'+value:
        raise ValueError('The runtime differs from the original build. Run Verify-Package.cmd to locate changed files.')
    if 'science_data' in metadata or (root/'validation/science-data.json').exists():
        check_science(root,deep=resuming,show=show,progress=progress)
    return metadata['id']
