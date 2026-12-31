#ifndef CameraStatistics_h
#define CameraStatistics_h

/** This is free and unencumbered software released into the public domain.
The authors of ISIS do not claim copyright on the contents of this file.
For more details about the LICENSE terms and the AUTHORS, you will
find files of those names at the top level of this repository. **/

/* SPDX-License-Identifier: CC0-1.0 */

#include <QString>
#include <cmath>
#include <vector>
#include "Statistics.h"

namespace Isis {
  class Camera;
  class Pvl;
  class PvlKeyword;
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


  /**
   * @brief Calculates a series of statistics pertaining to a Camera.
   *
   * Given a Camera pointer--or the filename of a Cube whose Camera is to be
   * used--this class will calculate a series of statistics at initialization
   * on the Camera.  After construction, the user can retrieve statistics,
   * compiled for every line/sample of the Camera, for the Camera's latitude,
   * longitude, pixel resolution, sample resolution, line resolution, phase
   * angle, emission angle, incidence angle, local solar time, meters, north
   * azimuth, and aspect ratio.
   *
   * @ingroup SpiceInstrumentsAndCameras
   *
   * @author 2011-06-14 Travis Addair
   *
   * @internal
   *   @history 2011-06-14 Travis Addair - Extracted logic from "camstats"
   *                     application to create this class.
   *   @history 2016-08-17 Tyler Wilson - Added Statistics objects for
   *                     ObliquePixelResolution,ObliqueSampleResolution, and
   *                     ObliqueLineResolution.  References #476, #4100.
   *   @history 2017-08-30 Summer Stapleton - Updated documentation. References #4807.
   */
  class CameraStatistics {
    public:
      CameraStatistics(QString filename, int sinc, int linc);
      CameraStatistics(Camera *cam, int sinc, int linc);
      CameraStatistics(Camera *cam, int sinc, int linc, QString filename);
      virtual ~CameraStatistics();

      void addStats(Camera *cam, int &sample, int &line);
      PvlKeyword constructKeyword(QString keyname, double value,
          QString unit) const;
      Pvl toPvl() const;


      /**
       * Accessor method for inspecting the statistics gathered on the
       * Universal Latitudes of the input Camera.
       *
       * @return Statistics * Constant pointer to Latitude Statistics
       */
      const Statistics * getLatStat() const {
        return m_latStat;
      };


      /**
       * Accessor method for inspecting the statistics gathered on the
       * Universal Longitudes of the input Camera.
       *
       * @return Statistics * Constant pointer to Longitude Statistics
       */
      const Statistics * getLonStat() const {
        return m_lonStat;
      };



      /**
       * Accessor method for inspecting the statistics gathered on the
       * Pixel Resolutions of the input Camera.
       *
       * @return Statistics * Constant pointer to Pixel Resolution Statistics
       */
      const Statistics * getResStat() const {
        return m_resStat;
      };



      /**
       * Accessor method for inspecting the statistics gathered on the
       * oblique pixel resolutions of the input Camera.
       *
       * @return Statistics * Constant pointer to oblique pixel resolution statistics
       */
      const Statistics * getObliqueResStat() const {
        return m_obliqueResStat;
      };

      /**
       * Accessor method for inspecting the statistics gathered on the
       * oblique sample resolutions of the input Camera.
       *
       * @return Statistics * Constant pointer to oblique sample resolution statistics
       */
      const Statistics * getObliqueSampleResStat() const {
        return m_obliqueSampleResStat;
      };



      /**
       * Accessor method for inspecting the statistics gathered on the
       * oblique line resolution of the input Camera.
       *
       * @return Statistics * Constant pointer to oblique line resolution statistics
       */
      const Statistics * getObliqueLineResStat() const {
        return m_obliqueLineResStat;
      };



      /**
       * Accessor method for inspecting the statistics gathered on the
       * Sample Resolutions of the input Camera.
       *
       * @return Statistics * Constant pointer to Sample Resolution Statistics
       */
      const Statistics * getSampleResStat() const {
        return m_sampleResStat;
      };


      /**
       * Accessor method for inspecting the statistics gathered on the
       * Line Resolution of the input Camera.
       *
       * @return Statistics * Constant pointer to Line Resolution Statistics
       */
      const Statistics * getLineResStat() const {
        return m_lineResStat;
      };


      /**
       * Accessor method for inspecting the statistics gathered on the
       * Aspect Ratios of the input Camera.
       *
       * @return Statistics * Constant pointer to Aspect Ratio Statistics
       */
      const Statistics * getAspectRatioStat() const {
        return m_aspectRatioStat;
      };


      /**
       * Accessor method for inspecting the statistics gathered on the
       * Phase Angles of the input Camera.
       *
       * @return Statistics * Constant pointer to Phase Angle Statistics
       */
      const Statistics * getPhaseStat() const {
        return m_phaseStat;
      };


      /**
       * Accessor method for inspecting the statistics gathered on the
       * Emission Angles of the input Camera.
       *
       * @return Statistics * Constant pointer to Emission Angle Statistics
       */
      const Statistics * getEmissionStat() const {
        return m_emissionStat;
      };


      /**
       * Accessor method for inspecting the statistics gathered on the
       * Incidence Angles of the input Camera.
       *
       * @return Statistics * Constant pointer to Incidence Angle Statistics
       */
      const Statistics * getIncidenceStat() const {
        return m_incidenceStat;
      };


      /**
       * Accessor method for inspecting the statistics gathered on the
       * Local Solar Times of the input Camera.
       *
       * @return Statistics * Constant pointer to Local Solar Time Statistics
       */
      const Statistics * getLocalSolarTimeStat() const {
        return m_localSolarTimeStat;
      };


      /**
       * Accessor method for inspecting the statistics gathered on the
       * Local Radii (in meters) of the input Camera.
       *
       * @return Statistics * Constant pointer to Local Radius Statistics
       */
      const LocalRadiusStatistics * getLocalRaduisStat() const {
        return m_localRaduisStat;
      };


      /**
       * Accessor method for inspecting the statistics gathered on the
       * North Azimuths of the input Camera.
       *
       * @return Statistics * Constant pointer to North Azimuth Statistics
       */
      const Statistics * getNorthAzimuthStat() const {
        return m_northAzimuthStat;
      };

    private:
      void init(Camera *cam, int sinc, int linc, QString filename);

      
      QString m_filename;     //!< FileName of the Cube the Camera was derived from.
      int m_sinc;             //!< Sample increment for composing statistics.
      int m_linc;             //!< Line increment for composing statistics.

      Statistics *m_latStat;  //!< Universal latitude statistics.
      Statistics *m_lonStat;  //!< Universal longitude statistics.



      Statistics *m_obliqueResStat;         //!< Oblique pixel resolution statistics.
      Statistics *m_obliqueSampleResStat;   //!< Oblique sample resolution statistics.
      Statistics *m_obliqueLineResStat;     //!< Oblique line resolution statistics.

      Statistics *m_resStat;            //!< Pixel resolution statistics.
      Statistics *m_sampleResStat;      //!< Sample resolution statistics.
      Statistics *m_lineResStat;        //!< Line resolution statistics.
      Statistics *m_aspectRatioStat;    //!< Aspect ratio statistics.
      Statistics *m_phaseStat;          //!< Phase angle statistics.
      Statistics *m_emissionStat;       //!< Emission angle statistics.
      Statistics *m_incidenceStat;      //!< Incidence angle statistics.
      Statistics *m_localSolarTimeStat; //!< Local solar time statistics.
      LocalRadiusStatistics *m_localRaduisStat;    //!< Local radius statistics (in meters).
      Statistics *m_northAzimuthStat;   //!< North azimuth statistics.
  };
};

#endif

