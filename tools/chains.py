"""Replay multi-call upstream Makefiles in one test directory.
Shell operations stay outside the program allowlist. Only parsed native
calls, simple list creation and test-local fixture copies are supported.
"""
from testplan import steps
from layout import *
from stage import update
import re
cases=[]
for c in json.loads((build/'official_cases.json').read_bytes()):
    make=src.parent/c['source']/'Makefile'
    app=c['app']
    actual=steps(make,app,True)
    count=sum(row[0]==app for row in actual)
    if count<2:continue
    if c['id']=='T-cnettable-append':
        assert actual==c['steps']
        continue
    c['steps']=actual
    if app in ('cnetmerge','mat2cnet','cnetadd'):
        for i,name in enumerate(sorted({v.split('=',1)[1] for row in actual if row[0]==app for v in row if v.lower().startswith('onet=')})):
            actual.append(['cnetbin2pvl','from='+name,'to=output/decoded-'+str(i)+'.pvl'])
    cases.append(c)
update(build/'chains_cases.json',json.dumps(cases,indent=1))
print(len(cases),'multi-command cases,',sum(sum(s[0]==c['app'] for s in c['steps'])-1 for c in cases),'additional calls')
