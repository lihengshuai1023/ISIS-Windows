extern "C" __declspec(dllimport) void angle_enable_rotations(void);
#include "Isis.h"

#include "camstats.h"

#include "Application.h"
#include "Pvl.h"

using namespace std;
using namespace Isis;

void IsisMain() {
  angle_enable_rotations();
  UserInterface &ui = Application::GetUserInterface();
  Pvl appLog;
  camstats(ui, &appLog);
}
