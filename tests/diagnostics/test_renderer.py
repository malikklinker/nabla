"""Run standalone for rendering, or pass one or more bootstrap executables."""
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import diagnostics


def check_rendering():
    assert diagnostics.parse(b"span 0 1\nGCC: error\n") is None
    diag = diagnostics.parse(
        b'span 0 1\n{"code":"E011","start":3,"end":5,"message":"duplicate","help":"rename"}\n'
    )
    diag["related"] = dict(start=0, end=2, path="lib.nbl", source=b"ab",
                           message="first defined here")
    assert diagnostics.render(diag, "file.nbl", b"x\n\tab\x1b\r\n") == """error[E011]: duplicate
  --> file.nbl:2:2
  |
2 |     ab?
  |     ^^
  ::: lib.nbl:1:1
  |
1 | ab
  | -- first defined here
  = help: rename"""
    eof = dict(code="E001", message="expected name", start=2, end=2)
    assert diagnostics.render(eof, "src", b"x\n").endswith("src:2:1\n  |\n2 | \n  | ^")


def check_compiler(compiler):
    def diagnose(file, code, detail):
        data = file if isinstance(file, bytes) else (ROOT / "tests" / file).read_bytes()
        result = subprocess.run([compiler], input=data, stdout=subprocess.DEVNULL,
                                stderr=subprocess.PIPE, env=dict(os.environ, NABLA_DIAGNOSTICS="1"))
        diag = diagnostics.parse(result.stderr)
        assert result.returncode == 1 and diag, result.stderr
        assert diag["code"] == code and detail in diag["message"], diag
        assert 0 <= diag["start"] <= diag["end"] <= len(data) and diag["help"], diag
        return diag

    diagnose(b"fn main() -> i64 { if (1) { return 1; } }", "E061", "missing return")
    diagnose(b"fn main() -> i64 { let value = 0; return 1; }", "E062", "unused local")
    diagnose(b"enum E { X } fn f() -> E!i64 := 0; fn main() -> i64 { let r = f(); return 1; }", "E040", "unhandled result")
    assert diagnose("compile-fail/delimiter.nbl", "E001", "delimiter")["expected"] == ";"
    assert diagnose("compile-fail/immutable.nbl", "E013", "let")["related"]["start"] == 23
    diagnose("compile-fail/arity.nbl", "E021", "expected 1, found 0")
    mismatch = diagnose("types/fail/identity.nbl", "E020", "expected `Span`, found `Range`")
    assert mismatch["related"]["message"] == "parameter type declared here"
    diagnose("types/fail/missing.nbl", "E030", "missing `Blue`")
    diagnose("compile-fail/type.nbl", "E023", "unknown type `i32`")
    diagnose("errors/fail/missing-err.nbl", "E030", "missing `Err`")
    diagnose("errors/fail/payload-type.nbl", "E020", "expected `Pair`, found `i64`")
    diagnose("errors/fail/try-type.nbl", "E046", "expected `Other`, found `Problem`")


    def typo(body, name):
        source = f"fn main() -> i64 {{ {body} return {name}; }}".encode()
        return diagnose(source, "E010", "unknown name")

    for name in ("ttoal", "tota", "totall", "totel"):
        diag = typo("let total = 1;", name)
        assert diag["help"] == "did you mean `total`?" and diag["related"]["start"] == 23
    assert "related" not in typo("let total = 1; let totals = 2;", "totall")
    assert "related" not in typo("if (1) { let total = 1; }", "totall")
    assert "related" not in typo("let total = 1;", "totall()")
    assert "related" not in typo("let total = 1;", "tutel")
    assert "related" not in typo("let total = totall;", "total")
    call = b"fn count() -> i64 := 1; fn main() -> i64 := coutn();"
    assert diagnose(call, "E010", "coutn")["help"] == "did you mean `count`?"


if __name__ == "__main__":
    check_rendering()
    for executable in sys.argv[1:]:
        check_compiler(executable)
    print("Diagnostic renderer checks passed")
