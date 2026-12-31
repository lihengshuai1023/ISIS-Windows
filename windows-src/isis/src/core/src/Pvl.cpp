#include <filesystem>
#include <memory>
#include <memory>
/** This is free and unencumbered software released into the public domain.
The authors of ISIS do not claim copyright on the contents of this file.
For more details about the LICENSE terms and the AUTHORS, you will
find files of those names at the top level of this repository. **/

/* SPDX-License-Identifier: CC0-1.0 */
#include "Pvl.h"
#include "PvlGroup.h"
#include "PvlKeyword.h"
#include "PvlTokenizer.h"
#include "PvlFormat.h"

#include <locale>
#include <fstream>
#include <sstream>
#include <cctype>

#include <filesystem>
#include <random>
#include <nlohmann/json.hpp>

#include "FileName.h"
#include "IException.h"
#include "Message.h"
#include "PixelType.h"

namespace fs = std::filesystem;
using json = nlohmann::json;
using ordered_json = nlohmann::ordered_json;

using namespace std;
namespace Isis {
  //! Constructs an empty Pvl object.
  Pvl::Pvl() : Isis::PvlObject("Root") {
    init();
  }


  /**
   * Constructs a Pvl from a file
   *
   * @param file The file containing the pvl formatted information
   */
  Pvl::Pvl(const QString &file) : Isis::PvlObject("Root") {
    init();
    QString msg = "Unable to read label from [" + file + "]"; 
    IException readException(IException::Io, msg, _FILEINFO_);
    try {
      read(file);
    }
    catch(IException &e) {
      readException.append(e);
    }

    if (readException.length() > 0) {
      try {
        readGdal(file);
      }
      catch(IException &e) {
        readException.append(e);
        throw readException;
      }
    }
  }

  //! Copy constructor
  Pvl::Pvl(const Pvl &other) : PvlObject::PvlObject(other) {
    m_terminator = other.m_terminator;
    m_internalTemplate = other.m_internalTemplate;
    if (m_internalTemplate)
      m_formatTemplate = new Pvl(*static_cast<const Pvl *>(other.m_formatTemplate));
  }


  //! initializes the class
  void Pvl::init() {
    m_filename = "";
    m_terminator = "End";
    m_internalTemplate = false;
  }

  // Treat a nested-object value as a single keyword if it has exactly the
  // {value, unit} shape that GDAL's ISIS3 driver creates. 
  // Example: "0.636 <ms>".
  bool isJsonValueUnitObject(const nlohmann::ordered_json &v) {
    if (!v.is_object()) return false;
    if (!v.contains("value") || !v.contains("unit")) return false;
    for (auto &[k, _] : v.items())
      if (k != "value" && k != "unit") return false;
    return true;
  }

  // Parse a JSON entry into one or more PVL keywords. Handles fragments like
  //   "INS-85600_F": { "RATIO": 3.577 }
  // produced by GDAL. This results in the intended PVL keyword
  //   INS-85600_F/RATIO = 3.577
  template <class Container>
  void addJsonKeyword(Container &container, const std::string &name,
                      const nlohmann::ordered_json &val) {
    if (val.is_object() && !isJsonValueUnitObject(val)) {
      for (auto &[subkey, subval] : val.items()) {
        if (subkey == "_type" || subkey == "_container_name" ||
            subkey == "_filename" || subkey == "_data") continue;
        addJsonKeyword(container, name + "/" + subkey, subval);
      }
      return;
    }
    Isis::PvlKeyword keyword;
    keyword.setName(QString::fromStdString(name));
    if (val.is_array())
      keyword.addJsonArrayValue(val);
    else
      keyword.setJsonValue(val);
    container.addKeyword(keyword);
  }

  // This function specifically reads from GDAL-style JSON metadata.  
  Isis::PvlObject &Pvl::readObject(Isis::PvlObject &pvlobj, nlohmann::ordered_json jdata) {
    for(auto &[key, value] : jdata.items()) {
      string name = key; 
      if(value.contains("_type")) { 
        string type = value.at("_type"); 
        value.erase("_type"); 
        if (value.contains("_container_name")) { 
          name = value["_container_name"];
          value.erase("_container_name");
        }

        if(type == "object") { 
          PvlObject nestedObj(QString::fromStdString(name));
          pvlobj.addObject(readObject(nestedObj, value)); 
        }
        if(type == "group") { 
          // parse keys 
          PvlGroup group(QString::fromStdString(name)); 
          for(auto &[pvlkeyword, pvlvalue] : value.items())  { 
            addJsonKeyword(group, pvlkeyword, pvlvalue);
          }
          pvlobj.addGroup(group);
        } // end of group
      } // end of _type search

      // not a group or object, must be a keyword
      else if (key != "_type" && key != "_filename" && key != "_data") { 
        addJsonKeyword(pvlobj, key, value);
      }
    }
    return pvlobj;
  }

  void Pvl::readGdal(const QString &file) {
    FileName dataFilename(file);
    if (GetGDALDriverManager()->GetDriverCount() == 0) GDALAllRegister();
    GDALDatasetUniquePtr dataset(GDALDataset::FromHandle(
        GDALOpen(dataFilename.expanded().toStdString().c_str(), GA_ReadOnly)));
    if (!dataset) {
      QString msg = "Failed opening GDALDataset from [" + dataFilename.name() + "]";
      throw IException(IException::Programmer, msg, _FILEINFO_);
    }

    CPLStringList metadata = CPLStringList(dataset->GetMetadata("json:ISIS3"));

    if (metadata[0] != nullptr) {
      const char *metadataJsonString = metadata[0];
      nlohmann::ordered_json metadataAsJson = nlohmann::ordered_json::parse(metadataJsonString);
      readObject(*this, metadataAsJson);
    }
    else {
      // Setup the PVL
      PvlObject isiscube("IsisCube");
      PvlObject core("Core");

      // Create the size of the core
      PvlGroup dims("Dimensions");
      dims += PvlKeyword("Samples", toString(dataset->GetRasterXSize()));
      dims += PvlKeyword("Lines", toString(dataset->GetRasterYSize()));
      dims += PvlKeyword("Bands", toString(dataset->GetRasterCount()));

      GDALRasterBand *band = dataset->GetRasterBand(1);
      if (!band) throw IException(IException::Io, "Dataset has no raster band", _FILEINFO_);

      // Create the pixel type
      PvlGroup ptype("Pixels");
      ptype += PvlKeyword("Type", PixelTypeName(GdalPixelToIsis(band->GetRasterDataType())));

      // And the byte ordering
      ptype += PvlKeyword("Base", toString(band->GetOffset()));
      ptype += PvlKeyword("Multiplier", toString(band->GetScale()));
      
      core.addGroup(dims);
      core.addGroup(ptype);

      isiscube.addObject(core);

      this->addObject(isiscube);
    }

    if (dataset->GetSpatialRef() && !(this->findObject("IsisCube").hasGroup("Mapping"))) {
      const OGRSpatialReference &oSRS = *dataset->GetSpatialRef();
      char *projStr = nullptr;
      const auto projResult = oSRS.exportToProj4(&projStr);
      std::unique_ptr<char, decltype(&CPLFree)> projection(projStr, &CPLFree);
      if (projResult != OGRERR_NONE || !projection)
        throw IException(IException::Io, "Cannot export GDAL projection", _FILEINFO_);
      QString qProjStr = QString::fromUtf8(projection.get()) + " +type=crs";

      char *projJsonStr = nullptr;
      const auto jsonResult = oSRS.exportToPROJJSON(&projJsonStr, nullptr);
      std::unique_ptr<char, decltype(&CPLFree)> jsonText(projJsonStr, &CPLFree);
      if (jsonResult != OGRERR_NONE || !jsonText)
        throw IException(IException::Io, "Cannot export GDAL projection JSON", _FILEINFO_);
      nlohmann::json projJson = nlohmann::json::parse(jsonText.get());

      PvlGroup mappingGroup("Mapping");
      mappingGroup.addKeyword(PvlKeyword("ProjectionName", "IProj"));
      mappingGroup.addKeyword(PvlKeyword("EquatorialRadius", toString(oSRS.GetSemiMajor()), "meters"));
      mappingGroup.addKeyword(PvlKeyword("PolarRadius", toString(oSRS.GetSemiMinor()), "meters"));

      if (projJson.contains("base_crs")) {
        projJson = projJson["base_crs"];
      }

      nlohmann::json axes = projJson["coordinate_system"]["axis"];
      for (nlohmann::json axis : axes) {
        if (axis["name"] == "Longitude") {
          std::string direction = axis["direction"];
          if (direction == "east") {
            mappingGroup.addKeyword(PvlKeyword("LongitudeDirection", "PositiveEast"));
          }
          else if (direction == "west") {
            mappingGroup.addKeyword(PvlKeyword("LongitudeDirection", "PositiveWest"));
          }
          else {
            QString msg = "Unknown direction [" + QString::fromStdString(direction) + "]";
            throw IException(IException::Programmer, msg, _FILEINFO_);
          }
        }
      }
      
      if (oSRS.GetSemiMajor() == oSRS.GetSemiMinor()) {
        mappingGroup.addKeyword(PvlKeyword("LatitudeType", "Planetocentric"));
      }
      else {
        mappingGroup.addKeyword(PvlKeyword("LatitudeType", "Planetographic"));
      }

      mappingGroup.addKeyword(PvlKeyword("LongitudeDomain", "180"));
      mappingGroup.addKeyword(PvlKeyword("ProjStr", qProjStr));
      
      // Read the GeoTransform and get the elements we care about
      double padfTransform[6]{};
      dataset->GetGeoTransform(padfTransform);
      if ((abs(padfTransform[1]) - abs(padfTransform[5])) > 1e-2) {
        QString msg = "Vertical and horizontal resolution do not match";
        throw IException(IException::Io, msg, _FILEINFO_);
      }

      double dfScale;
      double dfRes;
      double upperLeftX;
      double upperLeftY;
      dfRes = padfTransform[1] * oSRS.GetLinearUnits();
      upperLeftX = padfTransform[0];
      upperLeftY = padfTransform[3];
      if (oSRS.IsProjected()) {
        const double dfDegToMeter = oSRS.GetSemiMajor() * M_PI / 180.0;
        dfScale = dfDegToMeter / dfRes;
        mappingGroup.addKeyword(PvlKeyword("PixelResolution", toString(dfRes), "meters/pixel"));
      }
      else if (oSRS.IsGeographic()) {
        dfScale = 1.0 / dfRes;
        mappingGroup.addKeyword(PvlKeyword("PixelResolution", toString(dfRes), "degrees/pixel"));
      }
      else {
        QString msg = "Gdal spatial reference is not Geographic or Projected";
        throw IException(IException::Io, msg, _FILEINFO_);
      }
      mappingGroup.addKeyword(PvlKeyword("Scale", toString(dfScale), "pixels/degree"));
      mappingGroup.addKeyword(PvlKeyword("UpperLeftCornerX", toString(upperLeftX)));
      mappingGroup.addKeyword(PvlKeyword("UpperLeftCornerY", toString(upperLeftY)));

      PvlObject &isiscube = this->findObject("IsisCube");
      if (isiscube.hasGroup("Mapping")) {
        isiscube.deleteGroup("Mapping");
      }
      isiscube.addGroup(mappingGroup);
    }
  }


  ordered_json Pvl::toJson() { 
    // needs to be a function because recursion 
    function<ordered_json(PvlObject&)> pvlobject_to_json = [&](PvlObject &pvlobj) -> ordered_json { 
      ordered_json jsonobj;
      string okey = (pvlobj.name()).toStdString();
      if (pvlobj.hasKeyword("Name")) {
        okey = (pvlobj.name()+"_"+(QString)pvlobj.findKeyword("Name")).toStdString();
      }
      jsonobj[okey] = {};
      if (pvlobj.hasKeyword("Name")) {
        jsonobj[okey]["_container_name"] = pvlobj.name().toStdString();
      }

      if (okey != "Root") {
        jsonobj[okey]["_type"] = "object";
      }
      
      for (int i=0; i < pvlobj.objects(); i++) { 
        jsonobj[okey].merge_patch(pvlobject_to_json(pvlobj.object(i)));
      }
      
      for (int i=0; i<pvlobj.groups(); i++) { 
        PvlGroup g = pvlobj.group(i);
        string gkey = (g.name()).toStdString();
        if (g.hasKeyword("Name")) {
          gkey = (g.name()+"_"+(QString)g.findKeyword("Name")).toStdString();
        }
        jsonobj[okey][gkey] = {};
        if (g.hasKeyword("Name")) {
          jsonobj[okey][gkey]["_container_name"] = g.name().toStdString();
        }
        jsonobj[okey][gkey]["_type"] = "group"; 

        // go through keywords
        for(int j =0; j<g.keywords();j++) { 
          PvlKeyword k=g[j];
          jsonobj[okey][gkey][k.name().toStdString()] = k.toJson();         
        }        
      }

      // get left over keywords
      for(int i =0; i<pvlobj.keywords();i++) { 
        PvlKeyword k=pvlobj[i]; 
        jsonobj[okey][k.name().toStdString()] = k.toJson();         
      }
      return jsonobj;
    };

    return pvlobject_to_json(*this);
  }

  /**
   * Load PVL information from a string 
   *  
   * TODO: fully document 
   */
  void Pvl::fromString(const std::string &str) {
    stringstream stm;
    stm << str;
    if(!stm) {
      QString message = "Failed to use string: " + QString::fromStdString(str) + "to create Pvl";
      throw IException(IException::Io, message, _FILEINFO_);
    }

    // Read it
    try {
      stm >> *this;
    }
    catch(IException &e) {
      QString message = "Unable to create PVL from string: " + QString::fromStdString(str);
      throw IException(e, IException::Unknown, message, _FILEINFO_);
    }
    catch(...) {
      QString message = "Unable to create PVL from string: " + QString::fromStdString(str);
      throw IException(IException::Unknown, message, _FILEINFO_);
    }
  }


  /**
   * Loads PVL information from a stream
   *
   * @param file A file containing PVL information
   *
   * @throws Isis::iException::Io
   */
  void Pvl::read(const QString &file) {
    // Expand the filename
    Isis::FileName temp(file);
    m_filename = temp.expanded();

    // Open the file
    ifstream istm;
    istm.open(std::filesystem::u8path(m_filename.toStdString()), std::ios::in | std::ios::binary);
    if(!istm) {
      QString message = Message::FileOpen(temp.expanded());
      throw IException(IException::Io, message, _FILEINFO_);
    }

    // Read it
    try {
      istm >> *this;
    }
    catch(IException &e) {
      istm.close();
      QString message = "Unable to read PVL file [" + temp.expanded() + "]";
      throw IException(e, IException::Unknown, message, _FILEINFO_);
    }
    catch(...) {
      istm.close();
      QString message = "Unable to read PVL file [" + temp.expanded() + "]";
      throw IException(IException::Unknown, message, _FILEINFO_);
    }
    istm.close();
  }


  /**
   * Opens and writes PVL information to a file and handles the end of line
   * sequence
   *
   * @param file Name of the file to create. The method will overwrite any
   *             existing file.
   *
   * @throws Isis::iException::Io
   */
  void Pvl::write(const QString &file) {
    // Expand the filename
    Isis::FileName temp(file);

    // Set up a Formatter
    bool removeFormatter = false;
    if(format() == NULL) {
      setFormat(new PvlFormat());
      removeFormatter = true;
    }

    // Open the file
    ofstream ostm;
    QString tempName(temp.expanded());
    ostm.open(std::filesystem::u8path(tempName.toStdString()), std::ios::out | std::ios::binary);
    ostm.seekp(0, std::ios::beg);
    if(!ostm) {
      QString message = Isis::Message::FileCreate(temp.expanded());
      throw IException(IException::Io, message, _FILEINFO_);
    }

    // Write the labels
    try {
      ostm << *this;
      if(terminator() != "") ostm << format()->formatEOL();
    }
    catch(IException &e) {
      ostm.close();
      QString message = "Unable to write PVL to file [" + temp.expanded() + "]";
      throw IException(e, IException::Io, message, _FILEINFO_);
    }
    catch(...) {
      ostm.close();
      QString message = "Unable to write PVL to file [" + temp.expanded() + "]";
      throw IException(IException::Io, message, _FILEINFO_);
    }

    if(removeFormatter) {
      delete format();
      setFormat(NULL);
    }

    // Close the file
    ostm.close();
  }


  /**
   * Appends PVL information to a file and handles the end of line sequence
   *
   * @param file Name of the file to append to.
   *
   * @throws Isis::iException::Io
   */
  void Pvl::append(const QString &file) {
    // Set up for opening and writing
    Isis::FileName temp(file);

    // Set up a Formatter
    bool removeFormatter = false;
    if(format() == NULL) {
      setFormat(new PvlFormat());
      removeFormatter = true;
    }

    // Open the file
    ofstream ostm;
    QString tempName(temp.expanded());
    ostm.open(std::filesystem::u8path(tempName.toStdString()), std::ios::app | std::ios::binary);
    ostm.seekp(0, std::ios::end);
    if(!ostm) {
      QString message = Message::FileOpen(temp.expanded());
      throw IException(IException::Io, message, _FILEINFO_);
    }

    // Write the labels
    try {
      ostm << *this;
      if(terminator() != "") ostm << format()->formatEOL();
    }
    catch(...) {
      ostm.close();
      QString message = "Unable to append PVL infomation to file [" +
                       temp.expanded() + "]";
      throw IException(IException::Io, message, _FILEINFO_);
    }

    if(removeFormatter) {
      delete format();
      setFormat(NULL);
    }

    // Close the file
    ostm.close();
  }


  void Pvl::setFormatTemplate(Isis::Pvl &temp) {
    if (m_formatTemplate == &temp) return;
    if (m_internalTemplate) delete static_cast<Pvl *>(m_formatTemplate);
    m_internalTemplate = false;
    Isis::PvlObject::setFormatTemplate(temp);
  }


  void Pvl::setFormatTemplate(const QString &file) {
    // Parse first. A bad filename must leave the previous template
    // intact and must not make a borrowed reference appear owned.
    auto next = std::make_unique<Pvl>(file);
    if (m_internalTemplate) delete static_cast<Pvl *>(m_formatTemplate);
    m_formatTemplate = next.release();
    m_internalTemplate = true;
  }


  /**
   * This stream will not handle the end of line sequence
   *
   * @param os
   * @param pvl
   *
   * @return ostream&
   */
  ostream &operator<<(std::ostream &os, Pvl &pvl) {
    // Set up a Formatter
    bool removeFormatter = false;
    if(pvl.format() == NULL) {
      pvl.setFormat(new PvlFormat());
      removeFormatter = true;
    }

    Isis::Pvl outTemplate;
    if(pvl.hasFormatTemplate()) outTemplate = *(Isis::Pvl *)pvl.formatTemplate();

    // Look for and process all include files and remove duplicates from the
    // format template. Include files take precedence over all other objects and
    // groups
    Isis::Pvl newTemp;
    for(int i = 0; i < outTemplate.keywords(); i++) {
      if(outTemplate[i].isNamed("Isis:PvlTemplate:File")) {
        QString filename = outTemplate[i];
        Isis::FileName file(filename);
        if(!file.fileExists()) {
          QString message = "Could not open the template file [" + filename + "]";
          throw IException(IException::Io, message, _FILEINFO_);
        }
        Isis::Pvl include(file.expanded());

        for(int j = 0; j < include.keywords(); j++) {
          if(!newTemp.hasKeyword(include[j].name()))
            newTemp.addKeyword(include[j]);
        }

        for(int j = 0; j < include.objects(); j++) {
          if(!newTemp.hasObject(include.object(j).name()))
            newTemp.addObject(include.object(j));
        }

        for(int j = 0; j < include.groups(); j++) {
          if(!newTemp.hasGroup(include.group(j).name()))
            newTemp.addGroup(include.group(j));
        }
      }
      // If it is not an include file add it in place
      else if(!newTemp.hasKeyword(outTemplate[i].name()))
        newTemp.addKeyword(outTemplate[i]);
    }

    // copy over the objects
    for(int i = 0; i < outTemplate.objects(); i++) {
      if(!newTemp.hasObject(outTemplate.object(i).name()))
        newTemp.addObject(outTemplate.object(i));
    }

    // copy over the groups
    for(int i = 0; i < outTemplate.groups(); i++) {
      if(!newTemp.hasGroup(outTemplate.group(i).name()))
        newTemp.addGroup(outTemplate.group(i));
    }

    outTemplate = newTemp;

    // Output the pvl's comments
    for(int i = 0; i < pvl.comments(); i++) {
      os << pvl.comment(i) << pvl.format()->formatEOL();
      if(i == (pvl.comments() - 1)) os << pvl.format()->formatEOL();
    }

    // Output the keywords
    if(pvl.keywords() > 0) {
      os << (Isis::PvlContainer &) pvl << pvl.format()->formatEOL();
    }

    // this number keeps track of the number of objects that have been written
    int numObjects = 0;

    // Output the objects using the format template
    for(int i = 0; i < outTemplate.objects(); i++) {
      for(int j = 0; j < pvl.objects(); j++) {
        if(outTemplate.object(i).name() != pvl.object(j).name()) continue;
        if(numObjects == 0 && pvl.keywords() > 0) os << pvl.format()->formatEOL();
        auto formatted = pvl.object(j);
        formatted.setIndent(pvl.indent());
        formatted.setFormatTemplate(outTemplate.object(i));
        formatted.setFormat(pvl.format());
        os << formatted << pvl.format()->formatEOL();
        if(++numObjects < pvl.objects()) os << pvl.format()->formatEOL();
      }
    }

    // Output the objects that were not included in the format template pvl
    for(int i = 0; i < pvl.objects(); i++) {
      if(outTemplate.hasObject(pvl.object(i).name())) continue;
      if(numObjects == 0 && pvl.keywords() > 0) os << pvl.format()->formatEOL();
      pvl.object(i).setIndent(pvl.indent());
      pvl.object(i).setFormat(pvl.format());
      os << pvl.object(i) << pvl.format()->formatEOL();
      pvl.object(i).setFormat(NULL);
      pvl.object(i).setIndent(0);
      if(++numObjects < pvl.objects()) os << pvl.format()->formatEOL();
    }

    // this number keeps track of the number of groups that have been written
    int numGroups = 0;

    // Output the groups using the format template
    for(int i = 0; i < outTemplate.groups(); i++) {
      for(int j = 0; j < pvl.groups(); j++) {
        if(outTemplate.group(i).name() != pvl.group(j).name()) continue;
        if((numGroups == 0) &&
            (pvl.objects() > 0 || pvl.keywords() > 0)) os << pvl.format()->formatEOL();
        auto formatted = pvl.group(j);
        formatted.setIndent(pvl.indent());
        formatted.setFormatTemplate(outTemplate.group(i));
        formatted.setFormat(pvl.format());
        os << formatted << pvl.format()->formatEOL();
        if(++numGroups < pvl.groups()) os << pvl.format()->formatEOL();
      }
    }

    // Output the groups that were not in the format template
    for(int i = 0; i < pvl.groups(); i++) {
      if(outTemplate.hasGroup(pvl.group(i).name())) continue;
      if((numGroups == 0) &&
          (pvl.objects() > 0 || pvl.keywords() > 0)) os << pvl.format()->formatEOL();
      pvl.group(i).setIndent(pvl.indent());
      pvl.group(i).setFormat(pvl.format());
      os << pvl.group(i) << pvl.format()->formatEOL();
      pvl.group(i).setFormat(NULL);
      pvl.group(i).setIndent(0);
      if(++numGroups < pvl.groups()) os << pvl.format()->formatEOL();
    }

    // Output the terminator
    if(pvl.terminator() != "") {
      os << pvl.terminator();
    }

    if(removeFormatter) {
      delete pvl.format();
      pvl.setFormat(NULL);
    }

    return os;
  }


  /**
   * Reads keywords from the instream and appends them to the Pvl object.
   *
   * @param is A specified instream to read from.
   * @param pvl The Pvl object to append to.
   * @throws iException Invalid PVL format specified.
   * @return Returns the entered instream after reading from it.
   */
  istream &operator>>(std::istream &is, Pvl &pvl) {
    if(!is.good()) {
      string msg = "Tried to read input stream with an error state into a Pvl";
      throw IException(IException::Programmer, msg, _FILEINFO_);
    }

    try {
      PvlKeyword termination("End");

      PvlKeyword errorKeywords[] = {
        PvlKeyword("EndGroup"),
        PvlKeyword("EndObject")
      };

      PvlKeyword readKeyword;
      istream::pos_type beforeKeywordPos = is.tellg();

      is >> readKeyword;

      while(readKeyword != termination) {
        for(unsigned int errorKey = 0;
            errorKey < sizeof(errorKeywords) / sizeof(PvlKeyword);
            errorKey++) {
          if(readKeyword == errorKeywords[errorKey]) {
            is.seekg(beforeKeywordPos, ios::beg);

            QString msg = "Unexpected [";
            msg += readKeyword.name();
            msg += "] in PVL Object [ROOT]";
            throw IException(IException::Unknown, msg, _FILEINFO_);
          }
        }

        if(readKeyword == PvlKeyword("Group")) {
          is.seekg(beforeKeywordPos);
          PvlGroup newGroup;
          is >> newGroup;
          pvl.addGroup(newGroup);
        }
        else if(readKeyword == PvlKeyword("Object")) {
          is.seekg(beforeKeywordPos);
          PvlObject newObject;
          is >> newObject;
          pvl.addObject(newObject);
        }
        else {
          pvl.addKeyword(readKeyword);
        }

        readKeyword = PvlKeyword();
        beforeKeywordPos = is.tellg();

        // non-whitespace non-ascii says we're done
        if(is.good() && (is.peek() < 32 || is.peek() > 126)) {
          // fake eof (binary data)
          break;
        }

        if(is.good()) {
          is >> readKeyword;
        }
        else {
          // eof
          break;
        }
      }

      return is;
    }
    catch(IException &e) {
      if(is.eof() && !is.bad()) {
        is.clear();
        is.unget();
      }

      istream::pos_type errorPos = is.tellg();
      if((int)errorPos == -1) throw;

      is.seekg(0, ios::beg);
      long lineNumber = 1;

      if((int)is.tellg() == -1) throw;

      while(is.good() && is.tellg() < errorPos) {
        char next = is.get();

        if(!isprint(next) && !isspace(next)) {
          is.seekg(errorPos, ios::beg);
        }
        else if(next == '\n') {
          lineNumber ++;
        }
      }

      string msg;
      if(lineNumber > 0) {
        msg = "Error in PVL file on line [";
        msg += IString((Isis::BigInt)lineNumber);
        msg += "]";
      }

      throw IException(e, IException::Unknown, msg, _FILEINFO_);
    }
  }


  //! This is an assignment operator
  const Pvl &Pvl::operator=(const Pvl &other) {
    if (this == &other) return *this;
    std::unique_ptr<Pvl> next;
    if (other.m_internalTemplate)
      next = std::make_unique<Pvl>(*static_cast<const Pvl *>(other.m_formatTemplate));
    auto *previous = m_formatTemplate;
    const bool owned = m_internalTemplate;
    try {
      PvlObject::operator=(other);
      m_terminator = other.m_terminator;
    }
    catch (...) {
      m_formatTemplate = previous;
      throw;
    }
    if (next) m_formatTemplate = next.release();
    // A borrower may reference our own template. Reusing that pointer
    // must not either delete it or lose its only owner.
    m_internalTemplate = other.m_internalTemplate || (owned && previous == m_formatTemplate);
    if (owned && previous != m_formatTemplate) delete static_cast<Pvl *>(previous);

    return *this;
  }


  /**
   * Validate a Pvl, comparing against corresponding Template Pvl
   * It validates all the Objects, Groups and Keywords
   *
   * @author Sharmila Prasad (9/22/2010)
   *
   * @param pPvl - User Pvl to be validated
   * @param pPvlResults - Contains the unvalidated Pvl
   */
  void Pvl::validatePvl(const Pvl & pPvl, Pvl & pPvlResults)
  {
    pPvlResults=Pvl(pPvl);

    // Validate Objects
    int iTmplObjSize = objects();

    for(int i=0; i<iTmplObjSize; i++) {
      PvlObject & pvlTmplObj = object(i);

      QString sObjName = pvlTmplObj.name();
      bool bObjFound = false;

      // Pvl contains the Object Name
      if(pPvl.hasObject(sObjName)) {
        PvlObject & pvlObj = pPvlResults.findObject(sObjName);
        pvlTmplObj.validateObject(pvlObj);
        if(pvlObj.objects()==0 && pvlObj.groups()==0 && pvlObj.keywords()==0) {
          pPvlResults.deleteObject(sObjName);
        }
        bObjFound = true;
      }
      else {
        QString sOption = sObjName + "__Required";
        bObjFound = true; // optional is the default
        if(pvlTmplObj.hasKeyword(sOption)) {
          PvlKeyword pvlKeyOption = pvlTmplObj.findKeyword(sOption);
          if(pvlKeyOption[0] == "true") { // Required is true
            bObjFound = false;
          }
        }
      }
      if (bObjFound == false) {
        QString sErrMsg = "Object \"" + sObjName + "\" Not Found in the Template File\n";
        throw IException(IException::User, sErrMsg, _FILEINFO_);
      }
    }

    // Validate Groups
    int iTmplGrpSize = groups();
    for(int i=0; i<iTmplGrpSize; i++) {
      PvlGroup & pvlTmplGrp = group(i);

      QString sGrpName  = pvlTmplGrp.name();
      bool bGrpFound = false;

      // Pvl contains the Object Name
      if(pPvl.hasGroup(sGrpName)) {
        PvlGroup & pvlGrp = pPvlResults.findGroup(sGrpName);
        pvlTmplGrp.validateGroup(pvlGrp);
        if(pvlGrp.keywords()==0) {
          pPvlResults.deleteGroup(sGrpName);
        }
        bGrpFound = true;
      }
      else {
        bGrpFound = true;
        QString sOption = sGrpName + "__Required";
        if(pvlTmplGrp.hasKeyword(sOption)) {
          PvlKeyword pvlKeyOption = pvlTmplGrp.findKeyword(sOption);
          if(pvlKeyOption[0] == "true") { // Required is true
            bGrpFound = false;
          }
        }
      }
      if (bGrpFound == false) {
        QString sErrMsg = "Group \"" + sGrpName + "\" Not Found in the Template File\n";
        throw IException(IException::User, sErrMsg, _FILEINFO_);
      }
    }

    // Validate all the Keywords
    validateAllKeywords((PvlContainer &)pPvlResults);
  }

} //end namespace isis
