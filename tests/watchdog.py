"""Keep the original wait result separate from the outcome of the projection."""
import re
GROUP='CPP-FunctionalTestsRingscam2map'
DEFAULT='TempTestingFiles.FunctionalTestRingscam2mapDefault'
LOG=GROUP+'.log'

def read(file,passed):
    if file.stat().st_size>8*2**20:raise ValueError('Oversize projection log')
    events=re.findall(r'^ISIS_RING_WAIT=(\d{1,12}),([01]),([01])$',
                      file.read_text(encoding='utf8'),re.M)
    if not events and not passed:return None
    if len(events)!=1:raise ValueError('Missing or repeated ringscam2map timer')
    elapsed,expired,finished=map(int,events[0])
    if passed and not finished:raise ValueError('Incomplete ringscam2map process')
    return dict(waited_ms=elapsed,original_ms=300000,max_ms=1200000,expired=bool(expired),
                finished=bool(finished))

def record(plan,row,file):
    if not plan.get('ring_watchdog') or row['id']!=GROUP:return
    timer=read(file,row['cpp'][DEFAULT]=='PASS')
    if timer:row.setdefault('details',{})['ring_wait']=timer

def validate(plan,row,folder):
    if not plan.get('ring_watchdog') or row['id']!=GROUP:return
    expected=read(folder/'logs'/LOG,row['cpp'][DEFAULT]=='PASS')
    if row.get('details',{}).get('ring_wait')!=expected:
        raise ValueError('Projection timer does not match the raw log')

def brief(row):
    wait=row.get('details',{}).get('ring_wait')
    if not wait:return ''
    timeout='原 300 秒等待已超时，继续等待同一进程' if wait['expired'] else '原 300 秒等待未超时'
    finished='进程已结束' if wait['finished'] else '未等到进程结束'
    return (f"土星环默认投影用例等待 {wait['waited_ms']/1000:.3f} 秒。{timeout}，{finished}。"
            f"最终断言结果为 {row['cpp'][DEFAULT]}。")
