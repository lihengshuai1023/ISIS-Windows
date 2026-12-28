"""Exercise the ISIS windows with real data. Use only isolated copies."""
import json,re,shutil
import xml.etree.ElementTree as ET

def run(root,folder,env,app,log,project=False):
    from driver import run_process
    env.update(ISIS_WIN_GUI_TEST='1',ISIS_WIN_GUI_CASE=app)
    (folder/'cache').mkdir(exist_ok=True)
    shutil.copyfile(root/'etc/SpiceQL/spiceqldb.hdf',folder/'cache/spiceqldb.hdf')
    scenes={
        'qnet':(['cube1','cube2','cube3'],[],'qnet 16 41 3'),
        'cneteditor':(['cube1','cube2','cube3'],['in.net','cubes.lis'],'cneteditor 16 41'),
        'qtie':(['cube1map','cube1'],[],'qtie 2 547x484 480x480 0'),
        'qmos':(['cube1','cube2'],['cube1.cub','cube2.cub'],'qmos 2'),
        'ipce':([],[],'ipce saved')
    }
    cubes,args,scene=scenes[app]
    if project:
        env['ISIS_WIN_IPCE_CONTENT']='1'
        cubes=['cube1','cube2','cube3']
        scene+=' 3 16 41 basemap templates display'
        shutil.copyfile(root/'samples/network/cube1map.cub',folder/'cube1map.cub')
        templates={'maps':root/'appdata/templates/maps/equirectangular.map',
                   'registrations':root/'appdata/templates/autoreg/default.def'}
        for template in templates.values():shutil.copyfile(template,folder/template.name)
    for name in cubes:
        filename=name+'.cub'
        shutil.copyfile(root/'samples/network'/filename,folder/filename)
    if app in ('qnet','cneteditor') or project:
        shutil.copyfile(root/'samples/upstream/threeImageNetwork/controlnetwork.net',folder/'in.net')
        (folder/'cubes.lis').write_text(''.join((folder/(k+'.cub')).as_posix()+'\n' for k in cubes),encoding='utf8')
    result={'status':'FAIL','checks':0,'scenes':[]}
    def observe(arguments,expected):
        cmd=[str(root/'bin'/(app+'.exe')),*arguments]
        proc=run_process(cmd,folder,env,600 if project else 240)
        text=proc.pop('text')
        with log.open('a',encoding='utf8') as stream:
            stream.write(text[-100000:]+'\n')
        win=re.search(r'^ISIS_VISIBLE_WINDOWS=(.*)$',text,re.M)
        views=json.loads(win[1]) if win else []
        marker=re.search(r'^ISIS_SCENE=(.*)$',text,re.M)
        actual=marker[1].strip() if marker else ''
        result['scenes'].append(dict(proc,windows=views,observed=actual,expected=expected))
        for valid,reason in [
            (proc['exit']==0,'exit '+str(proc['exit'])),
            (not any('message' in v for v in views),'Dialog error'),
            (any(v['width']>120 and v['height']>80 for v in views),'No application window'),
            (not re.search(r'\*\*(?:PROGRAMMER )?ERROR\*\*|Traceback \(most recent call last\)',text),'Error log'),
            (actual==expected,'Expected data not loaded: '+expected)]:
            if not valid:
                result.update(reason=reason,detail=text[-1300:])
                return False
            result['checks']+=1
        return True
    if not observe(args,scene):return result
    if app=='ipce':
        workspace=folder/'workspace'
        for kind in ('project','history','warnings','directory'):
            if ET.parse(workspace/(kind+'.xml')).getroot().tag!=kind:
                result.update(reason='Invalid '+kind+'.xml')
                return result
            result['checks']+=1
        if not (workspace/'ipce.config').is_file():
            return dict(result,reason='Project settings file not saved')
        if not observe([workspace.as_posix()],scene.replace('ipce saved','ipce reopened',1)):return result
        if project:
            def ids(node):return [el.get('id','').strip('{}').lower() for el in node]
            base=workspace/'images/import1'
            images=ET.parse(base/'images.xml').getroot().findall('image')
            nets=ET.parse(workspace/'cnets/import1/controlNetworks.xml').getroot().findall('controlNet')
            shapes=ET.parse(workspace/'shapes/import1/shapes.xml').getroot().findall('shape')
            current=ids(images+nets+shapes)
            seen=[s.lower().replace('{','').replace('}','').split(',') for s in
                re.findall(r'^ISIS_PROJECT_IDS=([a-f0-9{},\-]+)',log.read_text(encoding='utf8'),re.M|re.I)]
            if (len(images)!=3 or len(nets)!=1 or len(shapes)!=1 or len(set(current))!=5 or
                any(not re.fullmatch(r'[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}',s) for s in current) or
                seen!=[current,current]):
                return dict(result,reason='Project identifiers changed or missing')
            result['checks']+=6
            result['project']={'images':len(images),'controls':len(nets),'basemaps':len(shapes),
                               'templates':len(templates),'display_preserved':True,'preserved_ids':True}
            # Verify actual image files inside the new project. Opening an ecub
            # alone can also work with an unintended absolute reference.
            import hashlib
            def digest(file):
                with file.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
            for kind,template in templates.items():
                dest=workspace/'templates'/kind/'import1'
                entries=ET.parse(dest/'templates.xml').getroot().findall('template')
                if (len(entries)!=1 or entries[0].get('templateType')!=kind or
                    entries[0].get('fileName')!=template.name or digest(dest/template.name)!=digest(template)):
                    return dict(result,reason='Missing or changed template '+kind)
                result['checks']+=1
            for k in cubes+['cube1map']:
                directory=workspace/'shapes/import1' if k=='cube1map' else base
                file=directory/(k+'.cub')
                if not (directory/(k+'.ecub')).is_file() or not file.is_file() or digest(file)!=digest(folder/(k+'.cub')):
                    return dict(result,reason='Missing or changed project image '+k)
                result['checks']+=1
    result.update(status='PASS')
    return result
