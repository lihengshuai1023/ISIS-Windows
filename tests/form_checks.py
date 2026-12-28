"""Exercise ISIS parameter forms with the packaged Qt offscreen plugin.
The separate data/window tests still use the normal Windows desktop backend.
"""
import collections,csv,io,json,math,re
from inventory import GUI

def targets(plan):
    # isisui displays another command's form. The completion generator and
    # the two independent decompressors do not implement the ISIS -gui flag.
    return {a:('stats' if a=='isisui' else a) for a in sorted(plan['apps'])
            if a not in GUI|{'isiscomplete','vdcomp','mocuncompress'}}

def arguments(app):
    return ['stats','-gui'] if app=='isisui' else ['-gui']

def matched(title,rec):
    if rec['platform']!='offscreen' or rec['exit']!=0 or rec['errors'] or len(rec['windows'])!=1:return False
    win=rec['windows'][0]
    return (win.get('type')=='Isis::Gui' and win.get('title')==title and win.get('modal')is False
            and 'message'not in win and win.get('width',0)>120 and win.get('height',0)>80)

def run(plan,r,exe,folder,env,log):
    from driver import run_process
    app=r['app']
    if app not in plan.get('forms',{}):return
    r['help_status']=r['status']
    if r['status']!='PASS':return
    trial=dict(env,QT_QPA_PLATFORM='offscreen',ISIS_WIN_GUI_TEST='1')
    args=arguments(app)
    form=run_process([exe]+args,folder,trial,90)
    body=form.pop('text')
    with log.open('a',encoding='utf8')as output:
        output.write('\n--- '+app+' '+' '.join(args)+' (offscreen) ---\n'+body[-40000:])
    markers=re.findall(r'^ISIS_VISIBLE_WINDOWS=(.*)$',body,re.M)
    try:windows=json.loads(markers[0]) if len(markers)==1 else []
    except ValueError:windows=[]
    if not isinstance(windows,list) or not all(isinstance(w,dict)for w in windows):windows=[]
    form.update(platform='offscreen',args=args,windows=windows,
                errors=bool(re.search(r'\*\*[^\n*]*ERROR\*\*|Traceback \(most recent call last\)',body)))
    form['status']='PASS' if matched(plan['forms'][app],form) else 'FAIL'
    r.update(form=form,checks=r['checks']+1,seconds=round(r['seconds']+form['seconds'],3))
    if form['status']!='PASS':
        r.update(status='FAIL',reason='Parameter form check failed for '+app,detail=body[-1200:])
    else:validate(plan,r)

def validate(plan,record):
    target=plan.get('forms',{}).get(record['app'])
    if not target:return
    app=record['app']
    from help_parameters import validate as check_parameters
    check_parameters(plan,record)
    data=record['form']
    if (record['status']!='PASS' or record['help_status']!='PASS' or record['exit']!=0
        or record['id']!='CLI-'+app or record['kind']!='interface' or data['args']!=arguments(app)
        or data['status']!='PASS' or not math.isfinite(data['seconds']) or not 0<=data['seconds']<=record['seconds']
        or not matched(target,data)):raise ValueError('Invalid parameter form record '+app)

def table(plan,records):
    controls=plan['forms']
    if controls!=targets(plan):raise ValueError('Changed GUI inventory')
    known={r['id']:r for r in records}
    counts=collections.Counter()
    output=io.StringIO(newline='')
    writer=csv.writer(output,delimiter='\t',lineterminator='\r\n')
    writer.writerow(['入口','调用参数','预期标题','帮助检查','参数窗检查','Qt 平台','退出码','窗口数','类名','实际标题','宽度','高度','秒'])
    for app,title in sorted(controls.items()):
        record=known.get('CLI-'+app,{})
        if record.get('status')in ('PASS','REVIEW'):validate(plan,record)
        form=record.get('form',{})
        status=form.get('status','NOT_RUN')
        if status=='PASS' and record.get('status')!='PASS':raise ValueError('Inconsistent parameter form status')
        counts[status]+=1
        windows=form.get('windows',[])
        view=windows[0] if windows else {}
        writer.writerow([app,' '.join(arguments(app)),title,record.get('help_status','NOT_RUN'),status,
                         form.get('platform',''),form.get('exit',''),len(windows) if form else '',
                         *[view.get(k,'') for k in ('type','title','width','height')],form.get('seconds','')])
    return dict(expected=len(controls),counts=dict(counts)),output.getvalue().encode('utf-8-sig')

def brief(stats):
    counts=stats['counts']
    return (f"Qt 离屏参数窗通过 {counts.get('PASS',0)}/{stats['expected']}，失败 {counts.get('FAIL',0)}，"
            f"未运行 {counts.get('NOT_RUN',0)}。详情见 forms.tsv。")

def save(folder,plan,records):
    summary,data=table(plan,records)
    (folder/'forms.tsv').write_bytes(data)
    return summary

def check(folder,plan,records,declaration):
    if not plan.get('forms'):return declaration is None
    summary,data=table(plan,records)
    path=folder/'forms.tsv'
    return (summary==declaration and path.is_file() and not path.is_symlink() and path.stat().st_size==len(data)
            and path.read_bytes()==data)
