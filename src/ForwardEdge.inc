        // A fitted inverse may place a true edge hit just off the sensor.
        // Recover only exterior, previously Null samples of overlapping patches.
        if (dn == Null && m_patchLineIncrement < m_patchLines &&
            m_patchSampleIncrement < m_patchSamples) {
          const double right = InputCubes[0]->sampleCount() + 0.5;
          const double last = InputCubes[0]->lineCount() + 0.5;
          const bool outside = isamp < 0.5 || isamp >= right || iline < 0.5 || iline >= last;
          if (outside && isamp > 0 && isamp < right+0.5 && iline > 0 && iline < last+0.5) {
            constexpr double tol = 1.e-7;
            constexpr double step = 5.e-5;
            auto allowed = [&](double x, double y) {
              return x > 0.5 && x < right && y > 0.5 && y < last &&
                     x >= ssamp-0.5 && x <= esamp+0.5 && y >= sline-0.5 && y <= eline+0.5 &&
                     std::abs(x-isamp) <= 0.5 && std::abs(y-iline) <= 0.5;
            };
            auto solve = [&](bool local) {
              // Seed inside the sensor. Neither subsequent iterates nor the
              // resulting sample may be clamped to the image.
              double x = std::clamp(isamp, 0.5+2*step, right-2*step);
              double y = std::clamp(iline, 0.5+2*step, last-2*step);
              for (int iter = 0; iter < (local ? 10 : 24); ++iter) {
                if (!allowed(x,y)) return false;
                double ox, oy;
                if (!trans.Xform(ox,oy,x,y)) return false;
                const double u = osamp-ox, v = oline-oy;
                double dx = A*u+B*v, dy = D*u+E*v;
                if (local) {
                  // Use one-sided differences toward the patch centre.
                  double hx = x <= (ssamp+esamp)/2 ? step : -step;
                  double hy = y <= (sline+eline)/2 ? step : -step;
                  if (!allowed(x+hx,y)) hx = -hx;
                  if (!allowed(x,y+hy)) hy = -hy;
                  double px, py, qx, qy;
                  if (!allowed(x+hx,y) || !allowed(x,y+hy) ||
                      !trans.Xform(px,py,x+hx,y) || !trans.Xform(qx,qy,x,y+hy)) return false;
                  px -= ox; py -= oy; qx -= ox; qy -= oy;
                  const double det = px*qy - py*qx;
                  const double norm2 = px*px + py*py + qx*qx + qy*qy;
                  if (!(std::abs(det) > 1.e-6*norm2)) return false;
                  dx = hx * (u*qy-v*qx) / det;
                  dy = hy * (px*v-py*u) / det;
                }
                if (std::abs(u) < tol && std::abs(v) < tol &&
                    std::abs(dx) < tol && std::abs(dy) < tol) {
                  if (x > 0.5+tol && x < right-tol && y > 0.5+tol && y < last-tol) {
                    iportal.SetPosition(x,y,iportal.Band());
                    InputCubes[0]->read(iportal);
                    double candidate = interp.Interpolate(x,y,iportal.DoubleBuffer());
                    if (candidate >= VALID_MIN8 && std::isfinite(candidate)) {
                      // Preserve any earlier non-Null in overlapping patches,
                      // even when this was the last Null in the current brick.
                      foundNull = true;
                      dn = candidate;
                    }
                  }
                  return true;
                }
                x += dx;
                y += dy;
              }
              return false;
            };
            if (!solve(false)) solve(true);
          }
        }
