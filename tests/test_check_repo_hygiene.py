import importlib.util
import os
import subprocess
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
            with open(os.path.join(td, "Makefile"), "w", encoding="utf-8") as f:
                f.write("TEST_FILES ?= $(sort $(wildcard tests/test_*.py))\ntest:\n\tpython3 scripts/run_tests.py $(TEST_FILES)\n")
            self.assertEqual(self.mod.test_inventory_violations(td), [])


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


    def test_split_script_index_parts(self):
        with tempfile.TemporaryDirectory() as td:
            refs = os.path.join(td, "skills", "aoqi-guide", "references")
            os.makedirs(os.path.join(td, "scripts"))
            os.makedirs(os.path.join(td, "tests"))
            os.makedirs(refs)
            open(os.path.join(td, "scripts", "tool.py"), "w").close()
            open(os.path.join(td, "tests", "test_tool.py"), "w").close()
            with open(os.path.join(td, "tests", "README.md"), "w", encoding="utf-8") as f:
                f.write("| `tests/test_tool.py` | x |\n")
            with open(os.path.join(refs, "scripts-index.md"), "w", encoding="utf-8") as f:
                f.write("\n## 问题关键词快速定位\n\n| 关键词 | 优先查看 | 对应测试 |\n| --- | --- | --- |\n| 工具 | 文档 | 文档 |\n")
            with open(os.path.join(refs, "index-core.md"), "w", encoding="utf-8") as f:
                f.write("| `scripts/tool.py` | 离线工具 | x | `tests/test_tool.py` |\n")
            self.assertEqual(self.mod.index_inventory_violations(td), [])
            with open(os.path.join(refs, "index-core.md"), "w", encoding="utf-8") as f:
                f.write("")
            bad = self.mod.index_inventory_violations(td)
            self.assertTrue(any("scripts/tool.py" in x and "文档组" in x for x in bad), bad)

    def test_markdown_relative_links(self):
        with tempfile.TemporaryDirectory() as td:
            os.makedirs(os.path.join(td, "sub"))
            files = ["README.md", "sub/doc.md"]
            with open(os.path.join(td, "README.md"), "w", encoding="utf-8") as f:
                f.write("[ok](sub/doc.md) [anchor](sub/doc.md#x) [ext](https://example.com)\n")
            with open(os.path.join(td, "sub/doc.md"), "w", encoding="utf-8") as f:
                f.write("## x\n\n[back](../README.md)\n")
            self.assertEqual(self.mod.relative_link_violations(td, files), [])
            with open(os.path.join(td, "README.md"), "w", encoding="utf-8") as f:
                f.write("[bad-anchor](sub/doc.md#missing)\n")
            bad_anchor = self.mod.relative_link_violations(td, files)
            self.assertTrue(any("锚点不存在" in x for x in bad_anchor), bad_anchor)
            with open(os.path.join(td, "README.md"), "w", encoding="utf-8") as f:
                f.write("[ok](sub/doc.md)\n")
            with open(os.path.join(td, "sub/doc.md"), "w", encoding="utf-8") as f:
                f.write("## x\n\n[bad](missing.md)\n")
            bad = self.mod.relative_link_violations(td, files)
            self.assertTrue(any("missing.md" in x for x in bad), bad)
            with open(os.path.join(td, "README.md"), "w", encoding="utf-8") as f:
                f.write("[outside](../outside.md)\n")
            bad2 = self.mod.relative_link_violations(td, files)
            self.assertTrue(any("outside.md" in x for x in bad2), bad2)
            with open(os.path.join(td, "README.md"), "w", encoding="utf-8") as f:
                f.write("[broken](sub/\n  doc.md)\n")
            bad3 = self.mod.relative_link_violations(td, files)
            self.assertTrue(any("未闭合或跨行" in x for x in bad3), bad3)

    def test_repo_files_include_untracked_markdown(self):
        with tempfile.TemporaryDirectory() as td:
            subprocess.run(["git", "init", "-q", td], check=True)
            with open(os.path.join(td, ".gitignore"), "w", encoding="utf-8") as f:
                f.write("ignored.md\n")
            with open(os.path.join(td, "README.md"), "w", encoding="utf-8") as f:
                f.write("ok\n")
            with open(os.path.join(td, "new.md"), "w", encoding="utf-8") as f:
                f.write("x" * 181 + "\n")
            with open(os.path.join(td, "ignored.md"), "w", encoding="utf-8") as f:
                f.write("ignored\n")
            subprocess.run(["git", "-C", td, "add", ".gitignore", "README.md"], check=True)
            files = self.mod.list_repo_files(td)
            self.assertIn("README.md", files)
            self.assertIn("new.md", files)
            self.assertNotIn("ignored.md", files)
            warnings = self.mod.doc_standard_warnings(td, files)
            self.assertTrue(any(x.startswith("长行：new.md:1") for x in warnings), warnings)
            with open(os.path.join(td, "new.md"), "w", encoding="utf-8") as f:
                f.write("<<<<<<< HEAD\n")
            markers = self.mod.conflict_marker_violations(td, files, untracked=["new.md"])
            self.assertTrue(any("new.md:1" in x for x in markers), markers)

    def test_doc_size_and_line_warnings(self):
        with tempfile.TemporaryDirectory() as td:
            skill_dir = os.path.join(td, "skills/aoqi-guide")
            os.makedirs(skill_dir)
            big = os.path.join(td, "big.md")
            with open(big, "w", encoding="utf-8") as f:
                f.write("x" * (20 * 1024 + 1))
            self.assertEqual(self.mod.doc_standard_violations(td, ["big.md"]), [])
            warnings = self.mod.doc_standard_warnings(td, ["big.md"])
            self.assertTrue(any("文档超过" in x for x in warnings), warnings)
            with open(big, "w", encoding="utf-8") as f:
                f.write("x" * (50 * 1024 + 1))
            self.assertTrue(any("超过 50KB" in x for x in self.mod.doc_standard_violations(td, ["big.md"])))
            skill = os.path.join(skill_dir, "SKILL.md")
            with open(skill, "w", encoding="utf-8") as f:
                f.write("x" * (15 * 1024 + 1))
            self.assertTrue(any("SKILL.md" in x for x in self.mod.doc_standard_violations(td, ["skills/aoqi-guide/SKILL.md"])))
            with open(os.path.join(td, "long.md"), "w", encoding="utf-8") as f:
                f.write("x" * 181 + "\n| `a` | " + "y" * 301 + " |\n")
            warnings2 = self.mod.doc_standard_warnings(td, ["long.md"])
            self.assertTrue(any(x.startswith("长行：long.md:1") for x in warnings2), warnings2)
            self.assertTrue(any(x.startswith("超长表格单元格：long.md:2") for x in warnings2), warnings2)

    def test_skill_cultivation_override_clause(self):
        spec = importlib.util.spec_from_file_location("check_data_c", os.path.join(ROOT, "scripts", "check_data.py"))
        cd = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cd)
        self.assertIn("养成无需逐项点名", cd.SKILL_CONTRACT_CLAUSES)
        self.assertIn("按通关或培养需要自主执行", cd.SKILL_CONTRACT_CLAUSES)
        self.assertIn("关键节点才输出可见进展并继续推进", cd.SKILL_CONTRACT_CLAUSES)
        self.assertIn("不得逐步播报或逐条发进度", cd.SKILL_CONTRACT_CLAUSES)

    def test_text_boilerplate_check(self):
        spec = importlib.util.spec_from_file_location("check_data_t", os.path.join(ROOT, "scripts", "check_data.py"))
        cd = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cd)
        with tempfile.TemporaryDirectory() as td:
            doc = os.path.join(td, "doc.md")
            with open(doc, "w", encoding="utf-8") as f:
                f.write("按当前技能描述更新\n")
            self.assertTrue(cd.text_hygiene_violations(td), "positive clause should fail")
            with open(doc, "w", encoding="utf-8") as f:
                f.write("禁止写“按当前技能描述更新”\n")
            self.assertEqual(cd.text_hygiene_violations(td), [])

    def test_reference_template_violations(self):
        with tempfile.TemporaryDirectory() as td:
            ref_dir = os.path.join(td, "skills/aoqi-guide/references")
            os.makedirs(ref_dir)
            files = ["skills/aoqi-guide/references/a.md"]
            p = os.path.join(td, files[0])
            with open(p, "w", encoding="utf-8") as f:
                f.write("# A\n\n返回主文档：[SKILL.md](../SKILL.md)\n\n## 范围\n")
            self.assertEqual(self.mod.reference_template_violations(td, files), [])
            with open(p, "w", encoding="utf-8") as f:
                f.write("# A\n\n内容\n")
            bad = self.mod.reference_template_violations(td, files)
            self.assertTrue(any("主文档回链" in x for x in bad), bad)
            self.assertTrue(any("二级章节" in x for x in bad), bad)

    def test_duplicate_doc_warnings(self):
        with tempfile.TemporaryDirectory() as td:
            line = "重复长句" * 20 + "\n"
            with open(os.path.join(td, "a.md"), "w", encoding="utf-8") as f:
                f.write(line)
            with open(os.path.join(td, "b.md"), "w", encoding="utf-8") as f:
                f.write(line)
            bad = self.mod.duplicate_doc_warnings(td, ["a.md", "b.md"])
            self.assertEqual(len(bad), 1, bad)
            self.assertTrue(any("跨文档重复长句" in x for x in bad), bad)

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
