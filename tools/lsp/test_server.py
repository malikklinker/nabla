"""Run a complete framed session against a real Nabla compiler."""
import io
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from server import (_line_starts, analyze, byte_offset, declaration, definition, local_path,
                    position, receive, selection, selection_positions, selections, send)

assert position("∇😀".encode(), 7) == {"line": 0, "character": 3}

# Compare every byte boundary, including partial UTF-8 scalars and EOF.
for text in ("", "\n", "a\r\n\n∇😀\r\r\n", "é\r😀\r", "x\ry\n末"):
    source = text.encode()
    position_at = selection_positions(source)
    for offset in range(len(source) + 1):
        assert position_at(offset) == position(source, offset), (text, offset)

uri = "file:///unsaved%20example.nbl"
valid = "// ∇😀\r\nfn main() -> i64 := 1 + 2 * 3;"
broken = '// ∇\r\nfn main() -> i64 { let x = 123; return @; }'
messages = [
    dict(id=0, method="initialize", params={"capabilities": {}}),
    dict(method="initialized", params={}),
    dict(method="textDocument/didOpen", params={"textDocument": {
        "uri": uri, "languageId": "nabla", "version": 1, "text": broken}}),
]
for version, text in [(3, valid), (2, broken), (4, "fn main() -> i64 := 1")]:
    messages.append(dict(method="textDocument/didChange", params={
        "textDocument": {"uri": uri, "version": version}, "contentChanges": [{"text": text}]}))
    if version in (2, 4):
        messages.append(dict(id=version, method="textDocument/selectionRange", params={
            "textDocument": {"uri": uri}, "positions": [{"line": 1, "character": 24}]}))
end_point = {"line": 0, "character": 21}
action = dict(id=5, method="textDocument/codeAction", params={
    "textDocument": {"uri": uri}, "range": {"start": end_point, "end": end_point},
    "context": {"diagnostics": [], "only": ["quickfix"]}})
messages.extend([
    dict(id=7, method="textDocument/definition", params={
        "textDocument": {"uri": uri}, "position": {"line": 0, "character": 4}}),
    action,
    dict(method="textDocument/didClose", params={"textDocument": {"uri": uri}}),
    dict(action, id=6),
    dict(id="unknown", method="textDocument/hover"),
    dict(id=1, method="shutdown"),
    dict(method="exit"),
])
request = io.BytesIO()
for message in messages:
    send(request, message)
cmd = [sys.executable, str(Path(__file__).with_name("server.py")), sys.argv[1]]
run = subprocess.run(cmd, input=request.getvalue(), stdout=subprocess.PIPE,
                     check=True, timeout=15)
stream = io.BytesIO(run.stdout)
init = receive(stream)
assert init["id"] == 0 and init["result"]["capabilities"]["textDocumentSync"]["change"] == 1
assert init["result"]["capabilities"]["selectionRangeProvider"]
reports = [receive(stream), receive(stream)]
response = receive(stream)
assert response["id"] == 2
node = response["result"][0]
for start, end in [(24, 25), (24, 29), (20, 29)]:
    assert node["range"] == {"start": {"line": 1, "character": start},
                             "end": {"line": 1, "character": end}}, node
    node = node.get("parent")
assert node is None
reports.append(receive(stream))
assert receive(stream)["result"] is None
assert init["result"]["capabilities"]["definitionProvider"]
assert receive(stream) == {"jsonrpc": "2.0", "id": 7, "result": None}
assert init["result"]["capabilities"]["codeActionProvider"]
fix, = receive(stream)["result"]
assert fix["kind"] == "quickfix"
assert fix["edit"]["documentChanges"] == [{
    "textDocument": {"uri": uri, "version": 4},
    "edits": [{"range": {"start": end_point, "end": end_point}, "newText": ";"}]}]
reports.append(receive(stream))
assert receive(stream)["result"] == []
assert all(r["method"] == "textDocument/publishDiagnostics" for r in reports)
opened, fixed, eof, closed = [r["params"] for r in reports]
error = opened["diagnostics"][0]
assert error["code"] == "E001" and error["range"] == {
    "start": {"line": 1, "character": 39}, "end": {"line": 1, "character": 40}}
assert fixed == {"uri": uri, "version": 3, "diagnostics": []}
assert eof["version"] == 4 and eof["diagnostics"][0]["range"]["start"]["character"] == 21
assert closed == {"uri": uri, "diagnostics": []}
assert receive(stream)["error"]["code"] == -32601
assert receive(stream) == {"jsonrpc": "2.0", "id": 1, "result": None}
assert receive(stream) is None
print("LSP stdio session passed")

for invalid in ("file://remote/tmp/a.nbl", "file:relative.nbl", "file:///tmp/%00",
                "file:///tmp/%2e%2e/a.nbl", "file:///tmp/%FF", "file://[bad"):
    assert local_path(invalid) is None, invalid

with TemporaryDirectory(prefix="nabla editor ") as directory:
    root = Path(directory) / "app.nbl"
    root.write_bytes(b"invalid on disk")
    dep = Path(directory) / "lib.nbl"
    library = "module lib; fn value() -> i64 := 45;"
    dep.write_text(library)
    compiler = sys.argv[1]
    assert analyze(compiler, library, dep.as_uri())[0] == []
    assert analyze(compiler, library.split("; ", 1)[1], dep.as_uri())[0]
    header = "// 😀\r\nmodule app;\nuse lib;\n"
    for count, code in [("0 - 1", "E103"), ("1152921504606846976", "E102")]:
        prefix = "fn main() -> i64 := array_size(i64, "
        diagnostics, _ = analyze(compiler, header + prefix + count + ");", root.as_uri())
        error, = diagnostics
        assert error["code"] == code and error["range"] == {
            "start": {"line": 3, "character": len(prefix)},
            "end": {"line": 3, "character": len(prefix + count)}}, error
    body = "fn main() -> i64 := value() + 2;"
    diagnostics, document = analyze(compiler, header + body, root.as_uri())
    assert not diagnostics, diagnostics
    point = {"line": 3, "character": body.index("2")}
    node = selection(document, point)
    assert node["range"]["start"] == point
    assert node["parent"]["range"]["start"] == {"line": 3, "character": body.index("value")}

    # Select across lines in the unsaved buffer, after an imported file.
    text = header + "fn main() -> i64 := value() + // 😀\r\n  2 * 3;\r\n"
    two = {"line": 4, "character": 2}
    call = {"line": 3, "character": 20}
    eof = {"line": 5, "character": 0}
    request = io.BytesIO()
    send(request, messages[0])
    send(request, dict(method="textDocument/didOpen", params={"textDocument": {
        "uri": root.as_uri(), "languageId": "nabla", "version": 1, "text": text}}))
    send(request, dict(id=8, method="textDocument/selectionRange", params={
        "textDocument": {"uri": root.as_uri()}, "positions": [two, call, eof]}))
    send(request, dict(id=9, method="shutdown"))
    send(request, dict(method="exit"))
    stream = io.BytesIO(subprocess.check_output(cmd, input=request.getvalue(), timeout=15))
    assert receive(stream)["id"] == 0
    assert receive(stream)["params"]["diagnostics"] == []
    end = {"line": 4, "character": 7}
    total = {"range": {"start": call, "end": end}}
    product = {"range": {"start": two, "end": end}, "parent": total}
    assert receive(stream) == {"jsonrpc": "2.0", "id": 8, "result": [
        {"range": {"start": two, "end": {"line": 4, "character": 3}}, "parent": product},
        {"range": {"start": call, "end": {"line": 3, "character": 27}}, "parent": total},
        {"range": {"start": eof, "end": eof}}]}
    assert receive(stream)["id"] == 9
    assert receive(stream) is None

    diagnostics, document = analyze(compiler, header + body.replace("2", "@"), root.as_uri())
    assert document is None and diagnostics[0]["range"]["start"] == point, diagnostics
    for uri in (root.as_uri().replace("file:", "untitled:"),
                root.as_uri().replace("file://", "file://remote")):
        assert analyze(compiler, header + body, uri)[0][0]["code"] == "E003"
    diagnostics, _ = analyze(compiler, header + body.replace("2", "😀"), root.as_uri())
    assert diagnostics[0]["range"] == {
        "start": point, "end": {"line": 3, "character": point["character"] + 2}}, diagnostics
    immutable = "fn main() -> i64 { let count = 1; count = 2; return count; }"
    diagnostics, _ = analyze(compiler, header + immutable, root.as_uri())
    error = diagnostics[0]
    assert error["code"] == "E013" and "help:" in error["message"], error
    def count_range(column):
        return {"start": {"line": 3, "character": column},
                "end": {"line": 3, "character": column + 5}}
    assert error["range"] == count_range(immutable.index("count = 2")), error
    assert error["relatedInformation"][0]["location"] == {
        "uri": root.as_uri(), "range": count_range(immutable.index("count"))}, error
    dep.write_text("module lib; use nested;")
    nested = Path(directory) / "nested.nbl"
    diagnostics, _ = analyze(compiler, header + body, root.as_uri())
    assert diagnostics[0]["code"] == "E003", diagnostics
    broken = "module nested; fn value() -> i64 := @;"
    nested.write_text(broken)
    diagnostics, _ = analyze(compiler, header + body, root.as_uri())
    error = diagnostics[0]
    assert error["range"]["start"] == {"line": 2, "character": 0}, error
    assert f"nested.nbl byte {broken.index('@')}" in error["message"], error
    assert error["range"]["end"] == {"line": 2, "character": 3}
    assert error["relatedInformation"][0]["location"] == {
        "uri": nested.as_uri(), "range": {
            "start": {"line": 0, "character": broken.index("@")},
            "end": {"line": 0, "character": broken.index("@") + 1}}}, error
    nested.write_text("module nested; fn value() -> i64 := 3")
    candidates = []
    diagnostics, _ = analyze(compiler, header + body, root.as_uri(), candidates)
    assert diagnostics and not candidates, diagnostics

    library = ("module lib; // enum Fake { Bad }\n"
               "enum Fault { Bad(i64), Other }\n"
               "fn fetch() -> Fault!i64 { fail Fault.Bad(5); }")
    dep.write_text(library)
    body = ("fn main() -> i64 { // fetch()\n"
            "    return match fetch() { Ok(x) => x, Err(e) => match e {\n"
            "        Fault.Bad(x) => x, Fault.Other => 0 } }; }")
    diagnostics, document = analyze(compiler, header + body, root.as_uri())
    assert not diagnostics, diagnostics
    def jump(line, token, target, column, length, file):
        point = {"line": line, "character": body.splitlines()[line - 3].index(token)}
        actual = definition(document, root.as_uri(), point)
        assert actual == {"uri": file.as_uri(), "range": {
            "start": {"line": target, "character": column},
            "end": {"line": target, "character": column + length}}}, actual
    jump(4, "fetch", 2, 3, 5, dep)
    jump(5, "Fault", 1, 5, 5, dep)
    jump(5, "Bad", 1, 13, 3, dep)
    jump(5, "Other", 1, 23, 5, dep)
    jump(4, "x,", 4, body.splitlines()[1].index("x)"), 1, root)
    jump(4, "e {", 4, body.splitlines()[1].index("e)"), 1, root)
    jump(5, "x,", 5, body.splitlines()[2].index("x)"), 1, root)
    assert definition(document, root.as_uri(), {
        "line": 3, "character": body.index("fetch")}) is None

    dep.write_text(library + "\ntype Error = Fault;\ntype Problem = Error;")
    body = body.replace("Fault.Bad", "Problem.Bad")
    diagnostics, document = analyze(compiler, header + body, root.as_uri())
    assert not diagnostics, diagnostics
    jump(5, "Problem", 4, 5, 7, dep)
    jump(5, "Bad", 1, 13, 3, dep)

    dep.write_text("module lib;\ntype Box { value: i64 }\nfn identity<T>(x: T) -> T := x;")
    body = ("fn copy<T>(x: T) -> T := x;\n"
            "fn main() -> i64 {\n"
            "    if (1) { let item = 1; put(item); }\n"
            "    var item = identity<Box>(Box(2));\n"
            "    return copy<Box>(item).value; }")
    diagnostics, document = analyze(compiler, header + body, root.as_uri())
    assert not diagnostics, diagnostics
    jump(3, "T)", 3, 8, 1, root)
    jump(3, "T :=", 3, 8, 1, root)
    jump(3, "x;", 3, 11, 1, root)
    jump(5, "item)", 5, 17, 4, root)
    jump(6, "identity", 2, 3, 8, dep)
    jump(6, "Box>", 1, 5, 3, dep)
    jump(7, "copy", 3, 3, 4, root)
    jump(7, "item", 6, 8, 4, root)
    dep.write_text("module lib; const Capacity = 8;")
    body = ("use std.region;\n"
            "fn work() -> ArenaError!i64 {\n"
            "    let pool = try arena_new(Capacity);\n"
            "    region scratch using pool { return try region_check(scratch); } }\n"
            "fn main() -> i64 := 0;")
    diagnostics, document = analyze(compiler, header + body, root.as_uri())
    assert not diagnostics, diagnostics
    jump(5, "Capacity", 0, 18, 8, dep)
    jump(6, "scratch)", 6, 11, 7, root)
    dep.write_text("module lib; const Capacity = at(0);")
    diagnostics, _ = analyze(compiler, header + body, root.as_uri())
    error, = diagnostics
    assert error["code"] == "E100", error
    location = error["relatedInformation"][0]["location"]
    assert location["uri"] == dep.as_uri() and location["range"]["start"] == {
        "line": 0, "character": 29}, location
print("LSP module checks passed")

# Exercise nesting independently of which closure forms the frontend accepts.
def check_closure_navigation():
    source = (b"fn main() -> i64 { let bias = 2; "
              b"let a = map<i64>(1, |value| value + bias); "
              b"return map<i64>(a, |value| map<i64>(value, |inner| "
              b"(inner + value) || bias) + value); }")

    def check(use, binding, name):
        start = source.index(binding) + binding.index(name)
        assert declaration(source, source.index(use)) == (start, start + len(name)), use

    check(b"value + bias", b"value| value", b"value")
    check(b"bias);", b"bias =", b"bias")
    check(b"value, |inner", b"value| map", b"value")
    check(b"inner +", b"inner|", b"inner")
    check(b"value) ||", b"value| map", b"value")
    check(b"value);", b"value| map", b"value")
    check(b"bias) +", b"bias =", b"bias")
    # A reference outside the callback must never jump into it.
    closed = b"fn f() -> i64 := map<i64>(1, |value| value) + value;"
    assert declaration(closed, closed.rindex(b"value")) is None


check_closure_navigation()

with TemporaryDirectory(prefix="nabla borrow ") as directory:
    repo = Path(__file__).resolve().parents[2]
    arena = Path(directory) / "arena.nbl"
    arena.write_bytes((repo / "std/arena.nbl").read_bytes())
    uri = (Path(directory) / "client.nbl").as_uri()
    source = (repo / "tests/arena/borrow-fail/read.nbl").read_text()
    diagnostics, _ = analyze(sys.argv[1], source, uri)
    error, = diagnostics
    assert error["code"] == "E110", error
    note, = error["relatedInformation"]
    assert note["location"]["uri"] == uri and note["message"] == "arena reset here", note
    for span, token in [(error, "stale"), (note["location"], "arena_reset")]:
        start = source.rindex(token)
        assert span["range"] == {
            "start": position(source.encode(), start),
            "end": position(source.encode(), start + len(token))}, span


def _ref_byte_offset(source, point):
    line = point["line"]
    lines = source.split(b"\n")
    if not 0 <= line < len(lines) or point["character"] < 0:
        return None
    prefix = lines[line].decode().encode("utf-16-le")[:2 * point["character"]]
    return sum(len(row) + 1 for row in lines[:line]) + len(prefix.decode("utf-16-le", "ignore").encode())


def _ref_selections(document, points):
    source, spans = document[:2]
    results = []
    for point in points:
        offset = _ref_byte_offset(source, point)
        if offset is None:
            results.append({"range": {"start": point, "end": point}})
            continue
        result = None
        for start, end in spans:
            if start <= offset < end:
                current = {"range": {"start": position(source, start), "end": position(source, end)}}
                if result:
                    current["parent"] = result
                result = current
        results.append(result or {"range": {"start": point, "end": point}})
    return results


def _dump(value):
    return json.dumps(value, ensure_ascii=False).encode("utf-8")


# Differential test for byte_offset (single-point and shared line index).
for text in ("", "\n", "\n\n", "a\r\n\n∇😀\r\r\n", "é\r😀\r", "x\ry\n末", "😀a∇b\r\n末c"):
    source = text.encode("utf-8")
    starts = _line_starts(source)
    n_lines = source.count(b"\n") + 1
    for line in (-2, -1, 0, 1, n_lines - 1, n_lines, n_lines + 5, 10**20):
        for character in (-2, -1, 0, 1, 2, 3, 4, 5, 10, 100):
            point = {"line": line, "character": character}
            expected = _ref_byte_offset(source, point)
            assert byte_offset(source, point) == expected, (text, point)
            assert byte_offset(source, point, starts) == expected, (text, point)

# Differential test for multi-cursor selections including adversarial spans.
adv_text = "// ∇😀\r\nfn main() -> i64 := 1 + 2 * 3;\r\n// é\r末\n"
adv_source = adv_text.encode("utf-8")
adv_spans = [
    (0, 10),        # comment with non-ASCII + surrogate pair
    (0, 10),        # duplicate span
    (5, 5),         # empty span
    (20, 15),       # inverted span
    (34, 43),       # outer expr
    (38, 43),       # inner expr
    (34, 35),       # non-monotonic start after inner
    (36, 40),       # overlapping span
    (4, 12),        # crosses CRLF boundary and lands inside astral char
    (0, len(adv_source)),
]
adv_doc = (adv_source, adv_spans)
adv_points = [
    {"line": 1, "character": 27},   # unsorted hit
    {"line": 0, "character": 4},    # surrogate high half
    {"line": 0, "character": 3},    # astral char start (same byte offset as surrogate half)
    {"line": 0, "character": 4},    # duplicate surrogate half
    {"line": 0, "character": 100},  # past EOL
    {"line": 0, "character": 200},  # different past EOL mapping to same byte offset
    {"line": 1, "character": 27},   # duplicate hit
    {"line": 2, "character": 3},    # after bare CR before CJK
    {"line": 3, "character": 0},    # trailing empty line
    {"line": 4, "character": 0},    # out of range line
    {"line": 10**20, "character": 0},
    {"line": -1, "character": 0},
    {"line": 1, "character": -3},
]
assert _dump(selections(adv_doc, [])) == b"[]"
assert _dump(selections((adv_source, []), adv_points)) == _dump(_ref_selections((adv_source, []), adv_points))
assert _dump(selections((b"", []), adv_points)) == _dump(_ref_selections((b"", []), adv_points))
assert _dump(selections(adv_doc, [adv_points[0]])) == _dump(_ref_selections(adv_doc, [adv_points[0]]))
assert _dump(selections(adv_doc, [adv_points[9]])) == _dump(_ref_selections(adv_doc, [adv_points[9]]))
assert _dump(selections(adv_doc, adv_points)) == _dump(_ref_selections(adv_doc, adv_points))
assert _dump(selections(adv_doc, (p for p in adv_points))) == _dump(_ref_selections(adv_doc, adv_points))

# Mutation isolation: duplicate hit cursors must not alias coordinate dicts.
dup_doc = (adv_source, [(34, 43), (38, 43)])
dup_hit = {"line": 1, "character": 27}
dup_res = selections(dup_doc, [dup_hit, dup_hit])
assert dup_res[0] == dup_res[1]
dup_res[0]["range"]["start"]["line"] = 999
dup_res[0]["parent"]["range"]["end"]["character"] = 999
assert dup_res[1]["range"]["start"]["line"] != 999
assert dup_res[1]["parent"]["range"]["end"]["character"] != 999

# Real compiler-emitted non-monotonic/duplicate spans from template replay.
replay_text = (Path(__file__).resolve().parents[2] / "tests/native/replay.nbl").read_text()
replay_diags, replay_doc = analyze(sys.argv[1], replay_text, "file:///replay.nbl")
assert not replay_diags and replay_doc is not None, replay_diags
replay_lines = replay_text.splitlines()
replay_points = [
    {"line": li, "character": ch}
    for li, ln in enumerate(replay_lines)
    for ch in (0, len(ln) // 2, len(ln))
]
replay_points = list(reversed(replay_points)) + replay_points[:5]
assert _dump(selections(replay_doc, replay_points)) == _dump(_ref_selections(replay_doc, replay_points))

# Actual LSP stdio multi-cursor session with CRLF, non-ASCII, surrogate halves,
# imported module, invalid/out-of-range/duplicate/unsorted cursors, and version checks.
with TemporaryDirectory(prefix="nabla multicursor ") as directory:
    dep = Path(directory) / "lib.nbl"
    dep.write_text("module lib; fn value() -> i64 := 45;")
    root = Path(directory) / "app.nbl"
    text_v1 = "// ∇😀\r\nmodule app;\r\nuse lib;\r\nfn main() -> i64 := value() + // 😀\r\n  2 * 3;\r\n"
    text_v3 = text_v1.replace("2 * 3", "4 + 5")
    points = [
        {"line": 4, "character": 6},     # 3
        {"line": 0, "character": 4},     # surrogate half in comment
        {"line": 3, "character": 20},    # value()
        {"line": 4, "character": 2},     # 2
        {"line": 3, "character": 20},    # duplicate value()
        {"line": 3, "character": 33},    # surrogate half in inline comment
        {"line": 3, "character": 200},   # past EOL
        {"line": 5, "character": 0},     # EOF empty line
        {"line": 99, "character": 0},    # out-of-range line
        {"line": -1, "character": 0},    # negative line
        {"line": 4, "character": -2},    # negative character
    ]
    _, doc_v1 = analyze(sys.argv[1], text_v1, root.as_uri())
    _, doc_v3 = analyze(sys.argv[1], text_v3, root.as_uri())
    expected_v1 = _ref_selections(doc_v1, points)
    expected_v3 = _ref_selections(doc_v3, points)

    request = io.BytesIO()
    send(request, dict(id=0, method="initialize", params={"capabilities": {}}))
    send(request, dict(method="textDocument/didOpen", params={"textDocument": {
        "uri": root.as_uri(), "languageId": "nabla", "version": 1, "text": text_v1}}))
    send(request, dict(id=10, method="textDocument/selectionRange", params={
        "textDocument": {"uri": root.as_uri()}, "positions": points}))
    # Stale version must be ignored.
    send(request, dict(method="textDocument/didChange", params={
        "textDocument": {"uri": root.as_uri(), "version": 1},
        "contentChanges": [{"text": text_v3}]}))
    send(request, dict(id=11, method="textDocument/selectionRange", params={
        "textDocument": {"uri": root.as_uri()}, "positions": points}))
    # Broken edit clears document spans.
    send(request, dict(method="textDocument/didChange", params={
        "textDocument": {"uri": root.as_uri(), "version": 2},
        "contentChanges": [{"text": "fn main() -> i64 := @;"}]}))
    send(request, dict(id=12, method="textDocument/selectionRange", params={
        "textDocument": {"uri": root.as_uri()}, "positions": points}))
    # Newer valid version updates spans.
    send(request, dict(method="textDocument/didChange", params={
        "textDocument": {"uri": root.as_uri(), "version": 3},
        "contentChanges": [{"text": text_v3}]}))
    send(request, dict(id=13, method="textDocument/selectionRange", params={
        "textDocument": {"uri": root.as_uri()}, "positions": points}))
    send(request, dict(id=14, method="shutdown"))
    send(request, dict(method="exit"))
    stream = io.BytesIO(subprocess.check_output(cmd, input=request.getvalue(), timeout=15))
    assert receive(stream)["id"] == 0
    assert receive(stream)["params"]["diagnostics"] == []
    assert _dump(receive(stream)) == _dump({"jsonrpc": "2.0", "id": 10, "result": expected_v1})
    assert _dump(receive(stream)) == _dump({"jsonrpc": "2.0", "id": 11, "result": expected_v1})
    assert receive(stream)["params"]["version"] == 2
    assert receive(stream) == {"jsonrpc": "2.0", "id": 12, "result": None}
    assert receive(stream)["params"]["version"] == 3
    assert _dump(receive(stream)) == _dump({"jsonrpc": "2.0", "id": 13, "result": expected_v3})
    assert receive(stream)["id"] == 14
    assert receive(stream) is None
print("LSP multi-cursor selectionRange differential checks passed")
