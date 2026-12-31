// Independent measurements after the upstream test has finished. Preserve
// binary64 output across a decimal round trip with max_digits10.
#include <QCoreApplication>
#include <QtSql/QSqlDatabase>
#include <QtSql/QSqlDriver>
#include "Preference.h"
#include "Cube.h"
#include "Camera.h"
#include "IException.h"
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <locale>
#include <string>

static int driver() {
  const QString key = QStringLiteral("ISIS-offline-driver-check");
  if (!QSqlDatabase::isDriverAvailable("QMYSQL")) return 10;
  {
    // Construct and destroy a driver. Do not open a connection.
    auto db = QSqlDatabase::addDatabase("QMYSQL",key);
    if (!db.isValid() || !db.driver() || db.driverName() != "QMYSQL" ||
        db.isOpen() || db.driver()->isOpen()) return 11;
  }
  QSqlDatabase::removeDatabase(key);
  if (QSqlDatabase::contains(key)) return 12;
  std::cout << "QMYSQL VALID CLOSED REMOVED\n";
  return 0;
}

int main(int argc, char **argv) {
  QCoreApplication app(argc,argv);
  if (argc!=2) return 2;
  if (std::string(argv[1])=="driver") return driver();
  if (std::string(argv[1])!="camera") return 2;
  try {
    Isis::Preference::Preferences(false);
    Isis::Cube input;
    input.open("frame.cub");
    auto *camera=input.camera();
    std::ifstream points("measure.txt");
    points.imbue(std::locale::classic());
    std::ofstream out("measure.out",std::ios::trunc);
    out.imbue(std::locale::classic());
    out << std::setprecision(std::numeric_limits<double>::max_digits10);
    double sample,line;
    int count=0;
    while (points>>sample>>line) {
      if (!camera->SetImage(sample,line)) return 3;
      const double lat=camera->UniversalLatitude();
      const double lon=camera->UniversalLongitude();
      if (!std::isfinite(lat) || !std::isfinite(lon) ||
          !camera->SetUniversalGround(lat,lon)) return 4;
      out << sample << ' ' << line << ' ' << lat << ' ' << lon << ' '
          << camera->Sample() << ' ' << camera->Line() << '\n';
      ++count;
    }
    out.close();
    return count && points.eof() && out ? 0 : 5;
  }
  catch (Isis::IException &e) {
    e.print();
    return 6;
  }
}
