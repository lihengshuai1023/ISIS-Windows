// Secondary check for possible foreground intersections in the MDIS fixture.
// Read GDAL-converted cell values from standard input. No ISIS/NAIF dependencies.
// Units are metres, radians and pixel indices. Restricted to the fixture
// projection and rays far from both poles and the longitude wrap.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <iomanip>
#include <limits>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>
using Real=long double;
using std::max;
using std::min;
void require(bool ok,const char* msg) {if(!ok)throw std::runtime_error(msg);}
struct V {Real x,y,z;
  V operator+(V q)const{return {x+q.x,y+q.y,z+q.z};}
  V operator*(Real t)const{return {x*t,y*t,z*t};}
  Real dot(V v)const{return x*v.x+y*v.y+z*v.z;}
  Real norm()const{return std::sqrt(dot(*this));}
};
std::istream& operator>>(std::istream& in,V& p){return in>>p.x>>p.y>>p.z;}
struct Raster {
  int nx,ny; Real x0,y0,step,offset,scale,radius,midlon,high;
  const Real pi=std::acos(-1.L);
  std::vector<int16_t> z;
  void read(){
    std::string line;std::getline(std::cin,line);std::istringstream h(line);
    require(bool(h>>nx>>ny>>x0>>y0>>step>>offset>>scale>>radius>>midlon>>high),"Header");
    require(nx==23042&&ny==11522&&step>665&&step<666&&midlon==180&&radius==2439400&&offset==2439400&&scale==1&&high==2443897,"MDIS metadata");
    z.resize(nx*ny);
    require(bool(std::cin.read(reinterpret_cast<char*>(z.data()),std::streamsize(z.size()*sizeof(int16_t)))),"Raster length");
    require(std::cin.get()==EOF,"Trailing raster bytes");
    midlon*=pi/180;
  }
  Real at(int x,int y)const{
    require(x>=0&&y>=0&&x<nx&&y<ny,"outside raster");
    const auto q=z[y*nx+x];require(q>=-5382&&q<=4497,"Invalid DEM sample");
    return offset+scale*q;
  }
  void coord(V p,Real& col,Real& row)const{
    const Real phi=std::asin(p.z/p.norm());
    const Real lambda=std::atan2(p.y,p.x);
    col=((lambda+(lambda<0?2*pi:0)-midlon)*radius-x0)/step-.5L;
    row=(y0-phi*radius)/step-.5L;
  }
  Real interpolate(Real col,Real row)const{
    int i=int(std::floor(col)),j=int(std::floor(row));
    Real u=col-i,v=row-j;
    return (1-u)*((1-v)*at(i,j)+v*at(i,j+1))+u*((1-v)*at(i+1,j)+v*at(i+1,j+1));
  }
  Real height(V p)const{Real x,y;coord(p,x,y);return interpolate(x,y);}
  // Each partial derivative of a bilinear height is a convex combination
  // of the two neighbouring column or row differences. Bound both absolute
  // derivatives in every touched cell, also capping by the largest corner.
  Real upper(V p,Real half,Real rmin)const{
    Real col,row;coord(p,col,row);
    Real rxy=std::hypot(p.x,p.y)-half;
    require(rxy>1e6L && rmin>2e6L,"Invalid angular envelope");
    // Along the straight unit-speed ray |dlambda/dt|<=1/rxy, |dphi/dt|<=1/r.
    Real dx=(radius/step)*half/rxy+1.e-11L,dy=(radius/step)*half/rmin+1.e-11L;
    int i0=int(std::floor(col-dx)),i1=int(std::floor(col+dx))+1;
    int j0=int(std::floor(row-dy)),j1=int(std::floor(row+dy))+1;
    Real mx=0,mxDx=0,mxDy=0;
    for(int j=j0;j<=j1;++j)for(int i=i0;i<=i1;++i){
        const Real a=at(i,j);
        mx=max(mx,a);
        if(i!=i0)mxDx=max(mxDx,std::abs(a-at(i-1,j)));
        if(j!=j0)mxDy=max(mxDy,std::abs(a-at(i,j-1)));
    }
    return min(mx,interpolate(col,row)+mxDx*dx+mxDy*dy);
  }
};
struct Trace {
    const Raster& surface;
    V o,u;
    Real tangent,first=0,earliest=std::numeric_limits<Real>::infinity();
    unsigned long checked=0,pruned=0,unresolved=0;
    Real f(Real t) const{V p=o+u*t;return p.norm()-surface.height(p);}
    bool search(Real left,Real right){
        ++checked;
        Real mid=(left+right)/2;
        // Split long arcs before making a local angular estimate.
        if(right-left>1024)return search(left,mid)||search(mid,right);
        Real rmin=(o+u*std::clamp(tangent,left,right)).norm();
        // 0.01 micrometre pad for roundoff. This is a numerical bound,
        // not interval arithmetic with guaranteed outward rounding.
        if(rmin>surface.upper(o+u*mid,(right-left)*.5L,rmin)+1.e-8L){
            ++pruned;return false;
        }
        if(right-left<1.e-6L){
            ++unresolved;earliest=min(earliest,left);
            if(f(right)>0)return false;
            if(f(left)<=0){first=left;return true;}
            for(int i=0;i<30;i++){
                Real t=(left+right)/2;
                if(t==left||t==right)break;
                if(f(t)>0)left=t;else right=t;
            }
            first=(left+right)/2;
            return true;
        }
        return search(left,mid)||search(mid,right);
    }
    bool run(){
        u=u*(1/u.norm());
        tangent=-u.dot(o);
        Real R=(o+u*tangent).norm(),outer=surface.high+.01L;
        require(tangent>0,"Behind observer");
        if(R>outer)return false;
        Real half=std::sqrt((outer-R)*(outer+R));
        require(tangent>half&&f(tangent-half)>0,"Orbit start");
        // Nothing behind the inward crossing of a sphere strictly inside the minimum height can be the first intersection.
        const Real inner = 2434017.99L;
        const Real end = R < inner ? tangent - std::sqrt((inner-R)*(inner+R)) : tangent+half;
        return search(tangent-half,end);
    }
};
int main(int argc,char**argv){
    require(argc==2 && std::numeric_limits<Real>::digits>=64,"usage: mercury_oracle rays.tsv");
    Raster raster;raster.read();
    std::ifstream rays(argv[1]); std::string line;
    size_t n=0;
    std::cout<<std::setprecision(19);
    while(std::getline(rays,line)){
        std::istringstream in(line);Real sample,row; int expected;
        V o,u,p{};
        require(bool(in>>sample>>row>>expected>>o>>u),"Malformed ray");
        if(expected)require(bool(in>>p),"Missing intersection");
        Trace a{raster,o*1000,u,0};bool yes=a.run();
        Real delta=yes?(a.o+a.u*a.first+p*(-1000)).norm():0;
        std::cout<<++n<<' '<<yes<<' '<<expected<<' '<<a.checked<<' '<<a.pruned<<' '<<a.unresolved
            <<' '<<a.first<<' '<<delta<<' '<<(yes?a.first-a.earliest:0)<<' '<<(yes?std::abs(a.f(a.first)):0)<<'\n';
    }
    require(n>0,"Empty report");
}
