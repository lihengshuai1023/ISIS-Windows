"""Assemble private copies of per-class fixtures without writing the source tree."""
from layout import *
from object_build import inventory,object_root,portable
from stage import update
import hashlib,shutil,zipfile,re,collections

def digest(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def local_files(key,folder):
    # Some tests read their own source and others enumerate a directory by
    # wildcard. Keep the original filenames. Never copy scripts or Makefiles.
    files={}
    for p in sorted(folder.rglob('*')):
        if not p.is_file() or (p.suffix.lower() in ('','.pdf','.pro','.proto') and p.name!='unitTestPrefs'):continue
        if p.is_symlink() or not re.fullmatch(r'[A-Za-z0-9_./-]+',p.relative_to(folder).as_posix()):raise ValueError(p)
        if p.suffix.lower()in ('.cpp','.h','.hpp') and key not in ('ProgramLauncher','SessionLog','FileName') and p.name!='unitTest.cpp':continue
        if p.suffix.lower() in ('.truth','.tol') and not p.name.startswith(key+'.truth'):continue
        files[p.relative_to(folder).as_posix()]=p
    if len(files)!=len({k.lower() for k in files}):raise ValueError('Windows case collision in '+key)
    return files

def stage():
    public=json.loads((object_root/'public.json').read_bytes())
    if public['errors']:raise ValueError('Unresolved source data')
    val=object_root/'ready/validation'
    media=val/'class-data'
    media.mkdir(parents=True,exist_ok=True)
    resources={}
    for name,f in sorted(public['files'].items()):
        tag=f['sha256']
        if not re.fullmatch(r'[a-f0-9]{64}',tag):raise ValueError(name)
        existing=out/'samples/fixtures'/tag[:2]/tag
        if existing.is_file():
            if digest(existing)!=tag:raise ValueError(existing)
            data='samples/fixtures/'+tag[:2]+'/'+tag
        else:
            p=media/tag
            orig=w/'assets'/name[5:] if f['source']=='mission' else (w/'official' if f['source']=='official' else src.parent)/name
            if not p.is_file():shutil.copyfile(orig,p)
            if digest(p)!=tag:raise ValueError(name)
            data='validation/class-data/'+tag
        resources[name]={**f,'path':data}
    entries=inventory()
    bundle=val/'class-fixtures.writing'
    with zipfile.ZipFile(bundle,'w',compression=zipfile.ZIP_DEFLATED)as z:
        for key,entry in entries.items():
            source=src.parent/entry['source']
            body=source.read_bytes().decode('utf8','surrogateescape')
            adapted=portable(key,body).encode('utf8','surrogateescape')
            files=local_files(key,source.parent)
            for name,p in files.items():
                z.writestr(zipfile.ZipInfo(key+'/'+name,(2025,1,1,0,0,0)),p.read_bytes(),compress_type=zipfile.ZIP_DEFLATED)
            tol=source.with_name(key+'.truth.TOL')
            excludes=files.get('unitTest.exclude')
            entry.update(folder=source.parent.relative_to(src.parent).as_posix(),
                adapted=source.read_bytes()!=adapted,compiled_source=hashlib.sha256(adapted).hexdigest(),
                abs_tol=float(tol.read_text().splitlines()[0]) if tol.exists() else 1e-8,
                exclusions=excludes.read_text().splitlines() if excludes else [],
                fixtures={k:digest(p) for k,p in files.items()},
                media={name:resources[name] for name in public['cases'].get(key,[])})
    os.replace(bundle,val/'class-fixtures.zip')
    update(val/'class-index.json',json.dumps(dict(cases=entries,fixtures=digest(val/'class-fixtures.zip'),
          inputs=resources,unresolved_names=public['missing']),sort_keys=True,indent=1)+'\n')
    active={r['path'].split('/')[-1] for r in resources.values() if r['path'].startswith('validation/')}
    unused={p.name for p in media.iterdir()}-active
    if unused:raise ValueError('Obsolete test media: '+repr(unused))
    print(len(entries),'tests',len(resources),'named inputs',len(active),'additional files',sum(p.stat().st_size for p in media.iterdir()),'bytes')
if __name__=='__main__':stage()
