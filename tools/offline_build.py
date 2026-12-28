"""Rebuild the Windows runtime on a compatible Linux host from the frozen source kit."""
from pathlib import Path
import argparse,hashlib,json,os,shutil,subprocess,sys,zipfile
commit='4f24a9ac5e51c736ba8822f9e3402ea26c721405'
def digest(path):
    with path.open('rb') as fp:return hashlib.file_digest(fp,'sha256').hexdigest()
def setup(build,archive):
    sdk=build/'inputs'
    completed=build/'inputs.sha256'
    with zipfile.ZipFile(archive) as z:
        obj=json.loads(z.read('manifest.json'))
        if sorted(z.namelist())!=sorted([*obj,'manifest.json']):raise ValueError('Unexpected input inventory')
        for name,sha in obj.items():
            if (not name.startswith(('archives/','host-debs/','vendor/','headers/','generated/'))
                or '\\' in name or any(k in ('','.','..')for k in name.split('/'))):
                raise ValueError('Unexpected archive entry')
            dest=sdk/name
            if dest.is_symlink() or not dest.resolve().is_relative_to(sdk):raise ValueError('Unexpected path')
            if not dest.is_file():z.extract(name,sdk)
            if digest(dest)!=sha:raise ValueError('Unexpected input file '+name)
    for p in sorted((sdk/'host-debs').glob('*.deb')):
        subprocess.run(['dpkg-deb','-x',p,build/'toolchain'],check=True)
    completed.write_text(digest(archive)+'\n')
def environment(build):
    sdk=build/'inputs'
    env=dict(os.environ)
    for k in ('PYTHONPATH','PYTHONHOME','ISIS_PORT_INSTALL','LD_PRELOAD','LD_LIBRARY_PATH','WINEPREFIX'):
        env.pop(k,None)
    env.update(ISIS_PORT_BUILD=build,ISIS_SOURCE=build/'sources'/('ISIS3-'+commit)/'isis',
          ISIS_HOST_TOOLCHAIN=build/'toolchain/usr',ISIS_PORT_VENDOR=sdk/'vendor',
          ISIS_LINUX_ROOT=sdk/'headers',ISIS_PORT_CODEGEN=sdk/'generated',
          ISIS_PORT_FONT=sdk/'headers/share/fonts/NotoSans-Regular.ttf',
          ISIS_PORT_FONT_LICENSE=sdk/'headers/share/licenses/fonts-noto-core/copyright')
    return env
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('inputs',type=Path,help='Build-inputs.zip from the same source package')
    p.add_argument('work',type=Path,help='New build tree or existing tree from this archive')
    p.add_argument('--jobs',type=int,default=4)
    p.add_argument('--prepare',action='store_true',help='Extract, generate and verify prerequisites only')
    p.add_argument('--with-tests',action='store_true',help='Additionally link the upstream GoogleTest runner')
    p.add_argument('--with-objects',action='store_true',help='Also compile the separate original unitTest programs')
    p.add_argument('--use-checked-in',action='store_true',help='Build existing C++ units from windows-src instead of reapplying patches')
    opt=p.parse_args()
    if os.name!='posix' or sys.version_info<(3,14) or not __debug__:raise RuntimeError('Require Linux, Python 3.14+, assertions enabled')
    root=opt.work.resolve()
    archive=opt.inputs.resolve(strict=True)
    tools=Path(__file__).resolve().parent
    if not root.is_dir():root.mkdir(parents=True)
    if not (root/'inputs.sha256').is_file():
        if any(root.iterdir()):raise ValueError('Use a fresh directory for the first extraction')
        setup(root,archive)
    elif digest(archive)!=(root/'inputs.sha256').read_text().strip():
        raise ValueError('Use a separate directory for different inputs')
    env=environment(root)
    env['ISIS_USE_CHECKED_IN']='1' if opt.use_checked_in else '0'
    sdk=root/'inputs'
    def run(*args):subprocess.run(args,cwd=root,env=env,check=True)
    def recipe(name,*args):run(sys.executable,'-B',tools/(name+'.py'),*args)
    recipe('bootstrap','--upstream','--archives',sdk/'archives')
    recipe('rebuild','--proto-only')
    if opt.prepare:
        recipe('stage')
        recipe('foundation')
        recipe('missions')
        recipe('support')
        recipe('compile')
        recipe('bindings')
        recipe('angles')
        print('Prepared Windows sources and build tools',flush=True)
        return
    recipe('rebuild','--jobs',str(max(1,opt.jobs)))
    if opt.with_tests:
        origin,=(sdk/'archives').glob('googletest-v*.tar.gz')
        shutil.copy2(origin,root/'net'/origin.name)
        recipe('upstream_cpp')
        run(root/'toolchain/usr/bin/ninja','-f','build/gtest.ninja','-j',str(max(1,opt.jobs)))
    if opt.with_objects:
        recipe('object_build')
        run(root/'toolchain/usr/bin/ninja','-f','build/object-pe.ninja','-k','0','-j',str(max(1,opt.jobs)))
    print('Native runtime available at',root/'install',flush=True)

if __name__=='__main__':main()
