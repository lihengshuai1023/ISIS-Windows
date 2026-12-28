"""Compare the upstream global solve and the native local kernel with exact rational arithmetic."""
from fractions import Fraction as Q
from pathlib import Path
import math,json,subprocess,sys
from layout import a,src,build,cpp
def program():
    source=(src/'src/base/objs/ProcessRubberSheet/ProcessRubberSheet.cpp').read_text()
    start=source.index('  double ProcessRubberSheet::Det4x4')
    stop=source.index('\n  }',source.index('  double ProcessRubberSheet::Det3x3',start))+4
    methods=source[start:stop].replace('ProcessRubberSheet::','')
    local=(a/'src/BilinearWarp.inc').read_text()
    block=local[local.index('    if (extended) {'):local.index('    else\n    for (int j')]
    return r'''
#include <vector>
#include <iostream>
#include <iomanip>
#include <cmath>
double Det3x3(double m[3][3]);
'''+methods+r'''
int main(){
 std::cout<<std::setprecision(17);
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
    for line in file.read_text().splitlines():
        d,x,y,*v=map(float,line.split())
        a,b,c,e=map(Q,v[:4])
        d,x,y=map(int,(d,x,y))
        exact=float((a*(d-x)*(d-y)+b*x*(d-y)+c*(d-x)*y+e*x*y)/(d*d))
        errors.append([abs(t-exact)for t in v[4:]])
    old,new=map(max,zip(*errors))
    assert len(errors)==540 and new<1e-12 and new<old
    print(json.dumps(dict(points=len(errors),max_old_pixels=old,max_extended_pixels=new)))
if __name__=='__main__':
    folder=build/'prec123'
    if sys.argv[1]=='build':
        p=folder/'solver.cpp'
        p.write_text(program())
        subprocess.run([*cpp.split(),'-fuse-ld=lld',str(p),'-o',str(p.with_suffix('.exe'))],check=True)
    else:check(Path(sys.argv[1]))
