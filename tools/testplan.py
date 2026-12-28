"""Read upstream test parameters as data only. Re-run on the Linux reference."""
from layout import *
import re,collections,shlex,sys
from stage import update
apps=json.loads((build/'inventory.json').read_bytes())['apps']
excluded=set('cneteditor ipce qview qnet qtie qmos isisui isiscomplete isisminer spiceserver'.split())
def steps(path,app,whole=False):
    s=re.sub(r';[ \t]*\\\r?\n',';\n',path.read_text(errors='replace')).replace('\\\n',' ').replace('\r','')
    actions=[]
    known={'APPNAME':app,'INPUT':'input','OUTPUT':'output','ISISROOT':'@root@','LS':'ls','CP':'cp','MV':'cp','ECHO':'echo'}
    for line in s.splitlines():
        line=line.strip()
        if not line or line.startswith('#'):continue
        for k,v in known.items():
            line=line.replace('$('+k+')',v).replace('$'+'{'+k+'}',v)
        line=line.replace('$$','$').replace(r'\.','.')
        line=re.sub(r'^\w+=\x60(ls [^\x60]+)\x60;?$',r'\1',line)
        match=re.fullmatch(r'(ls|find|echo)\s+(?:-1\s+)?([\w./*?+-]+)\s*(>>?)&?\s*([\w./-]+)\s*;?',line)
        if match and '..' not in match[0] and not match[2].startswith('/') and not match[4].startswith('/'):
            op='@emit' if match[1]=='echo' else '@list'
            actions.append([op+('+' if match[3]=='>>' else ''),match[2],match[4]])
            continue
        line=re.split(r'\s*[|>]|;\s*(?:$|\\)',line,maxsplit=1)[0].strip().rstrip(';')
        line=re.sub(r'\s*=\s*','=',line)
        try:fields=shlex.split(line)
        except ValueError:continue
        if not fields:continue
        prog=fields[0].lower()
        if (prog in ('cp','mv') and len(fields)==3 and '..' not in line
            and re.fullmatch(r'(input|output)/[\w.*?\-/]+',fields[1]) and re.fullmatch(r'(?:output(?:/[\w.\-/]*)?|\.)',fields[2])):
            actions.append(['@copy',*fields[1:]])
            continue
        if prog not in apps or prog in excluded:continue
        if any(v in line for v in ['>','|',';','&&',chr(96),'..','://','$(','*','~','\\','%','/home/','/tmp/','/var/','/usr/']):continue
        if re.search(r'(?i)(^|\s)(web|gui|launch|overwrite|interactive)=(t|y)|=(/|[a-z]:)|(^|\s)-[a-z]+',line):continue
        if any('$' in v and not re.search(r'(?i)\$(base|isisdata|lro|kplo|apollo15|mro)/',v) for v in fields):continue
        if prog not in ('vdcomp','mocuncompress') and (len(fields)<2 or any('=' not in v for v in fields[1:])):continue
        if any(re.search('(?i)^(to|output|clobber|log|onet|file)=(@root@|@data@|\\$)',v) for v in fields):continue
        actions.append([prog,*fields[1:]])
        if prog==app and not whole and app!='hijitter':return actions
    if app=='hijitter':
        # Re-open the original RED5 with the produced CK. Verify all three
        # detector strips, retaining the rasters even when make deletes them.
        if [s[0] for s in actions]!=['@list','@copy','@list','hijitter','@copy',
                                    'spiceinit','tabledump','stats','stats','stats']:
            raise ValueError('Unexpected HiJitter recipe in '+str(path))
        return actions
    if whole:
        last=max((i+1 for i,s in enumerate(actions) if s[0]==app),default=0)
        return actions[:last]
    return []

def original():
    selected=json.loads((build/'test_selected.json').read_text())
    fixtures=collections.defaultdict(dict)
    for k in selected:
        base,rel=k.split('/input/',1)
        fixtures[base]['input/'+rel]=str(w/'official'/k)
    cases=[]
    for make in sorted(src.glob('src/*/apps/*/tsts/*/Makefile')):
        app=make.parents[2].name
        if app not in apps or app in excluded:continue
        folder=str(make.parent.relative_to(src.parent))
        group=make.parent.name
        if re.search(r'error|invalid|fail|badinput|throw|exception|negativ|webservice',group,re.I):continue
        actions=steps(make,app)
        if not actions:continue
        inputs=fixtures[folder].copy()
        if (make.parent/'input').is_dir():
            for f in (make.parent/'input').rglob('*'):
                if f.is_file() and not f.is_symlink() and f.suffix not in ['.sh','.bat','.exe','.csh','.py']:
                    inputs[f.relative_to(make.parent).as_posix()]=str(f)
        if not inputs and any('input/' in v for a_ in actions for v in a_):continue
        cid=app+'-'+re.sub('[^a-zA-Z0-9_-]+','_',group)
        c={'id':'T-'+cid,'app':app,'kind':'upstream','source':folder,'steps':actions,'inputs':inputs}
        if app=='phoemplocal':c['reference_fix']=app
        if cid=='cnettable-append':
            actions.append([*actions[-1],'APPEND=TRUE'])
            c['append_rows']=20
        if cid=='trim-case02':
            # The upstream truth file is error.txt. A nonzero exit is required.
            c.update(kind='negative',expected_error={'exit':2,'pattern':'No trimming was done-output equals input file','absent':[]},required=['output/trimTruth2.cub'])
        if cid=='cnethist-case01':
            # The third input deliberately has no residuals. The first two
            # networks must still result in a real histogram.
            c.update(expected_warning=r'1 or fewer measures with residual\s+data',required=['hist.txt'])
        if app in ('cnetmerge','mat2cnet','cnetadd'):
            outputs=[v.split('=',1)[1] for v in actions[-1] if v.lower().startswith('onet=')]
            if outputs:actions.append(['cnetbin2pvl','from='+outputs[0],'to=output/decoded-network.pvl'])
        if app in ('appjit','hijitter') or cid=='cnetref-interestNoOverlaps':c['timeout']=1200
        for name,entry in inputs.items():
            if not name.lower().endswith(('.lis','.lst','.list')) or not Path(entry).is_file():continue
            old=Path(entry).read_bytes()
            prefix=b'$ISISTESTDATA/'+folder.encode()+b'/'
            if prefix in old:
                text=old.replace(prefix,b'').decode('utf-8')
                assert all(line in inputs for line in text.splitlines() if line.strip()),name
                c.setdefault('write',{})[name]=text
        cases.append(c)
    return cases
if __name__=='__main__':
    cases=original()
    update(build/'official_cases.json',json.dumps(cases,indent=1))
    print(len(cases),'cases',len({c['app'] for c in cases}),'apps')
    print('Unselected',' '.join(sorted(set(apps)-{c['app'] for c in cases})))
