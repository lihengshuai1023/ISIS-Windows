"""Check Windows directory names containing '+' and real cube attributes.

Run from the bundled python.exe with -B -I -X utf8 and a new local test
directory as argument. All commands run on private copies, without a network.
"""
import hashlib,json,os,re,shutil,sys
from pathlib import Path

def probe(root,target):
    sys.path.insert(0,str(root/'tests'))
    from run_suite import environment
    from driver import run_process
    plan=json.loads((root/'tests/plan.json').read_bytes())
    case=next(c for c in plan['cases'] if c['id']=='R-hijitter-default')
    path=next(v for k,v in case['inputs'].items() if '_RED5.' in k)
    source=Path(path.replace('@samples@',str(root/'samples')))
    sha=lambda v:hashlib.sha256(v).hexdigest()
    if sha(source.read_bytes())!=source.name:raise ValueError('Different test image')
    target.mkdir(parents=True,exist_ok=False)
    checks={}
    expected={}
    for name in ('simple','plus+','影像 + 目录'):
        folder=target/name
        for d in ('cache','tmp','home/.Isis','图像+data'):
            (folder/d).mkdir(parents=True)
        env=environment(folder,True)
        env['HOME']=(folder/'home').as_posix()
        shutil.copyfile(root/'etc/SpiceQL/spiceqldb.hdf',folder/'cache/spiceqldb.hdf')
        image=folder/'图像+data/scene.cub'
        shutil.copyfile(source,image)
        shutil.copyfile(source,folder/'scene.cub')
        trials=[('relative','scene.cub'),('band','scene.cub+1'),
                ('plus-folder','图像+data/scene.cub'),
                ('plus-folder-band',r'图像+data\scene.cub+1'),
                ('absolute-band',image.as_posix()+'+1'),
                ('backslash-band',str(image)+'+1')]
        for kind,arg in trials+[('kernels','scene.cub')]:
            app='spiceinit' if kind=='kernels' else 'stats'
            cmd=[str(root/'bin'/(app+'.exe')),'from='+arg]
            if app=='spiceinit':cmd+=['attach=no']
            r=run_process(cmd,folder,env,240)
            text=r['text']
            (folder/(kind+'.txt')).write_text(text,encoding='utf8')
            if r['exit']!=0:raise ValueError((name,kind,r['exit'],text[-450:]))
            if app=='stats':
                if text.count('Group = Results')!=1 or not re.search(r'\bBand\s*=\s*1\s',text):
                    raise ValueError('Bad image statistics')
                # PVL wraps a long filename over multiple lines. Validate
                # the entire reconstructed path before comparing statistics.
                text=text.replace('\r\n','\n')
                match=re.search(r'(?ms)^  From += (.*?)\n(?=  Band +=)',text)
                if not match:raise ValueError('Missing From field')
                value=re.sub(r'-\n +','',match[1])
                value=re.sub(r'\n +',' ',value).strip('"')
                expected_path=folder/arg.removesuffix('+1')
                if not expected_path.samefile(folder/value):
                    raise ValueError((kind,value,arg))
                text=text[:match.start()]+text[match.end():]
            elif not all(re.search(r'(?m)^  '+key+r' += .+',text)
                         for key in ('InstrumentPointing','InstrumentPosition','ShapeModel')):
                raise ValueError('Missing kernel group')
            total=sha(text.encode('utf-8'))
            if expected.setdefault(app,total)!=total:raise ValueError(('Path-dependent output',name,kind))
            print(name,kind,'PASS',flush=True)
            checks[name+'/'+kind]=total
    if sha(source.read_bytes())!=source.name:raise ValueError('Input changed')
    return dict(library=sha((root/'bin/isis.dll').read_bytes()),input=source.name,checks=checks)

if __name__=='__main__':
    if os.name!='nt' or len(sys.argv)!=2:raise SystemExit('Use the bundled Windows python with a new directory')
    dest=Path(sys.argv[1]).resolve()
    results=probe(Path(sys.executable).resolve().parents[1],dest)
    (dest/'result.json').write_text(json.dumps(results,indent=1,ensure_ascii=False)+'\n',encoding='utf8')
