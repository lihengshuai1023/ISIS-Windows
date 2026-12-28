"""Two independent diagnostics. Both preserve all original workflow verdicts."""
import collections,csv,io,math,re
from pathlib import Path

FIT='T-phoempglobal-case01'
OUTPUT='output/henyey_minnaert_noatm.pvl'
FIELDS=('PhaseList','KList','PhaseCurveList')

def parse_fit(text):
    data={}
    for field in FIELDS:
        values=re.findall(r'\b'+field+r'\s*=\s*\(([^)]+)\)',text)
        if len(values)!=1:raise ValueError('Missing or duplicate '+field)
        data[field]=[float(x.strip())for x in values[0].split(',')]
    check_fit(data)
    return data

def check_fit(data):
    if (set(data)!=set(FIELDS) or data['PhaseList']!=list(range(0,171,10)) or
            any(not isinstance(v,list) or len(v)!=18 or not all(math.isfinite(x)for x in v)for v in data.values())):
        raise ValueError('Different global photometry table')

def extract(plan,key,row,work):
    if 'themis_radii'in plan and key in plan['themis_radii']['workflows']:
        numbers=row['observed']['stdout']['numbers']
        row['diagnostic_values']=[numbers[f]for f in plan['themis_radii']['fields']]
    if 'minnaert'in plan and key==FIT:
        file=work/OUTPUT
        if file.is_symlink()or file.stat().st_size>65536:raise ValueError('Unexpected global fit output')
        from package_identity import filehash
        if filehash(file)!=row['file_outputs'][OUTPUT]['sha256']:raise ValueError('Different global fit output')
        row['diagnostic_values']=parse_fit(file.read_text(encoding='utf-8-sig'))

def validate(plan,key,row):
    item=row.get('diagnostic_values')
    if key in plan.get('themis_radii',{}).get('workflows',{}):
        if not isinstance(item,list) or len(item)!=3 or any(not math.isfinite(v)or v<=0 for v in item):
            raise ValueError('Missing THEMIS radius measurements')
        if 'observed'in row:
            numbers=row['observed']['stdout']['numbers']
            if item!=[numbers[k] for k in plan['themis_radii']['fields']]:raise ValueError('Wrong radius samples')
    elif key==FIT and 'minnaert'in plan:check_fit(item)
    elif item is not None:raise ValueError('Unexpected diagnostic values')

def table(plan,records):
    actual={r['id']:r for r in records}
    result={}
    sheet=io.StringIO(newline='')
    writer=csv.writer(sheet,delimiter='\t',lineterminator='\r\n')
    writer.writerow(['流程编号','流程判定','统计项','位置','单位','Linux 原值','独立复算','本次值',
                     '本次与 Linux 绝对差','本次与独立复算绝对差','复算方法','复算采样数'])
    def measure(key,field,index,units,primary,second,observed,method,count=''):
        row=result.setdefault(field,dict(expected=0,measured=0,max_stock=None,max_recomputed=None))
        row['expected']+=1
        raw=other=''
        if observed is not None:
            row['measured']+=1
            raw=abs(primary-observed)
            other=abs(second-observed)
            row['max_stock']=max(row['max_stock']or 0.,raw)
            row['max_recomputed']=max(row['max_recomputed']or 0.,other)
        writer.writerow([key,actual.get(key,{}).get('status','NOT_RUN'),field,index,units,primary,second,
                         observed,raw,other,method,count])
    def seen(key):
        row=actual.get(key,{})
        if row.get('status')not in ('PASS','REVIEW'):return
        validate(plan,key,row)
        return row['diagnostic_values']
    for key,config in sorted(plan.get('themis_radii',{}).get('workflows',{}).items()):
        values=seen(key)
        for i,(first,second) in enumerate(zip(config['stock']['values'],config['two_pass']['values'])):
            measure(key,'LocalRadiusStandardDeviation',i+1,'m',first,second,None if values is None else values[i],
                    '两遍计算样本标准差')
    if 'minnaert'in plan:
        reference=plan['minnaert']
        values=seen(FIT)
        for i,trial in enumerate(reference['phases']):
            for field,ref in [('KList','K'),('PhaseCurveList','phase_curve')]:
                measure(FIT,field,str(trial['phase'])+'°','1',reference['stock'][field][i],trial[ref],
                        None if values is None else values[field][i],'消去幅值后用二分法求解',trial['samples'])
    return result,sheet.getvalue().encode('utf-8-sig')

def save(dest,plan,records):
    summary,body=table(plan,records)
    (dest/'numerics.tsv').write_bytes(body)
    return summary

def check(dest,plan,records,declared):
    if 'minnaert'not in plan and 'themis_radii'not in plan:return declared is None
    summary,body=table(plan,records)
    path=dest/'numerics.tsv'
    return (declared==summary and path.is_file() and not path.is_symlink() and path.stat().st_size==len(body)
            and path.read_bytes()==body)

def brief(rows):
    lines=['独立数值复核见 numerics.tsv。下列最大绝对差不改变原用例判定。']
    for key,label in [('LocalRadiusStandardDeviation','THEMIS 局部半径标准差（米）'),('KList','Minnaert 的 K 系数'),
                      ('PhaseCurveList','归一化相位曲线')]:
        if key not in rows:continue
        info=rows[key]
        text=f"{label}，已核对 {info['measured']}/{info['expected']} 项"
        if info['measured']:
            text+=f"，对 Linux 原值 {info['max_stock']:.6g}，对独立复算 {info['max_recomputed']:.6g}"
        lines.append(text+'。')
    return lines
