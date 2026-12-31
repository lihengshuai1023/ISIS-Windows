"""Compile and replay the camera variance tests using a traced radii.raw.

Run with build <directory> <radii.raw>. Run the resulting radius_verify.exe
in the directory with the tested runtime bin on PATH, then repeat this
script with check <directory> <radii.raw>. The executable links to the
real ISIS Statistics class and the port's staged CameraStatistics header.
"""
from layout import *
import argparse,subprocess
from radius_control import analyze
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('task',choices=['build','check'])
p.add_argument('folder',type=Path)
p.add_argument('stream',type=Path)
opt=p.parse_args()
folder=opt.folder.resolve()
folder.mkdir(exist_ok=True,parents=True)
data=opt.stream.read_bytes()
analyze(data)
import math,random,struct,statistics
values=[r for x,y,r in struct.iter_unpack('<iid',data)]
rng=random.Random(3420000)
base=3400000.
all_sets={'empty':[],'invalid':[-1.]*10,'one':[base],'one_with_null':[-1.,base,-1.],'two':[base,math.nextafter(base,math.inf)],'constant':[base]*4096,'tiny':[base+math.ulp(base)*rng.randint(-4,4) for k in range(15575)],'cm':[base+rng.uniform(-.01,.01) for k in range(128970)],'extremes':[3500000.,130000.] * 12000,'mixed_invalid':[v if i%3 else -1. for i,v in enumerate(values)],'camera':values,'reverse':values[::-1]}
if opt.task=='build':
 with (folder/'radius-input.bin').open('wb')as f:
    for vs in all_sets.values():
        f.write(struct.pack('<I'+str(len(vs))+'d',len(vs),*vs))
 opts=shlex.split((build/'opts.txt').read_text())
 subprocess.run([*shlex.split(cpp),*opts,a/'src/radius_verify.cpp','-fuse-ld=lld','build/libisis.dll.a','-lQt6Core','-lQt6Gui','-lQt6Widgets','-o',folder/'radius_verify.exe'],check=True,cwd=w)
else:
 res={}
 for (k,vs),line in zip(all_sets.items(),(folder/'radius-output.txt').read_text().splitlines(),strict=True):
    valid=[v for v in vs if v!=-1.]
    a,b,c=map(float,line.split())
    assert int(a)==len(valid)
    r=res[k]=dict(n=len(valid),nulls=len(vs)-len(valid))
    if a<2:assert b==c and b< -1.e30;continue
    ref1=statistics.variance(valid);ref2=statistics.stdev(valid)
    r.update(var_ulp=abs(b-ref1)/math.ulp(ref1),sd_ulp=abs(c-ref2)/math.ulp(ref2),measured=c,exact=ref2)
    print(k,r['var_ulp'],r['sd_ulp'])
 assert all(v.get('var_ulp',0)<=1 and v.get('sd_ulp',0)<=1 for v in res.values())
 (folder/'variance.json').write_text(json.dumps(res,indent=1))
