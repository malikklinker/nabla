// Hosted seed ABI. The input cursor and output stream are byte oriented.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
typedef long long I;
_Static_assert(sizeof(I) == 8, "64-bit integers required");
static unsigned char input[1048577];
static size_t pos, length;
static int loaded;
static void read_input(void) {
    if (loaded) return;
    loaded = 1;
    length = fread(input, 1, sizeof input, stdin);
    if (ferror(stdin) || length == sizeof input) {
        fputs("input exceeds 1 MiB or read failed\n", stderr);
        exit(74);
    }
}

I n_at(I offset) {
    read_input();
    if (offset < 0 || (uint64_t)offset >= length - pos) return -1;
    return input[pos + offset];
}
I n_step(void) {
    read_input();
    if (pos < length) ++pos;
    return 0;
}
I n_starts(const char *s) {
    read_input();
    size_t n = strlen(s);
    return n <= length - pos && memcmp(input + pos, s, n) == 0;
}
I n_emit(const char *s) {
    if (fputs(s, stdout) == EOF) exit(74);
    return 0;
}
I n_put(I c) {
    if (putchar((unsigned char)c) == EOF) exit(74);
    return 0;
}
I n_fail(const char *reason) {
    fprintf(stderr, "E001 byte %zu: %s\n", pos, reason);
    exit(1);
}
I n_main(void);
int main(void) {
    I status = n_main();
    return fflush(stdout) == EOF ? 74 : (int)(status & 255);
}
