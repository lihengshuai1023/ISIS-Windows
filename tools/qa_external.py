"""Pin every separate ISISTESTDATA file used by the C++ test suite."""
from layout import *
from official import index,base
from catalog import download
from stage import update
import concurrent.futures,hashlib,re,shutil
def selection():
    unit='isis/src/base/unitTestData/'
    result={unit+k for k in ('CameraPointInfo/unitTest1.cub','dem.cub','hay_a_amica_5_itokawashape_v1_0_64q.bds','test_shape.bds')}
    result.add('isis/src/lro/apps/lronaccal/M1333276014R.cub')
    for i in range(1,9):
        result.add('isis/src/apollo/apps/apollopanstitcher/tsts/default/input/AS15_P_0177R10-%04d.cub'%i)
    for cpp in ('SensorUtilWrappersTests','SpiceRotationTests'):
        result.update(unit+'kernels/'+f for f in re.findall(r'kernels.push_back\(dir \+ "([^"]+)"\);',(src/'tests'/(cpp+'.cpp')).read_text()))
    text=(src/'tests/FunctionalTestsRingscam2map.cpp').read_text()
    result.update('isis/src/base/apps/ringscam2map/'+f for f in re.findall(r'testDataPath\("([^"]+)"\)',text))
    if len(result)!=41:raise ValueError(('Recheck associated data',len(result)))
    return result
def build_data():
    inv=index()
    files=sorted(selection())
    index_file=out/'validation/cpp-external.json'
    def asset(key):
        if not re.fullmatch(r'isis/src/[a-zA-Z0-9_./-]+',key) or '..' in key:raise ValueError(key)
        dest=out/'validation/unit-data'/key
        source=w/'official'/key
        sha=download((key,inv[key]),base)
        dest.parent.mkdir(exist_ok=True,parents=True)
        if not dest.exists():shutil.copyfile(source,dest)
        with dest.open('rb') as h:
            if hashlib.file_digest(h,'sha256').hexdigest()!=sha:raise ValueError('Invalid ISISTESTDATA file '+key)
        return dict(**inv[key],sha256=sha)
    with concurrent.futures.ThreadPoolExecutor(5)as pool:checks=dict(zip(files,pool.map(asset,files)))
    update(index_file,json.dumps(checks,indent=1)+'\n')
    print('Verified',len(checks),'separate upstream data files,',sum(v['bytes'] for v in checks.values()),'bytes',flush=True)
if __name__=='__main__':build_data()
