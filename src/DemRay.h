#pragma once
#include <algorithm>
#include <cmath>
#include <optional>
#include <limits>
#include <type_traits>
#include <vector>

namespace IsisWin {
inline double demSquareNorm(const std::vector<double> &v) {
  return v[0] * v[0] + v[1] * v[1] + v[2] * v[2];
}

inline bool validDemRay(const std::vector<double> &observer, const std::vector<double> &direction) {
  if (observer.size() != 3 || direction.size() != 3) return false;
  // The secant seed uses a sphere below the observer by 0.0001 km and
  // divides by the squared norm of the look vector.
  const double r2 = demSquareNorm(observer), d2 = demSquareNorm(direction);
  return std::isfinite(r2) && r2 > 1.0e-8 && std::isfinite(d2) && d2 > 0.0;
}

// A camera between the minimum and maximum elevations can see hills even
// above its local horizontal. A secant solve can skip the first obstruction
// or stop near the camera on height residual alone. March forward through
// the cylindrical height field. Inspect local minima between samples for
// narrow ridges before bisecting the first sign change.
// Distances are in km. A missing result leaves the ordinary orbital or
// subsurface path to the caller. A false result is a definite miss or no data.
template <class Height, class PreciseHeight=std::nullptr_t>
std::optional<bool> reliefHit(const std::vector<double> &origin,
                              const std::vector<double> &look,
                              double low, double high, double pixelsPerDegree,
                              Height height, double hit[3], PreciseHeight precise=nullptr) {
  const double r2 = demSquareNorm(origin);
  if (r2 < low*low || !(low > 0 && high >= low) || !std::isfinite(high))
    return std::nullopt;
  if (!(pixelsPerDegree > 0) || !std::isfinite(pixelsPerDegree)) return false;
  const double inv = 1.0 / std::sqrt(demSquareNorm(look));
  const double u[3] = {look[0]*inv, look[1]*inv, look[2]*inv};
  long double magnitude = 0.0L;
  [[maybe_unused]] bool sensitive = false;
  auto altitude = [&](double t, bool unbracketed=true) {
    for (int i=0; i<3; ++i) hit[i] = origin[i] + t*u[i];
    const double ground = height(hit);
    if (!(ground > 0.0) || !std::isfinite(ground)) return std::nan("");
    const double gap = std::sqrt(hit[0]*hit[0]+hit[1]*hit[1]+hit[2]*hit[2]) - ground;
    if (std::abs(gap) > 1.e-9) return gap;
    // Close to a crest, subtracting two rounded radii can turn a miss
    // into an exact zero. Within a micrometre, reconstruct the point from
    // the original (unnormalized) look vector and re-sample at that point.
    // This threshold chooses precision only. It does not accept a hit.
    if (magnitude == 0.0L) {
      magnitude = std::sqrt(static_cast<long double>(look[0])*look[0] +
                            static_cast<long double>(look[1])*look[1] +
                            static_cast<long double>(look[2])*look[2]);
    }
    const long double time = t / magnitude;
    long double radius2 = 0.0L;
    [[maybe_unused]] long double xyz[3];
    for (int i=0; i<3; ++i) {
      const long double x = origin[i] + time*look[i];
      xyz[i] = x;
      hit[i] = static_cast<double>(x);
      radius2 += x*x;
    }
    const double refined = height(hit);
    if (!(refined > 0.0) || !std::isfinite(refined)) return std::nan("");
    const long double radius = std::sqrt(radius2);
    if constexpr (!std::is_same_v<PreciseHeight,std::nullptr_t>) {
      // A few ulps in the radial interpolation may be larger than the
      // clearance. If such a sample decides the bracket, keep using the
      // same surface during bisection. Switching back to the rounded
      // radius here can shift a near-tangent intersection by centimetres.
      if ((unbracketed || sensitive) &&
          std::abs(radius-refined) <= 16*std::numeric_limits<double>::epsilon()*refined) {
        sensitive = true;
        const long double groundKm = precise(xyz,refined);
        if (!(groundKm>0) || !std::isfinite(groundKm)) return std::nan("");
        // Difference of squares, factoring the largest axis first. This
        // retains tiny transverse distances lost when rounding the norm.
        int axis=0;
        for (int i=1; i<3; ++i)
          if (std::abs(xyz[i])>std::abs(xyz[axis])) axis=i;
        const long double a=std::abs(xyz[axis]), b=xyz[(axis+1)%3], c=xyz[(axis+2)%3];
        return static_cast<double>(((a-groundKm)*(a+groundKm) + (b*b+c*c))/(radius+groundKm));
      }
    }
    return static_cast<double>(radius-refined);
  };
  const double dot = u[0]*origin[0]+u[1]*origin[1]+u[2]*origin[2];
  const double gap = high*high-r2;
  double begin = 0.0, end;
  if (gap < 0.0) {
    // An orbital ray may cross a ridge before reaching the inner sphere.
    // A secant from a nominal radius can converge on a later mountain,
    // or even on the far side of the body. The squared transverse speed
    // at radius r is closest2 / r^2 for a unit direction. Keep the fast
    // path for steep descents, where the radial component dominates
    // throughout the relief shell. March oblique rays from the near side.
    if (dot >= 0.0) return false;
    double closest2 = 0.0;
    for (int i=0; i<3; ++i) {
      const double x = origin[i]-dot*u[i];
      closest2 += x*x;
    }
    if (closest2 < 0.5*low*low) return std::nullopt;
    if (closest2 > high*high) return false;
    const double half = std::sqrt(high*high-closest2);
    const double exit = -dot+half;
    begin = -gap/exit;
    // A valid height field has been crossed by closest approach if
    // the ray enters the inner sphere. A grazing ray may only meet
    // terrain past the tangent plane, so retain its whole chord.
    end = closest2 < low*low ? -dot : exit;
  }
  else {
    const double root = std::sqrt(dot*dot+gap);
    end = dot > 0 ? gap/(root+dot) : root-dot;
  }
  const double start = altitude(begin);
  if (!std::isfinite(start)) return false;
  if (start < 0.0 && begin == 0.0) return std::nullopt;
  if (start <= 0.0) return true;
  const double cell = std::acos(-1.0)/(180.0*pixelsPerDegree);
  // At the pole use the width of the first half cell instead of a zero step.
  const double cap = low*std::sin(std::min(0.5*cell,1.0));
  const double horizontal = std::sqrt(u[0]*u[0]+u[1]*u[1]);
  // Both endpoints of a step may be on the sky side of a narrow hill.
  // Search a bracketed minimum of clearance, not just zero crossings at
  // the sampling pitch. A hit brackets the leading edge, never the
  // trailing edge. Also cover the first and last partial brackets.
  auto valley = [&](double a, double b) {
    // Include the exact point of closest approach for a grazing sphere.
    if (-dot > a && -dot < b) {
      const double h = altitude(-dot);
      if (!std::isfinite(h)) return std::nan("");
      if (h <= 0.0) return -dot;
    }
    constexpr double fraction = 0.38196601125010515;
    double x = a + fraction*(b-a), y = b - fraction*(b-a);
    double hx = altitude(x), hy = altitude(y);
    for (int i=0; i<64; ++i) {
      if (!std::isfinite(hx) || !std::isfinite(hy)) return std::nan("");
      if (hx <= 0.0) return x;
      if (hy <= 0.0) return y;
      if (x >= y || (b-a < 1.e-10 && std::min(hx,hy)>1.e-9)) break;
      if (hx <= hy) {
        b = y; y = x; hy = hx;
        x = a + fraction*(b-a); hx = altitude(x);
      }
      else {
        a = x; x = y; hx = hy;
        y = b - fraction*(b-a); hy = altitude(y);
      }
    }
    return -1.0;
  };
  double previous = begin, left = begin;
  double previousHeight = start, leftHeight = start;
  while (left < end) {
    double span = low;
    if (horizontal > 0.0)
      span = std::min(span,std::max(cap,std::sqrt(hit[0]*hit[0]+hit[1]*hit[1]))/horizontal);
    const double step = 0.25*cell*span;
    double right = std::min(end,left+step);
    if (!(right > left)) return false;
    double h = altitude(right);
    if (!std::isfinite(h)) return false;
    const bool minimum = leftHeight <= h && (left == begin || previousHeight > leftHeight);
    if (h > 0.0 && (minimum || (right == end && leftHeight > h))) {
      const double lower = minimum ? previous : left;
      const double sample = valley(lower, right);
      if (!std::isfinite(sample)) return false;
      if (sample >= 0.0) {
        left = lower;
        right = sample;
        h = altitude(sample);
        if (!(h <= 0.0)) return false;
      }
      else {
        // Restore the current position for the next angular step.
        for (int i=0; i<3; ++i) hit[i] = origin[i] + right*u[i];
      }
    }
    if (h == 0.0) return true;
    if (h < 0.0) {
      for (int iteration=0; iteration<64; ++iteration) {
        const double mid = left + (right-left)*0.5;
        const double alt = altitude(mid,false);
        if (!std::isfinite(alt)) return false;
        // Resolve the interval to 0.1 micrometres along the ray and also
        // require a sub-millimetre altitude residual.
        if (alt == 0.0 || (right-left < 1.e-10 && std::abs(alt) < 1.e-6)) return true;
        if (mid == left || mid == right) return false;
        if (alt < 0.0) right = mid;
        else left = mid;
      }
      return false;
    }
    previous = left;
    previousHeight = leftHeight;
    left = right;
    leftHeight = h;
  }
  return false;
}
}
