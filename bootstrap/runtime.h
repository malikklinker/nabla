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
    // Count byte columns and LF-delimited lines only on failure.
    size_t line = 1, start = 0;
    for (size_t i = 0; i < pos; ++i) {
        if (input[i] == '\n') {
            ++line;
            start = i + 1;
        }
    }
    fprintf(stderr, "E001 byte %zu (line %zu, column %zu): %s\n",
            pos, line, pos - start + 1, reason);
    // Keep tabs aligned and avoid printing terminal control sequences.
    for (size_t i = start; i < length && input[i] != '\n'; ++i) {
        unsigned char c = input[i];
        if (c == '\r' && i + 1 < length && input[i + 1] == '\n') break;
        fputc(c == '\t' || (c >= 32 && c <= 126) ? c : '?', stderr);
    }
    fputc('\n', stderr);
    for (size_t i = start; i < pos; ++i)
        fputc(input[i] == '\t' ? '\t' : ' ', stderr);
    fputs("^\n", stderr);
    exit(1);
}
// Fixed slots keep handles stable and bound total storage without an allocator.
enum { BYTE_SLOTS = 8, BYTE_LIMIT = 1048576 };
typedef struct {
    I size;
    unsigned char data[BYTE_LIMIT];
} ByteBuffer;
static ByteBuffer buffers[BYTE_SLOTS];
static I buffer_count;

static _Noreturn void storage_error(const char *reason) {
    fprintf(stderr, "E002 storage: %s\n", reason);
    exit(1);
}

static ByteBuffer *buffer_for(I handle) {
    if (handle < 1 || handle > buffer_count) storage_error("invalid handle");
    return &buffers[handle - 1];
}

static void check_size(I size) {
    if (size < 0 || size > BYTE_LIMIT) storage_error("invalid size");
}

I n_bytes_new(I size) {
    check_size(size);
    if (buffer_count == BYTE_SLOTS) storage_error("too many buffers");
    // Each statically zero-initialized slot is issued only once.
    buffers[buffer_count].size = size;
    return ++buffer_count;
}

I n_bytes_len(I handle) {
    return buffer_for(handle)->size;
}

I n_bytes_resize(I handle, I size) {
    ByteBuffer *buffer = buffer_for(handle);
    check_size(size);
    if (size > buffer->size) {
        memset(buffer->data + buffer->size, 0, size - buffer->size);
    }
    buffer->size = size;
    return 0;
}

static unsigned char *byte_at(I handle, I index) {
    ByteBuffer *buffer = buffer_for(handle);
    if (index < 0 || index >= buffer->size) storage_error("index out of bounds");
    return &buffer->data[index];
}

I n_bytes_get(I handle, I index) {
    return *byte_at(handle, index);
}

I n_bytes_set(I handle, I index, I value) {
    unsigned char *dest = byte_at(handle, index);
    if (value < 0 || value > 255) storage_error("invalid byte");
    *dest = (unsigned char)value;
    return 0;
}

I n_main(void);
int main(void) {
    I status = n_main();
    return fflush(stdout) == EOF ? 74 : (int)(status & 255);
}
