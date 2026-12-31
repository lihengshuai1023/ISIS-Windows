#pragma once

#include <cmath>
#include <locale>
#include <sstream>

#include "Cube.h"
#include "Portal.h"
#include "Pvl.h"
#include "PvlGroup.h"
#include "SpecialPixel.h"

namespace IsisWin {
// Only needed to determine the sign of a nearly zero clearance before
// a first intersection has been bracketed. Use the same four DEM values
// and bilinear surface as localRadius. Preserve more than double precision
// in the map transform and interpolation for these cylindrical projections.
class CrestGrid {
  Isis::Cube *cube;
  long double x0{}, y0{}, pixel{}, radius{}, meridian{};
  bool available = false;
  static long double number(const Isis::PvlGroup &group, const QString &key) {
    if (group.hasKeyword(key) && group[key].size() == 1) {
      std::istringstream input(group[key][0].toStdString());
      input.imbue(std::locale::classic());
      long double value;
      if (input >> value && input.eof() && std::isfinite(value)) return value;
    }
    return std::nanl("");
  }
public:
  explicit CrestGrid(Isis::Cube *dem) : cube(dem) {
    const auto &map = cube->label()->findGroup("Mapping", Isis::Pvl::Traverse);
    auto is = [&](const QString &key, const QString &text) {
      return map.hasKeyword(key) && map[key].size()==1 &&
             map[key][0].compare(text, Qt::CaseInsensitive)==0;
    };
    const bool simple = is("ProjectionName","SimpleCylindrical");
    if ((!simple && !is("ProjectionName","Equirectangular")) ||
        !is("LongitudeDirection","PositiveEast") || !is("LatitudeType","Planetocentric") ||
        number(map,"LongitudeDomain") != 360 || (map.hasKeyword("Rotation") && number(map,"Rotation") != 0))
      return;
    radius = number(map,"EquatorialRadius");
    if (!(radius > 0)) return;
    if (!simple && (number(map,"CenterLatitude") != 0 || number(map,"PolarRadius") != radius))
      return;
    pixel = number(map,"PixelResolution");
    x0 = number(map,"UpperLeftCornerX");
    y0 = number(map,"UpperLeftCornerY");
    meridian = number(map,"CenterLongitude") * std::acos(-1.L)/180.L;
    available = pixel>0 && std::isfinite(x0) && std::isfinite(y0) && std::isfinite(meridian);
  }
  long double height(const long double *v, double fallback) const {
    if (!available) return fallback;
    const long double rho = std::sqrt(v[0]*v[0]+v[1]*v[1]);
    if (!(rho>0)) return fallback;
    const long double lat = std::atan2(v[2],rho);
    long double lon = std::atan2(v[1],v[0]);
    if (lon<0) lon+=2*std::acos(-1.L);
    const long double sx = (radius*(lon-meridian)-x0)/pixel+.5L;
    const long double sy = (y0-radius*lat)/pixel+.5L;
    if (!(sx>=1 && sx<cube->sampleCount() && sy>=1 && sy<cube->lineCount())) return fallback;
    const int ix = static_cast<int>(sx), iy = static_cast<int>(sy);
    Isis::Portal block(2,2,cube->pixelType(),0.,0.);
    block.SetPosition(ix,iy,1);
    cube->read(block);
    const double *z = block.DoubleBuffer();
    for (int i=0;i<4;++i) if (Isis::IsSpecial(z[i]) || !std::isfinite(z[i])) return fallback;
    const long double dx = sx-ix, dy = sy-iy;
    const long double top = z[0]+dx*(static_cast<long double>(z[1])-z[0]);
    const long double bottom = z[2]+dx*(static_cast<long double>(z[3])-z[2]);
    const long double km = (top+dy*(bottom-top))/1000.L;
    // Never change the model or replace a discontinuity (e.g. a wrap
    // with unmatched edge posts). This path only recovers lost bits.
    return std::abs(km-fallback) <= 1.e-9L ? km : fallback;
  }
};
}
