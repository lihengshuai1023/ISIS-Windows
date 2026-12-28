#pragma once
#include <cmath>

namespace IsisWin {
// The projected corners have already passed through decimal PVL fields.
// A mathematically integral span can round just above an integer, making
// ceil() append an empty border. The tolerance is in pixels, not metres.
// Keep nonzero sub-pixel extents and genuinely fractional coverage.
inline int mosaicPixelSpan(double pixels) {
    const double nearest = std::round(pixels);
    if (nearest >= 1.0 && std::abs(pixels - nearest) <= 1e-9) {
        pixels = nearest;
    }
    return static_cast<int>(std::ceil(pixels));
}
}
