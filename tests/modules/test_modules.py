import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[2] / "tools"
sys.path.insert(0, str(TOOLS))
from modules import ModuleError, parse_header, resolve

FRONTEND = None


class Modules(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "main.nbl"

    def write(self, name, data):
        path = self.root.parent / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def test_no_header(self):
        for source in (b"", b" // use unknown;", b'// module foo;\nfn f() { emit("use x;"); }',
                       b"module_name", b"uses"):
            self.assertEqual(resolve(None, source), (source, 0))

    def test_bundled_std(self):
        # Both imports depend on the same bundled arena.
        ranges = []
        resolve(self.root, b"use std.text; use std.interner;", ranges)
        self.assertEqual([entry[2].name for entry in ranges],
                         ["arena.nbl", "text.nbl", "interner.nbl"])
        self.assertTrue(all(entry[2].parent == TOOLS.parent / "std" for entry in ranges))

    def test_relative_std_cycle(self):
        # The root is relative but its bundled import resolves absolutely.
        path = Path(os.path.relpath(TOOLS.parent / "std" / "arena.nbl"))
        with self.assertRaisesRegex(ModuleError, "cycle"):
            resolve(path, b"use std.arena;")

    def test_local_std_is_self_contained(self):
        self.write("local/std/text.nbl", b"local")
        data, _ = resolve(self.root, b"use local.std.text;")
        self.assertTrue(data.startswith(b"local\f"))
        with self.assertRaisesRegex(ModuleError, "missing module"):
            resolve(self.root, b"use local.std.interner;")

    def test_std_link_cannot_redirect_import(self):
        (self.root.parent / "local").mkdir()
        (self.root.parent / "local/std").symlink_to(TOOLS.parent / "std")
        with self.assertRaisesRegex(ModuleError, "symlink"):
            resolve(self.root, b"use local.std.text;")

    def test_mask(self):
        body, label, imports = parse_header(b"// pre\nmodule a;\r\nuse\tx // hi\n.y; fn")
        self.assertEqual(body, b"// pre\n         \r\n   \t       \n    fn")
        self.assertEqual(label, "a")
        self.assertEqual(imports, [("x.y", 18)])

    def test_diamond(self):
        base = self.write("lib/base.nbl", b"B// eof")
        left = self.write("lib/left.nbl", b"use base;L")
        right = self.write("right.nbl", b"use lib.base;R")
        self.root.write_bytes(b"on disk")
        ranges = []
        data, prefix = resolve(self.root, b"use lib.left;use right;M", ranges)
        self.assertEqual(data[:prefix], b"B// eof\f\n         L\f\n             R\f\n")
        self.assertEqual(data[prefix:], b" " * 23 + b"M")
        self.assertEqual(ranges, [(0, 7, base, 0), (9, 19, left, 0), (21, 35, right, 13)])

    def test_bad_headers(self):
        for source in (b"use ../x;", b"use /x;", b"use x/y;", b"use 2;", b"use x..y;",
                       b"module x", b"module x;module y;", b"use x;module y;"):
            with self.subTest(source=source), self.assertRaises(ModuleError):
                parse_header(source)
        with self.assertRaisesRegex(ModuleError, "local file"):
            resolve(None, b"use x;")

    def test_transitive_error(self):
        for source, error in [(b"use missing;", "missing module"), (b"use ;", "byte 4"),
                              (b"use main;", "cycle"), (b"use dep;", "cycle")]:
            self.write("main.nbl", b"// hi\nuse dep;")
            self.write("dep.nbl", source)
            with self.assertRaisesRegex(ModuleError, error) as caught:
                resolve(self.root)
            self.assertEqual(caught.exception.offset, 6)

    def test_symlink(self):
        path = self.write("lib/x.nbl", b"X")
        (path.parent / "y.nbl").symlink_to(path)
        (self.root.parent / "alias").symlink_to(path.parent)
        for source in (b"use alias.x;", b"use lib.y;"):
            with self.assertRaisesRegex(ModuleError, "symlink"):
                resolve(self.root, source)

    def test_bundled_namespace(self):
        self.write("std/bytes.nbl", b"shadow")
        self.write("std/unbundled.nbl", b"local only")
        self.write("std.nbl", b"bare")
        self.write("standard/bytes.nbl", b"ordinary")
        parts = []
        data, prefix = resolve(self.root, b"use std.bytes;use std;use standard.bytes;", parts)
        self.assertEqual(parts[0][2], TOOLS.parent / "std/bytes.nbl")
        self.assertNotIn(b"shadow", data)
        self.assertTrue(data[:prefix].endswith(b"bare\f\nordinary\f\n"))
        with self.assertRaisesRegex(ModuleError, "missing module std.unbundled"):
            resolve(self.root, b"use std.unbundled;")

    def test_bundled_identity(self):
        base = self.write("std/base.nbl", b"B")
        client = self.write("std/client.nbl", b"use base;use std.base;C")
        # Relative CLI paths and absolute bundled paths share a single identity.
        with patch("modules.BUNDLE_ROOT", self.root.parent):
            data, prefix = resolve(os.path.relpath(client))
            self.assertEqual(data[:prefix], b"B\f\n")
            with self.assertRaisesRegex(ModuleError, "cycle"):
                resolve(os.path.relpath(base), b"use std.base;")

    def test_bundled_symlinks(self):
        target = self.write("library/base.nbl", b"B")
        (self.root.parent / "std").symlink_to(target.parent)
        with patch("modules.BUNDLE_ROOT", self.root.parent):
            with self.assertRaisesRegex(ModuleError, "symlink"):
                resolve(self.root, b"use std.base;")
        bundle = self.write("bundle/std/real.nbl", b"B").parent
        (bundle / "link.nbl").symlink_to(target)
        (bundle / "nested").symlink_to(target.parent)
        with patch("modules.BUNDLE_ROOT", bundle.parent):
            for source in (b"use std.link;", b"use std.nested.base;"):
                with self.subTest(source=source), self.assertRaisesRegex(ModuleError, "symlink"):
                    resolve(self.root, source)

    def test_import_limit(self):
        root = b"use dep;use dep;"
        limit = 1 << 20
        data = b"x" * (limit - len(root) - 2)
        self.write("dep.nbl", data)
        self.assertEqual(len(resolve(self.root, root)[0]), limit)
        with self.assertRaisesRegex(ModuleError, "exceeds"):
            resolve(self.root, root + b" ")

    def check_error(self):
        if FRONTEND is None:
            self.skipTest("pass the compiler path to run --check cases")
        result = subprocess.run([sys.executable, TOOLS / "modules.py", "--check",
                                 FRONTEND, self.root], stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
        self.assertEqual(result.returncode, 1, result.stderr)
        return result.stderr

    def test_check_bundled_spans(self):
        self.write("main.nbl", b"use std.bytes;\nfn digit(x: i64) -> i64 := x;")
        error = self.check_error()
        self.assertIn("error[E011]", error)
        self.assertIn(f"--> {self.root}:2:4", error)
        self.assertIn(f"::: {TOOLS.parent / 'std/bytes.nbl'}:", error)

    def test_check_imported_spans(self):
        # Both definitions start after a nonempty dependency in the combined input.
        self.write("main.nbl", b"use lib.outer;\nfn main() -> i64 := 0;")
        self.write("lib/base.nbl", b"module base;\nfn base_value() -> i64 := 0;")
        first = self.write("lib/inner.nbl", b"use base; fn value() -> i64 := 1;")
        second = self.write("lib/outer.nbl", b"use inner;\n  fn value() -> i64 := 2;")
        error = self.check_error()
        self.assertIn("error[E011]: duplicate or shadowed name", error)
        self.assertIn(f"--> {second}:2:6", error)
        self.assertIn("2 |   fn value() -> i64 := 2;\n  |      ^^^^^", error)
        self.assertIn(f"::: {first}:1:14", error)
        self.assertIn("1 | use base; fn value() -> i64 := 1;\n  |              ----- first defined here", error)

    def test_check_generic_instance(self):
        definition = self.write("lib.nbl", b"module lib;\nfn invalid<T>(x: T) -> i64 := x;")
        self.write("main.nbl", b"use lib;\ntype A { n: i64 }\nfn main() -> i64 := invalid<A>(A(1));")
        error = self.check_error()
        self.assertIn("error[E020]", error)
        self.assertIn(f"--> {definition}:2:", error)
        self.assertIn(f"::: {self.root}:3:21", error)
        self.assertIn("instantiated here", error)

    def test_check_nested_header(self):
        self.write("main.nbl", b"use lib.outer;")
        self.write("lib/outer.nbl", b"use inner;")
        for header, column, message in [
            (b"use x..y;", 7, "expected module name"),
            (b"use x", 6, "expected ';' after module name"),
        ]:
            with self.subTest(header=header):
                inner = self.write("lib/inner.nbl", b"// header\n" + header)
                error = self.check_error()
                self.assertIn(f"error[E003]: {message}", error)
                self.assertIn(f"--> {inner}:2:{column}", error)
                self.assertIn(f"2 | {header.decode()}\n  | {' ' * (column - 1)}^", error)

    def test_check_missing_semicolon(self):
        self.write("main.nbl", b"use lib;\nfn main() -> i64 := 0;")
        lib = self.write("lib.nbl", b"module lib;\nfn f() -> i64 {\n    return 1\n}")
        error = self.check_error()
        self.assertIn("error[E001]: expected delimiter `;`", error)
        self.assertIn(f"--> {lib}:4:1", error)
        self.assertIn("4 | }\n  | ^", error)

    def test_cli(self):
        self.write("ok.nbl", b"A")
        for source in (b"use ok;B", b"use ok;use main;"):
            self.root.write_bytes(source)
            result = subprocess.run([sys.executable, TOOLS / "modules.py", self.root],
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            if source.endswith(b"B"):
                self.assertEqual((result.returncode, result.stdout, result.stderr),
                                 (0, b"A\f\n       B", b""))
            else:
                self.assertEqual((result.returncode, result.stdout), (1, b""))
                self.assertIn(b"E003 byte 7: import cycle", result.stderr)


if __name__ == "__main__":
    if len(sys.argv) > 1 and Path(sys.argv[1]).is_file():
        FRONTEND = Path(sys.argv.pop(1)).resolve()
    unittest.main()
