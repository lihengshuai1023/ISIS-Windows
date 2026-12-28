"""Supplementary flight arcs for the C++ tests. Use the same kernel data in the CLI."""
import argparse,hashlib,re,shutil,subprocess,tempfile
from data import env
from layout import *
from catalog import download,fetch
from stage import update

def digest(file):
    with file.open('rb') as h:return hashlib.file_digest(h,'sha256').hexdigest()

def install_one(kit,name,meta):
    if not re.fullmatch(r'[a-z0-9]+/(?:kernels/[a-z]+|dems)/[-a-zA-Z0-9_.]+',name) or '..' in name:raise ValueError(name)
    src=w/'assets'/name
    dest=kit/'data'/name
    if dest.is_file() and dest.stat().st_size==meta['bytes'] and digest(dest)==meta['sha256']:return
    if 'url' in meta:
        if not src.exists():fetch(meta['url'],src,900)
        with src.open('rb') as h:
            if not h.read(8).startswith((b'DAF/SPK',b'DAF/CK',b'KPL/PCK')):raise ValueError(name)
    elif not src.exists():download((name,meta))
    if src.stat().st_size!=meta['bytes'] or digest(src)!=meta['sha256']:raise ValueError('Unexpected download '+name)
    dest.parent.mkdir(exist_ok=True,parents=True)
    if not dest.exists():shutil.copyfile(src,dest)
    if digest(dest)!=meta['sha256']:raise ValueError('Unexpected mission file '+name)

def assemble(kit):
    assets=json.loads((a/'tools/qa-orbits.json').read_bytes())
    for name,meta in assets.items():install_one(kit,name,meta)
    catalogs={}
    # Limit the DB to files actually included. Retain the JPL improved
    # reconstruction in preference to the older psp6 release, as required
    # by the KernelDb.SystemKernels fixture.
    sources=[
        ('mro','ck','mro_sc_*.bc','kernels.0002.db','MRO_SCLKSCET.00105.65536.tsc'),
        ('mro','ck','mro_crm_psp_*.bc','crism_kernels.0001.db','MRO_SCLKSCET.00105.65536.tsc'),
        ('mro','spk','mro_psp*.bsp','kernels.0002.db',None),
        ('mgs','spk','mgs_*.bsp','kernels.0002.db',None),
        ('cassini','ck','*ra.bc','kernels.0001.db','cas00172.tsc'),
        ('cassini','spk','*R_SCPSE_*.bsp','kernels.0001.db',None),
        ('osirisrex','ck','orx_sc_rel_*.bc','kernels.0001.db','orx_sclkscet_00093.tsc'),
        # orx_struct_v04.bsp is an instrument offset, not the spacecraft orbit.
        ('osirisrex','spk','(orx_1?????_*.bsp,orx_2?????_*.bsp)','kernels.0001.db',None),
        ('lro','ck','lrolc_*.bc','lroc_kernels.0002.db','lro_clkcor_2026307_v00.tsc'),
        ('lro','ck','(lrosc_*.bc,moc42r_*.bc)','moc_kernels.0002.db','lro_clkcor_2026307_v00.tsc'),
        ('lro','spk','*.bsp','kernels.0002.db',None),
        ('tgo','ck','em16_tgo_cassis_*.bc','cassis_kernels.0001.db','em16_tgo_step_20250407.tsc'),
        ('tgo','ck','em16_tgo_sc_*.bc','tgo_kernels.0001.db','em16_tgo_step_20250407.tsc'),
        ('tgo','spk','em16_tgo_*.bsp','kernels.0001.db',None)]
    folder=kit/'data'
    base=dict(env(),ISISDATA=str(folder),SPICEROOT=str(folder),ALESPICEROOT=str(folder))
    with tempfile.TemporaryDirectory(dir=build,prefix='catalog-') as d:
        tmp=Path(d)
        for i,(mission,kind,mask,name,sclk) in enumerate(sources):
            rel=f'{mission}/kernels/{kind}'
            destination=folder/rel/name
            path=tmp/(str(i)+'.db')
            args=['kerneldbgen','to='+str(path),'type='+kind,'recondir=$'+rel,'reconfilter='+mask,
                  'lsk=$base/kernels/lsk/naif0012.tls']
            if sclk:args+=['sclk=$'+mission+'/kernels/sclk/'+sclk]
            if mask.startswith('mro_crm'):args+=['extra=$mro/kernels/fk/mro_v15.tf','level=INTERVAL']
            if mission=='tgo' and kind=='ck':args+=['extra=$tgo/kernels/fk/em16_tgo_v24.tf']
            job=subprocess.run(args,cwd=tmp,env=base,capture_output=True,timeout=900)
            if job.returncode:raise RuntimeError((args,job.stderr.decode()[-1000:],job.stdout.decode()[-700:]))
            text=path.read_text().replace(str(folder/mission),'$'+mission)
            if '/home/' in text or 'Group = Selection' not in text:raise ValueError('Unusable catalog '+name)
            if mission=='mro' and kind=='spk':
                text,n=re.subn(r'(?ms)^  Group = Selection\n(?:(?!^  End_Group).)*?File = \$mro/kernels/spk/mro_psp6\.bsp\n(?:(?!^  End_Group).)*?^  End_Group\n','',text)
                if n!=1 or 'mro_psp6_ssd_mro110c.bsp' not in text:raise ValueError('Check JPL orbit precedence')
            used=sorted(re.findall(r'File\s*=\s*[$]([\w./-]+)',re.sub(r'-\r?\n\s*','',text)))
            candidates=sorted(p.relative_to(folder).as_posix() for pattern in mask.strip('()').split(',') for p in (folder/rel).glob(pattern) if p.name!='mro_psp6.bsp')
            if sorted(set(used))!=candidates:raise ValueError((used,candidates))
            if destination.exists() and re.sub('RunTime = .*','',destination.read_text())==re.sub('RunTime = .*','',text):
                text=destination.read_text()
            else:
                path.write_text(text)
                path.replace(destination)
            key=destination.relative_to(folder).as_posix()
            catalogs[key]=dict(sha256=digest(destination),bytes=destination.stat().st_size,inputs=candidates)
            print(key,len(candidates),'arcs',flush=True)
    update(kit/'validation/cpp-orbits.json',json.dumps(dict(assets=assets,catalogs=catalogs),indent=1)+'\n')

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('kit',type=Path)
    assemble(p.parse_args().kit.resolve(strict=True))
