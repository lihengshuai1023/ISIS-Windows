// Materialize the three-image ISD and PVL fixtures supplied with ISIS tests.
// Use the upstream ISIS library to populate real camera tables and labels.
#include <QCoreApplication>
#include <QDir>
#include <iostream>
#include "Preference.h"
#include "Cube.h"
#include "LineManager.h"
#include "FileName.h"
#include "ImagePolygon.h"
#include "PvlGroup.h"
#include "PvlKeyword.h"
#include "Brick.h"
#include "Table.h"
#include "TableField.h"
#include "TableRecord.h"
#include <cmath>
#include "IException.h"
#include "OriginalLabel.h"
#include "Pvl.h"

int main(int argc, char **argv) {
  QCoreApplication app(argc, argv);
  try {
    Isis::Preference::Preferences(false);
    if (argc != 3 && argc != 4) return 1;
    QDir target(QString::fromUtf8(argv[2]));
    if (!target.exists() && !target.mkpath(".")) return 1;
    if (argc==4 && QString::fromUtf8(argv[3])=="clipper") {
      // Small, constant-rate synthetic line scanners. The third cube starts
      // four lines later than the second one. Test both back-to-back and gaps.
      using namespace Isis;
      for (int part=0;part<3;++part) {
        Cube scan;
        scan.setDimensions(64,32,1);
        scan.create(target.filePath("scan"+QString::number(part)+".cub"));
        PvlGroup inst("Instrument");
        inst+=PvlKeyword("SpacecraftName","Europa Clipper");
        inst+=PvlKeyword("InstrumentId","EIS-NAC");
        inst+=PvlKeyword("TargetName","Europa");
        inst+=PvlKeyword("StartTime",part==0?"2030-01-01T12:00:00.000":part==1?"2030-01-01T12:00:01.000":"2030-01-01T12:00:01.125");
        inst+=PvlKeyword("DetectorOffset","0");
        scan.putGroup(inst);
        PvlGroup kernel("Kernels");
        kernel+=PvlKeyword("NaifFrameCode","-159101");
        scan.putGroup(kernel);
        PvlGroup bands("BandBin");
        bands+=PvlKeyword("FilterName","CLEAR");
        scan.putGroup(bands);
        TableField et("EphemerisTime",TableField::Double), exp("ExposureTime",TableField::Double), lineNo("LineStart",TableField::Integer);
        TableRecord row;
        row+=et; row+=exp; row+=lineNo;
        Table table("LineScanTimes",row);
        row[0]=946728069.0+(part==0?0.0:part==1?1.0:1.125);
        row[1]=1.0/32.0;
        row[2]=1;
        table+=row;
        scan.write(table);
        LineManager line(scan);
        int dn=part*4096;
        for(line.begin();!line.end();line++) {
          for(int x=0;x<line.size();++x)line[x]=dn++;
          scan.write(line);
        }
        scan.close();
      }
      return 0;
    }
    if (argc==4 && QString::fromUtf8(argv[3])=="special") {
      // Recreate the upstream 22,900 x 22,900 Apollo15 metric calibration
      // fixture. Only the three synthetic reseau neighbourhoods have DNs.
      using namespace Isis;
      Cube apollo;
      apollo.setDimensions(22900,22900,1);
      apollo.create(target.filePath("apolloMetric.cub"));
      PvlGroup marks("Reseaus");
      PvlKeyword samples("Sample"),lines("Line"),types("Type"),valid("Valid");
      constexpr int width=103;
      Brick brick(width,width,1,apollo.pixelType());
      for (int i=0;i<3;++i) {
        int center=200*(i+1);
        samples+=QString::number(center);
        lines+=QString::number(center);
        types+="5";
        valid+="1";
        brick.SetBasePosition(center-width/2,center-width/2,1);
        for (int x=0;x<width;++x) for(int y=0;y<width;++y)
          brick[y*width+x]=(std::abs(x-width/2)<=2 || std::abs(y-width/2)<=2)?100:i;
        apollo.write(brick);
      }
      marks+=lines; marks+=samples; marks+=types; marks+=valid;
      marks+=PvlKeyword("Status","Nominal");
      apollo.putGroup(marks);
      PvlGroup inst("Instrument");
      inst+=PvlKeyword("SpacecraftName","APOLLO 15");
      inst+=PvlKeyword("InstrumentId","METRIC");
      inst+=PvlKeyword("TargetName","MOON");
      inst+=PvlKeyword("StartTime","1971-08-01T14:58:03.78");
      apollo.putGroup(inst);
      apollo.close();

      // DemCube from CameraFixtures.cpp, dimensions and mapping from upstream.
      Pvl label(QString::fromUtf8(argv[1])+"/demCube.pvl");
      label.findObject("IsisCube").findObject("Core").findGroup("Pixels")["Type"]="Real";
      Cube dem;
      dem.fromLabel(target.filePath("crater.cub"),label,"rw");
      TableRecord row;
      TableField minRadius("MinimumRadius",TableField::Double);
      TableField maxRadius("MaximumRadius",TableField::Double);
      row+=minRadius;
      row+=maxRadius;
      Table table("ShapeModelStatistics",row);
      row[0]=3376.2;
      row[1]=3396.19;
      table+=row;
      dem.write(table);
      const int xc=dem.lineCount()/2,yc=dem.sampleCount()/2;
      const int radius=std::min(xc,yc);
      double base=dem.label()->findObject("IsisCube").findObject("Core").findGroup("Pixels")["Base"];
      LineManager line(dem);
      int x=0;
      for (line.begin();!line.end();line++) {
        for (int y=0;y<line.size();++y) {
          double r=std::hypot(x-xc,y-yc);
          line[y]=base+(r<radius?30.0+30.0*std::sin(3.141592653589793*r/(2.0*radius)):60.0);
        }
        dem.write(line);
        ++x;
      }
      dem.close();
      return 0;
    }
    if (argc==4 && QString::fromUtf8(argv[3])=="lidar") {
      for (int i=1;i<=2;++i) {
        QString label=QString::fromUtf8(argv[1])+"/lidarObservationImage"+QString::number(i);
        Isis::Cube cube;
        Isis::FileName pvl(label+".pvl"), isd(label+".isd");
        cube.fromIsd(Isis::FileName(target.filePath("image"+QString::number(i)+".cub")), pvl, isd, "rw");
        if (i==1) {
          Isis::Pvl original(label+"OriginalLabel.pvl");
          Isis::OriginalLabel pds(original);
          cube.write(pds);
        }
        cube.close();
      }
      return 0;
    }
    int counter=1;
    for (int i=1;i<=3;++i) for (bool mapped : {false, true}) {
      QString base="cube"+QString::number(i);
      QString image=base+(mapped ? "map" : "");
      QString source=QString::fromUtf8(argv[1])+"/";
      Isis::FileName label(source+image+".pvl"), isd(source+base+".isd");
      Isis::Cube cube;
      cube.fromIsd(Isis::FileName(target.filePath(image+".cub")),label,isd,"rw");
      if (!mapped && i<3) {
        Isis::ImagePolygon polygon;
        double x=29.0+i, y=i-1.0;
        std::vector<std::vector<double>> xy={{x,y},{x,y+10},{x+5,y+10},{x+5,y},{x,y}};
        polygon.Create(xy);
        cube.write(polygon);
      }
      int index=mapped ? 1 : counter;
      Isis::LineManager line(cube);
      for(line.begin();!line.end();line++) {
        for (int j=0;j<line.size();++j) line[j]=(index++%255);
        cube.write(line);
      }
      if(!mapped)counter=index;
      std::cout<<image.toStdString()<<" "<<cube.sampleCount()<<"x"<<cube.lineCount()<<"\n";
      cube.close();
    }
  }
  catch (Isis::IException &ex) {ex.print();return 1;}
  return 0;
}
