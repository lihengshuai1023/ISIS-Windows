"""Read reports offline. No code on the removable disk is run on the Linux side."""
from pathlib import Path
import argparse,collections,sys,json,re,hashlib
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tests'))
from inventory import inventory,readplan,signature,pixel_summary,pixel_consistency
from comparison import compare

def readrun(path,plan,expected_hash,release=None,preflight=None,public=None,kit=None):
    meta=json.loads((path/'run.json').read_bytes())
    check=[]
    cases={c['id']:c for c in inventory(plan)}
    selected=meta.get('tests',[])
    if meta.get('plan_sha256')!=expected_hash:check.append('Plan does not match this package')
    if release and meta.get('release')!=release:check.append('Build ID does not match this package')
    if not meta.get('finished'):check.append('The run stopped before completion')
    if meta.get('id')!=path.name:check.append('Unexpected run ID')
    if len(set(selected))!=len(selected) or set(selected)-cases.keys():check.append('Invalid case list')
    if meta.get('selected')!=len(selected):check.append('Inconsistent selection count')
    if len(cases)!=meta.get('total'):check.append('Unexpected test inventory')
    records={}
    log=path/'results.jsonl'
    if log.exists():
        if log.stat().st_size>512*2**20:raise ValueError('Oversize report')
        # A power loss can leave a multi-byte character cut in half. Decode
        # inside the per-line exception boundary to retain the earlier records.
        selected_keys=set(selected)
        with log.open('rb') as fp:
            for line,src in enumerate(fp,1):
                try:
                    item=json.loads(src.decode('utf8'))
                    key=item['id']
                    sig=item.pop('digest',None)
                    if sig!=signature(item):
                        check.append('Damaged record '+key)
                        continue
                    if key in records or key not in selected_keys or key not in cases:
                        check.append('Unexpected or repeated record '+key)
                        continue
                    ref=cases[key]
                    if item['app']!=ref['app'] or item['kind']!=ref['kind']:
                        check.append('Type mismatch '+key)
                        continue
                    if item.get('status') not in ('PASS','SKIP','REVIEW','FAIL'):
                        check.append('Invalid status '+key)
                        continue
                    if item['status']=='SKIP' and (not meta.get('offline') or item['kind']!='network'):
                        check.append('Unexpected skip '+key)
                        continue
                    if plan.get('isolate_crashes') and ref['kind']=='upstream-cpp':
                        from crash_diagnostics import validate as check_diagnostics
                        check_diagnostics(ref,item,path/'logs')
                    if item['status'] in ('PASS','REVIEW'):
                        diffs=None
                        from field_checks import verify as verify_fields
                        verify_fields(plan,item)
                        if key=='CHECK-bindings' and plan.get('binding_checks'):
                            from binding_trials import validate as check_bindings
                            check_bindings(item['details']['native'])
                        if key=='CHECK-download' and plan.get('download_filters'):
                            from download_trials import validate as check_download
                            check_download(item['details']['filters'],plan.get('download_api',False))
                        if key in ('CHECK-jpeg','CHECK-equalizer'):
                            from image_exercises import validate as check_images
                            check_images(plan,item)
                        if key=='CHECK-filesystem':
                            from optional_io import validate as validate_options
                            validate_options(plan,item)
                        if key=='CHECK-export-guard':
                            if plan.get('optional_io') and (item['details'].get('data_aliases')!=3 or item['details'].get('metadata')!=True):
                                raise ValueError('Missing export metadata checks')
                            from cassis_bsq import validate as validate_export
                            validate_export(plan,item)
                        if ref['kind']=='interface':
                            from form_checks import validate as validate_form
                            validate_form(plan,item)
                        if ref['kind']=='object-test':
                            from class_trials import verify as class_verify
                            class_verify(ref,item)
                        if ref['kind']=='upstream-cpp':
                            from cpp_records import verify as cpp_verify
                            cpp_verify(ref,item)
                            import watchdog
                            watchdog.validate(plan,item,path)
                        if 'reference' in ref:
                            count,diffs=compare(ref['reference'],item.get('observed'))
                            if pixel_consistency(ref.get('pixels',{}),item.get('pixels',{})):diffs.append('pixels')
                            from paired import verify
                            if verify(ref,item,diffs) and not diffs:diffs.append('second Linux reference')
                            from public_images import validate
                            validate(ref,item,plan.get('published',{}).get(key,{}))
                            from official_report import validate as validate_messages
                            validate_messages(plan,item)
                            from public_text import validate as validate_text
                            validate_text(plan.get('text_products',{}).get(key,{}),item)
                            from numerical_report import validate as validate_numerics
                            validate_numerics(plan,key,item)
                            from file_outputs import validate as validate_files
                            if validate_files(plan.get('file_references',{}).get(key,{}),item):diffs.append('Output files')
                            if key=='S-CTX-P01-chain':
                                from ctx_check import verify as ctx_verify
                                if ctx_verify(plan,item):diffs.append('CTX radiometry')
                            if 'ck_table' in ref and item.get('details')!=ref['ck_table']:diffs.append('MRO CK coverage')
                        if key in plan['ground']:
                            count,diffs=compare(plan['ground'][key],item.get('ground'))
                        if diffs is not None and item.get('field_check',{}).get('rejected'):
                            diffs.append('Independent field check')
                        if diffs is not None and bool(diffs)!=(item['status']=='REVIEW'):
                            check.append('Local comparison disagrees '+key)
                            continue
                    records[key]=item
                except Exception as exc:check.append(f'Invalid line {line} ({type(exc).__name__})')
    pending=sorted(set(selected)-records.keys())
    unselected=sorted(cases.keys()-set(selected))
    missing=sorted(cases.keys()-records.keys())
    if pending:check.append(f'{len(pending)} selected cases have no report')
    counts=collections.Counter(r['status'] for r in records.values())
    historical=dict(counts)
    if dict(counts)!=meta.get('historical_counts' if 'baseline_ids' in plan else 'counts') or len(records)!=meta.get('completed'):check.append('Incomplete or inconsistent totals')
    focused=bool(plan.get('warp_review')) and set(selected)==set(plan['warp_review']['ids'])
    if unselected and not focused:check.append(f'{len(unselected)} package cases were not selected')
    if focused and (meta.get('full') or meta.get('reused') or meta.get('warp_default')!='extended'):
        check.append('Expected a fresh 29-case run using the library default')
    reused=meta.get('reused_ids',[])
    if len(set(reused))!=len(reused) or any(records.get(key,{}).get('status')!='PASS' for key in reused):
        check.append('Invalid reused case inventory')
    if 'reused_ids' in meta and meta.get('reused',0)!=len(reused):check.append('Inconsistent reuse total')
    pixels=pixel_summary(records.values())
    if pixels!=meta.get('pixels',pixels):check.append('Inconsistent pixel counts')
    from cpp_records import summary as cpp_summary
    cpp=cpp_summary(plan,records.values())
    if cpp and meta.get('cpp')!=cpp:check.append('Inconsistent C++ totals')
    extra={}
    if plan.get('diagnosis') and meta.get('finished') and set(selected).intersection(
            set(plan['review_ids'])|set(plan.get('warp_review',{}).get('controls',{}))):
        from diagnosis import evaluate
        extra,sheet=evaluate(plan,records.values())
        if 'science_checks' in plan['diagnosis']:
            from science_review import TESTS,verify_control
            for key in TESTS.keys() & records.keys() & extra['rows'].keys():
                if extra['rows'][key]['control']=='MATCH':
                    try:verify_control(plan,records[key],path/'logs')
                    except (ValueError,OSError,TypeError,KeyError) as err:
                        check.append('Incomplete supplementary GoogleTest for '+key+': '+str(err)[:120])
        file=path/'diagnosis.tsv'
        if (not file.is_file() or file.is_symlink() or file.stat().st_size!=len(sheet) or
                file.read_bytes()!=sheet or meta.get('diagnosis')!=extra):
            check.append('Diagnostic controls or table do not agree with the journal')
    from application_report import check as check_commands
    if meta.get('finished') and not check_commands(path,plan,records.values(),meta.get('command_report')):
        check.append('Per-command results do not match the journal')
    from public_images import check as check_published
    if meta.get('finished') and not check_published(path,plan,records.values(),meta.get('public_images')):
        check.append('Published image table does not match the journal')
    from official_report import check as check_official
    if meta.get('finished') and not check_official(path,plan,records.values(),meta.get('official_files')):
        check.append('Official file ledger differs from the journal')
    from public_text import check as check_text
    if meta.get('finished') and not check_text(path,plan,records.values(),meta.get('public_text')):
        check.append('Additional public text results differ from the journal')
    from help_parameters import check as check_parameters
    if meta.get('finished') and not check_parameters(path,plan,records.values(),meta.get('help_parameters')):
        check.append('Inconsistent parameter help checks')
    from form_checks import check as check_forms
    if meta.get('finished') and not check_forms(path,plan,records.values(),meta.get('forms')):
        check.append('Inconsistent parameter form checks')
    from numerical_report import check as check_numerics
    if meta.get('finished') and not check_numerics(path,plan,records.values(),meta.get('numerics')):
        check.append('Numerical diagnostics do not match the journal')
    from retest_report import check as check_retest
    if meta.get('finished') and not check_retest(path,plan,records.values(),meta.get('retest')):
        check.append('Hardware retest table does not match the journal')
    from file_outputs import check as check_files
    if meta.get('finished') and not check_files(path,plan,records.values(),meta.get('file_outputs')):
        check.append('Output file table does not match the journal')
    current={}
    if 'baseline_ids' in plan and meta.get('finished') and not pending:
        from current_baseline import evaluate as acceptance
        if not kit or meta.get('moc_edge_default') is not True:
            check.append('Missing original release or MOC default')
        else:
            current,tsv=acceptance(kit,plan,selected,records.values(),path,deep=True)
            table=path/'baseline.tsv'
            if (meta.get('baseline')!=current or meta.get('counts')!=current['counts'] or
                    not table.is_file() or table.is_symlink() or table.stat().st_size!=len(tsv)
                    or table.read_bytes()!=tsv):
                check.append('Updated baseline results differ from the signed journal or returned images')
            counts=current['counts']
            if set(plan['moc_default']).intersection(reused):
                check.append('Unexpected MOC result reuse')
    revised=current.get('revised',{})
    groups=collections.defaultdict(collections.Counter)
    evaluated=set()
    launch=set()
    issues=[]
    for key,r in sorted(records.items()):
        decision=revised.get(key,r)
        groups[r['kind']][decision['status']]+=1
        if decision['status']!='PASS':
            issues.append(dict(id=key,status=decision['status'],reason=decision.get('note',r.get('reason','')),detail=r.get('detail','')[-700:],differences=r.get('differences',[])[:4]))
        else:
            if key.startswith('CLI-'):launch.add(r['app'])
            if key in plan['ground']:evaluated.update(['campt','spiceinit'])
            if key=='WEB-loopback':evaluated.add('spiceserver')
            if r['kind']!='negative':evaluated.update(a[0] for a in cases[key].get('steps',[]) if a[0] in plan['apps'])
    delta={}
    if preflight is not None:
        from batch_delta import compare_batch
        if set(preflight)!=set(cases):raise ValueError('Development evidence differs from the plan')
        delta=compare_batch(preflight,records)
    from navigation_report import analyze,check as check_navigation
    navigation=analyze(plan,records)
    if plan.get('navigation_report') and meta.get('finished') and not check_navigation(path,navigation,meta.get('navigation')):
        check.append('SPICE step table does not match the journal')
    external={}
    if public is not None:
        from public_control import compare_run,totals,compare_isis
        if public.get('build')!=release or public.get('plan_sha256')!=expected_hash:
            raise ValueError('Diagnostic references belong to another release')
        results=compare_run(public,records)
        external=dict(summary=totals(public['entries'],results),details=results,isis=compare_isis(public,records))
    from pair_control import relations
    from class_dates import KEY as date_key,analyze as check_date
    confirmed=check_date(kit,records)
    note=records.get(date_key,{}).get('details',{}).get('date_only')
    if kit and note is not None and note!=confirmed:check.append('Invalid XML date explanation')
    terrain={}
    if plan.get('terrain_controls') and meta.get('finished'):
        from terrain_review import IDS,assess
        import csv,io
        summary=collections.Counter()
        content=io.StringIO(newline='')
        writer=csv.writer(content,delimiter='\t',lineterminator='\r\n')
        writer.writerow(['用例','原标准','独立核验','说明'])
        for key in IDS:
            if key not in selected:continue
            row=records.get(key,{})
            try:
                if not kit:raise ValueError('需要本机原始发行包')
                message=assess(kit,plan,cases[key],row,path/'logs')
                outcome='MATCH'
            except Exception as err:
                outcome='CHECK'
                message=type(err).__name__+' '+str(err)[:240]
            terrain[key]=dict(status=outcome,detail=message)
            writer.writerow([key,row.get('status','NOT_RUN'),outcome,message])
            summary[outcome]+=1
        if terrain:
            expected=content.getvalue().encode('utf-8-sig')
            item=path/'terrain.tsv'
            if (dict(summary)!=meta.get('terrain') or not item.is_file() or item.is_symlink() or
                    item.stat().st_size!=len(expected) or item.read_bytes()!=expected):
                check.append('Terrain or memory controls disagree with the journal or original logs')
    totals29={}
    if 'warp_review' in plan and meta.get('finished'):
        from warp_review import report
        totals29,table29=report(plan,selected,records.values(),path,extra.get('rows',{}),terrain,deep=True)
        item=path/'review-29.tsv'
        if (totals29!=meta.get('review29',{}) or (totals29 and
                (not item.is_file() or item.is_symlink() or item.read_bytes()!=table29))):
            check.append('Review table disagrees with the returned mode-specific images or logs')
    return dict(terrain=terrain,pds4_modification_date=confirmed,help_parameters=meta.get('help_parameters'),forms=meta.get('forms'),numerics=meta.get('numerics'),official_files=meta.get('official_files'),public_text=meta.get('public_text'),file_outputs=meta.get('file_outputs'),public_images=meta.get('public_images'),public_comparison=external,navigation=navigation,raster_baselines=relations(plan,records),preflight_comparison=delta,id=path.name,release=meta.get('release'),platform=meta.get('platform'),
        total=len(cases),reported=len(records),selected=len(selected),counts=dict(counts),consistency=check,missing=missing,retest=meta.get('retest'),
        review29=totals29,focused29=focused,baseline=current,historical_counts=historical,
        pending=pending,unselected=unselected,offline=meta.get('offline'),finished=meta.get('finished'),
        resumed_from=meta.get('resumed_from'),reused_ids=reused,
        dem_pairs={k:[r.get('original_status'),r['dem_pair']['status']] for k,r in records.items() if 'dem_pair' in r},
        groups=dict(groups),cpp=cpp,pixels=pixels,launched=len(launch),science_apps=len(evaluated),issues=issues,
        without_science_run=sorted(set(plan['apps'])-evaluated))
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('kit',type=Path)
    p.add_argument('--results',type=Path)
    p.add_argument('--run')
    p.add_argument('--json',action='store_true')
    p.add_argument('--wine',action='store_true')
    args=p.parse_args()
    plan,digest=readplan(args.kit)
    release=args.kit/'release.json'
    tag=json.loads(release.read_bytes())['id'] if release.exists() else None
    base=args.results or args.kit/'results'
    latest=base/'LATEST.txt'
    if not args.run and not latest.is_file():
        print('No run detected. Inspect results/launcher-errors.log and run Run-All.cmd.');return 2
    key=args.run or latest.read_text().strip()
    if not re.fullmatch('[0-9]{8}-[0-9]{6}Z-[a-f0-9]{8}',key):raise ValueError('Invalid run name')
    result=readrun(base/key,plan,digest,tag,kit=args.kit)
    if not args.wine and not str(result['platform']).startswith('Windows '):
        result['consistency'].append('No native Windows boot evidence for this run')
    if args.json:print(json.dumps(result,ensure_ascii=False,indent=2))
    else:
        print(key,result['platform'],result['reported'],'of',result['total'],result['counts'])
        print('Launch checks',result['launched'],'science workflows cover',result['science_apps'],'apps')
        print('Raster checks',result['pixels'])
        from navigation_report import brief
        for line in brief(result['navigation']):print(line)
        if result['cpp']:
            cpp=result['cpp']
            print('C++ results',cpp['counts'],'pending',len(cpp['pending']),'disabled',len(cpp['disabled']))
            print('Compared with Linux',len(cpp['differences']),'status differences')
        for k,v in result['groups'].items():print(' ',k,dict(v))
        for warning in result['consistency']:print('WARNING',warning)
        from class_dates import brief as date_summary
        for line in date_summary(result['pds4_modification_date']):print(line)
        for r in result['issues']:print(r['status'],r['id'],r['reason'][:160])
        for key in result['pending']:print('NOT RUN',key)
        if result['unselected']:print('Not selected:',len(result['unselected']),'(full list available with --json)')
    if result['consistency']:return 2
    return int(bool(result['issues']))
if __name__=='__main__':sys.exit(main())
