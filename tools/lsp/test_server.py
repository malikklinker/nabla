"""Run a complete framed session against a real Nabla compiler."""
import io
import subprocess
import sys
from pathlib import Path

from server import position, receive, send

assert position("∇😀".encode(), 7) == {"line": 0, "character": 3}

uri = "file:///unsaved%20example.nbl"
valid = "fn main() -> i64 { return 0; }"
broken = '// ∇\r\nfn main() -> i64 { return @; }'
messages = [
    dict(id=0, method="initialize", params={"capabilities": {}}),
    dict(method="initialized", params={}),
    dict(method="textDocument/didOpen", params={"textDocument": {
        "uri": uri, "languageId": "nabla", "version": 1, "text": broken}}),
]
for version, text in [(3, valid), (2, broken), (4, "fn main() -> i64 := 1")]:
    messages.append(dict(method="textDocument/didChange", params={
        "textDocument": {"uri": uri, "version": version}, "contentChanges": [{"text": text}]}))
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
reports = [receive(stream) for _ in range(4)]
assert all(r["method"] == "textDocument/publishDiagnostics" for r in reports)
opened, fixed, eof, closed = [r["params"] for r in reports]
error = opened["diagnostics"][0]
assert error["code"] == "E001" and error["range"] == {
    "start": {"line": 1, "character": 26}, "end": {"line": 1, "character": 27}}
assert fixed == {"uri": uri, "version": 3, "diagnostics": []}
assert eof["version"] == 4 and eof["diagnostics"][0]["range"]["start"]["character"] == 21
assert closed == {"uri": uri, "diagnostics": []}
assert receive(stream)["error"]["code"] == -32601
assert receive(stream) == {"jsonrpc": "2.0", "id": 1, "result": None}
assert receive(stream) is None
print("LSP stdio session passed")
