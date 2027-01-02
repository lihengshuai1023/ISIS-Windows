"""Versioned scientific acceptance. Keep the signed historical journal intact.

Build expected fields and pixel streams only from the frozen Linux and analytic
references. Both the runner and the return reader recompute the decisions.
"""
import collections,copy,csv,io,math
from comparison import compare
from inventory import inventory,signature,pixel_consistency
from science_review import require
from diagnosis import BASEMAP,GEOMETRY,CASSIS,JITTER
from terrain_review import SCENES
from warp_review import IDS as WARP

def references(plan):
    """Materialize the current default workflow targets without reading any test runs."""
    cases={c['id']:c for c in plan['cases']}
    prec,diag=plan['precision'],plan['diagnosis']
    refs={}
    def add(key,source,obs,streams):
        require(set(streams)==set(cases[key].get('pixels',{})),'Incomplete pixel targets '+key)
        pixels={n:{k:v[k] for k in ('sha256','types','samples')} for n,v in streams.items()}
        refs[key]=dict(source=source,observed=obs,pixels=pixels)
    for key in WARP:
        ref=plan['warp_review']['controls'][key]['extended']
        name,=cases[key]['pixels']
        add(key,'Linux 高精度插值',ref['observed'],{name:ref['pixels']})
    for key in GEOMETRY:
        if key in WARP:continue
        ref=cases[key]['dem_pair']
        add(key,'Linux 地形与网格修正',ref['reference'],ref['pixels'])
    for key in BASEMAP:
        obs=copy.deepcopy(cases[key]['reference'])
        exact=[v['exact'] for v in diag['radii'][key]]
        obs['stdout']['numbers'].update(zip(plan['themis_radii']['fields'],exact,strict=True))
        add(key,'独立半径标准差与 Linux 地形',obs,prec['corrected_radii']['cases'][key]['pixels'])
    add(CASSIS,'精确网格与公共区',diag['cassis'],
        {n:dict(sha256=v['sha256'],samples=v['samples'],types=v['versus_original']['types'])
         for n,v in prec['cassis'].items()})
    for key in JITTER[:2]:
        obs=diag['full'] if key==JITTER[0] else cases[JITTER[2]]['reference']
        streams=copy.deepcopy(cases[key]['pixels'])
        for n,s in prec['stable'][key].items():
            require(streams[n]['samples']==math.prod(s['shape']),'Wrong strip dimensions')
            streams[n]['sha256']=s['sha256']
        add(key,'Linux 同算法与上游俯仰模式',obs,streams)
    for key in SCENES:
        if key in plan.get('moc_default',{}):continue
        ref=plan['terrain_controls']['workflows'][key]
        streams=plan['terrain_controls']['linux_pixels'].get(key,ref['streams'])
        add(key,'Linux 同算法地形',ref['observed'],streams)
    return refs

def workflow(plan,case,row):
    key=case['id']
    target=plan['workflow_baselines'][key]
    require([s['tool'] for s in row['steps']]==[s[0] for s in case['steps'] if not s[0].startswith('@')]
            and all(s['exit']==0 for s in row['steps']),'流程执行不完整')
    ref=target['observed']
    n,diffs=compare(ref,row['observed'])
    m,extra=compare(row['observed'],ref)
    require(n==m and n and not diffs and not extra,'字段与当前基准不同 '+str((diffs or extra or [{}])[0].get('key','')))
    streams=target['pixels']
    require(set(row.get('pixels',{}))==set(streams),'影像清单不符')
    for name,expected in streams.items():
        actual=row['pixels'][name]
        if key in plan['terrain_controls']['linux_pixels']:
            measured=row['raster_recheck'][name]['pixels']
            require(not pixel_consistency({name:expected},{name:measured}) and
                    all(measured[k]==actual[k] for k in expected),'复核栅格不符 '+name)
        else:
            require(all(actual[k]==v for k,v in expected.items()),'像元流与当前基准不符 '+name)
    return target['source']+f'，{n:,} 个字段，{len(streams)} 幅图'

def assess(root,plan,cases,row,dest,deep):
    key=row['id']
    require(row['status'] in ('PASS','REVIEW') and row['checks']>0,'未完成检查')
    require(not row.get('field_check',{}).get('rejected') and
            not any(row.get(k) for k in ('precision_error','diagnosis_error','terrain_error','warp_error','moc_error')),
            row.get('moc_error') or '独立检查不完整')
    if key in plan['moc_default']:
        from moc_default import assess as moc
        note=moc(root,plan,row,dest,deep=deep)
        if key in SCENES:
            from terrain_review import assess as terrain
            terrain(root,plan,cases[key],row,dest/'logs')
        return note
    if key not in plan['workflow_baselines']:
        from object_baselines import assess as obj
        return obj(root,plan,cases,row,dest/'logs')
    reason=workflow(plan,cases[key],row)
    if key in SCENES:
        from terrain_review import assess as terrain
        note=terrain(root,plan,cases[key],row,dest/'logs')
        if deep and key in plan['terrain_controls']['linux_pixels']:
            from raster_recheck import measure
            from driver import below
            for name,ref in plan['terrain_controls']['linux_pixels'][key].items():
                image=below(dest/'images'/key,name)
                require(measure(image,root/'validation/round8/pixels',ref)==row['raster_recheck'][name]['pixels'],
                        '实图复算与记录不同 '+name)
    else:
        from diagnosis import assess as scientific
        _,note=scientific(plan,cases,row)
    return reason+'。'+note

def evaluate(root,plan,selected,records,dest,deep=False):
    cases={c['id']:c for c in inventory(plan)}
    required=set(plan['baseline_ids'])
    rows={r['id']:r for r in records}
    require(len(rows)==len(selected)==len(set(selected)) and set(rows)==set(selected),'Incomplete batch')
    counts=collections.Counter()
    changes={}
    table=io.StringIO(newline='')
    sheet=csv.writer(table,delimiter='\t',lineterminator='\r\n')
    sheet.writerow(['用例','当前基准','历史基准','核验依据或待查原因'])
    for key in selected:
        row=rows[key]
        original=status=row['status']
        note=row.get('reason','')
        if key in required:
            if original in ('PASS','REVIEW'):
                try:
                    note=assess(root,plan,cases,row,dest,deep)
                    require(isinstance(note,str) and note,'缺少复核依据')
                    status='PASS'
                except Exception as exc:
                    status='REVIEW'
                    note=type(exc).__name__+' '+str(exc)[:300]
            changes[key]=dict(status=status,original=original,note=note)
        sheet.writerow([key,status,original,note])
        counts[status]+=1
    return dict(counts=dict(counts),revised=changes),table.getvalue().encode('utf-8-sig')

def save(root,plan,meta,records,dest):
    summary,data=evaluate(root,plan,meta['tests'],records,dest)
    (dest/'baseline.tsv').write_bytes(data)
    states=summary['revised']
    attention=[r['id'] for r in records if states.get(r['id'],r)['status']!='PASS']
    (dest/'attention.txt').write_text(''.join(k+'\n' for k in attention),encoding='utf8')
    meta['baseline']=summary
    meta['historical_counts']=meta['counts']
    meta['counts']=summary['counts']
    return meta['counts']
