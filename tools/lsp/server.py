"""Nabla stdio LSP. The compiler owns all language-specific analysis."""
import json
import os
import re
import subprocess
import sys
from bisect import bisect_right
from pathlib import Path
from urllib.parse import unquote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from diagnostics import parse
from modules import NAME, ModuleError, localize, parse_header, resolve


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


def span_range(source, span):
    # A scanner error can cover only the leading byte of a Unicode scalar.
    end = span["end"]
    if end > span["start"]:
        while end < len(source) and 0x80 <= source[end] < 0xC0:
            end += 1
    return {"start": position(source, span["start"]), "end": position(source, end)}


def publish(diag, uri, path, parts, sources, fixes):
    """Project imported failures onto the direct use, retaining exact locations."""
    related = []

    def location(file, span):
        return {"uri": uri if file == path else file.as_uri(),
                "range": span_range(sources[file], span)}

    file = localize(diag, parts)
    message = diag["message"]
    if file != path:
        related.append({"location": location(file, diag), "message": message})
        message = f"{file.name} byte {diag['start']}: {message}"
        use = next(offset for _, _, dep, offset in parts if dep == file)
        primary = {"start": use, "end": use + len(b"use")}
    else:
        primary = diag
        if fixes is not None and diag.get("expected") == ";":
            fixes.append((sources[path], diag["start"]))
    if diag.get("help"):
        message += "\nhelp: " + diag["help"]
    note = diag.get("related")
    if note:
        other = localize(note, parts)
        related.append({"location": location(other, note), "message": note["message"]})
    report = {"range": span_range(sources[path], primary), "severity": 1,
              "code": diag["code"], "source": "nabla", "message": message}
    if related:
        report["relatedInformation"] = related
    return [report], None


def analyze(compiler, text, uri="", fixes=None):
    source = text.encode("utf-8")
    code = "frontend"
    try:
        ranges = []
        path = local_path(uri)
        sources = {}
        combined, prefix = resolve(path, source, ranges, sources)
        env = dict(os.environ, NABLA_REPORT_SPANS="1", NABLA_DIAGNOSTICS="1")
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
            ranges.append((prefix, len(combined), path, 0))
            return [], (source, spans, combined, ranges, sources)
        diag = parse(result.stderr)
        if diag:
            ranges.append((prefix, len(combined), path, 0))
            return publish(diag, uri, path, ranges, sources, fixes)
        message = first or "Nabla frontend failed"
    except ModuleError as error:
        file, start, message = error.origin or (path, error.offset, str(error))
        original = sources[file]
        token = NAME.match(original, start)
        end = token.end() if token else min(start + 1, len(original))
        diag = dict(code="E003", start=start, end=end, message=message)
        return publish(diag, uri, path, [(0, len(original), file, error.offset)], sources, None)
    except subprocess.TimeoutExpired:
        message = "Nabla frontend timed out"
    point = position(source, 0)
    return [{"range": {"start": point, "end": point}, "severity": 1,
             "code": code, "source": "nabla", "message": message}], None


def code_actions(compiler, params, version, candidates):
    only = params.get("context", {}).get("only")
    if not candidates or (only and "quickfix" not in only):
        return []
    source, offset = candidates[0]
    point = position(source, offset)
    requested = params["range"]
    key = lambda p: (p["line"], p["character"])
    if not key(requested["start"]) <= key(point) <= key(requested["end"]):
        return []
    # Recheck the exact insertion, including any trailing comments or imports.
    uri = params["textDocument"]["uri"]
    edited = source[:offset] + b";" + source[offset:]
    if analyze(compiler, edited.decode(), uri)[0]:
        return []
    change = {"textDocument": {"uri": uri, "version": version},
              "edits": [{"range": {"start": point, "end": point}, "newText": ";"}]}
    return [{"title": "Insert missing semicolon", "kind": "quickfix",
             "edit": {"documentChanges": [change]}}]


def byte_offset(source, point):
    line = point["line"]
    lines = source.split(b"\n")
    if not 0 <= line < len(lines) or point["character"] < 0:
        return None
    prefix = lines[line].decode().encode("utf-16-le")[:2 * point["character"]]
    return sum(len(row) + 1 for row in lines[:line]) + len(prefix.decode("utf-16-le", "ignore").encode())


# Only scan already checked, header-masked input. Keep comments, strings and
# file separators out of the identifier stream.
TOKEN = re.compile(rb'//[^\n\f]*|"[^"]*"|[A-Za-z_][A-Za-z_0-9]*|=>|:=|->|[^ \t\r\n\f]')


def declaration(combined, target):
    """Return a declaration byte span, or None outside supported references."""
    stream = (m for m in TOKEN.finditer(combined) if not m[0].startswith(b"//"))
    current = next(stream, None)
    names, variants, binders, aliases = {}, {}, {}, {}
    pending_regions = {}
    scopes = [{}]  # signature, then one dictionary per brace pair
    inline = False
    depth = 0
    kind = owner = None
    previous = before = third = b""
    previous_span = before_span = None
    while current:
        following = next(stream, None)
        word = current[0]
        after = following[0] if following else b""
        if not kind and word in (b"fn", b"type", b"enum", b"const"):
            kind = word
        elif kind and not owner:
            owner = word
            names[word] = current.span()
        elif kind == b"type" and previous == b"=":
            aliases[owner] = aliases.get(word, word)
        elif kind == b"enum" and previous in (b"{", b","):
            variants[owner, word] = current.span()

        if kind == b"fn" and NAME.fullmatch(word):
            # A closure argument and a match arm both end at the next
            # separator or closing delimiter at their own nesting depth.
            if previous == b"region" and after == b"using":
                pending_regions[depth] = (word, current.span())
            elif before == b"," and previous == after == b"|":
                binders[depth] = (word, current.span())
            elif previous == b"<" and before == owner and third == b"fn":
                scopes[0][word] = current.span()
            elif after == b":" or (previous in (b"let", b"var") and after == b"="):
                scopes[-1][word] = current.span()

        if current.start() <= target < current.end():
            if not NAME.fullmatch(word):
                return None
            if previous == b".":
                return variants.get((aliases.get(before, before), word))
            if kind == b"enum" and previous in (b"{", b","):
                return variants.get((owner, word))
            if after == b":" or word in (b"fn", b"type", b"enum", b"return", b"let",
                                         b"var", b"if", b"else", b"while"):
                return None
            for name, span in reversed(list(binders.values())):
                if word == name:
                    return span
            # A checked program cannot shadow a preceding source declaration.
            # Ok and Err in result patterns are implicit, with no source target.
            if word in (b"Ok", b"Err") and after == b"(" and previous in (b"{", b","):
                return None
            for scope in reversed(scopes):
                if word in scope:
                    return scope[word]
            return names.get(word)

        if word == b"=>" and previous == b")" and third == b"(":
            binders[depth] = (before, before_span)
        if word in (b",", b"}", b")"):
            binders.pop(depth, None)
        if not depth and word == b":=":
            inline = True
        if word == b"{":
            region = pending_regions.pop(depth, None)
            scopes.append(dict([region]) if region else {})
        elif word == b"}":
            if len(scopes) == 1:
                return None
            scopes.pop()
        if word in (b"{", b"("):
            depth += 1
        elif word in (b"}", b")"):
            depth -= 1
        if not depth and (word == b";" or (word == b"}" and not inline)):
            scopes[0].clear()
            inline = False
            kind = owner = None
        third, before, previous = before, previous, word
        before_span, previous_span = previous_span, current.span()
        current = following
    return None


def definition(document, uri, point):
    source, _, combined, parts, sources = document
    offset = byte_offset(source, point)
    if offset is None or offset >= len(source):
        return None
    found = declaration(combined, parts[-1][0] + offset)
    if not found:
        return None
    span = dict(start=found[0], end=found[1])
    file = localize(span, parts)
    return {"uri": uri if file == parts[-1][2] else file.as_uri(),
            "range": span_range(sources[file], span)}


def selection_positions(source):
    """Index byte offsets once for all span endpoints in a selection request."""
    starts = []

    def position_at(offset):
        # Skip indexing when all cursors are outside expressions.
        if not starts:
            starts.append(0)
            starts.extend(match.end() for match in re.finditer(b"\n", source))
        line = bisect_right(starts, offset) - 1
        prefix = source[starts[line]:offset].decode("utf-8", errors="ignore").rstrip("\r")
        return {"line": line, "character": len(prefix.encode("utf-16-le")) // 2}

    return position_at


def selections(document, points):
    position_at = selection_positions(document[0])
    return [selection(document, point, position_at) for point in points]


def selection(document, point, position_at=None):
    # The compiler emits parent before child. Wrap each smaller range around
    # the previous selection, keeping the outermost range at the end.
    source, spans = document[:2]
    offset = byte_offset(source, point)
    if offset is None:
        return {"range": {"start": point, "end": point}}
    if position_at is None:
        position_at = selection_positions(source)
    result = None
    for start, end in spans:
        if start <= offset < end:
            current = {"range": {"start": position_at(start), "end": position_at(end)}}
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
    fixes = {}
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
                    "capabilities": {"definitionProvider": True,
                                     "selectionRangeProvider": True, "codeActionProvider": True,
                                     "textDocumentSync": {"openClose": True, "change": 1}},
                }
            elif method == "textDocument/definition" and state == "ready":
                params = msg["params"]
                uri = params["textDocument"]["uri"]
                document = documents.get(uri)
                reply["result"] = definition(document, uri, params["position"]) if document else None
            elif method == "textDocument/codeAction" and state == "ready":
                params = msg["params"]
                uri = params["textDocument"]["uri"]
                reply["result"] = code_actions(compiler, params, versions.get(uri), fixes.get(uri))
            elif method == "textDocument/selectionRange" and state == "ready":
                params = msg.get("params") or {}
                document = documents.get(params.get("textDocument", {}).get("uri"))
                reply["result"] = selections(document, params["positions"]) if document else None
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
            fixes.pop(uri, None)
        else:
            version = doc["version"]
            if method == "textDocument/didChange":
                if uri not in versions or version <= versions[uri] or not params["contentChanges"]:
                    continue
                text = params["contentChanges"][-1]["text"]
            else:
                text = doc["text"]
            versions[uri] = version
            fixes[uri] = []
            diagnostics, documents[uri] = analyze(compiler, text, uri, fixes[uri])
            report.update(version=version, diagnostics=diagnostics)
        send(sys.stdout.buffer, {"method": "textDocument/publishDiagnostics", "params": report})


if __name__ == "__main__":
    sys.exit(serve(sys.argv[1]))
