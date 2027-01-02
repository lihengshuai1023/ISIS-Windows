"""Tie the upstream C++ failures to the actual, default-mode framelets.

The original assertions and the separate C++ controls remain mandatory. Only
the observed sum and its delta can vary with the interpolation algorithm.
"""
import json
from default_warp import verify as verify_images
from science_review import near,require


def histogram(path):
    import numpy as np
    import pixels
    valid=0
    total=0.0
    for band,_,block in pixels.stream(path):
        require(band==1 and block.dtype==np.dtype('<f4'),'CaSSIS 影像类型变化')
        # The four frozen inputs produce positive DNs and ISIS Null only.
        mask=block.view('<u4')!=0xff7ffffb
        values=block[mask]
        require(np.all(np.isfinite(values)&(values>0)),'非预期的 CaSSIS 像元')
        valid+=values.size
        total+=float(values.sum(dtype=np.float64))
    return valid,total


def assertions(row,log):
    """Check source lines, formulas, original thresholds and raw GoogleTest text."""
    test='TgoCassisModuleKernels.TgoCassisSingleFrameletProjection'
    raw=row['assertions'][test]
    require(len(raw)==4,'CaSSIS 上游断言数变化')
    require(log.is_file() and not log.is_symlink() and log.stat().st_size<8*2**20,
            '原始 CaSSIS 日志缺失或无效')
    text=log.read_text(encoding='utf8')
    messages=''.join(msg.replace('\n',': Failure\n',1)+'\n' for msg in raw)
    require(text.count(': Failure\n')==4 and
            messages+'[  FAILED  ] '+test+' (' in text,'CaSSIS 原始日志与断言不符')
    result={}
    # Same source lines, expected sums, exact counts and tolerances as upstream.
    for i,(channel,line,old,tol,count) in enumerate((
            ('pan',812,'70857.283581845462','0.0022',860427),
            ('red',994,'78810.589655414224','0.00054',797574))):
        source=r'build\gtest\windows\TgoCassisModuleTests.cpp:'
        header,_,body=raw[2*i].partition('\n')
        require(header==source+str(line),'CaSSIS 上游源码位置变化')
        measured,expected=near(body,'hist->Sum()',old,tol)
        require(expected==float(old) and raw[2*i+1]==source+str(line+1)+
                '\nExpected equality of these values:\n  hist->ValidPixels()\n'
                f'    Which is: {count+1}\n  {count}\n','CaSSIS 计数或旧基准变化')
        result['extended-'+channel]=(count+1,measured)
    return result


def assess(root,row,logs):
    from raster_recheck import measure
    measured=assertions(row,logs/(row['id']+'.log'))
    dest=logs.parent
    run=json.loads((dest/'run.json').read_bytes())
    require(run['id']==dest.name and run['warp_default']=='extended','CaSSIS 批次或默认模式不符')
    result=verify_images(root,dest,run['release'],deep=True)
    require(result==run['cassis_default'] and result['status']=='MATCH',
            '四波段对照缺失、有超差或特殊值变化')
    folder=dest/result['folder']
    base=root/'validation/cassis-pixels'
    refs=json.loads((base/'case.json').read_bytes())['tests']
    rows=json.loads((folder/'summary.json').read_bytes())['rows']
    for channel,item in rows.items():
        image=folder/(channel+'.cub')
        if item['status']!='EXACT':
            delta=measure(image,base/'pixels',refs[channel]['pixels'])
            require(not delta.get('uncomparable') and delta['max_ulp']==1,
                    'CaSSIS 超过一个单精度间距 '+channel)
        if channel in measured:
            require(histogram(image)==measured[channel],
                    'CaSSIS 实图有效像元数或求和与原始 C++ 断言不符 '+channel)
    return (f"独立 C++ 对照通过，PAN、RED 实图复现原始 4 条失败断言，"
            f"四波段共 {result['samples']} 个像元，差异 {result['different']}，超差和特殊值变化均为 0")
