  // Supplement the upstream line-at-a-time checks with a single write
  // spanning two bands and an update open that must preserve both masks.
  const QString testPath = tempDir.path() + "/band-masks.tiff";
  Cube multi;
  multi.setDimensions(3, 2, 2);
  multi.setPixelType(Real);
  multi.setFormat(Cube::GTiff);
  multi.create(testPath);
  Brick both(3, 2, 2, Real);
  both.SetBasePosition(1, 1, 1);
  for (int i = 0; i < both.size(); ++i) both[i] = (i == 1 || i == 10) ? NULL8 : 10 + i;
  multi.write(both);
  multi.close();
  multi.open(testPath, "rw");
  Brick padded(5, 4, 2, Real);
  padded.SetBasePosition(0, 0, 1);
  multi.read(padded);
  for (int i = 0; i < padded.size(); ++i) {
    int x = i % 5 - 1, y = i % 20 / 5 - 1;
    ASSERT_EQ(padded[i], (x < 0 || x >= 3 || y < 0 || y >= 2) ? NULL8
                         : both[(i / 20) * 6 + 3*y + x]) << i;
  }
  multi.close();
  GDALDatasetUniquePtr masks(GDALDataset::FromHandle(GDALOpen(testPath.toStdString().c_str(), GA_ReadOnly)));
  ASSERT_TRUE(masks);
  for (int b = 0; b < 2; ++b) {
    unsigned char values[6]{};
    auto *valid = masks->GetRasterBand(b+1)->GetMaskBand();
    ASSERT_TRUE(valid);
    ASSERT_EQ(CE_None, valid->RasterIO(GF_Read, 0, 0, 3, 2, values, 3, 2, GDT_Byte, 0, 0));
    for (int i = 0; i < 6; ++i) EXPECT_EQ(values[i], both[b*6+i] == NULL8 ? 0 : 255);
  }
