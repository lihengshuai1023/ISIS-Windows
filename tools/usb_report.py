"""Read returned Windows reports using the retained local plan. Never execute USB code."""
import argparse,sys,re,json,hashlib,os
from pathlib import Path
from review import readrun,readplan
from package_identity import filehash
RUN=re.compile(r'\d{8}-\d{6}Z-[0-9a-f]{8}$')

def read_small(path,limit):
    if path.is_symlink() or not path.is_file() or path.stat().st_size>limit:
        raise ValueError('Missing, linked or oversized file '+path.name)
    return path.read_bytes()

def inspect(kit,device):
    root=kit.resolve(strict=True)
    disk=device.resolve(strict=True)
    if disk.name!='ISIS-Full-Test':disk=disk/'ISIS-Full-Test'
    if not disk.is_dir() or disk.is_symlink() or disk.samefile(root):
        raise ValueError('Need the original local release and a separate returned USB copy')
    release=json.loads(read_small(root/'release.json',128*1024))
    plan,checksum=readplan(root)
    if release['plan_sha256']!=checksum:raise ValueError('Local release and plan differ')
    warnings=[]
    for name in ('release.json','tests/plan.json','validation/copy-id.txt','SHA256SUMS'):
        p=disk/name
        if (not p.is_file() or p.is_symlink() or not p.resolve().is_relative_to(disk) or
            p.stat().st_size!=(root/name).stat().st_size or filehash(p)!=filehash(root/name)):
            warnings.append('交付文件不一致或缺失  '+name)
    if 'edge_sha256' in release:
        for name in ('control.json','edge_check.py','bin/isis.dll','bin/cam2map.exe'):
            src='validation/patch-edge/'+name
            p=disk/src
            if (not p.is_file() or p.is_symlink() or not p.resolve().is_relative_to(disk) or
                    p.stat().st_size!=(root/src).stat().st_size or filehash(p)!=filehash(root/src)):
                warnings.append('边界复核组件缺失或不符  '+src)
    from inventory import inventory
    reference=None
    casefile=root/'validation/evidence/wine-cases.json'
    if casefile.is_file():
        journal=json.loads(read_small(casefile,512*2**20))
        if journal['build']!=release['id'] or set(journal['cases'])!={c['id']for c in inventory(plan)}:
            raise ValueError('Local preflight evidence differs from the plan')
        reference=journal['cases']
    published=None
    supplement=root/'validation/evidence/public-products.json'
    if supplement.is_file():
        published=json.loads(read_small(supplement,64*2**20))
        if published['build']!=release['id'] or published['plan_sha256']!=checksum:
            raise ValueError('Local public comparison file belongs to another package')
    results=disk/'results'
    info=dict(build=release['id'],warnings=warnings,batches=[],latest='',launcher_errors=0)
    if not results.exists():
        warnings.append('未检测到 results 目录')
        return info
    if not results.is_dir() or results.is_symlink():raise ValueError('Unexpected results folder')
    pointer=results/'LATEST.txt'
    if pointer.is_file():
        try:
            latest=read_small(pointer,80).decode('ascii').strip()
            if not RUN.fullmatch(latest):raise ValueError('Invalid batch name')
            info['latest']=latest
        except ValueError:warnings.append('LATEST.txt 格式不正确')
    errorlog=results/'launcher-errors.log'
    if errorlog.is_file() and not errorlog.is_symlink():
        info['launcher_errors']=errorlog.stat().st_size
    for folder in sorted(results.iterdir()):
        if not RUN.fullmatch(folder.name):continue
        if folder.is_symlink() or not folder.is_dir():
            warnings.append('跳过异常目录  '+folder.name)
            continue
        try:
            meta=json.loads(read_small(folder/'run.json',4*1024**2))
            if (folder/'results.jsonl').is_symlink():raise ValueError('Unexpected link')
            if meta.get('release')!=release['id'] or meta.get('plan_sha256')!=checksum:
                warning='批次与本地版本不一致，或在启动校验中断'
                item=dict(id=folder.name,platform=meta.get('platform'),consistency=[warning],
                    reported=0,total=release['test_count'],counts={},finished=False,issues=[])
            else:
                item=readrun(folder,plan,checksum,release['id'],reference,published,kit=root)
                if release.get('edge_sha256') and item.get('focused29'):
                    try:
                        from edge_return import verify as verify_edges
                        item['edge']=verify_edges(root,folder)
                    except Exception as exc:
                        item['consistency'].append('MOC 边界对照不完整或实图不符 '+str(exc)[:160])
                if (plan.get('warp_review') and (item.get('focused29') or meta.get('full'))
                        and (root/'validation/evidence/round10/sky-trace.sha256').is_file()):
                    try:
                        from sky_return import verify as verify_sky
                        item['skymap']=verify_sky(root,folder)
                    except Exception as exc:
                        item['consistency'].append('skymap 原始坐标对照或实图不符 '+str(exc)[:160])
                if plan.get('classes'):
                    from module_report import checked
                    item['modules']=checked(root,plan,item)
            if not str(item.get('platform')).startswith('Windows '):
                item['consistency'].append('此批次未记录 Windows 实机运行')
            item['fatal_log']=(folder/'fatal.log').is_file()
            info['batches'].append(item)
        except (OSError,ValueError,KeyError,TypeError,AttributeError,IndexError) as exc:
            warnings.append('无法解析批次 '+folder.name+'  '+type(exc).__name__)
    if 'cassis_extra_sha256' in release:
        from cassis_pixel_return import read
        info['cassis']=[]
        for folder in sorted(results.glob('CaSSIS-*')):
            if folder.is_symlink() or not re.fullmatch(r'CaSSIS-\d{8}-\d{6}Z-[0-9a-f]{8}',folder.name):continue
            try:info['cassis'].append(read(root,folder))
            except (ValueError,TypeError,KeyError,OSError,AttributeError) as err:
                warnings.append('CaSSIS 对照不完整 '+folder.name+' '+str(err)[:125])
    names=[item['id']for item in info['batches']]
    if not names:warnings.append('尚无可读的 Windows 批次')
    elif info['latest'] not in names:warnings.append('未找到最新批次指向的记录')
    elif info['latest']!=names[-1]:warnings.append('发现晚于 LATEST.txt 的批次，请检查其启动日志或系统时间')
    return info

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('kit',type=Path,help='Retained local ISIS-Full-Test')
    p.add_argument('device',type=Path,help='Mounted USB root or its ISIS-Full-Test directory')
    p.add_argument('--json',action='store_true')
    args=p.parse_args()
    obj=inspect(args.kit,args.device)
    current=next((r for r in obj['batches'] if r['id']==obj['latest']),None)
    if args.json:print(json.dumps(obj,ensure_ascii=False,indent=1))
    else:
        for item in obj['batches']:
            print('*' if item==current else '-',item['id'],item['platform'],item['reported'],'/',
                  item['selected'] if item.get('focused29') else item['total'],item['counts'])
            if item.get('baseline'):print('   当前基准已重算，历史判定',item['historical_counts'])
            if item.get('review29'):print('   专项独立复核',item['review29'],'完整计划',item['total'])
            if item.get('edge'):print('   MOC 边界独立复核',item['edge'])
            if item.get('skymap'):print('   skymap 逐点复核',item['skymap'])
            for msg in item['consistency']:print('   需检查',msg)
            if item['fatal_log']:print('   此批次包含 fatal.log')
        if obj['launcher_errors']:print('启动日志非空，共',obj['launcher_errors'],'字节')
        for msg in obj['warnings']:print('需检查',msg)
        for pixels in obj.get('cassis',[]):
            print('CaSSIS 逐像元对照',pixels['id'],pixels['results'])
        if current and current.get('terrain'):
            print('第七轮地形与内存独立复核')
            for key,rec in current['terrain'].items():
                print('   ',key,rec['status'],rec['detail'])
        if current and current.get('pixels'):
            print('最新批次栅格',current['pixels'])
            if current.get('modules'):
                from module_report import brief as module_brief
                print(module_brief(current['modules']))
                for key,group in current['modules'].items():
                    attention=[k for k,v in group['attention'].items()if v!='NOT_RUN']
                    if attention:print('    ',key,'需查看',len(attention),'项',', '.join(attention[:5]))
            print('程序启动',current['launched'],'个，正向处理或服务检查通过',current['science_apps'],'个')
            print('未返回',len(current['missing']),'项，复用',len(current['reused_ids']),'项')
            from navigation_report import brief
            for line in brief(current['navigation']):print(line)
            if current.get('official_files'):
                total=current['official_files']
                print('上游公开参考档案',total['available'],'已核对',total['checked'],'未核对',total['not_run'],
                      '执行异常',total['failed'],'手工说明或占位',total['manual'])
                print('各核对方法的结果',total['counts'])
            if current.get('help_parameters'):
                from help_parameters import brief as parameter_brief
                print(parameter_brief(current['help_parameters']))
            if current.get('forms'):
                from form_checks import brief as form_brief
                print(form_brief(current['forms']))
            if current.get('numerics'):
                from numerical_report import brief as numeric_lines
                for line in numeric_lines(current['numerics']):print(line)
            if current.get('public_text'):
                text=current['public_text']
                print('附加公开产物',text['checked'],'/',text['available'],'全文件字节一致',text['byte_exact'],text['methods'])
            if current.get('file_outputs'):
                extra=current['file_outputs']
                print('逐文件核对',extra['counts'],'公开参考',extra['public_counts'])
            if current.get('public_comparison'):
                results=current['public_comparison']['summary']
                print('公开通用参考影像对照，另列诊断，不改变通过数量',results['methods'].get('PIXELS',{}))
                print('网格和标定检查',results['grids'])
                native=current['public_comparison']['isis']
                print('cubediff 与 USGS 公开影像比较，Linux / 返回批次',native['linux_to_actual'])
                print('与同版本 Wine 预检的 cubediff 结果不同或本次缺记录',len(native['difference_from_wine']),'幅')
            if current.get('dem_pairs'):
                print('同一份输出分别对照原版和修正版 Linux')
                for name,pair in current['dem_pairs'].items():print('   ',name,*pair)
                print('栅格逐字节符合哪套基准',current['raster_baselines']['match_counts'])
            cpp=current.get('cpp')
            if cpp:print('上游 C++',cpp['counts'],'未返回',len(cpp['pending']),'默认禁用',len(cpp['disabled']))
            delta=current.get('preflight_comparison')
            if delta:
                print('同版 Wine 预检对照，保留本次所有原始判定')
                for title,group in [('新增异常','new_attention'),('异常类型或计数变化','changed_attention'),
                        ('异常分类相同','repeated_attention'),('本次转为通过','now_pass')]:
                    values=delta[group]
                    print('   ',title,len(values),' '.join(values[:12]),'…' if len(values)>12 else '')
            from class_dates import brief as date_summary
            for line in date_summary(current.get('pds4_modification_date')):print(line)
            for v in current['issues']:print(v['status'],v['id'],v['reason'][:180])
    if not current or obj['warnings'] or current['consistency'] or current.get('fatal_log'):return 2
    return int(bool(current['issues']))
if __name__=='__main__':sys.exit(main())
