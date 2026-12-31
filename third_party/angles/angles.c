/* SPDX-License-Identifier: LGPL-2.1-or-later
 * Windows adapter, 2026-12-28. Keep the dispatcher on the baseline x64 ISA.
 * The extra instructions are isolated in their own translation units.
 */
#include <math.h>
#include <fenv.h>
#include <cpuid.h>
#include <windows.h>

static int selected;
/* Only use the extra math hooks for a pipeline that explicitly requests
 * them. The DLL is shared by ISIS and CSPICE within a process. */
static LONG precise;
static _Thread_local int local_precise;
static int supports_fma(void) {
    unsigned a, b, c, d;
    const unsigned flags = bit_FMA | bit_OSXSAVE | bit_AVX;
    if (!__get_cpuid(1, &a, &b, &c, &d) || (c & flags) != flags) return 0;
    __asm__ volatile ("xgetbv" : "=a" (a), "=d" (d) : "c" (0));
    return (a & 6u) == 6u;
}
BOOL WINAPI DllMain(HINSTANCE module, DWORD why, LPVOID reserved) {
    if (why == DLL_PROCESS_ATTACH) {
        WCHAR setting[2];
        selected = supports_fma();
        precise = (GetEnvironmentVariableW(L"ISIS_PRECISE_ROTATIONS",setting,2) == 1 && setting[0] == L'1');
    }
    return TRUE;
}
__declspec(dllexport) int angle_fma(void) { return selected; }
__declspec(dllexport) void angle_enable_rotations(void) {
    InterlockedExchange(&precise, 1);
}
__declspec(dllexport) int angle_precise_rotations(void) {
    return __atomic_load_n(&precise, __ATOMIC_ACQUIRE) || local_precise;
}
/* The library form of camstats may be called by an unrelated application.
 * Local mode can be nested, including when stack unwinding follows an error. */
__declspec(dllexport) int angle_local_rotations(int requested) {
    int previous = local_precise;
    local_precise = (requested != 0);
    return previous;
}

#define ANGLE(name,limit) \
    extern double fma_##name(double); \
    extern double base_##name(double); \
    __declspec(dllexport) double angle_##name(double x) { \
        if (fegetround() != FE_TONEAREST || !isfinite(x) || fabs(x) > (limit)) return name(x); \
        return selected ? fma_##name(x) : base_##name(x); \
    }

ANGLE(sin, 1.0e8)
ANGLE(cos, 1.0e8)
ANGLE(tan, 16.)
ANGLE(asin, 1.)
ANGLE(acos, 1.)
ANGLE(atan, 16.)

extern double fma_atan2(double, double);
extern double base_atan2(double, double);
__declspec(dllexport) double angle_atan2(double y, double x) {
    if (fegetround() != FE_TONEAREST || !isfinite(x) || !isfinite(y)) return atan2(y, x);
    return selected ? fma_atan2(y,x) : base_atan2(y,x);
}

/* Keep both the UCRT call and the switch in this unwrapped DLL. The
 * angle_* functions above are also used directly in selected computations. */
__declspec(dllexport) double angle_hypot(double,double);
#define ROTATE1(name) \
    __declspec(dllexport) double angle_rotation_##name(double x) { \
        return angle_precise_rotations() ? angle_##name(x) : name(x); \
    }
#define ROTATE2(name) \
    __declspec(dllexport) double angle_rotation_##name(double x, double y) { \
        return angle_precise_rotations() ? angle_##name(x,y) : name(x,y); \
    }
ROTATE1(sin)
ROTATE1(cos)
ROTATE1(tan)
ROTATE1(asin)
ROTATE1(acos)
ROTATE1(atan)
ROTATE2(atan2)
ROTATE2(hypot)
