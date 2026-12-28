/* SPDX-License-Identifier: LGPL-2.1-or-later
 * Windows adapter, 2026-12-28. Keep the dispatcher on the baseline x64 ISA.
 * The extra instructions are isolated in their own translation units.
 */
#include <math.h>
#include <fenv.h>
#include <cpuid.h>
#include <windows.h>

static int selected;
static int supports_fma(void) {
    unsigned a, b, c, d;
    const unsigned flags = bit_FMA | bit_OSXSAVE | bit_AVX;
    if (!__get_cpuid(1, &a, &b, &c, &d) || (c & flags) != flags) return 0;
    __asm__ volatile ("xgetbv" : "=a" (a), "=d" (d) : "c" (0));
    return (a & 6u) == 6u;
}
BOOL WINAPI DllMain(HINSTANCE module, DWORD why, LPVOID reserved) {
    if (why == DLL_PROCESS_ATTACH) selected = supports_fma();
    return TRUE;
}
__declspec(dllexport) int angle_fma(void) { return selected; }

#define ANGLE(name) \
    extern double fma_##name(double); \
    extern double base_##name(double); \
    __declspec(dllexport) double angle_##name(double x) { \
        if (fegetround() != FE_TONEAREST || !isfinite(x) || fabs(x) > 16.) return name(x); \
        return selected ? fma_##name(x) : base_##name(x); \
    }

ANGLE(sin)
ANGLE(cos)
ANGLE(tan)
ANGLE(atan)

extern double fma_atan2(double, double);
extern double base_atan2(double, double);
__declspec(dllexport) double angle_atan2(double y, double x) {
    if (fegetround() != FE_TONEAREST || !isfinite(x) || !isfinite(y)) return atan2(y, x);
    return selected ? fma_atan2(y,x) : base_atan2(y,x);
}
