#pragma once
#include <memory>
#include <vector>
#include <cstdint>

namespace Isis {
struct WinMesh {
  using Ptr = std::shared_ptr<WinMesh>;
  struct Point {
    float x, y, z;
    Point(double a,double b,double c): x(float(a)), y(float(b)), z(float(c)) {}
  };
  struct Face { std::vector<uint32_t> vertices; };
  std::vector<Point> cloud;
  std::vector<Face> polygons;
};
}
