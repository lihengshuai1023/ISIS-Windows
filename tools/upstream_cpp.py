"""Build the upstream GoogleTest runner separately from the 367 installed applications."""
from layout import *
from stage import update
import tarfile,hashlib,shutil,subprocess,sys,re

root=build/'gtest'
testdir=src/'tests'
version='1.16.0'
archive='googletest-v'+version+'.tar.gz'
sha='78c676fc63881529bf97bf9d45948d905a66833fbfa5318ea2cd7478cb98f399'
def dependencies():
    path=w/'net'/archive
    if hashlib.sha256(path.read_bytes()).hexdigest()!=sha:raise ValueError('Unexpected GoogleTest version')
    base=dep/('googletest-'+version)
    if not base.exists():
        with tarfile.open(path) as z:z.extractall(dep,filter='data')
    return base

def portable(p,body):
    if p.name=='Fixtures.cpp':
        # NAIF encoded kernels are converted once by the native NAIF host
        # utility at fixture preparation. Use the same binary files on both
        # platforms, copied to private temporary directories for each test.
        assert body.count('.xc"')==12 and body.count('.xsp"')==6
        body=body.replace('.xc"','.bc"').replace('.xsp"','.bsp"')
    if p.name=='TestUtilities.cpp':
        start=body.index('        QString path = file.expanded();',body.index('QVector<QString> generateBinaryKernels('))
        end=body.index('\n      }',start)
        body=body[:start]+'''        throw IException(IException::Programmer,
                         "NAIF test kernels must be prepared before the test",_FILEINFO_);'''+body[end:]
        assert 'system(' not in body
    if p.name=='FileNameTests.cpp':
        body=body.replace('setenv("SOME_FILE_PATH", getenv("ISISROOT"), 1);',
                          'qputenv("SOME_FILE_PATH", qgetenv("ISISROOT"));')
    if p.name=='FunctionalTestsSpiceinit.cpp':
        # Exercise the actual HTTP client against a local spiceserver instance.
        # No unit test transmits a synthetic label to the public service.
        url='QString("url=") + localSpiceAddress()'
        if body.count('"web=true"')!=3:raise ValueError('Review upstream SPICE network tests')
        body=body.replace('"web=true"','"web=true", '+url)
        anchor='using namespace Isis;'
        body=body.replace(anchor,anchor+'''
static QString localSpiceAddress() {
  QString dest=QString::fromLatin1(qgetenv("ISIS_TEST_LOCAL_ENDPOINT"));
  QRegularExpression accepted("^http://127[.]0[.]0[.]1:[0-9]{1,5}/[a-f0-9]{32}$");
  if (!accepted.match(dest).hasMatch()) throw std::runtime_error("Local SPICE service required");
  return dest;
}''',1)
    if p.name=='FunctionalTestsRingscam2map.cpp':
        # UCRT defines stdout and stderr macros. Use neutral member names.
        body=body.replace('.stdout', '.capturedOut').replace('.stderr','.capturedErr')
        body=body.replace('QString stdout;', 'QString capturedOut;').replace('QString stderr;','QString capturedErr;')
        body=body.replace('  QProcess process;', '  stdoutLog.close();\n  stderrLog.close();\n  QProcess process;')
    for program in ('ringscam2map','dsk2isis'):
        if p.name.casefold()==('functionaltests'+program+'.cpp'):
            before='FileName("$ISISROOT/bin/'+program+'").expanded()'
            body=body.replace(before,before+' + nativeSuffix()')
            body='''static const char *nativeSuffix() {
#ifdef _WIN32
  return ".exe";
#else
  return "";
#endif
}
'''+body
    return body

def windows_source(name,body):
    # Only the Win64 fixtures use these GDAL API adaptations. Retain the
    # Linux source and every original assertion, including the pixel values.
    if name=='TiffFixtures.cpp':
        assert body.count('dataset->Close();')==2 and body.count('delete dataset;')==1
        body=body.replace('delete dataset;', 'GDALClose(dataset);')
        body=body.replace('dataset->Close();', 'GDALClose(dataset); dataset = nullptr;')
        return body.replace('band->CreateMaskBand(GMF_ALPHA);',
            '''CPLConfigOptionSetter masks("GDAL_TIFF_INTERNAL_MASK", "NO", false);
          ASSERT_EQ(band->CreateMaskBand(0), CE_None);''').replace(
            'band->GetMaskBand()->Fill(255);','ASSERT_EQ(band->GetMaskBand()->Fill(255), CE_None);')
    if name=='GTiffTests.cpp':
        anchor='  in.close();\n}\n\nclass GdalDnTypeGenerator'
        assert body.count(anchor)==1
        body=body.replace(anchor,'  in.close();\n'+(a/'src/GTiffRoundTrip.inc').read_text()+'}\n\nclass GdalDnTypeGenerator')
        assert body.count('new char*[1]')==2 and body.count('CPLFree(projJsonStr);')==1
        body=body.replace('char ** projStr = new char*[1];','char *projStr = nullptr;')
        body=body.replace('oSRS.exportToProj4(projStr);','ASSERT_EQ(oSRS.exportToProj4(&projStr), OGRERR_NONE);')
        body=body.replace('projAsCPPStr = projStr[0];','projAsCPPStr = projStr;\n  CPLFree(projStr);')
        body=body.replace('char ** projJsonStr = new char*[1];','char *projJsonStr = nullptr;')
        body=body.replace('oSRS.exportToPROJJSON(projJsonStr, nullptr);',
                          'ASSERT_EQ(oSRS.exportToPROJJSON(&projJsonStr, nullptr), OGRERR_NONE);')
        body=body.replace('parse(projJsonStr[0])','parse(projJsonStr)')
        return body.replace('dataset->Close();','GDALClose(dataset); dataset = nullptr;')
    if name=='core/BlobTests.cpp':
        # GDALSetMetadata requires a NULL-terminated list. A one-element
        # allocation read past the end on a real Windows heap.
        assert body.count('new char*[1]')==1 and body.count('GMF_ALPHA')==1
        body=body.replace('char ** outputMetadata = new char*[1];',
                          'char *outputMetadata[2]{};')
        body=body.replace('  delete []outputMetadata;','')
        body=body.replace('dataset->SetMetadata(outputMetadata, "json:ISIS3");',
                          'ASSERT_EQ(dataset->SetMetadata(outputMetadata, "json:ISIS3"), CE_None);')
        body=body.replace('dataset->CreateMaskBand(GMF_ALPHA);',
                          'ASSERT_EQ(dataset->CreateMaskBand(GMF_PER_DATASET), CE_None);')
        body=body.replace('dataset->GetRasterBand(1)->GetMaskBand()->Fill(255);',
                          'ASSERT_EQ(dataset->GetRasterBand(1)->GetMaskBand()->Fill(255), CE_None);')
        body=body.replace('dataset->Close();', 'GDALClose(dataset); dataset = nullptr;')
        return body.replace('  dataset = GDALDataset::FromHandle(GDALOpen(path.toStdString().c_str(), GA_Update));',
            '''  dataset = GDALDataset::FromHandle(GDALOpen(path.toStdString().c_str(), GA_Update));
  ASSERT_NE(dataset, nullptr);''')
    # tgocassisstitch writes the frame identifier with dots on Windows.
    # Only adjust paths used to open these products. ISO observation times
    # in cube labels and the tests' numerical assertions remain unchanged.
    dates={'TgoCassisModuleTests.cpp':('/stitched-2016-11-26T22:50:27.381.cub',2),
           'FunctionalTestsTgocassisstitch.cpp':('/CAS-MCO-2016-11-22T16:16:16.833.cub',1)}
    if name=='FunctionalTestsHist.cpp':
        # CSVReader also splits the drive letter from a Windows path. Rejoin
        # everything after "Cube:" and keep the complete path comparison.
        anchor='  csvLine = header.getRow(0);'
        test='csvLine[1].trimmed(),testCube->fileName()'
        body=body.replace('csvLine[1].trimmed(), testCube->fileName()',test)
        if body.count(anchor)!=4 or body.count(test)!=4:
            raise ValueError('Review histogram header assertions')
        body=body.replace(anchor,anchor+'''
  ASSERT_GE(csvLine.dim(), 2);
  QString cubePath = csvLine[1];
  for (int i = 2; i < csvLine.dim(); ++i) cubePath += ":" + csvLine[i];''')
        return body.replace(test,'cubePath.trimmed(),testCube->fileName()')
    if name=='FunctionalTestsRingscam2map.cpp':
        # Some drives and compatibility layers exceed the test's five-minute
        # watchdog. Record expiry before waiting longer for the SAME process.
        # Do not rerun the projection or change the input, grid or assertions.
        start=body.index('TEST_F(TempTestingFiles, FunctionalTestRingscam2mapDefault)')
        end=body.index('TEST_F(',start+1)
        part=body[start:end]
        call='runRingscam2map(args);'
        decl='int timeoutMs = 300000, bool captureOutput = false)'
        wait='bool finished = process.waitForFinished(timeoutMs);'
        if part.count(call)!=1 or body.count(decl)!=1 or body.count(wait)!=1:
            raise ValueError('Check the ringscam2map process watchdog')
        part=part.replace(call,'runRingscam2map(args, 300000, false, true);')
        body=body[:start]+part+body[end:]
        body=body.replace(decl,'int timeoutMs = 300000, bool captureOutput = false, bool measureDefault = false)')
        return '#include <QElapsedTimer>\n#include <cstdio>\n'+body.replace(wait,'''QElapsedTimer elapsed;
  elapsed.start();
  bool finished = process.waitForFinished(timeoutMs);
  if (measureDefault) {
    const bool expired = !finished && process.error() == QProcess::Timedout;
    if (expired) {
      timeoutMs += 900000;
      finished = process.waitForFinished(900000);
    }
    std::fprintf(stderr, "\\nISIS_RING_WAIT=%lld,%d,%d\\n",
                 static_cast<long long>(elapsed.elapsed()), int(expired), int(finished));
    std::fflush(stderr);
  }''')
    if name in dates:
        label,count=dates[name]
        if body.count(label)!=count:raise ValueError('Recheck CaSSIS filenames in '+name)
        return body.replace(label,label.replace(':','.'))
    return body

def generate():
    root.mkdir(parents=True,exist_ok=True)
    base=dependencies()
    files=sorted([*testdir.glob('*.cpp'),*testdir.glob('*.h')])
    sources=[]
    changes=[]
    win_paths=set()
    for p in files:
        body=p.read_text()
        target=portable(p,body)
        native=windows_source(p.name,target)
        if native!=target:
            update(root/'windows'/p.name,native)
            win_paths.add(p.name)
        if body!=native:changes.append(p.name)
        update(root/'src'/p.name,target)
        if p.suffix=='.cpp':sources.append(p.name)
    if len(sources)!=237:raise ValueError('Wrong source list')
    # ISIS Core and SensorUtilities are separate upstream CMake projects.
    # Keep local header lookup for the core-specific Fixtures.h. The core
    # main and the top-level main do the same setup. Link just one main.
    groups={'main':len(sources)}
    for key,folder in (('core',src/'src/core/tests'),('sensor',src.parent/'SensorUtilities/tests')):
        before=len(sources)
        for p in sorted([*folder.glob('*.cpp'),*folder.glob('*.h')]):
            if p.name=='IsisCoreTestMain.cpp':
                if ''.join(p.read_text().split())!=''.join((testdir/'IsisTestMain.cpp').read_text().split()):
                    raise ValueError('Core main diverged from ISIS main')
                continue
            name=key+'/'+p.name
            text=p.read_text()
            if p.name=='BlobTests.cpp':
                # std::fstream takes a wide path on Windows. Keep fixtures
                # usable in the same Unicode temp directories as the app.
                original='strm.open(testBlobPath.toStdString(),'
                if text.count(original)!=3:raise ValueError('Check blob file API')
                text='#include <filesystem>\n'+text.replace(original,'strm.open(std::filesystem::u8path(testBlobPath.toStdString()),')
                changes.append(name)
                update(root/'windows'/name,windows_source(name,text))
                win_paths.add(name)
            update(root/'src'/name,text)
            if p.suffix=='.cpp':sources.append(name)
        groups[key]=len(sources)-before
    if groups!={'main':237,'core':5,'sensor':2}:raise ValueError(groups)
    update(root/'sources.json',json.dumps(groups,indent=1)+'\n')
    update(root/'modified.json',json.dumps(changes,indent=1)+'\n')
    update(root/'precomp.h','#include <gtest/gtest.h>\n#include <gmock/gmock.h>\n#include "precomp.h"\n'.replace('"precomp.h"','<precomp.h>'))
    opts=(build/'opts.txt').read_text().strip()
    opts+=f' -I{base}/googletest/include -I{base}/googlemock/include -I{root}/src -D_SOURCE_PREFIX=\\".\\"'
    core=f'-I{base}/googletest -I{base}/googlemock'
    pch='build/gtest/tests.pch'
    lines=[f'''builddir = build/log/googletest
rule header
  command = {cpp} {opts} -MMD -MF $out.d -x c++-header $in -o $out
  depfile = $out.d
  description = TEST PCH
rule gt
  command = {cpp} {opts} -MMD -MF $out.d $flags -c $in -o $out
  depfile = $out.d
  description = TEST $in
rule testlink
  command = {cpplink} -municode -Wl,--stack,33554432 -Wl,--error-limit=0 @$out.rsp @build/libs.rsp -o $out
  rspfile = $out.rsp
  rspfile_content = $in
  description = TEST RUNNER $out
build {pch}: header build/gtest/precomp.h
build build/gtest/gtest.o: gt {base}/googletest/src/gtest-all.cc
  flags = {core}
build build/gtest/gmock.o: gt {base}/googlemock/src/gmock-all.cc
  flags = {core}''']
    names=[]
    for name in sources:
        target='build/gtest/obj/'+Path(name).with_suffix('.o').as_posix()
        directory='windows' if name in win_paths else 'src'
        lines.append(f'build {target}: gt build/gtest/{directory}/{name} | {pch}\n  flags = -include-pch {pch}')
        names.append(target)
    files=['build/support/'+x+'.o' for x in ('manifest','win_main','window_probe')]+names+[
        'build/gtest/gmock.o','build/gtest/gtest.o','build/libisis.dll.a','build/libnn.a','build/libspiceql.a','build/libale.a']
    lines.append('build build/gtest/full/isis-tests.exe: testlink '+' '.join(files)+' | build/libs.rsp')
    update(build/'gtest.ninja','\n'.join(lines)+'\n')
    print('Upstream ISIS C++ test sources',len(names),'adapted',len(changes),flush=True)

def make_data():
    dest=root/'fixtures/data'
    if not dest.exists():shutil.copytree(testdir/'data',dest)
    paths=sorted([*dest.rglob('*.xc'),*dest.rglob('*.xsp')])
    if len(paths)!=18:raise ValueError('Unexpected encoded kernels')
    for p in paths:
        binary=p.with_suffix(p.suffix.replace('x','b'))
        if not binary.is_file():
            subprocess.run([linux/'bin/tobin',p.name],cwd=p.parent,check=True,stdout=subprocess.DEVNULL)
        if not binary.read_bytes().startswith(b'DAF/'):raise ValueError('Bad DAF kernel '+str(binary))
    print('Converted',len(paths),'local test kernels using NAIF tobin',flush=True)
if __name__=='__main__':
    generate()
    if '--fixtures' in sys.argv:make_data()
