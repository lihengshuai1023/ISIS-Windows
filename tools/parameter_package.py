"""Bind every Linux help reference to the source, executable, XML and packaged reader."""
import json
from layout import a
from parameter_control import source,folder
from package_identity import filehash
from inventory import signature
from help_parameters import parse,digest

def prepare(plan,root):
    base=source(plan,root)
    if json.loads((folder/'profile.json').read_bytes())!=base:raise ValueError('Help reference profile changed')
    controls={}
    count=0
    for app,item in sorted(base['programs'].items()):
        form=item['form']
        stamp=signature([app,item,base['source'],base['linux']])
        row=json.loads((folder/(app+'.json')).read_bytes())
        text=(folder/(app+'.txt')).read_text(encoding='utf-8')
        sha=digest(text)
        if row!=dict(app=app,exit=0,id=stamp,output=sha):raise ValueError('Unexpected help for '+app)
        data=parse(text)
        if ([name.upper()for name,value in data]!=plan['apps'][form]['help_names']
            or form!=plan['forms'][app]):raise ValueError('Parameter name or order changed '+app)
        controls[app]=dict(fields=data,sha256=sha)
        if app==form:count+=len(data)
    if count!=2908 or controls['isisui']!=controls['stats']:raise ValueError('Check help coverage')
    reader=filehash(a/'tests/help_parameters.py')
    if reader!=filehash(root/'tests/help_parameters.py'):raise ValueError('Different help reader')
    return dict(count=count,commands=controls,reference=base,reader=reader,
                scope='All names and values as printed by -help. The 6 fields in isisui stats are additional. '
                      'Does not exercise all possible parameter combinations.')
