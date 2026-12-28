"""Bind complete control-network, detached binary and text comparisons to
the measured Linux inputs. Do not ship temporary paths or Linux run folders.
"""
import collections,os,re,sys,zipfile
from pathlib import Path
from layout import a,build,w,out
sys.path.insert(0,str(a/'tests'))
from package_identity import filehash
from inventory import signature
from output_capture import check
from file_networks import checked,published
import export_labels
from file_outputs import kind,canonical,details,same_bytes,payload

def prepare(plan,root,capture=None,networks=None):
    capture=capture or build/'products75'
    networks=networks or build/'network75'
    profile,files,lookup=check(plan,capture)
    meta,views=checked(plan,capture,networks)
    target=root/'validation/outputs.zip'
    refs={}
    unique=set()
    with zipfile.ZipFile(target,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=5)as z:
        def add(sha,body):
            if sha in unique:return
            entry=zipfile.ZipInfo(sha,(2000,1,1,0,0,0))
            z.writestr(entry,body,compress_type=zipfile.ZIP_DEFLATED,compresslevel=5)
            unique.add(sha)
        for key,row in sorted(files.items()):
            group=refs[key]={}
            for name,item in sorted(row['files'].items()):
                ref=group[name]=dict(sha256=item['sha256'],bytes=item['bytes'])
                mode=kind(name)
                if mode=='CNET':path,trial=views[key,name]
                elif mode=='TEXT':path=capture/key/name
                if mode!='BINARY':
                    if name in export_labels.LABELS:
                        companion=ref['companion']=export_labels.inspect(path)
                        if any(companion[k]!=v for k,v in item['companion'].items()):raise ValueError('Changed export '+name)
                    data=canonical(name,path.read_text(encoding='utf-8-sig'),out/'data',ref.get('companion'))
                    if (str(Path.home()).encode() in data or str(w).encode()in data or
                        re.search(rb'(?i)[a-z]:[/\\]users[/\\]',data)):raise ValueError('Path in reference '+key)
                    ref.update(details(data,mode))
                    if name=='checkLowCoverage.txt':
                        from file_outputs import serial_order
                        ref['order']=serial_order(path.read_text(encoding='utf-8-sig'))
                    add(ref['canonical'],data)
                public=lookup.get((key,name))
                if public:
                    entry=ref['public']=dict(source=public['key'],sha256=public['sha256'],bytes=public['bytes'])
                    if mode=='CNET':
                        add(public['sha256'],published(public))
                        entry['linux']=trial['public']
                    else:entry['linux']=same_bytes(entry,item)
    plan['file_references']=refs
    plan['file_profile']=dict(archive=filehash(target),reader=filehash(a/'tests/file_outputs.py'),
            labels=filehash(a/'tests/export_labels.py'),creator=filehash(Path(__file__)),inventory=signature(refs),capture=profile,networks=meta,
            scope='92 isolated Linux workflows. Network values in cnetbin2pvl order, user and write timestamps masked. '
                  'CSVs, XSDs, kernel databases and isisexport labels compare exactly after generation fields are verified or masked. '
                  'Other numeric text fields use 2e-8 relative or 1e-7 absolute, identifiers and integer fields exact. '
                  'Detached images and raw streams use size and SHA-256. Generic public .net comparisons use cnetdiff FIRST. '
                  'Other public products use whole-file SHA-256. Generic truth is supplementary.')
    return audit(plan,root)

def audit(plan,root):
    profile=plan['file_profile']
    refs=plan['file_references']
    archive=root/'validation/outputs.zip'
    if (filehash(archive)!=profile['archive'] or filehash(root/'tests/file_outputs.py')!=profile['reader']
        or filehash(root/'tests/file_network.py')!=profile['networks']['reader'] or filehash(Path(__file__))!=profile['creator']
        or filehash(root/'tests/export_labels.py')!=profile['labels'] or signature(refs)!=profile['inventory']):raise ValueError('Different file validation material')
    from output_capture import selection
    expected=selection(plan)
    if set(refs)!=set(expected):raise ValueError('Missing file checks')
    names=set()
    counts=collections.Counter()
    totals=collections.Counter()
    with zipfile.ZipFile(archive)as z:
        for key,group in refs.items():
            if sorted(group)!=expected[key][1]:raise ValueError('Incomplete file checks in '+key)
            for name,item in group.items():
                mode=kind(name)
                counts[mode]+=1
                if mode!='BINARY':
                    sha=item['canonical']
                    names.add(sha)
                    if any(item[k]!=v for k,v in details(payload(z,sha),mode).items()):raise ValueError('Different reference data')
                if name in export_labels.LABELS:
                    extra=item['companion']
                    export_labels.validate(name,extra)
                    if extra['image_sha256']!=expected[key][0]['pixels'][extra['name']]['sha256']:raise ValueError('Different exported image data')
                    totals['companions']+=1
                if mode=='CNET':totals.update(points=item['points'],measures=item['measures'])
                if 'public'in item:
                    totals['public']+=1
                    if mode=='CNET':
                        totals['cnetdiff']+=1
                        sha=item['public']['sha256']
                        names.add(sha)
                        if len(payload(z,sha))!=item['public']['bytes']:raise ValueError('Invalid public network')
        if set(z.namelist())!=names or len(z.namelist())!=len(names):raise ValueError('Unexpected file archive contents')
    if (counts!={'BINARY':40,'CNET':59,'TEXT':39}or totals['cnetdiff']!=43 or totals['public']!=90 or totals['companions']!=3):
        raise ValueError('Check file coverage')
    return dict(workflows=len(refs),outputs=sum(counts.values()),kinds=dict(counts),**totals)
