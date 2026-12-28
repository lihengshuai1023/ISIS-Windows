#pragma once
#include <algorithm>
#include <QColor>

namespace IsisWin {
// ISIS's Qt 6.10 reference first stores hue to the nearest hundredth
// of a degree. Qt 6.12 moved the wrap point and combined the scale
// factors. Keep the pre-6.12 order of rounding for scientific rasters.
inline double hueDegrees(const QColor &color) {
    const auto rgba = color.rgba64();
    const int channels[3] = {rgba.red(), rgba.green(), rgba.blue()};
    const int dominant = int(std::max_element(channels,channels+3)-channels);
    const float range = float(channels[dominant]-*std::min_element(channels,channels+3));
    if (range == 0.0f) return -360.0; // hueF() returns -1 for achromatic pixels
    const float diff = float(channels[(dominant+1)%3]-channels[(dominant+2)%3]);
    float degrees = (2.0f*dominant + diff/range) * 60.0f;
    if (degrees < 0.0f) degrees += 360.0f;
    const float fraction = float(qRound(degrees*100.0f)) / 36000.0f;
    return fraction*360.0;
}
}
