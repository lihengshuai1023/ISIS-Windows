"""Shared process and fixture handling. No command shell is used."""
import os,sys,json,time,re,subprocess,tempfile,shutil,math,hashlib
from pathlib import Path
import gzip
from checks import snapshot,compare
WIN=os.name=='nt'
def below(root,name):
    p=Path(name)
    if p.is_absolute() or p.drive or '..' in p.parts or ':' in str(name):raise ValueError(name)
    return root/p
def run_process(command,cwd,env,timeout=150):
    t=time.monotonic()
    try:
        if WIN:
            import supervisor
            rc,raw=supervisor.run(command,cwd,env,timeout)
        else:
            job=subprocess.run(command,cwd=cwd,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                               env=env,timeout=timeout,check=False)
            rc,raw=job.returncode,job.stdout
    except subprocess.TimeoutExpired as err:
        rc,raw=-10001,(err.stdout or b'')+b'\nTIMEOUT'
    except OSError as err:
        rc,raw=-10002,str(err).encode()
    body=raw.decode('utf8','replace').replace('\r\n','\n').replace('\r','\n')
    return {'exit':rc,'seconds':round(time.monotonic()-t,3),'text':body}
def output_files(w):
    return {p.relative_to(w).as_posix():(p.stat().st_size,p.stat().st_mtime_ns)
        for p in w.rglob('*') if p.is_file() and not p.is_symlink() and
        p.name not in ('print.prt','session.log','paramtrs.dat','desktop.ini') and
        p.parts[len(w.parts)] not in ('home','cache','tmp') and not p.name.endswith(('.aux.xml','.lock','.prt'))}
def params(env):
    return {'@data@':env['ISISDATA'].replace('\\','/'),'@root@':env['ISISROOT'].replace('\\','/'),
            '@samples@':env['ISIS_SAMPLES'].replace('\\','/')}
def process(case,cwd,env,expected=None,save=None,linux_replay=None,*,legacy_control=False):
    for d in ['input','output','tmp','home/.Isis','cache']:
        (cwd/d).mkdir(parents=True,exist_ok=True)
    env=env.copy()
    env.pop('ISIS_STABLE_WARP',None)
    if legacy_control:
        if not WIN or case.get('stable_warp') or case.get('paired_with'):
            raise ValueError('Legacy control requires an unpaired Windows workflow')
        env['ISIS_STABLE_WARP']='legacy'
    if case.get('stable_warp'):
        if WIN:
            # Only the paired W- trials intentionally exercise local double.
            # A normal HiRISE science run should use the same precision as hijitter.
            env['ISIS_STABLE_WARP']='1' if case.get('paired_with') else 'extended'
        else:
            # Only the opt-in reference trials load this locally built calculation.
            oracle=Path(env['ISIS_VALIDATION_FIXED_BIN'])/'bilinear/libreferencewarp.so'
            if not oracle.is_file():raise FileNotFoundError(oracle)
            env['LD_PRELOAD']=str(oracle)
    if not WIN and case.get('dem_oracle'):
        alternate=Path(env['ISIS_VALIDATION_FIXED_BIN'])/'dem/libdem.so'
        if not alternate.is_file():raise FileNotFoundError(alternate)
        env['LD_PRELOAD']=str(alternate)+(':'+str(oracle) if case.get('stable_warp') else '')
        if case.get('grid_oracle'):
            grid=alternate.with_name('libgrid.so')
            if not grid.is_file():raise FileNotFoundError(grid)
            env['LD_PRELOAD']+=':'+str(grid)
    env.update(TEMP=str(cwd/'tmp'),TMP=str(cwd/'tmp'),TMPDIR=str(cwd/'tmp'),TEMPORARY=(cwd/'tmp').as_posix(),
               HOME=(cwd/'home').as_posix(),PWD=cwd.as_posix())
    env['SPICEQL_CACHE_DIR']=(cwd/'cache').as_posix()
    seed=Path(env.get('ISIS_VALIDATION_DB',Path(env['ISISROOT'])/'etc/SpiceQL/spiceqldb.hdf'))
    if seed.is_file():shutil.copyfile(seed,cwd/'cache/spiceqldb.hdf')
    aliases=params(env)
    def expand(a):
        for k,v in aliases.items():a=a.replace(k,v)
        return a
    for name,where in case.get('inputs',{}).items():
        src=Path(expand(where))
        if not src.is_file():raise FileNotFoundError(src)
        dest=below(cwd,name)
        dest.parent.mkdir(parents=True,exist_ok=True)
        if src.name.endswith('.cub.gz') and dest.suffix.lower()=='.cub':
            with gzip.open(src,'rb') as source,dest.open('wb') as sink:
                shutil.copyfileobj(source,sink,1024**2)
        else:shutil.copyfile(src,dest)
    for name,body in case.get('write',{}).items():
        dest=below(cwd,name)
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_text(expand(body),encoding='utf8',newline='\n')
    before=output_files(cwd)
    logs=[]
    found=[]
    response={'id':case['id'],'app':case['app'],'kind':case['kind'],'steps':[],'status':'PASS'}
    executable=Path(env['ISISROOT'])/'bin'
    start=time.monotonic()
    for step_index,step in enumerate(case['steps']):
        tool=step[0]
        if tool=='@copy':
            below(cwd,step[1])
            dest=below(cwd,step[2])
            group=sorted(p for p in cwd.glob(step[1]) if p.is_file())
            if not group or (len(group)>1 and not dest.is_dir()):raise ValueError(step)
            for src in group:shutil.copyfile(src,dest/src.name if dest.is_dir() else dest)
            continue
        if tool in ('@list','@list+','@emit','@emit+'):
            below(cwd,step[1])
            names=[step[1]] if tool.startswith('@emit') else sorted(p.relative_to(cwd).as_posix() for p in cwd.glob(step[1]) if p.is_file())
            with below(cwd,step[2]).open('a' if tool.endswith('+') else 'w',encoding='utf8',newline='\n') as f:
                for entry in names:f.write(entry+'\n')
            continue
        if not re.fullmatch('[a-zA-Z0-9_]+',tool):raise ValueError(tool)
        args=[expand(s) for s in step[1:]]
        root=executable
        if not WIN and case.get('reference_fix')==tool:
            if tool not in ('camstats','caminfo','shadow','mdiscal','phoemplocal','barscale','nocam2map','eisstitch','tgocassisunstitch','isisexport','apollofindrx','csminit','findimageoverlaps'):raise ValueError(tool)
            root=Path(env['ISIS_VALIDATION_FIXED_BIN'])
        cmd=[str(root/(tool+('.exe' if WIN else ''))),*args]
        limit=case.get('timeout',150)
        if WIN:limit=max(limit,case.get('windows_timeout',0))
        elif linux_replay is not None:limit=max(900,limit*4,case.get('windows_timeout',0))
        elif 'ISIS_PIXEL_REFERENCES' in env:limit=max(600,3*limit)
        if tool=='m3loc2net' and WIN:env['QT_FORCE_STDERR_LOGGING']='1'
        info=run_process(cmd,cwd,env,limit)
        text=info.pop('text')
        response['steps'].append(dict(tool=tool,**info))
        logs.append(json.dumps(step,ensure_ascii=False)+'\n'+text[-90000:])
        found.append(text[-30000:])
        if case.get('warnings_by_step'):
            # MDIS reports calibrated fallback decisions as USER ERROR while returning 0.
            # Check every message and its order. Unrelated diagnostics still fail below.
            pat=r'(?im)^\*\*USER ERROR\*\*[ \t]+Warning:[ \t]+([^\r\n]+)$'
            messages=[s.strip() for s in re.findall(pat,text)]
            info['warnings']=messages
            response['steps'][-1]['warnings']=messages
            if messages!=case['warnings_by_step'][len(response['steps'])-1]:
                response.update(status='FAIL',reason='Unexpected calibration warning',detail=text[:1000])
                break
            text=re.sub(pat,'',text)
        if case.get('expected_warning') and tool==case['app']:
            if not re.search(case['expected_warning'],text,re.I) or any(
                    not re.search(case['expected_warning'],block,re.I)
                    for block in re.findall(r'(?is)Group\s*=\s*Error\b.*?End_Group',text)):
                response.update(status='FAIL',reason='Unexpected warning response',detail=text[-1150:])
                break
            text=re.sub(r'(?is)Group\s*=\s*Error\b.*?End_Group','',text)
        if 'expected_error' in case and len(response['steps'])-1==case['expected_error'].get('after',0):
            err=case['expected_error']
            if not (len(case['steps'])==step_index+1 and info['exit']==err['exit']!=0 and re.search(err['pattern'],text,re.I)
                    and all(not below(cwd,n).exists() for n in err.get('absent',()))):
                response.update(status='FAIL',reason='Expected rejection not observed',detail=text[-1150:])
            break
        if info['exit']!=0 or '**ERROR**' in text or '**USER ERROR**' in text or '**PROGRAMMER ERROR**' in text:
            response.update(status='FAIL',reason=f"{tool} exit {info['exit']}",detail=text[-1150:])
            break
        if case.get('radius_check') and step_index==0:
            radii=below(cwd,'radii.pvl').read_text(encoding='utf8')
            values=[]
            for field in ['Minimum','Maximum','ValidPixels']:
                m=re.search(r'(?m)^\s*'+field+r'\s*=\s*([-+0-9.eE]+)',radii)
                if not m:raise ValueError('Missing DEM statistics for '+field)
                values.append(float(m[1]))
            if values!=case['radius_check']:raise ValueError('DEM radius is not in the expected range in metres')
            response['radius_check_m']=values
    if save:save.write_text('\n'.join(logs),encoding='utf8')
    if response['status']=='PASS':
        stdout='\n'.join(found)
        if not WIN and case.get('windows_filenames'):
            for f in cwd.glob('*:*'):
                target=f.with_name(f.name.replace(':','.'))
                if target.exists():raise FileExistsError(target)
                f.rename(target)
        if expected is None:
            outputs=output_files(cwd)
            names=[k for k,v in outputs.items() if before.get(k)!=v and outputs[k][0] and not k.endswith(('.jgw','.pgw','.wld','.vsizip'))]
            if len(names)>70:names=sorted(names)[:70]
        else:names=list(expected['files'])
        observed=snapshot(cwd,stdout,names)
        if expected is not None:
            from checks import radiometry
            for key in case.get('pixels',{}):
                item=observed['files'].get(key)
                if item and 'raster' in item and (linux_replay is not None or 'radiometry' in expected['files'][key]):
                    item['radiometry']=radiometry(below(cwd,key))
        for file,dimensions in case.get('known_raster',{}).items():
            info=observed['files'].get(file,{}).get('raster',{})
            if info.get('shape')!=dimensions[:3] or info.get('bands',{}).get('1',{}).get('count')!=dimensions[3]:
                response.update(status='FAIL',reason='Unexpected raster extent or number of valid pixels in '+file)
        if case['id']=='T-errors-default':
            # The diagnostics here belong to a fixed input log, not this build.
            # Require preservation of its messages and original file/line fields.
            def diagnostics(path):
                text=path.read_text(encoding='utf8')
                groups=re.findall(r'(?ims)^\s*Group\s*=\s*Error\s+(.*?)^\s*End_Group\b',text)
                return [' '.join(re.sub(r'-\r?\n\s*','',group).split()) for group in groups]
            before_log=diagnostics(cwd/'input/run.log')
            captured=diagnostics(cwd/'output/errors.pvl')
            if not before_log or before_log!=captured:raise ValueError('Original diagnostic groups changed')
            observed['files']['output/errors.pvl']['diagnostics']=captured
        if case['id']=='S-CTX-stats-outputs':
            import csv
            names=['Minimum','Maximum','Average','StandardDeviation']
            keys=['LocalRadius'+v for v in names]
            with (cwd/'radius.csv').open(encoding='utf-8-sig',newline='') as f:
                header,first,second=csv.reader(f)
            if first!=second or any(header.count(k)!=1 for k in keys):
                raise ValueError('Unexpected camera statistics headings or append behaviour')
            flat=[float(first[header.index(k)-len(header)]) for k in keys]
            with (cwd/'embedded.csv').open(encoding='utf-8-sig',newline='') as f:
                reader=csv.reader(f)
                if next(reader)!=['Name',*names]:raise ValueError('Unexpected CameraStatistics table layout')
                radius,=[r for r in reader if r and r[0]=='LocalRadius']
            vectors=[flat,list(map(float,radius[1:]))]
            for filename in ('report.pvl','attached.pvl'):
                values=observed['files'][filename]['numbers']
                vectors.append([values[k.lower()] for k in keys])
            if any(row!=flat for row in vectors) or not (flat[0] <= flat[2] <= flat[1] and flat[3]>0):
                raise ValueError('Inconsistent radius statistics in PVL, flat file, camera table or caminfo')
            observed['files']['embedded.csv']['radius_m']=flat
        if case['id']=='S-CaSSIS-beneath':
            photo=observed['files']['output/tgocassismos.cub']['raster']
            tracks=observed['files']['output/tgocassismos_tracking.cub']['raster']
            contributions=tracks['bands']['1']['per_image']
            if (photo['shape']!=tracks['shape'] or len(contributions)<2 or
                    sum(n>0 for n in contributions)<2):
                raise ValueError('CaSSIS mosaic does not have multiple contributing frames')
        if case['id']=='S-HiRISE-pair-real':
            from osgeo import gdal
            for n in (4,5):
                key='output/red'+str(n)+'.cub'
                path=cwd/key
                ds=gdal.Open(str(path))
                raster=observed['files'][key]['raster']
                if (ds.RasterCount!=1 or ds.GetRasterBand(1).DataType!=gdal.GDT_Float32 or
                        not raster['bands']['1']['count']):
                    raise ValueError('Expected a nonempty single-band floating-point HiRISE strip')
                ds=None
                with path.open('rb') as stream:
                    label=stream.read(65536).split(b'\0',1)[0]
                if not re.search(rb'(?im)^\s*ImageJitterCorrected\s*=\s*1\s*$',label):
                    raise ValueError('Missing HiRISE jitter correction flag')
                observed['files'][key]['image_jitter_corrected']=1
        elif case['app']=='hijitter':
            # The make recipes compare the pointing table and detector
            # statistics. Keep every timestamp, quaternion and scaled raster.
            import csv,math
            from osgeo import gdal
            with (cwd/'output/cktable.csv').open(encoding='utf-8-sig',newline='') as f:
                reader=csv.reader(f)
                if next(reader)!=['J2000Q0','J2000Q1','J2000Q2','J2000Q3','ET']:
                    raise ValueError('Unexpected HiJitter camera table columns')
                states=[[float(x) for x in row] for row in reader if row]
            if not states or any(len(row)!=5 or not all(map(math.isfinite,row))
                    or abs(sum(n*n for n in row[:4])-1)>1e-9 for row in states):
                raise ValueError('Invalid HiJitter quaternion')
            if any(p[4]>=q[4] for p,q in zip(states,states[1:])):
                raise ValueError('Non-increasing HiJitter epochs')
            observed['files']['output/cktable.csv']['pointing']={
                'epochs':[v[4] for v in states],'quaternions':[v[:4] for v in states]}
            for strip in (4,5,6):
                key='output/PSP_007556_2010_RED'+str(strip)+'.balance.cropped.cub'
                ds=gdal.Open(str(cwd/key))
                band=ds.GetRasterBand(1)
                scale,offset,blank=band.GetScale(),band.GetOffset(),band.GetNoDataValue()
                if band.DataType!=gdal.GDT_Int16 or blank!=-32768 or not scale or offset is None:
                    raise ValueError('Unexpected signed-word HiJitter representation')
                observed['files'][key]['encoding']={'scale':scale,'offset':offset,'null':blank}
                band=ds=None
        if case['kind']=='network-fixture' and 'out.pvl' in observed['files']:
            from products import control_points
            points=control_points(cwd/'out.pvl',None)
            observed['files']['out.pvl']['network']={'count':len(points),'points':points}
        if case['id']=='S-network-cnetcombinept':
            from products import merge_events
            observed['files']['events.csv']=merge_events(cwd/'events.csv')
        if case['id']=='S-network-findimageoverlaps':
            from products import overlap_geometry
            observed['files']['overlaps.lis']={'overlap':overlap_geometry(cwd/'overlaps.lis')}
        if case['app']=='m3loc2net' and 'points.pvl' in case.get('required',()):
            from products import control_points
            observed['files']['points.pvl']['measures']=control_points(cwd/'points.pvl',1)
        if case['app']=='findfeatures' and 'points.pvl' in case.get('required',()):
            from products import control_points
            observed['files']['points.pvl']['measures']=control_points(cwd/'points.pvl')
        if case.get('refined_grid'):
            f=below(cwd,case['refined_grid'])
            body=f.read_text(encoding='utf8',errors='strict')
            block=re.search(r'(?is)\bGroup\s*=\s*Reseaus\s+(.*?)\bEnd_Group\b',body)
            if not block or not re.search(r'(?i)\bStatus\s*=\s*Refined\b',block[1]):
                raise ValueError('Expected a refined reseau grid')
            marks={k:[float(n) for n in v.split(',')] for k,v in re.findall(
                r'(?s)(Sample|Line|Valid|Type)\s*=\s*\((.*?)\)',block[1])}
            if len(marks)!=4 or len(set(map(len,marks.values())))!=1 or sum(marks['Valid'])<3:
                raise ValueError('Invalid reseau entries')
            if case.get('visible_mark_indices'):
                valid={i for i,v in enumerate(marks['Valid']) if v}
                if not valid.issubset(case['visible_mark_indices']):
                    raise ValueError('Reseau outside the cropped frame reported as valid')
            observed['files'][case['refined_grid']]['reseaus']=marks
        if case.get('nac_scan'):
            from scan_geometry import verify
            observed['stdout']['scan']=verify(cwd,env,case['nac_scan'])
        if case['app']=='cnetadd' and 'output/outlist.txt' in observed['files']:
            # cnetadd emits a QHash in unspecified order. Its two Makefiles
            # compare sorted base names. Keep multiplicity and case.
            rows=(cwd/'output/outlist.txt').read_text(encoding='utf8').splitlines()
            if not rows or any(not line.strip() for line in rows):raise ValueError('Invalid list of control images')
            observed['files']['output/outlist.txt']['content']={'names':sorted(line.strip().replace('\\','/').split('/')[-1] for line in rows)}
        if case.get('append_rows'):
            n=case['append_rows']
            rows=observed['files']['output/cnetstats.txt']['content']['records']
            if len(rows)!=2*n or rows[:n]!=rows[n:]:
                response.update(status='FAIL',reason='APPEND must preserve original rows, add one copy and omit a duplicate header')
        if 'expected_error' in case:
            if len(response['steps'])!=1+case['expected_error'].get('after',0):
                raise ValueError('Expected final rejection did not execute')
            observed['stdout']['rejection']={'exit':response['steps'][-1]['exit'],'message':case['expected_error']['pattern'],
                                              'absent':case['expected_error']['absent']}
        if case.get('warnings_by_step'):
            observed['stdout']['warnings']=[s['warnings'] for s in response['steps']]
            if case['app']=='mdiscal' and any(cwd.rglob('MDIS*FLAT*_reduced*.cub')):
                raise ValueError('Temporary reduced flat field left behind')
        if case['app']=='isiscomplete':
            completions=[' '.join(s.strip().replace('\\','/').replace(aliases['@root@'],'@root@').split()) for s in found]
            if len(completions)!=6 or completions[0] or completions[-1]!=' '.join(completions[n] for n in (1,3,4)):
                raise ValueError('Inconsistent isiscomplete combined output or nonempty self completion')
            observed['stdout']['completions']=completions
        if case['app']=='isisui':
            pairs=re.findall(r'(?m)^\s*(\w+)\s*=[ \t]*(\S.*)$',stdout)
            observed['stdout']['parameters']=[[k,v.strip()] for k,v in pairs]
        if case['app'] in ('getkey','cathist','camcoeffs','tabledump') and stdout.strip():
            normal=' '.join(stdout.strip().split())
            if case['app']=='camcoeffs':
                observed['stdout']['coefficients']=[float(n) for n in re.findall(r'[-+]?(?:[0-9]+[.]?[0-9]*|[.][0-9]+)(?:[Ee][-+]?[0-9]+)?',normal)]
            else:
                observed['stdout']['normalized_sha256']=hashlib.sha256(normal.encode()).hexdigest()
        for key in case.get('required',[]):
            f=below(cwd,key)
            if not f.is_file() or not f.stat().st_size:response.update(status='FAIL',reason='Missing '+key)
        for pattern in case.get('matches',[]):
            if not re.search(pattern,re.sub(r'-\r?\n\s*','',stdout),re.I|re.M):response.update(status='FAIL',reason='Missing '+pattern)
        if expected is None:
            if env.get('ISIS_PIXEL_REFERENCES'):
                from pixels import freeze
                response['pixels']={name:freeze(below(cwd,name),Path(env['ISIS_PIXEL_REFERENCES'])) for
                    name,f in observed['files'].items() if 'raster' in f}
            if not observed['files'] and not observed['stdout'] and not case.get('matches'):
                response.update(status='EMPTY',reason='No output measurements')
            response['reference']=observed
        else:
            count,issues=compare(expected,observed)
            if case.get('pixels'):
                from pixels import check
                folder=linux_replay if linux_replay is not None else Path(env['ISISROOT'])/'validation/pixels'
                results={}
                for name,ref in case['pixels'].items():
                    if observed['files'].get(name,{}).get('raster',{}).get('shape')!=expected['files'][name]['raster']['shape']:
                        from pixels import extent_difference
                        results[name]=extent_difference(below(cwd,name),folder,ref,expected['files'][name],
                                                        observed['files'].get(name,{}))
                    else:
                        mapping=expected['files'][name].get('encoding')
                        if mapping and mapping!=observed['files'][name].get('encoding'):
                            issues.append({'key':name+'/encoding','expected':str(mapping),
                                           'got':str(observed['files'][name].get('encoding'))})
                            mapping=None
                        results[name]=check(below(cwd,name),folder,ref,mapping)
                    detail=results[name]
                    if detail['status'] not in ('EXACT','CLOSE'):
                        issues.append({'key':'/files/'+name+'/pixels','expected':'0 beyond tolerance',
                            'got':str(detail.get('over',detail['status']))+' '+str(detail.get('first',''))})
                    count+=1
                response['pixels']=results
            response['checks']=count+len(case.get('matches',[]))+len(case.get('required',[]))
            response['observed']=observed
            if 'dem_pair' in case:
                from paired import assess
                response['original_status']='REVIEW' if issues else 'PASS'
                pair=assess(case['dem_pair'],observed,results,folder,cwd)
                response['dem_pair']=pair
                response['checks']+=pair['checks']
                issues.extend(dict(i,key='/dem_pair'+i['key']) for i in pair['differences'])
            if issues and response['status']=='PASS':
                response.update(status='REVIEW',differences=issues,reason='Mismatch in '+issues[0]['key'])
            if not count and not case.get('matches'):response.update(status='FAIL',reason='No checks')
    response['seconds']=round(time.monotonic()-start,3)
    return response
