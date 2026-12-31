"""Keep hijitter's derived rad/s distinct from APPJIT's normalized-time coefficient."""

def once(source,previous,replacement):
    if source.count(previous)!=1:
        raise ValueError("Review jitter time handling at "+previous[:60])
    return source.replace(previous,replacement,1)

def adapt(name,source):
    if name.endswith('/hijitter/main.cpp'):
        anchor='void IsisMain() {'
        return once(source,anchor,anchor+'''
  // The first pass estimates the geometry. Only the second invocation of
  // appjit supplies PITCHRATE. Do not alter other APPJIT callers or the
  // registration equations. The original units remain the default.
  const QByteArray pitchMode = qgetenv("ISIS_HIJITTER_PITCH").trimmed().toLower();
  if (!pitchMode.isEmpty() && pitchMode != "rate" && pitchMode != "legacy") {
    throw IException(IException::User,
                     "ISIS_HIJITTER_PITCH must be rate or legacy", _FILEINFO_);
  }
  if (!qputenv("ISIS_APPJIT_RATE_FROM_HIJITTER", pitchMode == "rate" ? "1" : "0")) {
    throw IException(IException::Programmer, "Cannot set the APPJIT rate mode", _FILEINFO_);
  }''')
    if not name.endswith('/appjit/main.cpp'):
        return source
    source='#include <cmath>\n'+source
    source=once(source,'''    if(ui.WasEntered("PITCHRATE")) crot.ResetPitchRate(ui.GetDouble("PITCHRATE"));
    if(ui.WasEntered("YAW")) crot.ResetYaw(ui.GetDouble("YAW"));''','''    const bool perSecond = ui.WasEntered("PITCHRATE") &&
                           qgetenv("ISIS_APPJIT_RATE_FROM_HIJITTER") == "1";
    if (!perSecond) {
      if (ui.WasEntered("PITCHRATE")) crot.ResetPitchRate(ui.GetDouble("PITCHRATE"));
      if (ui.WasEntered("YAW")) crot.ResetYaw(ui.GetDouble("YAW"));
    }''')
    anchor='    double timeScale = crot.GetTimeScale();'
    return once(source,anchor,anchor+'''
    if (perSecond) {
      // rtime=(ET-baseTime)/timeScale. For a physical rate p, the term
      // p*(ET-baseTime) is (p*timeScale)*rtime, including for short strips.
      // Read the actual fitted camera interval, never a nominal line count.
      const double rate = ui.GetDouble("PITCHRATE");
      const double coefficient = rate * timeScale;
      std::vector<double> roll, pitch, yaw;
      crot.GetPolynomial(roll, pitch, yaw);
      if (!(timeScale > 0.) || !std::isfinite(timeScale) || !std::isfinite(coefficient) ||
          pitch.size() < 2 || yaw.empty()) {
        throw IException(IException::User, "A finite rate, a valid camera interval and "
                          "a polynomial of degree at least one are required", _FILEINFO_);
      }
      // Explicitly supplied zeros also replace the fitted coefficients.
      pitch[1] = coefficient;
      if (ui.WasEntered("YAW")) yaw[0] = ui.GetDouble("YAW");
      crot.SetPolynomial(roll, pitch, yaw);
      if (crot.GetBaseTime() != baseTime || crot.GetTimeScale() != timeScale) {
        throw IException(IException::Programmer, "Camera time basis changed", _FILEINFO_);
      }
      gp += PvlKeyword("PitchRateUnit", "RadiansPerSecond");
      gp += PvlKeyword("PitchTimeScaleSeconds", QString::number(timeScale, 'g', 17));
      gp += PvlKeyword("PitchLinearCoefficient", QString::number(coefficient, 'g', 17));
    }''')
