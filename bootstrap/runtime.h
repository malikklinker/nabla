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
// The parser can attach context immediately before its first fatal error.
// Keep the cursor unchanged so legacy snapshot locations remain stable.
static I primary_start = -1, primary_end, related_start = -1, related_end;
static I expected_type, actual_type, expected_count, actual_count;
static int has_types, has_counts;
static char delimiter[2];
// One bit per source byte, in declaration order.
static unsigned char missing[sizeof input / 8 + 1];
static int has_missing, missing_ok, missing_err;

I n_diag_range(I start, I end) {
    primary_start = start;
    primary_end = end;
    return 0;
}
I n_diag_related(I start, I end) {
    related_start = start;
    related_end = end;
    return 0;
}
I n_diag_types(I expected, I actual) {
    has_types = 1;
    expected_type = expected;
    actual_type = actual;
    return 0;
}
I n_diag_arity(I expected, I actual) {
    has_counts = 1;
    expected_count = expected;
    actual_count = actual;
    return 0;
}
I n_diag_missing(I start) {
    if (start == -1) missing_ok = 1;
    if (start == -2) missing_err = 1;
    if (start >= 0 && (uint64_t)start < length) {
        missing[start / 8] |= 1u << (start % 8);
        has_missing = 1;
    }
    return 0;
}
I n_diag_expected(I c) {
    if (c >= 32 && c <= 126) delimiter[0] = (char)c;
    return 0;
}

static const struct {
    const char *reason, *code, *help;
} catalog[] = {
    {"unknown name", "E010", "Check the spelling or declare the name before using it."},
    {"duplicate or shadowed name", "E011", "Choose a name that is unused in the current scope."},
    {"duplicate member", "E011", "Give each member a distinct name."},
    {"read during initialization", "E012", "Use a value defined before this initializer."},
    {"cannot assign to let", "E013", "Change `let` to `var` at the binding to allow reassignment."},
    {"runtime dependency in comptime", "E100", "Use literals, layout queries and pure integer operators, or evaluate this expression at runtime."},
    {"offset_of requires a record", "E101", "Pass a record type and one of its field names."},
    {"type layout overflow", "E102", "Reduce the number or size of fields in this type."},
    {"unknown member", "E014", "Check the members declared on this type."},
    {"reserved name", "E015", "Choose a name that is not reserved by the runtime."},
    {"type mismatch", "E020", "Use a value of the expected type."},
    {"wrong argument count", "E021", "Pass one argument for each parameter in declaration order."},
    {"value is not callable", "E022", "Use a function or record constructor here."},
    {"expected i64", "E023", "Use `i64` or a previously declared type."},
    {"wrong enum in pattern", "E024", "Use a variant of the matched enum."},
    {"non-exhaustive match", "E030", "Add an arm for each missing variant."},
    {"duplicate match arm", "E031", "Keep only one arm for this variant."},
    {"unhandled result", "E040", "Match the result with Ok and Err or propagate the error with try."},
    {"defer requires an infallible function call", "E041", "Call an infallible cleanup function after `defer`."},
    {"fail requires a fallible function", "E042", "Declare the error enum in the function return type."},
    {"error type must be an enum", "E043", "Declare an enum to the left of `!`."},
    {"try requires a fallible function", "E044", "Handle the result with a match or declare a fallible return type."},
    {"try requires a result", "E045", "Use `try` on a fallible call."},
    {"incompatible error type", "E046", "Match the result and translate the error explicitly."},
    {"unexpected variant payload", "E047", "Remove the payload from this enum variant."},
    {"integer exceeds i64", "E050", "The largest i64 literal is 9223372036854775807."},
    {"leading zero", "E051", "Remove the leading zero."},
    {"missing main", "E060", "Define `fn main() -> i64` as the entry point."},
    {"missing return", "E061", "Return a value on every path through this function."},
    {"unused local", "E062", "Use this binding or remove it, preserving any side effects."},
    {"expected delimiter", "E001", "Insert the expected delimiter before this point."},
    {NULL, "E001", ""}
};

// Escape arbitrary fail() text, including terminal controls, for one JSON line.
static void json_text(const char *text) {
    for (const unsigned char *p = (const unsigned char *)text; *p; ++p) {
        if (*p < 32 || *p > 126 || *p == '"' || *p == '\\')
            fprintf(stderr, "\\u%04x", (unsigned)*p);
        else fputc(*p, stderr);
    }
}

static void diagnostic_name(I offset) {
    if (offset == -1) { fputs("i64", stderr); return; }
    for (; offset >= 0 && (uint64_t)offset < length; ++offset) {
        unsigned char c = input[offset];
        if (!(c == '_' || (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z')
              || (c >= '0' && c <= '9'))) break;
        fputc(c, stderr);
    }
}

static int valid_range(I start, I end) {
    return start >= 0 && end >= start && (uint64_t)end <= length;
}

static void diagnostic_json(const char *reason) {
    size_t i = 0;
    while (catalog[i].reason && strcmp(reason, catalog[i].reason)) ++i;
    if (!valid_range(primary_start, primary_end))
        n_diag_range(pos, pos + (pos < length));
    fprintf(stderr, "{\"code\":\"%s\",\"start\":%lld,\"end\":%lld,\"message\":\"",
            catalog[i].code, primary_start, primary_end);
    int unknown_type = !strcmp(reason, "expected i64");
    json_text(unknown_type ? "unknown type" : reason);
    if (*delimiter) {
        fputs(" `", stderr);
        json_text(delimiter);
        fputs("`\",\"expected\":\"", stderr);
        json_text(delimiter);
    } else if (has_types) {
        fputs(": expected `", stderr);
        diagnostic_name(expected_type);
        fputs("`, found `", stderr);
        diagnostic_name(actual_type);
        fputc('`', stderr);
    } else if (has_counts) {
        fprintf(stderr, ": expected %lld, found %lld", expected_count, actual_count);
    } else if (missing_ok || missing_err) {
        fprintf(stderr, ": missing %s", missing_ok ? "`Ok`" : "`Err`");
        if (missing_ok && missing_err) fputs(", `Err`", stderr);
    } else if (has_missing) {
        const char *separator = ": missing ";
        for (size_t k = 0; k < length; ++k) {
            if (!(missing[k / 8] & (1u << (k % 8)))) continue;
            fprintf(stderr, "%s`", separator);
            diagnostic_name(k);
            fputc('`', stderr);
            separator = ", ";
        }
    } else if (primary_start < primary_end &&
               (unknown_type || !strcmp(reason, "unknown name") || !strcmp(reason, "unknown member"))) {
        fputs(" `", stderr);
        diagnostic_name(primary_start);
        fputc('`', stderr);
    }
    fputs("\",\"help\":\"", stderr);
    if (!strcmp(reason, "unknown name") && valid_range(related_start, related_end)) {
        fputs("did you mean `", stderr);
        diagnostic_name(related_start);
        fputs("`?", stderr);
    } else {
        json_text(catalog[i].help);
    }
    fputc('"', stderr);
    if (valid_range(related_start, related_end))
        fprintf(stderr, ",\"related\":{\"start\":%lld,\"end\":%lld,\"message\":\"%s\"}",
                related_start, related_end,
                !strcmp(reason, "type mismatch") || !strcmp(reason, "unhandled result")
                    ? "parameter type declared here" : "first defined here");
    fputs("}\n", stderr);
}

I n_fail(const char *reason) {
    const char *mode = getenv("NABLA_DIAGNOSTICS");
    if (mode && !strcmp(mode, "1")) {
        diagnostic_json(reason);
        exit(1);
    }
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

// Source spans use half-open byte offsets. Never copy past the input.
I n_source_byte(I offset) {
    read_input();
    if (offset < 0 || (uint64_t)offset >= length) return -1;
    return input[offset];
}

I n_library_mode(void) {
    const char *mode = getenv("NABLA_LIBRARY");
    return mode && strcmp(mode, "1") == 0;
}

I n_cursor(void) { return (I)pos; }

// The LSP reads the optional side channel, never generated C or string literals.
I n_span(I start, I end) {
    if (printf("/*@%lld:%lld*/", start, end) < 0) exit(74);
    if (getenv("NABLA_REPORT_SPANS"))
        fprintf(stderr, "span %lld %lld\n", start, end);
    return 0;
}

I n_source_slice(I start, I end) {
    read_input();
    if (start < 0 || end < start || (uint64_t)end > length)
        storage_error("invalid source span");
    size_t size = (size_t)(end - start);
    if (fwrite(input + start, 1, size, stdout) != size) exit(74);
    return 0;
}

I n_decimal(I value) {
    if (printf("%lld", value) < 0) exit(74);
    return 0;
}

// Check the complete word before computing its address. Byte order is
// little endian even on a big-endian compiler host.
static unsigned char *word_at(I handle, I offset) {
    ByteBuffer *buffer = buffer_for(handle);
    if (offset < 0 || offset > buffer->size - 8)
        storage_error("word out of bounds");
    return buffer->data + offset;
}

I n_load64(I handle, I offset) {
    unsigned char *p = word_at(handle, offset);
    uint64_t value = 0;
    for (int i = 7; i >= 0; --i) value = (value << 8) | p[i];
    return (I)value;
}

I n_store64(I handle, I offset, I value) {
    unsigned char *p = word_at(handle, offset);
    for (int i = 0; i < 8; ++i) p[i] = (unsigned char)((uint64_t)value >> (8*i));
    return 0;
}

I n_main(void);
int main(void) {
    I status = n_main();
    return fflush(stdout) == EOF ? 74 : (int)(status & 255);
}
