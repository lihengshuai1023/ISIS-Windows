"""Assemble an independent, immutable test plan and exact set of pixel references.
The staging area remains usable for development. Do not write to an existing release.
"""
from layout import *
from replay import extend
from materialize import dump,scripts
import argparse,shutil,subprocess,hashlib,gzip,concurrent.futures

def fold_pairs(plan):
    items={c['id']:c for c in plan['cases'] if not c.get('dem_oracle')}
    pairs=[c for c in plan['cases'] if c.get('dem_oracle')]
    if len(items)+len(pairs)!=len(plan['cases']):raise ValueError('Duplicate workflow ID')
    for alt in pairs:
        main=items[alt['paired_with']]
        if 'dem_pair' in main:raise ValueError('More than one second control for '+main['id'])
        # These two oracles apply to a single set of artifacts. Never fold
        # cases that may produce different artifacts by construction.
        for key in (main.keys()|alt.keys())-{
                    'id','kind','group','source','reference','pixels','paired_with','grid_oracle',
                    'dem_oracle','linux_seconds','windows_timeout'}:
            if main.get(key)!=alt.get(key):raise ValueError((main['id'],key))
        if not main.get('pixels') or main['pixels'].keys()!=alt['pixels'].keys():
            raise ValueError('Different products in '+alt['id'])
        if main['reference']['files'].keys()!=alt['reference']['files'].keys():
            raise ValueError('Different file sets in '+alt['id'])
        main['dem_pair']={key:alt[key] for key in ('id','reference','pixels')}
        main['dem_pair']['grid_oracle']=bool(alt.get('grid_oracle'))
        main['windows_timeout']=max(alt['windows_timeout'],main['windows_timeout'])
    plan['cases']=list(items.values())
    return plan

def refs(plan):
    from public_streams import refs as published
    return published(plan)|{v['sha256'] for c in plan['cases'] for tests in (c,c.get('dem_pair',{}))
            for v in tests.get('pixels',{}).values()}

def verify_blobs(root,shas,jobs):
    def check(sha):
        path=root/'validation/pixels'/sha[:2]/(sha+'.gz')
        with gzip.open(path,'rb') as s:
            if hashlib.file_digest(s,'sha256').hexdigest()!=sha:raise ValueError('Wrong pixel data: '+sha)
        return path.stat().st_size
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
        total=sum(pool.map(check,sorted(shas)))
    print('Checked all',len(shas),'compressed Linux pixel streams,',total,'bytes',flush=True)

def prepare(root,plan,host,discovery,classes):
    if len(plan['cases'])!=1015:raise ValueError('Workflow inventory is incomplete')
    extend(plan,root)
    fold_pairs(plan)
    from public_streams import link as add_published
    add_published(plan)
    from public_templates import attach as add_attachments
    add_attachments(plan,root)
    # Verify and bind the CK catalog before computing the full S-mro-catalog
    # capture identity. The Linux capture includes this independently checked table.
    from catalog_check import verify
    catalog=next(c for c in plan['cases'] if c['id']=='S-mro-catalog')
    expected=json.loads((build/'catalog-check/control.json').read_bytes())['current']
    if expected!=verify(root/'data/mro/kernels/ck/kernels.0002.db',root/'data'):
        raise ValueError('Pointing catalog does not match the NAIF check')
    catalog['ck_table']=expected
    from file_references import prepare as add_files
    add_files(plan,root)
    from text_check import attach as add_text
    add_text(plan,root)
    from themis_control import attach as add_themis
    from minnaert_fit import attach as add_minnaert
    add_themis(plan)
    add_minnaert(plan)
    from cassis_template import attach as extra_template
    plan['cassis_bsq']=extra_template(root)['observations']
    plan['cassis_auto']=True
    from form_checks import targets
    plan['ring_watchdog']=True
    plan['isolate_crashes']=True
    plan['forms']=targets(plan)
    from parameter_package import prepare as parameter_checks
    plan['help_parameters']=parameter_checks(plan,root)
    plan['navigation_report']=True
    if len(plan['cases'])!=1005:raise ValueError('Expected ten paired controls')
    from qa_package import add
    add(root,plan,host,discovery)
    from object_package import attach
    attach(root,plan,classes)
    from optional_control import attach as add_options
    plan['optional_io']=add_options(root)
    from disabled_control import attach as add_image_checks
    plan['image_exercises']=add_image_checks(root)
    plan['download_filters']=True
    plan['download_api']=True
    plan['binding_checks']=True
    from field_reference import attach as field_control
    plan['field_checks']=field_control(root,plan)
    from ctx_reference import attach as ctx_radiometry
    plan['ctx_radiometry']=ctx_radiometry(root,plan)
    dump(root/'tests/plan.json',plan)
    from official_products import prepare as official_index
    official_index(plan,root)
    dump(root/'tests/plan.json',plan)
    for name in ('linux-unavailable.json','fixture-sources.json','multi-command.json','source-manifest.json'):
        shutil.copy2(out/'validation'/name,root/'validation'/name)
    paths=refs(plan)
    for tag in sorted(paths):
        file=Path('validation/pixels',tag[:2],tag+'.gz')
        (root/file).parent.mkdir(parents=True,exist_ok=True)
        source=out/file
        if not source.is_file():
            from public_streams import dest
            source=dest/'pixels'/tag[:2]/(tag+'.gz')
        shutil.copy2(source,root/file)
    from trace_tests import coverage
    covered=coverage(root)
    dump(root/'validation/case-index.json',covered['tests_per_app'],True)
    return paths

def assemble(root,jobs,host,discovery,classes):
    if root.exists() or root.is_relative_to(out) or out.is_relative_to(root):
        raise ValueError('Use a new staging directory separate from install')
    scripts()
    plan=json.loads((out/'tests/plan.json').read_bytes())
    if json.loads((out/'validation/linux-unavailable.json').read_bytes()):raise ValueError('Open Linux references')
    if json.loads((out/'validation/multi-command.json').read_bytes())['remaining']:raise ValueError('Partial chains')
    root.mkdir(parents=True)
    skip=['/results/','__pycache__/','*.pyc','*.pyo','.DS_Store','make_isisdata_mockup.sh',
          'pip-*.dist-info/','pytest-*.dist-info/','setuptools-*.dist-info/',
          'setup_switch_x64_masm.cmd','fetch_macholib.bat','/lib/python3.14/venv/scripts/',
          '/validation/pixels/','/tests/plan.json','/release.json','/SHA256SUMS']
    subprocess.run(['rsync','-a',*['--exclude='+e for e in skip],str(out)+'/',str(root)+'/'],check=True)
    paths=prepare(root,plan,host,discovery,classes)
    verify_blobs(root,paths,jobs)
    print('Prepared',root,flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('root',type=Path)
    p.add_argument('--jobs',type=int,default=2)
    p.add_argument('--cpp-linux',type=Path,required=True,help='Directory containing the Linux upstream test results')
    p.add_argument('--cpp-windows',type=Path,required=True,help='Directory containing the matching Windows runner inventory')
    p.add_argument('--class-linux',type=Path,required=True,help='Directory containing the original standalone Linux tests')
    args=p.parse_args()
    assemble(args.root.resolve(),args.jobs,args.cpp_linux.resolve(),args.cpp_windows.resolve(),args.class_linux.resolve())
