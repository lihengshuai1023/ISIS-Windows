/* Short angles in CSPICE vrotv are common during CK interpolation.
 * The MinGW x87 cos/sincos path rounds via extended precision. A one-ulp
 * discrepancy in cos can affect several entries of a state transform.
 * Evaluate the small correction to 1 directly in binary64. For |x| <=
 * 2^-8 the first omitted Taylor term is <= 2^-64 / 8! (< 1.4e-24).
 * This is local to vrotv. The platform libm handles other arguments.
 */
#include <math.h>

double isis_rotation_cos(double angle) {
    if (fabs(angle) <= 1.0 / 256.0) {
        const double x = angle * angle;
        return 1.0 + x * (-0.5 + x * (1.0 / 24.0 - x / 720.0));
    }
    return cos(angle);
}
