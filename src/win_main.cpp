// Shared native Windows launcher. All ISIS applications still have their own
// upstream main, XML parsing, processing code and exit status.
#include <windows.h>
#include <fcntl.h>
#include <io.h>
#include <clocale>
#include <cstdio>
#include <cstdlib>
#include <algorithm>
#include <string>
#include <vector>

using Path = std::wstring;
extern "C" int original_main(int, char **) __asm__("main");
extern void installWindowProbe();

namespace {
Path forward(Path p) {
  std::replace(p.begin(),p.end(),L'\\',L'/');
  return p;
}
Path read(const wchar_t *var) {
  DWORD n=GetEnvironmentVariableW(var,nullptr,0);
  if (!n || n>32768) return {};
  Path value(n,0);
  DWORD actual=GetEnvironmentVariableW(var,value.data(),n);
  if(actual>=n) return {};
  value.resize(actual);
  return value;
}
void set(const wchar_t *var,const Path &value,bool replace=true) {
  if (!value.empty() && (replace || read(var).empty())) {
    if (_wputenv_s(var,value.c_str()) != 0) {
      std::fwprintf(stderr,L"Cannot set %ls\n",var);
      std::exit(2);
    }
  }
}
std::string utf8(const wchar_t *input) {
  int len=WideCharToMultiByte(CP_UTF8,WC_ERR_INVALID_CHARS,input,-1,nullptr,0,nullptr,nullptr);
  if (len<=0) std::exit(2);
  std::string value(len,'\0');
  WideCharToMultiByte(CP_UTF8,WC_ERR_INVALID_CHARS,input,-1,value.data(),len,nullptr,nullptr);
  value.pop_back();
  return value;
}
}

extern "C" int wmain(int argc, wchar_t **argv) {
  SetErrorMode(SEM_FAILCRITICALERRORS|SEM_NOOPENFILEERRORBOX);
  // Keep untrusted working directories out of DLL lookup. Plugins use absolute paths.
  SetDllDirectoryW(L"");
  _set_fmode(_O_BINARY);
  std::setlocale(LC_CTYPE,".UTF-8");
  std::setlocale(LC_NUMERIC,"C");
  wchar_t path[32768];
  DWORD n=GetModuleFileNameW(nullptr,path,32768);
  if (!n || n>=32768) return 2;
  Path exe=forward(path);
  Path bin=exe.substr(0,exe.rfind('/'));
  Path root=bin.substr(0,bin.rfind('/'));
  if (GetFileAttributesW((root+L"/IsisPreferences").c_str())==INVALID_FILE_ATTRIBUTES
        && !read(L"ISISROOT").empty()) root=forward(read(L"ISISROOT"));
  // Extension modules imported by embedded CPython use LoadLibraryEx with
  // LOAD_LIBRARY_SEARCH_DEFAULT_DIRS. PATH alone is not consulted. The test
  // runner and applications built using the SDK live outside ISISROOT/bin.
  Path runtimeBin = root + L"/bin";
  if (_wcsicmp(bin.c_str(),runtimeBin.c_str()) != 0) {
    std::replace(runtimeBin.begin(),runtimeBin.end(),L'/',L'\\');
    if (!AddDllDirectory(runtimeBin.c_str())) {
      std::fwprintf(stderr,L"Cannot register ISIS runtime directory %ls (%lu)\n",
                    runtimeBin.c_str(),GetLastError());
      return 2;
    }
  }
  set(L"ISISROOT",root);
  set(L"CONDA_PREFIX",root); // Lookup key used by embedded ALE/SpiceQL.
  set(L"ISISDATA",root+L"/data",false);
  set(L"SPICEROOT",forward(read(L"ISISDATA")),false);
  set(L"ALESPICEROOT",forward(read(L"SPICEROOT")),false);
  set(L"HOME",forward(read(L"USERPROFILE")),false);
  set(L"HOME",forward(read(L"TEMP")),false);
  set(L"USER",read(L"USERNAME"),false);
  set(L"HOST",read(L"COMPUTERNAME"),false);
  set(L"SHELL",read(L"COMSPEC"),false);
  set(L"TEMPORARY",forward(read(L"TEMP")),false);
  // The bundled index contains only paths relative to the bundled data tree.
  // Keep a separately configured root/cache pair intact for external collections.
  Path cache=forward(read(L"HOME"))+L"/.Isis/spiceql";
  Path dataset=forward(read(L"SPICEROOT"));
  while (dataset.size()>3 && dataset.back()==L'/') dataset.pop_back();
  if (!_wcsicmp(dataset.c_str(),(root+L"/data").c_str()) &&
      GetFileAttributesW((root+L"/etc/SpiceQL/spiceqldb.hdf").c_str())!=INVALID_FILE_ATTRIBUTES)
    cache=root+L"/etc/SpiceQL";
  set(L"SPICEQL_CACHE_DIR",cache,false);
  if (GetCurrentDirectoryW(32768,path)) set(L"PWD",forward(path));
  set(L"GDAL_DATA",root+L"/share/gdal");
  set(L"PROJ_DATA",root+L"/share/proj");
  set(L"PROJ_LIB",root+L"/share/proj");
  set(L"QT_PLUGIN_PATH",root+L"/3rdParty/plugins");
  set(L"QT_QPA_PLATFORM_PLUGIN_PATH",root+L"/3rdParty/plugins/platforms");
  set(L"CSPICE_SHARED_LIB",root+L"/bin/libcspice.dll");
  set(L"PYTHONHOME",root);
  set(L"PYTHONPATH",root+L"/lib/python3.14/site-packages");
  set(L"PYTHONNOUSERSITE",L"1");
  set(L"PYTHONSAFEPATH",L"1");
  set(L"PYTHONDONTWRITEBYTECODE",L"1");
  set(L"PYTHONUTF8",L"1");
  set(L"OPENBLAS_NUM_THREADS",L"1",false);
  Path search=read(L"PATH");
  if (search.rfind(bin+L";",0)!=0) set(L"PATH",bin+L";"+search);
  if (read(L"ISIS_WIN_GUI_TEST")==L"1") installWindowProbe();
  std::vector<std::string> args;
  std::vector<char *> pointers;
  args.reserve(argc);
  if (argc) args.push_back(utf8(exe.c_str()));
  for (int i=1;i<argc;++i) args.push_back(utf8(argv[i]));
  for (auto &s:args) pointers.push_back(s.data());
  pointers.push_back(nullptr);
  return original_main(argc,pointers.data());
}
