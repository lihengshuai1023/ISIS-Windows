#pragma once
#include <geos/version.h>
#include <geos/geom/Geometry.h>
#include <geos/geom/CoordinateSequence.h>
#include <geos/geom/CoordinateSequenceFilter.h>

// GEOS 3.15 now includes the origin of the first directed edge when
// constructing linear overlay rings. 3.14 started with its next vertex.
// Preserve the ISIS 10.0 serialization order on newly constructed polygon
// overlays only. Do not normalize winding, sort parts, or alter input data.
namespace IsisWin {
inline void restoreOverlayStart(geos::geom::Geometry *output) {
#if GEOS_VERSION_MAJOR == 3 && GEOS_VERSION_MINOR == 15
  using namespace geos::geom;
  if (!output || output->isEmpty()) return;
  const auto id = output->getGeometryTypeId();
  if (id != geos::geom::GEOS_POLYGON && id != geos::geom::GEOS_MULTIPOLYGON) return;
  struct Rotate : CoordinateSequenceFilter {
    void filter_rw(CoordinateSequence &points, std::size_t pos) override {
      if (pos != 0 || points.size() < 4 || !points.isRing()) return;
      // Leave measured or elevated rings alone: even with equal planar
      // coordinates, the closing vertex may carry a different Z or M.
      if (points.hasZ() || points.hasM()) return;
      // Scrolling the complete sequence would open the ring. Keep every
      // distinct vertex (including signs of zero), then repeat the new start.
      CoordinateXY start, v;
      const auto n=points.size();
      points.getAt(0,start);
      for (std::size_t j=0; j+2<n; ++j) {
        points.getAt(j+1,v);
        points.setAt(v,j);
      }
      points.setAt(start,n-2);
      points.getAt(0,v);
      points.setAt(v,n-1);
    }
    bool isDone() const override {return false;}
    bool isGeometryChanged() const override {return true;}
  } rotate;
  output->apply_rw(rotate);
#endif
}
}
