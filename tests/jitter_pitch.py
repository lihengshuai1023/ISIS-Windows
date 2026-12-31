"""Independent test of hijitter's physical pitch rate alongside the original profile.

The unmodified input list runs first with the unforced upstream default.
The second invocation explicitly opts into the seconds-based conversion.
The two results must never serve as references for one another.
"""
import hashlib,math,re
from pathlib import Path
from hirise_trace import flat,one,files,orientation

KEY='R-hijitter-default'
MODES=('legacy','rate')

def require(ok,message):
    if not ok:raise ValueError(message)

def registration(path):
    text=path.read_text(encoding='utf8')
    n,trials=map(int,one(text,r'Total Registers:\s*(\d+) of (\d+)'))
    require(trials==25,'Different overlap sampling grid')
    if n==0:
        require(len(re.findall(r'Average (?:Line|Sample) Offset:\s*NULL',text))==2 and
                not re.search(r'(?m)^\s*[\d.]+\s+\d+',text),'Invalid empty registration')
        return dict(registered=0,candidates=trials,rows={},offset=None)
    data=flat(path)
    return {k:data[k]for k in ('registered','candidates','rows','offset')}

def image_checks(directory,plan):
    """Read both overlap zones plus the historical samples. No ISIS registration code."""
    from osgeo import gdal
    import numpy as np
    ctrl=plan['precision']
    strips=ctrl['strips']
    cuts={}
    sites={}
    for n in strips:
        ds=gdal.Open(str(directory/n))
        require((ds.RasterXSize,ds.RasterYSize,ds.RasterCount)==(20000,1700,1),'Unexpected full image dimensions')
        band=ds.GetRasterBand(1)
        digest=hashlib.sha256()
        for j in range(705,1700,48):
            block=band.ReadAsArray(0,j,20000,min(48,1700-j))
            require(block.dtype==np.dtype('<i2'),'Expected a signed-word CCD')
            digest.update(block)
        cuts[n]=digest.hexdigest()
        sites[n]=[[x,y,int(band.ReadAsArray(x-1,y-1,1,1)[0,0])] for x,y in ctrl['prior_spots'][n]]
        band=ds=None
    def zone(name,x):
        ds=gdal.Open(str(directory/name))
        a=ds.GetRasterBand(1).ReadAsArray(x-19,0,37,1700).astype('float64')
        a[a< -32752]=np.nan
        return a
    # We deliberately search a wider range of line displacements than the
    # upstream correlation window. A missing ISIS match need not mean that
    # the two images have no overlap. x and y in the report are one-based.
    checks=[]
    for i,x in enumerate((10000,12006)):
        a,b=(zone(n,x) for n in strips[i:i+2])
        rows=[]
        for j in range(33,1700,68):
            chip=a[j-22:j+23,14:23]
            window=b[max(j-54,0):j+55]
            if window.shape!=(109,37) or not np.isfinite(chip).all():continue
            pat=chip-chip.mean()
            norm=np.sqrt(np.sum(pat*pat))
            if not norm>0:continue
            views=np.lib.stride_tricks.sliding_window_view(window,pat.shape)
            centered=views-views.mean(axis=(-1,-2),keepdims=True)
            with np.errstate(invalid='ignore',divide='ignore'):
                scores=np.sum(centered*pat,axis=(-1,-2))/np.sqrt(np.sum(centered*centered,axis=(-1,-2)))/norm
            if not np.any(np.isfinite(scores)):continue
            y0,x0=np.unravel_index(np.nanargmax(scores),scores.shape)
            rows.append([j+1,int(x0)-14,int(y0)-32,round(float(scores[y0,x0]),6)])
        checks.append(rows)
    return dict(crop=cuts,sites=sites,correlation=checks)

def overlap(directory,plan,program,env):
    from driver import run_process
    strips=plan['precision']['strips']
    records=[]
    for i,n in enumerate(files):
        out='post-'+n
        path=directory/out
        require(not path.exists(),'Stale post-registration')
        cmd=[str(program),'from='+strips[i],'match='+strips[i+1],
             'regdef=input/hijitreg.p0745.s1570.def','columns=1','flatfile='+out]
        result=run_process(cmd,directory,env,600)
        require(result['exit']==0 and path.is_file(),'Post-registration failed '+n)
        records.append(registration(path))
    return dict(images=image_checks(directory,plan),pairs=records)

def rate_parameters(text):
    # appjit writes its own results. hijitter can echo that group in the
    # enclosing pipeline log. Always verify the original and any echo.
    fields=('PitchRateUnit','PitchTimeScaleSeconds','PitchLinearCoefficient')
    def parameters(block):
        return tuple(one(block,r'^[ \t]*'+k+r'[ \t]*=[ \t]*([^\s]+)[ \t]*$') for k in fields)
    def sections(app):
        return re.findall(r'^Object[ \t]*=[ \t]*'+app+r'[ \t]*\n([\s\S]*?)^End_Object[ \t]*$',text,re.M)
    first,second=sections('appjit')
    require('PITCHRATE' not in first and 'PITCHRATE' in second,'Unexpected pitch correction order')
    original=parameters(second)
    parent,=sections('hijitter')
    echoed=any(k in parent for k in fields)
    if echoed:
        require(parameters(parent)==original,'Conflicting parent and child pitch parameters')
    for k in fields:
        require(len(re.findall(r'^[ \t]*'+k+r'[ \t]*=',text,re.M))==1+int(echoed),
                'Unexpected pitch parameter outside the pipeline')
    return original[0],float(original[1]),float(original[2])

def capture(kit,folder,env,plan,row):
    from driver import process
    control=plan['diagnosis']['pitch']
    steps=next(c for c in plan['cases'] if c['id']==KEY).copy()
    steps.pop('dem_pair')
    steps['pixels']=control['pixels']
    ref=steps['reference']=control['reference']
    root=folder/'pitch-rate'
    root.mkdir()
    current=env.copy()
    for name in ('ISIS_HIJITTER_PITCH','ISIS_APPJIT_RATE_FROM_HIJITTER','ISIS_STABLE_WARP'):
        current.pop(name,None)
    current['ISIS_HIJITTER_KEEP_FIRST_PASS']='1'
    current['ISIS_HIJITTER_PITCH']='rate'
    print('HiRISE: checking the optional pitch-rate correction and CCD overlaps.',flush=True)
    result=row['pitch_test']=dict(default=row['pitch_mode'],opt_in=current['ISIS_HIJITTER_PITCH'])
    run=result['workflow']=process(steps,root,current,expected=ref,save=root/'rate.log',
                                  linux_replay=kit/'tests/pitch')
    require(run['status'] in ('PASS','REVIEW'),'Pitch-rate projection did not finish')
    text=(root/'print.prt').read_text(encoding='utf8',errors='replace')
    result['unit'],result['seconds'],result['coefficient']=rate_parameters(text)
    first=[flat(root/n) for n in files]
    result['initial']=[t['rows']for t in first]
    result['appjit']=orientation(first,root/'print.prt')
    from pixels import check as compare_archive
    name=plan['precision']['strips'][0]
    result['public']=compare_archive(root/name,kit/'validation/pixels',plan['published'][KEY][name]['pixels'],
                                     plan['precision']['stable'][KEY][name]['encoding'])
    for mode,where in zip(MODES,(folder,root)):
        child=dict(current,HOME=(where/'home').as_posix(),SPICEQL_CACHE_DIR=(where/'cache').as_posix(),
                   TEMPORARY=(where/'tmp').as_posix(),TMP=str(where/'tmp'),TEMP=str(where/'tmp'))
        result[mode]=overlap(where,plan,kit/'bin/hijitreg.exe',child)

def check(plan,row):
    """Can be repeated by the trusted local reader without native software."""
    control=plan['diagnosis']['pitch']
    act=row['pitch_test']
    run=act['workflow']
    require(act['default']==control['default']==row['pitch_mode']=='legacy' and
            act['opt_in']==control['opt_in']=='rate' and row['pitch_source']=='unset' and
            row['pitch_log']=='original',
            'Timing profile was not verified')
    require(act['unit']=='RadiansPerSecond' and act['initial']==plan['diagnosis']['registration'] and
            act['appjit']==plan['precision']['independent']['linux']['fixed']['appjit'],
            'Inconsistent first-pass measurements')
    model=control['model']
    rate=act['appjit']['appjit_pitch_and_yaw'][0]
    scale=(model['first']+model['last'])*.5-model['first']
    require(model['master_epochs']==1701 and 0<scale==model['normalization_seconds']==act['seconds'] and
            abs(scale-model['derived_nominal'])<1.e-8 and
            rate*scale==act['coefficient']==model['coefficient_rad'] and
            rate==model['appjit_pitch_and_yaw'][0],'Pitch-rate conversion changed')
    case=next(c for c in plan['cases']if c['id']==KEY)
    require(run['id']==KEY and run['status']=='PASS' and run['checks']>0 and not run.get('differences') and
            [s['tool']for s in run['steps']]==[s[0]for s in case['steps']if not s[0].startswith('@')] and
            all(s['exit']==0 for s in run['steps']),'Optional HiRISE rate workflow differs')
    require(set(run['pixels'])==set(control['pixels']) and all(
        item['status']=='EXACT' and item['over']==0 and
        all(item[k]==control['pixels'][n][k]for k in ('sha256','samples','types'))
        for n,item in run['pixels'].items()),'Optional pitch-rate rasters differ')
    from comparison import compare
    count,issues=compare(control['reference'],run['observed'])
    require(count and not issues and set(control['reference']['files'])==set(run['observed']['files']),
            'Optional pitch-rate output fields differ')
    states='output/cktable.csv'
    require(run['observed']['files'][states]['pointing']==control['reference']['files'][states]['pointing'],
            'Pitch-rate attitude mismatch')
    archive=act['public']
    require(archive==control['public'] and archive['status']=='DIFFERENT' and
            archive['sha256']==run['pixels'][plan['precision']['strips'][0]]['sha256'],
            'Unexpected difference from published RED4')
    for mode in MODES:
        require(act[mode]==control[mode],'Post-registration or correlation changed, '+mode)
    require([p['registered']for p in act['legacy']['pairs']]==[0,0] and
            all(p['registered']>0 and max(map(abs,p['offset']))<1 for p in act['rate']['pairs']),
            'No improvement in the two CCD overlaps')
    groups=act['rate']['images']['correlation']
    strong=[[v for v in group if v[3]>=.7] for group in groups]
    require(len(strong)==2 and all(len(group)>=15 for group in strong) and
            all(max(abs(v[1]),abs(v[2]))<=1 for group in strong for v in group),
            'Independent overlap check failed')
    require(sum(len(v)for v in act['rate']['images']['sites'].values())==9,'Rate-mode sample sites missing')
    matches=[p['registered']for p in act['rate']['pairs']]
    return (f"显式启用俯仰率修正后另验 102,000,000 个编码和 1,701 个姿态时刻，"
            f"两处重叠区配准从 0、0 增至 {matches[0]}、{matches[1]}，"
            f"独立互相关 {sum(map(len,strong))} 个高相关点两轴偏移均不超过 1 像元。"
            f"修正模式对旧公开 RED4 差异 {archive['over']:,} 个，其中特殊值 {archive['special']:,} 个")
