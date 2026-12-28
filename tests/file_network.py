"""Read native control networks with ISIS and compare against original .net
files using the application's default FIRST report (not just its exit code).
"""
from pathlib import Path
import re,tempfile

def command(tool,args,work,env,log):
    from driver import run_process,WIN
    exe=Path(env['ISISROOT'])/'bin'/(tool+('.exe' if WIN else ''))
    # The 9,702-point polar grid converts into 97,030 lines of PVL.
    # Budget the reader and the comparison independently on slower hosts.
    large=tool in ('cnetdiff','cnetbin2pvl') and any(
        (work/arg.partition('=')[2]).stat().st_size>=512*1024
        for arg in args if arg.startswith(('from=','from2=')))
    limit=1800 if WIN and large else 300
    result=run_process([str(exe),*args],work,env,limit)
    if log:
        with log.open('a',encoding='utf8',newline='\n')as f:
            f.write('\nSupplemental '+tool+' '+' '.join(args)+'\n'+
                    'Elapsed '+str(result['seconds'])+' s, limit '+str(limit)+' s, exit '+str(result['exit'])+'\n'+
                    result['text'][-1500:]+'\n')
    return result

def view(work,name,env,log):
    with tempfile.TemporaryDirectory(prefix='pvl-',dir=work,ignore_cleanup_errors=True)as d:
        path=Path(d)/'network.pvl'
        args=['from='+name,'to='+path.relative_to(work).as_posix()]
        job=command('cnetbin2pvl',args,work,env,log)
        if job['exit'] or not path.is_file():
            raise ValueError('Cannot read network '+name+' exit '+str(job['exit']))
        if path.stat().st_size>160*2**20:raise ValueError('Unexpected PVL size')
        return path.read_text(encoding='utf-8-sig')

def verdict(report):
    result=re.findall(r'(?mi)^[ \t]*Compare[ \t]*=[ \t]*"?(Identical|Different)"?[ \t]*$',report)
    if len(result)!=1:raise ValueError('Expected one cnetdiff verdict')
    answer=dict(status=result[0].upper())
    if answer['status']=='DIFFERENT':
        reason=re.search(r'(?is)\bReason\s*=\s*(.+?)\s+End_Group\b',report)
        if not reason:raise ValueError('Missing cnetdiff reason')
        answer['reason']=' '.join(reason[1].strip('"').split())[:300]
    return answer

def compare_public(work,name,env,log,source):
    with tempfile.TemporaryDirectory(prefix='net-',dir=work,ignore_cleanup_errors=True)as d:
        reference=Path(d)/'published.net'
        reference.write_bytes(source)
        report=Path(d)/'compare.pvl'
        args=['from='+reference.relative_to(work).as_posix(),'from2='+name,'report=first','to='+report.relative_to(work).as_posix()]
        job=command('cnetdiff',args,work,env,log)
        if job['exit'] or not report.is_file():raise ValueError('cnetdiff failed '+name+' exit '+str(job['exit']))
        return verdict(report.read_text(encoding='utf-8-sig'))
