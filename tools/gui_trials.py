"""Provide fixture choices in the real dialogs' slots only during a UI data test.
The ordinary command lines, including file selection, are untouched in normal use.
"""
def apply(name,s):
    def change(old,new):
        nonlocal s
        if s.count(old)!=1: raise ValueError((name,old,s.count(old)))
        s=s.replace(old,new)
    def after(anchor,extra):
        change(anchor,anchor+extra)
    def picker(var,filename):
        anchor=var+' = QFileDialog::getOpenFileName'
        value='QDir::current().absoluteFilePath("'+filename+'")' if filename else 'QString()'
        change(anchor,var+' = isFixture() ? '+value+' : QFileDialog::getOpenFileName')
    if name.endswith(('/qnet/main.cpp','/qtie/main.cpp')):
        app=name.split('/')[-2]
        change('int status = app->exec();','''if (isFixture()) QTimer::singleShot(10, ftool, [ftool]() { ftool->open(); });
    int status = app->exec();''')
    elif name.endswith('/QnetTools/QnetFileTool.cpp'):
        app='qnet'
        picker('QString list','cubes.lis')
        picker('QString cNetFileName','in.net')
        after('emit newControlNetwork(controlNet());','''
    if (isFixture()) QCoreApplication::instance()->setProperty("isisScene",
         QString("qnet %1 %2 %3").arg(controlNet()->GetNumPoints())
          .arg(controlNet()->GetNumMeasures()).arg(serialNumberList()->size()));''')
    elif name.endswith('/qtie/QtieFileTool.cpp'):
        app='qtie'
        picker('baseFile','cube1map.cub')
        picker('matchFile','cube1.cub')
        picker('QString cnetFile','')
        for which in ('base','match'):
            after('while (!'+which+'Cube->isOpen()) {','\n      if (isFixture() && !'+which+'File.isEmpty()) return;')
        after('emit cubesOpened(baseCube, matchCube, cnet);','''
    if (isFixture() && baseCube->isOpen() && matchCube->isOpen()) {
      QCoreApplication::instance()->setProperty("isisScene",
          QString("qtie %1 %2x%3 %4x%5 %6").arg(cubeViewportList()->size())
          .arg(baseCube->sampleCount()).arg(baseCube->lineCount())
          .arg(matchCube->sampleCount()).arg(matchCube->lineCount()).arg(cnet->GetNumPoints()));
    }''')
    elif name.endswith('/cneteditor/CnetEditorWindow.cpp'):
        app='cneteditor'
        after('saveAsPvl = !Pvl(*curFile).hasObject("ProtoBuffer");','''
    if (isFixture()) {
      auto *app = QCoreApplication::instance();
      app->setProperty("isisNet",QString("cneteditor %1 %2")
           .arg(cnet->GetNumPoints()).arg(cnet->GetNumMeasures()));
      if (app->property("isisList").toBool()) app->setProperty("isisScene",app->property("isisNet"));
    }''')
        after('void CnetEditorWindow::cubeListLoaded() {','''
    if (isFixture()) {
      auto *app = QCoreApplication::instance();
      app->setProperty("isisList",true);
      if (app->property("isisNet").isValid()) app->setProperty("isisScene",app->property("isisNet"));
    }''')
    elif name.endswith('/MosaicMainWindow/MosaicController.cpp'):
        app='qmos'
        after('openImage->closeCube();\n    }','''
    if (isFixture() && m_images.size() >= 2) {
      QCoreApplication::instance()->setProperty("isisScene",QString("qmos %1").arg(m_images.size()));
    }''')
    elif name.endswith('/ipce/IpceMainWindow.cpp'):
        app='ipce'
        from layout import a
        s='#include "FileName.h"\n'+(a/'src/IpceFixture.inc').read_text()+s
        after('workorder->execute();','''
      if (isFixture() && m_directory->project()->isOpen() &&
          m_directory->project()->name() == "workspace" &&
          QDir(m_directory->project()->projectRoot()) == QDir(QDir::current().absoluteFilePath("workspace")))
        QCoreApplication::instance()->setProperty("isisScene",checkedProject(m_directory->project(),"reopened"));''')
        after('QStringList args = QCoreApplication::arguments();','''
    if (isFixture() && args.size() == 1) {
      QTimer::singleShot(30, this, [this]() {
        const QString path = QDir::current().absoluteFilePath("workspace");
        if (QFileInfo::exists(path)) return;
        if (contentTrial() && !addProjectFixture(m_directory->project())) {
          QCoreApplication::instance()->setProperty("isisScene",QString("ipce import failed"));
          return;
        }
        m_directory->project()->save(FileName(path));
        if (m_directory->project()->isOpen())
          QCoreApplication::instance()->setProperty("isisScene",checkedProject(m_directory->project(),"saved"));
      });
    }''')
    else:return s
    return '''#include <QCoreApplication>
#include <QTimer>
#include <QVariant>
#include <QFileInfo>
#include <QDir>
namespace {
bool isFixture() {
  return qgetenv("ISIS_WIN_GUI_TEST") == "1" && qgetenv("ISIS_WIN_GUI_CASE") == "'''+app+'''";
}
}
'''+s
