"""Match per-point camera statistics to the actual full preflight and its program files."""
from pathlib import Path
import csv,io,json,hashlib,math,re,struct,zipfile
import radius_control as rc
from layout import build,src
FILE='radius-samples.tsv'

def table(records):
    headers=['Line','Sample','Linux_radius_m','Wine_radius_m','Difference_m']
    buffer=io.StringIO()
    writer=csv.writer(buffer,delimiter='\t',lineterminator='\r\n')
    writer.writerow(headers)
    for (s1,l1,r1),(s2,l2,r2) in zip(*records):
        if (s1,l1)!=(s2,l2):raise ValueError('Different camera sample positions')
        writer.writerow([l1,s1,repr(r1),repr(r2),repr(r2-r1)])
    return buffer.getvalue().encode('utf8')

def check(root,source,row,dest):
    replay=json.loads((root/'validation/linux-replay.json').read_bytes())['inputs']['programs']
    with zipfile.ZipFile(root/'validation/cpp-data.zip') as z:
        fixture=hashlib.sha256(z.read(rc.FIXTURE)).hexdigest()
    if fixture!=rc.digest(root/'samples/upstream/camstats/camstats-default.cub'):raise ValueError('Wrong camstats input')
    records=[]
    cases={}
    for name,win in [('linux',False),('wine',True)]:
        folder=source/name
        entry=json.loads((folder/'result.json').read_bytes())
        data=(folder/'measure/radii.raw').read_bytes()
        path=(build/'stage/isis' if win else src)/'src/base/objs/CameraStatistics/CameraStatistics.cpp'
        generated=folder/'CameraStatistics.cpp'
        if (rc.instrument(path.read_text())!=generated.read_text() or
            rc.digest(generated)!=entry['instrumented'] or rc.digest(Path(rc.__file__))!=entry['script'] or
            entry['probe']!=entry['traced_exe'] or entry['probe']!=rc.digest(folder/('camstats.exe' if win else 'camstats')) or
            entry['library']!=(rc.digest(root/'bin/isis.dll') if win else replay['libisis.so']) or
            entry['shipped_exe']!=(rc.digest(root/'bin/camstats.exe') if win else replay['camstats']) or
            entry['source']!=fixture or entry['stream']!=rc.analyze(data)):
            raise ValueError('Outdated camera statistic evidence: '+name)
        if not math.isclose(entry['shipped'],entry['traced'],abs_tol=1e-12,rel_tol=0):
            raise ValueError('Instrumentation changed '+name+' result')
        detail=entry['stream']
        if abs(detail['exact' if win else 'legacy']-entry['shipped'])>1e-9:
            raise ValueError('Raw radius stream does not reproduce the reported result')
        entry['error_m']=entry['shipped']-detail['exact']
        cases[name]=entry
        records.append(list(struct.iter_unpack('<iid',data)))
    result=row.get('cpp',{}).get(rc.NAME)
    if result not in ('PASS','FAIL'):raise ValueError('Incomplete upstream camstats test')
    if result=='FAIL':
        message=row.get('issues',{}).get(rc.NAME,'')
        match=re.search(r'LocalRadiusStandardDeviation"\) evaluates to ([0-9.eE+-]+)',message)
        if not match or abs(float(match[1])-cases['wine']['shipped'])>1e-10:
            raise ValueError('Recheck upstream camstats diagnostic')
    differences=[abs(r1-r2)for (_,_,r1),(_,_,r2) in zip(*records)]
    payload=table(records)
    (dest/FILE).write_bytes(payload)
    return dict(scope='Sample standard deviation in metres. Separate instrumented camstats process. '
                'Exact rational sums of the recorded doubles, independently checked with two centered passes. '
                'The legacy formula is also evaluated in the original order. The C++ verdict is unchanged.',
                controls=cases,upstream=result,expected=rc.EXPECTED,tolerance=rc.TOL,
                max_input_difference_m=max(differences),changed=sum(n!=0 for n in differences),
                centered_difference_m=cases['wine']['stream']['exact']-cases['linux']['stream']['exact'],
                table_sha256=hashlib.sha256(payload).hexdigest())

def verify(root,folder,row,proof):
    path=folder/FILE
    if (rc.digest(path)!=proof['table_sha256'] or proof['upstream']!=row['cpp'][rc.NAME] or
        proof['controls']['wine']['library']!=rc.digest(root/'bin/isis.dll') or
        proof['controls']['wine']['shipped_exe']!=rc.digest(root/'bin/camstats.exe')):
        raise ValueError('Radius sample evidence changed')
    with path.open(encoding='utf8',newline='') as stream:
        body=list(csv.reader(stream,delimiter='\t'))[1:]
    if len(body)!=10000 or any(len(v)!=5 for v in body):raise ValueError('Incomplete radius table')
    for index,name in enumerate(('linux','wine')):
        raw=b''.join(struct.pack('<iid',int(v[1]),int(v[0]),float(v[2+index])) for v in body)
        if proof['controls'][name]['stream']!=rc.analyze(raw):raise ValueError('Radius values changed')
    if any(float(v[3])-float(v[2])!=float(v[4]) for v in body):raise ValueError('Radius delta changed')

def report(proof):
    left,right=[proof['controls'][k] for k in ('linux','wine')]
    return [f"camstats 的上游局部半径标准差断言结果为 {proof['upstream']}，原始期望 {proof['expected']:.12f} 米，容差 {proof['tolerance']:.6f} 米。",
            f"    Linux 原值 {left['shipped']:.12f} 米。相同半径用精确求和复算得到 {left['stream']['exact']:.12f} 米。",
            f"    Wine 实测 {right['shipped']:.12f} 米。对其采样值独立复算的差为 {abs(right['error_m']):.3g} 米。",
            f"    两端 10,000 个采样半径的最大差为 {proof['max_input_difference_m']:.3g} 米，逐点结果见 {FILE}。"]
