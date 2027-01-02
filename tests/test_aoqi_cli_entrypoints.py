#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""扫描 scripts/ 薄包装 CLI 入口的离线回归测试。

背景：公共实现迁入 `aoqi/` 后，部分 `scripts/aoqi-*.py` 只剩
`from aoqi.<module> import *`。若对应公共模块定义了 `main()`，包装脚本必须保留
`if __name__ == "__main__"` 调用，否则直接执行脚本会 rc=0 且静默空跑。
"""
from __future__ import annotations

import ast
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")
PKG = os.path.join(ROOT, "aoqi")


def _package_has_main(module_name: str) -> bool:
    path = os.path.join(PKG, f"{module_name}.py")
    if not os.path.isfile(path):
        return False
    tree = ast.parse(open(path, encoding="utf-8").read(), filename=path)
    return any(
        isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "main"
        for node in tree.body
    )


def _wrapper_calls_main(tree: ast.AST) -> bool:
    for node in getattr(tree, "body", []):
        if not isinstance(node, ast.If):
            continue
        test = node.test
        is_name_guard = (
            isinstance(test, ast.Compare)
            and isinstance(test.left, ast.Name)
            and test.left.id == "__name__"
            and len(test.comparators) == 1
            and isinstance(test.comparators[0], ast.Constant)
            and test.comparators[0].value == "__main__"
        )
        if not is_name_guard:
            continue
        for sub in ast.walk(node):
            if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name) and sub.func.id == "main":
                return True
    return False


def _wrappers_with_package_main() -> list[str]:
    names: list[str] = []
    import_re = re.compile(r"^from\s+aoqi\.([A-Za-z_][A-Za-z0-9_]*)\s+import\b", re.M)
    for name in sorted(os.listdir(SCRIPTS)):
        if not name.endswith(".py"):
            continue
        path = os.path.join(SCRIPTS, name)
        source = open(path, encoding="utf-8").read()
        modules = set(import_re.findall(source))
        if any(_package_has_main(mod) for mod in modules):
            names.append(name)
    return names


def test_cli_wrappers_with_package_main_call_main():
    checked = []
    missing = []
    import_re = re.compile(r"^from\s+aoqi\.([A-Za-z_][A-Za-z0-9_]*)\s+import\b", re.M)
    for name in sorted(os.listdir(SCRIPTS)):
        if not name.endswith(".py"):
            continue
        path = os.path.join(SCRIPTS, name)
        source = open(path, encoding="utf-8").read()
        modules = set(import_re.findall(source))
        if not any(_package_has_main(mod) for mod in modules):
            continue
        checked.append(name)
        tree = ast.parse(source, filename=path)
        if not _wrapper_calls_main(tree):
            missing.append(name)
    assert checked, "未扫描到任何引用 aoqi 公共模块的薄包装脚本"
    assert not missing, "薄包装引用含 main() 的公共模块但缺少 CLI 入口调用：" + ", ".join(missing)


def test_cli_wrappers_help_smoke():
    wrappers = _wrappers_with_package_main()
    assert wrappers, "未找到需要 CLI 冒烟的薄包装脚本"
    failures = []
    for name in wrappers:
        path = os.path.join(SCRIPTS, name)
        proc = subprocess.run(
            [sys.executable, path, "--help"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=30,
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
        output = (proc.stdout or "") + (proc.stderr or "")
        if proc.returncode != 0 or not output.strip():
            failures.append(f"{name}(rc={proc.returncode}, bytes={len(output.encode('utf-8'))})")
    assert not failures, "薄包装 --help 静默空跑或失败：" + ", ".join(failures)


def main():
    test_cli_wrappers_with_package_main_call_main()
    print("  ok  所有引用公共 main() 的脚本薄包装均保留 CLI 入口调用")
    test_cli_wrappers_help_smoke()
    print("  ok  所有脚本薄包装 --help 均正常输出并退出 0")
    print("全部通过 ✓")


if __name__ == "__main__":
    main()
