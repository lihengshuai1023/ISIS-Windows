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

