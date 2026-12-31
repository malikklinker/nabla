"""Map a bounded subset of the MLIR 19 printer's output to named observations."""
import re

from check import readback, run


def require(test, message):
    if not test:
        raise ValueError(message)


def mark(raw, sites):
    """Name *definitions* in the emitted text, never incoming uses or transfers."""
    seen = set()
    lines = raw.splitlines()
    for i, line in enumerate(lines):
        fn = re.match(r"func.func @nabla_(\w+)\(", line)
        if fn:
            name = fn[1]
        label = re.match(r"\^((?:loop|join)\d*)\b", line)
        if not label:
            continue
        key = name + "." + label[1]
        require(key in sites and key not in seen, f"unexpected raw site {key}")
        seen.add(key)
        fields = sites[key]
        require(line.count(": i64") == len(fields), f"wrong raw width at {key}")
        if fields:
            names = iter(fields)
            lines[i] = re.sub(r": i64", lambda _: f': i64 loc("{key}.{next(names)}")', line)
        else:
            # The two empty() tests have no argument to carry a location.
            j = i + 1
            while not lines[j].startswith(("^", "  cf.", "  func.return")):
                j += 1
            require(lines[j].startswith("  cf.cond_br "), f"missing test at {key}")
            lines[j] += f' loc("{key}.test")'
    require(seen == sites.keys(), f"missing raw sites {sites.keys() - seen}")
    return "\n".join(lines)


def optimize(raw, sites, passes):
    # Stock parsing and verification precede observation. Compare *without*
    # locations to guard against the annotations affecting these rewrites.
    plain = run("mlir-opt", *passes, data=raw)
    named = run("mlir-opt", *passes, "--mlir-print-debuginfo", "--mlir-print-local-scope",
                data=mark(raw, sites))
    require(readback(plain) == readback(named), "locations changed optimized readback")
    return functions(plain), functions(named)


def functions(module):
    # jit_module adds a caller and a declaration in an implicit module.
    lines = module.rstrip().splitlines()
    require(lines[0] == "module {" and lines[-1].startswith("}"), "unexpected MLIR module")
    return "\n".join(lines[1:-1])


def report(tag, values):
    marker = f"%site{tag}"
    lines = [f"    {marker} = arith.constant {tag} : i64"]
    for value in [marker, *values]:
        lines.append(f"    func.call @report({value}) : (i64) -> ()")
    return "\n".join(lines)


def split_entry(prefix, function, header, fields, tag):
    """Only the pair fixture's leading diamond, collapsed into the first loop."""
    # Check actual successors, not predecessor comments or the order of visits.
    edges = re.findall(r"^    cf\..*$", prefix, re.M)
    labels = re.findall(r"^  (\^bb\d+):", prefix, re.M)
    require(len(labels) == 1 and len(edges) == 2 and
            edges[0].startswith("    cf.cond_br ") and
            re.findall(r"\^bb\d+", edges[0]) == [labels[0], header] and
            edges[1].startswith(f"    cf.br {header}("), "unsupported entry diamond")
    incoming = [line for line in function.splitlines()
                if line.startswith("    cf.") and header + "(" in line]
    require(len(incoming) == 3 and incoming[:2] == edges and
            incoming[2].startswith(f"    cf.br {header}("), "unsupported header predecessors")
    args = ["%entry_" + field for field in fields]
    params = ", ".join(arg + ": i64" for arg in args)
    types = ", ".join(["i64"] * len(args))
    return (prefix.replace(header + "(", "^observe(") +
            f"  ^observe({params}):\n{report(tag, args)}\n"
            f"    cf.br {header}({', '.join(args)} : {types})\n")


def probe(named, view, tags, *, entry=None, wrong=False):
    """Require exactly the requested per-site fields. Never infer the view from data."""
    seen = set()
    output = []
    for function in re.split(r"(?=^  func.func @)", named, flags=re.M):
        if not function:
            continue
        name = re.match(r"  func.func @nabla_(\w+)\(", function)[1]
        lines = []
        for line in function.splitlines():
            if line.startswith("    return "):
                # The caller will print the result. A zero tag terminates each row.
                line = "    func.call @report(%end) : (i64) -> ()\n" + line
            if line.startswith("  func.func "):
                line += "\n    %end = arith.constant 0 : i64"
            if line.startswith("    cf.cond_br "):
                test = re.search(r'loc\("(\w+\.loop\d*)\.test"\)', line)
                if test:
                    key = test[1]
                    require(key.startswith(name + ".") and key not in seen and
                            view.get(key) == (), f"unexpected empty test {key}")
                    seen.add(key)
                    line = report(tags[key], []) + "\n" + line
            if line.startswith("  ^"):
                args = re.findall(r'(%\w+): i64 loc\("(\w+\.\w+)\.(\w+)"\)', line)
                if args:
                    key = args[0][1]
                    slots = {field: value for value, _, field in args}
                    require(key.startswith(name + ".") and key not in seen and
                            all(site == key for _, site, _ in args) and
                            len(slots) == len(args) == line.count(": i64") and
                            key in view and set(view[key]) == slots.keys(),
                            f"ambiguous or unexpected mapping at {key}: {slots}")
                    seen.add(key)
                    if entry and key == entry[1]:
                        join = entry[0]
                        require(join not in seen and tuple(slots) == view[join],
                                "wrong merged join layout")
                        seen.add(join)
                        if wrong:  # Negative control: counts the latch as a join.
                            line += "\n" + report(tags[join], slots.values())
                        else:
                            header = line.strip().split("(")[0]
                            prefix = "\n".join(lines) + "\n"
                            lines = split_entry(prefix, function, header, view[join],
                                                tags[join]).splitlines()
                    line += "\n" + report(tags[key], [slots[f] for f in view[key]])
            lines.append(line)
        output.extend(lines)
    require(seen == view.keys(), f"unmapped sites {view.keys() - seen}")
    return "\n".join(output)
