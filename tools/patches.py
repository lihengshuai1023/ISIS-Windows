from layout import *
import re

def replace_block(text, start, stop, replacement):
    left=text.index(start)
    right=text.index(stop,left+len(start))
    return text[:left]+replacement+text[right:]

def patch(name,text):
    basename=name.split('/')[-1]
    if basename in ('Application.h','Application.cpp','ProgramLauncher.cpp','Progress.cpp'):
        text=re.sub(r'#include <sys/(socket|un|wait)\.h>','',text)
    text=text.replace('#include <sys/resource.h>', '#include "win_resource.h"')
    if basename=='Isis.h':
        text=re.sub(r'#ifdef __GTHREADS.*?#endif','',text,flags=re.S)
    if basename=='Application.cpp':
        # The executable path comes from GetModuleFileNameW. Upstream first
        # checks for an XML file next to the application, then bin/xml. Use
        # the real executable name without its final Windows suffix.
        text=text.replace('FileName f(QString(argv[0]) + ".xml");','''const QFileInfo executable(QString::fromUtf8(argv[0]));
      FileName f(executable.path() + "/" + executable.completeBaseName() + ".xml");''')
        text=text.replace('"en_US.UTF-8"', '"C"')
        text=text.replace('p_appName = argv[0];','p_appName = QString::fromUtf8(argv[0]);\n    if (p_appName.endsWith(".exe", Qt::CaseInsensitive)) p_appName.chop(4);')
    if basename=='ProgramLauncher.cpp':
        text=text.replace('FileName isisExecutableFileName("$ISISROOT/bin/" + program.name());','FileName isisExecutableFileName("$ISISROOT/bin/" + program.baseName() + ".exe");')
        text=replace_block(text,'    QString command = program.expanded()', '    if(!isIsisProgram)',
                           '    QString app = program.expanded();\n    QStringList paramList = QProcess::splitCommand(parameters);\n    paramList.append("-pid=" + toString(getpid()));\n\n')
    if basename=='Plugin.cpp':
        text=text.replace('QString path = "./";','QString path = "$ISISROOT/lib/";')
    if basename=='restincurl.h':
        text=text.replace('#include <sys/select.h>','#include <winsock2.h>')
    import gui
    text=gui.adapt(name,basename,text,replace_block)
    from paths import adapt,final_paths
    text=adapt(name,basename,text,replace_block)
    from windows import edit
    return final_paths(name,edit(basename,name,text,replace_block))
