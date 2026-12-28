// Activated only by the portable test runner. Inspect actual top level windows,
// report modal errors separately, and leave the original event loop cleanly.
#include <QCoreApplication>
#include <QApplication>
#include <QGuiApplication>
#include <QWidget>
#include <QTimer>
#include <QThread>
#include <QJsonArray>
#include <QJsonObject>
#include <QJsonDocument>
#include <QMessageBox>
#include <QAbstractButton>
#include <cstdio>
namespace {
void inspectWindow() {
    if (!qobject_cast<QApplication *>(QCoreApplication::instance())) return;
    if (!QThread::currentThread()->loopLevel()) {
      QTimer::singleShot(400, QCoreApplication::instance(), inspectWindow);
      return;
    }
    QJsonArray views;
    bool dialogError = false;
    for (auto widget: QApplication::topLevelWidgets()) {
      if (!widget->isVisible()) continue;
      QJsonObject info{{"type",widget->metaObject()->className()},
                       {"title",widget->windowTitle()},{"width",widget->width()},
                       {"height",widget->height()},{"modal",widget->isModal()}};
      if (auto box=qobject_cast<QMessageBox *>(widget)) { info["message"]=box->text(); dialogError=true; }
      views.append(info);
    }
    if (!qgetenv("ISIS_WIN_GUI_CASE").isEmpty()) {
      auto *application=QCoreApplication::instance();
      const auto scene=application->property("isisScene").toString();
      static int attempts=0;
      if (scene.isEmpty() && !dialogError && ++attempts < 300) {
        QTimer::singleShot(200,application,inspectWindow);
        return;
      }
      std::fprintf(stdout,"\nISIS_SCENE=%s\n",scene.toUtf8().constData());
    }
    auto result=QJsonDocument(views).toJson(QJsonDocument::Compact);
    std::fprintf(stdout, "\nISIS_VISIBLE_WINDOWS=%s\n",result.constData());
    std::fflush(stdout);
    QCoreApplication::exit(views.isEmpty()?3:0);
}
void observe() {
  QTimer::singleShot(850, QCoreApplication::instance(), inspectWindow);
}
}
void installWindowProbe() { qAddPreRoutine(observe); }
