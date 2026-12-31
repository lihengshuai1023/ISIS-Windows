// Test harness for the camera radius accumulator. This is not a runtime application.
#include <iostream>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <limits>
#include <vector>
#include "CameraStatistics.h"
#include "SpecialPixel.h"
int main(){
  std::ifstream file("radius-input.bin",std::ios::binary);
  std::ofstream output("radius-output.txt");
  output<<std::setprecision(std::numeric_limits<double>::max_digits10);
  uint32_t n;
  while(file.read(reinterpret_cast<char*>(&n),4)){
    Isis::LocalRadiusStatistics values;
    for(uint32_t i=0;i<n;i++){
      double x;
      if(!file.read(reinterpret_cast<char*>(&x),8))return 10;
      values.AddData(x==-1.0?Isis::NULL8:x);
    }
    if(values.ValidPixels()<2 && (values.Variance()!=Isis::NULL8 || values.StandardDeviation()!=Isis::NULL8))return 11;
    output<<values.ValidPixels()<<" "<<values.Variance()<<" "<<values.StandardDeviation()<<"\n";
  }
  output.close();
  return output && file.eof()?0:12;
}
