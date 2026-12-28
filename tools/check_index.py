"""Check a SpiceQL HDF seed against the exact portable data tree, using h5py on the host."""
from pathlib import Path,PurePosixPath
import argparse,json,hashlib,os,shutil,h5py
def check(seed,data):
    result={}
    names=set()
    def visit(name,node):
        if not isinstance(node,h5py.Dataset):return
        if node.dtype.kind=='O':
            paths=list(node.asstr()[...])
            for value in paths:
                p=PurePosixPath(value)
                if p.is_absolute() or '\\' in value or ':' in value or '..' in p.parts or not (data/p).is_file():
                    raise ValueError((name,value))
                names.add(value)
            result[name]=len(paths)
        elif name.endswith('_kindex'):
            n=len(node.parent['path_index'])
            if not n or any(i>=n for i in node[...]):raise ValueError(name)
            key=name.split('/')[-1].split('_')[0]+'time'
            if len(node)!=len(node.parent[key]):raise ValueError(name)
    with h5py.File(seed,'r') as h:h.visititems(visit)
    if len(names)<100:raise ValueError('Incomplete SpiceQL index')
    return dict(sha256=hashlib.sha256(seed.read_bytes()).hexdigest(),paths=len(names),
                references=sum(result.values()),tables=len(result),groups=result)
if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('seed',type=Path)
    ap.add_argument('kit',type=Path)
    ap.add_argument('--install',action='store_true')
    o=ap.parse_args()
    report=check(o.seed,o.kit/'data')
    print({k:v for k,v in report.items() if k!='groups'})
    if o.install:
        goal=o.kit/'etc/SpiceQL/spiceqldb.hdf'
        temp=goal.with_suffix('.next')
        shutil.copyfile(o.seed,temp)
        if check(temp,o.kit/'data')!=report:raise ValueError(temp)
        os.replace(temp,goal)
        (o.kit/'validation/spiceql-index.json').write_text(json.dumps(report,indent=1)+'\n')
