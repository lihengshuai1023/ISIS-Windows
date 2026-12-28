"""Optional Linux reference test with the ray sampling cache bypassed.
This is a diagnostic, deliberately separate from the unmodified Linux tests.
"""
from layout import *
import subprocess
root=build/'reference-tools'
app=src/'src/base/apps/shadow'
original=(app/'ShadowFunctor.cpp').read_bytes()
old=b'if (!portal.CopyOverlapFrom(*quickCache))'
if original.count(old)!=1 or (root/'ShadowFunctor.cpp').read_bytes()!=original.replace(old,b''):
    raise ValueError('Need the independent no-cache implementation from reference_tools.py')
if (root/'shadow_impl.cpp').read_bytes()!=(app/'shadow.cpp').read_bytes():
    raise ValueError('Shadow application has changed')
commands=subprocess.check_output([tool/'ninja','-f','build/gtest-linux.ninja','-t','commands'],cwd=w,text=True).splitlines()
link=shlex.split(commands[-1])
if link[-2:]!=['-o','build/gtest/host/full/isis-tests']:raise ValueError('Missing Linux test build')
objs=[]
for f in ('shadow_impl.cpp','ShadowFunctor.cpp'):
    flags=next(shlex.split(line) for line in commands if line.endswith(' -o build/gtest/host/FunctionalTestsShadow.o'))
    flags=flags[:flags.index('-MMD')]
    output=build/'gtest/host'/('diagnostic-'+f+'.o')
    subprocess.run([*flags,'-I'+str(app),'-c',root/f,'-o',output],check=True,cwd=w)
    objs.append(output)
exe=build/'gtest/host/full/shadow-control'
subprocess.run([*link[:1],*objs,*link[1:-1],exe],check=True,cwd=w)
print('Built independent shadow test runner',exe,flush=True)
