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
static void load_input(void) {
    loaded = 1;
    length = fread(input, 1, sizeof input, stdin);
    if (ferror(stdin) || length == sizeof input) {
        fputs("input exceeds 1 MiB or read failed\n", stderr);
        exit(74);
    }
}

// Keep the per-byte check small. Only the first access reads stdin,
// even if that read returns an empty input.
static inline void read_input(void) {
    if (!loaded) load_input();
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
// Only generated bodies are staged. Declarations can bypass the temporary
// file without changing its write position.
static _Noreturn void storage_error(const char *reason);
static FILE *staged;
static int staging;
static size_t staged_size;

I n_stage(I mode) {
    if (mode < 0 || mode > 2) storage_error("invalid staging mode");
    staging = mode == 1;
    if (staging && !staged) {
        staged = tmpfile();
        if (!staged) exit(74);
    }
    if (mode == 2 && staged) {
        if (fseek(staged, 0, SEEK_SET)) exit(74);
        unsigned char block[8192];
        while (staged_size) {
            size_t count = staged_size < sizeof block ? staged_size : sizeof block;
            if (fread(block, 1, count, staged) != count ||
                fwrite(block, 1, count, stdout) != count) exit(74);
            staged_size -= count;
        }
        if (fclose(staged) || fflush(stdout)) exit(74);
        staged = NULL;
    }
    return 0;
}

static void output_bytes(const void *data, size_t size) {
    if (staging) {
        if (size > 64 * 1024 * 1024 - staged_size)
            storage_error("staged output exceeds 64 MiB");
        staged_size += size;
    }
    if (fwrite(data, 1, size, staging ? staged : stdout) != size) exit(74);
}

I n_emit(const char *s) {
    output_bytes(s, strlen(s));
    return 0;
}
I n_put(I c) {
    unsigned char byte = (unsigned char)c;
    output_bytes(&byte, 1);
    return 0;
}
// The parser can attach context immediately before its first fatal error.
// Keep the cursor unchanged so legacy snapshot locations remain stable.
static I primary_start = -1, primary_end, related_start = -1, related_end;
static I instance_start = -1, instance_end;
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
I n_diag_instance(I start, I end) {
    instance_start = start;
    instance_end = end;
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
    {"cannot assign to constant", "E013", "Introduce a local `var` for values that change at runtime."},
    {"opaque record representation", "E113", "Use the operations exported by the module that declares this record."},
    {"escaping region borrow", "E112", "Keep this view inside the region or copy its bytes into longer-lived storage."},
    {"invalid region protocol", "E111", "Import std.region and use a function that propagates ArenaError."},
    {"cannot assign to let", "E013", "Change `let` to `var` at the binding to allow reassignment."},
    {"runtime dependency in comptime", "E100", "Use literals, layout queries and pure integer operators, or evaluate this expression at runtime."},
    {"offset_of requires a record", "E101", "Pass a record type and one of its field names."},
    {"negative array count", "E102", "Supply a nonnegative constant element count."},
    {"type layout overflow", "E102", "Reduce the array length or the number or size of fields in this type."},
    {"negative array length", "E103", "Use a nonnegative constant element count."},
    {"stale arena borrow", "E110", "Use the slice before resetting its arena or allocate a new slice after reset."},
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
    {"missing Binary evidence", "E080", "Register an implementation for this type before the call."},
    {"ambiguous Binary evidence", "E081", "Select an implementation explicitly with `using` after the type argument."},
    {"unregistered Binary implementation", "E082", "Choose a function registered for this type."},
    {"duplicate Binary implementation", "E083", "Remove the repeated registration."},
    {"wrong Binary implementation signature", "E084", "Use a function taking two values of the registered type and returning that type."},
    {"expected Binary", "E085", "Use Binary<T> to register a binary operation."},
    {"expected using", "E086", "Write using followed by the implementing function name."},
    {"mutable capture", "E090", "Copy the value into a let binding before capturing it."},
    {"escaping closure", "E091", "Pass the closure directly to an immediate callback parameter."},
    {"expected immediate callback", "E092", "Use the forwarding form fn map<T>(x: T, f: (T) -> T) -> T := f(x);"},
    {"expected inline closure", "E093", "Write an inline closure such as |x| x."},
    {"missing main", "E060", "Define `fn main() -> i64` as the entry point."},
    {"missing return", "E061", "Return a value on every path through this function."},
    {"unused local", "E062", "Use this binding or remove it, preserving any side effects."},
    {"expected explicit type argument", "E070", "Supply a concrete type argument at the call site."},
    {"unsupported generic constraint", "E071", "Remove the unsupported constraint or use a concrete type."},
    {"unused generic function", "E072", "Call the function with a concrete type or remove the unused declaration."},
    {"invalid type parameter", "E073", "Choose an identifier for the type parameter."},
    {"expected generic body", "E074", "Add a function body after the return type."},
    {"specialization limit", "E075", "Reduce the number of distinct type arguments used by generic calls."},
    {"unterminated generic body", "E076", "Close the generic function body before the end of the source file."},
    {"type parameter shadows declaration", "E077", "Rename the type parameter to avoid hiding an existing declaration."},
    {"expected delimiter", "E001", "Insert the expected delimiter before this point."},
    {"scalar IR requires a pure i64 expression", "E120", "Remove calls and runtime effects or use the C backend."},
    {"scalar IR requires an expression body", "E120", "Use := with a single i64 expression."},
    {"scalar IR requires a concrete function", "E120", "Use concrete i64 parameters and result."},
    {"scalar IR supports only constants and functions", "E120", "Limit declarations to integer constants and scalar functions."},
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
                !strcmp(reason, "escaping region borrow") ? "region declared here" :
                !strcmp(reason, "stale arena borrow") ? "arena reset here" :
                !strcmp(reason, "type mismatch") || !strcmp(reason, "unhandled result")
                    ? "parameter type declared here" : "first defined here");
    else if (valid_range(instance_start, instance_end))
        fprintf(stderr, ",\"related\":{\"start\":%lld,\"end\":%lld,\"message\":\"instantiated here\"}",
                instance_start, instance_end);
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

static inline ByteBuffer *buffer_for(I handle) {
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

I n_seek(I offset) {
    read_input();
    if (offset < 0 || (uint64_t)offset > length)
        storage_error("invalid source offset");
    pos = (size_t)offset;
    return 0;
}

// Prepend at most 20 bytes, including the sign. Take the magnitude in
// unsigned arithmetic so the minimum signed value is representable.
static char *prepend_decimal(char *end, I value) {
    uint64_t magnitude = (uint64_t)value;
    if (value < 0) magnitude = -magnitude;
    do {
        *--end = '0' + magnitude % 10;
        magnitude /= 10;
    } while (magnitude);
    if (value < 0) *--end = '-';
    return end;
}

// The LSP reads the optional side channel, never generated C or string literals.
I n_span(I start, I end) {
    char annotation[64];
    char *limit = annotation + sizeof annotation;
    char *p = limit - 2;
    memcpy(p, "*/", 2);
    p = prepend_decimal(p, end);
    *--p = ':';
    p = prepend_decimal(p, start);
    p -= 3;
    memcpy(p, "/*@", 3);
    output_bytes(p, (size_t)(limit - p));
    if (getenv("NABLA_REPORT_SPANS"))
        fprintf(stderr, "span %lld %lld\n", start, end);
    return 0;
}

I n_source_slice(I start, I end) {
    read_input();
    if (start < 0 || end < start || (uint64_t)end > length)
        storage_error("invalid source span");
    size_t size = (size_t)(end - start);
    output_bytes(input + start, size);
    return 0;
}

I n_decimal(I value) {
    char number[32];
    char *end = number + sizeof number;
    char *p = prepend_decimal(end, value);
    output_bytes(p, (size_t)(end - p));
    return 0;
}

// Check the complete word before computing its address. Byte order is
// little endian even on a big-endian compiler host.
static inline unsigned char *word_at(I handle, I offset) {
    ByteBuffer *buffer = buffer_for(handle);
    if (offset < 0 || offset > buffer->size - 8)
        storage_error("word out of bounds");
    return buffer->data + offset;
}

// On little-endian hosts with 8-bit bytes, memcpy handles unaligned words.
#if defined(__BYTE_ORDER__) && defined(__ORDER_LITTLE_ENDIAN__) && \
    __BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__ && __CHAR_BIT__ == 8
#define NABLA_MEMCPY_LE64 1
#else
#define NABLA_MEMCPY_LE64 0
#endif

I n_load64(I handle, I offset) {
    unsigned char *p = word_at(handle, offset);
#if NABLA_MEMCPY_LE64
    uint64_t value;
    memcpy(&value, p, sizeof value);
#else
    uint64_t value = 0;
    for (int i = 7; i >= 0; --i) value = (value << 8) | p[i];
#endif
    return (I)value;
}

I n_store64(I handle, I offset, I value) {
    unsigned char *p = word_at(handle, offset);
#if NABLA_MEMCPY_LE64
    uint64_t bits = (uint64_t)value;
    memcpy(p, &bits, sizeof bits);
#else
    for (int i = 0; i < 8; ++i) p[i] = (unsigned char)((uint64_t)value >> (8*i));
#endif
    return 0;
}
#undef NABLA_MEMCPY_LE64

I n_main(void);
int main(void) {
    I status = n_main();
    return fflush(stdout) == EOF ? 74 : (int)(status & 255);
}
