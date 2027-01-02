"""Small human-readable report saved alongside the machine-readable journal."""
import ctypes,os,shutil

def heavy_jobs(work,workers,requested):
    # Keep large images serial on small hosts. Two simultaneous processing
    # pipelines are useful when both RAM and the temporary volume allow it.
    if requested:return min(workers,requested)
    if workers<3 or (os.cpu_count() or 1)<8 or shutil.disk_usage(work).free<18*2**30:return 1
    if os.name!='nt':return 1
    class Status(ctypes.Structure):
        _fields_=[('size',ctypes.c_uint32),('load',ctypes.c_uint32),
                  ('physical',ctypes.c_uint64),('free',ctypes.c_uint64),('other',ctypes.c_uint64*5)]
    value=Status()
    value.size=ctypes.sizeof(value)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(value)):return 1
    return 2 if value.physical>=23*2**30 and value.free>=10*2**30 else 1

def render(meta,records):
    counts=meta['counts']
    px=meta['pixels']
    total=meta['total']
    done=len(records)
    mode='实机 Windows' if meta['platform'].startswith('Windows ') else 'Wine 兼容性预检'
    policy='离线' if meta['offline'] else '包含联网检查'
    lines=[
        'ISIS 10.0.0 Windows x64 测试报告',
        f"{mode}  |  {meta['platform']}  |  {policy}",
        f"批次  {meta['id']}",
        f"版本  {meta['release']}",
        *([f"四叉树插值默认使用扩展精度。选中的 {len(meta['warp_double_controls'])} 项 W- 对照保留局部双精度，历史基准不变。"]
          if meta.get('warp_default')=='extended' else []),
        *([f"CaSSIS 默认模式附加复核（单列）  {meta['cassis_default']['status']}    详见本批次 CaSSIS 子目录和 cassis-default.log"]
          if 'cassis_default' in meta else []),
        f"本次完成 {done}/{meta.get('selected',total)} 项。完整计划 {total} 项，本次范围外 {total-meta.get('selected',total)} 项。",
        *(['当前基准结果，逐项依据见 baseline.tsv'] if 'baseline' in meta else []),
        f"通过 {counts.get('PASS',0)} 项，待复核 {counts.get('REVIEW',0)} 项，失败 {counts.get('FAIL',0)} 项，跳过 {counts.get('SKIP',0)} 项",
        f"总耗时 {meta['seconds']/60:.1f} 分钟，已核实并复用 {meta.get('reused',0)} 项同版本记录",
        '',
        *([f"历史基准原判    {meta['historical_counts']}。以下栅格统计、上游断言和原始日志保留历史判定。"] if 'baseline' in meta else []),
        f"栅格检查覆盖 {px['images']} 幅输出，共 {px['samples']:,} 个波段像元",
        f"像元字节完全相同 {px['exact']} 幅，容差内 {px['close']} 幅，超差 {px['different']} 幅，格式不同 {px['format']} 幅",
        f"可逐点比较的输出中共有 {px['outside']:,} 个超差像元",
        '',
        'PASS 表示该用例的检查通过。命令启动检查和交互窗口检查各有范围。',
        'REVIEW 包含 Linux 基准或独立类输出差异、上游 C++ 测试的断言失败和跳过。',
        'FAIL 包含执行失败、超时、服务异常和预期产物缺失等情况。',
        'SKIP 表示跳过。离线时跳过三项外网检查，本机选核服务仍会运行。',
        'W- 开头的项目单独验证局部双线性插值，不替代默认算法的结果。',
        '请保留 results 文件夹，安全移除 U 盘后再切换系统。',
    ]
    if 'baseline' in meta:
        changes=meta['baseline']['revised']
        open_items=[k for k,v in changes.items() if v['status']!='PASS']
        lines[7:7]=['默认开启 MOC 相机前向投影边缘修正。高精度插值与上游俯仰默认模式不变。',
                    f'本次选中 {len(changes)} 项更新基准，其中 {len(open_items)} 项需检查。原始判定见 results.jsonl 和 results.csv。']
        lines[9:9]=[f"    {k}    {changes[k]['status']}    {changes[k]['note']}" for k in changes
                    if k in open_items or k.startswith(('T-mocproc-','T-cam2map-'))]
    if meta.get('review29'):
        review=meta['review29']
        lines+=['',f"专项独立复核，MATCH {review.get('MATCH',0)} 项，CHECK {review.get('CHECK',0)} 项。详见 review-29.tsv。",
                '原始结果与独立复核分别计数。旧基准差异仍显示 REVIEW。双模式影像见 warp 目录。']
    if meta.get('diagnosis'):
        extra=meta['diagnosis']
        result=extra['counts']
        if any(r.get('pitch_mode')=='legacy' for r in records):
            lines+=['','HiRISE 原始用例不设置俯仰模式，验证上游默认行为。']
            if 'R-hijitter-default' in extra['rows']:
                lines.append('R-hijitter-default 仅在第二次计算时设置 ISIS_HIJITTER_PITCH=rate。请同时查看独立核验。')
        lines+=['','本轮专项独立核验，详见 diagnosis.tsv',
                f"已记录 {len(extra['rows'])} 项，MATCH {result.get('MATCH',0)} 项，CHECK {result.get('CHECK',0)} 项。",
                'MATCH 表示符合所列独立对照，CHECK 表示有新差异或证据不全。',
                '原始判定单列。公开旧版 RED4 的差异与绝对测绘精度仍需单独核实。']
        lines+=[f"    {k}    {r['primary']} / {r['control']}    {r['source']}    {r['note']}"
                for k,r in extra['rows'].items()]
    if meta.get('precision_notes'):
        lines+=['','专项复核详见 precision.tsv，独立对照不改变原始判定。']
        lines += ['    '+k+'    '+v for k,v in meta['precision_notes'].items()]
    if meta.get('navigation'):
        from navigation_report import brief
        lines+=['','spiceinit 与地形服务，逐步结果见 spiceinit.tsv。',*brief(meta['navigation'])]
    if meta.get('official_files'):
        ledger=meta['official_files']
        diag=ledger['counts']['messages']
        lines+=['','公开参考文件总表见 official-files.tsv。相同文件在这里仅计一次。',
                f"共 {ledger['available']:,} 份，已比对 {ledger['checked']:,} 份，未执行 {ledger['not_run']} 份，异常 {ledger['failed']} 份，手工操作或占位说明 {ledger['manual']} 份。",
                f"本次与 Linux 各自对照公开文件，状态类别不同的有 {len(ledger['changed'])} 份。类别相同仍可能有数值差异。",
                f"按出现顺序比较错误及警告行，消息一致 {diag.get('MESSAGES',0)} 份，内容不同 {diag.get('BODY',0)} 份，条数或类别不同 {diag.get('COUNT',0)+diag.get('CLASSES',0)} 份。",
                '文件对照与用例结果分别记录。命令参数、数据版本、核文件和原测试的后处理可能不同。']
    if meta.get('public_images'):
        info=meta['public_images']
        measured=info['counts']
        cube=info['cubediff']
        lines+=['','USGS 公开通用参考影像，独立复核',
                f"共 {info['available']} 幅，已核对 {info['images']} 幅，未返回或未选择 {info['available']-info['images']} 幅。",
                f"像元字节一致 {measured.get('EXACT',0)} 幅，容差内 {measured.get('CLOSE',0)} 幅，超差 {measured.get('DIFFERENT',0)} 幅，尺寸或类型不同 {measured.get('FORMAT',0)} 幅。",
                f"同尺寸和类型的 {info['samples']:,} 个像元中，{info['over']:,} 个超差。有 {info['metadata_differences']} 幅的尺寸、仿射变换或标定不同。",
                f"按用例规定的 DN 绝对容差另行调用 ISIS cubediff，符合 {cube.get('IDENTICAL',0)} 幅，有差异 {cube.get('DIFFERENT',0)} 幅，尺寸不匹配 {cube.get('GRID_MISMATCH',0)} 幅，执行异常或无产物 {cube.get('ERROR',0)+cube.get('NO_RESULT',0)} 幅。",
                '公开样例的核文件、处理参数和生成版本可能不同。上述数值差异单独列示。若 cubediff 运行异常则标记执行失败。',
                '逐幅对照见本批次的 published.tsv。']
    if meta.get('file_outputs'):
        data=meta['file_outputs']
        lines+=['','文件内容核对，逐份结果见 outputs.tsv。']
        for key,label in [('BINARY','原始数据和独立 IMG 文件'),('CNET','控制网解析结果'),('TEXT','文本、列表和标签')]:
            values=data['counts'][key]
            lines.append(f"{label}与 Linux 对照，一致 {values.get('IDENTICAL',0)}，容差内 {values.get('CLOSE',0)}，差异 {values.get('DIFFERENT',0)}，未核对 {values.get('NOT_RUN',0)}。")
        measured=data['measured']
        pub=data['public_counts']
        lines += [f"读取控制点 {measured['points']:,} 个、量测 {measured['measures']:,} 条。同一控制点可能出现在不同产物中。",
                  f"另按公开参考复核 {data['public']} 份。一致 {pub.get('IDENTICAL',0)}，差异 {pub.get('DIFFERENT',0)}，未核对 {pub.get('NOT_RUN',0)}。",
                  '控制网的公开核对使用 cnetdiff，其他文件用原始字节的 SHA-256。公开结果单列。']
    for row in records:
        if row['id']=='CHECK-bindings' and row.get('status')=='PASS' and 'native' in row.get('details',{}):
            n=row['details']['native']['samples']
            lines+=['',f"Python 接口读回阿波罗 15 号标签。CUB 转 GeoTIFF 再转回后，{n:,} 个像元全部相同。",
                    "另检查中文参数、异常信息、投影比例与错误分辨率处理。"]
        if row['id']=='CHECK-download' and row.get('status')=='PASS' and 'filters' in row.get('details',{}):
            copies=row['details']['filters']['copies']
            lines+=['',f"下载脚本通过 {len(copies)} 组本地文件筛选，另核对列表、大小、同步预览及空筛选拒绝。外部选核结果单列。"]
            if 'api' in row['details']['filters']:
                lines.append('下载接口通过默认配置、中文文件名、内存配置及目录不存在时报错和清理临时文件的检查。')
        if row['id']=='S-CTX-P01-chain' and 'ctx_radiometry'in row:
            ct=row['ctx_radiometry']['values']
            err=ct['errors']
            lines+=['','火星 CTX 原始影像与标定复算',
                   f"    {ct['product']}   每行 {ct['shape'][0]:,} 个成像像元，合计 {ct['dark']:,} 个暗像元。",
                   f"    每阶段核对 {ct['pixels']:,} 个像元。导入有 {err['raw']:,} 个差异，默认平场 {err['iof']:,}，P01 平场 {err['p01']:,}，奇偶列校正 {err['balanced']:,}。",
                   f"    投影大小 {ct['mapped'][0]:,} × {ct['mapped'][1]:,}，每像元 {ct['metres_per_pixel']} 米，有效像元 {ct['projected_valid']:,}。",
                   f"    整个流程的判定为 {row['status']}。投影、相机和栅格对照另列。"]
    from image_exercises import brief as image_lines
    images=image_lines(records)
    if images:lines+=['','JPEG 与匀色补充检查，单独记录上游停用状态。',*images]
    checks=next((r for r in records if r['id']=='CHECK-filesystem' and r.get('status')=='PASS'),{})
    extra=checks.get('details',{}).get('optional_io')
    if extra:
        values=extra['measurements']
        stats=values['jitterfit']['statistics']
        lines+=['','可选文件与波段检查',
            f"jitterfit 配准共 {stats['Total']} 次，成功 {stats['Successful']} 次。核对了配准表、统计文件、拟合系数、影像标签和残差。",
            f"lronacpho 直接读取三层和从四层中指定顺序读取时，各有 {values['lronacpho']['samples']:,} 个像元与标定公式一致。",
            f"另核对了 {len(values['rejected'])} 种无效输入的退出码和错误提示。"]
    archive=next((r for r in records if r['id']=='S-export-cassis'),{})
    if archive.get('file_outputs',{}).get('cassis.xml',{}).get('companion',{}).get('status')=='LEGACY_REFERENCE':
        lines.append('原版 CaSSIS 模板指向 .img 文件并固定列数和行数。它与导出的 .cub 不符，保留 REVIEW。')
    example=next((r for r in records if r['id']=='CHECK-export-guard' and r['status']=='PASS'),{})
    if example.get('details',{}).get('cassis_bsq'):
        pixels=sum(v['pixels'] for v in example['details']['cassis_bsq'].values())
        lines.append(f'附加的 TGOCaSSIS_BSQ.tpl 已从 XML 和 CUB 分别回读 {pixels:,} 个像元，整幅样例和裁剪样例均一致。')
        if example['details'].get('cassis_auto')==example['details']['cassis_bsq']:
            lines.append('未指定模板时，自动导出的标签和像元也与 Linux 上显式选择 BSQ 模板的结果一致。')
        if example['details'].get('cassis_named')==example['details']['cassis_bsq'] and example['details'].get('custom_template'):
            lines.append('指定随包 TGOCaSSIS.tpl 的整幅和裁剪样例也通过双读回检查。同名自定义模板按用户内容输出。')
    if meta.get('public_text'):
        data=meta['public_text']
        cmp=data['methods']['textdiff']
        snapshot=data.get('snapshot',{})
        lines+=['','附加的公开标签、表格及文件对照，见 ancillary.tsv。',
                f"共 {data['available']} 份，实际核对 {data['checked']} 份，原始字节相同 {data['byte_exact']} 份。",
                f"上游 textdiff 数值和结构检查符合 {cmp.get('WITHIN',0)} 份，超差 {cmp.get('DIFFERENT',0)} 份，行数或字段数差异 {cmp.get('WORDS',0)+cmp.get('LINES',0)} 份，数值类型冲突 {cmp.get('VALUE_TYPE',0)} 份。",
                f"其中文本统一换行后逐字节相同 {data['same_text']} 份。textdiff 会略过部分非数字字段。",
                f"包含源码快照单独提供的 {sum(snapshot.values())} 份文件，数值和结构检查符合 {snapshot.get('WITHIN',0)} 份，未核对 {snapshot.get('NOT_RUN',0)} 份。",
                '源码快照与通用档案各自保存 HiRISE 默认流程的姿态表和统计文件，内容不同，分别对照。',
                '公开文件的对照可能与其他清单重叠。上述诊断不单独计入测试总数。']
    if meta.get('help_parameters'):
        from help_parameters import brief as parameter_brief
        lines+=['',parameter_brief(meta['help_parameters'])]
    if meta.get('forms'):
        from form_checks import brief as form_brief
        lines+=['',form_brief(meta['forms'])]
    if meta.get('retest'):
        from retest_report import brief as retest_lines
        lines+=['',*retest_lines(meta['retest'])]
    if meta.get('numerics'):
        from numerical_report import brief as numerical_lines
        lines+=['',*numerical_lines(meta['numerics'])]
    if meta.get('command_report'):
        info=meta['command_report']
        lines+=['','按命令查看结果，请打开本批次的 commands.tsv。']
        for section,label in [('apps','应用'),('scripts','脚本')]:
            if section not in info:continue
            group=info[section]
            lines.append(f"{group['total']} 个{label}中，{group['launch'].get('PASS',0)} 个通过启动检查，{group['exercised']} 个还通过至少一项相关检查，{group['complete']} 个通过启动和全部相关检查。")
        lines+=['相关检查包括处理流程、窗口或服务。一次流程可涉及多个应用，故障原因须结合日志判断。',
                '预期拒绝检查另列。NOT_RUN 表示未运行，包括本次没有选择的项目。']
    standalone=[r for r in records if r.get('kind')=='object-test']
    if standalone:
        def matches(which):
            return sum(r.get('details',{}).get(which,{}).get('status')=='MATCH' and r.get('exit')==0
                       and (which!='cross' or r['details'].get('linux_exit')==0) for r in standalone)
        lines+=['','独立类测试，每个 OBJ- 项均在各自的临时目录运行。',
            f"共记录 {len(standalone)} 项，通过 {sum(r['status']=='PASS' for r in standalone)} 项。",
            f"对照上游数值和字段数符合 {matches('upstream')} 项，对照 Linux 输出含文本符合 {matches('cross')} 项。",
            '数值容差和排除项见 validation/class-index.json。两种比较结果分别保存在 results.jsonl。']
    if meta.get('cpp'):
        cpp=meta['cpp']
        c=cpp['counts']
        lines+=['','上游 C++ 测试按源文件分组，Jigsaw 和 Isisminer 逐例隔离。每组计入上方总数一次。',
                f"有效用例 {cpp['active']:,} 项，返回 {cpp['reported']:,} 项，缺少结果 {len(cpp['pending']):,} 项",
                f"通过 {c.get('PASS',0):,} 项，断言失败 {c.get('FAIL',0):,} 项，跳过 {c.get('SKIP',0):,} 项",
                f"上游默认禁用 {len(cpp['disabled'])} 项，不计入有效用例",
                '逐项记录见 results.jsonl 和 summary.json。以下仅列出与 Linux 状态不同的已返回用例。']
        for name,(linux,actual) in sorted(cpp['differences'].items()):
            lines.append(f"    {name}    Linux {linux}    本次 {actual}")
        if not cpp['differences']:lines.append('    无')
        followups=[r for r in records if 'control_cpp' in r]
        if followups:
            import collections
            states=collections.Counter(status for r in followups for status in r['control_cpp'].get('cpp',{}).values())
            raw=sum(len(items) for r in followups for items in r.get('assertions',{}).values())
            lines+=['','本次附加 C++ 对照，单列统计',
                    f'记录上游失败断言 {raw} 条，附加测试返回 {sum(states.values())} 项，'
                    f'通过 {states["PASS"]} 项，失败 {states["FAIL"]} 项，跳过 {states["SKIP"]} 项。',
                    '完整性核对见 diagnosis.tsv。附加结果不计入上游通过数。']
    import watchdog
    for item in records:
        if item.get('id')==watchdog.GROUP and watchdog.brief(item):
            lines+=['',watchdog.brief(item)]
        wkb=item.get('details',{}).get('wkb') if isinstance(item.get('details'),dict) else None
        if wkb:
            lines+=['','Isisminer 立体像对多边形复核',
                    f"上游字符串断言发现 {wkb['assertions']} 处差异，其中 {wkb['cyclic_only']} 个闭合环仅起点不同，其他差异 {wkb['others']} 处。",
                    f"按原方向循环对齐后，{wkb['identical_ordered_vertices']:,} 个顶点的坐标字节完全一致。仍保留原始断言结果。"]
    pairs=sorted((r for r in records if 'dem_pair' in r),key=lambda r:r['id'])
    if pairs:
        lines+=['','同一批输出的两组 Linux 对照',
                '每项只运行一次。第二组仅修正 DEM 接口参数宽度，THEMIS 流程还修正了空边界的舍入。',
                '上面的栅格统计只计第一组。任意一组超差都会保留 REVIEW 标记。',
                '项目    第一组    修正后    超差像元数量（第一组 / 修正后）']
        for row in pairs:
            pair=row['dem_pair']
            def over(r):
                if any(v['status']=='FORMAT' for v in r['pixels'].values()):return '格式不同'
                return f"{sum(v.get('over',0) for v in r['pixels'].values()):,}"
            lines.append(f"{row['id']}    {row['original_status']}    {pair['status']}    {over(row)} / {over(pair)}")
    attention=[s for s in records if s['status']!='PASS']
    if attention:lines+=['','历史基准差异与执行异常，当前状态见 baseline.tsv' if 'baseline' in meta else '需要查看的项目']
    for row in sorted(attention,key=lambda r:r['id']):
        lines.append(f"{row['status']}   {row['id']}   {row.get('reason','')[:240]}")
        if row.get('isolated'):
            from crash_diagnostics import brief as isolated
            lines.extend(isolated(row))
        if row.get('kind')=='object-test':
            d=row.get('details',{})
            if row['id']=='OBJ-ProcessExportPds4':
                from class_dates import brief as date_lines
                lines.extend('    '+line for line in date_lines(d.get('date_only')))
            if d.get('extra_driver')=='mysql':
                lines.append('    仅有 MySQL 驱动可用性一项不同。Windows 检测到此驱动，Linux 未检测到。没有连接外部数据库。')
            if d.get('wkt'):
                wkt=d['wkt']
                lines.append(f"    核对 {wkt['rings']} 个闭合环、{wkt['vertices']} 个顶点。仅 {wkt['rotated']} 个环的起点不同，打印坐标、绕向和其余非空行一致。")
            if 'grid' in d and 'linux_grid' in d:
                primary,observed=d['linux_grid'],d['grid']
                lines.append(f"    用相同输入运行 automos。Linux 输出 {primary['size'][0]} × {primary['size'][1]}，本次输出 {observed['size'][0]} × {observed['size'][1]}。")
                if d.get('same_common_grid'):
                    lines.append(f"    公共区域 {primary['common']:,} 个像元的原始字节及六个仿射变换参数完全相同。两端额外边缘均只有空值，Linux {primary['border_nulls']:,} 个，本次 {observed['border_nulls']:,} 个。")
                else:lines.append('    公共区域或边缘检查发现差异，详见本项的 grid 字段。')
            if d.get('same_meridian'):
                lines.append('    核对了完整文本，唯一差异为反投影经度的 ±180° 表示。二者位于同一条经线。保留原始符号差异。')
            for mode,label in [('cross','Linux'),('upstream','上游')]:
                check=d.get(mode,{})
                if check.get('status')=='MATCH':
                    lines.append(f"    {label}对照符合。")
                elif check.get('first'):
                    first=check['first']
                    lines.append(f"    {label}对照首次差异在第 {first['line']} 行，预期 {first['expected']}，实际 {first['observed']}。" if first['line'] else
                                 f"    {label}对照行数差异，预期 {check['expected_lines']}，实际 {check['lines']}。")
        for key,v in row.get('cpp',{}).items():
            if v!='PASS':lines.append(f"    {v}    {key}")
        for prefix,group in [('',row),('修正后  ',row.get('dem_pair',{}))]:
            for name,value in group.get('pixels',{}).items():
                if value['status']=='FORMAT':
                    lines.append(f"    {prefix}{name}   影像尺寸或像元类型不同")
                    grid=value.get('common_grid')
                    if grid:
                        lines.append(f"      仿射变换和标定相同。公共区域 {value['samples']:,} 个像元，原始字节不同 {grid['raw_differences']:,} 个。Linux 下边缘多 {grid['trailing_pixels']:,} 个像元，其中空值 {grid['trailing_nulls']:,} 个。")
                if value['status']=='DIFFERENT':
                    physical=f"   最大 DN 差 {value['max_dn_error']:.9g}" if 'max_dn_error' in value else ''
                    lines.append(f"    {prefix}{name}   超差 {value['over']:,}/{value['samples']:,}   特殊像元差异 {value['special']:,}"+physical)
    return '\r\n'.join(lines)+'\r\n'

def write(root,meta,records):
    report=render(meta,records).encode('utf-8-sig')
    (root/'report-zh.txt').write_bytes(report)
    # Do not replace a newer report if two terminals were launched.
    if (root.parent/'LATEST.txt').read_text().strip()==meta['id']:
        destination=root.parent/'REPORT.txt'
        tmp=root.parent/('REPORT-'+meta['id']+'.writing')
        try:
            tmp.write_bytes(report)
            os.replace(tmp,destination)
        except OSError:
            print('Close the previous REPORT.txt to update the shortcut. The run report is in',root,flush=True)
