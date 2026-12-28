"""Match the application definitions even on optional and error paths.

Only applied to staged copies. Every substitution must match the pinned revision.
The host diagnostic build calls this helper on stock sources independently.
"""
import re

def apply(name, s):
    def edit(old, new, count=1):
        nonlocal s
        if s.count(old) != count:
            raise ValueError(f"Unexpected {name} at {old[:45]!r}")
        s = s.replace(old, new)

    if name.endswith('/jitterfit/jitterfit.cpp'):
        # TO is a registration CSV, not an output raster. Preserve the original
        # fitting and formatting, and report file failures instead of emitting an
        # apparent success if Windows could not create or flush an output.
        edit('ui.GetCubeName("TO")', 'ui.GetFileName("TO")')
        for stream, param in [('outputFile','TO'), ('regStatsFile','TO2'),
                              ('outputCoefficientFile','COEFFICIENTTO'), ('outputResidualFile','RESIDUALTO')]:
            for action in ('open','close'):
                part = re.findall(rf'(?m)^([ ]*{stream}\.{action}\([^\n]*\);)$', s)
                if len(part) != 1:
                    raise ValueError(f'Unexpected {stream}.{action}')
                line = part[0]
                pad = line[:len(line)-len(line.lstrip())]
                edit(line, line+'\n'+pad+'if (!'+stream+') throw IException(IException::Io, '
                    '"Cannot write '+param+' [" + ui.GetFileName("'+param+'") + "]", _FILEINFO_);')

    elif name.endswith('/lronacpho/lronacpho.cpp'):
        # Open the physical file separately from its virtual band selection.
        # The three channels must be phase, emission, incidence (in that order).
        edit('      Cube bpCube;', '''      const QString backplane = FileName(ui.GetCubeName("BACKPLANE")).expanded();
      Cube bpCube;''')
        edit('ui.GetFileName("BACKPLANE")','backplane',4)
        edit('bpBands < 3 || (bpCaiBands != 3 && bpBands > 3)',
             'bpBands < 3 || (bpCaiBands == 0 ? bpBands != 3 : bpCaiBands != 3)')
        # ISIS accepts a virtual band that is outside the physical file here.
        # Check the fully expanded list before handing it to ProcessByLine.
        edit('      CubeAttributeInput cai;', '''      for (const auto &band : backplaneCai.bands()) {
        const int index = band.toInt();
        if (index < 1 || index > bpBands) {
          throw IException(IException::User, "Invalid Backplane: Band [" + band +
                           "] is outside the input cube", _FILEINFO_);
        }
      }
      CubeAttributeInput cai;''')
        # Do not create an output cube until the input backplanes have passed
        # ProcessByLine's dimension checks.
        line = next(x for x in s.splitlines() if 'Cube *oCube = p.SetOutputCube(' in x)
        edit(line,'')
        edit('    // Begin processing by line',
             '    '+line.strip().split(';')[0]+';\n    // Begin processing by line')

    elif name.endswith('/appjit/main.cpp'):
        edit('ui.GetCubeName("FROMLIST")','ui.GetFileName("FROMLIST")')
        edit('ui.GetCubeName("FROM")','list[ifile].toString()')
        edit(' + " is not included in "', ' + "] is not included in "')
        edit('"the input list file " + ui.', '"the input list file [" + ui.')
        edit(' + "is empty";', ' + "] is empty";')

    elif name.endswith('/isisexport/isisexport.cpp'):
        edit('FileName(ui.GetFileName("FROM")).expanded()', 'icube->fileName()')
        # Delay cubeatt until template selection and existence checks succeeded.
        # The amended NAC label builder reads that cube's actual start byte.
        anchor = ('    // LROCNacEdr performs' if '    // LROCNacEdr performs' in s else
                  '    // Add the original label (from an ingestion app)')
        move = '    cubeatt(icube, outputCubePath, outputAttributes);'
        edit(move, '')
        edit(anchor, move+'\n\n'+anchor)
        for stream, param, target in (('outFile','TO','ui.GetFileName("TO")'),
                                      ('jsonDataFile','DATA','FileName(ui.GetFileName("DATA")).expanded()')):
            edit('std::ofstream '+stream+'('+target+'.toStdString());',
                 'std::ofstream '+stream+'(std::filesystem::u8path('+target+'.toStdString()));')
            edit(stream+'.close();', stream+'.close();\n    if (!'+stream+
                 ') throw IException(IException::Io, "Cannot write '+param+' [" + '+
                 target+' + "]", _FILEINFO_);')
        s = '#include <filesystem>\n' + s

    elif name.endswith('/spicefit/main.cpp'):
        # Do not invalidate a stored footprint when the input camera is rejected.
        start = s.index('    //check for existing polygon')
        end = s.index('    // Get the camera',start)
        guard = s[start:end]
        edit(guard, '')
        edit('    cube.write(cmatrix);','    cube.write(cmatrix);\n'+guard.rstrip())
        edit('ui.GetFileName("FROM")','ui.GetCubeName("FROM")')
        edit('    throw IException(IException::User, msg, _FILEINFO_);\n  }\n}',
             '    throw IException(e, IException::User, msg, _FILEINFO_);\n  }\n}')
    return s
