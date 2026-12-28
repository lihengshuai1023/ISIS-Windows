"""Supplemental public ISIS mission data required by the packaged upstream C++ tests."""
from layout import *
from catalog import download,listing,fetch
from stage import update
import argparse,hashlib,shutil
assets={
 'base/dems/Vesta_Dawn_HAMO_DTM_DLR_Global_48ppd.cub': 'Dawn Vesta surface listed in the public system DEM database',
 'base/dems/kernels.0007.db': 'USGS system defaults for Mars, Moon, Ceres, Mercury and Vesta',
 'lro/kernels/sclk/lro_clkcor_2021159_v00.tsc': 'ObservationPair, lunar clock for ISD camera construction',
 'near/kernels/sclk/near_171.tsc': 'Near MSI clock for ISD camera construction',
 'osirisrex/kernels/dsk/bennu_g_00880mm_alt_obj_0000n00000_v020.bds': 'FunctionalTestsCam2cam, OSIRIS-REx shape',
 'mro/kernels/ck/mro_crm_psp_061108_061130.bc': 'FunctionalTestsKerneldbgen, CRISM pointing',
}
clocks={
  "osirisrex/kernels/sclk/orx_sclkscet_00093.tsc": {
    "url": "https://naif.jpl.nasa.gov/pub/naif/pds/pds4/orex/orex_spice/spice_kernels/sclk/orx_sclkscet_00093.tsc",
    "sha256": "28caef0ad0133ebe084c8bf5ec887fbe1012a806b5acf4ee55035b9835d2551b",
    "bytes": 22598,
    "reason": "Cam2cam, OSIRIS-REx clock"
  },
  "osirisrex/kernels/sclk/orx_sclkscet_00074.tsc": {
    "url": "https://naif.jpl.nasa.gov/pub/naif/pds/pds4/orex/orex_spice/spice_kernels/sclk/orx_sclkscet_00074.tsc",
    "sha256": "c4aaa313240ef50499b1dd4ab624fa0913f04395c54a6f8a1ce57edf1702cb14",
    "bytes": 17492,
    "reason": "OSIRIS-REx navcam clock"
  },
  "tgo/kernels/sclk/em16_tgo_step_20250407.tsc": {
    "url": "https://spiftp.esac.esa.int/data/SPICE/ExoMars2016/kernels/sclk/em16_tgo_step_20250407.tsc",
    "sha256": "7c4ce88e1fbe34d2aae119eb6310b43d612d0b3020d42069a18c06578da71c81",
    "bytes": 37675,
    "reason": "ExoMars TGO footprint clock"
  }
}
def collect(kit):
    logs={}
    for name in sorted(assets.keys() | clocks.keys()):
        if '..' in name or name.startswith('/'):raise ValueError(name)
        if name in clocks:
            item=clocks[name]
            path=w/'assets'/name
            if not path.exists():fetch(item['url'],path)
            if path.stat().st_size!=item['bytes'] or not path.read_bytes().startswith(b'KPL/SCLK'):
                raise ValueError(path)
            sha=hashlib.sha256(path.read_bytes()).hexdigest()
            if sha!=item['sha256']:raise ValueError(path)
        else:
            item=listing('base/dems/' if name.startswith('base/dems/') else name)[name]
            sha=download((name,item))
            item=dict(**item,sha256=sha,reason=assets[name])
        copy=kit/'data'/name
        copy.parent.mkdir(parents=True,exist_ok=True)
        if not copy.exists():shutil.copyfile(w/'assets'/name,copy)
        with copy.open('rb')as f:
            if hashlib.file_digest(f,'sha256').hexdigest()!=sha:raise ValueError(copy)
        logs[name]=item
    update(kit/'validation/cpp-missions.json',json.dumps(logs,indent=1)+'\n')
    print('Additional public mission files',len(logs),sum(x['bytes'] for x in logs.values()),'bytes',flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('kit',type=Path)
    collect(p.parse_args().kit.resolve(strict=True))
