# Resizing a series of region words

**Question.** A filter reads bytes until EOF and keeps only nonzero
samples. Can it grow an i64 result of unknown length, distinguish a failed
growth from an empty result and still use a fixed numerical window?
[The client](native.nbl) does that and sums the squares of the kept samples.

[std.vector](../../../spec/vector.md) already supports push, pop and
truncate. Its copies share a length and a preallocated hosted buffer.
[std.words](../../../spec/words.md) provides fixed arena slices without
a separate logical length. Here the caller chooses a
[region](../../../spec/regions.md). Growth can
require a **second fixed allocation** from the same bounded arena, even
when the logical length stays the same. [series.nbl](series.nbl) is an
ordinary experimental module built on the unchanged [fixed words and
windows](../fixed-view/words.nbl). Each allocation keeps its original
extent. No new storage primitive, compiler mode or library API is needed.

## Run it

From the repository root with the normal native prerequisites and Python
3.10+, run the two-generation comparison or try the client directly. Stage
the sibling module beside the experiment for the relative import.

```sh
python3 -B docs/research/resizable/check.py

work=$(mktemp -d)
cp docs/research/fixed-view/words.nbl docs/research/resizable/{series,native}.nbl "$work/"
./nabla build "$work/native.nbl" -o "$work/samples"
printf '\005\003\000\001\000\002\003' | "$work/samples"  # 3 3 14
printf '\005\000\001\001\000\002\003' | "$work/samples"  # full
```

The first three bytes are payload budget in words, initial reserve and
growth increment. Zero increment forbids further allocation. The remaining
bytes are the input. Success prints length, capacity and energy. Failure to
reserve prints `full`. The client adds 24 bytes for marker, alignment and
control. The payload budget bounds the number of kept samples by 255.

**Measured** for input 1, 0, 2, 3 and five payload words, counting only
successful payload grants. The [arena](../../../spec/arena.md) retains old
allocations until reset.

| Initial reserve | Increment | Words granted in order | Result |
| ---: | ---: | --- | --- |
| 3 | 0 | 3 | 3 3 14 |
| 0 | 1 | 1, 2 | full on request for 3 |
| 0 | 2 | 2 | full on request for 4 |
| 0 | 4 | 4 | 3 4 14 |

With three words available, the first row still succeeds and the last
fails. A larger increment can thus hurt even before the first append.
Doubling capacity would also be a caller choice. From capacity two with
three words remaining, requesting three fits and doubling fails.

## Local contract under test

`series_edit(s, target, n, fill)` requests a minimum capacity and a new
length. Arguments evaluate once left to right. On success use the
descriptor in `Edit.Applied`. The capacity is the extent of its private
`Words`. The descriptor stores length separately. The client can choose
reserve alone by passing the old length, resize within existing capacity
with target zero or exact growth with target n. The experiment never
shrinks capacity.

1. Check the current descriptor. Reject either count outside 0 through
   2^60 − 1 with InvalidLayout before scaling. If n exceeds both target
   and current capacity, return Exhausted. An unchanged length and
   sufficient capacity give a no-op, even while pinned.
2. A live pin blocks a structural edit with `Edit.Busy`. Check revision
   exhaustion before allocating. If target exceeds capacity, ask the
   region for a fresh target-sized buffer. A failed grant leaves the old
   length, capacity, elements, views and arena usage unchanged.
3. On relocation copy the first min(old length, n) elements in increasing
   order. Within capacity that prefix is already in place. Fill every
   newly exposed element, including after shrink and regrowth. Never
   expose spare capacity through set or view. Publish the next revision
   only after the data is ready.

These steps assume issued records, a live region, sequential use and no
intervening reset, callback or raw storage mutation. The copy indices are
below both extents. The fill starts at the old length and runs only below
n, which fits the new extent. The checked accesses after a grant therefore
have no expected failure in this domain. There is no rollback protocol
for an interrupted copy. Moving revision publication ahead of allocation
would make the prior descriptor stale on exhaustion.

## Which views can cross an edit?

Both alternatives use a private fixed `Window`. Suppose s holds [7, 9]
with capacity two and room for three more words. Run these two examples
independently from that state.

```nabla
fn retry_after_end(s: Series, pin: Lens) -> ArenaError!i64 {
    let blocked = try series_edit(s, 3, 3, 12);
    if (match blocked { Edit.Busy => 0, Edit.Applied(v) => 1 }) { return 1; }
    try lens_end(pin);
    let retry = try series_edit(s, 3, 3, 12);
    return match retry { Edit.Applied(v) => try series_len(v), Edit.Busy => 0 };
}

fn pinned_example(s: Series) -> ArenaError!i64 {
    return match try series_pin(s, 1, 1) {
        Opening.Granted(pin) => try retry_after_end(s, pin), Opening.Occupied => 0
    };
}
```

This returns 3. Ending a pin invalidates its copies. A second pin while
one is active reports Occupied. Pinning prevents structural change only.
Element writes remain visible. Pinning one series leaves another in the
same region free to grow if space permits.

```nabla
fn tracked_example(s: Series) -> ArenaError!i64 {
    let tracked = try series_view(s, 1, 1);
    let edit = try series_edit(s, 3, 3, 12);
    let next = match edit { Edit.Applied(v) => v, Edit.Busy => s };
    let old = lens_read(tracked, 0);  // Err(Stale)
    if (match old { Ok(v) => 1, Err(e) => 0 }) { return 1; }
    return try lens_read(try series_view(next, 1, 1), 0);  // 9
}
```

The second edit proceeds immediately. Reacquiring the same range after
shrinking to length one would give Bounds. With only **23 bytes** left
for this 24-byte growth, the edit instead produces Exhausted and the old
tracked read still returns 9. A successful reserve without a length change
and a length change without relocation each invalidate tracked views here.
In particular, shrinking then regrowing to the original length cannot
revive one.

The experiment spends two fixed words per series on a shared revision
and pin serial. A descriptor copy has the original revision. It can
observe writes until a structural change, then reports Stale. This is a
local comparison convention. A shared mutable descriptor would let the
same copy see the new length instead. A positive serial marks a pin and
its negative marks the last ended pin. Reopening changes the serial, so
a delayed read sees Stale and a delayed end cannot release a later pin.
Counters retire before overflow.
Discarding the only replacement descriptor loses access to the current
series. Abandoning an active pin can block edits until the region closes.
Neither obligation is checked statically.

## Evidence and limits

**Measured** on x86-64 Linux with GCC 14.2 and Python 3.12.14. Both
generations matched 288 streams, 55 sequences, five rejections and two
controls each. Counter retirement was not exercised.

[check.py](check.py) uses the [pinned build](../scalar-mlir/first.sh) to
compile both clients twice and compare the generated C. The stream oracle
computes cumulative demand by an arithmetic series. The [sequence
driver](probe.nbl) reports statuses, arena usage and both series in full
after each operation. Its independent Python model replaces lists and
uses object identity. Cases include zero, one byte short, exact fits,
signed extrema, capacity-only relocation, shrink and refill, equal words,
and two series sharing an arena. Five invalid native clients check type
and representation boundaries. Two compilable edits exchange argument
markers or redirect a pin to an equal-valued series. The former changes
only the trace, leaving the input reads in place. The latter changes
which edit can proceed.

This tests actual native Nabla under the existing hosted limits. The
fixed-view MLIR probe recognizes one fixed kernel and cannot represent
this protocol. A separate handwritten MLIR simulation would leave the
source operations untested. The stock CPU checks remain independent
regressions for the existing experiments. These finite observations
establish no general equivalence, security or performance result. The
clients keep views inside the region. General escape checking, automatic
release and concurrent edits are outside the experiment.

**Recommendation for the next test.** Keep reserve explicit and compare
pinning with explicit refresh on an early-returning filter. Count the
cleanup sites and verify whether a subsequent resize succeeds. The
[resource design](../../language/resources.md) leaves allocation and
lifetimes separate. This comparison selects no permanent growth policy,
view or alias rules, ownership, exclusivity, lifetime inference, syntax,
ABI, executable graph, trust model or device behavior.
