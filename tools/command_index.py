"""Compare the upstream USGS manual IDs and the installed Linux command set with the native kit."""
import csv,io,hashlib,json,re,sys,xml.etree.ElementTree as ET
from layout import a,linux,src
from stage import update
sys.path.insert(0,str(a/'tests'))
from inventory import GUI,SCRIPTS
from package_identity import filehash

URL='https://isis.astrogeology.usgs.gov/10.0.0/Application/alpha.html'
# One unique alphabetical table entry per application. The digest covers the
# 365 exact link labels, sorted as ASCII, each followed by a single LF.
USGS_NAMES_SHA256='1faff1fd65ebd6bc3f5dfebfbcf143be63e03efe47f5f6646a96253f715e0ac1'
ADDITIONS={'shadowcam2isis','shadowcamcal'}
ALIAS={'hyb2oncal':'hyb2onccal'}

def index(root,plan,coverage):
    commands=plan['apps']
    linux_info=json.loads((linux/'conda-meta/isis-10.0.0-asp_4.json').read_bytes())
    files=sorted(f[4:] for f in linux_info['files'] if f.startswith('bin/') and '/'not in f[4:])
    utilities={'downloadIsisData','isisdata_mockup'}
    if len(files)!=369 or set(files)!=set(commands)|utilities:raise ValueError('Recheck Linux command set')
    apps={}
    labels={}
    for exe,meta in commands.items():
        xml=root/'bin/xml'/(exe+'.xml')
        label=ET.parse(xml).getroot().attrib['name']
        if label in apps or not re.fullmatch('[A-Za-z0-9_]+',label):raise ValueError('Label '+label)
        if label!=exe:labels[label]=exe
        if meta['xml_sha256']!=filehash(xml):raise ValueError('Application XML changed '+exe)
        if meta['source_sha256']!=filehash(src.parent/meta['path']/'main.cpp'):raise ValueError('Changed upstream entry '+exe)
        tests=coverage['tests_per_app'][exe]
        if not tests:raise ValueError('Missing command coverage for '+exe)
        mode='窗口' if exe in GUI else '本机服务' if exe=='spiceserver' else '处理流程'
        binary='bin/'+exe+'.exe'
        apps[label]=dict(program=binary,module=meta['module'],listed=label not in ADDITIONS,kind=mode,
             source=meta['path'],sha256=filehash(root/binary),xml_sha256=meta['xml_sha256'],tests=tests,launch='CLI-'+exe)
    if labels!=ALIAS:raise ValueError('Recheck manual vs executable names')
    for name,target in ALIAS.items():
        alias=root/'bin'/(name+'.cmd')
        if ('"%~dp0'+target+'.exe" %*').encode() not in alias.read_bytes():raise ValueError('Missing manual entry point')
        apps[name]['alias']=alias.name
    names=sorted(set(apps)-ADDITIONS)
    digest=hashlib.sha256((''.join(s+'\n' for s in names)).encode('ascii')).hexdigest()
    if len(names)!=365 or digest!=USGS_NAMES_SHA256:raise ValueError('Application manual list changed')
    extras={}
    for name in sorted(SCRIPTS):
        path='bin/'+name+'.cmd'
        extras[name]=dict(program=path,module='Python',installed_linux=name in utilities,
            kind='脚本',launch='SCRIPT-'+name,tests=['CHECK-'+{
                'downloadIsisData':'download','isisdata_mockup':'mockup','findFeaturesSegment':'segments'}[name]],
            sha256=filehash(root/path),python_sha256=filehash(root/'bin'/(name+'.py')))
    ledger=dict(manual=URL,manual_sha256=digest,encoding='sha256 of ASCII-sorted manual IDs, each terminated by LF',
                manual_names=len(names),additional=sorted(ADDITIONS),registered=len(apps),aliases=labels,
                linux=dict(package=linux_info['name'],version=linux_info['version'],build=linux_info['build'],
                           sha256=linux_info.get('sha256'),bin_entries=len(files),scripts=sorted(utilities)),
                commands=apps,scripts=extras)
    update(root/'validation/commands.json',json.dumps(ledger,sort_keys=True,ensure_ascii=False,indent=1)+'\n')
    data=io.StringIO(newline='')
    out=csv.writer(data,delimiter='\t',lineterminator='\r\n')
    out.writerow(['手册名称或脚本名','Windows 入口','模块','来源','核查方式','启动检查','处理、窗口或服务检查编号','别名入口'])
    for name,row in sorted({**apps,**extras}.items()):
        kind=('Linux 随包脚本' if row['installed_linux'] else '附加脚本') if name in extras else (
            'USGS 10.0.0' if row['listed'] else 'ShadowCam 扩展')
        out.writerow([name,row['program'],row['module'],kind,row['kind'],row['launch'],'  '.join(row['tests']),row.get('alias','')])
    update(root/'validation/commands.tsv',data.getvalue().encode('utf-8-sig'))
    print('USGS',len(names),'manual labels,',len(apps),'EXEs,',len(extras),'scripts. Linux',len(files),'entries covered.',flush=True)
    return ledger
