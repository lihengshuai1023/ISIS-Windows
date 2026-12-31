// Additional tests for the port. Never linked into ISIS applications.
// Keep the complete, original upstream test binary for historical comparisons.
#pragma once
#include <array>
#include <cmath>
#include <vector>
#include <QCryptographicHash>
#include <gtest/gtest.h>
#include "Camera.h"
#include "Cube.h"
#include "Distance.h"
#include "LineManager.h"
#include "Pixel.h"
#include "ShapeModel.h"
#include "Target.h"

namespace ScienceChecks {
// Calculate a second, two-pass sample standard deviation. This is separate
// from both upstream sum-of-squares and the port's streaming accumulator.
inline void checkRadius(double reported) {
  Isis::Cube data;
  data.open("data/camstats/camstats-default.cub");
  auto *cam = data.camera();
  ASSERT_EQ(cam->Samples(), 100);
  ASSERT_EQ(cam->Lines(), 100);
  std::vector<long double> radii;
  for (int line = 1; line <= cam->Lines(); ++line)
    for (int sample = 1; sample <= cam->Samples(); ++sample) {
      ASSERT_TRUE(cam->SetImage(sample, line));
      ASSERT_TRUE(cam->HasSurfaceIntersection());
      radii.push_back(cam->LocalRadius().meters());
    }
  ASSERT_EQ(radii.size(), 10000u);
  const long double origin = radii.front();
  long double sum = 0, squared = 0;
  for (auto r : radii) sum += r - origin;
  const auto mean = sum / radii.size();
  for (auto r : radii) {
    const auto d = (r - origin) - mean;
    squared += d*d;
  }
  EXPECT_NEAR(reported, static_cast<double>(std::sqrt(squared/(radii.size()-1))), 1.e-10);
}

// The Linux control reads every complete 2x2 portal from the DEM, bypassing
// the brick cache. Check every output float, including the special pixels.
inline void checkShadow(Isis::Cube &image) {
  ASSERT_EQ(image.sampleCount(), 100);
  ASSERT_EQ(image.lineCount(), 100);
  ASSERT_EQ(image.bandCount(), 1);
  ASSERT_EQ(image.pixelType(), Isis::Real);
  QCryptographicHash hash(QCryptographicHash::Sha256);
  Isis::LineManager row(image);
  std::array<float,100> buffer;
  int count = 0;
  for (row.begin(); !row.end(); row++) {
    image.read(row);
    for (int i = 0; i < 100; ++i) buffer[i] = Isis::Pixel::ToFloat(row[i]);
    hash.addData(QByteArrayView(reinterpret_cast<const char *>(buffer.data()), sizeof(buffer)));
    ++count;
  }
  EXPECT_EQ(count, 100);
  EXPECT_EQ(hash.result().toHex().toStdString(),
            "ee98ad177502db823746174ab3da9938d4ef60fe35b5a85c98c5a2354d39de78");
}

// Use the same image/ISD as the upstream polygon. Comparing only the
// envelope misses occlusions inside it. Include shallow rays that reach
// the inner sphere and rays grazing a crest on the edge of the image.
inline void checkOcclusion(Isis::Camera *camera) {
  struct Case { double sample, line; bool hit; double x, y, z; };
  constexpr Case trials[] = {
#include "MercuryHits.inc"
  };
  static_assert(std::size(trials) == 24);
  int hits = 0;
  for (const auto &value : trials) {
    SCOPED_TRACE(::testing::Message() << "sample " << value.sample << ", line " << value.line);
    const bool found = camera->SetImage(value.sample, value.line);
    EXPECT_EQ(found, value.hit);
    EXPECT_EQ(camera->HasSurfaceIntersection(), found);
    if (found && value.hit) {
      double point[3];
      camera->Coordinate(point);
      EXPECT_LT(std::hypot(point[0]-value.x, point[1]-value.y, point[2]-value.z), 1.e-8);
      ++hits;
    }
  }
  EXPECT_EQ(hits, 20);
  // Preserve the exact directions. A fresh pixel-to-ray transform can
  // perturb a grazing ray by more than its clearance above the crest.
  struct Crest { double x, y, z, u, v, w; bool hit; };
  constexpr Crest rays[] = {
#include "MercuryCrest.inc"
  };
  static_assert(std::size(rays) == 3);
  auto *shape = camera->target()->shape();
  for (const auto &ray : rays) {
    SCOPED_TRACE(::testing::Message() << "crest ray " << (&ray-rays));
    const bool found = shape->intersectSurface({ray.x,ray.y,ray.z},{ray.u,ray.v,ray.w});
    EXPECT_EQ(found, ray.hit);
    EXPECT_EQ(shape->hasIntersection(), found);
  }
}
} // namespace ScienceChecks
