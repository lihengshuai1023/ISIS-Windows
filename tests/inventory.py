"""Deterministic inventory shared by the native runner and the Linux report reader."""
import json,re,hashlib
from pathlib import Path
GUI={'qview','qnet','qtie','ipce','cneteditor','qmos'}
SCRIPTS={'downloadIsisData','isisdata_mockup','findFeaturesSegment'}
def inventory(plan):
    items=[]
    def extra(ident,app,kind,**kw):items.append(dict(id=ident,app=app,kind=kind,**kw))
    for app in sorted(plan['apps']):
        kind='window' if app in GUI else 'decompressor' if app in ('vdcomp','mocuncompress') else 'interface'
        extra('CLI-'+app,app,kind)
    for app in sorted(SCRIPTS):extra('SCRIPT-'+app,app,'script')
    extra('UI-qview-apollo','qview','window',scene='samples/upstream/photomet/cropped.cub')
    extra('UI-stats','stats','window')
    extra('UI-spiceinit','spiceinit','window')
    if plan.get('gui_trials'):
        for app in sorted(GUI-{'qview'}):
            extra('UI-'+app+'-data',app,'window',data_trial=True)
        if plan.get('ipce_project'):
            extra('UI-ipce-project','ipce','window',data_trial=True,project=True)
    for app in ('supervisor','plugins','bindings','SpiceQL','filesystem','unicode','large-file','download','export-guard','external-index','mockup','segments'):
        extra('CHECK-'+app,app,'integration')
    if plan.get('angle_check'):extra('CHECK-angles','angles','integration')
    if plan.get('image_exercises'):
        extra('CHECK-jpeg','jpeg','integration')
        extra('CHECK-equalizer','equalizer','integration')
    for item in plan.get('models',[]):
        extra('MODEL-'+item['name'],'USGSCSM','plugin-api',**item)
    items.extend(plan['cases'])
    from cpp_records import inventory as cpp_tests
    items.extend(cpp_tests(plan.get('cpp')))
    extra('WEB-loopback','spiceinit','loopback')
    extra('WEB-USGS','spiceinit','network')
    extra('WEB-SpiceQL','SpiceQL','network')
    if 'WEB-Terrain' in plan['ground']:extra('WEB-Terrain','spiceinit','network')
    keys=[s['id'].lower() for s in items]
    if len(set(keys))!=len(keys):raise RuntimeError('Duplicate case ID')
    if any(not re.fullmatch('[A-Za-z0-9_-]+',key) for key in keys):raise RuntimeError('Unsafe test name')
    return items
def readplan(root):
    data=(root/'tests/plan.json').read_bytes()
    plan=json.loads(data)
    return plan,hashlib.sha256(data).hexdigest()
def signature(value):
    text=json.dumps(value,sort_keys=True,ensure_ascii=True,allow_nan=False,separators=(',',':'))
    return hashlib.sha256(text.encode('ascii')).hexdigest()

def pixel_summary(records):
    info={'images':0,'samples':0,'exact':0,'close':0,'different':0,'format':0,'outside':0}
    for item in records:
        for value in item.get('pixels',{}).values():
            info['images']+=1
            info['samples']+=value.get('samples',0)
            info[value['status'].lower()]+=1
            info['outside']+=value.get('over') or 0
    return info

def pixel_consistency(ref,data):
    if set(ref)!=set(data):raise ValueError('Missing or extra pixel checks')
    problems=False
    for name,target in ref.items():
        item=data[name]
        verdict=item['status']
        if verdict=='FORMAT':
            grid=item.get('common_grid')
            if grid:
                if (not 0<grid['lines']<grid['reference_lines'] or grid['width']<=0 or
                    grid['width']*grid['lines']!=item['samples'] or grid['width']*grid['reference_lines']!=target['samples']
                    or item['types']!=target['types'] or item['samples']+grid['trailing_pixels']!=target['samples']
                    or not 0<=grid['trailing_nulls']<=grid['trailing_pixels'] or
                    not 0<=grid['raw_differences']<=item['samples'] or
                    any(not re.fullmatch('[0-9a-f]{64}',tag) for tag in (item['sha256'],grid['reference_prefix_sha256'])) or
                    (item['sha256']==grid['reference_prefix_sha256'])!=(not grid['raw_differences'])):
                    raise ValueError('Invalid common image or border')
            problems=True
            continue
        if item.get('samples')!=target['samples'] or item.get('types')!=target['types']:
            raise ValueError('Raster metadata mismatch')
        if not 0<=item['over']<=item['different']<=target['samples']:
            raise ValueError('Invalid pixel difference count')
        if not re.fullmatch('[0-9a-f]{64}',item['sha256']):raise ValueError('Invalid raster checksum')
        if item['sha256']==target['sha256']:
            if verdict!='EXACT' or item['different']:raise ValueError('Inconsistent exact check')
        elif not item['over']:
            if verdict!='CLOSE':raise ValueError('Inconsistent floating point check')
        else:
            if verdict!='DIFFERENT' or not item['first']:raise ValueError('Missing first pixel mismatch')
            problems=True
    return problems
