"""Generate independent Windows objects and entry points from the complete inventory."""
from layout import *
import re,hashlib,sys
from collections import Counter
info=json.loads((build/'inventory.json').read_bytes())
qtmod='Core Core5Compat Widgets Gui OpenGL OpenGLWidgets Xml Network Sql PrintSupport Concurrent Test Svg Multimedia MultimediaWidgets Qml Quick WebChannel SvgWidgets'.split()
inc=[a/'src',build/'inc',build/'gen',vendor/'cspice/include',dep/'ale/include',dep/'ale/include/ale',
     dep,dep/'csm',dep/'usgscsm/include/usgscsm',dep/'nn/nn',
     build/'inc/tnt',linux/'include/eigen3',ucrt/'include/qt6',*[ucrt/'include/qt6'/('Qt'+q) for q in qtmod],
     *[ucrt/'include'/q for q in ('qwt-qt6','suitesparse','superlu','bullet')],dep/'opencv4/ucrt64/include/opencv4']
# Prefer the upstream headers to CSM's identically named Plugin class.
opts=' '.join('-I'+str(p) for p in inc)
opts+=' -DISIS_LITTLE_ENDIAN=1 -DUSE_UNSTABLE_GEOS_CPP_API=1 -D_USE_MATH_DEFINES -DQT_NO_DEBUG -DNDEBUG -DQWT_DLL -DBT_USE_DOUBLE_PRECISION -D_USE_MATH_DEFINES -DPROTOBUF_USE_DLLS -DABSL_CONSUME_DLL'
opts+=' -DQT_DISABLE_DEPRECATED_BEFORE=0x050000 -D__STDC_FORMAT_MACROS -D__STDC_LIMIT_MACROS -D__STDC_CONSTANT_MACROS'
opts+=' -D_FILE_OFFSET_BITS=64 -idirafter '+str(dep/'spiceql/SpiceQL/include')
pch=build/'win64/precomp.pch'
n=[f'''builddir = build/log/win64
rule pch
  command = {cpp} {opts} -MMD -MF $out.d -x c++-header $in -o $out
  depfile = $out.d
  description = PCH $in
rule obj
  command = {cpp} {opts} -include-pch {pch} -MMD -MF $out.d $extra -c $in -o $out
  depfile = $out.d
  description = CXX $in
rule separate
  command = {cpp} {opts} -MMD -MF $out.d $extra -c $in -o $out
  depfile = $out.d
  description = CXX $in
build build/win64/precomp.pch: pch {a}/src/precomp.h''']
groups={'base':[],'main':[],'qt':[],'plugin':[],'pb':[]}
objects={}
def add(path,group='',rule='obj',opt=''):
    p=Path(path)
    if p.name=='main.cpp':
        group='main'
        obj='build/win64/main/'+p.parent.name+'.o'
    else:
        if not group:group='plugin' if list((src.parent/p.relative_to('build/stage').parent).glob('*.plugin')) else 'base'
        obj='build/win64/'+group+'/'+p.parent.name+'__'+p.stem+'.o'
    if obj in objects:raise ValueError((p,obj,objects[obj]))
    objects[obj]=str(path)
    groups[group].append(obj)
    extra=' | build/win64/precomp.pch' if rule=='obj' else ''
    n.append(f'build {obj}: {rule} {path}'+extra+'\n  extra = '+opt)
for p in sorted((build/'gen').glob('*.pb.cc')):add(p,'pb','separate')
for p in info['cpp']:add(p)
for p in info['moc']:add(p,'qt')
for k,v in groups.items():n.append(f'build objects_{k}: phony '+' '.join(v))
n.append('default '+' '.join('objects_'+k for k in groups))
(build/'isis.ninja').write_text('\n'.join(n)+'\n')
(build/'objects.json').write_text(json.dumps(objects,indent=2))
(build/'opts.txt').write_text(opts+'\n')
print({k:len(v) for k,v in groups.items()})
