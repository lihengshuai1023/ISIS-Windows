extern "C" __declspec(dllimport) int angle_local_rotations(int);
#include "Isis.h"

#include "spiceinit.h"

#include "Application.h"
#include "IException.h"
#include "Pvl.h"

using namespace std;
using namespace Isis;

void IsisMain() {
  UserInterface &ui = Application::GetUserInterface();
  struct ScopedPointing {
    int saved;
    explicit ScopedPointing(bool enabled)
        : saved(enabled ? angle_local_rotations(1) : -1) {}
    ~ScopedPointing() {
      if (saved >= 0) angle_local_rotations(saved);
    }
  } pointingScope(ui.WasEntered("CK"));
  Pvl appLog;
  spiceinit(ui, &appLog); 
}
