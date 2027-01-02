from layout import *
import re

def edit(basename,name,s,block):
    def adapter(file):return (a/'src'/file).read_text()
    import appfix,aml_fixes,terrain_rays,jitter_rate
    s=aml_fixes.apply(name,appfix.apply(name,s))
    s=terrain_rays.adapt(name,s)
    s=jitter_rate.adapt(name,s)
    # All qisis NativeFormat settings constructors receive paths to
    # .config files. NativeFormat selects the registry on Windows.
    if '/qisis/' in name and name.endswith('.cpp'):
        s=s.replace('QSettings::NativeFormat','QSettings::IniFormat')
    import ipce,angles
    s=ipce.adapt(name,s)
    s=angles.adapt(name,s)
    if name.endswith('/PolygonTools/PolygonTools.cpp'):
        old='result = resultAuto->clone().release();'
        assert s.count(old)==1
        s='#include "OverlayStart.h"\n'+s.replace(
            old,'IsisWin::restoreOverlayStart(resultAuto.get());\n        '+old)
    if name.endswith('/GisGeometry/GisGeometry.cpp'):
        old='GEOSGeometry *geom = GEOSIntersection(m_geom, target.geometry());'
        assert s.count(old)==1
        s='#include "OverlayStart.h"\n'+s.replace(old,old+'''
    // GEOS 3.15 capi/geos_ts_c.cpp defines GEOSGeometry as the C++ Geometry.
    // Both calls use the same libgeos.dll from this distribution.
    IsisWin::restoreOverlayStart(reinterpret_cast<geos::geom::Geometry *>(geom));''')
    import gui_trials
    s=gui_trials.apply(name,s)
    if name.endswith('/FileList/FileList.cpp'):
        # Kalasiris puts one full Windows path per line, without quoting it.
        # A space in the account name otherwise becomes a comment delimiter.
        # Leave the original tokenization for comments, annotated names,
        # relative lists and entries with additional fields.
        at='      in.getline(buf, 65536);'
        assert s.count(at)==1
        s='#include <QFileInfo>\n'+s.replace(at,at+r'''
      const QString line = QString::fromUtf8(buf).trimmed();
      if (line.size() > 2 && line[0] == '"' && line.back() == '"' && line.count('"') == 2) {
        this->push_back(line.mid(1, line.size()-2));
        continue;
      }
      if (line.size() > 3 && line[0].isLetter() && line[1] == ':' &&
          (line[2] == '/' || line[2] == '\\') &&
          (line.contains(' ') || line.contains(',')) && QFileInfo(line).isFile()) {
        this->push_back(line);
        continue;
      }''')
    if name.endswith('/segment/segment.cpp'):
        # ProgramLauncher parses the child command with QProcess::splitCommand.
        # Quote each complete filename so a space cannot create a new option.
        old='''QString parameters = "FROM=" + inFile.expanded() +
                           " TO=" + inFile.path() + "/" + inFile.baseName() + ".segment" + toString(cropNum) + ".cub"'''
        new=r'''QString parameters = "\"FROM=" + inFile.expanded() +
                           "\" \"TO=" + inFile.path() + "/" + inFile.baseName() + ".segment" + toString(cropNum) + ".cub\""'''
        assert s.count(old)==1
        s=s.replace(old,new)
        s=s.replace('parameters += " -PREFERENCE=" + ui.GetParamPreference();',
                    r'''parameters += " \"-PREFERENCE=" + ui.GetParamPreference() + "\"";''')
    if name.endswith('/ReseauDistortionMap/ReseauDistortionMap.cpp'):
        # CameraDistortionMap registers itself before the derived constructor
        # reads the calibration. If a master PVL is absent or invalid, clear
        # that registration before C++ unwinds and frees the failed object.
        start=s.index('    // Set up distortion coefficients')
        end=s.index('\n  }',start)
        body=s[start:end]
        assert body.count('if(rline.size() != rsamp.size())')==1
        body=body.replace('if(rline.size() != rsamp.size())','''if(p_numRes == 0 || rline.size() < p_numRes) {
      throw IException(IException::User, "Incomplete reseau calibration.", _FILEINFO_);
    }
    if(rline.size() != rsamp.size())''')
        s=s[:start]+'    try {\n'+body+'''
    }
    catch (...) {
      parent->SetDistortionMap(nullptr, false);
      throw;
    }'''+s[end:]
    if name.endswith('/VoyagerCamera/VoyagerCamera.cpp'):
        # No projection is possible without the map. Propagate the original
        # calibration error to the caller, as Mariner and Viking already do.
        old='new ReseauDistortionMap(this, lab, masterReseaus.expanded());\n    } catch (IException &e) {\n      e.print();'
        assert s.count(old)==1
        s=s.replace(old,old.replace('e.print();','throw;'))
    if name.endswith('/ControlNetFilter/ControlNetFilter.cpp'):
        # Fallback surface coordinates depend only on this point's reference
        # measurement, never on its partner or the current filtered list size.
        # On a removable drive the quadratic number of camera opens dominates
        # even a small network. Scope the cache to this single invocation and
        # never retain a Camera, a Cube or a pointer to a removed network point.
        begin=s.index('  void ControlNetFilter::PointDistanceFilter(')
        end=s.index('    GenerateImageStats();',begin)
        fn=s[begin:end]
        anchor='    bool bMinDistance = false;'
        assert fn.count(anchor)==1 and fn.count('CameraFactory::Create(')==2
        fn=fn.replace(anchor,'''    std::map<QString, SurfacePoint> projected;
    auto surface = [&](const ControlPoint *point, const ControlMeasure *measure) -> SurfacePoint {
      SurfacePoint value = point->GetAdjustedSurfacePoint();
      if (value.Valid()) return value;
      const QString id = point->GetId();
      auto cached = projected.find(id);
      if (cached != projected.end()) return cached->second;
      Cube cube(mSerialNumList.fileName(measure->GetCubeSerialNumber()), "r");
      std::unique_ptr<Camera> camera(CameraFactory::Create(cube));
      if (camera->SetImage(measure->GetSample(), measure->GetLine())) {
        value.SetSpherical(Latitude(camera->UniversalLatitude(), Angle::Degrees),
                           Longitude(camera->UniversalLongitude(), Angle::Degrees),
                           Distance(camera->LocalRadius()));
        if (value.Valid()) projected.emplace(id, value);
      }
      return value;
    };

'''+anchor)
        for n,stop in [('1','\n      }\n      else'),('2','\n\n          dDist = surfacePt1.')]:
            start=fn.index('surfacePt'+n+' = cp'+n+'->GetAdjustedSurfacePoint();')
            finish=fn.index(stop,start)
            fn=fn[:start]+f'surfacePt{n} = surface(cp{n}, cp{n}RefMeasure);'+fn[finish:]
            fn=fn.replace('Camera *cam'+n+';','')
        assert fn.count('CameraFactory::Create(')==1 and fn.count(' = surface(cp')==2
        s='#include <map>\n#include <memory>\n'+s[:begin]+fn+s[end:]
    if name.endswith('/GroundGrid/GroundGrid.h'):
        # Width and height are 32-bit values. Their product and the grid's
        # byte and bit addresses need to remain wide under the Win64 ABI.
        assert s.count('unsigned long p_gridSize;')==1
        s=s.replace('#define GroundGrid_h','#define GroundGrid_h\n#include <cstddef>',1)
        s=s.replace('unsigned long p_gridSize;','std::size_t p_gridSize;')
    if name.endswith('/GroundGrid/GroundGrid.cpp'):
        assert s.count('unsigned long bitPosition = (y * p_width) + x;')==2
        assert s.count('byteContainer > p_gridSize')==2
        size='(unsigned long)(ceil(width * height / 8.0) + 0.5)'
        assert s.count(size)==1
        s=s.replace('namespace Isis {','''namespace Isis {
  namespace {
    constexpr std::size_t gridBitIndex(unsigned width, unsigned x, unsigned y) {
      return std::size_t(y) * width + x;
    }
    constexpr std::size_t gridByteCount(unsigned width, unsigned height) {
      return (std::size_t(width) * height + 7) / 8;
    }
    static_assert(gridBitIndex(65536, 1, 65536) == 4294967297ULL);
    static_assert(gridByteCount(65536, 65536) == 536870912ULL);
    static_assert(gridByteCount(262144, 131073) == 4295000064ULL);
    static_assert(gridByteCount(3, 3) == 2);
  }
''',1)
        s=s.replace(size,'gridByteCount(width, height)')
        s=s.replace('unsigned long bitPosition = (y * p_width) + x;',
                    'std::size_t bitPosition = gridBitIndex(p_width, x, y);')
        s=s.replace('unsigned long byteContainer','std::size_t byteContainer')
        s=s.replace('unsigned long i = 0; i < p_gridSize','std::size_t i = 0; i < p_gridSize')
        s=s.replace('byteContainer > p_gridSize','byteContainer >= p_gridSize')
    if name.endswith('/socetlinescankeywords/socetlinescankeywords.cpp'):
        # Pass HRSC file names directly to the bundled tabledump. A shell
        # command string loses Unicode and splits paths at spaces.
        first=s.index('    // system call to ISIS function tabledump')
        last=s.index('    // read table back in.',first)
        s='#include <QProcess>\n'+s[:first]+'''    if (!prefix.isValid()) return -1;
    int n = QProcess::execute(FileName("$ISISROOT/bin/tabledump.exe").expanded(),
        {"from=" + cubefname.expanded(), "to=" + tablefname.expanded(), "name=LineScanTimes"});
    if (n != 0) return -1;

'''+s[last:]
    # User-supplied RunCommand strategies require Windows command interpreter
    # semantics. Do not convert the user's command or file names to Latin-1.
    if name.endswith(('/isisminer/RunCommandStrategy.cpp','/ProgramLauncher/ProgramLauncher.cpp')):
        command='cmd' if name.endswith('/RunCommandStrategy.cpp') else 'fullCommand'
        query=f'system({command}.toLatin1().data())'
        if s.count(query)!=(3 if command=='cmd' else 1):raise ValueError('Review command handling '+name)
        s=s.replace(query,f'_wsystem({command}.toStdWString().c_str())')
    if name.endswith('/isisminer/isisminer.cpp'):
        # PARAMETERS uses @key:value and comma-separated values. A Windows
        # drive prefix belongs to the value. Keep rejecting arbitrary extra
        # colons, including malformed parameters with a second separator.
        original='QStringList keyval = parm.split(":", Qt::SkipEmptyParts);'
        if s.count(original)!=1:raise ValueError('Check IsisMiner parameter syntax')
        s=s.replace(original,r'''QStringList keyval;
        const qsizetype boundary = parm.indexOf(':');
        if (boundary > 0 && boundary + 1 < parm.size()) {
          QStringList parts = parm.mid(boundary + 1).split(',');
          bool valid = true;
          for (QString &part : parts) {
            if (!part.contains(':')) continue;
            const QChar drive = part.at(0).toUpper();
            if (part.size() < 3 || drive < QChar('A') || drive > QChar('Z') ||
                part.at(1) != ':' || (part.at(2) != '/' && part.at(2) != '\\') ||
                part.indexOf(':', 2) >= 0) {
              valid = false;
              break;
            }
            part.replace('\\', '/');
          }
          if (valid) keyval << parm.left(boundary) << parts.join(',');
        }''')
    if name.endswith('/rgb2hsv/main.cpp'):
        original='hue[i] = hsv.hueF() * 360.0;'
        assert s.count(original)==1
        s='#include "HueDegrees.h"\n'+s.replace(original,'hue[i] = IsisWin::hueDegrees(rgb);')
    if name.endswith('/ringspt/CameraRingsPointInfo.cpp'):
        # ComputeAzimuth restores a sample/line position even for a ground
        # query. The upstream second call therefore starts on the image ray,
        # unlike the first one. Establish that same origin explicitly and
        # validate the value that will actually be serialized.
        for method,var in [('SpacecraftAzimuth','spacecraftAzi'),('SunAzimuth','sunAzi')]:
            old=f'if (Isis::IsValidPixel(camera()->{method}())) {{\n          double {var} = camera()->{method}();'
            assert s.count(old)==1
            prefix=('const bool onImageRay = camera()->SetImage(camera()->Sample(), camera()->Line());\n        '
                    if method=='SpacecraftAzimuth' else '')
            s=s.replace(old,prefix+f'const double {var} = onImageRay ? camera()->{method}() : Isis::Null;\n        if (Isis::IsValidPixel({var})) {{')
    if name.endswith('/ProcessRubberSheet/ProcessRubberSheet.cpp'):
        from warp import adapt
        from forward_edge import refine
        s=refine(adapt(s))
    if name.endswith('/ProcessMapMosaic/ProcessMapMosaic.h'):
        # Do not change explicitly requested bounds or the dimensions of a
        # legacy single-cube projection. Round only a computed union of grids.
        old='bool p_createMosaic;'
        assert s.count(old)==1
        s=s.replace(old,old+'\n      bool p_mergingImages = false;')
    if name.endswith('/ProcessMapMosaic/ProcessMapMosaic.cpp'):
        s='#include "MosaicPixelSpan.h"\n#include <QScopedValueRollback>\n'+s
        old='    return SetOutputCube(propagationCubes[0].toString(), xmin, xmax, ymin, ymax,'
        assert s.count(old)==2
        s=s.replace(old, '    QScopedValueRollback<bool> merging(p_mergingImages, propagationCubes.size()>1);\n'+old,1)
        for extent in ('firstProj->ToWorldX(xmax) - firstProj->ToWorldX(xmin)',
                       'firstProj->ToWorldY(ymin) - firstProj->ToWorldY(ymax)'):
            old='(int)(ceil('+extent+') + 0.5)'
            assert s.count(old)==2
            s=s.replace(old,'p_mergingImages ? IsisWin::mosaicPixelSpan('+extent+') : '+old,1)
    if name.endswith('/hijitter/main.cpp'):
        # Keep this pipeline's explicit extended setting consistent with the
        # library default. Pass through the operator's explicit selection.
        entry='void IsisMain() {'
        assert s.count(entry)==1
        s=s.replace(entry,entry+'''
  if (qEnvironmentVariableIsEmpty("ISIS_STABLE_WARP")) {
    qputenv("ISIS_STABLE_WARP", "extended");
  }''')
        # A Windows process can still hold the uncropped cube open after a
        # camera read. Do not remove the destination and hope that rename()
        # succeeds. Keep intermediates private and write final crops directly.
        s='#include <QTemporaryDir>\n#include <QDir>\n#include <QFile>\n#include <memory>\n'+s
        anchor='  mainPipeline.Application("noproj").SetOutputParameter("TO", "jitter");'
        assert s.count(anchor)==1
        s=s.replace(anchor,anchor+'''
  std::unique_ptr<QTemporaryDir> cropArea;
  std::vector<QString> cropTargets;
  if (ui.GetBoolean("CROP")) {
    cropArea = std::make_unique<QTemporaryDir>(QDir::tempPath()+"/hijitter-XXXXXX");
    if (!cropArea->isValid()) {
      throw IException(IException::Io, "Unable to create the crop staging directory", _FILEINFO_);
    }
    FileList uncropped;
    for (int i=0; i<g_numFiles; ++i) {
      cropTargets.push_back(mainPipeline.FinalOutput(i));
      uncropped.append(FileName(cropArea->filePath("raw"+toString(i)+".cub")));
    }
    FileName intermediates(cropArea->filePath("cubes.lis"));
    uncropped.write(intermediates);
    mainPipeline.SetOutputListFile(intermediates);
  }''')
        s=s.replace('QString outFile = "temp_"+tag+".cub";','QString outFile = cropTargets.at(i);')
        old='''      remove(inFile.toLatin1().data());
      rename(outFile.toLatin1().data(), inFile.toLatin1().data());'''
        assert old in s
        s=s.replace(old,'''      Cube saved;
      saved.open(FileName(outFile).expanded(), "r");
      if (saved.lineCount()!=numLines) {
        throw IException(IException::Io, "Unexpected line count in cropped output " + outFile, _FILEINFO_);
      }
      saved.close();''')
        remove='remove(g_tempFiles[tempFile].toLatin1().data());'
        assert s.count(remove)==1
        # Only the diagnostic runner requests retention. It owns the private
        # work directory, reads the two registrations and removes the tree.
        s=s.replace(remove,'''if (qgetenv("ISIS_HIJITTER_KEEP_FIRST_PASS") != "1") {
      QFile::remove(g_tempFiles[tempFile]);
    }''')
    if name.endswith(('/shadow/ShadowFunctor.cpp','/phoemplocal/main.cpp','/remrx/main.cpp')):
        s='#include "isis_pixel_order.h"\n'+s.replace('srand(', 'IsisWin::pixelOrder().seed(').replace('rand()', 'IsisWin::pixelOrder().next()').replace('RAND_MAX', '2147483647')
    if name.endswith('/findfeatures/QDebugLogger.h'):
        assert s.count('"/dev/null"') == 2
        # Expanding a Windows device name through the normal ISIS FileName
        # and Qt path canonicalization fails. Use a real sequential sink.
        s=s.replace('class QDebugLogger {', '''class DiscardLogDevice final : public QIODevice {
  public:
    DiscardLogDevice() { open(QIODevice::WriteOnly | QIODevice::Unbuffered); }
    bool isSequential() const override { return true; }
  protected:
    qint64 readData(char *, qint64) override { return -1; }
    qint64 writeData(const char *, qint64 n) override { return n; }
};

class QDebugLogger {''')
        s=s.replace('return ( create( "/dev/null", QIODevice::WriteOnly | QIODevice::Unbuffered ) );',
                    'return QDebugStream(new QDebugLogger());')
        s=re.sub(r'm_dbugfile.reset\( QDebugLogger::open\("/dev/null",.*?\) \);',
                 'm_dbugfile.reset(new DiscardLogDevice());',s,flags=re.S)
        s=s.replace('QScopedPointer<QFile>', 'QScopedPointer<QIODevice>')
        assert '"/dev/null"' not in s
    if name.endswith('/BundleAdjust/BundleAdjust.cpp'):
        # cholmod_l_* always stores int64_t indices, even where long is 32-bit.
        s='#include <cstdint>\n'+s
        s=s.replace('long *tripletColumns = (long*) m_cholmodTriplet->i;',
            'if (m_cholmodTriplet->itype != CHOLMOD_LONG) return false;\n    auto *tripletColumns = static_cast<std::int64_t *>(m_cholmodTriplet->i);')
        s=s.replace('long *tripletRows = (long*) m_cholmodTriplet->j;',
            'auto *tripletRows = static_cast<std::int64_t *>(m_cholmodTriplet->j);')
        s=s.replace('long numEntries = 0;', 'std::int64_t numEntries = 0;')
        s=s.replace('    // analyze matrix', '''    if (!m_cholmodNormal) {
      throw IException(IException::Programmer, "CHOLMOD triplet conversion failed", _FILEINFO_);
    }
    // analyze matrix''',1)
        s=s.replace('    cholmod_l_factorize(m_cholmodNormal, m_L, &m_cholmodCommon);',
            '''    if (!m_L || !cholmod_l_factorize(m_cholmodNormal, m_L, &m_cholmodCommon)) {
      throw IException(IException::Programmer, "CHOLMOD factorization failed", _FILEINFO_);
    }''')
        s=s.replace('    // copy right-hand side vector into b', '    if (!b) throw IException(IException::Programmer, "CHOLMOD right hand side allocation failed", _FILEINFO_);\n    // copy right-hand side vector into b')
        s=s.replace('    // copy solution vector x out into m_imageSolution', '''    if (!x) {
      cholmod_l_free_dense(&b, &m_cholmodCommon);
      throw IException(IException::Programmer, "CHOLMOD solve failed", _FILEINFO_);
    }
    // copy solution vector x out into m_imageSolution''')
    if name.endswith('/isisexport/isisexport.cpp'):
        s='#include <QFileInfo>\n#include <QCryptographicHash>\n#include <QFile>\n'+s
        route='    if (!templateFn.fileExists()) {'
        offset='if (templateFn.name() == "LROCNacEdr.tpl") {'
        assert s.count(route)==1 and s.count(offset)==1
        # The distributed archive template points to a fixed-size .img,
        # not to the BSQ file just written. For explicit TEMPLATE only
        # substitute the byte-identical installed original. Respect copies,
        # including personal templates with the same basename.
        s=s.replace(route,'''
    if (templateFn.name().compare("TGOCaSSIS.tpl", Qt::CaseInsensitive) == 0 &&
            icube->bandCount() == 1 && icube->pixelType() == Real &&
            icube->byteOrder() == Lsb && !icube->hasGroup("Mapping") &&
            icube->hasGroup("Instrument") && icube->hasGroup("Archive") &&
            icube->hasGroup("BandBin") &&
            icube->group("Instrument").hasKeyword("ExposureDuration") &&
            icube->group("BandBin").hasKeyword("Center") &&
            cubeLabel.findObject("IsisCube").findObject("Core")
              .findGroup("Dimensions").findKeyword("Bands")[0].toInt() == 1) {
      bool useBsq = !ui.WasEntered("TEMPLATE");
      if (!useBsq) {
        const FileName stock("$ISISROOT/appdata/export/TGOCaSSIS.tpl");
        QFile file(templateFn.expanded());
        if (QFileInfo(file).absoluteFilePath().compare(
              QFileInfo(stock.expanded()).absoluteFilePath(), Qt::CaseInsensitive) == 0 &&
            file.open(QIODevice::ReadOnly) && file.size() == 17001) {
          useBsq = QCryptographicHash::hash(file.readAll(), QCryptographicHash::Sha256).toHex()
                   == "c050b65102491934b9bdb6504d9357e5417092cc71fbc3373c42c24ffbcc5fe2";
        }
      }
      if (useBsq) templateFn = FileName("$ISISROOT/appdata/export/TGOCaSSIS_BSQ.tpl");
    }
'''+route)
        s=s.replace(offset,'if (templateFn.name() == "LROCNacEdr.tpl" || templateFn.name() == "TGOCaSSIS_BSQ.tpl") {')
        s=s.replace('    CubeAttributeOutput outputAttributes("+bsq");','''    const QFileInfo inputSource(icube->fileName());
    const QFileInfo outputLabel(outputFileName.expanded());
    const QFileInfo outputData(FileName(outputCubePath).expanded());
    const auto aliases = [](const QFileInfo &lhs, const QFileInfo &rhs) {
      // QFileInfo equality can compare two empty canonical paths when
      // neither destination exists yet. Compare their absolute names first.
      if (lhs.absoluteFilePath().compare(rhs.absoluteFilePath(), Qt::CaseInsensitive) == 0) return true;
      if (!lhs.exists() || !rhs.exists()) return false;
      std::error_code ec;
      return std::filesystem::equivalent(std::filesystem::u8path(lhs.absoluteFilePath().toStdString()),
                                        std::filesystem::u8path(rhs.absoluteFilePath().toStdString()), ec) && !ec;
    };
    QList<QFileInfo> outputs = {outputLabel, outputData};
    if (ui.WasEntered("DATA")) outputs.append(QFileInfo(FileName(ui.GetFileName("DATA")).expanded()));
    bool conflict = false;
    for (int i = 0; i < outputs.size(); ++i) {
      conflict |= aliases(outputs[i],inputSource);
      if (ui.WasEntered("TEMPLATE"))
        conflict |= aliases(outputs[i],QFileInfo(FileName(ui.GetFileName("TEMPLATE")).expanded()));
      for (int j = 0; j < i; ++j) conflict |= aliases(outputs[i], outputs[j]);
    }
    if (conflict) {
      throw IException(IException::User, "The exported label, data cube and input must have different file names", _FILEINFO_);
    }
    CubeAttributeOutput outputAttributes("+bsq");''')
    if name.endswith('/Application/Application.cpp'):
        # CLI barscale needs a QApplication for QPainter, but no desktop.
        # Use the portable FreeType backend for reproducible text even on a
        # machine with per-monitor scaling or Windows DirectWrite enabled.
        anchor='if (p_applicationForceGuiApp) {'
        assert s.count(anchor)==1
        s=s.replace(anchor,anchor+'''
          if (f.name().compare("barscale.xml", Qt::CaseInsensitive) == 0)
            qputenv("QT_QPA_PLATFORM", "offscreen");''')
    if name.endswith('/barscale/main.cpp'):
        s=s.replace('#include <QFont>', '#include <QFont>\n#include <QFontDatabase>\n#include <QCoreApplication>')
        s=s.replace('  QFont font;', '''  QFont font;
  const int id = QFontDatabase::addApplicationFont(
      QCoreApplication::applicationDirPath() + "/../share/fonts/NotoSans-Regular.ttf");
  const auto families = QFontDatabase::applicationFontFamilies(id);
  if (!families.isEmpty()) font.setFamily(families.first());
  // Use the upstream Linux fontconfig default. Qt's Windows backend
  // rounds horizontal advances when full hinting is used.
  font.setHintingPreference(QFont::PreferVerticalHinting);''')
    if name.endswith('/tgocassisstitch/tgocassisstitch.cpp'):
        s=s.replace('QString frameIdentifier = frameKey.split("/").last();',
                    'QString frameIdentifier = frameKey.split("/").last();\n        frameIdentifier.replace(\':\', \'.\');')
    if basename=='mvic2isis.cpp':
        s=s.replace('sclkCode = fitslabel.findKeyword("SPCSCID", Pvl::Traverse);','sclkCode = int(fitslabel.findKeyword("SPCSCID", Pvl::Traverse));')
    if basename=='ProcessPolygons.cpp':
        s=s.replace('geos::geom::prep::PreparedPolygon *preparedPoly =\n        new geos::geom::prep::PreparedPolygon(intersectPoly);',
                    'auto preparedPoly = geos::geom::prep::PreparedGeometryFactory::prepare(intersectPoly);')
        s=s.replace('delete intersectPoly;\n      delete preparedPoly;', 'preparedPoly.reset();\n      delete intersectPoly;')
    if basename=='KernelDb.cpp':
        s=s.replace('curl_easy_setopt(curl, CURLOPT_URL, url.c_str());','''curl_easy_setopt(curl, CURLOPT_URL, url.c_str());
    QByteArray certs = FileName("$ISISROOT/lib/python3.14/site-packages/certifi/cacert.pem").expanded().toUtf8();
    curl_easy_setopt(curl, CURLOPT_CAINFO, certs.constData());
    curl_easy_setopt(curl, CURLOPT_SSL_VERIFYHOST, 2L);
    curl_easy_setopt(curl, CURLOPT_SSL_VERIFYPEER, 1L);
    curl_easy_setopt(curl, CURLOPT_SSL_OPTIONS, long(CURLSSLOPT_NATIVE_CA));
    curl_easy_setopt(curl, CURLOPT_CONNECTTIMEOUT, 20L);
    curl_easy_setopt(curl, CURLOPT_TIMEOUT, 180L);''')
    if basename=='spiceserver.cpp':
        s='#include <QDir>\n'+s
        s=s.replace('FileName::createTempFile( ui.GetCubeName("TEMPFILE") )',
                    'FileName::createTempFile(ui.WasEntered("TEMPFILE") ? ui.GetCubeName("TEMPFILE") : QDir::tempPath() + "/inputLabels.cub")')
    if basename=='SpiceClient.cpp':
        s=s.replace('p_request->setUrl(QUrl(url));','''QUrl endpoint(url);
    if (endpoint.port()==-1 && port>0 && port!=80 && port!=443) endpoint.setPort(port);
    p_request->setUrl(endpoint);
    p_request->setTransferTimeout(180000);''')
    if basename=='PipelineApplication.h':
        s=s.replace('~PipelineApplication() {};','~PipelineApplication();')
        s=s.replace('  };\n};\n#endif','  };\n  inline PipelineApplication::~PipelineApplication() = default;\n};\n#endif')
    if basename=='GdalIoHandler.cpp':
        # A mask is a property of the file, not of an individual open handle.
        # Reopening a TIFF must not create/reset masks. Never delete CPLMalloc
        # memory with a C++ allocator in another DLL.
        s='#include <algorithm>\n#include <vector>\n'+s
        s=block(s,'    // Check if we need to create the mask band',
                '    GDALRasterBand *band = m_geodataSet->GetRasterBand(1);','')
        s=block(s,'    int *pbSuccess = new int;', '  BigInt GdalIoHandler::getDataSize()', '''
    int hasNoData = FALSE;
    m_gdalNoDataValue = band->GetNoDataValue(&hasNoData);
    if (!hasNoData) m_gdalNoDataValue = std::numeric_limits<double>::quiet_NaN();
  }

  GdalIoHandler::~GdalIoHandler() {
    clearCache();
    if (m_geodataSet && m_datasetOwner) GDALClose(m_geodataSet);
  }

'''+adapter('GdalWindows.inc')+'\n')
        s=s.replace('    m_samples = m_geodataSet->GetRasterXSize();','''    if (!m_geodataSet || !m_geodataSet->GetRasterCount())
      throw IException(IException::Io, "No readable GDAL raster bands", _FILEINFO_);
    m_samples = m_geodataSet->GetRasterXSize();''')
        # Test in the double domain for integer DNs. Casting NaN or an
        # out-of-range nodata sentinel to a narrow integer is undefined.
        s,n=re.subn(r'raw == \((?:unsigned )?(?:int|short|signed char|char)\) m_gdalNoDataValue',
                    'double(raw) == m_gdalNoDataValue',s)
        assert n==6
    if basename in ('Cube.cpp','Pvl.cpp'):
        s=s.replace('GetMetadata("json:ISIS3"), false)', 'GetMetadata("json:ISIS3"))')
        if basename=='Cube.cpp':
            # SetMetadata expects a null-terminated list in both the blob and
            # final GeoTIFF write paths. Keep pointers local to each call.
            s,n=re.subn(r'char \*\*\s*outputMetadata = new char\*\[1\];',
                        'char *outputMetadata[2]{};',s)
            assert n==2 and s.count('delete []outputMetadata;')==2
            s=re.sub(r'(?m)^ *delete \[\]outputMetadata;\n','',s)
            s=s.replace('double *padfTransform = new double[6];','double padfTransform[6]{};')
            s=s.replace('          delete[] padfTransform;','')
            # Explicit per-band masks for multiband TIFFs. The GTiff internal
            # mask is shared across bands; reserve it for single-band outputs.
            s=s.replace('    GDALDriver* driver = GetGDALDriverManager()->GetDriverByName(driverName.',
                '''    CPLStringList options(papszOptions, true);
    GDALDriver* driver = GetGDALDriverManager()->GetDriverByName(driverName.''')
            s=s.replace('GDALDataset *dataset = driver->Create(', 'GDALDatasetUniquePtr dataset(driver->Create(')
            s=s.replace('IsisPixelToGdal(pixelType()), papszOptions);','IsisPixelToGdal(pixelType()), options.List()));')
            s=block(s,'        band->CreateMaskBand(GMF_ALPHA);','      CSLDestroy( papszOptions );',
                '''        CPLConfigOptionSetter maskConfig("GDAL_TIFF_INTERNAL_MASK", bandCount() == 1 ? "YES" : "NO", false);
        if (band->CreateMaskBand(bandCount() == 1 ? GMF_PER_DATASET : 0) != CE_None ||
            !band->GetMaskBand() || band->GetMaskBand()->Fill(255) != CE_None)
          throw IException(IException::Io, "Cannot initialize GeoTIFF mask [" + dataFileName + "]", _FILEINFO_);
      }
''').replace('      CSLDestroy( papszOptions );','')
            assert 'GDALDatasetUniquePtr dataset(driver->Create(' in s and 'options.List()' in s
    if basename=='NaifDskPlateModel.cpp':
        s=s.replace('int NaifDskPlateModel::number','SpiceInt NaifDskPlateModel::number')
    if basename=='Gui.cpp':
        s='#include <QDesktopServices>\n#include <QUrl>\n'+s
        start=s.index('  void Gui::AboutIsis() {')
        end=s.index('\n  }',s.index('void Gui::AboutProgram()',start))
        s=s[:start]+'''  void Gui::AboutIsis() {
    QDesktopServices::openUrl(QUrl("https://isis.astrogeology.usgs.gov/"));
  }

  void Gui::AboutProgram() {
    const QString app = Isis::Application::GetUserInterface().ProgramName();
    QDesktopServices::openUrl(QUrl("https://isis.astrogeology.usgs.gov/Application/presentation/Tabbed/" +
                                  app + "/" + app + ".html"));'''+s[end:]
    if basename=='CameraFactory.cpp':
        s=s.replace('{"*.so", "*.dylib"}','{"*.dll"}')
    if name.endswith('/qview/main.cpp'):
        s=s.replace('  vw->show();','''  vw->show();
  if (qEnvironmentVariableIsSet("ISIS_WIN_GUI_TEST")) { fprintf(stdout,"QVIEW_READY\\n"); fflush(stdout); }''')
        s=s.replace('openingAFileSucceeded = true;', '''openingAFileSucceeded = true;
        if (qEnvironmentVariableIsSet("ISIS_WIN_GUI_TEST")) { fprintf(stdout,"QVIEW_CUBE_OPENED\\n"); fflush(stdout); }''')
        s=s.replace('  int status = app->exec();', '''  if (qEnvironmentVariableIsSet("ISIS_WIN_GUI_TEST")) { fprintf(stdout,"QVIEW_EVENT_LOOP\\n"); fflush(stdout); }
  int status = app->exec();
  if (qEnvironmentVariableIsSet("ISIS_WIN_GUI_TEST")) { fprintf(stdout,"QVIEW_LOOP_ENDED\\n"); fflush(stdout); }''')
    if basename in ('Workspace.cpp','CubeViewport.cpp'):
        # In self-test mode, pinpoint a failed load without accepting a window
        # until the image has reached the viewport and the event loop is live.
        sites={'Workspace.cpp':[
            ('cube->open(cubename);','CUBE'),
            ('ViewportMdiSubWindow *window(new ViewportMdiSubWindow(cube));','SUBWINDOW'),
            ('m_mdi->addSubWindow(window);','ADD'),
            ('window->show();','SHOW'),
            ('emit cubeViewportAdded(result);','ANNOUNCE')],
            'CubeViewport.cpp':[
            ('p_cubeId = p_cubeData->AddCube(p_cube);','THREAD'),
            ('p_groundMap = new UniversalGroundMap(*p_cube);','GROUND'),
            ('QString cubeFileName = p_cube->fileName();','GEOMETRY'),
            ('p_grayBuffer = new ViewportBuffer(this, p_cubeData, p_cubeId);','BUFFER'),
            ('p_image = new QImage(viewport()->size(), QImage::Format_RGB32);','IMAGE')]}
        for line,marker in sites[basename]:
            s=s.replace(line,line+'\n      if (qEnvironmentVariableIsSet("ISIS_WIN_GUI_TEST")) { fprintf(stdout,"QVIEW_'+marker+'\\n"); fflush(stdout); }',1)
    if name.endswith('/mocuncompress/main.cpp'):
        s=block(s,'  if(argc < 3) {','  while(1) {\n    int count;',r'''  if (argc < 3) {
    printf("\nEnter name of file to be decompressed: ");
    if (!fgets(infname, sizeof(infname), stdin)) return 1;
    infname[strcspn(infname, "\r\n")] = 0;
    printf("\nEnter name of uncompressed output file: ");
    if (!fgets(outfname, sizeof(outfname), stdin)) return 1;
    outfname[strcspn(outfname, "\r\n")] = 0;
  }
  else {
    if (strlen(argv[1]) >= sizeof(infname) || strlen(argv[2]) >= sizeof(outfname)) return 1;
    strcpy(infname, argv[1]);
    strcpy(outfname, argv[2]);
  }
  infile = fopen(infname, "rb");
  if (!infile) {
    fprintf(stderr, "Can't open %s\n", infname);
    return 1;
  }
  if (fseek(infile, 0, SEEK_END) || ftell(infile) < long(2048 + sizeof(msdp_header))) {
    fprintf(stderr, "Missing MOC fragment header in %s\n", infname);
    fclose(infile);
    return 1;
  }
  rewind(infile);
''')
        s=s.replace('struct msdp_header h, lasth;', 'static struct msdp_header h{}, lasth{};')
    if '/mocuncompress/' in name:
        s=re.sub(r'\bbzero\((\w+),',r'memset(\1, 0,',s)
    s=s.replace('#include <curl/curl.h>','#include "win_curl.h"')
    if name.endswith('qview/main.cpp'):
        s=s.replace('#include <sys/socket.h>','#include <QLocalSocket>').replace('#include <sys/un.h>','')
        s=block(s,'  QString p_socketFile =','  QIsisApplication *app',adapter('qview_client.inc')+'\n')
        s=s.replace('    remove(p_socketFile.toLatin1().data());','')
    if basename=='SocketThread.cpp':s=adapter('SocketThread.cpp')
    if basename=='SocketThread.h':
        s=s.replace('#include <QThread>','#include <QThread>\n#include <atomic>').replace('bool p_done;', 'std::atomic_bool p_done{false};')
    if basename in ('EmbreeTargetShape.h','EmbreeTargetShape.cpp','EmbreeShapeModel.h'):
        s=s.replace('embree3/','embree4/').replace('pcl::PolygonMesh','WinMesh')
    if basename=='EmbreeTargetShape.h':
        s=block(s,'// PointCloudLibrary includes','#include "FileName.h"','#include "WinMesh.h"\n')
        s=block(s,'      pcl::PointCloud','      RTCDevice','')
    if basename=='EmbreeTargetShape.cpp':
        s='#include <assimp/Importer.hpp>\n#include <assimp/scene.h>\n#include <assimp/postprocess.h>\n'+s
        s=s.replace('RTC_SCENE_FLAG_ROBUST | RTC_SCENE_FLAG_CONTEXT_FILTER_FUNCTION','RTC_SCENE_FLAG_ROBUST')
        s=s.replace('        m_cloud(),','')
        s=s.replace('pcl::PointCloud<pcl::PointXYZ>::Ptr cloud(new pcl::PointCloud<pcl::PointXYZ>);',
                    'std::vector<WinMesh::Point> cloud;\n    cloud.reserve(numVertices);')
        s=s.replace('cloud->push_back(pcl::PointXYZ(', 'cloud.push_back(WinMesh::Point(').replace('pcl::Vertices','WinMesh::Face')
        s=block(s,'    mesh->polygons = polygons;', '    delete [] verticesArray;',
                '    mesh->polygons = std::move(polygons);\n    mesh->cloud = std::move(cloud);\n')
        s=block(s,'    WinMesh::Ptr mesh( new WinMesh );','    return mesh;',adapter('ReadMesh.inc'))
        s=block(s,'    // The points are stored in a pcl::','    RTCGeometry rtcMesh','')
        s=s.replace('m_cloud.points[','m_mesh->cloud[').replace('m_mesh->cloud.height * m_mesh->cloud.width','int(m_mesh->cloud.size())')
        for cmd,typ,cast in [('Intersect','Intersect','RTCRayHit'),('Occluded','Occluded','RTCRay')]:
            s=re.sub(r'RTCIntersectContext context;\s+rtcInitIntersectContext\(&context\);\s+rtc'+cmd+r'1\(m_scene,[^;]*;',
                   'RTCRayQueryContext context;\n      rtcInitRayQueryContext(&context);\n      RTC'+typ+'Arguments args;\n      rtcInit'+typ+'Arguments(&args);\n      args.context = &context;\n      rtc'+cmd+'1(m_scene, ('+cast+' *)&ray, &args);',s)
    return s
