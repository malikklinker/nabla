"""Run a complete framed session against a real Nabla compiler."""
import io
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from server import analyze, local_path, position, receive, selection, send

assert position("∇😀".encode(), 7) == {"line": 0, "character": 3}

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
messages.extend([
    dict(method="textDocument/didClose", params={"textDocument": {"uri": uri}}),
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
reports.append(receive(stream))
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
    body = "fn main() -> i64 := value() + 2;"
    diagnostics, document = analyze(compiler, header + body, root.as_uri())
    assert not diagnostics, diagnostics
    point = {"line": 3, "character": body.index("2")}
    node = selection(document, point)
    assert node["range"]["start"] == point
    assert node["parent"]["range"]["start"] == {"line": 3, "character": body.index("value")}
    diagnostics, document = analyze(compiler, header + body.replace("2", "@"), root.as_uri())
    assert document is None and diagnostics[0]["range"]["start"] == point, diagnostics
    for uri in (root.as_uri().replace("file:", "untitled:"),
                root.as_uri().replace("file://", "file://remote")):
        assert analyze(compiler, header + body, uri)[0][0]["code"] == "E003"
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
print("LSP module checks passed")
