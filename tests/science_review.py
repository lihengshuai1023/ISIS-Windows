"""Additional C++ measurements. Never replace the historical upstream results."""
import math
import re
from cpp_records import verify
from package_identity import filehash

POLYGON='CPP-UnitTestImagePolygon'
CAMSTATS='CPP-FunctionalTestsCamstats'
SHADOW='CPP-FunctionalTestsShadow'
CLIPPER='CPP-ClipperPushBroomCameraTests'
NAC='ClipperPbCube.ClipperPushBroomCameraNacTest'
WAC='ClipperPbCube.ClipperPushBroomCameraWacTest'
TESTS={CAMSTATS:('CamStats.FunctionalTestCamstatsDefaultParameters',),
       SHADOW:('DemCube.FunctionalTestShadowTime',),
       CLIPPER:(NAC,WAC),
       POLYGON:('DefaultCube.UnitTestImagePolygonBoundary',)}
TERRAIN_TESTS={'CPP-FunctionalTestsPhotomet':tuple('Photomet.FunctionalTestPhotometTestAngleSource'+name for name in
            ('DemUseDemFalse','EllipsoidUseDemFalse','EllipsoidUseDemTrue','DemUseDemTrue')),
       'CPP-TgoCassisModuleTests':('TgoCassisModuleKernels.TgoCassisSingleFrameletProjection',)}
NUMBER=r'([-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?)'
# Bounding box/centroid verified separately on the Linux footprint vertices.
# The raw upstream comparisons use 1e-6 degrees for each field.
POLYGON_VALUES={
    151:('lons[i]','coordArray.getAt(i).x',222.252839,221.554687500),
    152:('lats[i]','coordArray.getAt(i).y',26.058448,26.066279946),
    155:('242.543860','centroid->getX()',242.543860,242.440761759),
    156:('19.733739','centroid->getY()',19.733739,19.754752406)}
CLIPPER_FIELDS={
    NAC:((37,'Nac',1,-2,-11.765071602269636),(45,'Nac',2,-2,-15.365515626386125)),
    WAC:((96,'Wac',2,-2,-48.907947401273326),(97,'Wac',2,-1,45.124328413917269))}

def require(ok,message):
    if not ok:raise ValueError(message)

def subgroup(key):
    return dict(group=key[4:],ids=[name+'Control' for name in (TESTS|TERRAIN_TESTS)[key]])

def capture(kit,folder,env,plan,row,logs,limit):
    from cpp_trials import Workspace,run_group
    key=row['id']
    if key not in TESTS and not ('terrain_controls' in plan and key in TERRAIN_TESTS):return
    spec=plan['diagnosis']['science_checks']
    exe=kit/'tests/science-checks.exe'
    require(filehash(exe)==spec['exe'],'附加测试程序已变动')
    stage=Workspace(folder,kit/'validation/cpp-data.zip')
    log=logs/(key+'-control.log')
    group=subgroup(key)
    result=run_group(exe,stage,env,kit/'etc/SpiceQL/spiceqldb.hdf',
                     group['group'],group['ids'],log,limit)
    result.update(exe=spec['exe'],log_sha256=filehash(log))
    row['control_cpp']=result

def verify_control(plan,row,logs=None):
    """Ensure a new executable really ran the designated tests, separately."""
    key=row['id']
    result=row['control_cpp']
    verify(subgroup(key),result)
    require(result['exe']==plan['diagnosis']['science_checks']['exe'] and
            re.fullmatch('[0-9a-f]{64}',result['log_sha256']) and
            math.isfinite(result['seconds']) and result['seconds']>=0,'附加测试记录不完整')
    if logs is not None:
        log=logs/(key+'-control.log')
        require(not log.is_symlink() and filehash(log)==result['log_sha256'],'附加测试日志有变动')
    require(result['status']=='PASS' and result['exit']==0 and
            not result['issues'] and not result.get('assertions'),'附加 C++ 测试没有全部通过')

def body(text,key,line):
    header,sep,rest=text.partition('\n')
    require(sep and header.replace('\\','/')=='build/gtest/src/'+key[4:]+'.cpp:'+str(line),
            '上游断言位置变化')
    return rest

def near(message,left,right,tol):
    lhs,rhs,eps=map(re.escape,(left,right,tol))
    match=re.fullmatch(r'The difference between '+lhs+' and '+rhs+' is '+NUMBER+
                       r', which exceeds '+eps+r', where\n'+lhs+' evaluates to '+NUMBER+
                       r',\n'+rhs+' evaluates to '+NUMBER+r', and\n'+eps+
                       ' evaluates to '+NUMBER+r'\.\n?',message)
    require(match,'上游数值断言缺失或发生变化')
    delta,x,y,t=map(float,match.groups())
    require(all(map(math.isfinite,(delta,x,y,t))) and t==float(tol) and
            delta==abs(x-y) and delta>t,'上游数值断言内部不一致')
    return x,y

def check_original(plan,case,row):
    """Validate all 13 raw assertion failures, not only the first per test."""
    key=row['id']
    verify(case,row)
    raw=row['assertions']
    require(row['status']=='REVIEW' and set(raw)==set(row['issues'])==set(TESTS[key]) and
            all(v==('FAIL' if name in raw else 'PASS') for name,v in row['cpp'].items()),
            '上游失败或跳过的子测试发生变化')
    if key==CLIPPER:
        for name,fields in CLIPPER_FIELDS.items():
            for text,(line,camera,index,axis,old) in zip(raw[name],fields,strict=True):
                method='Latitude' if axis==-2 else 'Longitude'
                match=re.fullmatch(r'Expected equality of these values:\n  cam->Universal'+method+
                                   r'\(\)\n    Which is: '+NUMBER+r'\n  '+NUMBER+r'\n?',body(text,key,line))
                expected=plan['diagnosis']['axes'][camera][index]['measured'][axis]
                require(match and list(map(float,match.groups()))==[expected,old],
                        'Clipper 原始经纬度与光线实测不符')
    elif key==POLYGON:
        for text,line in zip(raw[TESTS[key][0]],(151,152,151,152,151,155,156),strict=True):
            lhs,rhs,old,ref=POLYGON_VALUES[line]
            baseline,value=near(body(text,key,line),lhs,rhs,'1e-6')
            require(baseline==old and abs(value-ref)<=1.e-6,'水星可见轮廓或质心偏移')
    elif key==CAMSTATS:
        text,=raw[TESTS[key][0]]
        x,y=near(body(text,key,110),'(double) group.findKeyword("LocalRadiusStandardDeviation")',
                 '54.219159576357001','3.9e-05')
        require(y==54.219159576357001 and
                abs(x-plan['precision']['corrected_radii']['stream']['exact'])<1.e-10,
                '标准差断言与实测偏离')
    elif key==SHADOW:
        text,=raw[TESTS[key][0]]
        x,y=near(body(text,key,80),'int(shadowStats["NumRayDemIntersections"])','10223','30')
        require(y==10223 and x==plan['precision']['shadow']==10177,'求交计数断言与实测偏离')
    return sum(map(len,raw.values()))

def assess(plan,case,row):
    count=check_original(plan,case,row)
    verify_control(plan,row)
    n=len(TESTS[row['id']])
    return f'原始 {count} 条失败断言全部复核，独立 C++ 对照 {n}/{n} 通过'
