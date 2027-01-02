"""Check the library default and the explicit legacy calculation separately.

The two control manifests are built from Linux, without reading Windows output.
The original primary and DEM comparisons are retained for historical continuity.
"""
import collections,csv,io,shutil,tempfile
from pathlib import Path
from comparison import compare
from inventory import pixel_consistency
from package_identity import filehash
from science_review import require

SKY='S-network-skymap'
MODES=('extended','legacy')
IDS=(SKY,'S-network-cam2cam','S-network-noproj','S-maps-map2map','S-apollo-pan-stitch')
CORNER={'extended':48.86932373046875,'legacy':49.38724899291992}

def corner(path):
    from osgeo import gdal
    ds=gdal.Open(str(path))
    # GDAL indices are zero-based. ISIS sample 4224, line 2369 is a tile corner.
    return float(ds.GetRasterBand(1).ReadAsArray(4223,2368,1,1)[0,0])

def archive(folder,dest,key,mode,name):
    from driver import below
    from pixels import scan
    source=below(folder,name)
    target=below(dest/'warp'/key/mode,name)
    require(source.is_file() and not source.is_symlink(),'本次插值影像不存在')
    target.parent.mkdir(exist_ok=False,parents=True)
    shutil.copyfile(source,target)
    info=dict(cube=filehash(target),stream=scan(target))
    if key==SKY:info['corner']=corner(target)
    return info

def capture(case,folder,env,row,logs):
    from driver import process
    key=case['id']
    name,=case['pixels']
    require(key in IDS and not case.get('stable_warp') and not case.get('paired_with'),
            '默认用例带有算法覆盖')
    saved=row['warp_check']={}
    saved['extended']=archive(folder,logs.parent,key,'extended',name)
    with tempfile.TemporaryDirectory(prefix='l-',dir=folder.parent,ignore_cleanup_errors=True) as tmp:
        log=logs/(key+'-legacy.log')
        other=process(case,Path(tmp),env,case['reference'],save=log,legacy_control=True)
        saved['other']=other
        saved['legacy']=archive(Path(tmp),logs.parent,key,'legacy',name)

def assess(plan,case,row):
    key=case['id']
    controls=plan['warp_review']['controls'][key]
    require(not row.get('warp_error') and set(controls)==set(MODES) and key in IDS,
            row.get('warp_error') or '插值对照记录不全')
    saved=row['warp_check']
    name,=case['pixels']
    tools=[s[0] for s in case['steps'] if not s[0].startswith('@')]
    for mode,trial in [('extended',row),('legacy',saved['other'])]:
        ref=controls[mode]
        require(trial['status'] in ('PASS','REVIEW') and trial['id']==key and
                [s['tool'] for s in trial['steps']]==tools and all(s['exit']==0 for s in trial['steps']),
                '步骤缺失或执行失败 '+mode)
        pixel_consistency(case['pixels'],trial['pixels'])
        expected=ref['observed']
        count,diff=compare(expected,trial['observed'])
        rev,extra=compare(trial['observed'],expected)
        require(count==rev==ref['fields'] and not diff and not extra,'同模式字段或格式不同 '+mode)
        raw=trial['pixels'][name]
        require(saved[mode]['stream']==ref['pixels']=={k:raw[k] for k in ('sha256','types','samples')},
                '同模式像元流不同 '+mode)
        if key==SKY:
            require(saved[mode]['corner']==CORNER[mode],'角点与独立计算不符 '+mode)
    require(controls['extended']['pixels']!=controls['legacy']['pixels'],'两套参考重复')
    if 'dem_pair' in case:
        from paired import verify
        for trial in (row,saved['other']):
            diff=compare(case['reference'],trial['observed'])[1]
            verify(case,trial,bool(diff) or pixel_consistency(case['pixels'],trial['pixels']))
        require(saved['other']['dem_pair']['status']=='PASS','旧插值未复现同地形算法配对基准')
    text=f"默认高精度和显式旧插值分别与 Linux 同模式的 {controls['extended']['pixels']['samples']:,} 个像元逐位一致"
    if key==SKY:text+='，第 4224 列第 2369 行高精度值与直接相机变换相同'
    return text

def report(plan,selected,records,dest,diagnosis,terrain,deep=False):
    """Join the independent verdicts. Missing, corrupt or unmeasured data never match."""
    spec=plan['warp_review']
    rows={r['id']:r for r in records}
    cases={c['id']:c for c in plan['cases']}
    ids=[k for k in spec['ids'] if k in selected]
    if not ids:return {},b''
    table=io.StringIO(newline='')
    w=csv.writer(table,delimiter='\t',lineterminator='\r\n')
    w.writerow(['用例','历史原判','独立复核','历史基准超差数','高精度像元流','旧模式像元流','依据'])
    counts=collections.Counter()
    for key in ids:
        row=rows.get(key,{})
        verdict='CHECK'
        old=current=''
        try:
            require(row['status'] in ('REVIEW','PASS'),'主流程未完成')
            if key in IDS:
                description=assess(plan,cases[key],row)
                require(diagnosis[key]['control']=='MATCH','插值诊断不一致')
                name,=cases[key]['pixels']
                for mode in MODES:
                    img=dest/'warp'/key/mode/name
                    info=row['warp_check'][mode]
                    require(not img.is_symlink() and img.resolve().is_relative_to(dest.resolve()) and
                            filehash(img)==info['cube'],'实图缺失或摘要变化 '+mode)
                    if deep:
                        from pixels import scan
                        require(scan(img)==info['stream'] and (key!=SKY or corner(img)==CORNER[mode]),
                                '实图回读与日志不一致 '+mode)
                current=old='EXACT'
            elif key in diagnosis:
                check=diagnosis[key]
                require(check['control']=='MATCH',check['note'])
                description=check['note']
            else:
                check=terrain[key]
                require(check['status']=='MATCH',check['detail'])
                description=check['detail']
            verdict='MATCH'
        except Exception as exc:
            description=(type(exc).__name__+' '+str(exc))[:250]
        counts[verdict]+=1
        px=row.get('pixels',{})
        over=sum(p['over'] for p in px.values()) if px and all(isinstance(p.get('over'),int) for p in px.values()) else ''
        w.writerow([key,row.get('status','NOT_RUN'),verdict,over,current,old,description])
    return dict(counts),table.getvalue().encode('utf-8-sig')
