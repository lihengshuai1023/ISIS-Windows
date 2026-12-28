"""Dual Linux isisexport check of the distributed archive and the BSQ companion.
No Windows measurement participates in the creation of a scientific reference.
"""
from layout import *
import os,sys,shutil,subprocess,copy,zipfile,hashlib,tempfile
sys.path.insert(0,str(a/'tests'))
from inventory import signature
from package_identity import filehash

def capture(old,folder):
    import numpy as np
    from osgeo import gdal
    from text_capture import environment
    from checks import inspect_file
    from file_outputs import details,canonical
    import export_labels
    plan=json.loads((old/'tests/plan.json').read_bytes())
    case=next(c for c in plan['cases'] if c['id']=='S-export-cassis')
    archive=plan['file_references'][case['id']]['cassis.xml']
    folder.mkdir(parents=True,exist_ok=False)
    data={'controls':{},'programs':{k:filehash(linux/'bin'/k) for k in ('isisexport','tgocassis2isis')},
          'script':filehash(Path(__file__)),'plan':filehash(old/'tests/plan.json')}
    for mode,name in (('archive','TGOCaSSIS.tpl'),('bsq','TGOCaSSIS_BSQ.tpl')):
        tpl=old/'appdata/export'/name
        with tempfile.TemporaryDirectory(dir=w/'scratch')as tmp:
            cwd=Path(tmp)
            env=environment()
            env.update(HOME=tmp,PWD=tmp,TMP=tmp,TEMP=tmp,TMPDIR=tmp,TEMPORARY=tmp)
            for target,source in case['inputs'].items():
                shutil.copyfile(old/source.replace('@samples@','samples'),cwd/target)
            for step in case['steps']:
                cmd=[linux/'bin'/step[0],*[('template='+str(tpl)) if v.startswith('template=') else v for v in step[1:]]]
                subprocess.run(cmd,cwd=cwd,env=env,check=True,timeout=180)
            label=cwd/'cassis.xml'
            info=export_labels.inspect(label)
            assert info['image_sha256']==case['pixels']['cassis.cub']['sha256']
            body=canonical(label.name,label.read_text(encoding='utf-8-sig'),None,info)
            ref=dict(sha256=filehash(label),bytes=label.stat().st_size,companion=info,**details(body,'TEXT'))
            tags=inspect_file(label)
            if mode=='archive':
                assert ref['canonical']==archive['canonical'] and tags==case['reference']['files']['cassis.xml']
                assert info['status']=='LEGACY_REFERENCE'
            else:
                assert info['status']=='VERIFIED'
                def read(path,driver):
                    ds=gdal.OpenEx(str(path),gdal.OF_RASTER,allowed_drivers=[driver])
                    assert ds.RasterCount==1
                    return ds.ReadAsArray()
                raw=read(cwd/'image.cub','ISIS3')
                assert raw.shape==(218,64) and np.array_equal(raw,read(label,'PDS4')) and np.array_equal(raw,read(cwd/'cassis.cub','ISIS3'))
            (folder/mode).write_bytes(body)
            data['controls'][mode]=dict(sha256=filehash(tpl),reference=ref,tags=tags)
            print(mode,ref['canonical'],info['declared'],info['declared_samples'],info['declared_lines'],flush=True)
    (folder/'control.json').write_text(json.dumps(data,indent=1)+'\n',encoding='utf8')

def attach(old,new,plan,folder):
    import file_references
    from export_labels import validate
    info=json.loads((folder/'control.json').read_bytes())
    assert info['plan']==filehash(old/'tests/plan.json') and info['script']==filehash(Path(__file__))
    oldcase=next(c for c in plan['cases'] if c['id']=='S-export-cassis')
    refs=plan['file_references']
    previous=refs[oldcase['id']]['cassis.xml']
    original=info['controls']['archive']
    updated=info['controls']['bsq']
    nxt=updated['reference']
    assert original['reference']['canonical']==previous['canonical']==filehash(folder/'archive')
    assert original['tags']==oldcase['reference']['files']['cassis.xml']
    for mode,name in [('archive','TGOCaSSIS.tpl'),('bsq','TGOCaSSIS_BSQ.tpl')]:
        assert filehash(new/'appdata/export'/name)==info['controls'][mode]['sha256']
    assert filehash(folder/'bsq')==nxt['canonical']
    assert nxt['companion']['image_sha256']==previous['companion']['image_sha256']==oldcase['pixels']['cassis.cub']['sha256']
    validate('cassis.xml',nxt['companion'])
    assert nxt['companion']['status']=='VERIFIED'
    refs[oldcase['id']]['cassis.xml']=nxt
    oldcase['reference']['files']['cassis.xml']=updated['tags']
    # Keep the unmodified Linux XML alongside the new Linux control.
    for name in ['archive','bsq','control.json']:
        shutil.copyfile(folder/name,new/'tests'/('cassis-linux-'+name))
    plan['cassis_named']=True
    plan['cassis_linux_controls']=filehash(folder/'control.json')
    target=new/'validation/outputs.zip'
    with zipfile.ZipFile(old/'validation/outputs.zip')as src,zipfile.ZipFile(target,'x',zipfile.ZIP_DEFLATED)as out:
        for key in src.namelist():
            if key!=previous['canonical']:out.writestr(key,src.read(key))
        out.write(folder/'bsq',nxt['canonical'])
    plan['file_profile'].update(archive=filehash(target),inventory=signature(refs),
        reader=filehash(new/'tests/file_outputs.py'),labels=filehash(new/'tests/export_labels.py'),
        cassis_linux=info['script'])
    plan['file_profile']['scope']+=' S-export-cassis uses the Linux BSQ XML. Both Linux controls and original tags are in tests/cassis-linux-*.'
    return file_references.audit(plan,new)

if __name__=='__main__':
    capture(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve())
