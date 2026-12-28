"""Make a short Chinese guide to the first hardware batch and the new Wine run."""
from collections import Counter
from field_checks import CTX, RING, THEMIS
from retest_report import CRASH, JITTER, TARGETS


def explanation(key, row):
    """Describe the control, keeping the actual result in its own column."""
    detail = row.get('details') or {}
    if key in CTX or key in ('WEB-Terrain', 'WEB-loopback'):
        field = row.get('field_check')
        text = '短时采样的太阳位置优先使用经检查的缓存速度，另用 SPK 复算太阳黄经。'
        if field and 'error_deg' in field:
            text += f"绝对差 {field['error_deg']:.5g}°。"
        return text
    if key in JITTER or 'thmproc-vis' in key or key == 'S-network-noproj':
        text = ('复核匹配位置、1,701 个姿态与输出像元。' if key in JITTER
                else '对照两种地形求交计算的整幅影像。')
        def outside(item):
            data = item.get('pixels') or {}
            if not data or any(v['status'] == 'FORMAT' for v in data.values()):
                return '无可比数值'
            return f"{sum(v.get('over', 0) for v in data.values()):,}"
        return text + f"相对原始和修正 Linux 基准的超差像元分别为 {outside(row)} 和 {outside(row.get('dem_pair', {}))}。"
    if key.startswith('T-thmbasemap1-'):
        return '逐像元核对底图，另与 Linux 两遍计算的局部半径标准差对照。见 numerics.tsv。'
    if key == RING:
        field = row.get('field_check')
        text = '追加表逐行检查文件名、UTC 和数值，另保留原始文本摘要检查。'
        if field:
            text += f"检查 {field['numeric']} 个数值，超差 {field['rejected']} 个。"
        return text
    if key == 'OBJ-ImageOverlapSet' and detail.get('wkt'):
        v = detail['wkt']
        return f"保留方向，仅轮换环的起点后核对。{v['rings']} 个环中 {v['rotated']} 个起点不同，共 {v['vertices']} 个顶点。"
    if key == 'CPP-FunctionalTestsIsisminer_c935ce0f6686' and detail.get('wkb'):
        v = detail['wkb']
        return (f"比较原始多边形二进制。仅起点不同 {v['cyclic_only']} 项，"
                f"循环对齐后相同的顶点 {v['identical_ordered_vertices']:,} 个，其他差异 {v['others']} 项。")
    return {
        'CPP-BlobTests': '修正 GDAL 元数据列表结尾和资源释放方式，验证 TIFF 掩膜及元数据回读。',
        'CPP-GTiffTests': '修正数据集关闭、掩膜及跨波段读写，增加多波段写入、重开、边缘空值检查。',
        'OBJ-IsisAml': '参数清空后先检查排斥条件的值是否存在，防止访问空列表。逐行比较输出。',
        'CPP-ClipperPushBroomCameraTests': 'NAC 和 WAC 经纬度断言在 Linux 上也有差异。保留上游精度要求并检查反算误差。',
        'CPP-FunctionalTestsCamstats': '对 10,000 个半径值复算样本标准差。稳定算法与上游断言分别记录。',
        'CPP-FunctionalTestsHist': '正确识别 Windows 路径中的盘符冒号，继续比较完整文件名。',
        'CPP-FunctionalTestsIsisminer_c935ce0f6686': '分别核对原始多边形二进制、环方向和起点。',
        'CPP-FunctionalTestsShadow': '保留 DEM 光线求交次数断言，另对照 Linux 关闭边界缓存时的统计。',
        'OBJ-DatabaseFactory': '首轮实机多列出 MySQL 驱动。这里检查驱动清单，不能证明已连接数据库。',
        'OBJ-DawnVirCamera': '分别核对上游文本和 Linux 计算结果，并检查行列反算误差。',
        'OBJ-ImageOverlapSet': '分别核对原始多边形文本、环方向和起点。',
        'OBJ-ProcessExportPds4': '检查 PDS4 XML 中的修改日期，另验证替换动态日期后整份文件的摘要。',
        'OBJ-ProcessMapMosaic': '独立比较共有区域像元和额外边界行的空值。主测试仍严格比较行数。',
        'S-export-cassis': '保留上游模板的标签检查。另用真实影像和裁剪样例检查单波段 BSQ 模板的自动选择和手动回读。',
        THEMIS: '改进近方向的地面方位角计算，并独立投影到当地东西、南北方向复算。',
        'T-tgocassismos-default': '同时检查 CaSSIS 拼接影像与跟踪表，共有像元与额外空行另列。',
    }[key]


def guide(release, info, rows):
    statuses = Counter(rows[k]['status'] for k in TARGETS)
    if (len(set(TARGETS)) != 32 or statuses != info['retest']['counts']
            or info['release'] != release['id'] or not info['platform'].startswith('Wine ')):
        raise ValueError('Inconsistent preflight retest summary')
    def counts(values):
        return '    '.join(f'{k} {values.get(k, 0)}' for k in ('PASS', 'REVIEW', 'FAIL', 'SKIP', 'NOT_RUN', 'TIMEOUT'))
    lines = [
        'ISIS 原生 Windows x64 复测版',
        '',
        '1. 保持 U 盘连接，接通电源和网络。请从盘根目录打开 ISIS-Full-Test。',
        '2. 双击 Run-All.cmd。请勿手动关闭测试窗口。若测试中断，用 Resume-Test.cmd 继续。',
        f"3. 等待 FINISHED 和 {release['test_count']} / {release['test_count']}，再按提示关闭窗口。",
        r'4. 报告保存在 results\REPORT.txt。请保留整个 results 文件夹，安全弹出后将 U 盘带回 Linux。',
        '',
        'Previous-Results 开头的目录保留上次实机结果和被替换的文件，不能从那里启动。',
        r'如需离线测试，Run-Offline.cmd 会跳过三项外网服务。详细说明见 README.txt。',
        '',
        '开发预检与 Windows 实机测试分开计算',
        f"本包有 {release['commands']} 个应用、{release['workflows']:,} 个工作流和 {release['images']:,} 份主栅格基准。",
        f"预检平台 {info['platform']}    批次 {info['id']}",
        '全部预检    ' + counts(info['counts']),
        '首轮 32 项问题的本次预检    ' + counts(statuses),
        '下表中的预检结论只对应本版 Wine 运行。Windows 实测后请查看新批次中的 retest.tsv。',
        r'原始标准与独立复核分别保留。详细数据见 validation\evidence\PREFLIGHT.txt。',
        '',
    ]
    for n, key in enumerate(TARGETS, 1):
        prior = 'FAIL' if key in CRASH else 'REVIEW'
        lines += [f"{n:02d}  {key}    首轮 Windows {prior}    新版 Wine {rows[key]['status']}",
                  '    ' + explanation(key, rows[key])]
    lines.extend(['', '构建标识 ' + release['id'], ''])
    return '\r\n'.join(lines).encode('utf-8-sig')
