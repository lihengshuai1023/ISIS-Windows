"""Source fixes built independently for Windows and the isolated Linux references."""
def apply(name,text):
    if name.endswith('/Process/Process.cpp'):
        # Do not leak the file/handle on a failed cube size check. Ownership
        # passes to the process only after all requirements have succeeded.
        old='''        cube->open(FileName(fname).expanded());
      }
    }
    catch(IException &e) {
      delete cube;
      throw;
    }

    CheckRequirements(cube, requirements);'''
        new='''        cube->open(FileName(fname).expanded());
      }
      CheckRequirements(cube, requirements);
    }
    catch(...) {
      delete cube;
      throw;
    }'''
    elif name.endswith('/DemShape/DemShape.cpp'):
        # CSPICE writes a full SpiceBoolean (int). A pointer cast to a
        # one-byte C++ bool permits a write past the end of the object.
        old='''    bool status;
    surfpt_c((SpiceDouble *) &observerPos[0], &lookDirection[0], r, r, r, newIntersectPt,
               (SpiceBoolean*) &status);'''
        new='''    SpiceBoolean status = SPICEFALSE;
    surfpt_c(observerPos.data(), lookDirection.data(), r, r, r, newIntersectPt,
             &status);'''
    elif name.endswith('/CameraStatistics/CameraStatistics.h'):
        from pathlib import Path
        content=(Path(__file__).resolve().parents[1]/'src/RadiusStatistics.inc').read_text()
        text=text.replace('#include <QString>','#include <QString>\n#include <cmath>\n#include <vector>\n#include "Statistics.h"')
        text=text.replace('const Statistics * getLocalRaduisStat()', 'const LocalRadiusStatistics * getLocalRaduisStat()')
        text=text.replace('Statistics *m_localRaduisStat;', 'LocalRadiusStatistics *m_localRaduisStat;')
        old='  class Statistics;'
        new=content
    elif name.endswith('/CameraStatistics/CameraStatistics.cpp'):
        old='m_localRaduisStat = new Statistics();'
        new='m_localRaduisStat = new LocalRadiusStatistics();'
    elif name.endswith('/camstats/camstats.cpp'):
        text=text.replace('"LocalRadiusMaximum,"','"LocalRadiusMinimum,"',1)
        old='writeFlat(os, camStats.getLocalRaduisStat());'
        new='''const auto *radius = camStats.getLocalRaduisStat();
        os << valueToString(radius->Minimum()) << "," <<
              valueToString(radius->Maximum()) << "," <<
              valueToString(radius->Average()) << "," <<
              valueToString(radius->StandardDeviation()) << ",";'''
    elif name.endswith('/shadow/ShadowFunctor.cpp'):
        # Buffer::CopyOverlapFrom returns true for any intersection. It
        # leaves other cells unchanged. A 2 x 2 portal at the edge would
        # thus interpolate with a previous sample or uninitialized memory.
        old='''        if (!portal.CopyOverlapFrom(*quickCache)) {'''
        new='''        const auto fits = [](int start, int size, int origin, int extent) {
          return start >= origin &&
                 static_cast<long long>(start) - origin + size <= extent;
        };
        const bool covered =
            fits(portal.Sample(), portal.SampleDimension(), quickCache->Sample(), quickCache->SampleDimension()) &&
            fits(portal.Line(), portal.LineDimension(), quickCache->Line(), quickCache->LineDimension()) &&
            fits(portal.Band(), portal.BandDimension(), quickCache->Band(), quickCache->BandDimension());
        if (!covered || !portal.CopyOverlapFrom(*quickCache)) {'''
    elif name.endswith('/mdiscal/main.cpp'):
        text=text.replace('#include <QString>','#include <QString>\n#include <QScopeGuard>\n#include <QFile>')
        text=text.replace('  QString reducedFlat = "";','')
        text=text.replace('  ProcessByLine p;', '''  QString reducedFlat;
  // Destroy the process and its input cubes before removing any flat field.
  const auto removeReduced = qScopeGuard([&]() {
    if (!reducedFlat.isEmpty()) QFile::remove(reducedFlat);
  });
  ProcessByLine p;''')
        text=text.replace('      remove(reducedFlat.toLatin1().data());','')
        text=text.replace('    if (!reducedFlat.isEmpty()) remove(reducedFlat.toLatin1().data());','')
        old='''  // Remove the temporary reduced input file if generated
  if (!reducedFlat.isEmpty()) remove(reducedFlat.toLatin1().data());'''
        new=''
    elif name.endswith('/phoemplocal/main.cpp'):
        # The former residual norm subtracts three almost equal numbers.
        # Evaluate the exact same objective from the residuals. No change to
        # the observation grid, constraints, optimizer, model or tolerances.
        text=text.replace('  double sum1=0, sumX=0, sumY=0, sumXX=0, sumXY=0, sumYY=0;',
                          '  double sum1=0, sumX=0, sumY=0, sumXX=0, sumXY=0;\n  double modelGrid[NS][NL];')
        text=text.replace('      sumYY += (y*y);','      modelGrid[i][j] = x;')
        text=text.replace('    arg = (sumYY - 2 * c1 * sumXY + c1 * c1 * sumXX) / sum1;', '')
        old='''    arg = (sumYY + 2 * (c0 * c1 * sumX - c0 * sumY -c1 * sumXY) + c0 * c0 * sum1 + c1 * c1 * sumXX) / sum1;
  }'''
        new='''  }
  long double squared = 0;
  for (int j=0; j<NL; j++) {
    for (int i=0; i<NS; i++) {
      const long double residual = static_cast<long double>(pHapkeArrs.m_hapkeImg[i][j])
                                 - c0 - static_cast<long double>(c1) * modelGrid[i][j];
      squared += residual * residual;
    }
  }
  arg = static_cast<double>(squared / sum1);'''
    elif name.endswith('/ImageOverlapSet/ImageOverlapSet.cpp'):
        # Coincident, nonempty footprints from distinct serial numbers count
        # as overlap too. Otherwise the final !foundOverlap clears the set.
        old='            AddSerialNumbers(p_lonLatOverlaps[outside], p_lonLatOverlaps[inside]);'
        new=old+'''
            if (!poly1->isEmpty() && poly1->getArea() >= 1.0e-14) foundOverlap = true;
            delete p_lonLatOverlaps[inside];'''
    elif name.endswith('/barscale/main.cpp'):
        old='QString outFile = ui.GetFileName("TO");'
        new='QString outFile = ui.GetCubeName("TO");'
    elif name.endswith('/csminit/csminit.cpp'):
        # A projected product can wrap a different sensor model. Save the
        # constructed model's name alongside its serialized state, so a
        # subsequent CameraFactory can reopen that exact representation.
        old='      modelName = modelSpec[1];'
        new='      modelName = QString::fromStdString(model->getModelName());'
        assert text.count(old)==2
    elif name.endswith('/apollofindrx/apollofindrx.cpp'):
        # A cropped metric cube can still list the 11x11 grid of the full
        # film. A wholly off-image search cannot yield a valid observation.
        # All-Null chips can otherwise give a zero score and grow the next
        # search window without bound. Do not alter the fit on valid data.
        old='            chip.SetSize(patternSize + 2*ds , patternSize + 2*dl);'
        new='''            if (currentSample + ds < 1 || currentSample - ds > cube->sampleCount() ||
                currentLine + dl < 1 || currentLine - dl > cube->lineCount()) {
                reseaus["Valid"][res] = "0";
                prog.CheckStatus();
                continue;
            }
            chip.SetSize(patternSize + 2*ds , patternSize + 2*dl);'''
    elif name.endswith('/nocam2map/main.cpp'):
        old='''  PvlGroup results = appLog.findGroup("Mapping");
  if( ui.WasEntered("TO") && ui.IsInteractive() ) {
    Application::GuiLog(results);
  }'''
        new='''  if (ui.WasEntered("TO") && ui.IsInteractive() && appLog.hasGroup("Mapping")) {
    Application::GuiLog(appLog.findGroup("Mapping"));
  }'''
    elif name.endswith('/isisexport/isisexport.cpp'):
        old='''    // Add the original label (from an ingestion app) to the template engine data'''
        new='''    // LROCNacEdr performs numeric offset arithmetic. PVL-to-JSON
    // produces a string. Use the output BSQ cube's actual start byte.
    if (templateFn.name() == "LROCNacEdr.tpl") {
      Cube product;
      product.open(outputCubePath);
      const qlonglong firstByte = product.label()->findObject("IsisCube")
          .findObject("Core").findKeyword("StartByte")[0].toLongLong();
      if (firstByte < 1) {
        throw IException(IException::User, "Invalid exported core byte offset", _FILEINFO_);
      }
      dataSource["MainLabel"]["IsisCube"]["Core"]["StartByte"]["Value"] = firstByte;
      dataSource["MainLabel"]["Label"]["Bytes"]["Value"] = firstByte - 1;
    }
    // Add the original label (from an ingestion app) to the template engine data'''
    elif name.endswith('/tgocassisunstitch/tgocassisunstitch.cpp'):
        old='''      frameletLabel->findGroup("Archive" + g_frameletInfoList[i].m_filterName, PvlObject::Traverse).setName("Archive");'''
        new='''      const QString filterArchive = "Archive" + g_frameletInfoList[i].m_filterName;
      if (frameletLabel->findObject("IsisCube").hasGroup(filterArchive)) {
        frameletLabel->findGroup(filterArchive, PvlObject::Traverse).setName("Archive");
      }
      else {
        // Original CaSSIS products carry only a common Archive group.
        // Preserve it verbatim. A missing archive is still an error.
        g_outputCubes[i]->putGroup(inputLabel->findGroup("Archive", PvlObject::Traverse));
      }'''
    elif name.endswith('/eisstitch/eisstitch.cpp'):
        old='''        int expectedLines = (int)timesTable[i + 1][2] - 1;
        while(writeLine != expectedLines) {
          writeLine++;
        }'''
        new='''        const int nextStart = (int)timesTable[i + 1][2];
        // Both writeLine and the LineStart table field are one-based.
        if (nextStart < writeLine || nextStart > outLines) {
          throw IException(IException::User, "Invalid EIS line start in time table", _FILEINFO_);
        }
        writeLine = nextStart;'''
    else:return text
    if old not in text:raise ValueError('Expected source block in '+name)
    return text.replace(old,new,1)
