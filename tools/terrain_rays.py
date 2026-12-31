"""Keep a DEM intersection on the forward ray, including the limb fallback."""

def once(source, old, new):
    if source.count(old) != 1:
        raise ValueError('Review terrain source around '+old[:60])
    return source.replace(old, new, 1)


def adapt(name, source):
    dem = name.endswith('/DemShape/DemShape.cpp')
    equatorial = name.endswith('/EquatorialCylindricalShape/EquatorialCylindricalShape.cpp')
    if not (dem or equatorial):
        return source
    # Both entry points must reject invalid vectors. The derived class falls
    # back to its own algorithm whenever the base class returns false.
    start = '    // Find norm of observerPos' if dem else '    // try to intersect the surface using the DemShape method'
    params = 'observerPos, lookDirection' if dem else 'observerBodyFixedPos, observerLookVectorToTarget'
    source = '#include "DemRay.h"\n' + once(source, start, '''    if (!IsisWin::validDemRay(''' + params + ''')) {
      setHasIntersection(false);
      return false;
    }

''' + start)
    if dem:
        source = once(source, '''    // The intersection point must be ahead of the observer
    if (t0 < 0.0)
      converged = false;''', '''    // t0 is the previous iterate. The point stored by the last call to
    // calcDemErrUpdateIntersection belongs to t1, including on convergence.
    // A negative root is behind the observer. During the solve we set the
    // flag to compute resolution, so also clear it on a failed iteration.
    converged = converged && std::isfinite(t1) && t1 >= 0.0;
    setHasIntersection(converged);''')
        source = once(source, '    // Compute the position along the ray', '''    if (!std::isfinite(t)) {
      setHasIntersection(false);
      return -1;
    }
    // Compute the position along the ray''')
        source = once(source, '    // The lat/lon calculations are done here by hand',
                      '''    if (!std::isfinite(pointRadiusKm) || pointRadiusKm == 0.0) {
      setHasIntersection(false);
      return -1;
    }
    // The lat/lon calculations are done here by hand''')
        source = once(source, 'if (Isis::IsSpecial(surfaceRadiusKm.kilometers()))',
                      'if (!std::isfinite(surfaceRadiusKm.kilometers()) || surfaceRadiusKm.kilometers() <= 0.0)')
        source = once(source, '\n      if (std::abs(f1) * 1000.0 < tol) {',
                      '''
      // A seed just above the surface can be below the height
      // tolerance for a grazing ray that never actually hits the terrain.
      if ((t0 != 0.0 || i > 1 || f1 == 0.0) && std::abs(f1) * 1000.0 < tol) {''')
        source = once(source, 'if (f1 == f0 && std::abs(f1) * 1000.0 >= tol)', 'if (f1 == f0)')
        return source

    source = once(source, '    delete m_minRadius;\n    m_maxRadius = NULL;',
                  '    delete m_maxRadius;\n    m_maxRadius = NULL;')
    source = '#include "DemCrest.h"\n' + source
    source = once(source, start, '''    double reliefPoint[3];
    std::optional<IsisWin::CrestGrid> grid;
    auto exactHeight = [&](const long double *point, double fallback) {
      if (!grid) grid.emplace(demCube());
      return grid->height(point,fallback);
    };
    auto ground = [&](const double *point) {
      double rho = std::sqrt(point[0]*point[0] + point[1]*point[1]);
      double lon = std::atan2(point[1], point[0]) * RAD2DEG;
      if (lon < 0.0) lon += 360.0;
      const double lat = std::atan2(point[2], rho) * RAD2DEG;
      return localRadius(Latitude(lat, Angle::Degrees), Longitude(lon, Angle::Degrees)).kilometers();
    };
    auto relief = IsisWin::reliefHit(observerBodyFixedPos, observerLookVectorToTarget,
                    m_minRadius->kilometers(), m_maxRadius->kilometers(), demScale(), ground, reliefPoint, exactHeight);
    if (relief.has_value()) {
      if (*relief) surfaceIntersection()->FromNaifArray(reliefPoint);
      setHasIntersection(*relief);
      return *relief;
    }

''' + start)
    # An observer inside the DEM's bounding sphere can see the terrain in
    # front of them. Never start marching at the near, negative sphere root.
    source = once(source, 'double d0 = observerdist * cospsi0 - radiusDiff;',
                  'double d0 = std::max(0.0, observerdist * cospsi0 - radiusDiff);')
    source = once(source, 'if (dd < tolerance) {', 'if (!std::isfinite(dd) || dd < tolerance) {')
    # Use the interpolated point that actually satisfied the height test.
    # Re-intersecting a sphere of that radius can select the other root on
    # grazing rays and used to read the output even if CSPICE found no hit.
    first = source.index('            double palt;')
    end = source.index('              pB[0] =', first)
    if 'plen = pradius;' not in source[first:end]:
        raise ValueError('Check equatorial interpolation')
    source = source[:first] + '''            // A bracket with a degenerate denominator still permits
            // bisection. Do not read an uninitialized previous radius.
            {
              const double denom = g2len * r1 / r2 - g1len;
              double v = denom == 0.0 ? 0.5 : (r1 - g1len) / denom;
              if (!(v >= 0.0 && v <= 1.0)) v = 0.5;
''' + source[end:]
    source = once(source, '              palt = plen - pradius;',
                  '              const double palt = plen - pradius;')
    source = once(source, '''                setHasIntersection(true);
                plen = pradius;
                palt = 0.0;
                done = true;''', '''                done = true;''')
    first = source.index('      SpiceDouble intersectionPoint[3];')
    end = source.index('\n    }\n\n    setHasIntersection(true);',first)
    if 'surfpt_c(' not in source[first:end]:
        raise ValueError('Check equatorial fallback')
    return source[:first] + '''      NaifStatus::CheckErrors();
      surfaceIntersection()->FromNaifArray(pB);
''' + source[end:]
