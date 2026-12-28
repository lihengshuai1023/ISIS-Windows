"""USGSCSM's own ISDs with correctly sized constant cubes.
These test the geometry models. They are not scientific intensity measurements.
"""
from custom import *

def models():
    for f in sorted((dep/'usgscsm/tests/data').glob('*.json')):
        try:info=json.loads(f.read_bytes())
        except ValueError:continue
        if not isinstance(info,dict) or 'image_lines' not in info:continue
        name=f.stem
        body='Moon' if name in ('lroWacPushFrame','orbitalSar','toughLroNacLineScan') else 'Vesta' if name=='dawnfc_radtan' else 'Mars'
        ns,nl=[info['image_'+i] for i in ('samples','lines')]
        target=' targetname='+body
        if name in ('orbitalLineScan','flippedOrbitalLineScan','orbitalPushFrame'):target=''
        line=nl/2+0.5
        if name in ('orbitalLineScan','flippedOrbitalLineScan'):line=9.0
        if name=='orbitalPushFrame':line=6.5
        path='sensor.cub'
        case('model-'+name,'csminit',{'model.json':f},[
            f'makecube to={path}+8bit pixels=value value=1 samples={ns} lines={nl} bands=1',
            f'csminit from={path} isd=model.json{target}',
            f'campt from={path} sample={ns/2+0.5} line={line} to=ground.pvl'],
            required=['ground.pvl'],kind='sensor-model',timeout=300)
        if 'projection' in info:
            plan[-1].update(reference_fix='csminit',reference_plugin='projected-height')
        # In the USGSCSM synthetic orbital fixtures, the supplied remote
        # imaging ray points away from the analytic intercept. The projected
        # constant-velocity fixture also has incompatible sphere radii
        # (10 m and 3396190 m). ISIS should refuse this ground lookup.
        # Exercise construction and the plugin API separately for each ISD.
        if name in ('flippedOrbitalLineScan','orbitalLineScan','orbitalPushFrame','constVelocityProj'):
            c=plan[-1]
            c['steps'].insert(2,['catlab','from=sensor.cub','to=model.pvl'])
            c.update(kind='negative',required=['sensor.cub','model.pvl'],
                expected_error={'exit':1,'after':3,'pattern':r'Requested position does not project in camera model; no surface intersection','absent':[]})
if __name__=='__main__':
    models()
    finish('cameras')
