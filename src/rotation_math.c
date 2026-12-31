/* The linker redirects these calls only inside the native ISIS and CSPICE
 * libraries. The rest of the process and other Windows programs keep their
 * ordinary CRT. Do not call __real_* here. With the PE/COFF linker the
 * imported CRT jump stub can point back into __wrap_* indefinitely.
 * Dispatch inside a separate DLL that does not use --wrap.
 */
#define ONE(f) \
    __declspec(dllimport) double angle_rotation_##f(double); \
    double __wrap_##f(double x) { \
        return angle_rotation_##f(x); \
    }
#define TWO(f) \
    __declspec(dllimport) double angle_rotation_##f(double,double); \
    double __wrap_##f(double x, double y) { \
        return angle_rotation_##f(x,y); \
    }
ONE(sin)
ONE(cos)
ONE(tan)
ONE(asin)
ONE(acos)
ONE(atan)
TWO(atan2)
TWO(hypot)
