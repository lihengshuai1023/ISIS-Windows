"""Run the upstream Python checks against the unpacked native runtime, without installing anything."""
from pathlib import Path
import argparse,hashlib,json,os,sys

SOURCES=('pytests/test_IsisDownload.py','python_bindings/tests/test_install.py')
FILES=('bin/python.exe','bin/isis.dll','bin/findFeaturesSegment.py','bin/downloadIsisData.py',
       'bin/rclone.exe','lib/python3.14/site-packages/astroset/_astroset.pyd',
       'lib/python3.14/site-packages/isiscore/_isiscore.pyd')
CASES=('test_rclone','test_rclone_unknown_exception','test_rclone_with_auth','test_module_import',
       'test_check_pip_install','test_app_install')

def digest(file):
    with file.open('rb') as fp:return hashlib.file_digest(fp,'sha256').hexdigest()

def profile(kit,source):
    return {'runner':digest(Path(__file__)),'inputs':{f:digest(source/f) for f in SOURCES},
            'binaries':{f:digest(kit/f) for f in FILES}}

def adapt(text):
    # Keep assertions and patches. The distributable has no global pip
    # command, no .py file association, and uses bin/downloadIsisData.py.
    if 'SourceFileLoader' in text:
        assert text.count('"../scripts/downloadIsisData"')==1
        return text.replace('"../scripts/downloadIsisData"',r'os.path.join(os.environ["ISISROOT"], "bin", "downloadIsisData.py")')
    assert text.count("['pip', 'show', package_name]")==1 and text.count("[app_name, '-H']")==1
    text=text.replace("['pip', 'show', package_name]",
        """[sys.executable, '-I', '-B', '-X', 'utf8', os.environ['ISIS_TEST_PIP'], 'show', package_name]""")
    return 'import os\n'+text.replace("[app_name, '-H']",
        """[sys.executable, '-I', '-B', '-X', 'utf8', os.path.join(os.environ['ISISROOT'],'bin',app_name), '-H']""")

def verify(kit,source,report):
    data=json.loads(report.read_bytes())
    if (data['profile']!=profile(kit,source) or data['cases']!={n:'passed' for n in CASES} or
        data['collected']!=len(CASES) or data['code']!=0):
        raise ValueError('Incomplete upstream Python tests')
    return data

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for opt in ('kit','work','source','extras'):parser.add_argument(opt,type=Path)
    opt=parser.parse_args()
    kit,work,source,extras=[x.resolve()for x in (opt.kit,opt.work,opt.source,opt.extras)]
    if os.name!='nt' or not __debug__ or not sys.flags.isolated or not Path(sys.executable).samefile(kit/'bin/python.exe'):
        raise RuntimeError('Use the Windows kit python.exe -I -B -X utf8')
    work.mkdir()
    for path in SOURCES:
        text=(source/path).read_text(encoding='utf8')
        (work/Path(path).name).write_text(adapt(text),encoding='utf8',newline='\n')
    sys.path.insert(0,str(kit/'tests'))
    import run_suite
    os.environ.update(run_suite.environment(work,True))
    os.environ.update(PYTEST_DISABLE_PLUGIN_AUTOLOAD='1',PIP_CONFIG_FILE=os.devnull,
                      PIP_DISABLE_PIP_VERSION_CHECK='1',PIP_NO_INDEX='1',
                      ISIS_TEST_PIP=str(extras/'pip/__main__.py'))
    os.chdir(work)
    sys.path.append(str(extras))
    import pytest,importlib.metadata
    info=dict(profile=profile(kit,source),cases={},collected=0,
              versions={mod:importlib.metadata.version(mod)for mod in
              ('pytest','iniconfig','packaging','pluggy','Pygments','colorama','pip')})
    class Recorder:
        def pytest_collection_finish(self,session):
            info['collected']=len(session.items)
        def pytest_runtest_logreport(self,report):
            if report.when=='call' or report.outcome!='passed':
                info['cases'][report.nodeid.split('::')[-1]]=report.outcome
    opts=['-q','-p','no:cacheprovider','--color=no','--tb=short',*[Path(f).name for f in SOURCES]]
    info['code']=int(pytest.main(opts,plugins=[Recorder()]))
    report=work/'result.json'
    report.write_bytes(json.dumps(info,indent=1).encode())
    verify(kit,source,report)
    print('Upstream Python checks',info['cases'])

if __name__=='__main__':main()
