#include <algorithm>
#include <vector>
#include "GdalIoHandler.h"

#include "Brick.h"
#include "Buffer.h"
#include "CubeCachingAlgorithm.h"
#include "IException.h"
#include "Pvl.h"
#include "PvlObject.h"
#include "SpecialPixel.h"

#include <QList>
#include <QMutex>
#include <QString>

#include <iostream>

using namespace std;

namespace Isis {
  GdalIoHandler::GdalIoHandler(QString &dataFilePath, const QList<int> *virtualBandList, GDALDataType pixelType, GDALAccess eAccess) : 
                 ImageIoHandler(virtualBandList) {
    m_geodataSetPath = dataFilePath.toUtf8().constData();
    m_geodataSet = GDALDataset::FromHandle(GDALOpen(m_geodataSetPath.c_str(), eAccess));
    m_datasetOwner = true;
    m_pixelType = pixelType;
    init();
  }

  GdalIoHandler::GdalIoHandler(GDALDataset *geodataSet, const QList<int> *virtualBandList, GDALDataType pixelType) : 
                 ImageIoHandler(virtualBandList) {
    m_geodataSet = geodataSet;
    if (!m_geodataSet) {
      QString msg = "Constructing GdalIoHandler failed. Null geodataSet pointer passed";
      throw IException(IException::Programmer, msg, _FILEINFO_);
    }
    m_datasetOwner = false;
    m_pixelType = pixelType;
    init();
  }

  void GdalIoHandler::init() {
    if (!m_geodataSet || !m_geodataSet->GetRasterCount())
      throw IException(IException::Io, "No readable GDAL raster bands", _FILEINFO_);
    m_samples = m_geodataSet->GetRasterXSize();
    m_lines = m_geodataSet->GetRasterYSize();
    m_bands = m_geodataSet->GetRasterCount();

    m_driverName = std::string(m_geodataSet->GetDriverName());

    GDALRasterBand *band = m_geodataSet->GetRasterBand(1);
    m_offset = band->GetOffset();
    m_scale = band->GetScale();

    int hasNoData = FALSE;
    m_gdalNoDataValue = band->GetNoDataValue(&hasNoData);
    if (!hasNoData) m_gdalNoDataValue = std::numeric_limits<double>::quiet_NaN();
  }

  GdalIoHandler::~GdalIoHandler() {
    clearCache();
    if (m_geodataSet && m_datasetOwner) GDALClose(m_geodataSet);
  }

  // Transfer the actual intersection with a single tightly packed plane.
  // The user's buffer can span several bands, contain padding outside the
  // image, or use a different raw pixel type from that of the GDAL driver.
  void GdalIoHandler::read(Buffer &buffer) const {
    buffer = NULL8;
    const int x = buffer.Sample() - 1, y = buffer.Line() - 1;
    const int left = std::max(0, x), top = std::max(0, y);
    const int width = std::min(m_samples, x + buffer.SampleDimension()) - left;
    const int height = std::min(m_lines, y + buffer.LineDimension()) - top;
    if (width <= 0 || height <= 0) return;
    Brick plane(width, height, 1, GdalPixelToIsis(m_pixelType), false);
    for (int b = 0; b < buffer.BandDimension(); ++b) {
      const int logical = buffer.Band() + b;
      if (logical < 1 || logical > (m_virtualBands ? m_virtualBands->size() : m_bands)) continue;
      const int physical = m_virtualBands ? m_virtualBands->at(logical - 1) : logical;
      GDALRasterBand *band = m_geodataSet->GetRasterBand(physical);
      if (!band || band->RasterIO(GF_Read, left, top, width, height, plane.RawBuffer(),
                                  width, height, m_pixelType, 0, 0) >= CE_Failure)
        throw IException(IException::Io, "Unable to read GDAL raster band", _FILEINFO_);
      for (int i = 0; i < plane.size(); ++i)
        readPixelType(plane.DoubleBuffer(), plane.RawBuffer(), i);
      for (int line = 0; line < height; ++line) {
        const size_t offset = (size_t(b)*buffer.LineDimension() + top-y + line)
                              *buffer.SampleDimension() + left-x;
        std::copy_n(plane.DoubleBuffer() + size_t(line)*width, width, buffer.DoubleBuffer() + offset);
      }
    }
  }

  void GdalIoHandler::write(const Buffer &buffer) {
    const int x = buffer.Sample() - 1, y = buffer.Line() - 1;
    const int left = std::max(0, x), top = std::max(0, y);
    const int width = std::min(m_samples, x + buffer.SampleDimension()) - left;
    const int height = std::min(m_lines, y + buffer.LineDimension()) - top;
    if (width <= 0 || height <= 0) return;
    Brick plane(width, height, 1, GdalPixelToIsis(m_pixelType), false);
    std::vector<unsigned char> mask(plane.size());
    for (int b = 0; b < buffer.BandDimension(); ++b) {
      const int logical = buffer.Band() + b;
      if (logical < 1 || logical > (m_virtualBands ? m_virtualBands->size() : m_bands)) continue;
      const int physical = m_virtualBands ? m_virtualBands->at(logical - 1) : logical;
      GDALRasterBand *band = m_geodataSet->GetRasterBand(physical);
      if (!band) throw IException(IException::Io, "Invalid GDAL output band", _FILEINFO_);
      for (int line = 0; line < height; ++line) {
        const size_t offset = (size_t(b)*buffer.LineDimension() + top-y + line)
                              *buffer.SampleDimension() + left-x;
        std::copy_n(buffer.DoubleBuffer() + offset, width, plane.DoubleBuffer() + size_t(line)*width);
      }
      for (int i = 0; i < plane.size(); ++i)
        mask[i] = writePixelType(plane.DoubleBuffer(), plane.RawBuffer(), i) ? 0 : 255;
      if (band->RasterIO(GF_Write, left, top, width, height, plane.RawBuffer(),
                         width, height, m_pixelType, 0, 0) >= CE_Failure)
        throw IException(IException::Io, "Unable to write GDAL raster band", _FILEINFO_);
      if (m_driverName == "ISIS3") continue;
      // Do not overwrite an implicit nodata mask, an alpha channel or a
      // shared validity mask with the values from the last individual band.
      const int flags = band->GetMaskFlags();
      if (flags & (GMF_NODATA | GMF_ALL_VALID | GMF_ALPHA)) continue;
      if ((flags & GMF_PER_DATASET) && m_bands > 1) continue;
      auto *valid = band->GetMaskBand();
      if (!valid || valid->RasterIO(GF_Write, left, top, width, height, mask.data(),
                                    width, height, GDT_Byte, 0, 0) >= CE_Failure)
        throw IException(IException::Io, "Unable to write GDAL validity mask", _FILEINFO_);
    }
  }


  BigInt GdalIoHandler::getDataSize() const {
    return 0;
  }
  /**
   * Function to update the labels with a Pvl object
   *
   * @param labels Pvl object to update with
   */
  void GdalIoHandler::updateLabels(Pvl &labels) {
    PvlObject &core = labels.findObject("IsisCube").findObject("Core");
    core.addKeyword(PvlKeyword("Format", "GTiff"), PvlContainer::Replace);
  }

  void GdalIoHandler::readPixelType(double *doubleBuff, void *rawBuff, int idx) const {
    double &bufferVal = doubleBuff[idx];
    
    if (m_pixelType == GDT_Float64) {
      bufferVal = ((double *)rawBuff)[idx];
      if (bufferVal == m_gdalNoDataValue) {
        bufferVal = NULL8;
      }
    }
    
    else if(m_pixelType == GDT_Float32) {
      float raw = ((float *)rawBuff)[idx];
      // if(m_byteSwapper)
      //   raw = m_byteSwapper->Float(&raw);
      if (raw == (float) m_gdalNoDataValue) {
        raw = NULL4;
      }

      if(raw >= VALID_MIN4) {
        bufferVal = (double) raw * m_scale + m_offset;
      }
      else {
        if(raw == NULL4)
          bufferVal = NULL8;
        else if(raw == LOW_INSTR_SAT4)
          bufferVal = LOW_INSTR_SAT8;
        else if(raw == LOW_REPR_SAT4)
          bufferVal = LOW_REPR_SAT8;
        else if(raw == HIGH_INSTR_SAT4)
          bufferVal = HIGH_INSTR_SAT8;
        else if(raw == HIGH_REPR_SAT4)
          bufferVal = HIGH_REPR_SAT8;
        else
          bufferVal = LOW_REPR_SAT8;
      }

      ((float *)rawBuff)[idx] = raw;
    }

    else if(m_pixelType == GDT_Int32) {
      int raw = ((int *)rawBuff)[idx];
      // if(m_byteSwapper)
      //   raw = m_byteSwapper->Uint32_t(&raw);
      if (double(raw) == m_gdalNoDataValue) {
        raw = NULLI4;
      }

      if(raw >= VALID_MINI4) {
        bufferVal = (double) raw * m_scale + m_offset;
      }
      else {
        if (raw == NULLI4)
          bufferVal = NULL8;
        else if (raw == LOW_INSTR_SATI4)
          bufferVal = LOW_INSTR_SAT8;
        else if (raw == LOW_REPR_SATI4)
          bufferVal = LOW_REPR_SAT8;
        else if (raw == HIGH_INSTR_SATI4)
          bufferVal = HIGH_INSTR_SAT8;
        else if (raw == HIGH_REPR_SATI4)
          bufferVal = HIGH_REPR_SAT8;
        else
          bufferVal = LOW_REPR_SAT8;
      }
      ((int *)rawBuff)[idx] = raw;
    }

    else if(m_pixelType == GDT_UInt32) {
      unsigned int raw = ((unsigned int *)rawBuff)[idx];
      // if(m_byteSwapper)
      //   raw = m_byteSwapper->Uint32_t(&raw);
      if (double(raw) == m_gdalNoDataValue) {
        raw = NULLUI4;
      }

      if(raw >= VALID_MINUI4) {
        bufferVal = (double) raw * m_scale + m_offset;
        if (raw >= VALID_MAXUI4) {
          if(raw == HIGH_INSTR_SATUI4)
            bufferVal = HIGH_INSTR_SAT8;
          else if(raw == HIGH_REPR_SATUI4)
            bufferVal = HIGH_REPR_SAT8;
          else
            bufferVal = HIGH_REPR_SAT8;
        }
      }
      else {
        if(raw == NULLUI4)
          bufferVal = NULL8;
        else if(raw == LOW_INSTR_SATUI4)
          bufferVal = LOW_INSTR_SAT8;
        else if(raw == LOW_REPR_SATUI4)
          bufferVal = LOW_REPR_SAT8;
        else
          bufferVal = LOW_REPR_SAT8;
      }
      ((unsigned int *)rawBuff)[idx] = raw;
    }

    else if(m_pixelType == GDT_Int16) {
      short raw = ((short *)rawBuff)[idx];
      // if(m_byteSwapper)
      //   raw = m_byteSwapper->ShortInt(&raw);
      if (double(raw) == m_gdalNoDataValue) {
        raw = NULL2;
      }

      if(raw >= VALID_MIN2) {
        bufferVal = (double) raw * m_scale + m_offset;
      }
      else {
        if(raw == NULL2)
          bufferVal = NULL8;
        else if(raw == LOW_INSTR_SAT2)
          bufferVal = LOW_INSTR_SAT8;
        else if(raw == LOW_REPR_SAT2)
          bufferVal = LOW_REPR_SAT8;
        else if(raw == HIGH_INSTR_SAT2)
          bufferVal = HIGH_INSTR_SAT8;
        else if(raw == HIGH_REPR_SAT2)
          bufferVal = HIGH_REPR_SAT8;
        else
          bufferVal = LOW_REPR_SAT8;
      }

      ((short *)rawBuff)[idx] = raw;
    }

    else if(m_pixelType == GDT_UInt16) {
      unsigned short raw = ((unsigned short *)rawBuff)[idx];
      // if(m_byteSwapper)
      //   raw = m_byteSwapper->UnsignedShortInt(&raw);
      if (double(raw) == m_gdalNoDataValue) {
        raw = NULLU2;
      }

      if(raw >= VALID_MINU2) {
        bufferVal = (double) raw * m_scale + m_offset;
        if (raw > VALID_MAXU2) {
          if(raw == HIGH_INSTR_SATU2)
            bufferVal = HIGH_INSTR_SAT8;
          else if(raw == HIGH_REPR_SATU2)
            bufferVal = HIGH_REPR_SAT8;
          else
            bufferVal = HIGH_REPR_SAT8;
        }
      }
      else {
        if(raw == NULLU2)
          bufferVal = NULL8;
        else if(raw == LOW_INSTR_SATU2)
          bufferVal = LOW_INSTR_SAT8;
        else if(raw == LOW_REPR_SATU2)
          bufferVal = LOW_REPR_SAT8;
        else
          bufferVal = LOW_REPR_SAT8;
      }
      ((unsigned short *)rawBuff)[idx] = raw;
    }

    else if(m_pixelType == GDT_Int8) {
      signed char raw = ((signed char *)rawBuff)[idx];
      if (double(raw) == m_gdalNoDataValue) {
        raw = NULLS1;
      }

      if(raw == NULLS1) {
        bufferVal = NULL8;
      }
      else if(raw == HIGH_REPR_SATS1) {
        bufferVal = HIGH_REPR_SAT8;
      }
      else {
        bufferVal = (double) raw * m_scale + m_offset;
      }

      ((signed char *)rawBuff)[idx] = raw;
    }
    
    else if(m_pixelType == GDT_Byte) {
      unsigned char raw = ((unsigned char *)rawBuff)[idx];
      if (double(raw) == m_gdalNoDataValue) {
        raw = NULL1;
      }

      if(raw == NULL1) {
        bufferVal = NULL8;
      }
      else if(raw == HIGH_REPR_SAT1) {
        bufferVal = HIGH_REPR_SAT8;
      }
      else {
        bufferVal = (double) raw * m_scale + m_offset;
      }

      ((unsigned char *)rawBuff)[idx] = raw;
    }
  }

  bool GdalIoHandler::writePixelType(double *doubleBuff, void *rawBuff, int idx) const {
    double bufferVal = doubleBuff[idx];
    bool isSpecial = false;
    if (m_pixelType == GDT_Float64) {
      ((double *)rawBuff)[idx] = bufferVal;
    }
    
    else if(m_pixelType == GDT_Float32) {
      float raw = 0;

      if(bufferVal >= VALID_MIN8) {
        double filePixelValueDbl = (bufferVal - m_offset) /
            m_scale;

        if(filePixelValueDbl < (double) VALID_MIN4) {
          raw = LOW_REPR_SAT4;
          isSpecial = true;
        }
        else if(filePixelValueDbl > (double) VALID_MAX4) {
          raw = HIGH_REPR_SAT4;
          isSpecial = true;
        }
        else {
          raw = (float) filePixelValueDbl;
        }
      }
      else {
        if(bufferVal == NULL8) {
          raw = NULL4;
          isSpecial = true;
        }
        else if(bufferVal == LOW_INSTR_SAT8) {
          raw = LOW_INSTR_SAT4;
          isSpecial = true;
        }
        else if(bufferVal == LOW_REPR_SAT8) {
          raw = LOW_REPR_SAT4;
          isSpecial = true;
        }
        else if(bufferVal == HIGH_INSTR_SAT8) {
          raw = HIGH_INSTR_SAT4;
          isSpecial = true;
        }
        else if(bufferVal == HIGH_REPR_SAT8) {
          raw = HIGH_REPR_SAT4;
          isSpecial = true;
        }
        else {
          raw = LOW_REPR_SAT4;
          isSpecial = true;
        }
      }
      ((float *)rawBuff)[idx] = raw;
    }

    else if(m_pixelType == GDT_Int32) {
      int raw;

      if(bufferVal >= VALID_MINI4) {
        double filePixelValueDbl = (bufferVal - m_offset) /
            m_scale;
        if(filePixelValueDbl < VALID_MINI4 - 0.5) {
          raw = LOW_REPR_SATI4;
          isSpecial = true;
        }
        if(filePixelValueDbl > VALID_MAXI4) {
          raw = HIGH_REPR_SATI4;
          isSpecial = true;
        }
        else {
          int filePixelValue = (int)round(filePixelValueDbl);

          if(filePixelValue < VALID_MINI4) {
            raw = LOW_REPR_SATI4;
            isSpecial = true;
          }
          else if(filePixelValue > VALID_MAXI4) {
            raw = HIGH_REPR_SATI4;
            isSpecial = true;
          }
          else {
            raw = filePixelValue;
          }
        }
      }
      else {
        if(bufferVal == NULL8) {
          raw = NULLI4;
          isSpecial = true;
        }
        else if(bufferVal == LOW_INSTR_SAT8) {
          raw = LOW_INSTR_SATI4;
          isSpecial = true;
        }
        else if(bufferVal == LOW_REPR_SAT8) {
          raw = LOW_REPR_SATI4;
          isSpecial = true;
        }
        else if(bufferVal == HIGH_INSTR_SAT8) {
          raw = HIGH_INSTR_SATI4;
          isSpecial = true;
        }
        else if(bufferVal == HIGH_REPR_SAT8) {
          raw = HIGH_REPR_SATI4;
          isSpecial = true;
        }
        else {
          raw = LOW_REPR_SATI4;
          isSpecial = true;
        }
      }
      ((int *)rawBuff)[idx] = raw;
    }

    else if(m_pixelType == GDT_UInt32) {
      unsigned int raw;

      if(bufferVal >= VALID_MINUI4) {
        double filePixelValueDbl = (bufferVal - m_offset) /
            m_scale;
        if(filePixelValueDbl < VALID_MINUI4 - 0.5) {
          raw = LOW_REPR_SATUI4;
          isSpecial = true;
        }
        if(filePixelValueDbl > VALID_MAXUI4) {
          raw = HIGH_REPR_SATUI4;
          isSpecial = true;
        }
        else {
          unsigned int filePixelValue = (unsigned int)round(filePixelValueDbl);

          if(filePixelValue < VALID_MINUI4) {
            raw = LOW_REPR_SATUI4;
            isSpecial = true;
          }
          else if(filePixelValue > VALID_MAXUI4) {
            raw = HIGH_REPR_SATUI4;
            isSpecial = true;
          }
          else {
            raw = filePixelValue;
          }
        }
      }
      else {
        if(bufferVal == NULL8) {
          raw = NULLUI4;
          isSpecial = true;
        }
        else if(bufferVal == LOW_INSTR_SAT8) {
          raw = LOW_INSTR_SATUI4;
          isSpecial = true;
        }
        else if(bufferVal == LOW_REPR_SAT8) {
          raw = LOW_REPR_SATUI4;
          isSpecial = true;
        }
        else if(bufferVal == HIGH_INSTR_SAT8) {
          raw = HIGH_INSTR_SATUI4;
          isSpecial = true;
        }
        else if(bufferVal == HIGH_REPR_SAT8) {
          raw = HIGH_REPR_SATUI4;
          isSpecial = true;
        }
        else {
          raw = LOW_REPR_SATUI4;
          isSpecial = true;
        }
      }
      ((unsigned int *)rawBuff)[idx] = raw;
    }

    else if(m_pixelType == GDT_Int16) {
      short raw;

      if(bufferVal >= VALID_MIN8) {
        double filePixelValueDbl = (bufferVal - m_offset) /
            m_scale;
        if(filePixelValueDbl < VALID_MIN2 - 0.5) {
          raw = LOW_REPR_SAT2;
          isSpecial = true;
        }
        if(filePixelValueDbl > VALID_MAX2 + 0.5) {
          raw = HIGH_REPR_SAT2;
          isSpecial = true;
        }
        else {
          int filePixelValue = (int)round(filePixelValueDbl);

          if(filePixelValue < VALID_MIN2) {
            raw = LOW_REPR_SAT2;
            isSpecial = true;
          }
          else if(filePixelValue > VALID_MAX2) {
            raw = HIGH_REPR_SAT2;
            isSpecial = true;
          }
          else {
            raw = filePixelValue;
          }
        }
      }
      else {
        if(bufferVal == NULL8) {
          raw = NULL2;
          isSpecial = true;
        }
        else if(bufferVal == LOW_INSTR_SAT8) {
          raw = LOW_INSTR_SAT2;
          isSpecial = true;
        }
        else if(bufferVal == LOW_REPR_SAT8) {
          raw = LOW_REPR_SAT2;
          isSpecial = true;
        }
        else if(bufferVal == HIGH_INSTR_SAT8) {
          raw = HIGH_INSTR_SAT2;
          isSpecial = true;
        }
        else if(bufferVal == HIGH_REPR_SAT8) {
          raw = HIGH_REPR_SAT2;
          isSpecial = true;
        }
        else {
          raw = LOW_REPR_SAT2;
          isSpecial = true;
        }
      }
      ((short *)rawBuff)[idx] = raw;
    }

    else if(m_pixelType == GDT_UInt16) {
      unsigned short raw;

      if(bufferVal >= VALID_MIN8) {
        double filePixelValueDbl = (bufferVal - m_offset) /
            m_scale;
        if(filePixelValueDbl < VALID_MINU2 - 0.5) {
          raw = LOW_REPR_SATU2;
          isSpecial = true;
        }
        if(filePixelValueDbl > VALID_MAXU2 + 0.5) {
          raw = HIGH_REPR_SATU2;
          isSpecial = true;
        }
        else {
          int filePixelValue = (int)round(filePixelValueDbl);

          if(filePixelValue < VALID_MINU2) {
            raw = LOW_REPR_SATU2;
            isSpecial = true;
          }
          else if(filePixelValue > VALID_MAXU2) {
            raw = HIGH_REPR_SATU2;
            isSpecial = true;
          }
          else {
            raw = filePixelValue;
          }
        }
      }
      else {
        if(bufferVal == NULL8) {
          raw = NULLU2;
          isSpecial = true;
        }
        else if(bufferVal == LOW_INSTR_SAT8) {
          raw = LOW_INSTR_SATU2;
          isSpecial = true;
        }
        else if(bufferVal == LOW_REPR_SAT8) {
          raw = LOW_REPR_SATU2;
          isSpecial = true;
        }
        else if(bufferVal == HIGH_INSTR_SAT8) {
          raw = HIGH_INSTR_SATU2;
          isSpecial = true;
        }
        else if(bufferVal == HIGH_REPR_SAT8) {
          raw = HIGH_REPR_SATU2;
          isSpecial = true;
        }
        else {
          raw = LOW_REPR_SATU2;
          isSpecial = true;
        }
      }
      ((unsigned short *)rawBuff)[idx] = raw;
    }

    else if(m_pixelType == GDT_Int8) {
     signed char raw;

      if(bufferVal >= VALID_MIN8) {
        double filePixelValueDbl = (bufferVal - m_offset) /
            m_scale;
        if(filePixelValueDbl < VALID_MINS1 - 0.5) {
          raw = LOW_REPR_SATS1;
          isSpecial = true;
        }
        else if(filePixelValueDbl > VALID_MAXS1 + 0.5) {
          raw = HIGH_REPR_SATS1;
          isSpecial = true;
        }
        else {
          int filePixelValue = (int)(filePixelValueDbl + 0.5);
          if(filePixelValue < VALID_MINS1) {
            raw = LOW_REPR_SATS1;
            isSpecial = true;
          }
          else if(filePixelValue > VALID_MAXS1) {
            raw = HIGH_REPR_SATS1;
            isSpecial = true;
          }
          else {
            raw = (signed char)(filePixelValue);
          }
        }
      }
      else {
        if(bufferVal == NULL8) {
          raw = NULLS1;
          isSpecial = true;
        }
        else if(bufferVal == LOW_INSTR_SAT8) {
          raw = LOW_INSTR_SATS1;
          isSpecial = true;
        }
        else if(bufferVal == LOW_REPR_SAT8) {
          raw = LOW_REPR_SATS1;
          isSpecial = true;
        }
        else if(bufferVal == HIGH_INSTR_SAT8) {
          raw = HIGH_INSTR_SATS1;
          isSpecial = true;
        }
        else if(bufferVal == HIGH_REPR_SAT8) {
          raw = HIGH_REPR_SATS1;
          isSpecial = true;
        }
        else {
          raw = LOW_REPR_SATS1;
          isSpecial = true;
        }
      }
      ((signed char *)rawBuff)[idx] = raw;
    }

    else if(m_pixelType == GDT_Byte) {
      unsigned char raw;

      if(bufferVal >= VALID_MIN8) {
        double filePixelValueDbl = (bufferVal - m_offset) /
            m_scale;
        if(filePixelValueDbl < VALID_MIN1 - 0.5) {
          raw = LOW_REPR_SAT1;
          isSpecial = true;
        }
        else if(filePixelValueDbl > VALID_MAX1 + 0.5) {
          raw = HIGH_REPR_SAT1;
          isSpecial = true;
        }
        else {
          int filePixelValue = (int)(filePixelValueDbl + 0.5);
          if(filePixelValue < VALID_MIN1) {
            raw = LOW_REPR_SAT1;
            isSpecial = true;
          }
          else if(filePixelValue > VALID_MAX1) {
            raw = HIGH_REPR_SAT1;
            isSpecial = true;
          }
          else {
            raw = (unsigned char)(filePixelValue);
          }
        }
      }
      else {
        if(bufferVal == NULL8) {
          raw = NULL1;
          isSpecial = true;
        }
        else if(bufferVal == LOW_INSTR_SAT8) {
          raw = LOW_INSTR_SAT1;
          isSpecial = true;
        }
        else if(bufferVal == LOW_REPR_SAT8) {
          raw = LOW_REPR_SAT1;
          isSpecial = true;
        }
        else if(bufferVal == HIGH_INSTR_SAT8) {
          raw = HIGH_INSTR_SAT1;
          isSpecial = true;
        }
        else if(bufferVal == HIGH_REPR_SAT8) {
          raw = HIGH_REPR_SAT1;
          isSpecial = true;
        }
        else {
          raw = LOW_REPR_SAT1;
          isSpecial = true;
        }
      }
      ((unsigned char *)rawBuff)[idx] = raw;
    }
    return isSpecial;
  }
}