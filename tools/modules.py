"""Expand Nabla headers into definition-before-use order for both compilers."""

import os
import re
import sys
from pathlib import Path


class ModuleError(ValueError):
    def __init__(self, offset, message, origin=None):
        super().__init__(message)
        self.origin = origin  # (file, local byte, message) for nested imports
        self.offset = offset  # byte in the root document


BUNDLE_ROOT = Path(__file__).resolve().parents[1]
TRIVIA = re.compile(rb"(?:[ \t\r\n]+|//[^\n]*)*")
NAME = re.compile(rb"[A-Za-z_][A-Za-z_0-9]*")


def parse_header(source):
    """Return masked bytes, optional module label and (dotted name, offset) imports."""
    label = None
    imports = []
    pos = TRIVIA.match(source).end()
    start = pos
    end = pos
    while True:
        keyword = NAME.match(source, pos)
        if not keyword or keyword[0] not in (b"module", b"use"):
            break
        offset = pos
        declare = keyword[0] == b"module"
        if declare and (label or imports):
            raise ModuleError(offset, "module declaration must come first")
        pos = keyword.end()
        parts = []
        while True:
            pos = TRIVIA.match(source, pos).end()
            part = NAME.match(source, pos)
            if not part:
                raise ModuleError(pos, "expected module name")
            parts.append(part[0].decode("ascii"))
            pos = TRIVIA.match(source, part.end()).end()
            if declare or not source.startswith(b".", pos):
                break
            pos += 1
        if not source.startswith(b";", pos):
            raise ModuleError(pos, "expected ';' after module name")
        if declare:
            label = parts[0]
        else:
            imports.append((".".join(parts), offset))
        end = pos + 1
        pos = TRIVIA.match(source, end).end()

    if end != start:
        mask = re.sub(rb"[^\r\n\t]", b" ", source[start:end])
        source = source[:start] + mask + source[end:]
    return source, label, imports


def dependency(parent, name, offset):
    if parent is None:
        raise ModuleError(offset, "imports require a local file")
    # Reserve dotted std imports only. Start above std so the same symlink
    # checks apply to the bundled directory, subdirectories and leaf files.
    path = BUNDLE_ROOT if name.startswith("std.") else parent.parent
    *dirs, leaf = name.split(".")
    for component in [*dirs, leaf + ".nbl"]:
        path /= component
        if path.is_symlink():
            raise ModuleError(offset, f"symlink in import {name}")
    if not path.is_file():
        raise ModuleError(offset, f"missing module {name}")
    return path


def resolve(path, source=None, ranges=None, sources=None):
    """Return (combined bytes, root start). Optional ranges collect imported
    (start, exclusive end, file, direct use offset) for editor diagnostics.
    """
    if path is not None:
        path = Path(path)
    if source is None:
        source = path.read_bytes()
    if sources is not None:
        sources[path] = source
    if len(source) > 1 << 20:
        raise ModuleError(0, "combined source exceeds 1 MiB")
    root, _, imports = parse_header(source)
    # Charge each dependency once, including its separator, on discovery.
    budget = (1 << 20) - len(root)
    output = bytearray()
    # A relative import and a bundled import can reach the same file.
    # Normalize identity only, retaining the original paths for diagnostics.
    key = os.path.realpath(path) if path is not None else None
    active = {key}
    done = set()
    stack = [(path, key, root, iter(imports), None)]
    while stack:
        current, key, body, remaining, direct = stack[-1]
        item = next(remaining, None)
        if item is None:
            stack.pop()
            if not stack:
                return bytes(output) + root, len(output)
            active.remove(key)
            done.add(key)
            if ranges is not None:
                ranges.append((len(output), len(output) + len(body), current, direct))
            output.extend(body)
            output.extend(b"\f\n")  # form feed ends a module, LF ends seed comments
            continue

        name, local = item
        offset = local if direct is None else direct
        try:
            child = dependency(current, name, offset)
            child_key = os.path.realpath(child)
            if child_key in active:
                raise ModuleError(offset, f"import cycle through {name}")
            if child_key in done:
                continue
            with child.open("rb") as stream:
                data = stream.read(max(0, budget))
            budget -= len(data) + 2
            if budget < 0:
                raise ModuleError(offset, "combined source exceeds 1 MiB")
        except ModuleError as exc:
            exc.origin = (current, local, str(exc))
            raise
        except OSError as exc:
            message = f"cannot read module {name}: {exc.strerror}"
            raise ModuleError(offset, message, (current, local, message)) from exc
        if sources is not None:
            sources[child] = data
        try:
            masked, _, imports = parse_header(data)
        except ModuleError as exc:
            raise ModuleError(offset, f"{child} byte {exc.offset}: {exc}",
                              (child, exc.offset, str(exc))) from exc
        active.add(child_key)
        stack.append((child, child_key, masked, iter(imports), offset))


def localize(span, parts):
    """Rebase a compiler span in place. A separator starts at the previous EOF."""
    for start, end, path, _ in parts:
        if start <= span["start"] <= end:
            span["start"] -= start
            span["end"] = min(span["end"], end) - start
            return path
    raise ValueError("diagnostic outside combined source")


def compile_root(path, frontend, allow_library):
    """Render diagnostics against the original, unmasked source snapshots."""
    import subprocess

    import diagnostics

    parts = []
    sources = {}
    try:
        source = path.read_bytes()
        data, prefix = resolve(path, source, parts, sources)
    except (ModuleError, OSError) as exc:
        if isinstance(exc, ModuleError):
            file, start, message = exc.origin or (path, exc.offset, str(exc))
        else:
            file, start, message = path, 0, exc.strerror
        original = sources.get(file, b"")
        token = NAME.match(original, start)
        end = token.end() if token else min(start + 1, len(original))
        diag = dict(code="E003", start=start, end=end, message=message, help="")
        print(diagnostics.render(diag, str(file), original), file=sys.stderr)
        return 1

    env = dict(os.environ, NABLA_DIAGNOSTICS="1")
    env.pop("NABLA_LIBRARY", None)
    if allow_library and parse_header(source)[1]:
        env["NABLA_LIBRARY"] = "1"
    result = subprocess.run([frontend], input=data, stderr=subprocess.PIPE, env=env)
    diag = diagnostics.parse(result.stderr) if result.returncode else None
    if diag:
        parts.append((prefix, len(data), path, 0))
        file = localize(diag, parts)
        if diag.get("related"):
            other = localize(diag["related"], parts)
            diag["related"].update(path=str(other), source=sources[other])
        print(diagnostics.render(diag, str(file), sources[file]), file=sys.stderr)
    else:
        sys.stderr.buffer.write(result.stderr)
    return result.returncode


if __name__ == "__main__":
    try:
        if len(sys.argv) == 2:
            sys.stdout.buffer.write(resolve(sys.argv[1])[0])
        elif len(sys.argv) == 4 and sys.argv[1] in ("--check", "--compile"):
            sys.exit(compile_root(Path(sys.argv[3]), sys.argv[2], sys.argv[1] == "--check"))
        else:
            sys.exit("usage: modules.py [--check|--compile FRONTEND] FILE")
    except ModuleError as exc:
        sys.exit(f"E003 byte {exc.offset}: {exc}")
    except OSError as exc:
        sys.exit(f"E003: {exc}")
