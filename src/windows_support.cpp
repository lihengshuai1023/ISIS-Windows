#include <QString>
#include <QStringList>
#include <windows.h>
#include <tlhelp32.h>

namespace Isis {
QString loadedWindowsModules() {
  QStringList paths;
  HANDLE h=CreateToolhelp32Snapshot(TH32CS_SNAPMODULE,GetCurrentProcessId());
  if (h==INVALID_HANDLE_VALUE) return QString();
  MODULEENTRY32W m{};
  m.dwSize=sizeof(m);
  if(Module32FirstW(h,&m)){
    do { paths.append(QString::fromWCharArray(m.szExePath)); } while(Module32NextW(h,&m));
  }
  CloseHandle(h);
  paths.sort(Qt::CaseInsensitive);
  return paths.join('\n');
}
bool isProcessRunning(int pid) {
  if(pid<=0) return false;
  HANDLE process=OpenProcess(SYNCHRONIZE,FALSE,static_cast<DWORD>(pid));
  if(!process) return GetLastError()==ERROR_ACCESS_DENIED;
  DWORD status=WaitForSingleObject(process,0);
  CloseHandle(process);
  return status==WAIT_TIMEOUT;
}
}
