// Offline checks outside the upstream tests. Each task runs in a fresh process.
#include "Camera.h"
#include "Cube.h"
#include "DbProfile.h"
#include "DatabaseFactory.h"
#include "DemShape.h"
#include "Distance.h"
#include "IException.h"
#include "Latitude.h"
#include "Longitude.h"
#include "Preference.h"
#include "SurfacePoint.h"
#include "Target.h"
#include <QCoreApplication>
#include <QtSql/QSqlDatabase>
#include <QtSql/QSqlDriver>
#include <QtSql/QSqlQuery>
#include <QVariant>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <limits>
#include <locale>
#include <string>
#include <vector>

using namespace Isis;
using Vector = std::vector<double>;

static int database(std::ostream &out) {
  auto *factory = DatabaseFactory::getInstance();
  if (factory->isDriverAvailable("doesntexist") ||
      !factory->isDriverAvailable("sqlite")) return 20;
  bool mysql = factory->isDriverAvailable("mysql");
  if (mysql != QSqlDatabase::isDriverAvailable("QMYSQL")) return 21;
  const QString name = QStringLiteral("isis-local-test");
  if (mysql) {
    {
      auto db = factory->create("mysql", name);
      if (db.driverName() != "QMYSQL" || !db.isValid() || !db.driver() ||
          db.isOpen() || db.driver()->isOpen()) return 22;
    }
    factory->destroy(name);
    if (QSqlDatabase::contains(name)) return 23;
  }
  // Only open an in-memory SQLite database. Never attempt network access.
  {
    auto db = factory->create("sqlite", name);
    if (db.driverName() != "QSQLITE" || !db.isValid()) return 24;
    db.setDatabaseName(":memory:");
    if (!db.open()) return 25;
    {
      QSqlQuery q(db);
      if (!q.exec("CREATE TABLE samples(id INTEGER PRIMARY KEY, value TEXT)") ||
          !db.transaction() || !q.prepare("INSERT INTO samples VALUES (?,?)")) return 26;
      q.bindValue(0, 17);
      q.bindValue(1, QStringLiteral("ISIS-\u5f71\u50cf"));
      if (!q.exec() || !db.commit() || !db.transaction() ||
          !q.exec("DELETE FROM samples") || !db.rollback()) return 27;
      if (!q.exec("SELECT id,value FROM samples") || !q.next() ||
          q.value(0).toInt()!=17 || q.value(1).toString()!=QStringLiteral("ISIS-\u5f71\u50cf") ||
          q.next()) return 28;
    }
    db.close();
  }
  factory->destroy(name);
  if (QSqlDatabase::contains(name)) return 29;
  out << "mysql " << mysql << " sqlite insert commit rollback read remove\n";
  return 0;
}

static int directions(Camera *cam, std::ostream &out) {
  std::ifstream input("measure.txt");
  input.imbue(std::locale::classic());
  double sample, line;
  int count=0;
  while (input >> sample >> line) {
    if (!cam->SetImage(sample,line)) return 30;
    double origin[3], point[3];
    cam->instrumentBodyFixedPosition(origin);
    cam->Coordinate(point);
    Vector dir = cam->lookDirectionBodyFixed();
    auto axes = cam->target()->radii();
    if (axes.size()!=3 || dir.size()!=3) return 31;
    out << cam->target()->shape()->name().toStdString() << ' ' << sample << ' ' << line;
    for (auto r : axes) out << ' ' << r.kilometers();
    for (double x : origin) out << ' ' << x;
    for (double x : dir) out << ' ' << x;
    for (double x : point) out << ' ' << x;
    out << ' ' << cam->UniversalLatitude() << ' ' << cam->UniversalLongitude() << '\n';
    ++count;
  }
  return count && input.eof() ? 0 : 32;
}

// Read actual MESSENGER sight lines, including misses at the limb.
// The expected hit flags, distances and DEM sampling are kept outside ISIS.
static int limb(Camera *cam, std::ostream &out) {
  if (cam->Samples()!=1024 || cam->Lines()!=1024 ||
      cam->target()->shape()->name()!="EquatorialCylindricalShape") return 33;
  std::ifstream input("measure.txt");
  input.imbue(std::locale::classic());
  double sample,line;
  int count=0;
  while (input >> sample >> line) {
    bool found=cam->SetImage(sample,line);
    double origin[3];
    cam->instrumentPosition(origin);
    Vector direction=cam->lookDirectionBodyFixed();
    if (direction.size()!=3 || found!=cam->HasSurfaceIntersection()) return 34;
    out << sample << ' ' << line << ' ' << found;
    for (double x : origin) out << ' ' << x;
    for (double x : direction) out << ' ' << x;
    if (found) {
      double xyz[3];
      cam->Coordinate(xyz);
      for (double x : xyz) out << ' ' << x;
    }
    out << '\n';
    ++count;
  }
  return count && input.eof() ? 0 : 35;
}

static int terrain(Cube &c, Camera *cam, std::ostream &out) {
  if (!cam->SetImage(50,50)) return 40;
  DemShape dem(cam->target(), *c.label());
  const double r = dem.localRadius(Latitude(0.0,Angle::Degrees),
                                   Longitude(0.0,Angle::Degrees)).kilometers();
  out << cam->target()->shape()->name().toStdString() << ' ' << r << '\n';
  for (int method=0; method<2; ++method) {
    ShapeModel *shape = method ? cam->target()->shape() : &dem;
    for (double h : {0.001,0.1,0.2,1.0,200.0}) {
      for (double direction : {-1.0,1.0,-2.0,2.0,0.0}) {
        bool found = shape->intersectSurface({r+h,0.0,0.0},
            {direction,direction==0.0?1.0:0.0,0.0});
        out << method << ' ' << h << ' ' << direction << ' ' << found
            << ' ' << shape->hasIntersection();
        if (found && shape->hasIntersection()) {
          auto *p = shape->surfaceIntersection();
          double xyz[3];
          p->ToNaifArray(xyz);
          const double radius = shape->localRadius(p->GetLatitude(),p->GetLongitude()).kilometers();
          out << ' ' << xyz[0] << ' ' << xyz[1] << ' ' << xyz[2] << ' ' << radius;
        }
        out << '\n';
      }
    }
    const double nan = std::numeric_limits<double>::quiet_NaN();
    const double inf = std::numeric_limits<double>::infinity();
    for (const Vector &bad : std::vector<Vector>{{0,0,0},{1,0},{1,0,0,0},{nan,0,0},{0,inf,0}}) {
      // Prime the state with a valid hit before testing each rejection.
      for (int i=0;i<2;i++) {
        Vector o{r+1,0,0}, d{-1,0,0};
        if (!shape->intersectSurface(o,d) || !shape->hasIntersection()) return 41;
        bool hit = i ? shape->intersectSurface(bad,d) : shape->intersectSurface(o,bad);
        if (hit || shape->hasIntersection()) return 42;
      }
    }
    out << "invalid " << method << " 10\n";
  }
  auto *shape = cam->target()->shape();
  for (double h : {0.0001,0.001,0.01,0.1,0.2,1.0}) {
    for (double slope : {-0.04,-0.02,-0.01,-0.0074,-0.003,-0.0019,-0.001,-0.0001,0.0,0.0001,
                         0.001,0.002,0.003,0.004,0.005,0.01,0.02,0.04}) {
      const bool found = shape->intersectSurface({r+h,0.0,0.0},{slope,1.0,0.0});
      if (shape->hasIntersection()!=found) return 43;
      out << "horizon " << h << ' ' << slope << ' ' << found;
      if (found) {
        double xyz[3];
        shape->surfaceIntersection()->ToNaifArray(xyz);
        for (double x : xyz) out << ' ' << x;
      }
      out << '\n';
    }
  }
  return 0;
}

static int measure(const std::string &task, std::ostream &out) {
  if (task=="database") return database(out);
  Cube c;
  c.open("frame.cub");
  auto *cam = c.camera();
  if (task=="directions") return directions(cam,out);
  if (task=="limb") return limb(cam,out);
  if (task=="terrain") return terrain(c,cam,out);
  if (task!="radii" || cam->Samples()!=100 || cam->Lines()!=100) return 50;
  for (int line=1;line<=100;line++) {
    for (int sample=1;sample<=100;sample++) {
      if (!cam->SetImage(sample,line) || !cam->HasSurfaceIntersection()) return 51;
      out << sample << ' ' << line << ' ' << cam->LocalRadius().meters() << '\n';
    }
  }
  return 0;
}

int main(int argc, char **argv) {
  QCoreApplication app(argc,argv);
  if (argc!=2) return 1;
  try {
    Preference::Preferences(false);
    std::ofstream out("check.out",std::ios::trunc);
    out.imbue(std::locale::classic());
    out << std::setprecision(std::numeric_limits<double>::max_digits10);
    const int status = measure(argv[1],out);
    out.close();
    return out ? status : 2;
  }
  catch (IException &error) {
    error.print();
    return 3;
  }
}
