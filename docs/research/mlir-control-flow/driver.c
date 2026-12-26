// Link the lowered functions to the same byte output and decimal printer as Nabla.
#include "bootstrap/runtime.h"

I both(I x);
I either(I x);
I sequence(I x);
I eager(I x);

static void result(I value) {
    n_decimal(value);
    n_put(10);
}

I n_main(void) {
    I x;
    if (scanf("%lld", &x) != 1) return 1;
    result(both(x));
    result(either(x));
    result(sequence(x));
    result(eager(x));
    return 0;
}
