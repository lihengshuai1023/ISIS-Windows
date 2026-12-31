"""Check the complete local kit, then record the build identity used for resume and review."""
from pathlib import Path
import hashlib,sys,json,collections,re,argparse
from layout import a
sys.path.insert(0,str(a/'tests'))
from inventory import signature,inventory,readplan
from package_identity import runtime_digest,filehash,science_index
from pe import resolve
from runtime import syslibs

def audit(root):
    plan,plan_hash=readplan(root)
    alltests=inventory(plan)
    inputs={}
    references=set()
    paths={}
    total=0
    paired=paired_images=paired_pixels=0
    programs=[]
    for f in root.rglob('*'):
        n=f.relative_to(root).as_posix()
        if n.split('/')[0] in ('results','work'):continue
        if f.is_symlink():raise ValueError('No links in Windows tree: '+n)
        if n.casefold() in paths:raise ValueError('Path collision: '+n)
        paths[n.casefold()]=n
        if len(n)>212 or f.name.endswith(('.',' ')) or re.search(r'[:*?<>|\\"]',n) or re.fullmatch(
                r'(?i)(?:CON|AUX|PRN|NUL|COM\d|LPT\d)(?:\..*)?',f.name):
            raise ValueError('Windows path: '+n)
        if f.is_file() and f.suffix.lower() in ('.dll','.exe','.pyd'):programs.append(f)
    graph,external=resolve(programs,[root/'bin'])
    missing={k:sorted(v) for k,v in external.items() if k.removesuffix('.dll') not in syslibs}
    if missing:raise ValueError(missing)
    from import_audit import audit as check_symbols
    symbols=check_symbols(root,programs)
    (root/'validation/native-imports.json').write_text(json.dumps(symbols,indent=1)+'\n')
    for app in plan['apps']:
        if not (root/'bin'/(app+'.exe')).is_file():raise ValueError('Missing command '+app)
    for c in alltests:
        for v in list(c.get('inputs',{}).values())+([c['file']] if c.get('kind')=='plugin-api' else []):
            directory,_,name=v.partition('/')
            path=root/{'@data@':'data','@samples@':'samples'}[directory]/name
            if not path.is_file():raise ValueError('Missing fixture '+v)
            inputs[v]=path
        if c.get('dem_oracle'):raise ValueError('Unfolded pair '+c['id'])
        if 'dem_pair' in c:
            if set(c.get('pixels',{}))!=set(c['dem_pair']['pixels']):raise ValueError(c['id'])
            paired+=1
        for block in (c,c.get('dem_pair',{})):
            for img in block.get('pixels',{}).values():
                sha=img['sha256']
                if not re.fullmatch(r'[0-9a-f]{64}',sha):raise ValueError(sha)
                if not (root/'validation/pixels'/sha[:2]/(sha+'.gz')).is_file():raise ValueError(sha)
                references.add(sha)
                if block is c:total+=img['samples']
                else:
                    paired_images+=1
                    paired_pixels+=img['samples']
    workflows=[c for c in plan['cases'] if c['kind']!='object-test']
    count=len(workflows)
    if not __debug__:raise ValueError('Use python without -O')
    assert len(plan['apps'])==367 and len(plan['routines'])==107 and len(plan['models'])==14 and count==1005
    from optional_control import attach as checked_options
    assert plan['optional_io']==checked_options(root)
    from disabled_control import attach as image_checks
    assert plan['image_exercises']==image_checks(root)
    assert plan['download_filters'] and plan['download_api'] and (root/'tests/download_trials.py').is_file()
    from binding_trials import original, VERSIONS
    assert plan['binding_checks'] and original(root)
    from field_reference import attach as field_control
    assert plan['field_checks']==field_control(root,plan)
    assert plan['field_checks']['ground_azimuth'] and plan['cassis_auto'] and plan['isolate_crashes']
    from retest_report import inventory as verify_retest_inventory
    verify_retest_inventory(alltests)
    from ctx_reference import attach as ctx_radiometry
    assert plan['ctx_radiometry']==ctx_radiometry(root,plan)
    for mod,version in VERSIONS.items():
        assert (root/'lib/python3.14/site-packages'/(mod+'-'+version+'.dist-info/RECORD')).is_file()
    assert {c['id']for c in alltests if c['id'] in ('CHECK-jpeg','CHECK-equalizer')}=={'CHECK-jpeg','CHECK-equalizer'}
    import cassis_template as ct
    check=json.loads((root/'tests/cassis-reference.json').read_bytes())
    assert check['profile']==ct.profile() and (root/'appdata/export'/ct.filename).read_bytes()==ct.template()
    assert check==json.loads((ct.folder/'control.json').read_bytes()) and check['observations']==plan['cassis_bsq']
    assert check['observations']['frame']['image']==next(c for c in workflows if c['id']=='S-export-cassis')['pixels']['cassis.cub']['sha256']
    assert [check['observations'][k]['pixels']for k in ('frame','piece')]==[13952,4633]
    from form_checks import targets
    assert plan['forms']==targets(plan) and len(plan['forms'])==358
    from parameter_package import prepare as parameter_checks
    assert plan['help_parameters']==parameter_checks(plan,root)
    assert (root/'3rdParty/plugins/platforms/qoffscreen.dll').is_file()
    assert len(plan['ground']['WEB-Terrain']['numbers'])>=35
    assert sum(c['kind']=='network' for c in alltests)==3
    assert paired==10 and sum(c['kind']=='window' for c in alltests)==15 and plan.get('angle_check')
    assert len(json.loads((root/'tests/angle-reference.json').read_bytes())['records'])==4196
    assert len(json.loads((root/'tests/rotation-reference.json').read_bytes())['records'])==10550
    assert (root/'bin/isisangles.dll').is_file()
    import watchdog
    assert plan.get('ring_watchdog') and (root/'tests/watchdog.py').is_file()
    assert [c['id'] for c in alltests if watchdog.DEFAULT in c.get('ids',[])]==[watchdog.GROUP]
    from public_streams import refs as published_refs,audit as published_audit
    from public_templates import audit as check_templates
    check_templates(plan,root)
    published=published_audit(plan)
    from file_references import audit as audit_files
    file_outputs=audit_files(plan,root)
    from text_check import audit as audit_text
    ancillary=audit_text(plan,root)
    from official_products import audit as audit_products
    official=audit_products(plan)
    from themis_control import attach as checked_themis
    from minnaert_fit import attach as checked_minnaert
    check_plan=plan.copy()
    if (checked_themis(check_plan)!=plan['themis_radii'] or checked_minnaert(check_plan)!=plan['minnaert']):
        raise ValueError('Different auxiliary numeric references')
    from navigation_report import analyze
    navigation=analyze(plan,{})
    assert (plan['navigation_report'] and len(navigation['calls'])==55 and
            len({r['id']for r in navigation['calls']})==53 and len(navigation['services'])==4)
    references.update(published_refs(plan))
    assert {f.stem for f in (root/'validation/pixels').rglob('*.gz')}==references
    replay=json.loads((root/'validation/linux-replay.json').read_bytes())
    assert replay['cases']==count+paired and replay['pixels']['samples']==total+paired_pixels
    assert set(replay['workflows'])==({c['id'] for c in workflows}|
              {c['dem_pair']['id'] for c in plan['cases'] if 'dem_pair' in c})
    assert json.loads((root/'validation/linux-unavailable.json').read_bytes())==[]
    assert json.loads((root/'validation/multi-command.json').read_bytes())['remaining']==[]
    assert len(json.loads((root/'tests/segment-reference.json').read_bytes()))==291
    from trace_tests import coverage
    evidence=coverage(root)
    assert set(item for ids in evidence['tests_per_app'].values() for item in ids)<={c['id'] for c in alltests}
    from command_index import index as command_index
    registry=command_index(root,plan,evidence)
    assert registry['registered']==len(plan['apps'])
    from qa_package import audit as cpp_audit
    cpp=cpp_audit(root,plan)
    from object_package import audit as class_audit
    classes=class_audit(root,plan)
    seed=json.loads((root/'validation/spiceql-index.json').read_bytes())
    assert filehash(root/'etc/SpiceQL/spiceqldb.hdf')==seed['sha256'] and seed['paths']>=370
    index=science_index(root)
    files=json.loads((root/'validation/science-data.json').read_bytes())
    inputs={name:v for name,v in files.items() if name.startswith(('samples/','data/'))}
    assert replay['profile']==signature(replay['inputs'])
    assert replay['inputs']['science']==signature(inputs) and replay['inputs']['spiceql']==seed['sha256']
    from sample_index import write as sample_index
    samples=sample_index(root,plan,files)
    value=runtime_digest(root)
    return dict(id='isis-10.0.0-asp4-win64-'+value,sample_index=samples,platform='Windows x86_64 UCRT',version='10.0.0 asp_4',
             plan_sha256=plan_hash,runtime_sha256=value,science_data=index,commit='4f24a9ac5e51c736ba8822f9e3402ea26c721405',
             commands=len(plan['apps']),forms=len(plan['forms']),parameters=plan['help_parameters']['count'],manual_names=registry['manual_names'],scripts=len(registry['scripts']),cpp=cpp,classes=classes,native_pe=len(graph),imports=symbols['imports'],test_count=len(alltests),workflows=count,
             fixtures=len(inputs),images=sum(len(c.get('pixels',{})) for c in alltests),
             pixels=total,published=published,file_outputs=file_outputs,ancillary=ancillary,official_products=official,unique_pixel_references=len(references),
             second_control_workflows=paired,second_control_images=paired_images,second_control_pixels=paired_pixels,
             groups=dict(sorted(collections.Counter(c['kind'] for c in alltests).items())))
def seal(root):
    info=audit(root)
    (root/'release.json').write_text(json.dumps(info,indent=1,ensure_ascii=False)+'\n',encoding='utf8')
    return info
if __name__=='__main__':
    print(json.dumps(seal(Path(sys.argv[1]).resolve(strict=True)),indent=1))
