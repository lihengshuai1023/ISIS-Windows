#include "cam2map.h"
#include "Cube.h"
#include "PvlGroup.h"

namespace {
  // Only evaluate the label for a near-edge exterior candidate. Other forward
  // transforms (e.g. ringscam2map), spacecraft and cameras keep ISIS behavior.
  bool recoverMocEdge(const Isis::Cube &cube, const Isis::Transform &transform) {
    if (!dynamic_cast<const Isis::cam2mapForward *>(&transform)) return false;
    const auto mode = qgetenv("ISIS_MOC_EDGE");
    if (mode == "0" || mode == "legacy") return false;
    if (!cube.hasGroup("Instrument")) return false;
    const auto &group = cube.group("Instrument");
    if (!group.hasKeyword("SpacecraftName") || !group.hasKeyword("InstrumentId")) return false;
    const auto &mission = group["SpacecraftName"];
    const auto &camera = group["InstrumentId"];
    if (mission.size() != 1 || camera.size() != 1) return false;
    if (mission[0].toUpper().remove(' ') != "MARSGLOBALSURVEYOR") return false;
    const auto id = camera[0].trimmed().toUpper();
    return id == "MOC-WA" || id == "MOC-NA";
  }
}
