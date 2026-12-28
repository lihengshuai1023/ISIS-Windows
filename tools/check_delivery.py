"""Small regression tests for release binding, interrupted runs and safe USB copies.
Run on the Linux build host. Uses a private scratch directory, never a USB volume.
"""
from pathlib import Path
import json,sys,tempfile,unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tests'))
from package_identity import check_science,filehash,identity,runtime_digest,science_index
from cpp_records import inventory as cpp_inventory,summary,verify
from inventory import signature,readplan
from resume import previous
from deploy import checked_copy,stream,staged
from verify_package import entries

class Delivery(unittest.TestCase):
    def put(self,name,data):
        file=self.root/name
        file.parent.mkdir(parents=True,exist_ok=True)
        file.write_bytes(data)
        return file
    def dump(self,name,obj):return self.put(name,json.dumps(obj).encode('utf8'))
    def setUp(self):
        store=tempfile.TemporaryDirectory()
        self.addCleanup(store.cleanup)
        self.root=Path(store.name)
        self.files=('IsisPreferences','TestPreferences','ale_version.txt','isis_version.txt',
           'bin/isis.dll','bin/spiceinit.exe','lib/example.pyd','Run-All.cmd','3rdParty/plugins/p.dll',
           'share/gdal/data.csv','validation/model_probe.exe','validation/isis-tests.exe','validation/cpp-data.zip',
           'validation/class-index.json','validation/class-bin/Chip.exe','validation/class-linux.zip','validation/class-fixtures.zip',
           'tests/run_suite.py','validation/unit-data/example.cub','etc/SpiceQL/spiceqldb.hdf')
        for name in self.files:self.put(name,b'test')
        self.inputs=('data/base/dems/a.cub','data/mro/kernels/spk/test.bsp','samples/a.cub','validation/pixels/aa/a.gz','validation/class-data/example')
        for name in self.inputs:self.put(name,b'mock')
        self.dump('tests/plan.json',{'ground':{}})
        self.plan,self.digest=readplan(self.root)
        index=science_index(self.root)
        code=runtime_digest(self.root)
        self.release='isis-10.0.0-asp4-win64-'+code
        self.dump('release.json',dict(id=self.release,plan_sha256=self.digest,runtime_sha256=code,science_data=index))

    def test_named_sample_copies_and_bad_paths(self):
        import copy_samples
        from sample_index import write, verify
        plan={'cases':[dict(id='T-copy',app='stats',inputs={'input/影像 01.cub':'@samples@/a.cub'})]}
        self.dump('tests/plan.json',plan)
        self.dump('validation/fixture-sources.json',{})
        files=json.loads((self.root/'validation/science-data.json').read_bytes())
        release=dict(plan_sha256=readplan(self.root)[1],science_data=science_index(self.root),
                     sample_index=write(self.root,plan,files))
        self.dump('release.json',release)
        verify(self.root,plan,release)
        self.assertEqual(release['sample_index']['files'],1)
        (self.root/'work').mkdir()
        dest=self.root/'work/影像 文档'
        self.assertEqual(copy_samples.copy(self.root,'T-copy',dest),(1,4))
        target=dest/'input/影像 01.cub'
        self.assertEqual(target.read_bytes(),b'mock')
        target.write_bytes(b'edited')
        with self.assertRaises(FileExistsError):copy_samples.copy(self.root,'T-copy',dest)
        self.assertEqual(target.read_bytes(),b'edited')
        with self.assertRaises(ValueError):copy_samples.copy(self.root,'T-copy',self.root/'samples/extra')
        for name in ('../a','a/../b','a:b','nul.txt','A/CON','A/','a/b.',r'\\host\x',r'a\b','a//b'):
            with self.subTest(name=name),self.assertRaises(ValueError):copy_samples.relative(name)
        self.put('samples/a.cub',b'edit')
        with self.assertRaises(ValueError):copy_samples.copy(self.root,'T-copy',dest.parent/'failure')
        self.assertFalse((dest.parent/'failure').exists())
        self.put('validation/samples.tsv',b'bad')
        with self.assertRaises(ValueError):verify(self.root,plan,release)
        self.dump('tests/plan.json',{})
        with self.assertRaises(ValueError):copy_samples.inputs(self.root,'T-copy')

    def test_modified_pds4_date_must_reproduce_entire_result(self):
        from class_dates import candidate,checksum
        ref='<modification_date>2026-02-17</modification_date>'
        label=f'<a>\n{ref}\n<value>39</value>\n{ref}\n</a>\n'
        for day,number,extra,valid in [('2026-03-03',2,'',True),
                ('2026-02-29',2,'',False),('2026-03-03',1,'',False),('2026-03-03',2,' ',False)]:
            obs=ref.replace('2026-02-17',day)
            digest=checksum(label.replace(ref,obs,number)+extra)
            cross=dict(status='DIFFERENT',first=dict(expected=ref,observed=obs),errors=number)
            record=dict(status='REVIEW',exit=0,details=dict(cross=cross,output=digest,normalized=digest,
                linux_sha256=checksum(label),linux_exit=0))
            diagnostic=candidate(label,record)
            self.assertEqual(bool(diagnostic),valid)
            if valid:
                self.assertEqual(diagnostic['occurrences'],2)
                self.assertEqual(record['status'],'REVIEW')
                self.assertIsNone(candidate(label.replace('39','41'),record))
                record['details']['output']='1'*64
                self.assertIsNone(candidate(label,record))

    def test_jpeg_dimensions_come_from_the_frame_header(self):
        from image_exercises import jpeg_shape
        prefix=bytes.fromhex('ffd8 ffe0 0004 9090 ffc0 0011 08 00c8 00d2 03')
        body=bytes.fromhex('012200 021101 031101')
        self.assertEqual(jpeg_shape(prefix+body),[3,200,210])
        with self.assertRaises(ValueError):jpeg_shape(prefix)
        with self.assertRaises(ValueError):jpeg_shape(prefix.replace(b'\xff\xc0',b'\xff\xda')+body)

    def test_image_verdict_recomputed(self):
        import image_exercises as mod
        from copy import deepcopy
        image=dict(shape=[3,200,200],pixels='1'*64)
        jpeg=dict(commands=mod.COMMANDS[:1],exits=[0],inputs={mod.JPEG:'2'*64},
            jpeg=dict(header=image['shape'],cube=image,reference=image,changes=0))
        plan=dict(image_exercises=dict(results=dict(jpeg=jpeg)))
        obs=deepcopy(jpeg)
        result=dict(id='CHECK-jpeg',app='jpeg',status='PASS',details=dict(observed=obs,
                    comparison=mod.compare('jpeg',jpeg,obs)))
        mod.validate(plan,result)
        obs['jpeg']['cube']['pixels']='0'*64
        with self.assertRaises(ValueError):mod.validate(plan,result)
        result['details']['comparison']=mod.compare('jpeg',jpeg,obs)
        with self.assertRaises(ValueError):mod.validate(plan,result)
        result['status']='REVIEW'
        mod.validate(plan,result)
        obs['exits']=[1]
        with self.assertRaises(ValueError):mod.validate(plan,result)

    def test_equalizer_coefficients_cannot_hide_pixel_changes(self):
        from image_exercises import compare,SELENE,COMMANDS,INPUTS
        from copy import deepcopy
        rows=[dict(name=name,valid=1840311 if i==0 else 2000000,
               null=905689 if i==0 else 0,changed=1,formula_differences=0,combined_differences=0,
               input=dict(shape=[5,1,549200 if i==0 else 400000]),applied='0'*64,both='0'*64)
               for i,name in enumerate(SELENE)]
        ref=dict(commands=COMMANDS[1:],inputs=dict.fromkeys(INPUTS[1:],'1'*64),exits=[1,0,0,0],products=rows,
                 insufficient=dict(has_corrections=False,bands=10,valid=20,pairs=[1,2]),
                 sparse=dict(has_corrections=True,bands=5,valid=30,pairs=list(range(6)),
                      coefficients={n:[[1.,0.,3.] for i in range(5)] for n in SELENE}))
        obs=deepcopy(ref)
        last=obs['sparse']['coefficients'][SELENE[-1]][-1]
        last[1]=2e-12
        self.assertTrue(compare('equalizer',ref,obs)['ok'])
        obs['products'][0]['both']='1'*64
        self.assertFalse(compare('equalizer',ref,obs)['ok'])
        obs['products'][0]['both']='0'*64
        last[1]=1.5e-11
        self.assertFalse(compare('equalizer',ref,obs)['ok'])
        last[1]=0
        obs['sparse']['pairs'].reverse()
        self.assertFalse(compare('equalizer',ref,obs)['ok'])
        last[1]=float('nan')
        with self.assertRaises(ValueError):compare('equalizer',ref,obs)

    def test_native_python_record(self):
        from binding_trials import validate,TILE,SOURCE,MISSION,VERSIONS
        from copy import deepcopy
        proof=dict(versions=VERSIONS,observation=MISSION,source=SOURCE,
            api=dict(ordered=True,saved=True,unicode=True,invalid_json=2,invalid_argument=True,
                released_arguments=True,missing_name=True),
            formats=['ISIS3','GTiff','ISIS3'],rasters=[TILE]*3,samples=10000,
            projected=dict(radius=3396190,pixel_metres=100,origin=[-200,300],invalid_resolution=True))
        validate(proof)
        for k,v in [('samples',9999),('versions',{'astroset':'10.0.0'}),('observation',dict(MISSION,TargetName='MARS')),
                    ('projected',dict(proof['projected'],origin=[-200,-300])),
                    ('api',dict(proof['api'],released_arguments=False)),('rasters',[TILE,'0'*64,TILE])]:
            with self.assertRaises(ValueError):validate(dict(deepcopy(proof),**{k:v}))

    def test_control_network_budget(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        from file_network import command
        one=self.put('one.net',b'a')
        two=self.put('two.net',b'b'*(512*1024))
        argv=['from='+one.name,'from2='+two.name]
        for tool,win,files,expected in [('cnetdiff',True,argv,1800),('cnetbin2pvl',True,argv[:1],300),
                ('cnetbin2pvl',True,['from='+two.name],1800),('cnetdiff',False,argv,300),
                ('cnetmerge',True,argv,300)]:
            calls=[]
            def execute(cmd,work,env,limit):
                calls.append((cmd,limit))
                return dict(exit=0,seconds=4.7,text='OK')
            with patch.dict('sys.modules',driver=SimpleNamespace(WIN=win,run_process=execute)):
                log=self.root/'network.log'
                command(tool,files,self.root,{'ISISROOT':str(self.root)},log)
                self.assertEqual(calls[0][0][1:],files)
                self.assertEqual(calls[0][1],expected)
                self.assertIn('limit '+str(expected)+' s',log.read_text())

    def test_download_selection_ledger(self):
        from download_trials import validate,KERNELS,TESTS,selected
        from copy import deepcopy
        proof=dict(copies={name:selected(mission,expected)for name,(mission,_,expected)in TESTS.items()},
            listed=1,size_bytes=len(KERNELS[0].encode()),empty_include_rejected=True,sync_preview_written=0)
        validate(proof)
        with self.assertRaises(ValueError):validate(proof,True)
        api=dict(default=True,unicode_file='轨道 样例.txt',missing_directory=3,cleanup=True)
        validate(dict(proof,api=api),True)
        for key in api:
            with self.assertRaises(ValueError):validate(dict(proof,api={**api,key:None}),True)
        for change in (dict(listed=2),dict(empty_include_rejected=False),dict(sync_preview_written=1),
                       dict(size_bytes=77)):
            with self.assertRaises(ValueError):validate(dict(proof,**change))
        for column in proof['copies']:
            item=deepcopy(proof)
            item['copies'][column].append('demo/unrequested.cub')
            with self.assertRaises(ValueError):validate(item)
        self.assertEqual(proof['copies']['one'],['demo/kernels/lsk/new.tls'])
        self.assertEqual(proof['copies']['all'],['demo/foo.cub','demo2/foo.cub'])

    def test_ctx_label_and_pixel_failures_survive_review(self):
        from ctx_check import verify,validate_reference,NAME,EDR,FLATS,WIDTH,LINES
        value=dict(source=EDR,product=NAME,flats=FLATS,shape=[WIDTH,LINES],dark=65536,
            valid=WIDTH*LINES,pixels=WIDTH*LINES,changed=WIDTH*LINES,metres_per_pixel=25,
            mapped=[1160,1107],projected_valid=989840,model='molaMarsPlanetaryRadius0005.cub',
            even_odd=0.00021606666237327515,ground_radius=3376107.5610257,
            scale=0.00018676443085546067,solar_distance_km=234674855.99565712,
            errors=dict(raw=0,iof=0,p01=0,balanced=0))
        plan=dict(ctx_radiometry=dict(values=value))
        def measure(status,delta,**kw):
            return verify(plan,dict(status=status,ctx_radiometry=dict(values=dict(value,**kw),differences=delta)))
        self.assertEqual(measure('PASS',[]),[])
        self.assertEqual(measure('PASS',[],ground_radius=value['ground_radius']+1e-5),[])
        for name,wrong in [('shape',[4096,4096]),('changed',0),('dark',65535),('mapped',[1160,1106]),
                ('ground_radius',value['ground_radius']+0.01),('errors',dict(value['errors'],p01=1))]:
            bad={name:wrong}
            with self.assertRaises(ValueError):measure('PASS',[],**bad)
            with self.assertRaises(ValueError):measure('PASS',[name],**bad)
            self.assertEqual(measure('REVIEW',[name],**bad),[name])
        with self.assertRaises(ValueError):measure('REVIEW',['scale'],scale=float('nan'))
        with self.assertRaises(ValueError):measure('REVIEW',['errors'],errors=dict(value['errors'],raw=-1))
        with self.assertRaises(ValueError):validate_reference(dict(value,dark=0))

    def test_rebuild_supporting_files(self):
        from compare_builds import resource_checks,check_resources
        folders=[self.root/'first-build',self.root/'second-build']
        for folder in folders:
            for name in ('README.txt','IsisPreferences','TestPreferences','isis_version.txt',
                         'ale_version.txt','Run-All.cmd','bin/xml/spiceinit.xml','tests/run_suite.py',
                         'bin/downloadIsisData.py','share/proj/proj.db'):
                p=folder/name
                p.parent.mkdir(parents=True,exist_ok=True)
                p.write_text(name)
        report=resource_checks(*folders)
        self.assertEqual((report['count'],report['xml']),(10,1))
        check_resources(folders[0],report)
        with self.assertRaises(ValueError):check_resources(folders[0],dict(report,count=9))
        with self.assertRaises(ValueError):check_resources(folders[0],dict(report,xml=2))
        xml=folders[1]/'bin/xml/spiceinit.xml'
        xml.write_text('other parameters')
        with self.assertRaises(ValueError):resource_checks(*folders)
        with self.assertRaises(ValueError):check_resources(folders[1],report)
        (folders[1]/'share/proj/extra').write_text('new')
        with self.assertRaises(ValueError):resource_checks(*folders)

    def test_rebuild_inventory(self):
        from evidence import bind_rebuild
        from unittest.mock import patch
        name='bin/isis.dll'
        aux='lib/python3.14/venv/scripts/nt/venvlauncher.exe'
        other=Path(tempfile.mkdtemp(dir=self.root))
        (other/aux).parent.mkdir(parents=True)
        (other/aux).write_bytes(b'test')
        sha=filehash(self.root/name)
        row=dict(primary=sha,offline=sha,exact=True)
        rebuild=dict(files={name:row,aux:row},primary=2,offline=2,exact=2)
        self.dump('release.json',{'native_pe':1})
        self.dump('validation/native-imports.json',{'graph':{name:{}}})
        with patch('evidence.out',other):
            result=bind_rebuild(self.root,rebuild)
            self.assertEqual(result['build_only'],[aux])
            self.assertEqual(result['release_exact'],1)
            with self.assertRaises(ValueError):bind_rebuild(self.root,dict(rebuild,files={name:row,'bogus.exe':row}))
            self.put(name,b'changed')
            with self.assertRaises(ValueError):bind_rebuild(self.root,rebuild)

    def test_cubediff_exit_is_not_a_verdict(self):
        from public_cube import parse_report,validate
        ref=dict(geometry=dict(shape=[40,140,1]),pixels=dict(samples=5600),tolerance=dict(value='1e-8'))
        text=('Group = Results\r\n Compare = Different\r\n Sample = 31\r\n Line = 131\r\n Band = 1\r\n'
              ' MaximumDifference = 0.0\r\n MaxDifferenceLine = 4\r\n ValidPixelDifferences = 0\r\n'
              ' SpecialPixelDifferences = 14\r\nEnd_Group\r\nEnd\r\n')
        value=dict(parse_report(text),exit=0,tolerance='1e-8')
        self.assertEqual((value['status'],value['first'],value['valid'],value['special']),('DIFFERENT',[31,131,1],0,14))
        validate(ref,value,True)
        for key,v in [('tolerance','2e-8'),('special',5601),('valid',-1),('first',[31,141,1]),
                      ('max_dn',float('nan')),('exit',2),('status','IDENTICAL')]:
            with self.assertRaises(ValueError):validate(ref,dict(value,**{key:v}),True)
        with self.assertRaises(ValueError):parse_report(text.split('ValidPixelDifferences')[0])
        grid=dict(status='GRID_MISMATCH',exit=2,tolerance='1e-8')
        validate(ref,grid,False)
        with self.assertRaises(ValueError):validate(ref,grid,True)
        ok=dict(parse_report('  Compare = Identical\n'),tolerance='1e-8',exit=0)
        validate(ref,ok,True)
        self.assertEqual(ok['status'],'IDENTICAL')

    def test_public_native_table(self):
        from public_control import check_native_table,compare_isis,save,totals
        from copy import deepcopy
        import csv
        key,name='T-check-default','output/x.cub'
        source='check/default/truth/x.cub'
        spec=dict(source=source,file_sha256='9'*64,geometry=dict(shape=[7,3,1]),
                  pixels=dict(samples=21),tolerance=dict(value='1.0'))
        plan=dict(published={key:{name:spec}})
        wine=dict(status='DIFFERENT',valid=1,special=0,first=[1,1,1],max_dn=3.,exit=0,tolerance='1.0')
        linux=dict(status='IDENTICAL',valid=0,special=0,max_dn=0.,exit=0,tolerance='1.0')
        metadata=dict(shape=True,radiometry=True,geotransform=True)
        entry=dict(test=key,file=name,app='check',method='PIXELS',sha256=spec['file_sha256'],
                   linux=dict(result='PIXEL_EXACT',metadata=metadata),isis=dict(linux=linux,wine=wine,tolerance=spec['tolerance']))
        rows={key:dict(published={name:dict(cubediff=wine,metadata=metadata)})}
        pairs={'IDENTICAL / DIFFERENT':1}
        data=dict(entries={source:entry},isis=dict(paired_status=pairs,summary=dict(images=1,cubediff={'IDENTICAL':1})),
                  wine={source:dict(result='PIXEL_DIFF',metadata=metadata)})
        data['summary']=dict(generic_files=1,wine=totals(data['entries'],data['wine']))
        self.assertEqual(check_native_table(data,plan,rows)['pairs'],pairs)
        self.assertFalse(compare_isis(data,rows)['difference_from_wine'])
        partial=compare_isis(data,{})
        self.assertEqual(partial['linux_to_actual'],{'IDENTICAL / NOT_RUN':1})
        save(self.root,data)
        with (self.root/'public-products.tsv').open(encoding='utf-8-sig',newline='')as f:
            header,row=csv.reader(f,delimiter='\t')
        self.assertEqual(len(header),len(row))
        self.assertEqual(dict(zip(header,row))['Wine 有效像元超差'],'1')
        bad=deepcopy(data)
        bad['entries'][source]['isis']['wine']['valid']=2
        with self.assertRaises(ValueError):check_native_table(bad,plan,rows)
        with self.assertRaises(ValueError):check_native_table(data,plan,{key:{}})
        with self.assertRaises(ValueError):check_native_table(dict(data,entries={}),plan,rows)

    def test_published_table_and_product_binding(self):
        from public_images import validate,save,check
        from copy import deepcopy
        product='output/x.cub'
        native=dict(sha256='1'*64,types=['<i2'],samples=6)
        ref=dict(geometry=dict(shape=[3,2,1],transform=None),pixels=native,radiometry={'scale':2.0},
                 source='isis/src/fixture/truth/x.cub',file_sha256='a'*64)
        case={'id':'an-image','pixels':{product:native}}
        products={product:ref}
        destination=dict(metadata={'shape':True,'geotransform':True,'radiometry':True},
                         pixels=dict(**native,status='EXACT',different=0,over=0))
        observed=dict(files={product:dict(raster={'shape':[3,2,1]},radiometry=ref['radiometry'])})
        record=dict(id=case['id'],status='PASS',observed=observed,pixels={product:destination['pixels']},
                    published={product:destination})
        plan=dict(published={'an-image':products,'missing':products})
        validate(case,record,products)
        report=save(self.root,plan,[record])
        self.assertEqual(report['images'],1)
        self.assertEqual(report['available'],2)
        self.assertIn('NOT_RUN',(self.root/'published.tsv').read_text(encoding='utf-8-sig'))
        self.assertTrue(check(self.root,plan,[record],report))
        with self.assertRaises(ValueError):validate(case,dict(record,published={}),products)
        test=deepcopy(record)
        test['published'][product]['metadata']['shape']=False
        with self.assertRaises(ValueError):validate(case,test,products)
        test=deepcopy(record)
        test['published'][product]['pixels']=dict(destination['pixels'],sha256='2'*64)
        with self.assertRaises(ValueError):validate(case,test,products)
        self.put('published.tsv',b'bad')
        self.assertFalse(check(self.root,plan,[record],report))

    def test_shape_mismatch_requires_real_border_counts(self):
        from inventory import pixel_consistency
        primary={'image':dict(sha256='a'*64,types=['<u4'],samples=12)}
        measured=dict(samples=8,status='FORMAT',types=['<u4'],sha256='b'*64)
        grid=dict(width=4,lines=2,reference_lines=3,reference_prefix_sha256='b'*64,
                  raw_differences=0,trailing_pixels=4,trailing_nulls=4)
        measured['common_grid']=grid
        self.assertTrue(pixel_consistency(primary,{'image':measured}))
        for name,value in [('width',5),('raw_differences',1),('trailing_nulls',5),('reference_prefix_sha256','c'*64)]:
            with self.assertRaises(ValueError):
                pixel_consistency(primary,{'image':dict(measured,common_grid=dict(grid,**{name:value}))})

    def test_published_raster_identity(self):
        from public_control import image_result
        geo=dict(shape=[2,3,1],transform=None)
        public=dict(geometry=geo,types=['<i2'],samples=6,sha256='public',radiometry={'scale':2.0})
        entry=dict(public=public,linux_sha256='linux',to_linux={'over':2})
        result=dict(raster=dict(shape=geo['shape']),radiometry={'scale':2.0})
        raster=dict(types=public['types'],samples=6)
        for key,expected in [('public','PIXEL_EXACT'),('linux','PIXEL_DIFF'),('other','HASH_DIFF_ONLY')]:
            status=image_result(entry,result,dict(raster,sha256=key))
            self.assertEqual(status['result'],expected)
            self.assertTrue(all(status['metadata'].values()))
        # An identical stream with a different scale must never conceal the calibration mismatch.
        diff=dict(result,radiometry={'scale':2.2})
        self.assertFalse(image_result(entry,diff,dict(raster,sha256='public'))['metadata']['radiometry'])
        grid=dict(result,raster=dict(shape=[3,2,1]))
        self.assertEqual(image_result(entry,grid,dict(raster,sha256='public'))['result'],'GRID_OR_TYPE')
        self.assertEqual(image_result(entry,None,None)['result'],'NO_RESULT')

    def test_relative_rotations(self):
        import math
        from public_control import rotation,angles
        ident=[1.,0.,0.,0.]
        q=[math.sqrt(.5),0.,0.,math.sqrt(.5)]
        self.assertEqual(rotation(ident,[-1.,0.,0.,0.]),0)
        self.assertAlmostEqual(rotation(ident,q),90*3600)
        self.assertAlmostEqual(rotation(ident,[-a for a in q]),90*3600)
        with self.assertRaises(ValueError):rotation([0]*4,ident)
        reference=dict(epochs=[1,2],quaternions=[ident,q])
        self.assertEqual(angles(reference,reference)['max_arcseconds'],0.0)
        self.assertEqual(angles(reference,dict(reference,epochs=[1]))['status'],'LENGTH')

    def test_paired_raster_link(self):
        from pair_control import relations
        def layer(digest):
            return dict(pixels={'a':dict(sha256=digest)},
                        reference={'files':{'a':{'raster':{'shape':[1,1,1]}}}})
        plan=dict(cases=[dict(layer('left'),id='pair',dem_pair=layer('right'))])
        for a,b,relation in [('left','left','original_only'),('right','right','amended_only'),
                             ('other','other','neither'),('left','other','unavailable')]:
            records={'pair':dict(layer(a),dem_pair=layer(b))}
            self.assertEqual(relations(plan,records)['match_counts'],{relation:1})
        self.assertEqual(relations(plan,{})['match_counts'],{'unavailable':1})

    def test_spiceinit_summary(self):
        from navigation_report import analyze,brief,save,check
        stages=[['@copy','left','right'],['spiceinit','shape=SYSTEM'],['stats'],['spiceinit','shape=user','model=luna.cub']]
        plan=dict(cases=[dict(id='T-1',kind='navigation',steps=stages),
                         dict(id='N-1',kind='negative',steps=stages)],ground={'WEB-Terrain':{}})
        records={'T-1':dict(status='FAIL',steps=[dict(tool='spiceinit',exit=0),dict(tool='stats',exit=1)]),
                 'WEB-Terrain':dict(status='SKIP'),'WEB-loopback':dict(status='PASS')}
        result=analyze(plan,records)
        self.assertEqual(result['shapes'],{'system':{'EXIT_0':1},'user':{'NOT_RUN':1}})
        self.assertEqual(result['calls'][0]['workflow'],'FAIL')
        self.assertEqual(result['services']['WEB-Terrain'],'SKIP')
        self.assertEqual(result['services']['WEB-USGS'],'NOT_RUN')
        self.assertIn('1/2',brief(result)[0])
        save(self.root,result)
        self.assertIn('luna.cub',(self.root/'spiceinit.tsv').read_text(encoding='utf-8-sig'))
        self.assertTrue(check(self.root,result,result))
        self.assertFalse(check(self.root,result,dict(result,calls=[])))
        self.put('spiceinit.tsv',b'corrupt')
        self.assertFalse(check(self.root,result,result))
        records['T-1']['steps'][0]['tool']='stats'
        self.assertEqual(analyze(plan,records)['calls'][0]['state'],'ORDER_MISMATCH')

    def test_cassis_windows_paths_only(self):
        from upstream_cpp import windows_source
        module='TgoCassisModuleTests.cpp'
        frame='/stitched-2016-11-26T22:50:27.381.cub'
        expectation='EXPECT_EQ(inst["StartTime"], "2016-11-26T22:50:27.381");'
        body=frame+'\n'+expectation+'\n'+frame
        got=windows_source(module,body)
        self.assertEqual(got.count(frame.replace(':','.')),2)
        self.assertIn(expectation,got)
        self.assertEqual(windows_source('Other.cpp',body),body)
        with self.assertRaises(ValueError):windows_source(module,frame)
        title='/CAS-MCO-2016-11-22T16:16:16.833.cub'
        self.assertEqual(windows_source('FunctionalTestsTgocassisstitch.cpp',title),title.replace(':','.'))

    def test_parameter_forms(self):
        import copy
        from form_checks import targets,validate,save,check,brief
        plan={'apps':dict.fromkeys(['stats','isisui','isiscomplete','qview','vdcomp','mocuncompress'])}
        plan['forms']=targets(plan)
        self.assertEqual(plan['forms'],{'stats':'stats','isisui':'stats'})
        window=dict(type='Isis::Gui',title='stats',width=720,height=750,modal=False)
        form=dict(windows=[window],status='PASS',errors=False,platform='offscreen',exit=0,
                  seconds=1.123,args=['stats','-gui'])
        row=dict(id='CLI-isisui',kind='interface',app='isisui',seconds=2.,exit=0,help_status='PASS',
                 status='PASS',form=form)
        validate(plan,row)
        info=save(self.root,plan,[row])
        self.assertEqual(info['counts'],{'PASS':1,'NOT_RUN':1})
        self.assertIn('1/2',brief(info))
        self.assertTrue(check(self.root,plan,[row],info))
        self.put('forms.tsv',b'altered')
        self.assertFalse(check(self.root,plan,[row],info))
        for change in (dict(modal=True),dict(message='failure'),dict(type='QDialog'),dict(width=10),dict(title='isisui')):
            item=copy.deepcopy(row)
            item['form']['windows'][0].update(change)
            with self.assertRaises(ValueError):validate(plan,item)
        for change in (dict(exit=1),dict(platform='windows'),dict(errors=True),dict(windows=[]),
                       dict(seconds=float('nan')),dict(args=['-gui'])):
            with self.assertRaises(ValueError):validate(plan,dict(row,form=dict(form,**change)))
        with self.assertRaises(ValueError):validate(plan,dict(row,help_status='FAIL'))

    def test_complete_help_output(self):
        from help_parameters import parse,digest,measure,validate,brief,check,save
        text='FROM   = Null\nV/H_OVERRIDE = (FIRST, *SECOND,\n   THIRD)\nTO = $data/base/Exam-\n ple.img\n'
        original=parse(text)
        self.assertEqual(original,[['FROM','Null'],['V/H_OVERRIDE','(FIRST, *SECOND, THIRD)'],
                                   ['TO','$data/base/Example.img']])
        target=dict(sha256=digest(text),fields=original)
        plan=dict(forms={'stats':'stats','isisui':'stats'},help_parameters=dict(count=3,
                  commands={'stats':target,'isisui':target}))
        case=dict(app='stats',id='CLI-stats',kind='interface',exit=0,status='PASS',checks=2,help_status='PASS')
        row=case.copy()
        measure(plan,row,text)
        self.assertEqual(row['checks'],5)
        validate(plan,row)
        info=save(self.root,plan,[row])
        self.assertEqual(info['parameters'],{'IDENTICAL':3})
        self.assertEqual(info['proxy'],{'NOT_RUN':3})
        self.assertIn('3/3',brief(info))
        self.assertTrue(check(self.root,plan,[row],info))
        self.put('parameters.tsv',b'changed')
        self.assertFalse(check(self.root,plan,[row],info))
        for changed in (text.replace('SECOND','FIFTH'),text.replace('THIRD',''),text.replace('H_','Z_'),
                        text+'From=Unknown\n',text.replace('FROM   ','FROM '),text.replace('Null','')):
            altered=case.copy()
            measure(plan,altered,changed)
            self.assertEqual(altered['status'],'FAIL')
            with self.assertRaises(ValueError):validate(plan,altered)

    def test_database_and_table_comparison(self):
        from file_outputs import canonical,kind,compare_data,exact_text
        a='RunTime = 2020-01-03T07:06:05\nFile = /tmp/data/mro/ker-\n  nels/ck/001.bc\nTime = 2007\n'
        b='RunTime = 2026-12-25T08:10:40\nFile = "X:/A B/data/mro/kernels/ck/001.bc"\nTime = 2007\n'
        left=canonical('index.db',a,'/tmp/data')
        right=canonical('index.db',b,'X:/A B/data')
        self.assertEqual(left,right)
        self.assertNotEqual(left,canonical('index.db',b.replace('001.bc','002.bc'),'X:/A B/data'))
        self.assertNotEqual(left,canonical('index.db',b.replace('2007','2006'),'X:/A B/data'))
        with self.assertRaises(ValueError):canonical('index.db',a,'/different/data')
        with self.assertRaises(ValueError):canonical('index.db',b.replace('RunTime','Made'),'X:/A B/data')
        for name in ('a.xsd','report.csv','pck.db','label.xml'):
            self.assertEqual(kind(name),'TEXT')
            self.assertTrue(exact_text(name))
        self.assertEqual(compare_data(b'a,1.0\n',b'a,1.0000000001\n','EXACT')['status'],'DIFFERENT')

    def test_export_labels_and_companion(self):
        import hashlib
        from export_labels import inspect
        from file_outputs import canonical
        header=b'StartByte = 257\nSamples = 2\nLines = 1\nBands = 1\nFormat = BandSequential\nType = Real\nByteOrder = Lsb\n'
        body=header.ljust(256,b' ')+b'12345678'
        self.put('label.cub',body)
        md5=hashlib.md5(body,usedforsecurity=False).hexdigest()
        text=('<PS><modification_date>2026-12-25T01:02:03</modification_date><start_date_time>2007</start_date_time>'
              '<File_Area_Observational><File><file_name>label.cub</file_name><file_size unit="byte">264</file_size>'
              '<creation_date_time>2026-12-25T01:02:03Z</creation_date_time><md5_checksum>'+md5+'</md5_checksum></File>'
              '<Header><offset>0</offset><object_length>256</object_length></Header><Array_2D_Image>'
              '<axes>2</axes><Axis_Array><axis_name>Sample</axis_name><elements>2</elements></Axis_Array>'
              '<Axis_Array><axis_name>Line</axis_name><elements>1</elements></Axis_Array><offset>256</offset>'
              '</Array_2D_Image></File_Area_Observational></PS>')
        path=self.put('label.xml',text.encode())
        product=inspect(path)
        normal=canonical('label.xml',text,companion=product)
        self.assertEqual(product['image_sha256'],hashlib.sha256(b'12345678').hexdigest())
        self.assertIn(b'2007',normal)
        self.assertNotIn(b'2026-12-25',normal)
        self.assertNotIn(md5.encode(),normal)
        for a,b in [(md5,'e'*32),('264','265'),('label.cub','other.cub'),('<offset>256','<offset>254'),
                    ('<elements>2','<elements>3')]:
            path.write_text(text.replace(a,b))
            with self.assertRaises(ValueError):inspect(path)
        path.write_text(text)
        self.put('label.cub',body[:-1]+b'9')
        with self.assertRaises(ValueError):inspect(path)

    def test_control_network_values(self):
        from file_outputs import canonical,details,compare_data
        text=('Object = ControlNetwork\nUserName = bob\nCreated = 2024-04-01\n'
              'Object = ControlPoint\nPointId = 400000000\n'
              'Group=ControlMeasure\nSerialNumber = "A/B-\n C"\nSample = 1.0\n'
              'ChooserName = "C:\\folder\\bin\\autoseed.exe"\n'
              'End_Group\nEnd_Object\nEnd_Object\nEnd\n')
        def norm(body):return canonical('network.net',body)
        data=norm(text)
        self.assertIn(b'SerialNumber="A/BC"',data)
        self.assertIn(b'ChooserName=autoseed\n',data)
        self.assertEqual(data,norm(text.replace('bob','li').replace('2024','2026').replace('\n','\r\n')))
        desc=details(data,'CNET')
        self.assertEqual((desc['points'],desc['measures']),(1,1))
        self.assertEqual(compare_data(data,data,'CNET'),{'status':'IDENTICAL'})
        self.assertEqual(compare_data(data,norm(text.replace('1.0','1.00000001')),'CNET')['status'],'CLOSE')
        for before,after,reason in (('400000000','400000001','identifier'),('1.0','1.002','number'),('A/B','X/B','identifier')):
            result=compare_data(data,norm(text.replace(before,after)),'CNET')
            self.assertEqual((result['status'],result['first']['reason']),('DIFFERENT',reason))
        with self.assertRaises(ValueError):norm(text.replace('End_Group\n',''))
        self.assertEqual(compare_data(b'Count=400000000\n',b'Count=400000001\n','TEXT')['outside'],1)

    def test_coverage_order_and_measurements(self):
        from file_outputs import canonical,compare_data,serial_order,details,validate,digest
        name='checkLowCoverage.txt'
        a='a.cub\tLUNAR/1\t0.003\n'
        b='b.cub\tLUNAR/2\t0.008\n'
        def get(text):
            return dict(details(canonical(name,text),'TEXT'),sha256=digest(text.encode()),bytes=len(text),order=serial_order(text))
        expect=get(a+b)
        found=dict(get(b+a),reordered=True,linux=dict(status='IDENTICAL'))
        ref={name:expect}
        row=lambda v:dict(file_outputs={name:v})
        self.assertNotEqual(expect['sha256'],found['sha256'])
        self.assertEqual(validate(ref,row(found)),[])
        for changed in ({'order':['X','Y']},{'reordered':False},{'lines':1},{'canonical':'9'*64}):
            with self.assertRaises(ValueError):validate(ref,row(dict(found,**changed)))
        for text in (a+a,'',a.replace('0.003','NaN'),a.replace('LUNAR/1','')):
            with self.assertRaises(ValueError):canonical(name,text)
        delta=compare_data(canonical(name,a+b),canonical(name,b.replace('0.008','0.009')+a),'TEXT')
        self.assertEqual((delta['status'],delta['outside']),('DIFFERENT',1))
        changed=dict(get(b.replace('0.008','0.009')+a),reordered=True,linux=delta)
        self.assertEqual(validate(ref,row(changed)),[name])
        for invalid in (dict(delta,outside=-1),dict(delta,changed_lines=3),dict(delta,changed_numbers=0)):
            with self.assertRaises(ValueError):validate(ref,row(dict(changed,linux=invalid)))

    def test_native_file_reports(self):
        from file_network import verdict
        from file_outputs import table,save,check,validate
        self.assertEqual(verdict('  Compare = "Identical"\n')['status'],'IDENTICAL')
        actual=verdict('Group = Results\n Compare = Different\n Reason = "Missing point\n    12"\nEnd_Group\nEnd\n')
        self.assertEqual(actual,{'status':'DIFFERENT','reason':'Missing point 12'})
        for body in ('','Compare = Different\n','Compare = Identical\nCompare = Identical\n'):
            with self.assertRaises(ValueError):verdict(body)
        name='output/test.raw'
        expected=dict(sha256='5'*64,bytes=3)
        ref={name:dict(expected,public=dict(source='published',sha256='7'*64,bytes=3,linux=dict(status='DIFFERENT')))}
        result=dict(expected,linux=dict(status='IDENTICAL'),public=dict(status='DIFFERENT'))
        plan={'file_references':{'P':ref}}
        one=dict(id='P',status='PASS',file_outputs={name:result})
        self.assertEqual(table(plan,[])[0]['counts']['BINARY'],{'NOT_RUN':1})
        stats=save(self.root,plan,[one])
        self.assertEqual(stats['raw_exact'],1)
        self.assertEqual(stats['pairs'],{'DIFFERENT / DIFFERENT':1})
        self.assertTrue(check(self.root,plan,[one],stats))
        self.put('outputs.tsv',b'changed')
        self.assertFalse(check(self.root,plan,[one],stats))
        for changed in ({'bytes':2},{'sha256':'6'*64},{'public':dict(status='IDENTICAL')}):
            with self.assertRaises(ValueError):validate(ref,dict(file_outputs={name:dict(result,**changed)}))

    def test_text_threshold_and_format(self):
        from text_execution import native_text
        from public_text import validate_one,table,save,check
        ref=dict(action='output',source='label.txt',sha256='1'*64,bytes=10,normalized='2'*64,
                 tolerance=dict(value='0.0005',origin='file'))
        row=dict(sha256='3'*64,bytes=10,normalized='4'*64,same_text=False)
        def answer(code,text):return dict(row,**native_text(dict(exit=code,text=text)))
        ok=answer(0,'Max observed absolute error: 0.0005\n')
        validate_one(ref,ok)
        for code,body,expect in [(1,'Max observed absolute error: 0.000501','DIFFERENT'),
                     (1,'ERROR: Files have different number of lines.','LINES'),
                     (1,'ERROR: Lines have different number of words.','WORDS'),
                     (1,'ValueError: could not convert string to float: end','VALUE_TYPE')]:
            item=answer(code,body)
            self.assertEqual(item['status'],expect)
            validate_one(ref,item)
        for case in [dict(ok,maximum=0.000501),dict(ok,exit=1),dict(ok,same_text=True),dict(ok,maximum=float('nan')),
                     dict(ok,sha256=ref['sha256']),answer(2,'bad input'),answer(0,'')]:
            with self.assertRaises(ValueError):validate_one(ref,case)
        plan=dict(text_products={'T':{'name':dict(ref,linux=ok)}})
        rows=[dict(id='T',status='PASS',public_text={'name':ok})]
        self.assertEqual(table(plan,[])[0]['methods']['textdiff'],dict(NOT_RUN=1))
        plan['text_products']['T']['name']['collection']='snapshot'
        stats=save(self.root,plan,rows)
        self.assertEqual(stats['snapshot'],dict(WITHIN=1))
        self.assertEqual((stats['checked'],stats['byte_exact'],stats['same_text']),(1,0,0))
        self.assertTrue(check(self.root,plan,rows,stats))
        self.put('ancillary.tsv',b'changed')
        self.assertFalse(check(self.root,plan,rows,stats))

    def test_text_recipe_filters(self):
        from text_execution import recipe_filter
        samples=[
            ('network_histogram',b'Average: 0.670819\r\n',b'Average: 0.67081\n'),
            ('shadowtau_field',b'816A02, 0.353126\n816A03, 0.353126\n',b'816A02, 0.35312\n816A03, 0.353126\n'),
            ('completion',b"complete isisui 'n@*@F:Z:/folder/bin/@';  ",b"complete isisui 'n@*@F:@';\n"),
            ('residual_paths',b'Point1,output/a.cub,Viking1/VISB/27550651,1.23\r\n',b'Point1,a.cub,Viking1/VISB/27550651,1.23\n'),
            ('decimal10',b'Minimum = 0.123456789012',b'Minimum = 0.1234567890')]
        for key,original,expected in samples:self.assertEqual(recipe_filter(original,key),expected)
        with self.assertRaises(ValueError):recipe_filter(b'a','unrecognized')

    def test_numerical_records(self):
        from numerical_report import parse_fit,validate,table,save,check,FIT,brief
        phases=list(range(0,171,10))
        angles=[i/100 for i in phases]
        def line(name,values):return name+' = ('+',\n    '.join(map(str,values))+')\n'
        text=line('PhaseList',phases)+line('KList',angles)+line('PhaseCurveList',[1.0]*18)
        values=parse_fit(text)
        for corrupt in (text+text,text.replace('170','179'),text.replace('KList','Unknown'),text.replace('1.0','NaN')):
            with self.assertRaises(ValueError):parse_fit(corrupt)
        rows=[dict(phase=i,K=k,phase_curve=1,samples=60)for i,k in zip(phases,angles)]
        cases={'T':dict(stock=dict(values=[100.,200.,305.]),two_pass=dict(values=[101.,202.,300.]))}
        plan=dict(minnaert=dict(stock=values,phases=rows),themis_radii=dict(workflows=cases,fields=['a','b','c']))
        radius=dict(id='T',status='REVIEW',diagnostic_values=[101.,202.,300.],
                    observed={'stdout':{'numbers':{'a':101.,'b':202.,'c':300.}}})
        validate(plan,'T',radius)
        for invalid in (None,[1,2],[1,2,3],[1,2,float('inf')]):
            with self.assertRaises(ValueError):validate(plan,'T',dict(radius,diagnostic_values=invalid))
        fit=dict(id=FIT,status='PASS',diagnostic_values=values)
        self.assertEqual(table(plan,[radius])[0]['KList']['measured'],0)
        stats=save(self.root,plan,[fit,radius])
        self.assertTrue(check(self.root,plan,[fit,radius],stats))
        self.assertEqual(stats['KList']['measured'],18)
        info=stats['LocalRadiusStandardDeviation']
        self.assertEqual((info['max_stock'],info['max_recomputed']),(5.,0.))
        self.assertIn('3/3',brief(stats)[1])
        self.put('numerics.tsv',b'changed')
        self.assertFalse(check(self.root,plan,[fit,radius],stats))

    def test_steps_and_error_logs(self):
        from text_execution import extract_log
        from official_report import messages,compare_messages,table,save,check
        steps=[['test','from=图像.cub'],['@copy','a','b'],['test','from=图像.cub']]
        case=dict(id='T',steps=steps)
        command=json.dumps(steps[0],ensure_ascii=False)+'\n'
        first='**USER ERROR** First file\\item\n'
        last='**I/O ERROR** Second file\n'
        log=self.put('diagnostic.log',(command+first+'\n'+command+last).encode())
        self.assertEqual(extract_log(case,0,log),first)
        self.assertEqual(extract_log(case,2,log),last)
        self.put('diagnostic.log',command.encode())
        with self.assertRaises(ValueError):extract_log(case,0,log)
        base=messages(first+last)
        self.assertEqual(len(base),2)
        for other,state in ((first,'COUNT'),(last+first,'CLASSES'),(first+last.replace('file','path'),'BODY'),
                            (first.replace('\\','/')+last.replace('Second file','Second   file'),'MESSAGES')):
            self.assertEqual(compare_messages(base,messages(other)),state)
        known=dict(app='program',sha256='6'*64,bytes=25)
        entries={'x/test/truth/error.txt':dict(known,via='messages',method='messages',linux='MESSAGES',
                                               tests=['P','Q'],expected=base),
                 'x/manual/truth/note.txt':dict(known,via='manual',method='manual',linux='MANUAL',tests=[]),
                 'x/process/truth/product.cub':dict(known,via='published',method='cubediff',linux='DIFFERENT',
                                                     tests=['R'],name='product.cub')}
        plan=dict(message_cases=['P','Q'],official_products=entries)
        rows=[dict(id='P',status='PASS',message_log=messages(first)),dict(id='Q',status='PASS',message_log=messages(last))]
        part=table(plan,rows[:1])[0]
        self.assertEqual((part['checked'],part['not_run'],part['manual']),(0,2,1))
        rows.append(dict(id='R',status='FAIL',published={'product.cub':{'cubediff':{'status':'NO_RESULT'}}}))
        summary=save(self.root,plan,rows)
        self.assertEqual((summary['checked'],summary['failed'],summary['manual']),(1,1,1))
        self.assertTrue(check(self.root,plan,rows,summary))
        self.put('official-files.tsv',b'altered')
        self.assertFalse(check(self.root,plan,rows,summary))
        with self.assertRaises(ValueError):table(plan,[dict(id='P',status='PASS')])

    def test_distance_coordinates(self):
        from distance_control import compare
        labels=['ID','T','I','E','M','N','L','Point#Distance >>']
        def data(items):return dict(records=[labels,['a','Free','n','n','2','1','1',*items]],pairs=len(items))
        sample=data(['B#1.25','C#5'])
        self.assertEqual(compare(sample,sample)['different_fields'],0)
        self.assertEqual(compare(sample,data(['B#1.25','C#4.8']))['different_fields'],1)
        for bad in (['B#1.25','C#nan'],['C#5','B#1.25'],['B#1.25'],['B#1.25','B#5']):
            with self.assertRaises(ValueError):compare(sample,data(bad))
        with self.assertRaises(ValueError):compare(sample,dict(sample,pairs=1))

    def test_module_claims(self):
        import module_report as m
        from inventory import inventory
        source='isis/src/database/objs/Example'
        self.dump('validation/class-index.json',{'cases':{'Example':{'folder':source}}})
        plan={'apps':{'first':{'module':'mro'},'second':{'module':'base'},'third':{'module':'base'}},
              'ground':{},'cases':[
                dict(id='S-both',app='first',kind='science',steps=[['first'],['first'],['second']]),
                dict(id='S-invalid',app='third',kind='negative',steps=[['third']]),
                dict(id='OBJ-Example',app='Example',kind='object-test')]}
        vals={'CLI-first':'PASS','CLI-third':'PASS','S-both':'PASS','S-invalid':'PASS','OBJ-Example':'REVIEW'}
        groups=m.analyze(self.root,plan,vals)
        self.assertEqual(groups['mro']['positive'],{'PASS':1})
        self.assertEqual(groups['mro']['exercised'],1)
        self.assertEqual(groups['base']['exercised'],0)
        self.assertEqual(groups['base']['attention'],{'CLI-second':'NOT_RUN'})
        self.assertEqual(groups['database']['standalone'],{'REVIEW':1})
        report=dict(reported=len(vals),counts={'PASS':4,'REVIEW':1},issues=[dict(id='OBJ-Example',status='REVIEW')],
                    missing=[c['id']for c in inventory(plan)if c['id']not in vals])
        self.assertEqual(m.checked(self.root,plan,report),groups)
        m.write(self.root,groups)
        self.assertIn('NOT_RUN CLI-second',(self.root/'modules.tsv').read_text(encoding='utf-8-sig'))
        with self.assertRaises(ValueError):m.checked(self.root,plan,dict(report,counts={'PASS':5}))

    def test_camera_closure(self):
        from camera_roundoff import diagnostic,difference,ground_pair
        info=diagnostic('Vir','Latitude off by: -0.0000000000080878')
        self.assertLess(info['difference'],-info['threshold'])
        x,y=ground_pair('Vir',info)
        self.assertEqual(x[1],y[1])
        self.assertNotEqual(x[0],y[0])
        body="cam->UniversalLatitude()\n  Which is: -11.765071602269652\n -11.765071602269636\n"
        self.assertEqual(diagnostic('Nac',body)['ulps'],9)
        with self.assertRaises(ValueError):diagnostic('Wac',body)
        self.assertEqual(difference(['3.125','3.50','6'],[3,4]),[.125,-.5])

    def test_command_ledger(self):
        from application_report import check,save
        plan=dict(apps={n:dict(module='test')for n in ['qview','spiceinit','campt','spiceserver','hyb2onccal']},
            cases=[dict(id='T-pair',kind='science',steps=[['spiceinit'],['campt'],['campt']]),
                   dict(id='T-reject',kind='negative',steps=[['hyb2onccal']])],ground={'WEB-Terrain':{}})
        records=[dict(id='CLI-'+k,status='PASS')for k in plan['apps']]
        records.extend(dict(id=k,status=v)for k,v in [('T-reject','PASS'),('UI-qview-apollo','PASS'),
            ('WEB-USGS','SKIP'),('WEB-loopback','PASS'),('T-pair','REVIEW'),('WEB-Terrain','FAIL')])
        info=save(self.root,plan,records)
        self.assertEqual(info['apps']['total'],5)
        self.assertEqual(info['apps']['exercised'],4)
        self.assertEqual(info['apps']['complete'],2)
        self.assertEqual(info['scripts']['launch']['NOT_RUN'],3)
        self.assertTrue(check(self.root,plan,reversed(records),json.loads(json.dumps(info))))
        ledger=(self.root/'commands.tsv').read_text(encoding='utf-8-sig').splitlines()
        campt=next(line for line in ledger if line.startswith('campt\t')).split('\t')
        self.assertEqual(campt[4:10],['PASS','4','1','1','1','1'])
        self.assertTrue(any(line.startswith('hyb2oncal\thyb2onccal.exe\t')for line in ledger))
        self.assertFalse(check(self.root,plan,records[:-1],info))
        self.put('commands.tsv',b'changed')
        self.assertFalse(check(self.root,plan,records,info))

    def test_class_transcript(self):
        from class_compare import compare,verdict,checksum
        from class_trials import verify
        test=dict(abs_tol=1e-8,exclusions=['DateTime'])
        a='Target = Io\nNumber = 1.0\nDateTime = 1\n'
        b='Target = Io\nNumber = 1.000000006\nDateTime = 2\n'
        same=compare(a,b,test)
        self.assertEqual(same['status'],'MATCH')
        self.assertEqual(same['checks'],4)
        self.assertEqual(compare(a,'',test)['status'],'DIFFERENT')
        self.assertEqual(compare('nan','42',test)['status'],'DIFFERENT')
        self.assertEqual(compare('none','0',test)['status'],'DIFFERENT')
        self.assertEqual(compare('1','1.00000002',test)['status'],'DIFFERENT')
        self.assertEqual(compare('A','B',test,strict=False)['status'],'MATCH')
        named=compare('Target = Io','Target = Jupiter',test)
        self.assertEqual(verdict(0,same,named)[0],'REVIEW')
        self.assertEqual(verdict(0,same,same,1)[0],'REVIEW')
        self.assertEqual(verdict(3,same,same)[0],'FAIL')
        self.assertEqual(verdict(0,same,compare('','',test))[0],'REVIEW')
        case=dict(abs_tol=test['abs_tol'],linux_exit=0,linux_sha256=checksum(a))
        result=dict(exit=0,status='PASS',checks=5,
            details=dict(linux_exit=0,linux_sha256=checksum(a),output=checksum(b),normalized=checksum(b),cross=same,upstream=same))
        verify(case,result)
        mariner=dict(case,app='Mariner10Camera')
        with self.assertRaises(KeyError):verify(mariner,result)
        guard=dict(exit=0,output=checksum('expected error'),expected_error=True)
        response=dict(result,checks=7,details=dict(result['details'],missing_reseau=guard))
        verify(mariner,response)
        guard['exit']=1
        with self.assertRaises(ValueError):verify(mariner,response)
        with self.assertRaises(ValueError):verify(case,dict(result,checks=4))
        with self.assertRaises(ValueError):verify(dict(case,abs_tol=1.0),result)
        with self.assertRaises(ValueError):verify(dict(case,linux_sha256=checksum('')),result)
        same['errors']=1
        with self.assertRaises(ValueError):verify(case,result)

    def test_isis_data_aliases(self):
        from data_environment import clear_data_aliases
        self.put('IsisPreferences',b'Group = DataDirectory\n  Base = $ISISDATA/base\n  Mro = $ISISDATA/mro\n  Temporary = .\nEnd_Group\n')
        isolated={'BASE':'wrong','MRO':'wrong','ISISDATA':'right','TEMPORARY':'scratch','UNRELATED':'keep'}
        clear_data_aliases(isolated,self.root)
        self.assertEqual(isolated,{'ISISDATA':'right','TEMPORARY':'scratch','UNRELATED':'keep'})

    def test_attitude_catalog(self):
        from catalog_check import verify
        header="Object = SpacecraftPointing\nGroup = Dependencies\nSpacecraftClockKernel = $mro/clock\nLeapsecondKernel = $base/clock\nEnd_Group\n"
        self.put('data/mro/clock',b'a')
        self.put('data/base/clock',b'b')
        parent='data/mro/kernels/ck/'
        rows=[]
        for i in range(6):
            name=f'mro_sc_{i}.bc'
            self.put(parent+name,b'fixture')
            rows.append(f'Group = Selection\nTime = ("{i}.000000 TDB",\n "{i}.999999 TDB")\nFile = $mro/kernels/ck/{name}\nType = Reconstructed\nEnd_Group\n')
        content=header+''.join(rows)+'End_Object\nEnd\n'
        self.put(parent+'kernels.0002.db',content.encode())
        root=self.root/'data'
        def candidate(s):
            return self.put('index.db',s.replace('$mro',root.as_posix()+'/mro').replace('/kernels/ck/', '/ker-\n  nels/ck/').replace('\n','\r\n').encode())
        got=verify(candidate(content),root)
        self.assertEqual(len(got['coverage']),6)
        for changed in (content.replace('0.000000','0.000001'),content.replace('sc_2.bc','sc_3.bc'),
                        content.replace('sc_2.bc','sc_x.bc'),content.replace('$base/clock','$mro/clock'),
                        content.replace(rows[1],''),content.replace('Reconstructed','Predicted')):
            with self.assertRaises(ValueError):verify(candidate(changed),root)

    def test_mosaic_border(self):
        import hashlib,struct
        from mosaic_review import match
        edge=hashlib.sha256(struct.pack('<I',0xff7ffffb)*5).hexdigest()
        empty=hashlib.sha256(b'').hexdigest()
        a=dict(common=15,size=[5,4],border_count=5,border_nulls=5,shared_sha256='1'*64,
               border_sha256=edge,geotransform=[0,1,0,0,0,1])
        b=dict(a,size=[5,3],border_count=0,border_nulls=0,border_sha256=empty)
        self.assertTrue(match(a,b))
        for wrong in [dict(a,border_nulls=4),dict(a,border_sha256=empty),dict(a,size=[5,5]),
                      dict(b,shared_sha256='0'*64),dict(b,geotransform=[0,1,0,0,1,1])]:
            self.assertFalse(match(a,wrong))

    def test_class_review_details(self):
        from geometry_review import overlap_diagnostic,explain_class
        ref='MULTIPOLYGON (((1 1,2 1,2 2,1 1)))\nID A\n'
        out='MULTIPOLYGON (((2 1,2 2,1 1,2 1)))\nID A\n'
        self.assertEqual(overlap_diagnostic(ref,out)['vertices'],3)
        for bad in [out.replace('ID A','ID B'),out.replace('2 2','1 2'),
                    out.replace('2 2,1 1','1 1,2 2'),out.replace('2 1)))','3 1)))'),
                    out.replace('2 2','2 2.0'),out.replace('2 2','x y')]:
            self.assertIsNone(overlap_diagnostic(ref,bad))
        for other in (False,True):
            review=dict(status='REVIEW',exit=0,details={})
            a='Driver available [mysql]: 0\n'
            b='Driver available [mysql]: 1\n'
            explain_class('DatabaseFactory',review,a,b+('second issue\n' if other else ''))
            self.assertEqual('extra_driver' in review['details'],not other)
            self.assertEqual(review['status'],'REVIEW')

    def test_meridian_diagnosis_requires_full_hash(self):
        import hashlib
        from geometry_review import explain_class
        ref='Result\nLongitude:   -180.00000\nLatitude: 12.0\n'
        actual=ref.replace('-180','180')
        def sha(s):return hashlib.sha256(s.encode()).hexdigest()
        for delta,errors,digest,valid in [('',1,sha(actual),True),('\n',1,sha(actual),False),
                ('',2,sha(actual),False),('',1,sha(ref),False),(' ',1,sha(actual+' '),False)]:
            review=dict(status='REVIEW',exit=0,details=dict(output=digest,normalized=digest,
                linux_sha256=sha(ref),cross=dict(errors=errors,first=dict(expected='-180.00000',observed='180.00000'))))
            explain_class('UpturnedEllipsoidTransverseAzimuthal',review,ref,actual+delta)
            self.assertEqual(valid,review['details'].get('same_meridian',False))
            self.assertEqual(review['status'],'REVIEW')

    def test_wkb_start_vertex(self):
        import struct
        from geometry_review import difference
        def polygon(points):
            data=struct.pack('<BIII',1,3,1,len(points)+1)
            return (data+b''.join(struct.pack('<dd',*p) for p in points+[points[0]])).hex()
        def compare(a,b):return difference(f'Which is: "{polygon(a)}"\nWhich is: "{polygon(b)}"')
        points=[(0.,0.),(1.,0.),(1.,1.),(0.,1.)]
        self.assertEqual(compare(points,points[1:]+points[:1])['rotation'],1)
        with self.assertRaises(ValueError):compare(points,points[::-1])
        with self.assertRaises(ValueError):compare(points,points[1:])
        with self.assertRaises(ValueError):compare(points,[(0.,-0.),*points[1:]])
        with self.assertRaises(ValueError):compare(points,[(1e-14,0.),*points[1:]])

    def test_change_detection(self):
        self.assertEqual(self.release,identity(self.root,self.digest))
        self.put('results/pending.json',b'example')
        self.assertEqual(self.release,identity(self.root,self.digest))
        for name in (*self.files,'tests/plan.json','validation/science-data.json'):
            with self.subTest(name=name):
                p=self.root/name
                old=p.read_bytes()
                self.put(name,b'other')
                with self.assertRaises(ValueError):identity(self.root,self.digest)
                self.put(name,old)
        with self.assertRaises(ValueError):identity(self.root,'1'*64)
    def test_resume_checks_contents(self):
        for name in self.inputs:
            with self.subTest(name=name):
                # Same length, changed bytes. Resume must reject the old run.
                self.put(name,b'fail')
                with self.assertRaises(ValueError):identity(self.root,self.digest,resuming=True)
                self.put(name,b'mock')
        self.put('data/new.db',b'added')
        with self.assertRaises(ValueError):check_science(self.root)
    def test_optional_file_measurements(self):
        import copy,optional_io
        result=dict(sources={'scene':'abc'},lronacpho={'products':dict(plain='42',selection='42')},
                    rejected={'out_of_range':2},jitterfit=dict(registration=[[1.0]*10],coefficients=[[0.1,0.2]],
                    labels=[[0.001]],residuals=[[0.5]],statistics=dict(Total=1)))
        control=dict(results=result,signature=signature(result))
        plan={'optional_io':control}
        row={'id':'CHECK-filesystem','details':{'optional_io':{'measurements':copy.deepcopy(result),
              'comparison':optional_io.compare(control,result)}}}
        optional_io.validate(plan,row)
        for field in ('registration','labels','residuals','coefficients','statistics'):
            altered=copy.deepcopy(row)
            altered['details']['optional_io']['measurements']['jitterfit'][field]=[]
            with self.assertRaises(ValueError):optional_io.validate(plan,altered)
        for value in [float('nan'),float('inf'),3.0,False]:
            altered=copy.deepcopy(row)
            altered['details']['optional_io']['measurements']['jitterfit']['coefficients'][0][0]=value
            with self.assertRaises(ValueError):optional_io.validate(plan,altered)
        for field in ('rejected','sources','lronacpho'):
            altered=copy.deepcopy(row)
            altered['details']['optional_io']['measurements'][field]={}
            with self.assertRaises(ValueError):optional_io.validate(plan,altered)
        with self.assertRaises(KeyError):optional_io.validate(plan,dict(id=row['id'],details={}))
    def test_staging_inventory(self):
        entries=list(staged(self.root))
        self.assertEqual(len(self.inputs)+2,len(entries))
        self.assertTrue(all(stream(p)==sha for p,sha in entries))
    def test_copy_recovery(self):
        src=self.put('src',b'abcdefgh')
        dst=self.root/'dst'
        self.put('dst.isis-uploading',b'abc')
        self.assertEqual(5,checked_copy(src,dst,filehash(src)))
        self.assertEqual(0,checked_copy(src,dst,filehash(src)))
        self.put('dst',b'ABCDefgh')
        with self.assertRaises(ValueError):checked_copy(src,dst,filehash(src))
        self.assertEqual(dst.read_bytes(),b'ABCDefgh')
        self.put('second.isis-uploading',b'abX')
        with self.assertRaises(ValueError):checked_copy(src,self.root/'second',filehash(src))
        self.assertFalse((self.root/'second').exists())
    def test_manifest_paths(self):
        good=''.join(filehash(self.root/x)+'  '+x+'\n' for x in
                     ('release.json','bin/isis.dll','bin/spiceinit.exe','tests/plan.json'))
        self.put('SHA256SUMS',good.encode())
        self.assertEqual(len(list(entries(self.root))),4)
        for name in ('BIN/ISIS.DLL','/abs','../file',r'D:\path','test:bad','a//b','folder/./file'):
            self.put('SHA256SUMS',(good+'0'*64+'  '+name+'\n').encode())
            with self.assertRaises(ValueError):list(entries(self.root))

    def test_disabled_and_partial_cpp(self):
        suite=dict(groups={'Sample':['A.Passed','A.Failed','A.DISABLED_Check']},
               disabled=['A.DISABLED_Check'],linux={'A.Passed':'PASS','A.Failed':'FAIL'})
        case,=cpp_inventory(suite)
        self.assertEqual(len(case['ids']),2)
        r=dict(case,exit=1,checks=2,cpp={'A.Passed':'PASS','A.Failed':'FAIL'},status='REVIEW',issues={'A.Failed':'assertion'})
        verify(case,r)
        report=summary({'cpp':suite},[r])
        self.assertEqual(report['counts'],{'PASS':1,'FAIL':1})
        self.assertEqual(report['differences'],{})
        self.assertEqual(len(summary({'cpp':suite},[])['pending']),2)
        with self.assertRaises(ValueError):verify(case,dict(r,status='PASS'))
        with self.assertRaises(ValueError):verify(case,dict(r,cpp={'A.Passed':'PASS'}))
    def test_batch_delta(self):
        from batch_delta import compare_batch
        ok={'status':'PASS'}
        issue={'status':'REVIEW','pixels':{'x.cub':dict(status='DIFFERENT',over=8,special=0)}}
        other={'status':'REVIEW','pixels':{'x.cub':dict(status='DIFFERENT',over=3,special=0)}}
        ref=dict(a=ok,b=issue,c=issue,d=issue,e=ok,f=ok,g=ok)
        actual=dict(a=ok,b=ok,c=issue,d=other,e=issue,f={'status':'SKIP'})
        self.assertEqual(compare_batch(ref,actual),dict(matching_passes=1,new_attention=['e'],
            changed_attention=['d'],repeated_attention=['c'],now_pass=['b'],skipped=['f'],missing=['g']))
        with self.assertRaises(ValueError):compare_batch(ref,dict(unexpected=ok))

    def test_returned_disk_batches(self):
        from usb_report import inspect
        import shutil
        disk=self.root/'stick/ISIS-Full-Test'
        self.dump('tests/plan.json',dict(apps={},cases=[],ground={}))
        plan,sha=readplan(self.root)
        from inventory import inventory
        total=len(inventory(plan))
        self.dump('release.json',dict(id=self.release,plan_sha256=sha,test_count=total))
        self.put('SHA256SUMS',b'example')
        self.put('validation/copy-id.txt',b'copy')
        for name in ('tests/plan.json','release.json','SHA256SUMS','validation/copy-id.txt'):
            f=disk/name
            f.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(self.root/name,f)
        self.assertTrue(inspect(self.root,disk)['warnings'])
        name='20260101-000000Z-12345678'
        dest='stick/ISIS-Full-Test/results/'
        self.put(dest+'LATEST.txt',(name+'\n').encode())
        row=dict(id=name,platform='Wine fixture',release=self.release,plan_sha256=sha,total=total,
                 tests=[],selected=0,counts={},completed=0,finished=False)
        self.dump(dest+name+'/run.json',row)
        info=inspect(self.root,disk.parent)
        self.assertEqual(info['latest'],name)
        self.assertEqual(info['batches'][0]['reported'],0)
        self.assertIn('此批次未记录 Windows 实机运行',info['batches'][0]['consistency'])
        self.put(dest+'LATEST.txt',b'../outside')
        self.assertTrue(inspect(self.root,disk)['warnings'])
        self.dump(dest+name+'/run.json',dict(row,platform='Windows fixture',release='incorrect'))
        self.assertTrue(inspect(self.root,disk)['batches'][0]['consistency'])

    def test_retained_manifest(self):
        from publish import manifest
        release=json.loads((self.root/'release.json').read_bytes())
        count,total,digest=manifest(self.root,release,jobs=2)
        self.assertEqual(filehash(self.root/'SHA256SUMS'),digest)
        expected={p.relative_to(self.root).as_posix():p for p in self.root.rglob('*') if p.is_file()}
        self.assertEqual(count,len(expected))
        self.assertEqual(total,sum(p.stat().st_size for p in expected.values()))
        self.assertEqual(set(expected)-{'SHA256SUMS'},{p.relative_to(self.root).as_posix() for p,sha in entries(self.root)})
        with self.assertRaises(FileExistsError):manifest(self.root,release)

    def test_retained_manifest_rejects_changes(self):
        from publish import manifest
        release=json.loads((self.root/'release.json').read_bytes())
        for name in ('tests/run_suite.py','bin/isis.dll','samples/a.cub','validation/science-data.json'):
            old=(self.root/name).read_bytes()
            self.put(name,b'fail')
            with self.assertRaises(ValueError):manifest(self.root,release,jobs=1)
            self.assertFalse((self.root/'SHA256SUMS').exists())
            self.put(name,old)

    def test_windows_delivery_names(self):
        from publish import catalog
        for name in ('data/test','data/TEST','data/aux.txt','data/bad:stream','results/run.json'):
            self.put(name,b'valid')
            if name!='data/test':
                with self.assertRaises(ValueError):catalog(self.root)
                (self.root/name).unlink()

    def test_partial_utf8_report(self):
        from review import readrun
        from inventory import inventory
        plan=dict(apps={v:{'module':'base'}for v in ('stats','campt','spiceinit')},cases=[],ground={})
        entries=inventory(plan)
        tests=['CLI-'+k for k in ('stats','campt','spiceinit')]
        name='20260101-000000Z-12345678'
        env=dict(id=name,platform='Windows fixture',selected=len(tests),total=len(entries),
                 plan_sha256=self.digest,release=self.release,offline=True,tests=tests,finished=False)
        self.dump(name+'/run.json',env)
        def encode(key,bad=False):
            row=dict(next(c for c in entries if c['id']==key),status='PASS')
            return json.dumps(dict(row,digest='0'*64 if bad else signature(row))).encode()+b'\n'
        fragment=encode(tests[0])+encode(tests[1],True)+b'{"id":"CLI-spiceinit","reason":"\xe5\x9b'
        self.put(name+'/results.jsonl',fragment)
        info=readrun(self.root/name,plan,self.digest,self.release)
        self.assertEqual(info['counts'],{'PASS':1})
        self.assertEqual(info['launched'],1)
        self.assertEqual(info['pending'],sorted(tests[1:]))
        self.assertIn('Damaged record CLI-campt',info['consistency'])
        self.assertIn('Invalid line 3 (UnicodeDecodeError)',info['consistency'])

    def test_ring_default_wait(self):
        import watchdog
        plan=dict(ring_watchdog=True)
        r=dict(id=watchdog.GROUP,cpp={watchdog.DEFAULT:'PASS'})
        log=self.put('logs/'+watchdog.LOG,b'output\r\nISIS_RING_WAIT=357116,1,1\r\nend\r\n')
        watchdog.record(plan,r,log)
        watchdog.validate(plan,r,self.root)
        self.assertTrue(r['details']['ring_wait']['expired'])
        self.assertIn('357.116',watchdog.brief(r))
        self.assertEqual(r['cpp'][watchdog.DEFAULT],'PASS')
        log.write_text('ISIS_RING_WAIT=160147,0,1\n')
        with self.assertRaises(ValueError):watchdog.validate(plan,r,self.root)
        watchdog.record(plan,r,log)
        watchdog.validate(plan,r,self.root)
        self.assertFalse(r['details']['ring_wait']['expired'])
        for text in ('no marker','ISIS_RING_WAIT=1200034,1,0\n','ISIS_RING_WAIT=300120,1,1\n'*2):
            log.write_text(text)
            with self.assertRaises(ValueError):watchdog.record(plan,r,log)
        failed=dict(id=watchdog.GROUP,cpp={watchdog.DEFAULT:'FAIL'})
        log.write_text('program could not start')
        watchdog.record(plan,failed,log)
        watchdog.validate(plan,failed,self.root)
        log.write_text('ISIS_RING_WAIT=1200337,1,0\n')
        watchdog.record(plan,failed,log)
        watchdog.validate(plan,failed,self.root)
        self.assertFalse(failed['details']['ring_wait']['finished'])
        self.assertIn('FAIL',watchdog.brief(failed))

    def test_returned_kit_upgrade_preserves_history_and_resumes(self):
        import update_usb as u,shutil
        from unittest.mock import patch
        base=self.root
        old=base/'old'
        new=base/'new'
        backup=base/'backup'
        usb=base/'removable'
        actual=usb/u.KIT
        for version,folder in [('old',old),('new',new)]:
            step=self.put(version+'/tests/plan.json',version.encode())
            self.dump(version+'/release.json',dict(id=version,plan_sha256=filehash(step)))
            self.put(version+'/validation/copy-id.txt',version.encode())
            for f in ('data/rock.cub','data/shared/large.cub','bin/spiceinit.exe','tools/x.txt'):
                self.put(version+'/'+f,f.encode())
            self.put(version+'/bin/isis.dll',version.encode())
            self.put(version+'/tools/'+version+'.txt',b'other')
            self.put(version+'/SHA256SUMS',''.join(filehash(folder/n)+'  '+n+'\n' for n in sorted(u.listing(folder))).encode())
        shutil.copytree(old,actual)
        (actual/'results').mkdir()
        (actual/'results/LATEST.txt').write_bytes(b'old-run')
        for k in u.IDENTITY|{'results/LATEST.txt'}:
            dst=backup/u.KIT/k
            dst.parent.mkdir(exist_ok=True,parents=True)
            shutil.copy2(actual/k,dst)
        (backup/'returned-SHA256SUMS').write_text(''.join(filehash(backup/u.KIT/k)+'  '+k+'\n' for k in sorted(u.listing(backup/u.KIT))))
        proof=dict(bad=[],stamps={k:[(actual/k).stat().st_size,(actual/k).stat().st_mtime_ns,filehash(actual/k)]
                                   for k in u.listing(actual)})
        args=usb,old,new,backup,proof,lambda:None
        stray=actual/'local-note.txt'
        stray.write_bytes(b'x')
        with self.assertRaises(ValueError):u.refresh(*args)
        self.assertTrue(stray.is_file())
        stray.rename(base/'saved-note')
        with patch.object(u,'validate',side_effect=InterruptedError):
            with self.assertRaises(InterruptedError):u.refresh(*args)
        self.assertFalse(actual.exists())
        u.refresh(*args)
        archived,=usb.glob('Previous-Results-*/ISIS-Full-Test')
        self.assertEqual((archived/'results/LATEST.txt').read_bytes(),b'old-run')
        self.assertEqual((archived/'bin/isis.dll').read_bytes(),b'old')
        self.assertFalse(any((actual/'results').iterdir()))
        self.assertEqual(u.manifest(new),u.manifest(actual))
        self.assertEqual(u.listing(new),u.listing(actual))

    def test_isolated_logs_cannot_replace_group_failure(self):
        import crash_diagnostics as iso
        case=dict(kind='upstream-cpp',ids=['A.B','A.C'],group='Group',id='CPP-Group')
        row=dict(case,status='FAIL',exit=0xc0000005,checks=0,isolated={})
        self.assertTrue(iso.needed(case,row))
        self.assertFalse(iso.needed(case,dict(row,exit=-10001)))
        for i,key in enumerate(case['ids'],1):
            p=self.put(iso.filename(case,i),key.encode())
            row['isolated'][key]=dict(ids=[key],group='Group',status='PASS',checks=1,exit=0,
                                      issues={},cpp={key:'PASS'},log_sha256=filehash(p))
        iso.validate(case,row,self.root)
        self.assertEqual(row['status'],'FAIL')
        self.assertNotIn('cpp',row)
        self.assertIn('0xC0000005',iso.brief(row)[0])
        with self.assertRaises(ValueError):iso.validate(case,dict(row,status='PASS'),self.root)
        self.put(iso.filename(case,2),b'different')
        with self.assertRaises(ValueError):iso.validate(case,row,self.root)

    def test_camera_bearing_independent_vectors(self):
        from field_checks import azimuth
        fields=dict(planetocentriclatitude=0.,positiveeast360longitude=359.999,
            subspacecraftlatitude=0.,subspacecraftlongitude=0.001,subspacecraftgroundazimuth=90.)
        self.assertEqual(azimuth(fields)['rejected'],0)
        fields.update(subspacecraftlongitude=359.998,subspacecraftgroundazimuth=270.)
        self.assertEqual(azimuth(fields)['rejected'],0)
        fields.update(subspacecraftgroundazimuth=270.0000002)
        self.assertEqual(azimuth(fields)['rejected'],1)
        fields.update(subspacecraftlongitude=359.999)
        with self.assertRaises(ValueError):azimuth(fields)

    def test_hardware_retest_is_separate(self):
        from retest_report import inventory,save,check,TARGETS,CRASH
        from field_checks import evaluate,verify,table_check
        inventory([dict(id=v) for v in TARGETS])
        with self.assertRaises(ValueError):inventory([dict(id=v) for v in TARGETS[1:]])
        plan={'field_checks':{'sun':{'et':12.,'longitude':143.}}}
        row=dict(id='WEB-Terrain',status='REVIEW',ground={'numbers':{'ephemeristime':12.,'solarlongitude':143.}})
        evaluate(plan,row,self.root)
        self.assertEqual(row['status'],'REVIEW')
        rows=[row,dict(id=CRASH[0],status='FAIL'),dict(id=CRASH[1],status='PASS')]
        info=save(self.root,plan,rows)
        self.assertEqual(info['counts'],dict(FAIL=1,PASS=1,REVIEW=1,NOT_RUN=29))
        self.assertTrue(check(self.root,plan,rows,info))
        self.put('retest.tsv',b'changed')
        self.assertFalse(check(self.root,plan,rows,info))
        row['status']='PASS'
        row['ground']['numbers']['solarlongitude']+=1.e-6
        with self.assertRaises(ValueError):verify(plan,row)
        evaluate(plan,row,self.root)
        self.assertEqual(row['status'],'REVIEW')
        header=['Filename','UTC']+['n'+str(i) for i in range(40)]
        data=[header,['file.cub','2000Z']+['1']*40,['file.cub','2001Z']+['1']*40]
        ctrl={'csv':'\n'.join(','.join(r) for r in data)}
        data[2][2]='1.00000001'
        result=table_check(ctrl,data)
        self.assertEqual((result['numeric'],len(result['changes']),result['rejected']),(80,1,0))
        data[1][1]='2001Z'
        data[2][2]='1.000001'
        self.assertEqual(table_check(ctrl,data)['rejected'],2)
        data[2][2]='nan'
        with self.assertRaises(ValueError):table_check(ctrl,data)

    def test_interrupted_journal(self):
        name='20260101-000000Z-12345678'
        self.put('LATEST.txt',name.encode())
        env=dict(id=name,platform='Windows fixture',plan_sha256=self.digest,headless=False,
                 release=self.release,total=4,offline=True,tests=['A','B','C','D'])
        selected=[dict(id=i,app='spiceinit',kind='interface') for i in env['tests']]
        self.dump(name+'/run.json',env)
        journal=b''
        for c,s in zip(selected,['PASS','REVIEW','FAIL','PASS']):
            r=dict(c,status=s)
            journal+=json.dumps(dict(r,digest=signature(r) if c['id']!='D' else '0'*64)).encode()+b'\n'
        self.put(name+'/results.jsonl',journal+b'{"id":')
        current=dict(env,offline=False)
        prev,reused=previous(self.root,env['platform'],selected,current,self.plan)
        self.assertEqual(prev,name)
        self.assertEqual(set(reused),{'A'})
        self.assertTrue(current['offline'])
        with self.assertRaises(ValueError):previous(self.root,env['platform'],selected,dict(current,release='old'),self.plan)
        with self.assertRaises(ValueError):previous(self.root,'Wine test',selected,current,self.plan)

if __name__=='__main__':unittest.main()
