"""Build an explicit, read-only mapping of generic text outputs to recipes.

Makefile text is used only as evidence for known product names and a small
set of argument forms. Do not invoke make, sed, shells or arbitrary commands.
"""
import collections,json,re,sys,math
from pathlib import Path
from layout import a,build,src,out
sys.path.insert(0,str(a/'tests'))
from package_identity import filehash
from public_control import links,read

base=build/'public-truth'
markers=('catlab','catoriglab','cathist','tabledump','campt')
def controls(unit,leaf,c):
    path=src.parent/unit/(leaf+'.TOL')
    link=c.get('inputs',{}).get('input/'+leaf+'.TOL')
    if path.is_file():value=path.read_text().strip();origin='repository'
    elif link:
        if not link.startswith('@samples@/'):raise ValueError('Expected staged test tolerance')
        path=out/'samples'/link.split('/',1)[1]
        if filehash(path)!=path.name:raise ValueError('Different threshold')
        value=path.read_text().strip()
        origin='input'
    else:value,origin='1e-8','default'
    if not re.fullmatch(r'(?:[0-9.]+)(?:[eE][-+]?[0-9]+)?',value) or not 0<=float(value)<1.e7:
        raise ValueError('Unknown tolerance '+unit+'/'+leaf+' '+value[:75])
    if c.get('inputs',{}).get('input/'+leaf+'.DIFF'):raise ValueError('Review ignore file')
    return dict(value=value,origin=origin)

def commands(unit):
    text=(src.parent/unit/'Makefile').read_text(encoding='utf8',errors='strict')
    text=text.replace('\\\n',' ')
    if re.search(r'(?m)^APPNAME2\s*=\s*catlab\s*$',text):text=text.replace('$(APPNAME2)','catlab')
    return [' '.join(t.strip().split())for t in re.split(r'[\n;]',text.split('commands:')[-1])
            if t.strip()and not t.lstrip().startswith('#')]

def helper(lines,c,leaf):
    files=c['reference']['files']
    matches=[]
    for i,line in enumerate(lines):
        words=line.split()
        if words[0].lower() not in markers:continue
        tool=words[0].lower()
        source=re.search(r'(?i)\bfrom\s*=\s*\$\(OUTPUT\)/([a-z0-9._-]+)(?:\s|>|$)',line)
        target=re.search(r'(?i)(?:\bto\s*=\s*|>\s*)\$\(OUTPUT\)/([a-z0-9._-]+)(?:\s|>|$)',line)
        if not source or not target:continue
        name='output/'+source[1]
        if name not in files:continue
        limit=0
        if target[1]!=leaf:
            if tool!='catlab' or i+1>=len(lines):continue
            head=re.fullmatch(r'head -n (\d+) \$\(OUTPUT\)/'+re.escape(target[1])+r' > \$\(OUTPUT\)/'+re.escape(leaf),lines[i+1])
            if not head:continue
            limit=int(head[1])
        cmd=dict(action=tool,path=name)
        if limit:cmd['head']=limit
        if tool=='tabledump':
            arg=re.search(r'(?i)\bname\s*=\s*("[\w -]+"|[\w]+)',line)
            if not arg:continue
            cmd['name']=arg[1].strip('"')
        if tool=='campt':
            for field in ('line','sample'):
                arg=re.search(r'(?i)\b'+field+r'\s*=\s*([-+0-9.]+)',line)
                if not arg:break
                cmd[field]=arg[1]
            if 'sample'not in cmd:continue
        matches.append(cmd)
    if len(matches)>1:raise ValueError('Multiple label producers '+leaf)
    if matches:return matches[0]

def console(lines,c,leaf):
    if c['app']=='isiscomplete':
        commands={'mirror_completion.txt':1,'isisui_completion.txt':2,'qview_completion.txt':3,
                  'fx_completion.txt':4,'combined_completion.txt':5}
        if leaf in commands and len(c['steps'])==6:return dict(action='stdout',step=commands[leaf])
    if c['app']=='camtest' and leaf=='results.pvl'and len(c['steps'])==1:return dict(action='camtest',step=0)
    if c['app']=='ringsmappt' and leaf=='userEnteredSampleLine.pvl':return dict(action='stdout',step=0)
    if c['app'] not in ('cathist','catoriglab','tabledump','getkey','appjit','camcoeffs','isisui',
                        'mapsize','stats','prtloganalyzer','isiscomplete','ringsmappt','skyrange','mdisedrinfo'):return
    calls=[x for x in lines if x.startswith('$(APPNAME) ')]
    actual=[i for i,step in enumerate(c['steps']) if step[0]==c['app']]
    if len(calls)!=len(actual):return
    target=[index for index,line in zip(actual,calls) if
            re.search(r'\s>(?:&)?\s*\$\(OUTPUT\)/'+re.escape(leaf)+r'(?:\s|$)',line)]
    if len(target)==1:return dict(action='stdout',step=target[0])

def transformed(lines,c,leaf):
    files=c['reference']['files']
    def transform(name,operation):
        if name in files:return dict(action=operation,path=name)
    app=c['app']
    if app=='isis2fits' and leaf=='labels.txt':
        for line in lines:
            m=re.match(r'dd bs=2880 count=1 if=\$\(OUTPUT\)/([\w.-]+) > \$\(OUTPUT\)/labels\.txt',line)
            if m:return transform('output/'+m[1],'fits_header')
    if app=='jitterfit' and leaf=='coefficients.csv':
        return transform('output/coefficients.txt','coefficients')
    if app=='hicalbeta' and leaf=='output.txt':
        matches=[k for k in files if k.endswith('.hicalbeta.log')]
        if len(matches)==1:return transform(matches[0],'decimal12')
    if app in ('socetframesettings','isis2gml'):
        for line in lines:
            if '$(OUTPUT)/'+leaf not in line or not line.endswith('/'+leaf):continue
            f=re.search(r'\bcat \$\(OUTPUT\)/([\w.-]+)\s*\|',line)
            if f and 'sed 'in line:
                return transform('output/'+f[1],'decimal5' if app=='socetframesettings'else'decimal9')
    if app=='cnetsplit'and leaf=='truth.net' and c['id']=='T-cnetsplit-splitAndMerge':
        return dict(action='merge')
    if app=='lopdsgen' and leaf=='cube_difference.txt' and c['id']=='T-lopdsgen-reexport':
        return transform('output/3133_h1.pds.img','reimport')
    if app=='isis2gml' and leaf.endswith('.xsd.txt'):return transform('output/'+leaf[:-4],'rename')
    if app=='skyrange' and leaf=='skyrange2.pvl':return transform('output/skyrange2.txt','rename')
    if app=='cnetnewradii' and leaf=='failures.pvl':return transform('failures.log','rename')
    if app=='cnethist' and leaf=='error.pvl':
        positions=[i for i,v in enumerate(c['steps']) if v[0]=='cnethist']
        if len(positions)==1:return dict(action='errors',step=positions[0])
    if app=='mat2cnet' and leaf=='pppOnlyPoints.txt':return transform('pppOnlyPoints.log','rename')
    if app=='junocam2isis' and leaf.endswith('.txt'):return transform('output/'+leaf[:-4]+'.lis','rename')
    if app=='mdisedrinfo' and leaf=='EW0031509051D.pvl':return transform('output/edr.pvl','rename')
    if app=='mrf2pds' and leaf.endswith('.pvl'):return transform('output/'+leaf[:-4]+'.lbl','rename')
    if app in ('hyb1pds4gen','tgocassisrdrgen') and leaf.endswith('.xmlLabel.txt'):
        return transform('output/'+leaf[:-9],'pds4')
    if app=='stats' and leaf in ('stats.txt','stats2.txt'):
        return transform('output/'+leaf.replace('stats','tmp'),'statistics')
    if app=='cnettable' and leaf=='output.txt':
        return transform('output/cnetstats.txt','point_table')
    if app in ('ringspt','ringsmappt') and leaf.endswith('.txt') and 'error' not in leaf.lower():
        return transform('output/'+leaf[:-4]+'_tmp.txt','input_paths')

def snapshot_products(exact,inventory):
    """The repository contains five checked-in application products. Four
    share a path but not content with the generic public reference tree.
    Compare both versions independently and retain their different hashes.
    """
    rows=[]
    for f in sorted((src/'src').glob('*/apps/*/tsts/*/truth/*')):
        if not f.is_file():continue
        name=f.relative_to(src.parent).as_posix()
        if f.is_symlink() or len(exact.get(name,()))!=1:raise ValueError('Unpaired source product '+name)
        case,path=exact[name][0]
        unit,leaf=name.split('/truth/')
        if case['id'] not in ('R-isisminer-badgeomfix','R-hijitter-default') or path!='output/'+leaf:
            raise ValueError('Review the checked-in product mapping')
        sha=filehash(f)
        if name in inventory and inventory[name]['sha256']==sha:
            raise ValueError('Duplicate reference between repository and public archive')
        spec=dict(source=name,collection='snapshot',action='output',path=path,bytes=f.stat().st_size,
                  sha256=sha,tolerance=controls(unit,leaf,case))
        rows.append((case['id'],'snapshot/'+leaf,spec))
    if collections.Counter(k for k,n,s in rows)!={'R-hijitter-default':4,'R-isisminer-badgeomfix':1}:
        raise ValueError('Source snapshot comparison inventory changed')
    return rows

def original(spec,inventory):
    if spec.get('collection')!='snapshot':return base/'cache'/inventory[spec['source']]['etag']
    path=(src.parent/spec['source']).resolve(strict=True)
    if not path.is_relative_to(src/'src') or path.parent.name!='truth':raise ValueError('Unexpected snapshot path')
    return path

def prepare(plan):
    inventory=read(base/'inventory.json')['files']
    exact=links(plan)
    sources=collections.defaultdict(list)
    for c in plan['cases']:
        if c.get('source') and c.get('kind')!='negative':sources[c['source']].append(c)
    records={}
    for source,item in sorted(inventory.items()):
        if source.lower().endswith(('.cub','.raw')):continue
        unit,leaf=source.split('/truth/')
        if len(exact.get(source,[]))==1:
            c,name=exact[source][0]
            if source.lower().endswith('.net'):continue
            if source.lower().endswith('.img') and c['reference']['files'][name]=={'written':True}:continue
            spec=dict(action='hash' if source.lower().endswith(('.imq','.img')) else 'output',path=name)
            if c['app']in ('phoempglobal','phoemplocal') and leaf.endswith('.pvl'):spec['action']='decimal5'
            if c['app']=='thmbasemap1' and leaf=='tostat.txt':spec['action']='decimal7'
            if c['app']=='cnetadd' and leaf=='outlist.txt':spec['action']='basenames'
            if c['app']=='mdisedrinfo' and leaf=='mdisedrinfo.txt':spec['action']='mdis_names'
        else:
            lines=commands(unit)
            candidates=[]
            for candidate in sources[unit]:
                spec=helper(lines,candidate,leaf)or console(lines,candidate,leaf)or transformed(lines,candidate,leaf)
                if spec:candidates.append((candidate,spec))
            if len(candidates)!=1:continue
            c,spec=candidates[0]
        if c.get('nac_scan')or c.get('stable_warp')or c.get('reference_plugin')or c.get('dem_oracle'):
            raise ValueError('Recheck reference '+c['id'])
        # Explicit equivalents of text filters in the matching Makefiles.
        transforms={
            ('cnethist','hist.txt'):'network_histogram',
            ('shadowtau','hapkehen1.txt'):'shadowtau_field',
            ('mdiscal','darkanalysis.pvl'):'decimal10',
            ('isiscomplete','isisui_completion.txt'):'completion',
        }
        if (c['app'],leaf) in transforms:spec['filter']=transforms[c['app'],leaf]
        if c['id']in ('T-deltack-singlePoint','T-deltack-twist') and leaf=='residuals.csv':
            spec['filter']='residual_paths'
        spec.update(source=source,sha256=item['sha256'],bytes=item['bytes'],tolerance=controls(unit,leaf,c))
        records.setdefault(c['id'],{})[leaf]=spec
    for key,leaf,spec in snapshot_products(exact,inventory):
        records.setdefault(key,{})[leaf]=spec
    return records

if __name__=='__main__':
    from inventory import readplan
    plan,_=readplan(Path(sys.argv[1]))
    jobs=prepare(plan)
    rows=[v for group in jobs.values()for v in group.values()]
    print('Recipes',len(jobs),'Products',len(rows),'bytes',sum(k['bytes']for k in rows))
    print(collections.Counter(k['action']for k in rows))
    print(collections.Counter(k['tolerance']['origin']for k in rows))
