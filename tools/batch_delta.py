"""Describe a Windows result relative to the retained same-build Wine evidence.
Do not reuse evidence as a Windows pass, or alter the Linux reference verdict.
"""
def diagnostic(row):
    # Path names, timing and transient errors may differ across machines.
    # A shared category is only a triage aid, not a root cause assertion.
    failures={k:v for k,v in row.get('cpp',{}).items() if v!='PASS'}
    rasters={k:[v.get('status'),v.get('over'),v.get('special')] for k,v in row.get('pixels',{}).items()
             if v.get('status') not in ('EXACT','CLOSE')}
    details=row.get('details')
    if not isinstance(details,dict):details={}
    checks={k:[d.get('status'),d.get('errors')] for k,d in details.items()
            if k in ('upstream','cross') and isinstance(d,dict)}
    return dict(status=row['status'],exit=row.get('exit'),cpp=failures,rasters=rasters,
        classes=checks,keys=[d.get('key') for d in row.get('differences',[]) if isinstance(d,dict)],
        secondary=row.get('dem_pair',{}).get('status'))

def compare_batch(reference,observed):
    groups={k:[] for k in ('new_attention','changed_attention','repeated_attention','now_pass','skipped','missing')}
    groups['matching_passes']=0
    if set(observed)-reference.keys():raise ValueError('Unexpected Windows cases')
    for key,wine in sorted(reference.items()):
        actual=observed.get(key)
        if actual is None:
            groups['missing'].append(key)
        elif actual['status']=='SKIP':
            groups['skipped'].append(key)
        elif actual['status']=='PASS':
            if wine['status']=='PASS':groups['matching_passes']+=1
            else:groups['now_pass'].append(key)
        elif wine['status']=='PASS':
            groups['new_attention'].append(key)
        elif diagnostic(wine)!=diagnostic(actual):
            groups['changed_attention'].append(key)
        else:
            groups['repeated_attention'].append(key)
    return groups
