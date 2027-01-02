"""Check tile interpolation and the half-pixel subdivision test against exact fractions."""
from fractions import Fraction as Q
from pathlib import Path
import json,subprocess,sys
from layout import a,src,build,cpp
def program():
    source=(src/'src/base/objs/ProcessRubberSheet/ProcessRubberSheet.cpp').read_text()
    start=source.index('  double ProcessRubberSheet::Det4x4')
    stop=source.index('\n  }',source.index('  double ProcessRubberSheet::Det3x3',start))+4
    methods=source[start:stop].replace('ProcessRubberSheet::','')
    local=(a/'src/BilinearWarp.inc').read_text()
    centre=local[local.index('    auto centreMismatch'):local.index('    double midSamp, midLine;')]
    block=local[local.index('    if (extended) {'):local.index('    else\n    for (int j')]
    return r'''
#include <vector>
#include <iostream>
#include <iomanip>
#include <cmath>
#include <limits>
double Det3x3(double m[3][3]);
'''+methods+r'''
bool split(bool extended, const double *v, double actual) {
'''+centre+r'''
    return centreMismatch(v,actual);
}
int main(){
 static_assert(std::numeric_limits<long double>::digits > 53);
 std::cout<<std::setprecision(17);
 // One ulp at one corner shifts the mean only a quarter ulp. Exercise
 // both signs and all four corners, including equality and clear misses.
 for (int corner=0;corner<4;corner++) for (int direction:{-1,0,1}) {
   double v[4]={1000,1000,1000,1000};
   v[corner]=std::nextafter(1000.,1000.+direction);
   for (double actual:{999.25,999.5,1000.5,1000.75})
     std::cout<<"centre "<<v[0]<<" "<<v[1]<<" "<<v[2]<<" "<<v[3]<<" "
              <<actual<<" "<<split(true,v,actual)<<" "<<split(false,v,actual)<<"\n";
 }
 for(int dx: {3,7,15,31,63,127}) for(int left:{1,8193,12033,13825,19713}){
    int dy=dx,top=1409,col=0,row=0;
    double iline[4]={733.174123456789,732.127993510033,747.2182940367,746.0318202913};
    double isamp[4]={555.572990317621,570.271102342155,554.310170206,569.934578893};
    bool extended=true;
    std::vector<std::vector<double>> lineMap(dy+1,std::vector<double>(dx+1)),sampMap(lineMap);
'''+block+r'''
    for (int dir=0;dir<2;dir++){
      auto v=dir?isamp:iline;
      double m[4][4],coef[4];
      for(int i=0;i<4;i++){
        double x=left+(i%2)*dx,y=top+(i/2)*dy;
        m[i][0]=y;m[i][1]=x;m[i][2]=x*y;m[i][3]=1;
      }
      double det=Det4x4(m);
      for(int j=0;j<4;j++){
        double b[4][4];
        for(int i=0;i<4;i++)for(int k=0;k<4;k++)b[i][k]=k==j?v[i]:m[i][k];
        coef[j]=Det4x4(b)/det;
      }
      double origin=coef[0]*top+coef[1]*left+coef[2]*top*left+coef[3];
      for(int y=0;y<=dy;y++){
        double value=origin;
        for(int x=0;x<=dx;x++){
          if((y==0||y==dy||y==dy/2) && (x==0||x==dx||x==dx/2))
            std::cout<<dx<<" "<<x<<" "<<y<<" "<<v[0]<<" "<<v[1]<<" "<<v[2]<<" "<<v[3]<<" "<<value<<" "<<(dir?sampMap:lineMap)[y][x]<<"\n";
          value+=coef[1]+coef[2]*(top+y);
        }
        origin+=coef[0]+coef[2]*left;
      }
    }
 }
}
'''
def check(file):
    errors=[]
    centres=set()
    for line in file.read_text().splitlines():
        if line.startswith('centre '):
            *v,actual,extended,standard=map(float,line.split()[1:])
            assert len(v)==4
            mean=sum(map(Q,v))/4
            assert extended==(abs(mean-Q(actual))>Q(1,2)),line
            # For these symmetric inputs the original double lerps round to 1000.
            assert standard==(abs(1000.-actual)>.5),line
            centres.add((*v,actual))
            continue
        d,x,y,*v=map(float,line.split())
        a,b,c,e=map(Q,v[:4])
        d,x,y=map(int,(d,x,y))
        exact=float((a*(d-x)*(d-y)+b*x*(d-y)+c*(d-x)*y+e*x*y)/(d*d))
        errors.append([abs(t-exact)for t in v[4:]])
    old,new=map(max,zip(*errors))
    # The unperturbed four-corner input is shared across the four iterations.
    assert len(centres)==(4*2+1)*4
    assert len(errors)==540 and new<1e-12 and new<old
    print(json.dumps(dict(points=len(errors),centres=len(centres),max_old_pixels=old,max_extended_pixels=new)))
if __name__=='__main__':
    folder=build/'prec123'
    if sys.argv[1]=='build':
        p=folder/'solver.cpp'
        p.write_text(program())
        subprocess.run([*cpp.split(),'-fuse-ld=lld',str(p),'-o',str(p.with_suffix('.exe'))],check=True)
    else:check(Path(sys.argv[1]))
