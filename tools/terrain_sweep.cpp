// Run with the packaged camstats-default.cub as frame.cub, and a height
// profile computed by relief_control.py --sweep. No changes to the input cube.
#include "Camera.h"
#include "Cube.h"
#include "Target.h"
#include "ShapeModel.h"
#include "Latitude.h"
#include "Longitude.h"
#include "Distance.h"
#include "Preference.h"
#include "SurfacePoint.h"
#include "IException.h"
#include <QCoreApplication>
#include <algorithm>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>

int main(int argc, char **argv) {
  QCoreApplication app(argc,argv);
  using namespace Isis;
  try {
    Preference::Preferences(false);
    Cube cube;
    cube.open("frame.cub");
    auto *camera=cube.camera();
    if (!camera->SetImage(50,50)) return 10;
    auto *shape=camera->target()->shape();
    if (shape->name()!="EquatorialCylindricalShape") return 11;
    const double r=shape->localRadius(Latitude(0.,Angle::Degrees),
                                      Longitude(0.,Angle::Degrees)).kilometers();
    std::ifstream in("expected.txt");
    if (!in) return 12;
    std::cout<<std::setprecision(17);
    int count=0, bad=0, hits=0;
    double h,q,y,worst=0.;
    while (in >> h >> q >> y) {
      bool found=shape->intersectSurface({r+h,0.,0.},{q,1.,0.});
      bool valid=found==(y>=0.) && found==shape->hasIntersection();
      double p[3]={0.,-1.,0.};
      if (found) {
        ++hits;
        shape->surfaceIntersection()->ToNaifArray(p);
        valid=valid && p[1]>0. && p[2]==0. && std::abs(p[0]-(r+h+q*p[1]))<1.e-9;
      }
      const double delta=std::abs(p[1]-y);
      worst=std::max(worst,delta);
      ++count;
      if (!valid || !(delta<1.e-8)) {
        ++bad;
        std::cout<<h<<" "<<q<<" "<<y<<" "<<p[1]<<" "<<found<<" "<<shape->hasIntersection()<<"\n";
      }
    }
    std::cout<<"Measured "<<count<<" hits "<<hits<<" discrepancies "<<bad<<" peak km "<<worst<<"\n";
    return in.eof() && count==7218 && bad==0 ? 0 : 13;
  }
  catch (IException &error) {
    error.print();
    return 1;
  }
}
