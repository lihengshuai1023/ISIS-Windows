#include "Project.h"
#include "Control.h"
#include "ControlList.h"
#include "ControlNet.h"
#include "Image.h"
#include "ImageList.h"
#include "ImageDisplayProperties.h"
#include "ControlDisplayProperties.h"
#include "Shape.h"
#include "ShapeList.h"
#include "ShapeDisplayProperties.h"
#include "Template.h"
#include "TemplateList.h"
#include <QColor>
#include "Cube.h"
#include "CubeAttribute.h"
#include <QFile>
#include <QScopedPointer>
#include <cstdio>

namespace Isis {
  namespace {
    bool contentTrial() {
      return qgetenv("ISIS_WIN_IPCE_CONTENT") == "1";
    }
    // Called only with both GUI test switches enabled by the isolated suite.
    bool addProjectFixture(Project *project) {
      auto folder = project->addImageFolder("import");
      ImageList list(folder.dirName(),folder.dirName());
      for (int n=1; n<=3; n++) {
        const auto stem=QString("cube%1").arg(n);
        const auto name=stem+".cub";
        const auto dn=folder.absoluteFilePath(name);
        const auto external=folder.absoluteFilePath(stem+".ecub");
        if (!QFile::copy(QDir::current().absoluteFilePath(name),dn)) return false;
        Cube original(dn);
        QScopedPointer<Cube> label(original.copy(FileName(external),CubeAttributeOutput("+External")));
        label->relocateDnData(name);
        label->close();
        original.close();
        auto *image=new Image(external);
        auto *display=image->displayProperties();
        display->setColor(QColor(31,71,n,137));
        display->setShowFill(false);
        display->setShowOutline(n!=2);
        display->setShowDNs(n==3);
        display->setShowLabel(n==2);
        list.append(image);
      }
      project->addImages(list);
      auto nets=project->addCnetFolder("import");
      auto file=nets.absoluteFilePath("in.net");
      if (!QFile::copy(QDir::current().absoluteFilePath("in.net"),file)) return false;
      auto *control=new Control(project,file);
      control->displayProperties()->setColor(QColor(210,42,86,87));
      control->displayProperties()->setShowLabel(true);
      project->addControl(control);
      auto shapes=project->addShapeFolder("import");
      auto external=shapes.absoluteFilePath("cube1map.ecub");
      auto dn=shapes.absoluteFilePath("cube1map.cub");
      if (!QFile::copy(QDir::current().absoluteFilePath("cube1map.cub"),dn)) return false;
      Cube original(dn);
      QScopedPointer<Cube> label(original.copy(FileName(external),CubeAttributeOutput("+External")));
      label->relocateDnData("cube1map.cub");
      label->close();
      original.close();
      ShapeList models(shapes.dirName(),shapes.dirName());
      auto *shape=new Shape(external);
      shape->displayProperties()->setColor(QColor(23,145,61,159));
      shape->displayProperties()->setShowLabel(true);
      models.append(shape);
      project->addShapes(models);
      auto addTemplate = [&](QString kind,QString filename) {
        auto dir=project->addTemplateFolder(kind+"/import");
        auto dest=dir.absoluteFilePath(filename);
        if (!QFile::copy(QDir::current().absoluteFilePath(filename),dest)) return false;
        auto *templates=new TemplateList(dir.dirName(),kind,kind+"/"+dir.dirName());
        templates->append(new Template(dest,kind,dir.dirName()));
        project->addTemplates(templates);
        return true;
      };
      return addTemplate("maps","equirectangular.map") && addTemplate("registrations","default.def");
    }
    QString checkedProject(Project *project, QString action) {
      if (!contentTrial()) return "ipce " + action;
      auto groups=project->images();
      auto controlLists=project->controls();
      if (groups.size()!=1 || groups[0]->size()!=3 || controlLists.size()!=1 ||
          controlLists[0]->size()!=1) return "ipce list count error";
      QStringList ids;
      int n=0;
      for (auto *image: *groups[0]) {
        ++n;
        auto *display=image->displayProperties();
        if (display->getValue(ImageDisplayProperties::Color).value<QColor>()!=QColor(31,71,n,137) ||
            display->getValue(ImageDisplayProperties::ShowFill).toBool() ||
            display->getValue(ImageDisplayProperties::ShowOutline).toBool()!=(n!=2) ||
            display->getValue(ImageDisplayProperties::ShowDNs).toBool()!=(n==3) ||
            display->getValue(ImageDisplayProperties::ShowLabel).toBool()!=(n==2))
          return "ipce image display error";
        if (image->cube()->sampleCount()!=480 || image->cube()->lineCount()!=480)
          return "ipce image size error";
        image->closeCube();
        ids.append(image->id());
      }
      auto *control=controlLists[0]->at(0);
      ids.append(control->id());
      auto *net=control->controlNet();
      if (control->displayProperties()->getValue(ControlDisplayProperties::Color).value<QColor>()!=QColor(210,42,86,87) ||
          !control->displayProperties()->getValue(ControlDisplayProperties::ShowLabel).toBool())
        return "ipce control display error";
      auto models=project->shapes();
      if (models.size()!=1 || models[0]->size()!=1) return "ipce shape count error";
      auto *shape=models[0]->at(0);
      if (shape->displayProperties()->getValue(ShapeDisplayProperties::Color).value<QColor>()!=QColor(23,145,61,159) ||
          !shape->displayProperties()->getValue(ShapeDisplayProperties::ShowLabel).toBool())
        return "ipce shape display error";
      if (shape->cube()->sampleCount()!=547 || shape->cube()->lineCount()!=484 ||
          shape->shapeType()!=Shape::Basemap) return "ipce basemap error";
      shape->closeCube();
      ids.append(shape->id());
      if (project->mapTemplates().size()!=1 || project->regTemplates().size()!=1)
        return "ipce template count error";
      for (auto *items: project->templates()) {
        if (items->size()!=1 || !QFileInfo(items->at(0)->fileName()).isFile() ||
            items->at(0)->templateType()!=items->type()) return "ipce template error";
      }
      std::fprintf(stdout,"ISIS_PROJECT_IDS=%s\n",ids.join(",").toUtf8().constData());
      std::fflush(stdout);
      return QString("ipce %1 %2 %3 %4 basemap templates display").arg(action).arg(groups[0]->size())
           .arg(net->GetNumPoints()).arg(net->GetNumMeasures());
    }
  }
}
