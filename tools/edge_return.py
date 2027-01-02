"""Recheck the optional MOC control from the original local files and returned data."""
from pathlib import Path
import json,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'launchers/round10'))
from edge_check import inputs,measure,require,filehash

def verify(root,batch):
    spec=root/'validation/patch-edge'
    meta=json.loads((root/'release.json').read_bytes())
    require(filehash(spec/'control.json')==meta['edge_sha256'],'Wrong forward control')
    controls=json.loads((spec/'control.json').read_bytes())
    require(meta['id']==controls['release'],'Wrong main version')
    for name,digest in controls['files'].items():
        require(filehash(spec/name)==digest,'Control changed '+name)
    folder=batch/'MOC-edge'
    data=folder/'summary.json'
    require(not folder.is_symlink() and not data.is_symlink() and data.stat().st_size<=512*1024,
            'Missing or invalid MOC receipt')
    summary=json.loads(data.read_bytes())
    tests=measure(spec,batch,folder,inputs(batch),controls['tests'])
    outcome='MATCH' if all(r['status']=='MATCH' for r in tests.values()) else 'CHECK'
    wanted=dict(batch=batch.name,release=meta['id'],control=meta['edge_sha256'],status=outcome,tests=tests)
    require(summary==wanted,'MOC report does not agree with returned cubes')
    return dict(status=outcome,control=meta['edge_sha256'],restored={k:len(t['restored']) for k,t in tests.items()},
                outside={k:t['pixels'].get('over') for k,t in tests.items()})

if __name__=='__main__':print(verify(*(Path(p).resolve() for p in sys.argv[1:])))
