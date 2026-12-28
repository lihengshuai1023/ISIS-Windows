"""Independent checks for cropped CTX ephemerides and appended ringspt rows."""
import csv,io,math

RING='T-ringspt-imagePosition'
TABLE='output/appendedOutput_tmp.txt'
CTX={'S-CTX-caminfo':'report.pvl','S-CTX-stats-outputs':'attached.pvl',
     'S-CTX-ellipsoid':'ground.pvl','S-CTX-user':'ground.pvl','S-CTX-system':'ground.pvl'}
WEB={'WEB-Terrain','WEB-loopback','WEB-USGS'}
THEMIS='S-geom-themis-V05642009RDR'

def azimuth(fields):
    # Project the target vector onto the local east and north unit vectors.
    # Independent of the C++ half-angle calculation and its quadrant logic.
    lat,lon,sub_lat,sub_lon=map(math.radians,[float(fields[k]) for k in (
        'planetocentriclatitude','positiveeast360longitude','subspacecraftlatitude','subspacecraftlongitude')])
    vec=(math.cos(sub_lat)*math.cos(sub_lon),math.cos(sub_lat)*math.sin(sub_lon),math.sin(sub_lat))
    east=(-math.sin(lon),math.cos(lon),0.)
    north=(-math.sin(lat)*math.cos(lon),-math.sin(lat)*math.sin(lon),math.cos(lat))
    dot=lambda axis:math.fsum(a*b for a,b in zip(vec,axis))
    x,y=dot(east),dot(north)
    if not math.isfinite(x+y) or math.hypot(x,y)<1.e-10:raise ValueError('Undefined azimuth')
    angle=math.degrees(math.atan2(x,y))%360.
    value=float(fields['subspacecraftgroundazimuth'])
    if not 0.<=value<360.:raise ValueError('Invalid ground azimuth')
    err=abs(math.remainder(value-angle,360.))
    return dict(observed=value,projected=angle,azimuth_error_deg=err,rejected=int(err>1.e-8))

def table_check(control,actual):
    expected=list(csv.reader(io.StringIO(control['csv'])))
    if len(expected)!=3 or len(expected[0])!=42 or len(set(expected[0]))!=42:
        raise ValueError('Invalid ringspt reference')
    if len(actual)!=len(expected) or actual[0]!=expected[0] or any(len(row)!=42 for row in actual):
        raise ValueError('Different ringspt columns, headers or row count')
    changes=[]
    numeric=0
    rejected=0
    for n,(a,b) in enumerate(zip(expected[1:],actual[1:]),1):
        for column,x,y in zip(expected[0],a,b):
            delta=None
            if column not in ('Filename','UTC'):
                delta=abs(float(x)-float(y))
                if not math.isfinite(delta):raise ValueError('Invalid ringspt number')
                numeric+=1
            if x!=y:
                changes.append(dict(row=n,field=column,reference=x,observed=y,delta=delta))
                if delta is None or delta>1.e-7:rejected+=1
    return dict(table=actual,numeric=numeric,changes=changes,rejected=rejected,
                maximum=max((v['delta'] or 0 for v in changes),default=0))

def calculate(control,row,table=None):
    key=row['id']
    if key==THEMIS and control.get('ground_azimuth'):
        return azimuth(row['observed']['files']['location.pvl']['numbers'])
    if key==RING:
        if not isinstance(table,list):raise ValueError('Missing ringspt table')
        measurement=table_check(control,table)
        # Recompute the original content hash as well. This control supplements
        # the strict comparison; it cannot turn a prior mismatch into a pass.
        from products import hash_text
        import re
        lines=[','.join(fields) for fields in table]
        normalized='\n'.join(re.sub(r'([a-zA-Z]:)?(?:[^\s,]*/)+([^/,\s]+)',r'\2',s) for s in lines)
        if hash_text(normalized)!=row['observed']['files'][TABLE]['content']['text_sha256']:
            raise ValueError('Returned ringspt columns differ from raw record')
        return measurement
    if key in WEB:
        fields=row['ground']['numbers']
    elif key in CTX:
        fields=row['observed']['files'][CTX[key]]['numbers']
    else:return None
    oracle=control['sun']
    at=float(fields['solarlongitude'])
    if not math.isfinite(at):raise ValueError('Nonfinite solar longitude')
    epoch=fields.get('ephemeristime')
    if (key in WEB or CTX[key]=='ground.pvl') and (
            epoch is None or not math.isclose(epoch,oracle['et'],rel_tol=0,abs_tol=1.e-5)):
        raise ValueError('Wrong CTX image time')
    err=abs(at-oracle['longitude'])
    return dict(observed=at,direct=oracle['longitude'],error_deg=err,epoch=epoch,
                rejected=int(err>1.e-8))

def evaluate(plan,row,cwd):
    control=plan.get('field_checks')
    if not control or row['status'] not in ('PASS','REVIEW'):return
    table=None
    if row['id']==RING:
        with (cwd/TABLE).open('r',encoding='utf-8-sig',newline='') as stream:
            table=list(csv.reader(stream))
    measurement=calculate(control,row,table)
    if measurement is None:return
    row['field_check']=measurement
    if measurement['rejected'] and row['status']=='PASS':
        row.update(status='REVIEW',reason='Independent ringspt or solar longitude check failed')

def verify(plan,row):
    if not plan.get('field_checks'):return
    review=row.get('field_check')
    check=calculate(plan['field_checks'],row,review.get('table') if review else None)
    if row['id']==THEMIS and check is not None and review:
        # Python uses the system libm. A small last-bit difference between
        # its sine and cosine implementations propagates through the short
        # ground baseline. Recheck the verdict independently and retain the
        # original 1e-8 degree cutoff on both platforms.
        if (set(check)!=set(review) or check['rejected']!=review['rejected']
                or check['observed']!=review['observed']
                or not math.isclose(check['projected'],review['projected'],rel_tol=0.,abs_tol=5.e-11)
                or abs(math.remainder(review['observed']-review['projected'],360.))!=review['azimuth_error_deg']
                or int(review['azimuth_error_deg']>1.e-8)!=review['rejected']):
            raise ValueError('Invalid THEMIS bearing calculation')
        check=review
    if check!=review or (review and review['rejected'] and row['status']=='PASS'):
        raise ValueError('Invalid independent field result for '+row['id'])
