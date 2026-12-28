import importlib.util
import os
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "check_repo_hygiene.py")


def load_mod():
    spec = importlib.util.spec_from_file_location("check_repo_hygiene_t", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class HygieneTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_mod()

    def test_sensitive_tracked_paths(self):
        files = [
            "README.md",
            "scripts/aoqi-scan.py",
            "aoqi-owned.json",
            ".aoqi-login/account.json",
            ".spirits-cache/pet-dict.json",
            "scripts/__pycache__/x.pyc",
            "aoqi-activity-preview.json",
            "aoqi-reback-exchange-apply.json",
            "docs/data/spirits-index.json",
        ]
        bad = self.mod.sensitive_tracked_violations(files)
        self.assertEqual(len(bad), 6)
        joined = "\n".join(bad)
        self.assertIn("aoqi-owned.json", joined)
        self.assertIn(".aoqi-login/account.json", joined)
        self.assertIn("__pycache__", joined)
        self.assertIn("aoqi-reback-exchange-apply.json", joined)
        self.assertNotIn("docs/data/spirits-index.json", joined)

    def test_conflict_markers_detected(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "a.md")
            with open(p, "w", encoding="utf-8") as f:
                f.write("ok\n<<<<<<< HEAD\nours\n=======\ntheirs\n>>>>>>> branch\n")
            bad = self.mod.conflict_marker_violations(td, ["a.md"])
            self.assertEqual(len(bad), 2)
            self.assertIn("a.md:2", bad[0])
            self.assertIn("a.md:6", bad[1])


    def test_test_inventory_matches_makefile(self):
        with tempfile.TemporaryDirectory() as td:
            os.mkdir(os.path.join(td, "tests"))
            for name in ("test_a.py", "test_b.py"):
                open(os.path.join(td, "tests", name), "w").close()
            with open(os.path.join(td, "Makefile"), "w", encoding="utf-8") as f:
                f.write("test:\n\tpython3 tests/test_a.py\n")
            bad = self.mod.test_inventory_violations(td)
            self.assertTrue(any("test_b.py" in x for x in bad), bad)
            with open(os.path.join(td, "Makefile"), "w", encoding="utf-8") as f:
                f.write("test:\n\tpython3 tests/test_a.py\n\tpython3 tests/test_b.py\n\tpython3 tests/test_missing.py\n")
            bad2 = self.mod.test_inventory_violations(td)
            self.assertTrue(any("test_missing.py" in x for x in bad2), bad2)


    def test_script_and_test_indexes(self):
        with tempfile.TemporaryDirectory() as td:
            os.makedirs(os.path.join(td, "scripts"))
            os.makedirs(os.path.join(td, "tests"))
            os.makedirs(os.path.join(td, "skills", "aoqi-guide", "references"))
            open(os.path.join(td, "scripts", "tool.py"), "w").close()
            open(os.path.join(td, "tests", "test_tool.py"), "w").close()
            with open(os.path.join(td, "skills/aoqi-guide/references/scripts-index.md"), "w", encoding="utf-8") as f:
                f.write("| `scripts/tool.py` | 离线工具 | x | `tests/test_tool.py` |\n")
            with open(os.path.join(td, "skills/aoqi-guide/references/scripts-index.md"), "a", encoding="utf-8") as f:
                f.write("\n## 问题关键词快速定位\n\n| 关键词 | 优先查看 | 对应测试 |\n| --- | --- | --- |\n| 工具 | `scripts/tool.py` | `tests/test_tool.py` |\n")
            with open(os.path.join(td, "tests/README.md"), "w", encoding="utf-8") as f:
                f.write("| `tests/test_tool.py` | x |\n")
            self.assertEqual(self.mod.index_inventory_violations(td), [])
            with open(os.path.join(td, "skills/aoqi-guide/references/scripts-index.md"), "w", encoding="utf-8") as f:
                f.write("| `scripts/tool.py` | 离线工具 | x | 无 |\n")
            with open(os.path.join(td, "skills/aoqi-guide/references/scripts-index.md"), "a", encoding="utf-8") as f:
                f.write("\n## 问题关键词快速定位\n\n| 关键词 | 优先查看 | 对应测试 |\n| --- | --- | --- |\n| 工具 | `scripts/tool.py` | `tests/test_tool.py` |\n")
            bad = self.mod.index_inventory_violations(td)
            self.assertTrue(any("缺少对应测试或手工/校验标记" in x for x in bad), bad)


    def test_readme_links_script_index(self):
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "README.md"), "w", encoding="utf-8") as f:
                f.write("见 skills/aoqi-guide/references/scripts-index.md\n")
            self.assertEqual(self.mod.readme_index_link_violations(td), [])
            with open(os.path.join(td, "README.md"), "w", encoding="utf-8") as f:
                f.write("没有链接\n")
            self.assertEqual(len(self.mod.readme_index_link_violations(td)), 1)


    def test_quick_lookup_requires_real_refs(self):
        with tempfile.TemporaryDirectory() as td:
            os.makedirs(os.path.join(td, "scripts"))
            os.makedirs(os.path.join(td, "tests"))
            os.makedirs(os.path.join(td, "skills", "aoqi-guide", "references"))
            open(os.path.join(td, "scripts", "tool.py"), "w").close()
            open(os.path.join(td, "tests", "test_tool.py"), "w").close()
            idx = os.path.join(td, "skills/aoqi-guide/references/scripts-index.md")
            with open(idx, "w", encoding="utf-8") as f:
                f.write("| `scripts/tool.py` | x |\n")
            with open(os.path.join(td, "tests/README.md"), "w", encoding="utf-8") as f:
                f.write("`tests/test_tool.py`\n")
            bad = self.mod.index_inventory_violations(td)
            self.assertTrue(any("快速定位" in x for x in bad), bad)
            with open(idx, "a", encoding="utf-8") as f:
                f.write("\n## 问题关键词快速定位\n\n| 关键词 | 优先查看 | 对应测试 |\n| --- | --- | --- |\n| 工具 | `scripts/missing.py` | `tests/test_missing.py` |\n")
            bad2 = self.mod.index_inventory_violations(td)
            self.assertTrue(any("missing.py" in x for x in bad2), bad2)

    def test_parallel_test_runner_reports_failures(self):
        import contextlib
        import io
        spec = importlib.util.spec_from_file_location(
            "run_tests_t", os.path.join(ROOT, "scripts", "run_tests.py"))
        runner = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(runner)
        with tempfile.TemporaryDirectory() as td:
            os.mkdir(os.path.join(td, "tests"))
            with open(os.path.join(td, "tests", "test_pass.py"), "w", encoding="utf-8") as f:
                f.write("print('pass-case')\n")
            with open(os.path.join(td, "tests", "test_fail.py"), "w", encoding="utf-8") as f:
                f.write("raise SystemExit('boom-case')\n")
            runner.ROOT = td
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                rc = runner.main(["tests/test_pass.py", "tests/test_fail.py", "-j", "2"])
            out = buf.getvalue()
            self.assertEqual(rc, 1)
            self.assertIn("1/2 通过", out)
            self.assertIn("tests/test_fail.py", out)
            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc2 = runner.main(["tests/test_pass.py"])
            self.assertEqual(rc2, 0)
            self.assertIn("1/1 通过", buf2.getvalue())

    def test_actual_repo_is_clean(self):
        violations = self.mod.check_repo(ROOT)
        self.assertEqual(violations, [], "\n".join(violations))


if __name__ == "__main__":
    unittest.main()
