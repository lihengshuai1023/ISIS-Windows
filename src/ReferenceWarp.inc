    // Independent reference: exact integer weights on a rectangle,
    // accumulated in extended precision before division by the area.
    static_assert(std::numeric_limits<long double>::digits > 53);
    const int cols = quad->esamp - quad->ssamp;
    const int rows = quad->eline - quad->sline;
    double centreLine = 0.0, centreSample = 0.0;
    const auto atCentre = [](const double *v) {
      return 0.25L * (static_cast<long double>(v[0]) + v[1] + v[2] + v[3]);
    };
    if (cols == 0 || rows == 0 ||
        !trans.Xform(centreSample, centreLine, .5 * (osamp[0] + osamp[3]), .5 * (oline[0] + oline[3])) ||
        std::abs(atCentre(iline)-centreLine) > .5L || std::abs(atCentre(isamp)-centreSample) > .5L) {
      if (rows < p_endQuadSize) SlowQuad(quadTree, trans, lineMap, sampMap);
      else SplitQuad(quadTree);
      return;
    }
    const long double area = static_cast<long double>(rows) * cols;
    for (int y = 0; y <= rows; ++y) {
      for (int x = 0; x <= cols; ++x) {
        auto evaluate = [=](const double *z) {
          long double sum = static_cast<long double>(z[0]) * (rows-y) * (cols-x)
                            + static_cast<long double>(z[1]) * (rows-y) * x
                            + static_cast<long double>(z[2]) * y * (cols-x)
                            + static_cast<long double>(z[3]) * y * x;
          return static_cast<double>(sum / area);
        };
        lineMap[quad->sline + y - quad->slineTile][quad->ssamp + x - quad->ssampTile] = evaluate(iline);
        sampMap[quad->sline + y - quad->slineTile][quad->ssamp + x - quad->ssampTile] = evaluate(isamp);
      }
    }
