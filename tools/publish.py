"""Create a new retained local release with its source archives and validation evidence.

Run after sealing and testing the kit. Never publish results from the build host
in the directory used for a user's Windows hardware test.
"""
import argparse,collections,concurrent.futures,hashlib,json,os,re,shutil,subprocess,sys,tempfile,zipfile
from pathlib import Path
from layout import a
sys.path.insert(0,str(a/'tests'))
from package_identity import filehash,runtime_files,science_files
from verify_package import entries
from inventory import inventory,readplan,signature
from run_report import render
from evidence import get
from export_sources import Bundle

ARCHIVES=('Build-inputs.zip','Notices.zip','Port.zip','Win64-SDK.zip')
EVIDENCE=('wine-summary.json','wine-cases.json','disabled-diagnostics.json','gcc-examples.json',
          'rebuild.json','measurements.json','camera-traces.zip','radius-samples.tsv','data-controls.json','public-products.json')
INVALID=re.compile(r'[\x00-\x1f:"*?<>|\\]')
RESERVED=re.compile(r'(?i)(?:CON|AUX|PRN|NUL|COM\d|LPT\d)(?:\..*)?')

def catalog(root):
    """Check names and types before installing on a case-insensitive volume."""
    unique=set()
    files={}
    for path in sorted(root.rglob('*')):
        name=path.relative_to(root).as_posix()
        if (name.casefold() in unique or path.is_symlink() or len(name)>212 or INVALID.search(name)
             or path.name.endswith(('.',' ')) or RESERVED.fullmatch(path.name)):
            raise ValueError('Invalid Windows path '+name)
        unique.add(name.casefold())
        if path.is_dir():continue
        if not path.is_file():raise ValueError('Unexpected file '+name)
        if name.split('/')[0] in ('results','work') or path.suffix.lower() in ('.pyo','.pyc') or '__pycache__' in path.parts:
            raise ValueError('Unexpected runtime artifact '+name)
        files[name]=path
    return files

def source_check(path):
    with zipfile.ZipFile(path) as archive:
        names=archive.namelist()
        if len(names)!=len(set(names)) or not names:raise ValueError('Bad archive list '+path.name)
        for name in names:
            if '\\' in name or ':' in name or any(v in ('','.','..') for v in name.split('/')):
                raise ValueError('Unexpected archive entry '+name)
        if path.name=='Win64-SDK.zip':
            if 'ISIS-GCC/Build-Examples.cmd' not in names or archive.testzip():raise ValueError('Invalid GCC SDK')
            return
        index=json.loads(archive.read('manifest.json'))
        if set(names)!=set(index)|{'manifest.json'}:raise ValueError('Incomplete source archive '+path.name)
        if path.name=='Port.zip':
            tree=Bundle(path)
            tree.tree(a,'isis-full-windows')
            if set(tree.files)!=set(index):raise ValueError('Regenerate Port.zip after editing the port')
        for name,digest in index.items():
            with archive.open(name) as stream:
                if hashlib.file_digest(stream,'sha256').hexdigest()!=digest:
                    raise ValueError('Invalid source '+name)
            if path.name=='Port.zip' and filehash(tree.files[name])!=digest:raise ValueError('Stale source '+name)

def record(root):
    """Require a complete independent preflight and preserve all its statuses."""
    plan,plan_sha=readplan(root)
    release=get(root/'release.json')
    from sample_index import verify as verify_samples
    verify_samples(root,plan,release)
    folder=root/'validation/evidence'
    info=get(folder/'wine-summary.json')
    journal=get(folder/'wine-cases.json')
    rows=journal['cases']
    if (release['id']!=info['release'] or journal['build']!=info['release'] or journal['run']!=info['id']
            or info['plan_sha256']!=plan_sha or release['plan_sha256']!=plan_sha
            or not info['platform'].startswith('Wine ') or not info['finished'] or info['offline']
            or any(info[k] for k in ('pending','missing','unselected','consistency','reused_ids','resumed_from'))):
        raise ValueError('Preflight version or completion mismatch')
    expected={c['id']:c for c in inventory(plan)}
    if set(expected)!=set(rows) or len(rows)!=info['reported'] or len(rows)!=release['test_count']:
        raise ValueError('Preflight record inventory mismatch')
    if dict(collections.Counter(v['status'] for v in rows.values()))!=info['counts']:
        raise ValueError('Preflight totals mismatch')
    for key,v in rows.items():
        if v['app']!=expected[key]['app'] or v['kind']!=expected[key]['kind']:
            raise ValueError('Unexpected preflight case '+key)
    disabled=get(folder/'disabled-diagnostics.json')
    cpp=info['cpp']
    if set(disabled['wine'])!=set(cpp['disabled']) or set(disabled['linux'])!=set(cpp['disabled']):
        raise ValueError('Disabled test inventory mismatch')
    rebuild=get(folder/'rebuild.json')
    from compare_builds import check_resources
    check_resources(root,rebuild['resources'])
    gcc=get(folder/'gcc-examples.json')
    from sdk_proof import validate as verify_gcc
    applications=verify_gcc(root,gcc['application_build'])
    traces=get(folder/'measurements.json')
    controls=get(folder/'data-controls.json')
    from windows_locale import IDS,PROFILE,SAMPLES,sample_files
    loc=controls['locale']
    if (loc['release']!=release['id'] or loc['plan']!=release['plan_sha256']
            or sorted(loc['cases'])!=list(IDS) or loc['work_profile']!=PROFILE or
            loc['samples']!={key:sample_files(root,key) for key in SAMPLES} or
            dict(collections.Counter(loc['cases'].values()))!=loc['counts']):
        raise ValueError('Unverified Windows path results')
    from python_upstream import CASES,profile as python_profile
    from layout import src
    py=controls['python_upstream']
    if (py['profile']!=python_profile(root,src) or py['cases']!={k:'passed' for k in CASES} or
            py['collected']!=len(CASES) or py['code']!=0):
        raise ValueError('Unexpected Python binding or downloader tests')
    import ctx_check
    if rows[ctx_check.KEY]['status'] in ('PASS','REVIEW'):
        ctx_check.verify(plan,rows[ctx_check.KEY])
    shadow=controls['shadow']
    scale=controls['barscale']
    if (scale['wine']['trials']!=scale['linux']['trials'] or
        scale['wine']['lib']!=filehash(root/'bin/isis.dll') or
        scale['wine']['exe']!=filehash(root/'bin/barscale.exe')):
        raise ValueError('Unexpected barscale measurements')
    import class_dates
    if (class_dates.analyze(root,rows)!=info['pds4_modification_date'] or
        rows[class_dates.KEY].get('details',{}).get('date_only')!=info['pds4_modification_date']):
        raise ValueError('PDS4 transcript evidence mismatch')
    import radius_audit
    radius_audit.verify(root,folder,rows[radius_audit.rc.KEY],controls['camstats'])
    from camera_roundoff import report as camera_report
    from cassis_grid import report as cassis_report
    measured=controls['applications']['counts']
    if measured['amended']!={'PASS':36} or sum(measured['stock'].values())!=36:
        raise ValueError('Missing stock and amended application comparisons')
    stock=measured['stock']
    distance=controls['distance']
    totals=distance['summary']
    if (set(totals)!={'meters50000','meters10000','pixels350'} or
        distance['wine']['library']!=filehash(root/'bin/isis.dll') or
        distance['wine']['exe']!=filehash(root/'bin/cnetstats.exe') or
        distance['previous_wine']['library']==distance['wine']['library']):
        raise ValueError('Control point filter evidence missing or mismatched')
    from distance_control import compare as pair_check
    for key,entry in totals.items():
        target=distance['wine']['tests'][key]
        if (entry!=pair_check(distance['linux']['tests'][key],target) or
            distance['before_after'][key]!=pair_check(distance['previous_wine']['tests'][key],target)):
            raise ValueError('Control point measurements changed')
    ground=sum(totals[k]['pairs']for k in totals if k.startswith('meters'))
    pair=controls['paired']
    public=controls['public_kernel']
    resume=controls['recovery']
    from pair_control import relations
    if (pair['build']!=release['id'] or pair['wine']!=relations(plan,rows) or
        pair['images']!=release['second_control_images'] or pair['totals']['samples']!=release['second_control_pixels']
        or public['sha256']!=filehash(root/'data'/public['key']) or resume['build']!=release['id']):
        raise ValueError('Diagnostic measurements are for a different build')
    maximum=max(totals[k]['max_abs']for k in totals if k.startswith('meters'))
    pixels=totals['pixels350']
    changed=sum(r['different_fields'] for r in distance['before_after'].values())
    if (filehash(folder/'camera-traces.zip')!=traces['zip_sha256'] or
        filehash(root/'sources/Build-inputs.zip')!=rebuild['input_archive'] or
        filehash(root/'sources/Win64-SDK.zip')!=gcc['archive_sha256'] or
        filehash(root/'bin/isis.dll')!=gcc['library']):
        raise ValueError('Evidence differs from the included archive or core')
    if (set(rebuild['files'])-set(rebuild['build_only'])!=set(get(root/'validation/native-imports.json')['graph']) or
        release['native_pe']!=rebuild['release_files'] or
        rebuild['release_exact']!=sum(v['exact']for k,v in rebuild['files'].items()if k not in rebuild['build_only'])):
        raise ValueError('Release binary inventory mismatch')
    if (gcc['status']!='PASS' or gcc.get('differences') or rebuild['missing'] or rebuild['extra']
        or rebuild['symbol_differences'] or rebuild['applications']!=release['commands']):
        raise ValueError('Unresolved build evidence')
    from public_control import save as save_public,check_native_table
    public_data=get(folder/'public-products.json')
    if public_data['build']!=release['id'] or public_data['plan_sha256']!=plan_sha:
        raise ValueError('Check the public product comparison release')
    archive=save_public(folder,public_data)
    stats=check_native_table(public_data,plan,rows)
    pairs=stats['pairs']
    default=plan['public_cubes']
    if {k:v for k,v in stats['wine'].items() if k!='NOT_RUN'}!=info['public_images']['cubediff']:
        raise ValueError('Report and per-file native comparison differ')
    both_good=pairs.get('IDENTICAL / IDENTICAL',0)
    both_diff=pairs.get('DIFFERENT / DIFFERENT',0)
    both_grid=pairs.get('GRID_MISMATCH / GRID_MISMATCH',0)
    distinct=sum(v for k,v in pairs.items() if len(set(k.split(' / ')))==2)
    reg=controls['registration']
    from attitude_control import recalculate,key as trial_name
    by_mode=reg['traces']
    for entry in by_mode.values():
        if entry['solution']!=recalculate(entry['chips'],entry['tables'][1]['rows']['986']):
            raise ValueError('Inconsistent registration diagnostic')
    cells=[by_mode[k]['solution']['selected'] for k in ('stock','amended','wine')]
    x0,y0=by_mode['wine']['solution']['weighted_position']
    x1,y1=by_mode['amended']['solution']['weighted_position']
    same_images={name:v['sha256'] for name,v in rows[trial_name]['pixels'].items()}==reg['controls']['wine']['measurements']['images']
    if reg['matches_wine_batch'] and not same_images:raise ValueError('Different retained HiRISE image')
    by_image=archive['wine']['methods'].get('PIXELS',{})
    from navigation_report import analyze,save as save_navigation,brief
    navigation=analyze(plan,rows)
    if navigation!=info['navigation']:raise ValueError('SPICE workflow results changed')
    save_navigation(folder,navigation)
    import module_report
    modules=module_report.checked(root,plan,info)
    if modules!=module_report.analyze(root,plan,{k:v['status']for k,v in rows.items()}):
        raise ValueError('Inconsistent source module report')
    if (sum(len(v['commands'])for v in modules.values())!=release['commands'] or
        sum(v['exercised']for v in modules.values())!=info['command_report']['apps']['exercised']):
        raise ValueError('Command and module totals differ')
    module_report.write(folder,modules)
    lines=[
        '开发阶段预检记录',
        '',
        '以下结果来自 Linux 上的 Wine 开发环境。请在 Windows 中运行 Run-All.cmd，查看新生成的 results\\REPORT.txt。',
        '本记录只对应随附的这个版本。每项均在同一轮预检中运行，未复用开发阶段旧记录。',
        f"应用总数 {release['commands']}，启动检查通过 {info['launched']} 项。处理流程总数 {release['workflows']:,}。",
        f"共 {release['native_pe']:,} 个 Windows PE 文件。外部系统组件与动态加载仍需实机验证。",
        '另跑了上游的 6 项 Python 测试，涵盖下载接口模拟、模块和安装信息以及脚本帮助。预检 6 项通过，详见 data-controls.json 的 python_upstream。',
        f"另在临时盘符上测试了本地工作目录含中文及空格的情况。共 {len(IDS)} 项，状态为 "+'，'.join(str(k)+' '+str(v) for k,v in sorted(loc['counts'].items()))+'。详见 data-controls.json 的 locale。',
        f"另验证 {len(SAMPLES)} 个流程的 {sum(len(v)for v in loc['samples'].values())} 个输入文件按测试名称提取到中文目录，已有文件保留，SHA256 一致。",
        '模块结果见 modules.tsv。'+module_report.brief(modules),
        *brief(navigation),
        '各次命令和整条流程的状态见 spiceinit.tsv。服务检查单独列出。',
        '上游默认禁用用例另行强制执行，未计入下方常规测试总数。',
    ]
    for platform,label in [('linux','Linux'),('wine','Wine')]:
        tally=collections.Counter(row['status'] for row in disabled[platform].values())
        lines.append(f"    {label}    通过 {tally['PASS']}，失败 {tally['FAIL']}，跳过 {tally['SKIP']}")
    lines.extend([
        f"离线重编与主构建逐字节相同 {rebuild['exact']:,} / {rebuild['primary']:,}，其中应用 {rebuild['exact_apps']} / {release['commands']}。",
        f"随包的 {rebuild['release_files']:,} 个 PE 文件有 {rebuild['release_exact']:,} 个逐字节一致。另有 {len(rebuild['build_only'])} 个 Python 虚拟环境辅助程序只保留在构建树中。",
        f"另核对 {rebuild['resources']['count']:,} 个运行资源和脚本，含 {rebuild['resources']['xml']} 份程序 XML，两个构建的内容一致。任务数据和由其生成的数据库另行核对。",
        '离线重编报告列出各个文件的校验值及差异。符号一致性不能证明数值相同。',
        f"Windows GCC 编译了 {applications['units']} 份应用源文件。{applications['passed']} 个应用入口通过启动检查。核心库使用 Clang 构建。",
        f"另抽取 34 个源码模块中 44 个 GCC 应用入口运行 {applications['products']['passed']} 个流程，核对 {applications['products']['pixels']['samples']:,} 个波段像元。",
        f"Windows GCC 的 stats、spiceinit 和 campt 三个示例已在 Wine 下完成 {gcc['checks']} 项检查。以上各项单列，未计入主程序的测试总数。",
        '水星 DEM、LRO 清单、MRO 指向时间范围和轨道核更新的复核见 data-controls.json。',
        f"补充下载检查从 USGS 公开存储获得一份 {public['bytes']:,} 字节的闰秒核，与包内 naif0012.tls 逐字节一致。",
        f"另一次 21 项离线试跑用副本模拟断电，续跑复用 {len(resume['reused'])} 条完整通过记录，两条损坏或中断记录重测通过。",
        f"10 个双对照流程中的 {pair['images']} 份栅格共含 {pair['totals']['samples']:,} 个像元。仅两套 Linux 对照之间就有 {pair['totals']['outside']:,} 个像元超差。",
        '该差值单独记录在 data-controls.json 的 paired 中。下文整套预检按实际输出分别与两套 Linux 对照比较。',
        '36 个流程采用另行编译的 Linux 应用作为对照。共 12 个程序，均在独立副本上复算通过。',
        f"以相同目标检查安装版 Linux 时，通过 {stock.get('PASS',0)} 项，差异 {stock.get('REVIEW',0)} 项，执行或产物检查失败 {stock.get('FAIL',0)} 项。两组数据均不计入 Windows 测试总数。",
        '详细比较见 data-controls.json 的 applications，裁剪拼接的独立检查见 mosaic。',
        f"克莱门汀号控制网有 {ground} 条米制、{pixels['pairs']} 条像素距离记录，点编号和返回顺序均与 Linux 一致。",
        f"与 Linux 的最大距离差为 {maximum:.4g} 米及 {pixels['max_abs']:.4g} 像素。Windows 距离筛选优化前后有 {changed} 个距离字段不同，见 distance。",
        *cassis_report(controls['cassis_grid']),
        *camera_report(controls['camera_roundoff']),
        *radius_audit.report(controls['camstats']),
        '另按 barscale 旧版 padctr 参数处理水星 MDIS 同名影像，并用火星地图检查叠加。两端加边、裁剪和叠加后的全部像元相同。历史测试仍归入手工或占位项。',
        f"阴影地形求交次数检查，原版 Linux 为 {shadow['stock_linux']}。Linux 绕过边界缓存时记录 {shadow['intersections']:,} 次，断言结果为 {shadow['linux_without_cache']}。",
        '    '+('Wine 的断言与 Linux 绕过边界缓存后的内容相同，保留上游断言失败记录。' if shadow['same_diagnostic'] else '详见 data-controls.json 中的 shadow 和原始断言记录。'),
        '公开参考档案的逐文件总表见 official-files.tsv。每份文件只计一次，手工或占位说明单列。',
        '下述 public-products.tsv 另按同名产物检查。表中未直接关联的条目可能已在总表中按上游中间步骤核对。',
        f"另行检查公开测试档案中 {archive['folders']} 个测试目录的 {archive['generic_files']:,} 份通用参考文件。只按同一测试目录及对应文件名关联。",
        f"有 {sum(by_image.values())} 份关联栅格，其中 {by_image.get('PIXEL_EXACT',0)} 份原始像元字节与 Wine 输出一致。标定和仿射变换另列。",
        f"其中 {release['published']['legacy_headers']} 份使用早期 PVL 结束标记。读取时只替换标签副本的结束标记并调整空白填充，像元起始位置及后续字节经核实保持不变。",
        '另用 ISIS cubediff 比较各平台的实际输出与按原文件 SHA-256 还原的公开影像。',
        f"其中 {default['makefile']} 幅使用上游 Makefile 指定的 DN 容差，{default['default']} 幅使用默认值 1e-8。",
        f"Linux 与 Wine 均符合容差 {both_good} 幅，均有差异 {both_diff} 幅，均报告尺寸不符 {both_grid} 幅，两端状态不同 {distinct} 幅。",
        '状态相同不能证明两端差值相同。公开档案的逐文件结果见 public-products.tsv，配对统计见 public-products.json 的 isis。',
        '同一份 Wine 输出与 Linux、USGS 两套对照的逐幅结果见 published.tsv。cubediff 即使正常退出也可能报告 Different。',
        f"单独复算 HiRISE 裁剪用例第 986 行的一处配准。原版 Linux、修正版 Linux、Wine 分别用 {cells[0]}、{cells[1]}、{cells[2]} 个点加权。",
        f"这里 Wine 与修正版 Linux 的列、行偏移绝对差各为 {abs(x1-x0):.5f}、{abs(y1-y0):.5f} 像元。",
        '复算影像及姿态表与本轮 Wine 预检'+('一致。' if reg['matches_wine_batch'] else '存在差异。')+'该局部样例不能解释所有像元差异，详见 data-controls.json 的 registration。',
        '文件名相同并不能保证输入版本、核文件、参数及后处理相同。诊断不计入整套预检的通过数。详见 public-products.tsv。',
        'PIXEL_EXACT 为原始像元一致，PIXEL_CLOSE 为容差内，PIXEL_DIFF 为存在超差。HASH_DIFF_ONLY 表示字节不同，无法由现有记录推断超差数量。',
        'GRID_OR_TYPE 表示尺寸或数据类型不一致。FIELDS 只比对已提取字段，SUMMARY 只比对内容摘要，SIZE 只比对文件长度。',
        'NO_NAME_LINK、NO_COMMON_SCHEMA 或 NOT_COMPARED 等表示缺少可直接比较的记录。NO_RESULT 表示没有返回相应产物的测量值。',
        '逐项结果见 wine-cases.json。详细汇总见 wine-summary.json。独立排查所用相机采样值和轨迹另存。',
        '',
    ])
    from application_report import save as save_commands
    records=[dict(v,id=k)for k,v in rows.items()]
    from public_images import save as save_images
    observed_public=save_images(folder,plan,records)
    if (observed_public!=info['public_images'] or observed_public['available']!=release['published']['images']
        or release['published']['index_sha256']!=signature(plan['published'])
        or sum(by_image.values())!=observed_public['available']
        or any(by_image.get(public_name,0)!=observed_public['counts'].get(status,0) for status,public_name in
              [('EXACT','PIXEL_EXACT'),('CLOSE','PIXEL_CLOSE'),('DIFFERENT','PIXEL_DIFF'),('FORMAT','GRID_OR_TYPE')])):
        raise ValueError('Inconsistent independent public raster report')
    from help_parameters import save as save_parameters
    if save_parameters(folder,plan,records)!=info['help_parameters']:raise ValueError('Help report mismatch')
    from form_checks import save as save_forms
    if save_forms(folder,plan,records)!=info['forms']:raise ValueError('Form report mismatch')
    from numerical_report import save as save_numerics
    if save_numerics(folder,plan,records)!=info['numerics']:raise ValueError('Numerics report mismatch')
    if plan.get('field_checks'):
        from retest_report import save as save_retest
        if save_retest(folder,plan,records)!=info['retest']:raise ValueError('Retest report mismatch')
        from retest_notes import guide
        (root/'START-HERE.txt').write_bytes(guide(release,info,rows))
    from official_report import save as save_official
    if save_official(folder,plan,records)!=info['official_files']:raise ValueError('Product ledger mismatch')
    from public_text import save as save_text
    if save_text(folder,plan,records)!=info['public_text']:raise ValueError('Additional public report mismatch')
    from file_outputs import save as save_files
    if save_files(folder,plan,records)!=info['file_outputs']:raise ValueError('Per-file report mismatch')
    if save_commands(folder,plan,records)!=info['command_report']:raise ValueError('Per-command report mismatch')
    full=render(dict(info,total=release['test_count']),records)
    (folder/'PREFLIGHT.txt').write_bytes(('\r\n'.join(lines)+'\r\n'+full).encode('utf-8-sig'))
    return release

def manifest(root,release,jobs=3):
    files=catalog(root)
    if 'SHA256SUMS' in files:raise FileExistsError(root/'SHA256SUMS')
    runtime=runtime_files(root)
    science=get(root/'validation/science-data.json')
    actual={name for name,p in science_files(root)}
    if set(science)!=actual:raise ValueError('Science file set changed')
    expected=release['science_data']
    if len(science)!=expected['files'] or sum(size for size,_ in science.values())!=expected['bytes']:
        raise ValueError('Data inventory mismatch')
    def one(k):
        path=files[k]
        before=path.stat()
        hashed=filehash(path)
        after=path.stat()
        if (before.st_mtime_ns,before.st_size)!=(after.st_mtime_ns,after.st_size):
            raise ValueError('File changed while hashing '+k)
        if k in science and science[k]!=[after.st_size,hashed]:raise ValueError('Science asset differs '+k)
        return k,after.st_size,hashed
    found={}
    total=0
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
        for k,length,digest in pool.map(one,files):
            found[k]=digest
            total+=length
            if len(found)%1000==0:print('Hashed',len(found),'of',len(files),total,'bytes',flush=True)
    if found['validation/science-data.json']!=expected['sha256']:raise ValueError('Science ledger changed')
    def encode(seq):
        for k in seq:yield (found[k]+'  '+k+'\n').encode('utf8')
    code=hashlib.sha256()
    for line in encode(runtime):code.update(line)
    if (code.hexdigest()!=release['runtime_sha256'] or
            release['id']!='isis-10.0.0-asp4-win64-'+code.hexdigest()):
        raise ValueError('Runtime changed since sealing')
    with (root/'SHA256SUMS').open('xb') as file:file.writelines(encode(sorted(found)))
    if {f.relative_to(root).as_posix():sha for f,sha in entries(root)}!=found:raise ValueError('Incomplete manifest')
    return len(found)+1,total+(root/'SHA256SUMS').stat().st_size,filehash(root/'SHA256SUMS')

def publish(kit,source,evidence,dest,jobs=3):
    if dest.is_symlink() or dest.exists():raise FileExistsError(dest)
    kit=kit.resolve(strict=True)
    source=source.resolve(strict=True)
    evidence=evidence.resolve(strict=True)
    dest=dest.resolve()
    if dest.name!='ISIS-Full-Test' or any(dest.is_relative_to(x)for x in (kit,source,evidence)):
        raise ValueError('Use a new independent directory called ISIS-Full-Test')
    if not (kit/'release.json').is_file():raise ValueError('Unsealed kit')
    dest.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(prefix='.isis-staging-',dir=dest.parent) as scratch:
        root=Path(scratch)/'candidate'
        root.mkdir()
        subprocess.run(['rsync','-a','--exclude=/results/','--exclude=/work/','--exclude=/sources/',
            '--exclude=/validation/evidence/','--exclude=/SHA256SUMS',str(kit)+'/',str(root)+'/'],check=True)
        print('Copied the sealed kit to local staging',flush=True)
        for folder in ('sources','work','results','validation/evidence'):(root/folder).mkdir()
        for name in ARCHIVES:
            file=root/'sources'/name
            shutil.copy2(source/name,file)
            source_check(file)
            print('Verified',name,flush=True)
        for name in EVIDENCE:shutil.copy2(evidence/name,root/'validation/evidence'/name)
        release=record(root)
        count,total,checksum=manifest(root,release,jobs)
        if dest.exists() or dest.is_symlink():raise FileExistsError(dest)
        root.rename(dest)
    print('Published',dest,count,'files',total,'bytes',flush=True)
    print('SHA256SUMS',checksum,flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('kit','source','evidence','dest'):p.add_argument(name,type=Path)
    p.add_argument('--jobs',type=int,default=3)
    args=p.parse_args()
    publish(args.kit,args.source,args.evidence,args.dest,args.jobs)
