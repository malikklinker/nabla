"""Discharge the fixed-buffer premises over the native parser's events."""
from capture import Statement, check_bound


def check_buffer(fn):
    def require(ok, why):
        if not ok:
            raise ValueError(f"{fn.name}: expected {why}")

    def literal(node, value):
        return node.op == "literal" and node.value == value

    def reads(node, binding):
        return node.op == "read" and node.value == binding

    require(len(fn.params) in (5, 9), "one or two groups of four words and a count")
    paired = len(fn.params) == 9
    count = 2 if paired else 1
    require(len(fn.before) == 5 * count + 2 and not fn.after,
            "allocations, four stores per buffer and two initializers")
    allocations = fn.before[:count]
    stores = fn.before[count:-2]
    counter, total = fn.before[-2:]
    handles = [alloc.target for alloc in allocations]
    declarations = (*fn.params, *handles, counter.target, total.target)
    require(len(set(declarations)) == len(declarations), "distinct declarations")
    for alloc in allocations:
        require(alloc.kind == "let" and alloc.rhs.op == "bytes_new"
                and literal(alloc.rhs.children[0], 32), "immutable fresh 32-byte buffer")

    # For the paired case, allow interleaving and permutation. Each store
    # consumes exactly one slot and keeps its own captured value operand.
    remaining = {(handle, offset) for handle in handles for offset in range(0, 32, 8)}
    for index, store in enumerate(stores):
        require(store.kind == "discard" and store.rhs.op == "store64", "store64 statement")
        base, offset, value = store.rhs.children
        slot = base.value, offset.value
        require(base.op == "read" and offset.op == "literal" and slot in remaining
                and (paired or offset.value == 8 * index)
                and value.op == "read" and value.value in fn.params[:-1],
                "word parameter at a unique aligned slot of a local buffer")
        remaining.remove(slot)

    # Recheck the counted-loop rule here too. A caller could supply a
    # modified capture to lower() without going through the parser again.
    loop = fn.loop
    check_bound(loop, fn.before)
    require(counter.kind == "var" and total.kind == "var" and literal(total.rhs, 0)
            and reads(loop.test.children[0], counter.target)
            and literal(loop.test.children[1], 0), "counter > 0 and zero accumulator")
    seed, limit = counter.rhs.children
    require(reads(seed, fn.params[-1]) and literal(limit.children[1], 5), "count * (count < 5)")
    require(len(loop.body) == 2 and all(isinstance(s, Statement) and s.kind == "set"
                                        for s in loop.body), "update then decrement")
    update, step = loop.body
    require(step.target == counter.target and literal(step.rhs.children[1], 1),
            "unit decrement last")
    operators = ("+",) if paired else ("+", "-")
    require(update.target == total.target and update.rhs.op in operators
            and reads(update.rhs.children[0], total.target) and reads(fn.result, total.target),
            "accumulator update and return")
    term = update.rhs.children[1]
    if paired:
        require(term.op == "*", "product of two loads")
        loads = term.children
    else:
        loads = (term,)
    unused = set(handles)
    for load in loads:
        require(load.op == "load64" and load.children[0].op == "read"
                and load.children[0].value in unused, "one load64 per local buffer")
        unused.remove(load.children[0].value)
        offset = load.children[1]
        require(offset.op == "*" and literal(offset.children[1], 8), "word index scaled by eight")
        index = offset.children[0]
        require(index.op == "-", "index difference")
        lhs, rhs = index.children
        # The read precedes the decrement, so 1 <= counter <= 4 here.
        require((reads(lhs, counter.target) and literal(rhs, 1))
                or (literal(lhs, 4) and reads(rhs, counter.target)), "counter - 1 or 4 - counter")
