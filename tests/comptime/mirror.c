// Independent host ABI oracle for layout.nbl.
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>

typedef struct { int64_t x, y; } Point;
typedef struct { int64_t tag; } Flag;
typedef struct {
    int64_t tag;
    union { Point position; int64_t number; } payload;
} Data;
typedef struct { Flag flag; Data data; Point end; } Packet;

_Static_assert(sizeof(int64_t) == 8 && _Alignof(int64_t) == 8, "requires 64-bit i64 ABI");

int main(void) {
    const size_t values[] = {
        sizeof(int64_t), _Alignof(int64_t),
        sizeof(Point), _Alignof(Point), offsetof(Point, x), offsetof(Point, y),
        sizeof(Flag), sizeof(Data), _Alignof(Data),
        sizeof(Packet), _Alignof(Packet), offsetof(Packet, data), offsetof(Packet, end),
        offsetof(Packet, end) + sizeof(Point),
        sizeof(Point[3]), sizeof(Packet[_Alignof(Data)]),
        0, INT64_MAX - (INT64_MAX % sizeof(int64_t))
    };
    for (size_t i = 0; i < sizeof(values) / sizeof(values[0]); ++i)
        printf("%zu\n", values[i]);
    return 0;
}
