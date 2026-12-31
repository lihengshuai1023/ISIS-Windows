"""Assemble a clean portable directory from a native installation."""
from pathlib import Path
import argparse, shutil, hashlib
p=argparse.ArgumentParser()
p.add_argument('install',type=Path)
p.add_argument('notices',type=Path)
p.add_argument('destination',type=Path)
args=p.parse_args()
src=args.install.resolve()
out=args.destination.resolve()
here=Path(__file__).resolve().parent
out.mkdir(parents=True)
for d in ['bin','lib','etc','3rdParty','appdata','share']:
    shutil.copytree(src/d,out/d,ignore=shutil.ignore_patterns('spiceqldb.hdf','pvl-check.exe','__pycache__','*.pyc'))
for f in ['IsisPreferences','ale_version.txt','isis_version.txt']:
    shutil.copyfile(src/f,out/f)
shutil.copyfile(args.notices,out/'Notices.zip')
(out/'launcher').mkdir()
shutil.copyfile(here/'environment.py',out/'launcher/environment.py')
for f in [*here.glob('*.cmd'),here.parent/'launchers/Index-Data.cmd',here/'START-HERE.txt']:
    (out/f.name).write_text(f.read_text(encoding='utf8'),encoding='utf-8-sig' if f.suffix=='.txt' else 'ascii',newline='\r\n')
apps=sorted(f.stem for f in (out/'bin').glob('*.exe') if (out/'bin/xml'/f.with_suffix('.xml').name).exists())
if len(apps)!=367:raise RuntimeError(len(apps))
(out/'COMMANDS.txt').write_text('\n'.join(apps)+'\n',encoding='utf8')
with (out/'SHA256SUMS').open('w',encoding='utf8') as sums:
    for f in sorted(out.rglob('*')):
        if f.is_file() and f.name!='SHA256SUMS':
            with f.open('rb') as stream: sha=hashlib.file_digest(stream,'sha256').hexdigest()
            print(sha,'',f.relative_to(out).as_posix(),file=sums)
print(len(apps),'ISIS applications')
