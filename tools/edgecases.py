"""Exercise upstream rejection paths as individual commands, never through make or a shell."""
from layout import *
from stage import update
from remaining_data import selected,remaining
from testplan import apps
import re,sys,collections
files=selected()
def fixtures(key):
    table={'input/'+k[len(key+'/input/'):]:str(w/'official'/k) for k in files if k.startswith(key+'/input/')}
    path=src.parent/key
    for f in (path/'input').rglob('*'):
        if f.is_file() and not f.is_symlink() and f.suffix.lower() not in ('.sh','.exe','.bat','.py','.js','.csh','.cmd','.so','.dll','.ps1'):
            table[f.relative_to(path).as_posix()]=str(f)
    return table

def body(key):
    text=(src.parent/key/'Makefile').read_text(errors='strict')
    text=re.sub(r'\\[ \t]*\r?\n',' ',text)
    return '\n'.join(s.strip() for s in text.splitlines() if s.strip() and not s.lstrip().startswith('#'))

def fields(line):
    line=re.sub(r'(^|\s)([12]?>>?&?|&>>?)\s*(?:/dev/null|output/[\w./-]+)',' ',line)
    line=re.split(r'[;\x60]',line)[0].strip()
    line=re.sub(r'\s*=\s*','=',line)
    args=shlex.split(line)
    for arg in args:
        if not re.match(r'^[A-Za-z_0-9]+=',arg) or re.search(r'[\x00\x0d\x0a$><;\x60|\\]|=(?:~|/|[a-zA-Z]:)|\.\.|\b(?:web|gui|launch|interactive)=',arg,re.I):
            raise ValueError((arg,line))
    return args

def expanded(line):
    for var,v in [('INPUT','input'),('OUTPUT','output')]:
        line=line.replace('$('+var+')',v).replace('$'+'{'+var+'}',v)
    return line

def errors():
    index=remaining()
    ids=[]
    skip=set(('camtest','isisminer'))
    appcases={'ascii2isis/badfile','camtrim/lev2','cubeit/badinputs','ddd2isis/badBandBit','trackextract/noTrackBand',
              'cisscal/badCisscalImage','gllnims2isis/corrupt','seedgrid/notarget','seedgrid/invalidrange'}
    for key in index:
        d=Path(key)
        app=d.parents[1].name
        if app not in apps or app in skip:continue
        if d.name not in ('errors','error') and app+'/'+d.name not in appcases:continue
        data=fixtures(key)
        edits=[]
        step=0
        for s in body(key).splitlines():
            s=expanded(s)
            if app=='hideal2pds' and s.startswith('editlab '):
                edits.append(['editlab']+fields(s[len('editlab '):]))
            call=re.search(r'\$\(APPNAME\)\s+(.*)',s)
            if not call:continue
            args=fields(call[1])
            step+=1
            cid=f'E-{app}-{d.name}-{step:02}'
            row=dict(id=cid,app=app,kind='negative',source=key,steps=[],inputs=dict(data))
            if app=='cubeit':
                row['write']={'output/input.lis':'input/isisTruth.cub+1\ninput/f319b18.cub\n'}
                row['steps']=[['@list','input/*TRACKING.cub','output/tracking.lis'],['@list','input/*.cub','output/broken.lis']]
            if app=='pixel2map':
                fn=sorted(p for p in data if p.endswith('.ir.cub'))
                assert len(fn)==3
                fn[0]+='+2'
                row['write']={'output/emptyList.lis':'','output/files.lis':'\n'.join(fn)+'\n'}
            if app=='cnetmerge':row['steps']=[['@list','input/*.ctl','output/list.lis']]
            if app=='mat2cnet':row['steps']=[['@list','input/Isis'+str(n)+'_cube*.cub',f'output/cub{n}.lis'] for n in (2,3)]
            if app=='hideal2pds':row['steps']=[['@copy','input/input.cub','output/input.cub'],*edits]
            if app=='thmproc':row['steps']=[['@copy','input/V01001002EDR.QUB','output/input_V01001002EDR.QUB']]
            row['steps'].append([app,*args])
            ids.append(row)
        if not step:raise ValueError('Unparsed: '+key)
    return ids

def main():
    rows=errors()
    probe='--probe' in sys.argv
    if not probe:
        contracts=json.loads((a/'tools/rejections.json').read_bytes())
        assert set(contracts)=={row['id'] for row in rows}
        for row in rows:
            rule=contracts[row['id']]
            if rule.get('success'):
                row.update(kind='upstream',required=rule['required'],matches=rule.get('matches',[]))
                continue
            row['expected_error']={'exit':rule['exit'],'after':sum(not s[0].startswith('@') for s in row['steps'])-1,
                                  'pattern':rule['pattern'],'absent':rule.get('absent',[])}
    group='edgeprobe' if probe else 'edgecases'
    update(build/(group+'_cases.json'),json.dumps(rows,indent=1)+'\n')
    print(group,len(rows),len({r['source'] for r in rows}),'upstream folders')
if __name__=='__main__':main()
