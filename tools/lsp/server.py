"""Nabla stdio LSP. The compiler owns all language-specific analysis."""
import json
import re
import subprocess
import sys


def position(source, offset):
    """Map a UTF-8 byte offset to the default LSP UTF-16 coordinates."""
    prefix = source[:offset].decode("utf-8", errors="ignore")
    line = prefix.rsplit("\n", 1)[-1].rstrip("\r")
    return {"line": prefix.count("\n"),
            "character": len(line.encode("utf-16-le")) // 2}


def diagnose(compiler, text):
    source = text.encode("utf-8")
    offset = 0
    code = "frontend"
    try:
        result = subprocess.run([compiler], input=source, stdout=subprocess.DEVNULL,
                                stderr=subprocess.PIPE, timeout=5)
        if result.returncode == 0:
            return []
        # Centralize the compatibility adapter until the frontend emits structured spans.
        first = result.stderr.decode("utf-8", errors="replace").partition("\n")[0]
        match = re.fullmatch(r"(E\d+) byte (\d+)(?: \([^)]*\))?: (.*)", first)
        if match:
            code, byte, message = match.groups()
            offset = min(int(byte), len(source))
        else:
            message = first or "Nabla frontend failed"
    except subprocess.TimeoutExpired:
        message = "Nabla frontend timed out"
    start = position(source, offset)
    char = source[offset:offset + 4].decode("utf-8", "ignore")[:1]
    end = start if char in "\r\n" else position(source, offset + len(char.encode()))
    return [{"range": {"start": start, "end": end}, "severity": 1,
             "code": code, "source": "nabla", "message": message}]


def receive(stream):
    headers = {}
    while True:
        line = stream.readline()
        if not line:
            return None
        if line == b"\r\n":
            break
        name, value = line.split(b":", 1)
        headers[name.lower()] = value.strip()
    size = int(headers[b"content-length"])
    if not 0 <= size <= 16 * 1024 * 1024:
        raise ValueError("invalid LSP message size")
    return json.loads(stream.read(size))


def send(stream, message):
    body = json.dumps({"jsonrpc": "2.0", **message}, ensure_ascii=False).encode()
    stream.write(f"Content-Length: {len(body)}\r\n\r\n".encode() + body)
    stream.flush()


def serve(compiler):
    state = "new"
    versions = {}
    while True:
        msg = receive(sys.stdin.buffer)
        if msg is None:
            return 0
        method = msg.get("method")
        if method == "exit":
            return 0 if state == "shutdown" else 1
        if method is None:
            continue
        if "id" in msg:
            reply = {"id": msg["id"]}
            if method == "initialize" and state == "new":
                state = "ready"
                reply["result"] = {
                    "serverInfo": {"name": "nabla"},
                    "capabilities": {"textDocumentSync": {"openClose": True, "change": 1}},
                }
            elif method == "shutdown" and state == "ready":
                state = "shutdown"
                reply["result"] = None
            elif state != "ready" or method == "initialize":
                reply["error"] = {"code": -32002 if state == "new" else -32600,
                                  "message": "Invalid server state"}
            else:
                reply["error"] = {"code": -32601, "message": "Method not found"}
            send(sys.stdout.buffer, reply)
            continue

        if state != "ready" or method not in (
            "textDocument/didOpen", "textDocument/didChange", "textDocument/didClose"
        ):
            continue
        params = msg["params"]
        doc = params["textDocument"]
        uri = doc["uri"]
        report = {"uri": uri, "diagnostics": []}
        if method == "textDocument/didClose":
            versions.pop(uri, None)
        else:
            version = doc["version"]
            if method == "textDocument/didChange":
                if uri not in versions or version <= versions[uri] or not params["contentChanges"]:
                    continue
                text = params["contentChanges"][-1]["text"]
            else:
                text = doc["text"]
            versions[uri] = version
            report.update(version=version, diagnostics=diagnose(compiler, text))
        send(sys.stdout.buffer, {"method": "textDocument/publishDiagnostics", "params": report})


if __name__ == "__main__":
    sys.exit(serve(sys.argv[1]))
