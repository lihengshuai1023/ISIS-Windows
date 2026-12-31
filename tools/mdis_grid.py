"""Streaming, full image first-hit audit for the MDIS footprint test.

Provide the original and revised Windows and revised Linux sight lines
from diagnostic_probe's limb mode, one row per centre in image order.
The selection is deliberately different from the limb and random samples.
"""
from pathlib import Path
import argparse,csv,json,math,struct
from osgeo import gdal
from visibility_audit import digest,point,require,solve

N=1024
LABELS=('previous','wine','linux')

def records(path):
    count=0
    with path.open('r',encoding='ascii') as file:
        for count,line in enumerate(file,1):
            row=list(map(float,line.split()))
            require(row[:2]==[1+(count-1)%N,1+(count-1)//N] and row[2] in (0,1) and
                    len(row)==9+3*row[2] and all(map(math.isfinite,row)),'Invalid pixel location or ray')
            yield row
    require(count==N*N,'Incomplete image')

def trace(kit,linux,folder):
    folder.mkdir(parents=True,exist_ok=False)
    meta=json.loads((kit/'tests/plan.json').read_bytes())['diagnosis']['limb']
    dem=kit/meta['data']
    gdal.UseExceptions()
    require(digest(dem)==meta['dem_sha256'],'Changed DEM')
    print('Tracing full MDIS frame',flush=True)
    solution=solve(gdal.Open(str(dem)),records(linux),folder,stream=True)
    origin=dict(dem=meta['dem_sha256'],linux=digest(linux),distances=digest(solution),
                solver=digest(Path(__file__).with_name('mercury_oracle.cpp')))
    (folder/'origin.json').write_text(json.dumps(origin,indent=1)+'\n')
    print('Computed independent sight lines',flush=True)

def compare(folder,previous,wine,linux):
    origin=json.loads((folder/'origin.json').read_text())
    solution=folder/'envelope.dat'
    require(digest(linux)==origin['linux'] and digest(solution)==origin['distances'] and
            digest(Path(__file__).with_name('mercury_oracle.cpp'))==origin['solver'],'Mismatched reference')
    num=sky=undecided=drift=0
    height=peak=0.
    stats={key:dict(matches=0,false_hits=0,missed=0,over_10um=0,over_1cm=0,over_1m=0,
                    over_10m=0,over_1km=0,max_m=0.) for key in LABELS}
    with solution.open()as answers,(folder/'outliers.tsv').open('w',newline='')as cases, \
            (folder/'errors-m.f32').open('wb') as table:
        writer=csv.writer(cases,delimiter='\t')
        writer.writerow(['sample','line','method','expected','actual','position_difference_m','range_change_m'])
        for num,(line,*group) in enumerate(zip(answers,*map(records,(previous,wine,linux)),strict=True),1):
            ref=list(map(float,line.split()))
            require(len(ref)==10 and num==int(ref[0]) and ref[2]==group[-1][2] and
                    all(ray[3:9]==group[0][3:9] for ray in group),'Sight line or ordering differs')
            if not ref[1]:
                sky+=1
                if ref[5]:undecided+=1
            else:
                expected=point(group[0],ref)
                height=max(height,ref[9])
            errors=[]
            for key,ray in zip(LABELS,group,strict=True):
                info=stats[key]
                if ray[2]!=ref[1]:
                    info['false_hits' if ray[2] else 'missed']+=1
                    writer.writerow([*map(int,ray[:2]),key,int(ref[1]),int(ray[2]),'',''])
                    errors.append(math.inf)
                elif not ref[1]:
                    errors.append(math.nan)
                else:
                    info['matches']+=1
                    delta=math.dist(ray[9:],expected)*1000
                    errors.append(delta)
                    if delta>info['max_m']:
                        info['max_m']=delta
                        info['peak']=[int(x)for x in ray[:2]]
                    for col,threshold in (('10um',1.e-5),('1cm',.01),('1m',1.),('10m',10.),('1km',1000.)):
                        if delta>threshold:info['over_'+col]+=1
                    if delta>(10. if key=='previous' else 1.e-5):
                        offset=math.dist(ray[3:6],ray[9:])*1000-ref[6]
                        writer.writerow([*map(int,ray[:2]),key,1,1,delta,offset])
            table.write(struct.pack('<fff',*errors))
            if group[1][2] and group[2][2]:
                separation=math.dist(group[1][9:],group[2][9:])*1000.
                drift+=int(separation!=0.)
                peak=max(peak,separation)
            if num%131072==0:print('Checked',num,'pixel centres',flush=True)
    require(num==N*N,'Missing positions')
    summary=dict(inputs={k:digest(p)for k,p in zip(LABELS,(previous,wine,linux),strict=True)},origin=origin,
                 size=[N,N],positions=num,sky=sky,hits=num-sky,unresolved_sky=undecided,
                 max_residual_m=height,platforms=dict(different=drift,max_m=peak),results=stats,
                 layout='Interleaved little-endian float32 metres, previous / Wine / Linux. NaN = sky, +inf = wrong hit flag. Counts are from double values, not float32.')
    (folder/'grid.json').write_text(json.dumps(summary,indent=1,allow_nan=False)+'\n')
    require(not undecided and not any(stats[k][f] for k in ('wine','linux')
            for f in ('false_hits','missed','over_10um')),'Examine unmatched, displaced, or unresolved rays')
    return summary

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kit',type=Path)
    parser.add_argument('linux',type=Path)
    parser.add_argument('folder',type=Path)
    parser.add_argument('--windows',nargs=2,type=Path,metavar=('PREVIOUS','REVISED'))
    parser.add_argument('--reuse',action='store_true',help='Verify a previously computed set of distances')
    opt=parser.parse_args()
    if not opt.reuse:trace(opt.kit,opt.linux,opt.folder)
    if opt.windows:print(json.dumps(compare(opt.folder,*opt.windows,opt.linux),indent=1))
