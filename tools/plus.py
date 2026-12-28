"""Regression fixtures for port-specific and multi-step issues."""
from custom import *
from more import inputs

def apollo_crop():
    # The upstream AS17 crop is the upper left 10000^2 out of 22900^2.
    # The supplied 11x11 Reseaus includes 96 entries outside the image.
    # Extract the complete visible grid without touching the actual pixels.
    src=next(iter(inputs('apollo/apolloremrx/default').values()))
    with src.open('rb') as f:
        label=f.read(60000).decode('ascii','ignore').split('Group = Reseaus')[1].split('End_Group')[0]
    values={k:re.findall(r'[\d.-]+',v) for k,v in re.findall(r'(Sample|Line|Valid|Type)\s*=\s*\((.*?)\)',label,re.S)}
    which=[i for i,(x,y) in enumerate(zip(values['Sample'],values['Line'])) if 120<float(x)<9880 and 120<float(y)<9880]
    assert len(which)==25
    rows=['Group = Reseaus']
    for k,v in values.items():rows.append('  '+k+' = ('+', '.join(v[i] for i in which)+')')
    rows.extend(x for x in label.splitlines() if 'Template' in x or 'Master' in x)
    rows.extend(['  Status = Nominal','End_Group','End',''])
    case('apollo17-visible-grid','apollofindrx',{'up.cub':src},[
        'editlab from=up.cub options=delg grpname=Reseaus',
        'editlab from=up.cub options=addtemp tempfile=grid.pvl',
        'apollofindrx from=up.cub patternsize=101 deltax=4 deltay=4',
        'catlab from=up.cub to=labels.pvl'],['labels.pvl'],write={'grid.pvl':'\n'.join(rows)},timeout=1000)
    plan[-1]['refined_grid']='labels.pvl'

if __name__=='__main__':
    apollo_crop()
    finish('plus')
