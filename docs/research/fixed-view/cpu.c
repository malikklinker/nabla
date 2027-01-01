// Test-only x86-64 host for the stock flattened memref and two i64 results.
#include <stdint.h>
#include <stdio.h>
#include <inttypes.h>

typedef int64_t I;
typedef struct { I status, value; } Result;
typedef Result Kernel(void *, void *, I, I, I, I, I, I, I, I);
extern Kernel kernel, traced;

void record(I kind, I index, I value) {
    printf("%" PRId64 " %" PRId64 " %" PRId64 " ", kind, index, value);
}

int main(void) {
    I cap, n, first, count, a, b;
    while (scanf("%" SCNd64 "%" SCNd64 "%" SCNd64 "%" SCNd64 "%" SCNd64 "%" SCNd64,
                 &cap, &n, &first, &count, &a, &b) == 6) {
        if (cap < 0 || cap > 256) return 1;
        for (int trace = 0; trace < 2; ++trace) {
            I arena[34];
            for (int i = 0; i < 34; ++i) arena[i] = -85;
            I *p = arena + 1;
            Result r = (trace ? traced : kernel)(p, p, 0, cap, 1, n, first, count, a, b);
            if (arena[0] != -85) return 2;
            for (int i = 1 + cap / 8; i < 34; ++i)
                if (arena[i] != -85) return 3;
            printf("%" PRId64 " %" PRId64 "\n", r.status, r.value);
        }
    }
    return 0;
}
