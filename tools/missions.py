"""Build the original SpiceQL and USGSCSM sources for Windows."""
from layout import *
from stage import update
from missionfix import fix
import sys,shutil
os.chdir(w)
spdir=dep/'spiceql/SpiceQL'
stage=build/'mission'
spd=stage/'SpiceQL'
bt=dep/'btree/include'
for f in [*spdir.glob('src/*.cpp'),*spdir.glob('include/*.h')]:
    text=fix(f.name,f.read_text())
    if f.name=='restincurl.h':
        text=text.replace('#include <sys/select.h>', '#include <winsock2.h>')
    if f.name=='api.cpp':
        # The upstream GET/POST already execute synchronously. Disable only the
        # unused worker queue, which calls Unix pipe/fcntl. Use the Windows trust store.
        text=text.replace('client.CloseWhenFinished();','').replace('client.WaitForFinish();','')
        text=text.replace('.Option(CURLOPT_SSL_VERIFYPEER, 0L)', '.Option(CURLOPT_SSL_VERIFYPEER, 1L).Option(CURLOPT_SSL_VERIFYHOST, 2L).Option(CURLOPT_SSL_OPTIONS, long(CURLSSLOPT_NATIVE_CA))')
    update(spd/f.relative_to(spdir),text)
for f in sorted((spdir/'db').rglob('*')):
    if f.is_file():update(out/'etc/SpiceQL'/f.relative_to(spdir),f.read_bytes())
assert (out/'etc/SpiceQL/db/kernels/naif0012.tls').is_file()
update(out/'etc/SpiceQL/aliasMap.json',(spdir/'aliasMap.json').read_bytes())
opts=f'''-iquote {spd}/include -I{vendor}/cspice/include -I{dep} -I{dep}/ale/include -I{dep}/csm -I{dep}/usgscsm/include/usgscsm -I{linux}/include/eigen3 -I{dep}/filesystem/include -I{bt} -I{build}/inc -idirafter {spd}/include -DNDEBUG -DRESTINCURL_ENABLE_ASYNC=0 -DFMT_SHARED -DH5_BUILT_AS_DYNAMIC_LIB -D_SOURCE_PREFIX=\\".\\" -D_USE_MATH_DEFINES -D_FILE_OFFSET_BITS=64'''
flags=f'{cpp} {opts}'
n=[f'''builddir = build/log/missions
rule mission
  command = {flags} -MMD -MF $out.d $extra -c $in -o $out
  depfile = $out.d
  description = MISSION $in
rule ar
  command = {ar} rcsD $out $in
rule so
  command = {cpplink} -shared $in $libs -o $out -Wl,--out-implib,$implib -Wl,--export-all-symbols
  description = LINK $out''']
def objects(files,kind,extra=''):
    objs=[]
    for f in files:
        path='build/missions/'+kind+'_'+f.stem+'.o'
        n.append(f'build {path}: mission {f}\n  extra = {extra}')
        objs.append(path)
    return ' '.join(objs)
spiceql=objects(sorted((spd/'src').glob('*.cpp')),'sql')
def usgs_source(p):
    if p.name=='UsgsAstroProjectedSensorModel.cpp':
        # PROJ reads xyzt even though upstream initializes only x and y.
        # A residual stack word became an 8 m height at the Mars origin.
        text=p.read_text()
        assert text.count('PJ_COORD c_in;')==2
        text=text.replace('PJ_CONTEXT *C = proj_context_create();','PJ_CONTEXT *C = PJ_DEFAULT_CTX;')
        text=text.replace('  proj_context_destroy(C);','')
        text=text.replace('  PJ_COORD c_in;', '''  if (!m_isdProj2ecefProj) {
    throw csm::Error(csm::Error::INVALID_SENSOR_MODEL_STATE,
                     "No valid projection for this ellipsoid", "USGSCSM");
  }
  PJ_COORD c_in = proj_coord(0.0, 0.0, 0.0, 0.0);''')
        text=text.replace('  c_in.xy.y = meterLine;', '  c_in.xy.y = meterLine;\n  c_in.xyz.z = height;')
        target=stage/'USGSCSM'/p.name
        update(target,text)
        return target
    if p.name!='Utilities.cpp':return p
    # USGSCSM promises a zero fallback for absent ISD keys. Some of its
    # parsers return uninitialized doubles after catching a missing field.
    # Valid frame and line-scanner ISDs also probe the SAR model.
    import re
    text,n=re.subn(r'  double (line|sample|duration|width);\n  try \{',r'  double \1 = 0.0;\n  try {',p.read_text())
    assert n==6,n
    target=stage/'USGSCSM'/p.name
    update(target,text)
    return target
usc=objects([usgs_source(p) for p in sorted((dep/'usgscsm/src').glob('*.cpp'))],'usg')
n.append(f'build build/libspiceql.a: ar {spiceql}')
n.append(f'''build install/bin/UsGsAstro.dll: so {usc} build/libcsm.dll.a build/libale.a
  libs = -lproj -lgeotiff -lgdal
  implib = build/libusgscsm.dll.a''')
n.append("default build/libspiceql.a install/bin/UsGsAstro.dll")
update(build/'missions.ninja','\n'.join(n)+'\n')
update(build/'missionopts.txt',opts+'\n')
