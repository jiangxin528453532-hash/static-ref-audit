import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from static_ref_audit import scan, css_references, HTMLRefs

SCRIPT = Path(__file__).resolve().parents[1] / "static_ref_audit.py"


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def file(self, name, text=""):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def check(self):
        return scan(self.root, {".git", "node_modules"})

    def codes(self):
        return [f["code"] for f in self.check()["findings"]]

    def test_relative_root_and_percent_paths(self):
        self.file("assets/picture one.svg")
        self.file("pages/demo.html", '<img src="../assets/picture%20one.svg?x=1#id"><img src="/assets/picture%20one.svg">')
        self.assertEqual(self.check()["references"], 2)
        self.assertEqual(self.codes(), [])

    def test_missing_has_line_and_no_query(self):
        self.file("index.html", '\n<img src="missing.png?key=fictional">')
        result = self.check()["findings"][0]
        self.assertEqual((result["line"], result["code"], result["reference"]), (2, "missing", "missing.png"))

    def test_case_mismatch(self):
        self.file("Assets/Logo.svg")
        self.file("index.html", '<img src="assets/Logo.svg">')
        self.assertEqual(self.codes(), ["case_mismatch"])

    def test_outside_root(self):
        self.file("index.html", '<img src="../elsewhere.svg"><img src="/%2e%2e/elsewhere.svg">')
        self.assertEqual(self.codes(), ["outside_root", "outside_root"])

    def test_symlink_escape(self):
        with tempfile.TemporaryDirectory() as outside:
            external = Path(outside)/"external.svg"
            external.write_text("demo")
            try:
                (self.root/"link.svg").symlink_to(external)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks unavailable")
            self.file("index.html", '<img src="link.svg">')
            self.assertEqual(self.codes(), ["outside_root"])

    def test_external_and_dynamic_skipped(self):
        self.file("index.html", '<img src="https://example.invalid/image.svg"><img src="//example.invalid/a"><a href="#top">x</a><img src="{{ asset }}"><img src="data:image/png;base64,AAA">')
        result = self.check()
        self.assertEqual((result["references"], result["skipped"], result["findings"]), (0, 5, []))

    def test_css_comments_strings_import(self):
        text = '/* url(no.png) */\n@import "theme.css";\n.x{background:url("real image.png");content:"url(fake)"}'
        refs = list(css_references(text))
        self.assertEqual([(r.value, r.line) for r in refs], [("theme.css", 2), ("real image.png", 3)])

    def test_css_relative_and_missing(self):
        self.file("assets/sub/base.css", '@import "../theme.css";\n.a{background: url(../missing.svg)}')
        self.file("assets/theme.css")
        self.assertEqual(self.codes(), ["missing"])

    def test_html_inline_styles(self):
        self.file("icon.svg")
        self.file("index.html", '<style>\n.x{background:url(icon.svg)}\n</style><p style="background:url(missing.svg)">x</p>')
        result = self.check()
        self.assertEqual(result["references"], 2)
        self.assertEqual([f["line"] for f in result["findings"]], [3])

    def test_base_srcset_counted_as_skipped(self):
        self.file("index.html", '<base href="/other/"><img src="p.svg" srcset="x.svg 1x,y.svg 2x">')
        self.assertEqual((self.check()["references"], self.check()["skipped"]), (0, 2))

    def test_excluded_directories(self):
        self.file("node_modules/example/index.html", '<img src="no.svg">')
        self.file("index.html")
        self.assertEqual(self.check()["files"], 1)

    def test_directory_asset_disallowed(self):
        (self.root/"assets").mkdir()
        self.file("index.html", '<img src="/assets"><a href="/assets/">directory</a>')
        self.assertEqual(self.codes(), ["not_file"])

    def test_utf8_error(self):
        (self.root/"index.html").write_bytes(b"\xff")
        self.assertEqual(self.codes(), ["read_error"])

    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT), *map(str,args)], capture_output=True, text=True)

    def test_cli_example_exit_zero(self):
        result = self.run_cli(SCRIPT.parent/"examples/site")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("issues=0", result.stdout)

    def test_cli_json_exit_one(self):
        self.file("index.html", '<img src="missing.svg">')
        result = self.run_cli(self.root,"--format","json")
        self.assertEqual(result.returncode,1)
        self.assertEqual(json.loads(result.stdout)["findings"][0]["code"],"missing")

    def test_cli_invalid_root_exit_two(self):
        result = self.run_cli(self.root/"no")
        self.assertEqual(result.returncode,2)
        self.assertIn("invalid or unreadable root",result.stderr)


if __name__ == "__main__":
    unittest.main()
