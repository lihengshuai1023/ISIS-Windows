    // The quad is an axis-aligned rectangle. Its four values determine
    // a unique bilinear map; evaluate it in tile coordinates. Avoid the
    // cancellation in solving a global 4x4 system at large line numbers.
    const int dx = quad->esamp - quad->ssamp;
    const int dy = quad->eline - quad->sline;
    if (dx <= 0 || dy <= 0) {
      SlowQuad(quadTree, trans, lineMap, sampMap);
      return;
    }
    const double xmid = static_cast<double>(quad->ssamp) + dx * 0.5;
    const double ymid = static_cast<double>(quad->sline) + dy * 0.5;
    auto centreMismatch = [extended](const double *v, double actual) {
      if (!extended) {
        const double centre = std::lerp(std::lerp(v[0], v[2], .5), std::lerp(v[1], v[3], .5), .5);
        return std::abs(centre - actual) > .5;
      }
      // Rounding the mean to double can move a residual just over half a
      // pixel onto the acceptance boundary and suppress subdivision.
      const long double centre = ((static_cast<long double>(v[0]) + v[2]) +
                                  (static_cast<long double>(v[1]) + v[3])) * .25L;
      return std::abs(centre - actual) > .5L;
    };
    double midSamp, midLine;
    if (!trans.Xform(midSamp, midLine, xmid, ymid) ||
        centreMismatch(isamp, midSamp) ||
        centreMismatch(iline, midLine)) {
      if (dy < p_endQuadSize) SlowQuad(quadTree, trans, lineMap, sampMap);
      else SplitQuad(quadTree);
      return;
    }
    const int col = quad->ssamp - quad->ssampTile;
    const int row = quad->sline - quad->slineTile;
    if (extended) {
      // Interpolate the two vertical edges, then the horizontal span.
      // Use integer distances within the tile. Divide only once and avoid
      // both a global determinant and accumulated per-column increments.
      const long double area = static_cast<long double>(dx)*dy;
      for (int y=0;y<=dy;++y) {
        auto fill = [&](const double *v, std::vector<double> &output) {
          const long double l = static_cast<long double>(v[0])*(dy-y)+static_cast<long double>(v[2])*y;
          const long double r = static_cast<long double>(v[1])*(dy-y)+static_cast<long double>(v[3])*y;
          for (int x=0;x<=dx;++x)
            output[col+x] = double((l*(dx-x)+r*x)/area);
        };
        fill(iline,lineMap[row+y]);
        fill(isamp,sampMap[row+y]);
      }
    }
    else
    for (int j = 0; j <= dy; j++) {
      const double t = double(j) / dy;
      const double ls = std::lerp(iline[0], iline[2], t);
      const double le = std::lerp(iline[1], iline[3], t);
      const double ss = std::lerp(isamp[0], isamp[2], t);
      const double se = std::lerp(isamp[1], isamp[3], t);
      for (int i = 0; i <= dx; i++) {
        const double f = double(i) / dx;
        lineMap[row+j][col+i] = std::lerp(ls, le, f);
        sampMap[row+j][col+i] = std::lerp(ss, se, f);
      }
    }
