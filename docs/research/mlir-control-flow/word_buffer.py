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

    require(len(fn.params) == 5 and len(fn.before) == 7 and not fn.after,
            "four words, count, allocation, four stores and two initializers")
    alloc, *stores, counter, total = fn.before
    handle = alloc.target
    require(len({*fn.params, handle, counter.target, total.target}) == 8,
            "distinct declarations")
    require(alloc.kind == "let" and alloc.rhs.op == "bytes_new"
            and literal(alloc.rhs.children[0], 32), "immutable fresh 32-byte buffer")
    for index, store in enumerate(stores):
        require(store.kind == "discard" and store.rhs.op == "store64", "store64 statement")
        base, offset, value = store.rhs.children
        require(reads(base, handle) and literal(offset, 8 * index)
                and value.op == "read" and value.value in fn.params[:4],
                f"word parameter stored at byte {8 * index} of this buffer")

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
    require(update.target == total.target and update.rhs.op in ("+", "-")
            and reads(update.rhs.children[0], total.target) and reads(fn.result, total.target),
            "accumulator update and return")
    load = update.rhs.children[1]
    require(load.op == "load64" and reads(load.children[0], handle), "load64 of this buffer")
    offset = load.children[1]
    require(offset.op == "*" and literal(offset.children[1], 8), "word index scaled by eight")
    index = offset.children[0]
    require(index.op == "-", "index difference")
    lhs, rhs = index.children
    # The read precedes the decrement, so 1 <= counter <= 4 here.
    require((reads(lhs, counter.target) and literal(rhs, 1))
            or (literal(lhs, 4) and reads(rhs, counter.target)), "counter - 1 or 4 - counter")
