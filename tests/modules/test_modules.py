import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[2] / "tools"
sys.path.insert(0, str(TOOLS))
from modules import ModuleError, parse_header, resolve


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

    def test_import_limit(self):
        root = b"use dep;use dep;"
        limit = 1 << 20
        data = b"x" * (limit - len(root) - 2)
        self.write("dep.nbl", data)
        self.assertEqual(len(resolve(self.root, root)[0]), limit)
        with self.assertRaisesRegex(ModuleError, "exceeds"):
            resolve(self.root, root + b" ")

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
    unittest.main()
