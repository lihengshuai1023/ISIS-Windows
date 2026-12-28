"""Retain the first hardware run's 32 problem IDs without reading old results.

Outcomes below are computed only from the current journal. The independent
SPK and CSV tests are additional measurements, never substitutes for the
Linux reference, the upstream assertions or the two terrain controls.
"""
import csv,io,collections,math
from field_checks import CTX,WEB,RING,THEMIS,verify

CRASH=('CPP-BlobTests','CPP-GTiffTests','OBJ-IsisAml')
REVIEW=(
    'CPP-ClipperPushBroomCameraTests','CPP-FunctionalTestsCamstats',
    'CPP-FunctionalTestsHist','CPP-FunctionalTestsIsisminer_c935ce0f6686',
    'CPP-FunctionalTestsShadow','OBJ-DatabaseFactory','OBJ-DawnVirCamera',
    'OBJ-ImageOverlapSet','OBJ-ProcessExportPds4','OBJ-ProcessMapMosaic',
    'R-hijitter-default','R-thmproc-vis',*sorted(CTX),'S-export-cassis',
    THEMIS,'S-network-noproj','T-hijitter-withCrop',
    RING,'T-tgocassismos-default','T-thmbasemap1-dayonly','T-thmbasemap1-nightonly',
    'W-R-thmproc-vis','W-T-hijitter-withCrop','WEB-Terrain','WEB-loopback')
TARGETS=CRASH+REVIEW
JITTER={'T-hijitter-withCrop','W-T-hijitter-withCrop','R-hijitter-default'}

def attitude(ref,observed):
    # q and -q describe the same orientation. For the report compare
    # normalized quaternions on the shorter arc. Store the measured
    # component deltas and determinant-free chord ratio as well.
    def pointing(data):return data['files']['output/cktable.csv']['pointing']
    a,b=pointing(ref),pointing(observed)
    n=len(a['epochs'])
    if n!=1701 or any(len(v)!=n for v in (b['epochs'],a['quaternions'],b['quaternions'])):
        raise ValueError('Incomplete HiRISE attitude table')
    def unit(q):
        if len(q)!=4:raise ValueError('Invalid quaternion shape')
        norm=math.sqrt(sum(x*x for x in q))
        if not math.isfinite(norm) or abs(norm-1.)>1.e-9:raise ValueError('Invalid quaternion norm')
        return [v/norm for v in q]
    highest=0.
    for q,r in zip(a['quaternions'],b['quaternions']):
        pairs=list(zip(unit(q),unit(r)))
        s,t=sorted((sum((x-y)*(x-y) for x,y in pairs),sum((x+y)*(x+y) for x,y in pairs)))
        highest=max(highest,s/t)
    return dict(rows=n,max_squared_ratio=highest,epoch=max(abs(x-y) for x,y in zip(a['epochs'],b['epochs'])))

def arcsec(measure):
    return math.degrees(4*math.atan(math.sqrt(measure['max_squared_ratio'])))*3600.

def inventory(items):
    missing=set(TARGETS)-{v['id'] for v in items}
    if len(TARGETS)!=32 or len(set(TARGETS))!=32 or missing:
        raise ValueError('Recheck the hardware regression list '+str(sorted(missing)))

def table(plan,records):
    rows={r['id']:r for r in records}
    out=io.StringIO()
    write=csv.writer(out,delimiter='\t',lineterminator='\r\n').writerow
    write(['用例','首次实机','本轮','太阳黄经与 SPK 绝对差（度）','逐列数值数','字段变化数','独立核验超差数',
           '原始基准超差像元','修正基准超差像元','地面方位角与切平面复算绝对差（度）'])
    counts=collections.Counter()
    crash={}
    solar=[]
    rejected=0
    ring=az=None
    traces={}
    cases={c['id']:c for c in plan.get('cases',[]) if c['id'] in JITTER}
    def outside(r):
        px=r.get('pixels')
        if not px or any(x.get('status')=='FORMAT' for x in px.values()):return None
        return sum(x.get('over',0) for x in px.values())
    for key in (*TARGETS,'WEB-USGS'):
        row=rows.get(key,{})
        status=row.get('status','NOT_RUN')
        if status in ('PASS','REVIEW'):verify(plan,row)
        if key in CRASH:crash[key]=status
        if key in TARGETS:counts[status]+=1
        obs=row.get('field_check',{}) if status in ('PASS','REVIEW') else {}
        if key in WEB or key in CTX:
            if obs:solar.append(obs['error_deg'])
        if key==RING and obs:
            ring={k:obs[k] for k in ('numeric','maximum','rejected','changes')}
        if key==THEMIS and obs:az=obs['azimuth_error_deg']
        if key in JITTER and status in ('PASS','REVIEW'):
            recipe=cases[key]
            traces[key]=[attitude(v['reference'],row['observed']) for v in (recipe,recipe['dem_pair'])]
        rejected+=obs.get('rejected',0)
        if key in TARGETS:
            write([key,'FAIL' if key in CRASH else 'REVIEW',status,obs.get('error_deg'),obs.get('numeric'),
                   len(obs['changes']) if 'changes'in obs else None,obs.get('rejected'),
                   outside(row) if 'dem_pair' in row else None,outside(row.get('dem_pair',{})),obs.get('azimuth_error_deg')])
    return dict(counts=dict(counts),crashes=crash,solar=len(solar),max_deg=max(solar,default=None),
                rejected=rejected,ringspt=ring,azimuth=az,attitudes=traces),out.getvalue().encode('utf-8-sig')

def save(dest,plan,records):
    summary,body=table(plan,records)
    (dest/'retest.tsv').write_bytes(body)
    return summary

def check(dest,plan,records,declared):
    if not plan.get('field_checks'):return declared is None
    summary,body=table(plan,records)
    path=dest/'retest.tsv'
    return (declared==summary and path.is_file() and not path.is_symlink()
            and path.stat().st_size==len(body) and path.read_bytes()==body)

def brief(data):
    counts=data['counts']
    lines=['首次 Windows 实测的 32 项问题，本轮结果见 retest.tsv。',
           '    '+'    '.join(f"{k} {counts.get(k,0)}" for k in ('PASS','REVIEW','FAIL','SKIP','NOT_RUN')),
           '    上次异常退出的三项    '+'    '.join(k+' '+v for k,v in data['crashes'].items())]
    if data['solar']:
        lines.append(f"    CTX 太阳黄经独立核验 {data['solar']}/8 次，直接从 SPK 计算的最大绝对差为 {data['max_deg']:.5g}°，限值为 1e-8°。")
    if data['ringspt']:
        ring=data['ringspt']
        lines.append(f"    ringspt 核对 {ring['numeric']} 个数值、文件名和 UTC。变化 {len(ring['changes'])} 项，超差 {ring['rejected']} 项。")
        for v in ring['changes']:
            lines.append(f"        第 {v['row']} 行 {v['field']}    Linux {v['reference']}    本轮 {v['observed']}")
    if data.get('azimuth') is not None:
        lines.append(f"    THEMIS 星下点地面方位角与独立向量复算相差 {data['azimuth']:.5g}°，限值为 1e-8°。")
    for key,(one,two) in sorted(data.get('attitudes',{}).items()):
        lines.append(f"    {key}    {one['rows']} 个姿态，历元最大相差 {max(one['epoch'],two['epoch']):.5g} 秒，"
                     f"相对原始与修正 Linux 计算的最大转角分别为 {arcsec(one):.6g} 和 {arcsec(two):.6g} 角秒。")
    lines.append('    独立复核保留原始比对结论。NOT_RUN 表示本轮未取得记录。')
    return lines
