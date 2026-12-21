"""Interned names must preserve the spans of specific declarations."""
import json
import os
import subprocess
import sys


def reject(source, code, token, original=None):
    result = subprocess.run([sys.argv[1]], input=source, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE,
                            env=dict(os.environ, NABLA_DIAGNOSTICS="1"))
    if result.returncode != 1:
        raise AssertionError((result.returncode, result.stderr))
    diag = json.loads(result.stderr)
    start = source.rindex(token)
    if (diag["code"], diag["start"], diag["end"]) != (code, start, start + len(token)):
        raise AssertionError(diag)
    if original is not None:
        related = diag["related"]
        if (related["start"], related["end"]) != (original, original + len(token)):
            raise AssertionError(diag)


with open(sys.argv[2], "rb") as stream:
    library = stream.read()
reject(library + b"fn operation() -> i64 := 0;", "E011", b"operation",
       library.index(b"operation("))
reject(library + b"fn main() -> i64 := pair<i64>(2, 3);", "E081", b"pair")

# Earlier declarations and reads with the same spelling are out of scope.
prefix = library + b"""fn main() -> i64 {
    if (1) { let partial = 1; put(partial); }
    let """
reject(prefix + b"partial = 2; put(partial); let partial = 3; return 0; }",
       "E011", b"partial", len(prefix))
