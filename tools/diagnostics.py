"""Decode compiler diagnostics and render their half-open byte spans."""
import json


def parse(stderr):
    """Ignore unrelated stderr such as expression span reports and GCC errors."""
    for line in stderr.splitlines():
        try:
            diag = json.loads(line)
        except (ValueError, UnicodeError):
            continue
        if (isinstance(diag, dict) and isinstance(diag.get("message"), str)
                and isinstance(diag.get("code"), str)
                and isinstance(diag.get("start"), int)
                and isinstance(diag.get("end"), int)):
            return diag
    return None


def _safe(text):
    return "".join(c if c.isprintable() else "?" for c in text)


def _snippet(span, path, source, related=False):
    # One display cell per source byte except tabs, matching the compiler's
    # byte columns even when comments contain invalid UTF-8.
    start = min(len(source), max(0, span["start"]))
    line = source.count(b"\n", 0, start) + 1
    left = source.rfind(b"\n", 0, start) + 1
    column = start - left
    excerpt = source[left:].split(b"\n", 1)[0].rstrip(b"\r")
    text = "".join(chr(c) if c == 9 or 32 <= c < 127 else "?" for c in excerpt)
    prefix = len(text[:column].expandtabs(4))
    end = max(column, span["end"] - left)
    width = max(1, len(text[:end].expandtabs(4)) - prefix)
    gutter = " " * len(str(line))
    arrow, mark = (":::", "-") if related else ("-->", "^")
    label = " " + _safe(span["message"]) if related else ""
    return [
        f"{gutter} {arrow} {_safe(str(path))}:{line}:{column + 1}",
        f"{gutter} |",
        f"{line} | {text.expandtabs(4)}",
        f"{gutter} | {' ' * prefix}{mark * width}{label}",
    ]


def render(diag, path, source):
    """Render the start line of each span, including a caret at EOF."""
    lines = [f"error[{_safe(diag['code'])}]: {_safe(diag['message'])}"]
    lines.extend(_snippet(diag, path, source))
    related = diag.get("related")
    if related:
        lines.extend(_snippet(related, related.get("path", path),
                              related.get("source", source), related=True))
    if diag.get("help"):
        lines.append("  = help: " + _safe(diag["help"]))
    return "\n".join(lines)
