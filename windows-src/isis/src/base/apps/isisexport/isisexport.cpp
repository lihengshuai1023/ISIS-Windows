#include <QFileInfo>
#include <QCryptographicHash>
#include <QFile>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <time.h>

#include <inja/inja.hpp>
#include <nlohmann/json.hpp>

#include <QDomDocument>
#include <QFile>

#include "cubeatt.h"
#include "Application.h"
#include "CubeAttribute.h"
#include "FileName.h"
#include "md5wrapper.h"
#include "OriginalLabel.h"
#include "OriginalXmlLabel.h"
#include "Process.h"
#include "PvlToJSON.h"
#include "XmlToJson.h"

#include "isisexport.h"

using namespace std;
using namespace inja;
using json = nlohmann::json;

namespace Isis {
  QString PDS4PixelType(Isis::PixelType ipixelType, Isis::ByteOrder ibyteOrder);

  void isisexport(UserInterface &ui, Pvl *log) {
    Cube *icube = new Cube();
    icube->open(ui.GetCubeName("FROM"));
    CubeAttributeInput inAtt = ui.GetInputAttribute("FROM");
    if (inAtt.bands().size() != 0) {
      icube->setVirtualBands(inAtt.bands());
    }
    isisexport(icube, ui);
  }

  void isisexport(Cube *icube, UserInterface &ui, Pvl *log) {

    Process p;
    p.SetInputCube(icube);

    // Setup the output file so that we can use it in callbacks
    QString outputFile = ui.GetFileName("TO");

    // Name for output image
    FileName outputFileName(outputFile);
    QString path(outputFileName.originalPath());
    QString name(outputFileName.baseName());
    QString outputCubePath = path + "/" + name + ".cub";
    const QFileInfo inputSource(icube->fileName());
    const QFileInfo outputLabel(outputFileName.expanded());
    const QFileInfo outputData(FileName(outputCubePath).expanded());
    const auto aliases = [](const QFileInfo &lhs, const QFileInfo &rhs) {
      // QFileInfo equality can compare two empty canonical paths when
      // neither destination exists yet. Compare their absolute names first.
      if (lhs.absoluteFilePath().compare(rhs.absoluteFilePath(), Qt::CaseInsensitive) == 0) return true;
      if (!lhs.exists() || !rhs.exists()) return false;
      std::error_code ec;
      return std::filesystem::equivalent(std::filesystem::u8path(lhs.absoluteFilePath().toStdString()),
                                        std::filesystem::u8path(rhs.absoluteFilePath().toStdString()), ec) && !ec;
    };
    QList<QFileInfo> outputs = {outputLabel, outputData};
    if (ui.WasEntered("DATA")) outputs.append(QFileInfo(FileName(ui.GetFileName("DATA")).expanded()));
    bool conflict = false;
    for (int i = 0; i < outputs.size(); ++i) {
      conflict |= aliases(outputs[i],inputSource);
      if (ui.WasEntered("TEMPLATE"))
        conflict |= aliases(outputs[i],QFileInfo(FileName(ui.GetFileName("TEMPLATE")).expanded()));
      for (int j = 0; j < i; ++j) conflict |= aliases(outputs[i], outputs[j]);
    }
    if (conflict) {
      throw IException(IException::User, "The exported label, data cube and input must have different file names", _FILEINFO_);
    }
    CubeAttributeOutput outputAttributes("+bsq");


    json dataSource;
    inja::Environment env;

    Pvl &cubeLabel = *icube->label();

    // Add the input cube label to empty template engine data
    // This is the only data used to determine the output template.
    // Note: No other data is added to json until after the output template has been determined
    dataSource["MainLabel"].update(pvlToJSON(cubeLabel));

    // Get the output template manually or automatically
    FileName genDefaultTemplate = ("$ISISROOT/appdata/export/pvl2template.tpl");
    FileName templateFn;
    if (ui.WasEntered("TEMPLATE")) {
      templateFn = ui.GetFileName("TEMPLATE");
    }
    else {
      std::string templateFnStd;
      try {
        templateFnStd = env.render_file(genDefaultTemplate.expanded().toStdString(), dataSource);
        templateFn = FileName(QString::fromStdString(templateFnStd));
      }
      catch (const std::exception& e) {
        QString msg = "Cannot automatically determine the output template file name from ["; 
        msg += genDefaultTemplate.expanded();
        msg += "] using input label [";
        msg += icube->fileName();
        msg += "]. You can explicitly provide an output template file using the [TEMPLATE] parameter. ";
        msg += e.what();
        throw IException(IException::User, msg, _FILEINFO_);
      }
    }


    if (templateFn.name().compare("TGOCaSSIS.tpl", Qt::CaseInsensitive) == 0 &&
            icube->bandCount() == 1 && icube->pixelType() == Real &&
            icube->byteOrder() == Lsb && !icube->hasGroup("Mapping") &&
            icube->hasGroup("Instrument") && icube->hasGroup("Archive") &&
            icube->hasGroup("BandBin") &&
            icube->group("Instrument").hasKeyword("ExposureDuration") &&
            icube->group("BandBin").hasKeyword("Center") &&
            cubeLabel.findObject("IsisCube").findObject("Core")
              .findGroup("Dimensions").findKeyword("Bands")[0].toInt() == 1) {
      bool useBsq = !ui.WasEntered("TEMPLATE");
      if (!useBsq) {
        const FileName stock("$ISISROOT/appdata/export/TGOCaSSIS.tpl");
        QFile file(templateFn.expanded());
        if (QFileInfo(file).absoluteFilePath().compare(
              QFileInfo(stock.expanded()).absoluteFilePath(), Qt::CaseInsensitive) == 0 &&
            file.open(QIODevice::ReadOnly) && file.size() == 17001) {
          useBsq = QCryptographicHash::hash(file.readAll(), QCryptographicHash::Sha256).toHex()
                   == "c050b65102491934b9bdb6504d9357e5417092cc71fbc3373c42c24ffbcc5fe2";
        }
      }
      if (useBsq) templateFn = FileName("$ISISROOT/appdata/export/TGOCaSSIS_BSQ.tpl");
    }
    if (!templateFn.fileExists()) {
      QString msg = "Template file [" + templateFn.expanded() + "] does not exist.";

      if(!ui.WasEntered("TEMPLATE")) {
        msg += " Unsupported Spacecraft/Instrument for export.";
      }
      throw IException(IException::User, msg, _FILEINFO_);
    }


    cubeatt(icube, outputCubePath, outputAttributes);

    // LROCNacEdr performs numeric offset arithmetic. PVL-to-JSON
    // produces a string. Use the output BSQ cube's actual start byte.
    if (templateFn.name() == "LROCNacEdr.tpl" || templateFn.name() == "TGOCaSSIS_BSQ.tpl") {
      Cube product;
      product.open(outputCubePath);
      const qlonglong firstByte = product.label()->findObject("IsisCube")
          .findObject("Core").findKeyword("StartByte")[0].toLongLong();
      if (firstByte < 1) {
        throw IException(IException::User, "Invalid exported core byte offset", _FILEINFO_);
      }
      dataSource["MainLabel"]["IsisCube"]["Core"]["StartByte"]["Value"] = firstByte;
      dataSource["MainLabel"]["Label"]["Bytes"]["Value"] = firstByte - 1;
    }
    // Add the original label (from an ingestion app) to the template engine data
    // Wrap it in an OriginalLabel so existing elements don't get overwritten
    if (cubeLabel.hasObject("OriginalLabel")) {
      OriginalLabel origLabel = icube->readOriginalLabel();
      Pvl pvlOrigLabel;
      pvlOrigLabel = origLabel.ReturnLabels();
      dataSource["OriginalLabel"].update(pvlToJSON(pvlOrigLabel));
    }
    else if (cubeLabel.hasObject("OriginalXmlLabel")) {
      OriginalXmlLabel origXmlBlob = icube->readOriginalXmlLabel();
      QDomDocument doc = origXmlBlob.ReturnLabels();
      dataSource["OriginalLabel"].update(xmlToJson(doc));
    }

    // Add any extra files to the template engine data
    if (ui.WasEntered("EXTRAPVL")) {
      vector<QString> extraPvlFiles;
      ui.GetFileName("EXTRAPVL", extraPvlFiles);
      for (QString pvlFile : extraPvlFiles) {
        Pvl extraPvl(pvlFile);
        json extraJson = pvlToJSON(extraPvl);
        // Notify users of duplicate keys that will be overwritten
        if (log) {
          for (auto& element : extraJson.items()) {
            if (dataSource["ExtraPvl"].contains(element.key())) {
              PvlGroup duplicateWarnings("Warning");
              QString message = "Duplicate key [" + QString::fromStdString(element.key())
                              + "] in extra Pvl file [" + pvlFile + "]. "
                              + "Previous value [" + QString::fromStdString(dataSource["ExtraPvl"][element.key()].dump())
                              + "] will be overwritten.";
              duplicateWarnings += PvlKeyword("Duplicate", message);
              Application::AppendAndLog(duplicateWarnings, log);
            }
          }
        }
        dataSource["ExtraPvl"].update(extraJson);
      }
    }

    if (ui.WasEntered("EXTRAXML")) {
      vector<QString> extraXmlFiles;
      ui.GetFileName("EXTRAXML", extraXmlFiles);
      for (QString xmlFile : extraXmlFiles) {
        // Notify users of duplicate keys that will be overwritten
        json extraJson = xmlToJson(xmlFile);
        if (log) {
          for (auto& element : extraJson.items()) {
            if (dataSource["ExtraXml"].contains(element.key())) {
              PvlGroup duplicateWarnings("Warning");
              QString message = "Duplicate element [" + QString::fromStdString(element.key())
                              + "] in extra xml file [" + xmlFile + "]. "
                              + "Previous value [" + QString::fromStdString(dataSource["ExtraXml"][element.key()].dump())
                              + "] will be overwritten.";
              duplicateWarnings += PvlKeyword("Duplicate", message);
              Application::AppendAndLog(duplicateWarnings, log);
            }
          }
        }
        dataSource["ExtraXml"].update(extraJson);
      }
    }

    if (ui.WasEntered("EXTRAJSON")) {
      vector<QString> extraJsonFiles;
      ui.GetFileName("EXTRAJSON", extraJsonFiles);
      for (QString jsonFile : extraJsonFiles) {
        ifstream extraJsonStream(jsonFile.toStdString());
        json extraJson;
        extraJsonStream >> extraJson;
        if (log) {
          for (auto& element : extraJson.items()) {
            if (dataSource["ExtraJson"].contains(element.key())) {
              PvlGroup duplicateWarnings("Warning");
              QString message = "Duplicate key [" + QString::fromStdString(element.key())
                              + "] in extra json file [" + jsonFile + "]. "
                              + "Previous value [" + QString::fromStdString(dataSource["ExtraJson"][element.key()].dump())
                              + "] will be overwritten.";
              duplicateWarnings += PvlKeyword("Duplicate", message);
              Application::AppendAndLog(duplicateWarnings, log);
            }
          }
        }
        dataSource["ExtraJson"].update(extraJson);
      }
    }

    // All of the environment data has been added to the json, so dump the json if requested.
    // NOTE: The environment has already been used to determine the output template file, so 
    // if there is a problem with that template this dump will never happen.
    if (ui.WasEntered("DATA")) {
      std::ofstream jsonDataFile(std::filesystem::u8path(FileName(ui.GetFileName("DATA")).expanded().toStdString()));
      jsonDataFile << dataSource.dump(4);
      jsonDataFile.close();
    if (!jsonDataFile) throw IException(IException::Io, "Cannot write DATA [" + FileName(ui.GetFileName("DATA")).expanded() + "]", _FILEINFO_);
    }



    env.set_trim_blocks(true);
    env.set_lstrip_blocks(true);

    // Template engine call back functions
    /**
     * Renders to the current UTC time formatted as YYYY-MM-DDTHH:MM:SS
     */
    env.add_callback("currentTime", 0, [](Arguments& args) {
      time_t startTime = time(NULL);
      struct tm *tmbuf = gmtime(&startTime);
      char timestr[80];
      strftime(timestr, 80, "%Y-%m-%dT%H:%M:%S", tmbuf);
      return string(timestr);
    });

    /**
     * Renders to the filename of the output image file
     */
    env.add_callback("imageFileName", 0, [outputCubePath](Arguments& args) {
      return outputCubePath.split("/").back().toStdString();
    });

    /**
     * Renders to the final file size in bytes of the output image file
     */
    env.add_callback("outputFileSize", 0, [outputCubePath](Arguments& args) {
      FileName cubeFileName = outputCubePath;
      return QFile(cubeFileName.expanded()).size();
    });

    /**
     * Renders to the MD5 hash for the output image file
     */
    env.add_callback("md5Hash", 0, [outputCubePath](Arguments& args) {
      md5wrapper md5;
      return md5.getHashFromFile(outputCubePath).toStdString();
    });

    /***
     * Renders the pixel type of the input cube as a PDS4 compliant type
     */
    env.add_callback("pixelType", 0, [icube](Arguments& args) {
      return PDS4PixelType(icube->pixelType(), icube->byteOrder()).toStdString();
    });

    // End of environment callback functions

    std::string result;
    try {
      result = env.render_file(templateFn.expanded().toStdString(), dataSource);
    }
    catch (const std::exception &ex) {
      throw IException(IException::ErrorType::Unknown, ex.what(), _FILEINFO_);
    }  
    std::ofstream outFile(std::filesystem::u8path(ui.GetFileName("TO").toStdString()));
    outFile << result;
    outFile.close();
    if (!outFile) throw IException(IException::Io, "Cannot write TO [" + ui.GetFileName("TO") + "]", _FILEINFO_);

  }

  QString PDS4PixelType(Isis::PixelType ipixelType, Isis::ByteOrder ibyteOrder) {
    QString pds4Type("UNK");
    if(ipixelType == Isis::UnsignedByte) {
      pds4Type = "UnsignedByte";
    }
    else if((ipixelType == Isis::UnsignedWord) && (ibyteOrder == Isis::Msb)) {
      pds4Type = "UnsignedMSB2";
    }
    else if((ipixelType == Isis::UnsignedWord) && (ibyteOrder == Isis::Lsb)) {
      pds4Type = "UnsignedLSB2";
    }
    else if((ipixelType == Isis::SignedWord) && (ibyteOrder == Isis::Msb)) {
      pds4Type = "SignedMSB2";
    }
    else if((ipixelType == Isis::SignedWord) && (ibyteOrder == Isis::Lsb)) {
      pds4Type = "SignedLSB2";
    }
    else if((ipixelType == Isis::Real) && (ibyteOrder == Isis::Msb)) {
      pds4Type = "IEEE754MSBSingle";
    }
    else if((ipixelType == Isis::Real) && (ibyteOrder == Isis::Lsb)) {
      pds4Type = "IEEE754LSBSingle";
    }
    else {
      QString msg = "Unsupported PDS pixel type or sample size";
      throw Isis::IException(Isis::IException::User, msg, _FILEINFO_);
    }
    return pds4Type;
  }
}
