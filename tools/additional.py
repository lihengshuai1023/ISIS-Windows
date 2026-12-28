"""Additional upstream public samples, including legacy makefile-free test data."""
from official import *
allow={'gllssical':['default','radiance'],'apollopanstitcher':['default'],'apolloremrx':['default'],
       'msi2isis':['bilinear'],'ringscam2map':['combination1','default','matchmap'],
       'tgocassisstitch':['singleframe','multiframe'],'tgocassisunstitch':['default'],
       'desmile':['small_proj','wide_proj'],'isisminer':['csvreader','calculator','csvwriter'],
       'thmproc':['default','ir','vis','both'],'socetframesettings':['cassiniISSNAC']}
items={}
for key,v in index().items():
    parts=Path(key).parts
    if len(parts)<9 or parts[3]!='apps' or parts[5]!='tsts' or parts[7]!='input' or not v['bytes']:continue
    if parts[6] not in allow.get(parts[4],[]):continue
    if key.lower().endswith(('.pvl','.lbl','.img','.imq','.cub','.qub','.net','.csv','.tab','.map','.lis','.fit','.fits','.conf','.def')):
        if not re.fullmatch(r'[\w/. :()+-]+',key) or '..' in parts:raise ValueError(key)
        items[key]=v
def get_one(item):
    try:return download(item,base)
    except Exception as e:print('Issue',item[0],e,flush=True)
if __name__=='__main__':
    size=sum(v['bytes'] for v in items.values())
    print(len(items),size,flush=True)
    assert size<1200*1024**2
    update(build/'more-inputs.json',json.dumps(items))
    if '--get' in sys.argv:
        with concurrent.futures.ThreadPoolExecutor(3) as pool:got=list(pool.map(get_one,sorted(items.items(),key=lambda e:e[1]['bytes'])))
        print('Downloaded',sum(bool(x) for x in got),'of',len(got))
        if not all(got):sys.exit(1)
