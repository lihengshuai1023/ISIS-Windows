"""Retrieve historical public binary NAIF kernels absent from the S3 mirror."""
from catalog import *
from runtime import copy
import re
def naif(folder,mission,kind,filename):
    if not re.fullmatch(r'[A-Za-z0-9_.-]+',filename) or not filename.endswith(('.bc','.bsp')):raise ValueError(filename)
    root='https://naif.jpl.nasa.gov/pub/naif/'
    if mission=='messenger':uri=root+'pds/data/mess-e_v_h-spice-6-v1.0/messsp_1000/data/'+kind+'/'+filename
    else:uri=root+folder+'/kernels/'+kind+'/'+filename
    dest=w/'assets'/mission/'kernels'/kind/filename
    dest.parent.mkdir(parents=True,exist_ok=True)
    if not dest.is_file():
        part=dest.with_suffix(dest.suffix+'.partial')
        command=['curl','--proto','=https','-fSLsS','--max-time','1200','--retry','3','--connect-timeout','23','-C','-',uri,'-o',part]
        subprocess.run(command,check=True)
        with part.open('rb') as src:
            if not src.read(8).startswith((b'DAF/SPK',b'DAF/CK',b'NAIF/DAF')):raise ValueError(filename)
        part.rename(dest)
    with dest.open('rb') as h:print(uri,dest.stat().st_size,hashlib.file_digest(h,'sha256').hexdigest(),flush=True)
    t=out/'data'/mission/'kernels'/kind/filename
    if not t.exists():copy(dest,t)
if __name__=='__main__':
    if '--mro' in sys.argv:
        naif('MRO','mro','spk','mro_psp6.bsp')
    if '--mdis' in sys.argv:
        names=['msgr_0706_v04.bc','msgr_mdis_sc040812_150430v1.bc','msgr_mdis_sc050727_100302_sub_v1.bc',
               'msgr_0607_v04.bc','msgr_0508_v04.bc','msgr_0801_v03.bc']
        with concurrent.futures.ThreadPoolExecutor(3) as pool:
            list(pool.map(lambda fn:naif('MESSENGER','messenger','ck',fn),names))
    if '--hirise' in sys.argv:
        naif('MRO','mro','spk','mro_psp7.bsp')
    if '--ctx' in sys.argv:
        naif('MRO','mro','spk','mro_psp1_ssd_mro110c.bsp')
