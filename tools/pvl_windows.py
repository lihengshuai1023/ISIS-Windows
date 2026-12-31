"""Windows-native Unicode arguments, error text and GDAL label ownership."""
def adapt(f,s,block):
    if f in ('Pvl.h','Pvl.cpp','PvlObject.cpp'):
        from pvl_lifetime import adapt as lifetime
        s=lifetime(f,s)
    if f=='PvlKeyword.cpp':
        # QString's implicit const char* constructor decodes UTF-8. Keep the
        # same encoding and allocate by bytes, including for non-BMP names.
        # Compile the same whitespace rule once per worker for large nets.
        assert s.count('QByteArray finalAscii = final.toLatin1();')==1
        s='#include <cstring>\n'+s
        old=r'if (final.contains(QRegularExpression("\\s"))) {'
        assert s.count(old)==1
        s=s.replace(old,r'''static thread_local const QRegularExpression whitespace("\\s");
    if (final.contains(whitespace)) {''')
        s=block(s,'      QByteArray finalAscii = final.toLatin1();','\n    }',
          '''      const QByteArray bytes = final.toUtf8();
      m_name = new char[bytes.size() + 1];
      std::memcpy(m_name, bytes.constData(), bytes.size() + 1);''')
        s=s.replace('QRegularExpression regex("^,");','static thread_local const QRegularExpression regex("^,");')
    if f=='IException.cpp':
        s='#include <cstring>\n'+s
        s=s.replace('errorString.toLatin1().data()','errorString.toUtf8().constData()')
        s=block(s,'    QString whatStr = toString();','\n    return result;',
          '''    const QByteArray utf8 = toString().toUtf8();
    char *result = new char[utf8.size() + 1];
    std::memcpy(result, utf8.constData(), utf8.size() + 1);
''')
    if f=='Pvl.cpp':
        # Bindings can be used before any Application or Cube is constructed.
        # Close even if an invalid raster, projection or metadata throws.
        s='#include <memory>\n'+s
        old='    GDALDataset *dataset = GDALDataset::FromHandle(GDALOpen(dataFilename.expanded().toStdString().c_str(), GA_ReadOnly));'
        assert s.count(old)==1 and s.count('GDALClose(dataset);')==1
        s=s.replace(old,'''    if (GetGDALDriverManager()->GetDriverCount() == 0) GDALAllRegister();
    GDALDatasetUniquePtr dataset(GDALDataset::FromHandle(
        GDALOpen(dataFilename.expanded().toStdString().c_str(), GA_ReadOnly)));''')
        s=s.replace('    GDALClose(dataset);\n','')
        s=s.replace('      GDALRasterBand *band = dataset->GetRasterBand(1);',
            '''      GDALRasterBand *band = dataset->GetRasterBand(1);
      if (!band) throw IException(IException::Io, "Dataset has no raster band", _FILEINFO_);''')
        s=block(s,'      char ** projStr = new char*[1];','      PvlGroup mappingGroup("Mapping");',
            '''      const OGRSpatialReference &oSRS = *dataset->GetSpatialRef();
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

''')
        s=s.replace('double *padfTransform = new double[6];','double padfTransform[6]{};')
        s=s.replace('        delete[] padfTransform;\n','').replace('      delete[] padfTransform;\n','')
    return s
