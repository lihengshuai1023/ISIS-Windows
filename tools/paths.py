"""Windows file and process semantics shared by all applications."""
import re
from layout import *
def adapt(name,f,s,block):
    from pvl_windows import adapt as pvl_windows
    s=pvl_windows(f,s,block)
    if name.endswith('/Camera/Camera.cpp'):
        # Keep the original conventions on the polar axis and the exact
        # meridian / antimeridian. In other quadrants avoid using acos twice
        # for near-nadir observations. The one-ulp error in cos(distance)
        # is otherwise strongly amplified as the two points approach.
        anchor='    double C = (cglon - cslon) * PI / 180.0;'
        assert s.count(anchor)==1
        s=s.replace(anchor,'''    const double deltaDegrees = cslon - cglon;
    if (std::abs(glat) < 90.0 && std::abs(slat) < 90.0 &&
        deltaDegrees != 0.0 && std::abs(deltaDegrees) < 180.0) {
      // Tangent-plane east and north components of the second unit vector.
      // Use the half-angle form of 1 - cos(dlon) to avoid cancellation.
      const double dlon = deltaDegrees * (PI / 180.0);
      const double p = glat * (PI / 180.0);
      const double q = slat * (PI / 180.0);
      const double half = std::sin(dlon * 0.5);
      const double east = std::cos(q) * std::sin(dlon);
      const double north = std::sin((slat - glat) * (PI / 180.0)) +
                           2.0 * std::sin(p) * std::cos(q) * half * half;
      if (east != 0.0 || north != 0.0) {
        double bearing = std::atan2(east, north) * (180.0 / PI);
        if (bearing < 0.0) bearing += 360.0;
        return bearing == 360.0 ? 0.0 : bearing;
      }
    }
''' + anchor)
    if f=='Constants.h':
        s=s.replace('#if (defined(__SunOS__)','#if !defined(_WIN32) && (defined(__SunOS__)')
        s=s.replace('typedef long long int BigInt;', 'typedef long long int BigInt;\n  static_assert(sizeof(BigInt)==8);')
    if f=='IsisAml.cpp':
        # After Clear() the excluded parameter may have no explicit value.
        # Treat that as not entered, just as for whole-parameter exclusions.
        check='if (exclude == param2->values[0].toUpper())'
        assert s.count(check)==2
        s=s.replace(check, 'if (!param2->values.empty() && exclude == param2->values[0].toUpper())')
        for clause in ("exclude.split('.', Qt::SkipEmptyParts)[1]", 'splitList[1]'):
            assert s.count(clause)==1
            s=s.replace(clause,clause.replace('[1]', '.value(1)'))
        s=s.replace("paramName.split('.', Qt::SkipEmptyParts)[0]",
                    "paramName.split('.', Qt::SkipEmptyParts).value(0)")
        s=s.replace('param2 = ReturnParam(splitList[0]);',
                    'param2 = ReturnParam(splitList.value(0));')
        # Preserve an adjacent application XML under a non-ASCII Windows
        # user directory. QString::toLatin1() destroyed the name before
        # Xerces opened it. Keep the original XML bytes and UTF-16 ID.
        s=s.replace('#include <sstream>', '#include <sstream>\n#include <QFile>\n#include <xercesc/framework/MemBufInputSource.hpp>')
        assert s.count('StartParser(xmlfile.toLatin1().data());')==1 and s.count('parser->parse(xmlfile);')==1
        s=s.replace('StartParser(xmlfile.toLatin1().data());','StartParser(xmlfile.toUtf8().constData());')
        s=s.replace('parser->parse(xmlfile);','''const QString name=QString::fromUtf8(xmlfile);
    QFile source(name);
    if (!source.open(QIODevice::ReadOnly))
      throw Isis::IException(Isis::IException::Io, source.errorString(), _FILEINFO_);
    const QByteArray data=source.readAll();
    if (source.error()!=QFile::NoError)
      throw Isis::IException(Isis::IException::Io, source.errorString(), _FILEINFO_);
    const auto systemId=name.toStdU16String();
    XERCES::MemBufInputSource input(reinterpret_cast<const XMLByte *>(data.constData()),
        static_cast<XMLSize_t>(data.size()),systemId.c_str(),false);
    parser->parse(input);''')
    if f=='IString.h':
        line='  QString toString(const BigInt &);'
        s=s.replace(line, line+'\n  inline QString toString(long n) { return QString::number(n); }\n  inline QString toString(unsigned long n) { return QString::number(n); }')
    if f=='IString.cpp':
        s=s.replace('outputStream << string.toLatin1()', 'outputStream << string.toUtf8()')
        s=s.replace('outputStream << string.toString().toLatin1()', 'outputStream << string.toString().toUtf8()')
    if f=='Spice.cpp':
        s=s.replace('QVariant result = m_target->naifBodyCode();','QVariant result = int(m_target->naifBodyCode());')
    if f=='SpicePosition.cpp':
        # For a very short linear Sun cache ALE differences two ~1 AU
        # positions to estimate the velocity. Once subtraction loses more
        # than half the mantissa, prefer the velocities carried in the SPK
        # table. Do not change positions, spacecraft states or extrapolation.
        anchor='      state = m_state->getState(p_et, ale::LINEAR);'
        assert s.count(anchor)==1
        s='#include <cmath>\n#include <limits>\n'+s.replace(anchor,anchor+'''
      if (p_targetCode == 10 && p_hasVelocity && p_cacheTime.size() == 2 &&
          p_cacheTime.front() < p_et && p_et < p_cacheTime.back()) {
        const double dt = p_cacheTime.back() - p_cacheTime.front();
        const double range = std::hypot(state.position.x, state.position.y, state.position.z);
        const double speed = std::hypot(state.velocity.x, state.velocity.y, state.velocity.z);
        if (dt * speed < std::sqrt(std::numeric_limits<double>::epsilon()) * range) {
          const auto v = m_state->getVelocities();
          const double t = (p_et - p_cacheTime.front()) / dt;
          const double vx = std::lerp(v[0].x, v[1].x, t);
          const double vy = std::lerp(v[0].y, v[1].y, t);
          const double vz = std::lerp(v[0].z, v[1].z, t);
          const double error = std::hypot(vx-state.velocity.x, vy-state.velocity.y, vz-state.velocity.z);
          if (std::hypot(vx, vy, vz) > 0 && error * dt <= 32 * std::numeric_limits<double>::epsilon() * range)
            state.velocity = ale::Vec3d(vx, vy, vz);
        }
      }''')
    if f=='CSVReader.cpp':
        # Native Qt text writers produce CRLF. The process uses binary CRT
        # streams for planetary data, so getline consumes only the LF. Drop
        # that one CR while preserving spaces in field data and headers.
        line='    while(getline(ifile, iline)) {'
        assert s.count(line)==1
        s=s.replace(line,line+"\n      if (!iline.empty() && iline.back() == '\\r') iline.pop_back();")
    if f=='FileName.cpp':
        s=s.replace('*m_originalFileNameString = originalStr;', '*m_originalFileNameString = QDir::fromNativeSeparators(originalStr);')
        s=s.replace('*m_expandedFileNameString = expandedStr;', '*m_expandedFileNameString = QDir::fromNativeSeparators(expandedStr);')
        # Match FileName::attributes(). A '+' in a directory (including
        # an expanded HOME) belongs to the path. Only the final component
        # may carry cube attributes, for example image.cub+1,3.
        pos='int attributesPos = result.indexOf("+");'
        assert s.count(pos)==2
        s=s.replace(pos,'''const auto attributesPos = result.indexOf('+', result.lastIndexOf('/') + 1);''')
        s=block(s,'            char *val;', '\n          }','            varValue = qEnvironmentVariable(varName.toUtf8().constData());')
    if f in ('Pvl.cpp','Blob.cpp','Cube.cpp'):
        s='#include <filesystem>\n'+s
        s=re.sub(r'\.open\((\w+)\.toLatin1\(\)\.data\(\), ', r'.open(std::filesystem::u8path(\1.toStdString()), ',s)
        s=s.replace('fstream stream(m_labelFileName->expanded().toLatin1().data(),','fstream stream(std::filesystem::u8path(m_labelFileName->expanded().toStdString()),')
        for mode in ('in','out','app'):s=s.replace(', std::ios::'+mode+');', ', std::ios::'+mode+' | std::ios::binary);')
        s=s.replace('ProgramLauncher::RunSystemCommand(command);','ProgramLauncher::RunIsisProgram("pds2isis", parameters);')
    if f in ('Application.cpp','Environment.cpp'):
        s=s.replace('setlocale(LC_ALL, "C");','setlocale(LC_ALL, ".UTF-8");\n    setlocale(LC_NUMERIC, "C");')
        s=s.replace('pluginPath.append("/3rdParty/lib/");','pluginPath.append("/3rdParty/plugins");')
    if any(name.endswith(x+'/main.cpp') for x in ('vik2isis','voy2isis','moc2isis')):
        s='#include <QProcess>\n'+s
        cmd='QProcess::execute(FileName("$ISISROOT/bin/vdcomp.exe").expanded(), {in.expanded(), temp.expanded()})'
        s=s.replace('system(command.toLatin1().data()) >> 8',cmd)
        s=s.replace('ProgramLauncher::RunSystemCommand(command);','if ('+cmd+' != 0) throw IException(IException::Io, "vdcomp failed", _FILEINFO_);')
        s=s.replace('system(command.toLatin1().data()) == 1','QProcess::execute(FileName("$ISISROOT/bin/mocuncompress.exe").expanded(), {in.expanded(), uncompressed.expanded()}) != 0')
    if f.endswith(('.cpp','.cc','.cxx')):
        # Qt's toLatin1 loses Windows usernames, paths and report names. Use
        # an actual wide filesystem::path with MinGW iostreams.
        qpath=r'\w+(?:\[\w+\])?(?:\.\w+\(\)|->\w+\(\))*'
        original=s
        s=re.sub(r'((?:(?:\.|->)open|(?:[io]?fstream)\s+\w+)\s*\(\s*)('+qpath+r')\.to(?:Latin1|Local8Bit)\(\)\.(?:constData|data)\(\)',
                 r'\1std::filesystem::u8path(\2.toStdString())',s)
        if f in ('CsvWriterStrategy.cpp','PdsTableCreatorStrategy.cpp'):
            assert s.count('os.open(qofFile.data(),')==2
            s=s.replace('QByteArray qofFile = ofFile.toLatin1();',
                        'const auto qofFile = std::filesystem::u8path(ofFile.toStdString());')
            s=s.replace('os.open(qofFile.data(),','os.open(qofFile,')
        if f=='ImageOverlapSet.cpp':
            assert s.count('Stream.open(fileArray.constData(),')==3
            s=s.replace('QByteArray fileArray = file.toLatin1();',
                        'const auto fileArray = std::filesystem::u8path(file.toStdString());')
            s=s.replace('Stream.open(fileArray.constData(),','Stream.open(fileArray,')
        # Use the wide CRT entry points for calls that take a QString path.
        # Keep binary modes as specified by the original readers.
        s=re.sub(r'\bfopen\(\s*('+qpath+r')\.toLatin1\(\)\.data\(\),\s*"([rwa][b+]*)"\)',
                 r'_wfopen(\1.toStdWString().c_str(), L"\2")',s)
        # Keep the same UTF-8 byte representation while loading, inspecting
        # and releasing kernels. Do not alter NAIF frame names or text data.
        s=re.sub(r'((?:SpiceQL::load|(?:kinfo|spkobj|ckobj|ckcov|spkcov|unload|dasopr|ckopn|spkopn)_c)\([^,\n;]*?)\.toLatin1\(\)\.data\(\)',
                 r'\1.toUtf8().data()',s)
        if s!=original and '#include <filesystem>' not in s:s='#include <filesystem>\n'+s
    return s

def final_paths(name,s):
    # Run after the specific handle-lifetime and rename fixes, which replace
    # several old CRT calls entirely.
    if not name.endswith('.cpp'):return s
    value=r'\w+(?:\[\w+\])?(?:\.\w+\(\)|->\w+\(\))*'
    return re.sub(r'(?<![\w.>:])remove\s*\(\s*(\(?'+value+r'\)?)\.(?:toLatin1\(\)(?:\.data\(\))?|toStdString\(\)\.c_str\(\))\s*\)',
                 r'_wremove(\1.toStdWString().c_str())',s)
