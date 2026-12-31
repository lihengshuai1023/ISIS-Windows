// Standalone analytic tests. Build with C++20 and -I ../src on Linux or Windows.
#include "DemRay.h"
#include "MosaicPixelSpan.h"
#include <array>
#include <cstdlib>
#include <iostream>
#include <limits>
#include <stdexcept>

using V = std::vector<double>;
static void require(bool condition) {
  if (!condition) throw std::runtime_error("Terrain control failed");
}

int main() {
  auto sphere=[](const double *) { return 3394.0; };
  double p[3]{};
  int cases=0;
  for (int axis=0;axis<3;++axis) {
    for (double side : {-1.,1.}) {
      for (double h : {.0001,.001,.2,1.,6.}) {
        for (double mult : {.01,1.,7.,1000.}) {
          V origin(3),dir(3);
          origin[axis]=side*(3394.+h);
          dir[axis]=side*mult;
          auto outward=IsisWin::reliefHit(origin,dir,3370.,3420.,128.,sphere,p);
          require(outward && !*outward);
          dir[axis]*=-1;
          auto inward=IsisWin::reliefHit(origin,dir,3370.,3420.,128.,sphere,p);
          require(inward && *inward && std::abs(p[axis]-side*3394.)<1.e-9);
          ++cases;
        }
      }
    }
  }
  for (double h : {.001,.1,.5,1.,3.}) {
    for (double q : {-.002,-.01,-.02,-.04,-.07,-.1,-.3}) {
      double a=3394.+h;
      auto hit=IsisWin::reliefHit(V{a,0.,0.},V{q,1.,0.},3370.,3420.,128.,sphere,p);
      const long double a1=a;
      const long double d=3394.L*3394.L*(1.L+static_cast<long double>(q)*q)-a1*a1;
      require(hit && *hit==(d>=0));
      if (*hit) {
        const long double first=(a1*a1-3394.L*3394.L)/(-a1*q+std::sqrt(d));
        require(std::abs(p[1]-first)<1.e-8L && std::abs(p[0]-a-q*p[1])<1.e-9 && p[2]==0);
      }
      ++cases;
    }
  }
  // Tangency between sample positions, as well as a small separation
  // in either direction. Do not turn a near miss into a hit.
  for (double y : {.03,.45,5.,42.5}) {
    for (double delta : {-1.e-7,0.,1.e-7}) {
      const double x = 3394.+delta;
      auto hit=IsisWin::reliefHit(V{x,y,0.},V{0.,-1.,0.},3370.,3420.,128.,sphere,p);
      require(hit && *hit==(delta<=0.));
      if (*hit) {
        const double front=std::sqrt((3394.-x)*(3394.+x));
        require(p[0]==x && std::abs(p[1]-front)<1.e-6 && p[2]==0.);
      }
      ++cases;
    }
  }
  // In binary64 both model radii round to 3394 km. With an extended
  // mantissa one clears the tangent and one crosses it. Never treat
  // the clearance uncertainty as a new acceptance tolerance.
  int tight = 0;
  if (std::numeric_limits<long double>::digits > std::numeric_limits<double>::digits) {
    for (double speed : {.125,1.,32.}) {
      for (long double shift : {-5.e-14L,0.L,5.e-14L}) {
        long double radius = 3394.L+shift;
        require(static_cast<double>(radius)==3394.);
        int calls=0;
        auto fine=[&](const long double *v, double coarse) {
          ++calls;
          require(coarse==3394. && v[0]==3394.L && v[2]==0.L);
          return radius;
        };
        auto found=IsisWin::reliefHit(V{3394.,-20000.,0.},V{0.,speed,0.},
                                       3370.,3420.,128.,sphere,p,fine);
        require(calls>0 && found && *found==(shift>=0));
        if (*found) {
          const long double front=std::sqrt((radius-3394.L)*(radius+3394.L));
          require(p[1]<=0. && std::abs(p[1]+front)<1.e-10L);
        }
        ++tight;
      }
    }
  }
  // Both coarse end points are outside a narrow, piecewise-linear
  // ridge. The first crossing is on the near face, not the far one.
  for (double y : {.035,.28,.75,1.23,2.35}) {
    const double x=3394.+.0001;
    const double top=std::hypot(x,y)+.00005;
    auto ridge=[&](const double *v) {
      return std::max(3393.,top-.02*std::abs(v[1]-y));
    };
    auto hit=IsisWin::reliefHit(V{x,0.,0.},V{0.,2.,0.},3370.,3420.,128.,ridge,p);
    require(hit && *hit && p[1]<y && p[1]>y-.005 && std::abs(std::hypot(x,p[1])-ridge(p))<1.e-10);
  }
  // Satellite outside the outer sphere. Grazing directions can cross
  // the ground twice or miss it altogether. Prefer the near surface.
  int orbital=0;
  for (double offset : {500., 3500., 20595.}) {
    for (double mult : {.01,1.,1000.}) {
      for (double h : {-1.,-.001,-1.e-7,0.,1.e-7,.001,1.,30.}) {
        const double x=3394.+h;
        auto found=IsisWin::reliefHit(V{x,-offset,0.},V{0.,mult,0.},3370.,3420.,128.,sphere,p);
        require(found && *found==(h<=0.));
        if (*found) {
          const double front=std::sqrt((3394.-x)*(3394.+x));
          require(p[0]==x && std::abs(p[1]+front)<1.e-6 && p[2]==0.);
        }
        ++orbital;
      }
    }
  }
  // Ridge beyond the tangent plane. Both solutions are on its far side
  // with respect to the tangent plane, but only one is visible.
  for (double sign : {-1.,1.}) {
    const double y=sign*14.23, x=3394.001;
    const double peak=std::hypot(x,y)+.0005;
    auto ridge=[&](const double *v) {
      return std::max(3393.,peak-.02*std::abs(v[1]-y));
    };
    auto found=IsisWin::reliefHit(V{x,-20595.,0.},V{0.,1.,0.},3370.,3420.,128.,ridge,p);
    require(found && *found && p[1]<y && y-p[1]<.04 && std::abs(std::hypot(x,p[1])-ridge(p))<1.e-10);
    ++orbital;
  }
  // The chord reaches below the lowest terrain. Before reaching the
  // smooth background sphere it passes through a ridge twice. The
  // leading face, not the background or the back face, must be visible.
  for (double impact : {2500., 3130., 3300., 3369.999}) {
    const double background = -std::sqrt((3394.-impact)*(3394.+impact));
    for (double speed : {.01, 1., 1234.}) {
      V origin{impact,-20000.,0.}, direction{0.,speed,0.};
      auto smooth=IsisWin::reliefHit(origin,direction,3370.,3420.,128.,sphere,p);
      require(smooth && *smooth && std::abs(p[1]-background)<1.e-8);
      const double peak = background-6.5;
      const double front = peak-.375;
      const double crest = std::hypot(impact,front)+.375*.65;
      auto ridge=[&](const double *v) {
        return std::max(3394.,crest-.65*std::abs(v[1]-peak));
      };
      auto found=IsisWin::reliefHit(origin,direction,3370.,3420.,128.,ridge,p);
      require(found && *found && std::abs(p[1]-front)<1.e-8 && p[0]==impact && p[2]==0.);
      orbital+=2;
    }
  }
  V point{3400.,0.,0.},look{-1.,0.,0.};
  auto nodata=[](const double *) { return std::numeric_limits<double>::quiet_NaN(); };
  auto miss=IsisWin::reliefHit(point,look,3370.,3420.,128.,nodata,p);
  require(miss && !*miss);
  require(!IsisWin::reliefHit(V{3500.,0.,0.},look,3370.,3420.,128.,sphere,p).has_value());
  require(!IsisWin::reliefHit(V{3393.,0.,0.},look,3370.,3420.,128.,sphere,p).has_value());
  require(IsisWin::validDemRay(point,look));
  for (const V &bad : std::vector<V>{{},{0.,0.},{0.,0.,0.},{0.,0.,0.,0.},
                                     {0.,std::nan(""),0.},{0.,0.,std::numeric_limits<double>::infinity()}}) {
    require(!IsisWin::validDemRay(point,bad) && !IsisWin::validDemRay(bad,look));
  }
  require(IsisWin::mosaicPixelSpan(1.e-11)==1);
  for (int n : {1,2,1465,2215,3028,3270,4490,10000}) {
    require(IsisWin::mosaicPixelSpan(n)==n);
    require(IsisWin::mosaicPixelSpan(n+0.5e-9)==n);
    require(IsisWin::mosaicPixelSpan(n+2.e-9)==n+1);
    require(IsisWin::mosaicPixelSpan(n+.1)==n+1);
  }
  std::cout << "Sphere cases " << cases << ", orbital " << orbital << ", sub-ulp " << tight
            << ", narrow ridges 5, grid checks 33, invalid and fallback checks OK\n";
}
