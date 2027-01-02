"""Release 11 scientific references for six GoogleTest groups and five classes.

These are an additional comparison, leaving the original test executable, truth
files, failed assertions and raw journal untouched.  A result must match the new
references and account for every discrepancy with the original observations.
"""
import json
import re
import zipfile

import class_dates
import class_trials
import diagnosis
import science_review as science
import terrain_review as terrain
from class_compare import checksum, compare
from science_review import require

CPP = {**science.TESTS, **science.TERRAIN_TESTS}
IDS = (*CPP, diagnosis.MOSAIC, diagnosis.DRIVER, diagnosis.VIR, terrain.SITE, class_dates.KEY)


def references(plan):
    """Build the JSON table from independent references, without Windows journals."""
    axes = plan['diagnosis']['axes']
    precision = plan['precision']
    # Photomet statistics from the Linux first-intersection solver, as in
    # tools/terrain_checks.py.  CaSSIS count and sum come from the uncompressed
    # Linux float32 extended-* streams, excluding the ISIS Null code.
    return {
        science.CAMSTATS: dict(radius_std_m=precision['corrected_radii']['stream']['exact'],
                               samples=10000, abs_m=1e-10),
        science.SHADOW: dict(intersections=10177, samples=10000),
        science.CLIPPER: {name: [v['measured'][-2:] for v in axes[name]] for name in ('Nac', 'Wac')},
        science.POLYGON: dict(by_line={str(k): v[-1] for k,v in science.POLYGON_VALUES.items()},
                              abs_deg=1e-6),
        terrain.PHOTO: dict(dem=[14792.766062792969, 147927660.62792969, 658.03678894903817],
                            ellipsoid=[14749.076152636719, 147490761.52636719, 563.5817288298008],
                            abs_tol=1e-6),
        terrain.TGO: dict(pan=[860428, 70857.36458580196], red=[797575, 78810.68824041635],
                          nir=[812246, 78150.54819598794], blu=[812949, 42226.88534228876]),
        diagnosis.MOSAIC: dict(precision['mosaic']),
        diagnosis.DRIVER: dict(mysql=1, sqlite_transaction=True),
        diagnosis.VIR: dict(latlon=[v['measured'][-2:] for v in axes['Vir']]),
        terrain.SITE: dict(lola_deg=[12.530032954745849, 67.72591135802003], abs_deg=1e-10),
        class_dates.KEY: dict(tag='modification_date', count=25, clock='UTC0'),
    }


def _text(path):
    require(path.is_file() and not path.is_symlink() and 0 < path.stat().st_size < 8*2**20,
            '日志缺失或长度异常 '+path.name)
    return path.read_text(encoding='utf8')


def _gtest(log, result):
    """Tie the JSON results to the actual console transcript, including all failures."""
    text = _text(log)
    runs = text.split('[ RUN      ] ')
    raw = result.get('assertions', {})
    n = len(result['ids'])
    passed = n-len(raw)
    require(len(runs)==n+1 and text.count(': Failure\n')==sum(map(len,raw.values())) and
            re.findall(r'(?m)^\[  PASSED  \] (\d+) tests?\.$',text)==[str(passed)] and
            re.findall(r'(?m)^\[==========\] (\d+) tests? from \d+ test suites? ran\.',text)==[str(n)],
            'GoogleTest 日志不完整 '+log.name)
    seen = set()
    for entry in runs[1:]:
        name, _, body = entry.partition('\n')
        require(name in result['cpp'] and name not in seen, '测试重复或缺失 '+name)
        seen.add(name)
        state = result['cpp'][name]
        require(state in ('PASS','FAIL'), '存在未执行的子测试 '+name)
        label = '[  FAILED  ] ' if state=='FAIL' else '[       OK ] '
        before, mark, after = body.partition(label+name+' (')
        require(mark and re.match(r'\d+ ms\)\n',after), '子测试状态与日志不符 '+name)
        failures = ''.join(t.replace('\n',': Failure\n',1)+'\n' for t in raw.get(name,[]))
        require(before.endswith(failures) and bool(failures)==(state=='FAIL'),
                '原始断言与日志不符 '+name)
    require(seen==set(result['ids']), 'GoogleTest 日志清单不完整')


def _photomet(row, target):
    for i,name in enumerate(CPP[terrain.PHOTO]):
        kind = 'dem' if i in (0,3) else 'ellipsoid'
        # The two ellipsoid deviations are below the original 1e-6 threshold.
        # The supplemental C++ test evaluates those as well as the valid count.
        lines = (0,1,3) if kind=='dem' else (0,1)
        for index, (offset, message) in enumerate(zip(lines,row['assertions'][name],strict=True)):
            body = science.body(message, terrain.PHOTO, 252+20*i+offset)
            field = ('Average','Sum','StandardDeviation')[index]
            old = re.search(r' and ([-.\deE+]+) is ',body)[1]
            value, _ = science.near(body, 'hist->'+field+'()', old, '.000001')
            require(abs(value-target[kind][index]) <= target['abs_tol'], 'Photomet 复算不符 '+name)


def _cassis(logs, target):
    import cassis_assertions
    batch = logs.parent
    folder = batch/json.loads((batch/'run.json').read_bytes())['cassis_default']['folder']
    info = json.loads((folder/'summary.json').read_bytes())['rows']
    for channel,(valid,total) in target.items():
        name = 'extended-'+channel
        count, actual = cassis_assertions.histogram(folder/(name+'.cub'))
        # terrain.assess has already required at most 1 ULP per changed pixel.
        # Only RED had a rounding difference, one float32 interval at DN ~0.1.
        require(count==valid and info[name]['different']<=int(channel=='red') and
                abs(actual-total)<=(2**-27 if channel=='red' else 0),
                'CaSSIS 高精度基准变化 '+channel)


def _cpp(root, plan, cases, row, logs, target):
    key = row['id']
    case = cases[key]
    science.verify_control(plan, row, logs)
    _gtest(logs/(key+'-control.log'),row['control_cpp'])
    _gtest(logs/(key+'.log'),row)
    if key in science.TERRAIN_TESTS:
        note = terrain.assess(root,plan,case,row,logs)
        if key==terrain.PHOTO:
            _photomet(row,target)
            return '四组 Photomet 统计量通过 Linux 首交点基准。'+note
        _cassis(logs,target)
        return '四波段有效数及求和通过高精度基准。'+note
    # Validates every old assertion against the new independent values, plus
    # the underlying samples, shadow image, camera rays or polygon control.
    _, note = diagnosis.assess(plan,cases,row)
    if key==science.SHADOW:
        probe = row['observations']['shadow']
        require(probe['observed']['stdout']['numbers']['numraydemintersections']==target['intersections']
                and sum(p['samples'] for p in probe['pixels'].values())==target['samples'],
                '阴影无缓存求交基准变化')
    if key==science.CAMSTATS:
        require(len(row['observations']['radii'])==target['samples'], '半径样本不全')
    return note


def _class(root, plan, cases, row, logs, target):
    key = row['id']
    case = cases[key]
    name = case['app']
    class_trials.verify(case,row)
    val = root/'validation'
    item = class_trials.catalog(val)[name]
    with zipfile.ZipFile(val/'class-linux.zip') as archive:
        original = json.loads(archive.read(name+'.json'))['text']
    with zipfile.ZipFile(val/'class-fixtures.zip') as archive:
        truth = archive.read(name+'/'+name+'.truth').decode('utf8',errors='ignore')
    text = _text(logs/(key+'.log'))
    d = row['details']
    if key==diagnosis.MOSAIC:
        text, border = text.split('\n--- Independent cropped mosaic and border check ---\n')
        require(border.split()==(
            'Group = ImageLocation File = unitTest_crop.cub StartSample = 1 StartLine = 1200 End_Group '
            'Group = ImageLocation File = unitTest_nocrop.cub StartSample = 1 StartLine = 1 End_Group').split(),
            '拼接影像位移或来源变化')
    require(checksum(original)==case['linux_sha256'] and checksum(text)==d['output']==d['normalized']
            and compare(original,text,item)==d['cross']
            and compare(truth,text,item,strict=False)==d['upstream'],
            '类测试实测日志或原判定不一致 '+name)
    if key==terrain.SITE:
        return terrain.assess(root,plan,case,row,logs)
    _, note = diagnosis.assess(plan,cases,row)
    if key==diagnosis.MOSAIC:
        require(d['grid']==target and target['size']==[2215,3270] and d['same_common_grid'],
                '拼接范围或像元摘要变化')
        updated = original.replace('Lines   = 3271\n','Lines   = 3270\n')
        # Keep the original exclusions for storage offsets, tile layout, etc.
        require(updated!=original and compare(updated,text,item)['status']=='MATCH',
                '拼接网格以外的字段有变化')
    elif key==diagnosis.DRIVER:
        db = 'Driver available [mysql]: '
        require(original.count(db+'0\n')==1 and text==original.replace(db+'0\n',db+str(target['mysql'])+'\n'),
                '驱动清单或数据库输出变化')
    elif key==diagnosis.VIR:
        require(text==original,'Dawn 相机与 Linux 同算法全文不符')
    elif key==class_dates.KEY:
        window = d['date_window']
        require(len(window['dates'])==target['count'] and window['zone']==target['clock'],
                'PDS4 日期数量或时区有误')
    return note


def assess(root, plan, cases, row, logs):
    """Return a short explanation or raise. Requires a sealed plan and current logs."""
    key = row['id']
    case = cases[key]
    require(key in IDS and row['kind']==case['kind'] and row['app']==case['app'] and
            row['status'] in ('PASS','REVIEW') and row['checks']>0 and
            not any(row.get(k) for k in ('precision_error','diagnosis_error','terrain_error')),
            '原始测试或测量不完整 '+key)
    require(plan['object_baselines']==references(plan),'类或 C++ 基准表不完整')
    target = plan['object_baselines'][key]
    return (_cpp if key in CPP else _class)(root,plan,cases,row,logs,target)
