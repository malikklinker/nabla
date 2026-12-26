"""Translate only the pinned modern.nbl into a disposable GNU C bootstrap.

This is a trusted-source reader, not a validator for Nabla programs. Its
executable only translates the same snapshot. The driver checks that output
against the independent historical build before compiling the live compiler.
"""
import hashlib
from pathlib import Path
import re

SOURCE = "2d8b311532ea6f896e6f66c8f8eb4692045bd56bca4fcf0a4dc50d5ef36d63a2"
TOKEN = re.compile(r'\s+|//[^\n]*|"[^"\\]*"|[A-Za-z_]\w*|[0-9]+|'
                   r'->|:=|=>|==|!=|<=|>=|&&|\|\||[(){};,.=:+*<>!-]')
LEVEL = {"||": 1, "&&": 2, "==": 3, "!=": 3, "<": 4, ">": 4,
         "<=": 4, ">=": 4, "+": 5, "-": 5, "*": 6}


def tokens(source):
    pos = 0
    while pos < len(source):
        match = TOKEN.match(source, pos)
        if not match:
            raise ValueError("unsupported token at byte %d" % pos)
        word = match[0]
        if not word.isspace() and not word.startswith("//"):
            yield word
        pos = match.end()
    yield ""


class Seed:
    def __init__(self, source):
        self.stream = tokens(source)
        self.word = next(self.stream)
        self.types = {"i64": "I"}
        self.variants = {}
        self.serial = 0

    def pop(self, expected=None):
        word = self.word
        if expected is not None and word != expected:
            raise ValueError("expected %s, got %s" % (expected, word))
        self.word = next(self.stream)
        return word

    def take(self, word):
        if self.word != word:
            return False
        self.pop()
        return True

    def fresh(self):
        self.serial += 1
        return "tmp%d" % self.serial

    def fields(self, end):
        fields = []
        while self.word != end:
            name = self.pop()
            self.pop(":")
            fields.append(self.types[self.pop()] + " n_" + name)
            if not self.take(","):
                break
        self.pop(end)
        return fields

    def declaration(self):
        kind, name = self.pop(), self.pop()
        if kind == "fn":
            self.function(name)
            return
        self.pop("{")
        if kind == "type":
            body = "; ".join(self.fields("}")) + ";"
        elif kind == "enum":
            body = "I tag;"
            tag = 0
            while not self.take("}"):
                arm = self.pop()
                self.variants[name, arm] = tag
                if self.take("("):
                    body += " %s f%d;" % (self.types[self.pop()], tag)
                    self.pop(")")
                tag += 1
                self.take(",")
        else:
            raise ValueError(kind)
        self.types[name] = "T_" + name
        print("typedef struct { %s } T_%s;" % (body, name))

    def function(self, name):
        self.pop("(")
        params = self.fields(")")
        self.pop("->")
        result = self.types[self.pop()]
        self.fallible = self.take("!")
        if self.fallible:
            success = self.types[self.pop()]
            # There is one fallible function in this snapshot.
            print("typedef struct { I tag; %s f0; %s f1; } Result;" % (success, result))
            result = "Result"
        print("%s n_%s(%s)" % (result, name, ", ".join(params) or "void"))
        if self.take(":="):
            print("{ return %s; }" % self.expr())
            self.pop(";")
        else:
            self.block()

    def block(self):
        self.pop("{")
        print("{")
        while not self.take("}"):
            word = self.pop()
            if word in ("while", "if"):
                self.pop("(")
                print("%s (%s)" % (word, self.expr()))
                self.pop(")")
                self.block()
                if self.take("else"):
                    print("else")
                    self.block()
                continue
            if word in ("let", "var"):
                name = self.pop()
                self.pop("=")
                print("__auto_type n_%s = %s;" % (name, self.expr()))
            elif word == "return" or (word == "fail" and self.word != "("):
                value = self.expr()
                if self.fallible:
                    tag = int(word == "fail")
                    value = "(Result){.tag=%d, .f%d=%s}" % (tag, tag, value)
                print("return %s;" % value)
            elif self.take("="):
                print("n_%s = %s;" % (word, self.expr()))
            else:
                print(self.call(word) + ";")
            self.pop(";")
        print("}")

    def call(self, name):
        self.pop("(")
        if name in ("size_of", "offset_of"):
            typ = self.types[self.pop()]
            if name == "offset_of":
                self.pop(",")
                result = "__builtin_offsetof(%s,n_%s)" % (typ, self.pop())
            else:
                result = "sizeof(%s)" % typ
            self.pop(")")
            return "((I)%s)" % result
        setup, args = [], []
        while self.word != ")":
            arg = self.expr()
            key = self.fresh()
            setup.append("__auto_type %s = %s;" % (key, arg))
            args.append(key)
            if not self.take(","):
                break
        self.pop(")")
        if not args:
            return "n_%s()" % name
        values = ", ".join(args)
        if name in self.types:
            expr = "(%s){%s}" % (self.types[name], values)
        else:
            expr = "n_%s(%s)" % (name, values)
        return "({ %s %s; })" % (" ".join(setup), expr)

    def match(self):
        # All matches in the frozen source return i64.
        key, out = self.fresh(), self.fresh()
        lines = ["({ __auto_type %s = %s; I %s; switch (%s.tag) {" %
                 (key, self.expr(), out, key)]
        self.pop("{")
        while not self.take("}"):
            name = self.pop()
            if name in ("Ok", "Err"):
                tag = int(name == "Err")
            else:
                self.pop(".")
                tag = self.variants[name, self.pop()]
            lines.append("case %d: {" % tag)
            if self.take("("):
                lines.append("__auto_type n_%s = %s.f%d;" % (self.pop(), key, tag))
                self.pop(")")
            self.pop("=>")
            lines.append("%s = %s; break; }" % (out, self.expr()))
            self.take(",")
        lines.append("default: abort(); } %s; })" % out)
        return " ".join(lines)

    def expr(self, minimum=1):
        word = self.pop()
        if word == "(":
            value = self.expr()
            self.pop(")")
        elif word == "!":
            value = "((I)!(%s))" % self.expr(7)
        elif word == "try":
            key = self.fresh()
            value = ("({ __auto_type %s = %s; if (%s.tag) return %s; %s.f0; })" %
                     (key, self.expr(7), key, key, key))
        elif word == "match":
            value = self.match()
        elif word.isdigit():
            value = word + "LL"
        elif word.startswith('"'):
            value = word
        elif self.word == "(":
            value = self.call(word)
        elif word in self.types and self.take("."):
            tag = self.variants[word, self.pop()]
            value = "(%s){.tag=%d" % (self.types[word], tag)
            if self.take("("):
                value += ", .f%d=%s" % (tag, self.expr())
                self.pop(")")
            value += "}"
        else:
            value = "n_" + word
        while self.take("."):
            value += ".n_" + self.pop()
        while LEVEL.get(self.word, 0) >= minimum:
            op = self.pop()
            key = self.fresh()
            right = self.expr(LEVEL[op] + 1)
            # Keep the RHS inside && or || so effects remain conditional.
            value = "({ I %s = %s; (I)(%s %s %s); })" % (key, value, key, op, right)
        return value


if __name__ == "__main__":
    snapshot_error = "Modern compiler snapshot missing or changed"
    try:
        data = Path(__file__).with_name("modern.nbl").read_bytes()
    except FileNotFoundError:
        raise SystemExit(snapshot_error)
    if hashlib.sha256(data).hexdigest() != SOURCE:
        raise SystemExit(snapshot_error)
    seed = Seed(data.decode("ascii"))
    while seed.word:
        seed.declaration()
