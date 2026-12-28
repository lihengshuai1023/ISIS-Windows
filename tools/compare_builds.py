"""Compare native output inventories from two build trees without loading target code."""
import argparse,hashlib,json,sys
from pathlib import Path
from import_audit import Image
from layout import a
sys.path.insert(0,str(a/'tests'))
from package_identity import filehash
from inventory import signature

def binaries(work,include_objects=False):
    root=work/'install'
    apps=set(json.loads((work/'build/inventory.json').read_bytes())['apps'])
    if len(apps)!=367:raise ValueError('Application count')
    files={p.relative_to(root).as_posix():p for d in ('bin','lib','3rdParty','validation')
        for p in (root/d).rglob('*') if p.is_file() and p.suffix.lower() in {'.exe','.pyd','.dll'}}
    files['validation/isis-tests.exe']=work/'build/gtest/full/isis-tests.exe'
    if include_objects:
        source=work/'build/object-tests'
        entries=json.loads((source/'inventory.json').read_bytes())
        if len(entries)!=358:raise ValueError('Unexpected standalone class inventory')
        for key in entries:
            files['validation/class-bin/'+key+'.exe']=source/'pe'/key/'unitTest.exe'
    require={'bin/'+name+'.exe' for name in apps}|{'bin/isis.dll','bin/isisangles.dll','bin/UsGsAstro.dll',
        'bin/libcspice.dll','validation/model_probe.exe'}
    if not require<=files.keys():raise ValueError('Missing Windows binaries '+str(sorted(require-files.keys())))
    return sorted(apps),files

def tables(path):
    image=Image(path)
    def tag(x):
        return ('#'+str(x)) if isinstance(x,int) else x
    return signature(dict(imports=sorted((dll,tag(key),delay)for dll,key,delay in image.requests()),
                     exports=sorted((tag(key),value)for key,value in image.exports().items())))

def resources(root):
    """Shipped, reproducible non-PE runtime files. Exclude the data-derived
    SPICE index and the separate CaSSIS validation template. The scientific
    fixtures, control data and test plan are assembled after compilation.
    """
    result={}
    for name in ('bin','lib','3rdParty','appdata','etc','share','tests'):
        for f in (root/name).rglob('*'):
            if not f.is_file() or f.suffix.lower() in ('.exe','.dll','.pyd','.pyc','.pyo'):continue
            if name=='tests' and f.suffix!='.py':continue
            path=f.relative_to(root).as_posix()
            if ('__pycache__'in f.parts or path.startswith('lib/python3.14/venv/scripts/')
                or f.name in ('fetch_macholib.bat','setup_switch_x64_masm.cmd')
                or any(p.startswith(('pip-','setuptools-','pytest-')) and p.endswith('.dist-info')
                       for p in f.relative_to(root).parts)
                or path in ('etc/SpiceQL/spiceqldb.hdf','appdata/export/TGOCaSSIS_BSQ.tpl')):continue
            result[path]=f
    for f in [*root.glob('*.cmd'),*[root/p for p in ('README.txt','IsisPreferences','TestPreferences',
                                                     'isis_version.txt','ale_version.txt')]]:
        result[f.name]=f
    return result

def resource_checks(one,two):
    left=resources(one)
    right=resources(two)
    if left.keys()!=right.keys():
        raise ValueError('Different resource sets '+str(sorted(left.keys()^right.keys())[:10]))
    values={}
    for key in sorted(left):
        if left[key].samefile(right[key]):raise ValueError('Resources linked across builds '+key)
        x,y=filehash(left[key]),filehash(right[key])
        if x!=y:raise ValueError('Recompiled supporting file differs '+key)
        values[key]=x
    return dict(scope='Exact SHA-256 comparison of shipped non-PE runtime files, application XML, profiles and scripts in two independent build trees. Excludes validation-only products and database derived from mission data.',
                count=len(values),xml=sum(k.startswith('bin/xml/') and k.endswith('.xml')for k in values),
                files=values,signature=signature(values))

def check_resources(root,data):
    if data['count']!=len(data['files']) or data['signature']!=signature(data['files']):
        raise ValueError('Incomplete resource comparison')
    actual=resources(root)
    if data['xml']!=sum(k.startswith('bin/xml/') and k.endswith('.xml')for k in actual):
        raise ValueError('Resource XML inventory changed')
    if actual.keys()!=data['files'].keys():
        raise ValueError('Different packaged assets '+str(sorted(actual.keys()^data['files'].keys())[:10]))
    for name,path in actual.items():
        if filehash(path)!=data['files'][name]:raise ValueError('Stale resource '+name)

def compare(one,two,include_objects=False):
    one=one.resolve()
    two=two.resolve()
    if one==two or one.is_relative_to(two) or two.is_relative_to(one):
        raise ValueError('Use separate build trees')
    names,baseline=binaries(one,include_objects)
    names2,products=binaries(two,include_objects)
    if names!=names2:raise ValueError('Different application inventories')
    absent=sorted(baseline.keys()-products.keys())
    surplus=sorted(products.keys()-baseline.keys())
    rows={}
    changed=[]
    differences=[]
    for name in sorted(baseline.keys()&products.keys()):
        p,q=baseline[name],products[name]
        if p.samefile(q):raise ValueError('Unexpected hard link across build trees '+name)
        lhs=filehash(p)
        rhs=filehash(q)
        item=dict(primary=lhs,offline=rhs,exact=lhs==rhs)
        if lhs!=rhs:
            changed.append(name)
            item.update(primary_symbols=tables(p),offline_symbols=tables(q))
            if item['primary_symbols']!=item['offline_symbols']:differences.append(name)
        rows[name]=item
    evidence=dict(scope='Independent native Windows PE outputs. Matching import and export tables do not establish numerical equivalence.',
      applications=len(names),app_names=names,primary=len(baseline),offline=len(products),exact=len(rows)-len(changed),
      exact_apps=sum(rows.get('bin/'+name+'.exe',{}).get('exact',False)for name in names),
      missing=absent,extra=surplus,byte_differences=changed,symbol_differences=differences,files=rows)
    evidence['resources']=resource_checks(one/'install',two/'install')
    lock=two/'inputs.sha256'
    if lock.is_file():evidence['input_archive']=lock.read_text().strip()
    return evidence

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('primary',type=Path)
    p.add_argument('offline',type=Path)
    p.add_argument('report',type=Path)
    p.add_argument('--with-objects',action='store_true',help='Include all standalone class binaries')
    args=p.parse_args()
    result=compare(args.primary,args.offline,args.with_objects)
    args.report.write_bytes((json.dumps(result,indent=1,sort_keys=True)+'\n').encode())
    print({k:v if not isinstance(v,list) else len(v) for k,v in result.items() if k not in ('scope','files','app_names','resources')})
    print('Runtime files',result['resources']['count'],'including',result['resources']['xml'],'XML')
    return int(any(result[k] for k in ('missing','extra','symbol_differences')))
if __name__=='__main__':sys.exit(main())
