from layout import *
import re

def adapt(name,f,s,block):
    if f=='Application.cpp':
        s='#include <QSysInfo>\n#include <QStorageInfo>\n'+s
        s=block(s,'  PvlGroup Application::GetUnameInfo() {','\n  }','''  PvlGroup Application::GetUnameInfo() {
    PvlGroup os("UNAME");
    os.addKeyword(PvlKeyword("MachineHardware", QSysInfo::currentCpuArchitecture()));
    os.addKeyword(PvlKeyword("Processor", QSysInfo::buildCpuArchitecture()));
    os.addKeyword(PvlKeyword("HardwarePlatform", QSysInfo::buildAbi()));
    os.addKeyword(PvlKeyword("OperatingSystem", QSysInfo::prettyProductName()));
    os.addKeyword(PvlKeyword("KernelName", QSysInfo::kernelType()));
    os.addKeyword(PvlKeyword("KernelVersion", QSysInfo::kernelVersion()));
    os.addKeyword(PvlKeyword("KernelRelease", QSysInfo::productVersion()));
    os.addKeyword(PvlKeyword("FullUnameString", QSysInfo::prettyProductName()+" "+QSysInfo::currentCpuArchitecture()));
    return os;''')
        s=block(s,'  QString Application::GetSystemDiskSpace() {','\n  }','''  QString Application::GetSystemDiskSpace() {
    QString result;
    for(const auto &vol : QStorageInfo::mountedVolumes())
      if(vol.isValid() && vol.isReady())
        result += QString("%1  free %2  total %3\\n").arg(vol.rootPath()).arg(vol.bytesAvailable()).arg(vol.bytesTotal());
    return result;''')
        s=block(s,'  QString Application::GetLibraryDependencies(QString file) {','\n  }','''  QString Application::GetLibraryDependencies(QString file) {
    Q_UNUSED(file);
    extern QString loadedWindowsModules();
    return loadedWindowsModules();''')
    if f=='Plugin.cpp':
        s=block(s,'    bool loadedOk = lib.load();','    if (plugin == 0) {','''    QFunctionPointer plugin = lib.resolve(pluginName.toLatin1().data());
    // In a monolithic Windows build the standard factory routines live in
    // isis.dll. Separately installed ISIS plugins still have precedence.
    if (!plugin) {
      FileName core("$ISISROOT/bin/isis.dll");
      plugin = QLibrary::resolve(core.expanded(),pluginName.toLatin1().data());
    }
''')
    if f=='ProgramLauncher.cpp':
        s=s.replace('    server.listen(serverName);','''    server.setSocketOptions(QLocalServer::UserAccessOption);
    if (!server.listen(serverName))
      throw IException(IException::Io, server.errorString(), _FILEINFO_);''')
        s=s.replace('    childProcess.waitForStarted();','''    if (!childProcess.waitForStarted())
      throw IException(IException::Io, app + ": " + childProcess.errorString(), _FILEINFO_);''')
        s=s.replace('server.waitForNewConnection(30000)', 'server.waitForNewConnection(100)')
        s=s.replace('childProcess.waitForFinished(100);','if (!connected) childProcess.waitForFinished(10);')
    if f=='Project.cpp':
        s=block(s,'        if ( !QFile::exists("/proc/" + pidString) ) {','\n      }\n    }','''        extern bool isProcessRunning(int);
        if (!isProcessRunning(otherPid)) {
          // Retain possible recovery data. Do not delete other projects by PID.
          crashedPreviously = true;
        }''')
    if f=='HelpTool.cpp':
        s='#include <QDesktopServices>\n#include <QUrl>\n'+s
        s=block(s,'  void HelpTool::aboutProgram() {','\n  }','''  void HelpTool::aboutProgram() {
    const auto app = QApplication::applicationName();
    QDesktopServices::openUrl(QUrl("https://isis.astrogeology.usgs.gov/Application/presentation/Tabbed/" + app + "/" + app + ".html"));''')
    if f=='UserInterface.h':
        # Batch processing re-reads parameters after the constructor has
        # returned. Keep the actual argument strings, not borrowed argv data.
        assert s.count('std::vector<char *> p_cmdline;')==1
        s=s.replace('std::vector<char *> p_cmdline;', 'std::vector<QString> p_cmdline;')
    if f=='UserInterface.cpp':
        s='#include <QDesktopServices>\n#include <QUrl>\n'+s
        # Qt and Python callers already have Unicode. The old adapter lost
        # non-Latin names and leaked a malloc'd C array for every invocation.
        # Decode the CLI at its boundary and share the QString parser.
        start=s.index('  void UserInterface::loadCommandLine(QVector<QString> &args, bool ignoreAppName) {')
        stop=s.index('    // Check for special tokens',start)
        old=s[start:stop]
        assert 'strcpy(c_args[i], args[i].toLatin1().data());' in old
        assert old.count('p_cmdline.push_back(argv[i]);')==1
        s=s[:start]+'''  void UserInterface::loadCommandLine(int argc, char *argv[]) {
    QVector<QString> arguments;
    arguments.reserve(argc);
    for (int i=0; i<argc; ++i) arguments.append(QString::fromUtf8(argv[i]));
    loadCommandLine(arguments, false);
  }

  void UserInterface::loadCommandLine(QVector<QString> &args, bool ignoreAppName) {
    if (ignoreAppName) args.prepend("someapp");
    if (args.isEmpty())
      throw IException(IException::Programmer, "A program name is required", _FILEINFO_);
    const int argc = args.size();
    p_progName = args[0];
    if (p_progName.endsWith(".exe",Qt::CaseInsensitive)) p_progName.chop(4);
    Isis::FileName file(p_progName);
    if (argc == 1 && file.name() != "unitTest") p_interactive = true;
    p_cmdline.assign(args.cbegin(),args.cend());

'''+s[stop:]
        s=s.replace('ProgramLauncher::RunSystemCommand(command);','''auto app = FileName(p_progName).name();
        QString rel = "/Application/presentation/Tabbed/" + app + "/" + app + ".html";
        FileName doc("$ISISROOT/docs" + rel);
        QDesktopServices::openUrl(doc.fileExists()?QUrl::fromLocalFile(doc.expanded()):
              QUrl("https://isis.astrogeology.usgs.gov" + rel));''')
    if f=='GuiCubeParameter.cpp':
        s='#include <QProcess>\n#include "FileName.h"\n'+s
        s=s.replace('ProgramLauncher::RunSystemCommand(command);','QProcess::startDetached(FileName("$ISISROOT/bin/qview.exe").expanded(), {cubeName});')
    if f in ('ControlPointEdit.cpp','ControlMeasureEditWidget.cpp'):
        s='#include <QProcess>\n#include "FileName.h"\n'+s
        s=s.replace('ProgramLauncher::RunSystemCommand(command);','''QProcess::startDetached(FileName("$ISISROOT/bin/qview.exe").expanded(),
                           {baseFile+"Search.cub",baseFile+"Pattern.cub",baseFile+"Fit.cub"});''')
    if name.endswith('/isisui/main.cpp'):
        s=s.replace('int i_argc(argc - 1);','if (argc < 2) { cout << "Usage: isisui program [parameters]" << endl; return 1; }\n  int i_argc(argc - 1);')
    if name.endswith('/vdcomp/main.cpp'):
        s=s.replace('    strcpy(inname, argv[1]);','    if (strlen(argv[1]) >= sizeof(inname) || (argc>=3 && strlen(argv[2]) >= sizeof(outname))) return 3;\n    strcpy(inname, argv[1]);')
    if name.endswith('/mocuncompress/main.cpp'):
        s=s.replace('static char infname[256], outfname[256];','static char infname[32768], outfname[32768];')
        s=s.replace('    strcpy(infname, argv[1]);','    if (strlen(argv[1]) >= sizeof(infname) || strlen(argv[2]) >= sizeof(outfname)) return 1;\n    strcpy(infname, argv[1]);')
    if f=='isisdataeval.cpp':s=s.replace('"/dev/null"','"NUL"')
    return s
