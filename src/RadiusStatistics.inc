// Radius is measured in metres, often several million, with sub-metre
// variation. Subtracting sum*sum from n*sumSquares can lose all variance.
// Only camera sampling uses this append-only accumulator.
  class LocalRadiusStatistics final : public Statistics {
    public:
      void AddData(double radius) {
        const auto before = ValidPixels();
        Statistics::AddData(radius);
        const auto n = ValidPixels();
        if (before == n) return;
#ifdef ISIS_RADIUS_TWO_PASS
        m_radii.push_back(radius);
#else
        // Keep the running mean close to zero. Updating a 3,400,000 m mean
        // loses small increments, even with the x86 extended accumulator.
        if (n == 1) {
          m_origin = radius;
          m_mean = m_m2 = m_lost = 0.0L;
          return;
        }
        const long double x = static_cast<long double>(radius) - m_origin;
        const long double delta = x - m_mean;
        m_mean += delta / n;
        const long double term = delta * (x - m_mean) - m_lost;
        const long double next = m_m2 + term;
        m_lost = (next - m_m2) - term;
        m_m2 = next;
#endif
      }
      double Variance() const {
        const auto n = ValidPixels();
        if (n < 2) return Statistics::Variance();
#ifdef ISIS_RADIUS_TWO_PASS
        // Independent reference on Linux only. Avoid holding a second
        // image-sized array during normal use on Windows.
        long double sum = 0.0L;
        for (const auto v: m_radii) sum += v;
        const long double mean = sum / n;
        long double m2 = 0.0L;
        for (const auto v: m_radii) m2 += (v - mean) * (v - mean);
        return static_cast<double>(m2 / (n - 1));
#else
        return static_cast<double>(m_m2 / (n - 1));
#endif
      }
      double StandardDeviation() const {
        return ValidPixels() < 2 ? Statistics::StandardDeviation() : std::sqrt(Variance());
      }
    private:
#ifdef ISIS_RADIUS_TWO_PASS
      std::vector<double> m_radii;
#else
      double m_origin = 0.0;
      long double m_mean = 0.0L;
      long double m_m2 = 0.0L;
      long double m_lost = 0.0L;
#endif
  };
