"""Run in the isolated ISIS port build directory. Linux control only."""
from pathlib import Path
import sys,os,json
from data import env
from layout import *
kit=repo/'dist/isis-windows-usb-3.0-preview/ISIS-Full-Test'
sys.path.insert(0,str(kit/'tests'))
from driver import process
from attitude_probe import retain
import threading,concurrent.futures,time
import shutil
folder=build/'prec123'
assert sys.argv[1] in ('fixed','stock')
trial=folder/sys.argv[1]
trial.mkdir()
work=trial/'run'
work.mkdir()
v=env()
v.update(ISISDATA=str(kit/'data'),SPICEROOT=str(kit/'data'),ALESPICEROOT=str(kit/'data'),ISIS_SAMPLES=str(kit/'samples'),ISIS_VALIDATION_FIXED_BIN=str(folder),ISIS_VALIDATION_DB=str(kit/'etc/SpiceQL/spiceqldb.hdf'),PROJ_DATA=str(linux/'share/proj'),GDAL_DATA=str(linux/'share/gdal'),OMP_NUM_THREADS='1',PYTHONNOUSERSITE='1')
for k in ('DISPLAY','WAYLAND_DISPLAY','PYTHONPATH','ISIS_PIXEL_REFERENCES','LD_PRELOAD'):v.pop(k,None)
plan=json.loads((kit/'tests/plan.json').read_bytes())
c=next(c for c in plan['cases'] if c['id']=='R-hijitter-default')
c.pop('dem_pair')
c['stable_warp']=True
if 'fixed' in sys.argv[1]:c['dem_oracle']=True
stop=threading.Event()
def watch():
 while not stop.wait(2):
    log=work/'print.prt'
    if not log.exists() or 'PITCHRATE' not in log.read_text(errors='ignore'):continue
    for f in [work/'matchMaster.cub',*work.glob('PSP*copy.files.lis*.cub')]:
        if not (trial/f.name).exists() and f.is_file():shutil.copyfile(f,trial/f.name)
    if len(list(trial.glob('PSP*copy.files.lis*.cub')))==3 and (trial/'matchMaster.cub').exists():return
print('start',trial)
with concurrent.futures.ThreadPoolExecutor(2) as pool:
 a1=pool.submit(retain,work,trial,stop)
 a2=pool.submit(watch)
 try:r=process(c,work,v,c['reference'],save=trial/'log',linux_replay=kit/'validation/pixels')
 finally:stop.set()
 print(a1.result(),a2.result())
(trial/'record.json').write_text(json.dumps(r,allow_nan=False))
print(r['status'],r.get('reason',''),r['seconds'])
