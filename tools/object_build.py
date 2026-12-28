"""Build the older per-class ISIS tests independently of the application binaries.
These have a main() per class. Do not link them into the ISIS shared library.
"""
from layout import *
from stage import update
import argparse,hashlib,re
object_root=build/'object-tests'
def inventory():
    source=sorted((src/'src').rglob('unitTest.cpp'))
    keys=[f.parent.name for f in source]
    if len(source)!=358 or len(set(name.casefold() for name in keys))!=358:raise ValueError('Review class test inventory')
    entries={}
    core=(src/'src/core/tests/unitTests/CMakeLists.txt').read_text()
    for file in source:
        key=file.parent.name
        if not re.fullmatch('[A-Za-z0-9_]+',key):raise ValueError('Invalid test name')
        data=file.read_bytes()
        if not (file.parent/(key+'.truth')).is_file():raise ValueError('No general truth for '+key)
        module=file.relative_to(src/'src').parts[0]
        entries[key]=dict(module=module,source=file.relative_to(src.parent).as_posix(),
            sha256=hashlib.sha256(data).hexdigest(),registered=module!='core' or '"'+key+'"' in core)
    return entries

def portable(key,text):
    # Test-only changes. Keep science calculations and expected values intact.
    if key in ('Equalization','Histogram','NaifDskPlateModel','ProcessImportPds','ShapeModelFactory'):
        # These tests omit the machine-specific prefix in printed filenames.
        # Keep the same suffix and absorb a Windows drive along with its path.
        prefix=r'QRegularExpression("(\\/[\\w\\-\\. ]*)+'
        replacement=r'QRegularExpression("(?:[A-Za-z]:)?(\\/[\\w\\p{L}\\p{N}\\-\\. ]*)+'
        assert text.count(prefix)==(3 if key=='Equalization' else 1)
        text=text.replace(prefix,replacement)
    if key=='StatCumProbDistDynCalc':
        # The second, read-only stream is still open at cleanup. Explicitly
        # close it before asking the writer to unlink the same file on NTFS.
        cleanup='    bool deleted = qXmlFile.remove();'
        assert text.count(cleanup)==1
        text=text.replace(cleanup,'    xml2.close();\n'+cleanup)
    if key=='TextFile':
        # Keep the missing-final-newline test and the deletion assertion.
        # Use a Unicode filename and let the reader release its handle first.
        text=text.replace('#include <QRegularExpression>','#include <QRegularExpression>\n#include <QFile>')
        start=text.index('  FILE *fp;')
        end=text.index('  TextFile tf;',start)
        text=text[:start]+'''  FileName testFileName(testFile);
  QFile fp(testFileName.expanded());
  QByteArray contents("this file has no newline chars in it!");
  if (!fp.open(QIODevice::WriteOnly) || fp.write(contents) != contents.size()) return 1;
  fp.close();
'''+text[end:]
        cleanup='  if(std::remove(testFileName.expanded().toLatin1().data())) {'
        assert text.count(cleanup)==1
        text=text.replace(cleanup,'  tf.Close();\n  if(!QFile::remove(testFileName.expanded())) {')
    if key=='RosettaVirtisCamera':
        # Cube owns the file handles, label and cache. Its implicit shallow
        # copy in this test destroyed them twice after both sensor checks.
        assert text.count('TestCamera(Camera *cam, Cube c,')==2
        text=text.replace('TestCamera(Camera *cam, Cube c,','TestCamera(Camera *cam, Cube &c,')
    if key in ('Kernels','NaifDskPlateModel','NaifDskShape'):
        text=text.replace('$hayabusa/kernels/dsk/hay_a_amica_5_itokawashape_v1_0_512q.bds',
                          '$ISISTESTDATA/data/hayabusa/kernels/dsk/hay_a_amica_5_itokawashape_v1_0_512q.bds')
    if key=='UniversalGroundMap':
        text=text.replace('$base/dems/molaMarsPlanetaryRadius0001.cub',
                          '$ISISTESTDATA/data/base/dems/molaMarsPlanetaryRadius0001.cub')
    if key=='Application':
        # Upstream RunUnitTest.cmake executes ./unitTest. Sending an absolute
        # name wraps the excluded PVL Program field over additional lines.
        original='  Isis::Application a(argc, argv);'
        assert text.count(original)==1
        text=text.replace(original,'  char relative[]="./unitTest";\n  argv[0]=relative;\n'+original)
    if key=='NumericalApproximation':
        # "integral" is also the C++20 standard library concept.
        text=re.sub(r'\bintegral\(', 'polynomialIntegral(',text)
    if key=='CubeDataThread':
        start=text.index('  QString sysCommand = "cp "')
        end=text.index('\n',text.index('  ProgramLauncher::RunSystemCommand(sysCommand + " unitTest3.cub");'))
        text=text[:start]+'''  if (!QFile::copy(testFile,"unitTest2.cub") ||
      !QFile::copy(testFile,"unitTest3.cub")) throw std::runtime_error("copy failed");'''+text[end:]
        text=text.replace('#include <QString>', '#include <QString>\n#include <QFile>')
    if key=='ProgramLauncher':
        start=text.index('  ProgramLauncher::RunSystemCommand("ls -l')
        end=text.index(';\n',start)+1
        text=text[:start]+'''#ifdef _WIN32
  ProgramLauncher::RunSystemCommand("dir /b /on ProgramLauncher.*");
#else
'''+text[start:end]+'''\n#endif'''+text[end:]
        text=text.replace('ProgramLauncher::RunSystemCommand("$ISISROOT/bin/stats "', 'ProgramLauncher::RunSystemCommand("stats "')
        text=text.replace(r'-preference=\\$ISISROOT/TestPreferences',r'-preference=$ISISROOT/TestPreferences')
    if key=='Environment':
        text=text.replace('''  QString cmd = "echo 'version:  isis" + Environment::isisVersion() + "' | cut -d . -f1";''',
                          '''  QString cmd = "echo version:  isis" + Environment::isisVersion().section('.',0,0);''')
    if key=='ControlNet':
        text='''#include <QFile>
static bool compareFiles(const QString &left,const QString &right) {
  QFile a(left), b(right);
  if (!a.open(QIODevice::ReadOnly) || !b.open(QIODevice::ReadOnly)) return true;
  return a.readAll()!=b.readAll() || a.error()!=QFile::NoError || b.error()!=QFile::NoError;
}
'''+text
        for suffix in ('txt','bin'):
            text=text.replace(f'system("cmp temp.{suffix} temp2.{suffix}")',
                             f'compareFiles("temp.{suffix}", "temp2.{suffix}")')
    if key=='UserInterface':
        text=text.replace('QString(ISISROOT) + "/src/base/objs/UserInterface/unitTest.xml"','QString("unitTest.xml")')
        text=text.replace('QString(ISISBUILDDIR) + "/bin/xml/highpass.xml"','QString("$ISISROOT/bin/xml/highpass.xml")')
    if key=='DbAccess':
        text=text.replace('"/tmp/not_a_file"','"not_a_file"')
    if key=='Pipeline':
        text=text.replace('"/work1/out.cub"','"./out.cub"')
    return text

def extract(path,rule):
    start=path.read_text().split('rule '+rule+'\n',1)[1]
    return start.split('\nrule ')[0].split('\nbuild ')[0]

def generate(host_mode=False):
    entries=inventory()
    platform='host' if host_mode else 'pe'
    lines=['builddir = build/log/object-'+platform]
    if host_mode:
        spec=build/'gtest-linux.ninja'
        lines+=['rule compile\n'+extract(spec,'host'),'rule link\n'+extract(spec,'testing')]
        # Isis.h intentionally errors after any threading header. Preserve
        # the required include order by omitting the precompiled test header.
        raw=extract(spec,'host')
        nohead=raw.replace('-include '+str(build/'gtest/host/precomp.h')+' ','')
        if nohead==raw:raise ValueError('Missing precompiled host header')
        lines.append('rule compile_main\n'+nohead)
        pcl=next((linux/'include').glob('pcl-*/pcl/io/auto_io.h')).parents[2]
        vtk=next((linux/'include').glob('vtk-*/vtkVersion.h')).parent
        lines.append('rule compile_mesh\n'+raw.replace(' -MMD ',f' -I{pcl} -I{vtk} -MMD '))
        pch='build/gtest/host/precomp.h.gch'
    else:
        spec=build/'isis.ninja'
        lines+=['rule compile\n'+extract(spec,'obj'),f'''rule link
  command = {cpplink} -municode -Wl,--stack,33554432 -Wl,--error-limit=0 build/support/manifest.o build/support/win_main.o build/support/window_probe.o $in build/libisis.dll.a build/libnn.a build/libspiceql.a build/libale.a @build/libs.rsp -o $out
  description = OBJECT TEST $out''']
        pch='build/win64/precomp.pch'
    paths=[]
    for key,entry in entries.items():
        path=src.parent/entry['source']
        original=path.read_bytes().decode('utf-8','surrogateescape')
        body=portable(key,original)
        entry['adapted']=body!=original
        copy=object_root/'src'/key/'unitTest.cpp'
        update(copy,body.encode('utf-8','surrogateescape'))
        base='build/object-tests/'+platform+'/'+key
        target=base+('/unitTest' if host_mode else '/unitTest.exe')
        obj=base+'/object.o'
        rule='compile'
        if host_mode and '#include "Isis.h"' in body:rule='compile_main'
        if host_mode and key.startswith('Embree'):rule='compile_mesh'
        lines.append(f'build {obj}: {rule} {copy.relative_to(w)} | {pch}')
        extra='' if host_mode else ' | build/support/manifest.o build/support/win_main.o build/support/window_probe.o build/libisis.dll.a build/libs.rsp'
        lines.append(f'build {target}: link {obj}'+extra)
        paths.append(target)
    lines.append('default '+' '.join(paths))
    update(object_root/'inventory.json',json.dumps(entries,sort_keys=True,indent=1)+'\n')
    update(build/('object-'+platform+'.ninja'),'\n'.join(lines)+'\n')
    print('Prepared',len(paths),platform,'test programs,',sum(1 for e in entries.values() if e['registered']),'selected by source configuration',flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--host',action='store_true',help='Use the matching Linux host build instead of the Windows kit')
    generate(p.parse_args().host)
