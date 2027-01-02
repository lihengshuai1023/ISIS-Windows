"""Reuse only verified passes from the same portable build and native platform."""
import json,re
from inventory import signature,pixel_consistency
from comparison import compare

def previous(directory,machine,selected,meta,plan):
    name=(directory/'LATEST.txt').read_text(encoding='ascii').strip()
    if not re.fullmatch(r'\d{8}-\d{6}Z-[a-f0-9]{8}',name):raise ValueError('Bad LATEST.txt')
    root=directory/name
    obj=json.loads((root/'run.json').read_bytes())
    if obj['id']!=name or obj['platform']!=machine:raise ValueError('Previous run is from a different system')
    # A plain double click on Resume-Test.cmd must preserve a prior offline choice.
    # Never turn network access on implicitly after an offline run.
    if obj.get('offline') is True:meta['offline']=True
    for key in ('release','plan_sha256','offline','headless','tests','total'):
        if obj.get(key)!=meta[key]:raise ValueError('Previous run differs in '+key)
    ids={c['id']:c for c in selected}
    rows={}
    journal=root/'results.jsonl'
    if journal.exists():
        if journal.stat().st_size>512*2**20:raise ValueError('Oversize previous results')
        with journal.open('rb') as f:
            for line in f:
                try:
                    r=json.loads(line)
                    if r.get('status')!='PASS' or r.pop('digest')!=signature(r):continue
                    key=r['id']
                    if key in plan.get('warp_review',{}).get('ids',[]) or key in plan.get('baseline_ids',[]):continue
                    if 'science_checks' in plan.get('diagnosis',{}):
                        from class_dates import KEY
                        from science_review import TESTS
                        # Capture a fresh clock window and supplemental logs in
                        # this batch. No indirect references to an older run.
                        if key==KEY or key in TESTS:continue
                    if 'terrain_controls' in plan:
                        from terrain_review import IDS
                        if key in IDS:continue
                    c=ids[key]
                    if c['kind']!=r['kind'] or c['app']!=r['app']:continue
                    from field_checks import verify as verify_fields
                    verify_fields(plan,r)
                    if key=='CHECK-bindings' and plan.get('binding_checks'):
                        from binding_trials import validate as check_bindings
                        check_bindings(r['details']['native'])
                    if key=='CHECK-download' and plan.get('download_filters'):
                        from download_trials import validate as check_download
                        check_download(r['details']['filters'],plan.get('download_api',False))
                    if key in ('CHECK-jpeg','CHECK-equalizer'):
                        from image_exercises import validate as check_images
                        check_images(plan,r)
                    if key=='CHECK-filesystem':
                        from optional_io import validate as validate_options
                        validate_options(plan,r)
                    if key=='CHECK-export-guard':
                        if plan.get('optional_io') and (r['details'].get('data_aliases')!=3 or r['details'].get('metadata')!=True):
                            raise ValueError('Missing export metadata checks')
                        from cassis_bsq import validate as validate_export
                        validate_export(plan,r)
                    if c['kind']=='interface':
                        from form_checks import validate as validate_form
                        validate_form(plan,r)
                    if c['kind']=='object-test':
                        from class_trials import verify as class_verify
                        class_verify(c,r)
                    if c['kind']=='upstream-cpp':
                        from cpp_records import verify as cpp_verify
                        cpp_verify(c,r)
                        import watchdog
                        watchdog.validate(plan,r,root)
                    if 'reference' in c:
                        if compare(c['reference'],r['observed'])[1]:continue
                        if pixel_consistency(c.get('pixels',{}),r.get('pixels',{})):continue
                        from paired import verify
                        if verify(c,r,[]):continue
                        from public_images import validate
                        validate(c,r,plan.get('published',{}).get(key,{}))
                        from official_report import validate as validate_messages
                        validate_messages(plan,r)
                        from public_text import validate as validate_text
                        validate_text(plan.get('text_products',{}).get(key,{}),r)
                        from numerical_report import validate as validate_numerics
                        validate_numerics(plan,key,r)
                        from file_outputs import validate as validate_files
                        if validate_files(plan.get('file_references',{}).get(key,{}),r):continue
                        if key=='S-CTX-P01-chain':
                            from ctx_check import verify as ctx_verify
                            if ctx_verify(plan,r):continue
                        if 'ck_table' in c and r.get('details')!=c['ck_table']:continue
                    if key in plan['ground'] and compare(plan['ground'][key],r.get('ground'))[1]:continue
                    rows[key]=r
                except (OSError,ValueError,TypeError,KeyError,AttributeError):
                    # Power loss can leave a partial record. Execute it again.
                    continue
    return name,rows
