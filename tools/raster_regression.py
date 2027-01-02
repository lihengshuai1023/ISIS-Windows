"""Negative controls for the extra raster checks, using local copies only."""
import copy,json,sys
from pathlib import Path
from review import readplan
from terrain_review import assess
from science_review import require

def negative(kit,batch):
    plan,_=readplan(kit)
    cases={c['id']:c for c in plan['cases']}
    refs=plan['terrain_controls']['linux_pixels']
    rejected={}
    for line in (batch/'results.jsonl').read_bytes().splitlines():
        original=json.loads(line)
        key=original['id']
        require(key in refs and key not in rejected,'Unexpected selection')
        def check(raw):return assess(kit,plan,cases[key],raw,batch/'logs')
        check(original)
        rejected[key]=0
        def reject(change):
            trial=copy.deepcopy(original)
            change(trial)
            try:check(trial)
            except (ValueError,KeyError,IndexError,TypeError):rejected[key]+=1
            else:raise AssertionError('Missed alteration '+key)
        reject(lambda r:r.update(status='FAIL'))
        reject(lambda r:r['steps'][0].update(exit=1))
        reject(lambda r:r['observed'].pop('files'))
        for name in refs[key]:
            reject(lambda r:r['raster_recheck'].pop(name))
            reject(lambda r:r['raster_recheck'][name].update(cube='0'*64))
            reject(lambda r:r['pixels'][name].update(sha256='0'*64))
            for change in (dict(over=1),dict(special=1),dict(status='FORMAT'),dict(max_ulp=2)):
                reject(lambda r:r['raster_recheck'][name]['pixels'].update(change))
    require(set(refs)==set(rejected),'Missing tests')
    return rejected

if __name__=='__main__':print(json.dumps(negative(*(Path(p) for p in sys.argv[1:]))))
