"""Opt-in B8 experiment. Expand explicit calls in a flat bootstrap source."""
import argparse
from pathlib import Path
import re
import sys

# Retain byte positions, including for diagnostics after non-ASCII comments.
IDENT = re.compile(rb'[a-zA-Z_][a-zA-Z_0-9]*')
TOKEN = re.compile(rb'(?P<skip>[ \r\t\n]+|//[^\n]*)|"[^"]*"|'
                   + IDENT.pattern + rb'|[0-9]+|->|:=|\|\||.', re.S)
LIMIT = 1 << 20
# Generic names disappear before compiler lookup. Guard the bootstrap names
# that the downstream binder would otherwise reject.
RESERVED = set(b"""
    impl using Binary main fn type enum use module match return let var if else while try defer i64
    at put step emit starts fail bytes_new bytes_len bytes_get bytes_resize bytes_set
    diag_range diag_related diag_types diag_arity diag_missing diag_expected
    source_byte library_mode cursor decimal span source_slice load64 store64
""".split())


def specialize(source):
    if len(source) > LIMIT:
        raise ValueError("input exceeds 1 MiB")
    tokens = [m for m in TOKEN.finditer(source) if not m.lastgroup]
    words = [m.group() for m in tokens]
    size = len(words)
    words.extend([b''] * 7)

    def fail(i, message):
        offset = tokens[i].start() if i < size else len(source)
        raise ValueError(f"byte {offset}: {message}")

    def expect(i, word):
        if words[i] != word:
            fail(i, f"expected {word.decode()}")
        return i + 1

    def identifier(i):
        if not IDENT.fullmatch(words[i]):
            fail(i, "expected identifier")
        return words[i]

    # Collect declarations before processing calls so forward calls fail too.
    names = {b'i64': -1}
    templates = {}
    for i in range(size):
        if words[i] == b'"':
            fail(i, "unterminated string")
        if words[i] in (b'use', b'module'):
            fail(i, "expected one flat source file")
        if words[i] in (b'fn', b'type', b'enum'):
            name = identifier(i + 1)
            if name in names:
                fail(i + 1, "duplicate declaration")
            names[name] = i
            if words[i + 2] == b'<':
                if words[i] != b'fn' or name in RESERVED:
                    fail(i, "only ordinary functions can be generic")
                templates[name] = {}

    # Binary<T> has one method, combine(T,T) -> T. An ordinary function
    # carries all evidence. Register in source order, keyed by nominal name.
    implementations = {}
    constrained = set()

    def register(start):
        if len(scopes) != 1 or (start and words[start - 1] not in (b'}', b';')):
            fail(start, "expected top-level implementation")
        pos = expect(expect(start + 1, b'Binary'), b'<')
        concrete = identifier(pos)
        pos = expect(expect(pos + 1, b'>'), b'using')
        method = identifier(pos)
        end = expect(pos + 1, b';')
        fn = names.get(method, -1)
        if fn < 0 or fn >= start or words[fn] != b'fn' or method in templates:
            fail(pos, "expected earlier ordinary function as evidence")
        if concrete not in names or names[concrete] >= fn or (
                concrete != b'i64' and words[names[concrete]] == b'fn'):
            fail(start + 3, "expected concrete type declared before evidence")
        expected = [b'(', words[fn + 3], b':', concrete, b',',
                    words[fn + 7], b':', concrete, b')', b'->', concrete]
        if (words[fn + 2:fn + 13] != expected or words[fn + 13] not in (b'{', b':=')
                or not IDENT.fullmatch(words[fn + 3]) or not IDENT.fullmatch(words[fn + 7])):
            fail(pos, "wrong Binary implementation signature")
        candidates = implementations.setdefault(concrete, [])
        if method in candidates:
            fail(pos, "duplicate Binary implementation")
        candidates.append(method)
        edits.update(dict.fromkeys(range(start, end), b''))
        return end

    def binary_signature(start, param):
        if start + 25 > size:
            fail(start, "incomplete Binary template")
        left, right = identifier(start + 8), identifier(start + 12)
        if left == right or any(x in names or x in RESERVED or x in (param, b'combine')
                                for x in (left, right)):
            fail(start + 8, "conflicting Binary parameters")
        expected = [b':', b'Binary', b'>', b'(', left, b':', param, b',', right,
                    b':', param, b')', b'->', param, b':=', b'combine', b'(',
                    left, b',', right, b')', b';']
        if words[start + 4:start + 4 + len(expected)] != expected:
            fail(start + 4, "expected Binary template with body combine(x,y)")
        constrained.add(words[start + 1])
        return start + 4 + len(expected), []

    def resolve(pos, concrete):
        candidates = implementations.get(concrete, [])
        if words[pos] == b'using':
            method = identifier(pos + 1)
            if method not in candidates:
                fail(pos + 1, "unregistered Binary evidence for " + concrete.decode())
            return method, pos + 2
        if not candidates:
            fail(pos, "missing Binary evidence for " + concrete.decode())
        if len(candidates) > 1:
            fail(pos, "ambiguous Binary evidence: " + b', '.join(candidates).decode())
        return candidates[0], pos

    # Restrict callback use to a single immediate application. Any other
    # use would need a representation for stored or escaping environments.
    maps = set()

    def map_signature(start, param):
        if start + 26 > size:
            fail(start, "expected nonescaping map with body f(x)")
        value = identifier(start + 6)
        callback = identifier(start + 10)
        for pos in (start + 6, start + 10):
            if words[pos] in names or words[pos] in RESERVED or words[pos] == param:
                fail(pos, "conflicting map parameter")
        if callback == value:
            fail(start + 10, "duplicate map parameter")
        expected = [value, b':', param, b',', callback, b':', b'(', param, b')',
                    b'->', param, b')', b'->', param, b':=', callback, b'(', value, b')', b';']
        for pos, token in enumerate(expected, start + 6):
            if words[pos] != token:
                fail(pos, "expected nonescaping map with body f(x)")
        maps.add(words[start + 1])
        return start + 6 + len(expected), []

    scopes = [{}]
    closures = {}

    def inline_callback(opening, concrete):
        # Find the comma after the value expression without splitting calls.
        pos = opening + 1
        depth = 0
        while pos < size:
            word = words[pos]
            if not depth and word in (b',', b')'):
                break
            if word in maps or word in (b'{', b'}', b';', b'|'):
                fail(pos, "unsupported map argument")
            depth += (word == b'(') - (word == b')')
            pos += 1
        if pos == opening + 1 or words[pos:pos + 2] != [b',', b'|']:
            fail(pos, "expected value and inline closure")
        bar = pos + 1
        binder = identifier(bar + 1)
        if binder in names or binder in RESERVED or any(binder in s for s in scopes):
            fail(bar + 1, "closure parameter conflicts with declaration")
        pos = expect(bar + 2, b'|')
        capture = None
        argument, environment = fresh_name(), fresh_name()
        expression = []
        while pos < size and (depth or words[pos] != b')'):
            word = words[pos]
            depth += (word == b'(') - (word == b')')
            if word == binder:
                word = argument
            elif IDENT.fullmatch(word):
                binding = next((s[word] for s in reversed(scopes) if word in s), None)
                if binding != b'let' or word in templates:
                    fail(pos, "closure requires a live immutable let capture")
                if capture and capture != word:
                    fail(pos, "only one capture supported")
                capture = word
                word = environment
            elif not word.isdigit() and word not in (b'+', b'-', b'*', b'/', b'%', b'(', b')'):
                fail(pos, "unsupported closure expression")
            expression.append(word)
            pos += 1
        if not capture:
            fail(bar, "expected one immutable capture")
        expect(pos, b')')
        fresh = fresh_name()
        helper = (b'fn ' + fresh + b'(' + argument + b': ' + concrete + b', ' +
                  environment + b': ' + concrete + b') -> ' + concrete +
                  b' := ' + b' '.join(expression) + b';')
        closures[bar] = pos
        edits[bar] = capture
        edits.update(dict.fromkeys(range(bar + 1, pos), b''))
        return fresh, helper

    # Only replace type slots in the signature. The body remains ordinary
    # bootstrap code and is checked separately for each concrete instance.
    def signature(start):
        param = identifier(start + 3)
        if param in names or param in RESERVED:
            fail(start + 3, "type parameter conflicts with declaration")
        if words[start + 4] == b':':
            return binary_signature(start, param)
        i = expect(expect(start + 4, b'>'), b'(')
        if words[i + 6] == b'(':
            return map_signature(start, param)
        slots = []
        while words[i] != b')':
            if identifier(i) == param or words[i] in templates:
                fail(i, "parameter name conflicts with generic")
            i = expect(i + 1, b':')
            if identifier(i) == param:
                slots.append(i)
            i += 1
            if words[i] != b',':
                break
            i += 1
        i = expect(expect(i, b')'), b'->')
        if identifier(i) == param:
            slots.append(i)
        if not slots:
            fail(start, "unused type parameter")
        i += 1
        block = words[i] == b'{'
        if not block and words[i] != b':=':
            fail(i, "expected generic function body")
        depth = 0
        while i < size:
            word = words[i]
            if word == b'|':
                fail(i, "closure may only appear as an inline map argument")
            if word in templates or word == param:
                fail(i, "generic names in template bodies are unsupported")
            depth += (word == b'{') - (word == b'}')
            if depth == 0 and word == (b'}' if block else b';'):
                return i + 1, slots
            i += 1
        fail(i, "unterminated generic function")

    used = set(words)
    serial = 0

    def fresh_name():
        nonlocal serial
        while True:
            serial += 1
            fresh = f"specialized{serial}".encode()
            if fresh not in used:
                return fresh

    definitions = {}
    edits = {}
    i = 0
    while i < size:
        name = words[i]
        if i in closures:
            i = closures[i]
            continue
        if name == b'|':
            fail(i, "closure may only appear as an inline map argument")
        if name == b'{':
            scopes.append({})
        elif name == b'}' and len(scopes) > 1:
            scopes.pop()
        elif name in (b'let', b'var'):
            scopes[-1][identifier(i + 1)] = name
        if name == b'impl':
            i = register(i)
        elif name == b'fn' and words[i + 1] in templates:
            end, slots = signature(i)
            definitions[i] = (end, slots)
            i = end
        elif name in templates:
            start = names[name]
            if i < start:
                fail(i, "generic function used before definition")
            if words[i + 1] != b'<' or words[i - 1] == b'.':
                fail(i, "expected explicit generic call")
            concrete = identifier(i + 2)
            if concrete not in names or names[concrete] >= start or (
                    concrete != b'i64' and words[names[concrete]] == b'fn'):
                fail(i + 2, "expected type declared before generic function")
            close = i + 3
            instances = templates[name]
            if name in constrained:
                # The template is exactly a forwarding call. Reuse the
                # selected ordinary function, preserving both arguments.
                method, close = resolve(close, concrete)
                instances[method] = method
                edits[i] = method
            elif name in maps:
                fresh, helper = inline_callback(i + 4, concrete)
                instances[fresh] = helper
                edits[i] = fresh
            else:
                if concrete not in instances:
                    instances[concrete] = fresh_name()
                edits[i] = instances[concrete]
            expect(expect(close, b'>'), b'(')
            edits.update(dict.fromkeys(range(i + 1, close + 1), b''))
            i = close + 1
        else:
            i += 1

    # Copy trivia between tokens verbatim, including comments inside <...>.
    output = bytearray()

    def emit(data):
        if len(output) + len(data) > LIMIT:
            raise ValueError("specialized source exceeds 1 MiB")
        output.extend(data)

    cursor = 0
    for start in sorted(definitions.keys() | edits.keys()):
        if start in edits:
            emit(source[cursor:tokens[start].start()])
            emit(edits[start])
            cursor = tokens[start].end()
            continue
        end, slots = definitions[start]
        name = words[start + 1]
        if not templates[name]:
            fail(start, "unused generic function")
        emit(source[cursor:tokens[start].start()])
        if name in constrained:
            cursor = tokens[end - 1].end()
            continue
        if name in maps:
            for helper in templates[name].values():
                emit(helper)
                emit(b'\n')
            cursor = tokens[end - 1].end()
            continue
        for concrete, fresh in templates[name].items():
            cursor = tokens[start].start()
            replacements = {start + 1: fresh, start + 2: b'', start + 3: b'', start + 4: b''}
            replacements.update(dict.fromkeys(slots, concrete))
            for index, value in sorted(replacements.items()):
                emit(source[cursor:tokens[index].start()])
                emit(value)
                cursor = tokens[index].end()
            emit(source[cursor:tokens[end - 1].end()])
            emit(b'\n')
        cursor = tokens[end - 1].end()
    emit(source[cursor:])
    return bytes(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    args = parser.parse_args()
    try:
        sys.stdout.buffer.write(specialize(args.source.read_bytes()))
    except (ValueError, OSError) as error:
        sys.exit(f"specialize: {error}")
