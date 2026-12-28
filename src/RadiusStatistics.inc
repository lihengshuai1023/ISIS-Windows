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
        const long double delta = radius - m_mean;
        m_mean += delta / n;
        m_m2 += delta * (radius - m_mean);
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
      long double m_mean = 0.0L;
      long double m_m2 = 0.0L;
#endif
  };
