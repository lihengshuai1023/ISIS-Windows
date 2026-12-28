#pragma once
#include <stdio.h>
#include <errno.h>
// Maximum number of CRT file streams available to the current process.
using rlim_t = unsigned long;
struct rlimit {
  rlim_t rlim_cur;
  rlim_t rlim_max;
};
constexpr int RLIMIT_NOFILE = 1;
inline int getrlimit(int resource, rlimit *result) {
  if (resource != RLIMIT_NOFILE || result == nullptr) { errno = EINVAL; return -1; }
  int value = _getmaxstdio();
  if (value <= 0) return -1;
  result->rlim_cur = result->rlim_max = static_cast<rlim_t>(value);
  return 0;
}
