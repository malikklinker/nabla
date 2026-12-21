"""Nabla stdio LSP. The compiler owns all language-specific analysis."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from modules import ModuleError, parse_header, resolve


def local_path(uri):
    """Allow sibling lookup only for absolute, local file URIs."""
    try:
        parts = urlsplit(uri)
        path = unquote(parts.path, errors="strict")
    except ValueError:
        return None
    if (parts.scheme != "file" or parts.netloc.lower() not in ("", "localhost")
            or parts.query or parts.fragment or not path.startswith("/")
            or path.startswith("//") or "\x00" in path or ".." in Path(path).parts):
        return None
    return Path(path)


def position(source, offset):
    """Map a UTF-8 byte offset to the default LSP UTF-16 coordinates."""
    prefix = source[:offset].decode("utf-8", errors="ignore")
    line = prefix.rsplit("\n", 1)[-1].rstrip("\r")
    return {"line": prefix.count("\n"),
            "character": len(line.encode("utf-16-le")) // 2}


def analyze(compiler, text, uri=""):
    source = text.encode("utf-8")
    offset = 0
    code = "frontend"
    try:
        ranges = []
        combined, prefix = resolve(local_path(uri), source, ranges)
        env = dict(os.environ, NABLA_REPORT_SPANS="1")
        env.pop("NABLA_LIBRARY", None)
        if parse_header(source)[1] is not None:
            env["NABLA_LIBRARY"] = "1"
        result = subprocess.run([compiler], input=combined, stdout=subprocess.DEVNULL,
                                stderr=subprocess.PIPE, timeout=5,
                                env=env)
        lines = result.stderr.decode("utf-8", errors="replace").splitlines()
        spans = []
        first = ""
        for line in lines:
            match = re.fullmatch(r"span (\d+) (\d+)", line)
            if not match:
                first = line
                break
            start, end = map(int, match.groups())
            if prefix <= start <= end <= prefix + len(source):
                spans.append((start - prefix, end - prefix))
        if result.returncode == 0:
            return [], (source, spans)
        # Centralize the compatibility adapter until the frontend emits structured spans.
        match = re.fullmatch(r"(E\d+) byte (\d+)(?: \([^)]*\))?: (.*)", first)
        if match:
            code, byte, message = match.groups()
            byte = int(byte)
            if byte >= prefix:
                offset = min(byte - prefix, len(source))
            else:
                # Publish on the importing buffer only. Include the separator
                # in the search so an error at dependency EOF maps correctly.
                for start, end, path, use in ranges:
                    if start <= byte <= end:
                        offset = use
                        message = f"{path.name} byte {byte - start}: {message}"
                        break
        else:
            message = first or "Nabla frontend failed"
    except ModuleError as error:
        code, offset, message = "E003", error.offset, str(error)
    except subprocess.TimeoutExpired:
        message = "Nabla frontend timed out"
    start = position(source, offset)
    char = source[offset:offset + 4].decode("utf-8", "ignore")[:1]
    end = start if char in "\r\n" else position(source, offset + len(char.encode()))
    return [{"range": {"start": start, "end": end}, "severity": 1,
             "code": code, "source": "nabla", "message": message}], None


def selection(document, point):
    # The compiler emits parent before child. Wrap each smaller range around
    # the previous selection, keeping the outermost range at the end.
    source, spans = document
    line = point["line"]
    lines = source.split(b"\n")
    if not 0 <= line < len(lines) or point["character"] < 0:
        return {"range": {"start": point, "end": point}}
    prefix = lines[line].decode().encode("utf-16-le")[:2 * point["character"]]
    offset = sum(len(row) + 1 for row in lines[:line]) + len(prefix.decode("utf-16-le", "ignore").encode())
    result = None
    for start, end in spans:
        if start <= offset < end:
            current = {"range": {"start": position(source, start), "end": position(source, end)}}
            if result:
                current["parent"] = result
            result = current
    return result or {"range": {"start": point, "end": point}}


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
    documents = {}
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
                    "capabilities": {"selectionRangeProvider": True, "textDocumentSync": {"openClose": True, "change": 1}},
                }
            elif method == "textDocument/selectionRange" and state == "ready":
                params = msg.get("params") or {}
                document = documents.get(params.get("textDocument", {}).get("uri"))
                reply["result"] = ([selection(document, p) for p in params["positions"]]
                                   if document else None)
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
            documents.pop(uri, None)
        else:
            version = doc["version"]
            if method == "textDocument/didChange":
                if uri not in versions or version <= versions[uri] or not params["contentChanges"]:
                    continue
                text = params["contentChanges"][-1]["text"]
            else:
                text = doc["text"]
            versions[uri] = version
            diagnostics, documents[uri] = analyze(compiler, text, uri)
            report.update(version=version, diagnostics=diagnostics)
        send(sys.stdout.buffer, {"method": "textDocument/publishDiagnostics", "params": report})


if __name__ == "__main__":
    sys.exit(serve(sys.argv[1]))
