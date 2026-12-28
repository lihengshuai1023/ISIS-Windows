"""Compare the two Linux raster baselines, then relate them to the actual run.

Hash both decompressed streams. Reproduce the strict integer and floating
tolerance independently, without invoking any ISIS command. No status changes.
"""
import argparse,collections,gzip,hashlib,json,math
from pathlib import Path

def read(path):return json.loads(path.read_bytes())
def sha(path):
    with path.open('rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()

def difference(folder,first,second,shape,encoding):
    import numpy as np
    nx,ny,nb=shape
    if (first['types']!=second['types'] or len(first['types'])!=nb or
        first['samples']!=second['samples'] or first['samples']!=nx*ny*nb):
        raise ValueError('Unexpected type, shape or band count')
    import re
    def stream(item):
        tag=item['sha256']
        if not re.fullmatch('[0-9a-f]{64}',tag):raise ValueError('Bad key')
        return gzip.open(folder/tag[:2]/(tag+'.gz'),'rb')
    left=hashlib.sha256()
    right=hashlib.sha256()
    changed=exceeds=special=raw_changes=0
    maximum=0
    first_outside=None
    bounds={}
    with stream(first)as f,stream(second)as g:
        for band,name in enumerate(first['types'],1):
            if name not in ('<f4','<i2','|u1'):raise ValueError('Review comparison type '+name)
            dtype=np.dtype(name)
            stripe=max(1,524288//nx)
            for start in range(0,ny,stripe):
                count=nx*min(stripe,ny-start)
                length=count*dtype.itemsize
                a=f.read(length)
                b=g.read(length)
                if len(a)!=length or len(b)!=length:raise ValueError('Truncated baseline')
                left.update(a)
                right.update(b)
                if a==b:continue
                ia=np.frombuffer(a,dtype)
                ib=np.frombuffer(b,dtype)
                word='<u'+str(dtype.itemsize)
                raw_changes+=int(np.count_nonzero(ia.view(word)!=ib.view(word)))
                diff=ia!=ib
                if dtype.kind=='f':diff&=~(np.isnan(ia)&np.isnan(ib))
                which=np.flatnonzero(diff)
                if not which.size:continue
                changed+=int(which.size)
                x=np.asarray(ia[which],dtype='float64')
                y=np.asarray(ib[which],dtype='float64')
                mag=np.maximum(np.abs(x),np.abs(y))
                forbidden=~np.isfinite(mag)|(mag>1e30)
                if encoding and dtype.kind=='i':forbidden|=(np.minimum(x,y)<-32752)
                special+=int(forbidden.sum())
                distances=np.abs(x-y)
                if np.any(~forbidden):maximum=max(maximum,float(distances[~forbidden].max()))
                bad=forbidden|(distances>2e-6*np.maximum(1.,mag))
                if dtype.kind in 'ui':bad.fill(True)
                sites=which[bad]
                if not sites.size:continue
                exceeds+=int(sites.size)
                lines,samples=np.divmod(sites,nx)
                if not first_outside:
                    index=int(sites[0])
                    first_outside=dict(band=band,line=int(lines[0])+start+1,sample=int(samples[0])+1,
                              original=str(ia[index]),amended=str(ib[index]))
                region=bounds.setdefault(str(band),dict(samples=[nx,0],lines=[ny,0],outside=0))
                region['outside']+=int(sites.size)
                for axis,values,offset in [('samples',samples,1),('lines',lines,1+start)]:
                    region[axis][0]=min(region[axis][0],int(values.min())+offset)
                    region[axis][1]=max(region[axis][1],int(values.max())+offset)
        if f.read(1) or g.read(1) or left.hexdigest()!=first['sha256'] or right.hexdigest()!=second['sha256']:
            raise ValueError('Linux reference hash or length mismatch')
    result=dict(original=left.hexdigest(),amended=right.hexdigest(),samples=nx*ny*nb,shape=shape,
        raw_changes=raw_changes,changed=changed,outside=exceeds,special=special,max_valid=maximum,
        first_outside=first_outside,bounds_1_based=bounds)
    if encoding:
        result.update(encoding=encoding,max_dn=abs(encoding['scale'])*maximum)
    return result

def pairs(plan):
    for c in plan['cases']:
        if 'dem_pair'not in c:continue
        alt=c['dem_pair']
        if c['pixels'].keys()!=alt['pixels'].keys():raise ValueError('Missing baseline product')
        for name,base in c['pixels'].items():
            file=c['reference']['files'][name]
            other=alt['reference']['files'][name]
            if file['raster']['shape']!=other['raster']['shape'] or file.get('encoding')!=other.get('encoding'):
                raise ValueError('Different grids or radiometric encodings '+c['id']+' '+name)
            yield c['id'],name,base,alt['pixels'][name],file['raster']['shape'],file.get('encoding')

def prepare(kit):
    release=read(kit/'release.json')
    filepath=kit/'tests/plan.json'
    if release['plan_sha256']!=sha(filepath):raise ValueError('Different plan')
    rows={}
    for key,name,a,b,shape,conversion in pairs(read(filepath)):
        rows.setdefault(key,{})[name]=difference(kit/'validation/pixels',a,b,shape,conversion)
    count=[image for cases in rows.values() for image in cases.values()]
    totals={key:sum(row[key]for row in count)for key in ('samples','raw_changes','changed','outside','special')}
    if (release['second_control_workflows']!=len(rows) or release['second_control_images']!=len(count)
        or release['second_control_pixels']!=totals['samples']):
        raise ValueError('Missing reference streams')
    return dict(build=release['id'],plan_sha256=sha(filepath),tool=sha(Path(__file__)),images=len(count),totals=totals,
                scope='Linux stock and amended raster streams. All samples checked. One-based bounding boxes cover out-of-tolerance coordinates per band. These are not Windows discrepancies. All original workflow verdicts remain binding.',cases=rows)

def relations(plan,records):
    result={}
    for key,name,first,second,shape,conversion in pairs(plan):
        main=records.get(key,{})
        current=main.get('pixels',{}).get(name,{})
        alt=main.get('dem_pair',{}).get('pixels',{}).get(name,{})
        measured=current.get('sha256')
        if not measured or measured!=alt.get('sha256'):relation='unavailable'
        elif measured==first['sha256']==second['sha256']:relation='both'
        elif measured==first['sha256']:relation='original_only'
        elif measured==second['sha256']:relation='amended_only'
        else:relation='neither'
        result.setdefault(key,{})[name]=dict(match=relation,first=current.get('status'),second=alt.get('status'),
                                actual=measured,over_first=current.get('over'),over_second=alt.get('over'))
    count=collections.Counter(row['match'] for case in result.values() for row in case.values())
    return dict(match_counts=dict(count),workflows=result)

def audit(kit,file,records):
    metadata=read(file)
    plan=read(kit/'tests/plan.json')
    release=read(kit/'release.json')
    if (metadata['build']!=release['id'] or metadata['tool']!=sha(Path(__file__)) or
        metadata['plan_sha256']!=release['plan_sha256']):raise ValueError('Stale reference comparison')
    rowset=relations(plan,records)
    if set(metadata['cases'])!=set(rowset['workflows']):raise ValueError('Missing paired workflow')
    for key,name,base,alt,shape,conversion in pairs(plan):
        row=metadata['cases'][key][name]
        if (row['original']!=base['sha256'] or row['amended']!=alt['sha256'] or row['shape']!=shape or
            row['samples']!=math.prod(shape) or
            not 0<=row['special']<=row['outside']<=row['changed']<=row['raw_changes']<=row['samples']):
            raise ValueError('Inconsistent Linux comparison '+key)
        result=rowset['workflows'][key][name]
        if result['match'] in ('both','original_only','amended_only'):
            expected=(row['outside'] if result['match']=='amended_only' else 0,
                      row['outside'] if result['match']=='original_only' else 0)
            if expected!=(result['over_first'],result['over_second']):
                raise ValueError('Check pair discrepancy counts '+key+' '+name)
    return dict(metadata,wine=rowset)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('kit',type=Path)
    p.add_argument('dest',type=Path)
    args=p.parse_args()
    result=prepare(args.kit)
    args.dest.write_text(json.dumps(result,indent=1,allow_nan=False)+'\n',encoding='utf8')
    print(len(result['cases']),'workflows',result['images'],'paired rasters',result['totals'])
