"""Positive Makefile cases not covered by the first pass, including larger flight data."""
from edgecases import *
from testplan import steps

def commands(key,app):
    params={}
    actions=[]
    for raw in body(key).splitlines():
        vari=re.fullmatch(r'(FILE|IMAGEBASE)\s*=\s*([A-Za-z0-9_.-]+)',raw)
        if vari:params[vari[1]]=vari[2]
        line=expanded(raw)
        for k,v in params.items():line=line.replace('$('+k+')',v).replace('$'+'{'+k+'}',v)
        match=re.search(r'\$\(APPNAME\)\s+(.*)',line)
        if not match:continue
        args=match[1]
        if app=='camtest':args=re.sub(r'-log=output/\w+\.pvl','',args)
        if app=='isisui':
            op,args=args.split(None,1)
            if op not in ('circle','gradient','ratio'):raise ValueError(op)
            actions.append([app,op,*fields(args)])
        else:
            actions.append([app,*fields(args)])
    return actions

def cases():
    rows=[]
    for key in remaining():
        d=Path(key)
        app=d.parents[1].name
        test=d.name
        inputs={k:v for k,v in fixtures(key).items() if not Path(k).name.startswith('._')}
        suffix=app+'-'+test
        if app not in apps:raise ValueError(app)
        c=dict(id='R-'+suffix,app=app,kind='upstream',source=key,inputs=inputs)
        if app in ('appjit','blend','lineeq','makeflat','cnetadd','cnetnewradii','cnettable','coreg',
                   'mrf2pds','hiccdstitch','hijitter','histitch','pds2hideal','thmproc','rososiris2isis','rosvirtis2isis'):
            if test=='errors':continue
            steps_=steps(src.parent/key/'Makefile',app,True)
            if not steps_:raise ValueError(suffix)
            if app=='blend':
                files=sorted((k for k in inputs if k.endswith('.cub')),reverse=True)
                c['write']={'fromlist.lis':'\n'.join(files)+'\n'}
            if app=='pds2hideal':
                steps_.append(['cubediff','from=output/uncompressed_lbl.cub','from2=output/compressed_img.cub','to=output/comparisonTruth.txt'])
            if app in ('cnetadd','cnetnewradii','coreg'):
                outputs=[v.split('=',1)[1] for step in steps_ for v in step if v.lower().startswith('onet=')]
                for n,v in enumerate(outputs):steps_.append(['cnetbin2pvl','from='+v,'to=output/converted-'+str(n)+'.pvl'])
            if app in ('rososiris2isis','rosvirtis2isis'):
                to=next(v[3:] for v in steps_[-1] if v.lower().startswith('to='))
                steps_.append(['catlab','from='+to,'to=output/labels.pvl'])
            if app in ('hijitter','appjit','thmproc','cnetadd','hiccdstitch'):c['timeout']=1800
        elif app in ('fx','isisui','lronacecho','lrowaccal','mdiscal','camtest'):
            if test in ('errors','dummy'):continue
            steps_=commands(key,app)
            if app=='lrowaccal':c['timeout']=600
            if app=='fx' and test=='filelistattributes':
                c['write']={'output/vims.lis':'input/vims1+1\ninput/vims2+100\n'}
            if app=='isisui':c['matches']=[r'Group\s*=\s*UserParameters']
            if app=='mdiscal':
                model='Dark model correction can not be used when the exposure duration exceeds 1000 milliseconds. Changing dark correction method to STANDARD.'
                nodark='There are no valid dark current pixels and the dark model correction can not be used when the exposure duration exceeds 1000 milliseconds. Changing dark correction method to NONE.'
                invalid='There are no valid dark current pixels which are required for {} calibration. Changing dark correction method to MODEL.'
                # Only the first cube has dimensions consistent with its binning.
                # Stock inputs 2-5 have deliberately edited labels, see Makefile.
                warnings=[[model],[invalid.format('LINEAR'),nodark],[invalid.format('STANDARD'),nodark],[nodark],[]]
                assert len(steps_)==len(warnings)
                for index,(step,required) in enumerate(zip(steps_,warnings),1):
                    row=dict(c,id=c['id']+'-'+str(index),steps=[step],warnings_by_step=[required],reference_fix=app)
                    if index>1:
                        row.update(kind='negative',expected_error={'exit':2,'after':0,'absent':[],
                                   'pattern':r'\*\*USER ERROR\*\* The number of lines in the input cubes must match\.'})
                    else:
                        row.update(required=['output/model_longExposure.cub'],matches=[r'DarkCurrentModel\s*=\s*STANDARD'])
                    rows.append(row)
                continue
        elif app in ('lrowacpho','junocam2isis'):
            steps_=commands(key,app)
            if app=='junocam2isis':
                c['required']=[next(t[3:] for t in steps_[0] if t.lower().startswith('to='))[:-4]+'.lis']
        elif app=='desmile':
            steps_=[]
            for line in body(key).splitlines():
                if line.startswith(('$(APPNAME) ','catlab ')):
                    op,args=line.split(None,1)
                    args=args.replace('$$NewHorizons/calibration/','@data@/newhorizons/calibration/')
                    steps_.append([app if op=='$(APPNAME)' else 'catlab',*fields(expanded(args))])
            c['timeout']=900
        elif app=='socetframesettings' and test not in ('lev2','noblobs'):
            steps_=[]
            for line in body(key).splitlines():
                if not line.startswith('$(APPNAME) '):continue
                names=fields(expanded(line.split('ss_project=')[0].split(None,1)[1]))
                assert names[0][5:] in inputs and names[1].startswith('to=output/') and len(names)==2
                steps_.append([app,*names,r'ss_project=D:\data\TEST','ss_img_loc=TEST',
                               'ss_input_path=E:\\IMAGES\\TEST\\','ss_cam_calib_path=C:\\SOCET_SET_5.6.0\\internal_dbs\\CAM\\'])
            c['required']=[step[2][3:] for step in steps_]
        elif app=='isisminer':
            # A reviewed stock local config, limited to PvlReader, Calculator and CsvWriter.
            types=re.findall(r'(?im)^\s*Type\s*=\s*(\w+)',Path(inputs['input/badgeomfix.conf']).read_text())
            if types!=['PvlReader','Calculator','CsvWriter']:raise ValueError(types)
            steps_=[['@list','input/*.pvl','output/badgeomfix_data.lis'],['isisminer','config=input/badgeomfix.conf',
                    'parameters=fromlist:output/badgeomfix_data.lis@tocsv:output/badgeomfix.csv']]
            c['required']=['output/badgeomfix.csv']
        elif app=='mdisedrinfo':
            inputs['input/EW0031509051D.cub']=str(w/'official/isis/src/messenger/unitTestData/EW0031509051D.cub')
            steps_=[['mdisedrinfo','from=input/EW0031509051D.cub','keylist=input/mdispdskeys.lis','to=output/mdisedrinfo.txt','pvl=output/edr.pvl']]
        elif app=='isiscomplete':
            steps_=[[app,n] for n in ('isiscomplete','mirror','isisui','qview','fx')]
            steps_.append([app,'isiscomplete','mirror','qview','fx'])
            c['matches']=[r'complete\s+'+n for n in ('mirror','isisui','qview','fx')]
        elif app=='socetframesettings' and test in ('lev2','noblobs'):
            name=next(p for p in inputs if p.lower().endswith('.cub'))
            steps_=[[app,'from='+name,'to=output/settings.txt',r'ss_project=D:\data\TEST','ss_img_loc=TEST',
                      'ss_input_path=E:\\IMAGES\\TEST\\','ss_cam_calib_path=C:\\SOCET_SET_5.6.0\\internal_dbs\\CAM\\']]
            c.update(kind='negative',expected_error={'exit':2,'after':0,'absent':['output/settings.txt'],
                'pattern':r'input image .* is a map projected, level 2, cube' if test=='lev2' else
                          r'does not contain needed SPICE blobs\.\s+Please run spiceinit on the image with attach=yes'})
        else:continue
        assert steps_ and any(s[0]==app for s in steps_)
        c['steps']=steps_
        rows.append(c)
    # The fourth invocation in bits is a shell condition that expects a rejection.
    original=next(row for row in json.loads((build/'official_cases.json').read_bytes()) if row['id']=='T-mdis2pds-bits')
    rows.append(dict(id='R-mdis2pds-bits24',app='mdis2pds',kind='negative',source=original['source'],
                     inputs=original['inputs'],steps=[['mdis2pds','from=input/EN0108840044M.cal.cub','to=output/output04bit','bits=24']],
                     expected_error={'exit':2,'after':0,'pattern':r'\[24\] is not a supported bit length\.','absent':['output/output04bit.IMG']}))
    return rows
if __name__=='__main__':
    data=cases()
    update(build/'remaining_cases.json',json.dumps(data,indent=1)+'\n')
    print('Additional workflows',len(data),sum(len(c['steps']) for c in data),'steps')
