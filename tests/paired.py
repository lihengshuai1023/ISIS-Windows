"""Evaluate a second Linux build against the exact same Windows products.
Never discard an issue from either reference and never execute a case twice
just to assess the second build.
"""
from comparison import compare
from inventory import pixel_consistency

def assess(paired,observed,primary_pixels,folder,cwd):
    from pixels import check
    from driver import below
    count,issues=compare(paired['reference'],observed)
    records={}
    if set(primary_pixels)!=set(paired['pixels']):raise ValueError('Unmatched paired raster files')
    for name,ref in paired['pixels'].items():
        item=observed['files'].get(name,{})
        original=primary_pixels[name]
        target=paired['reference']['files'][name]
        if item.get('raster',{}).get('shape')!=target['raster']['shape']:
            value={'status':'FORMAT','samples':0}
        elif original.get('sha256')==ref['sha256'] and all(
                  original.get(k)==ref[k] for k in ('types','samples')):
            value=dict(**ref,status='EXACT',different=0,over=0)
        else:
            value=check(below(cwd,name),folder,ref,target.get('encoding'))
        records[name]=value
        if value['status'] not in ('EXACT','CLOSE'):
            issues.append({'key':'/files/'+name+'/pixels','expected':'0 beyond tolerance',
                           'got':str(value.get('over',value['status']))+' '+str(value.get('first',''))})
    return dict(id=paired['id'],status='REVIEW' if issues else 'PASS',pixels=records,
                checks=count+len(records),differences=issues)

def verify(case,result,primary_diffs):
    if 'dem_pair' not in case:
        if 'dem_pair' in result:raise ValueError('Unexpected paired results')
        return bool(primary_diffs)
    if result.get('original_status')!=('REVIEW' if primary_diffs else 'PASS'):
        raise ValueError('Primary comparison result missing or inconsistent')
    ref=case['dem_pair']
    second=result['dem_pair']
    if ref['id']!=second['id']:raise ValueError('Wrong second Linux reference')
    _,diffs=compare(ref['reference'],result['observed'])
    if pixel_consistency(ref['pixels'],second['pixels']):diffs.append('pixels')
    if second.get('status')!=('REVIEW' if diffs else 'PASS'):
        raise ValueError('Second Linux comparison result missing or inconsistent')
    for name,value in second['pixels'].items():
        main=result['pixels'][name]
        if 'FORMAT' not in (main['status'],value['status']) and main['sha256']!=value['sha256']:
            raise ValueError('The two measurements refer to different outputs')
    return bool(primary_diffs or diffs)
