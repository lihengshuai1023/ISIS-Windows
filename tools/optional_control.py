"""Linux comparison for the optional I/O checks. Build reference_tools.py --optional first."""
from layout import *
from pathlib import Path
import sys, tempfile, shutil
sys.path.insert(0,str(a/'tests'))
from optional_io import run,digest
from inventory import signature

def profile(root):
    exe=build/'reference-tools/argtypes'
    sources=[a/'tests/optional_io.py',a/'tools/aml_fixes.py',a/'tools/reference_tools.py',Path(__file__)]
    programs=[exe/x for x in ('appjit','isisexport','jitterfit','spicefit','lronacpho')]
    programs.extend([linux/'bin/makecube',linux/'bin/cubeit',linux/'lib/libisis.so',linux/'lib/liblro.so'])
    inputs=[root/'validation/cpp-data.zip',root/'samples/upstream/lronacpho/M143947267L.cal.echo.crop.cub',
            root/'samples/upstream/lronacpho/NAC_PHO_LROC_Empirical.0001.pvl']
    return {item.name:digest(item) for item in sources+programs+inputs}

def attach(root):
    record=json.loads((build/'optional-control.json').read_bytes())
    if record['files']!=profile(root) or signature(record['results'])!=record['signature']:
        raise ValueError('Recompute the amended Linux IO comparison first')
    return record

def main():
    root=Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory(prefix='optional-',dir=w/'scratch') as folder:
        directory=Path(folder)
        env=dict(os.environ,HOME=str(directory),TEMPORARY=str(directory),TMPDIR=str(directory),
                 ISISROOT=str(linux),ISISDATA=str(root/'data'),SPICEQL_CACHE_DIR=str(directory/'cache'),
                 PWD=str(directory/'trial'))
        (directory/'cache').mkdir()
        shutil.copyfile(root/'etc/SpiceQL/spiceqldb.hdf',directory/'cache/spiceqldb.hdf')
        observed=run(root,directory/'trial',env,build/'reference-tools/argtypes')
        record=dict(files=profile(root),results=observed,signature=signature(observed))
        path=build/'optional-control.json'
        path.write_bytes((json.dumps(record,indent=1,sort_keys=True,allow_nan=False)+'\n').encode())
        if attach(root)!=record:raise ValueError('Corrupt optional IO record')
        print('Amended Linux reference',record['signature'],observed['jitterfit']['statistics']['Successful'],
              'successful registrations,',observed['lronacpho']['samples'],'NAC pixels per output,',
              len(observed['rejected']),'invalid requests rejected')

if __name__=='__main__':main()
