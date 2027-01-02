"""Independent release 7 controls. Never change a primary test verdict."""
import collections,csv,json,math,re,zipfile
from comparison import compare
from cpp_records import verify
from package_identity import filehash
from science_review import require,verify_control
from numerical_report import FIT,check_fit

PHOTO='CPP-FunctionalTestsPhotomet'
TGO='CPP-TgoCassisModuleTests'
SITE='OBJ-ApolloMetricCamera'
WRAP='OBJ-UpturnedEllipsoidTransverseAzimuthal'
VIMS=('T-vims2isis-calibrated','T-vims2isis-uncalibrated')
SCENES=('T-mocproc-case01','T-mocproc-case02','T-fx-camera',
        'S-Apollo15-camstats','S-Apollo15-caminfo','T-cnettable-append')
IDS=(*SCENES,FIT,SITE,WRAP,PHOTO,TGO,*VIMS)

def capture(root,folder,env,plan,row,logs,limit):
    key=row['id']
    refs=plan['terrain_controls'].get('linux_pixels',{}).get(key)
    if refs:
        import raster_recheck
        raster_recheck.capture(root,folder,refs,row,logs.parent)
    if key in (PHOTO,TGO):
        from science_review import capture as control
        control(root,folder,env,plan,row,logs,limit)
    if key==VIMS[0]:
        from driver import run_process
        exe=root/'bin/pvl-check.exe'
        sub=folder/'pvl-check'
        sub.mkdir()
        result=run_process([str(exe)],sub,env,120)
        log=logs/'pvl-check.log'
        log.write_bytes(result.pop('text').encode('utf8'))
        row['pvl']=dict(result,exe=filehash(exe),log=filehash(log))

def apollo(root,row,logs):
    with zipfile.ZipFile(root/'validation/class-linux.zip') as z:
        original=json.loads(z.read('ApolloMetricCamera.json'))['text']
    path=logs/(SITE+'.log')
    text=path.read_text(encoding='utf8')
    import hashlib
    require(row['exit']==0 and hashlib.sha256(text.encode()).hexdigest()==row['details']['output'],
            '相机日志与本次记录不符')
    for label,known,target in [('latitude',12.5300329489725897,12.530032954745849),
                               ('longitude',67.7259113602997189,67.72591135802003)]:
        pattern='(?m)^Known '+label+r': ([-.0-9]+), Calculated '+label+r': ([-.0-9]+), difference: ([-.0-9]+)$'
        match,=re.findall(pattern,text)
        old,new,diff=map(float,match)
        require(old==known and abs(new-target)<=1e-10 and abs(new-old-diff)<1e-15,'中心点经纬度偏离独立复算')
        text=re.sub(pattern,label.capitalize()+' OK',text)
    require(text==original,'中心点之外的相机输出变化')
    return '独立复算 LOLA 交点，经纬度各在 1e-10 度内，其余日志一致'

def assess(root,plan,case,row,logs):
    key=row['id']
    require(row['status'] in ('PASS','REVIEW') and not row.get('terrain_error'),row.get('terrain_error') or '运行异常')
    ref=plan['terrain_controls']
    if key in SCENES:
        base=ref['workflows'][key]
        require([s['tool'] for s in row['steps']]==[s[0] for s in case['steps'] if not s[0].startswith('@')]
                and all(s['exit']==0 for s in row['steps']),'流程执行不完整')
        n,changes=compare(base['observed'],row['observed'])
        count,extra=compare(row['observed'],base['observed'])
        require(count==n==base['fields'] and not changes and not extra,'字段与同算法 Linux 复算不符')
        rasters=row.get('pixels',{})
        require(set(rasters)==set(base['streams']),'影像清单变化')
        if key in ref.get('linux_pixels',{}):
            import raster_recheck
            detail=raster_recheck.assess(key,ref['linux_pixels'][key],row,logs.parent)
            return f'{n} 个字段与同算法 Linux 复算相符，'+detail
        for name,want in base['streams'].items():
            require(all(rasters[name][k]==v for k,v in want.items()),'像元流变化，需重新逐像元比较 '+name)
        if key=='T-cnettable-append':
            table=row['observed']['files']['output/cnetstats.txt']['content']
            data=table['records']
            require(len(data)==40 and data[:20]==data[20:],'追加表内容异常')
        return f'{n} 个字段与同算法 Linux 复算相符，{len(rasters)} 幅影像与逐像元核验记录一致'
    if key==SITE:return apollo(root,row,logs)
    if key==WRAP:
        require(row['exit']==0 and (row['status']=='PASS' or
            (row['details'].get('same_meridian') and row['details']['cross']['errors']==1)),'非单一经度端点差异')
        return '与原值相符或仅有同一经线的正负 180 度表示差异'
    if key==FIT:
        data=row['diagnostic_values']
        check_fit(data)
        trial=plan['minnaert']['phases']
        require(len(trial)==18 and all(s['exit']==0 for s in row['steps']) and row['steps'],'求解未完成')
        for i,v in enumerate(trial):
            require(data['PhaseList'][i]==v['phase'] and all(abs(data[field][i]-v[other])<=1e-6
                for field,other in [('KList','K'),('PhaseCurveList','phase_curve')]),'偏离独立拟合')
        return '18 个相角与独立最小化结果相符，原文本差异仍单列'
    if key in (PHOTO,TGO):
        verify(case,row)
        verify_control(plan,row,logs)
        expected=ref['raw_signatures'][key]
        require(set(row['assertions'])==set(row['issues'])==set(expected) and
                all(v==('FAIL' if k in expected else 'PASS') for k,v in row['cpp'].items()),
                '原版失败项或断言数值变化，需复读原始日志')
        if key==TGO and plan.get('warp_review'):
            import cassis_assertions
            return cassis_assertions.assess(root,row,logs)
        require(row['assertions']==expected,'原版失败项或断言数值变化，需复读原始日志')
        return f'{len(expected)} 个独立 C++ 对照通过，原版 {sum(map(len,expected.values()))} 条差异与历史记录相符'
    require(key in VIMS and row['status']=='PASS','VIMS 原流程未通过')
    if key==VIMS[0]:
        log=logs/'pvl-check.log'
        item=row['pvl']
        require(item['exit']==0 and item['exe']==ref['pvl'] and item['log']==filehash(log) and
                log.read_text(encoding='utf8').splitlines()[-1]=='51 PVL ownership and ordering checks passed',
                '标签模板内存检查不完整')
        return '校准导入及 51 条 PVL 模板检查通过'
    return '未校准导入通过'

def save(root,plan,items,records,dest,details=None):
    rows={r['id']:r for r in records}
    cases={c['id']:c for c in items if c['id'] in IDS}
    if not cases:return {}
    if plan['terrain_controls'].get('linux_pixels'):
        import raster_recheck
        raster_recheck.table(records,dest)
    counts=collections.Counter()
    with (dest/'terrain.tsv').open('w',encoding='utf-8-sig',newline='') as f:
        out=csv.writer(f,delimiter='\t',lineterminator='\r\n')
        out.writerow(['用例','原标准','独立核验','说明'])
        for key in IDS:
            if key not in cases:continue
            row=rows.get(key,{})
            try:
                msg=assess(root,plan,cases[key],row,dest/'logs')
                verdict='MATCH'
            except Exception as exc:
                verdict='CHECK'
                msg=type(exc).__name__+' '+str(exc)[:240]
            out.writerow([key,row.get('status','NOT_RUN'),verdict,msg])
            if details is not None:details[key]=dict(status=verdict,detail=msg)
            counts[verdict]+=1
    return dict(counts)
