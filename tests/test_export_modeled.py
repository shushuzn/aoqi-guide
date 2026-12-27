#!/usr/bin/env python3
"""export_modeled.py 离线回归测试：`python3 tests/test_export_modeled.py`。"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "export_modeled.py")


def load_mod():
    spec = importlib.util.spec_from_file_location("export_modeled_for_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_main(mod, args):
    old = sys.argv
    sys.argv = ["export_modeled.py"] + list(args)
    try:
        return mod.main()
    finally:
        sys.argv = old


def test_collect_and_cli():
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        models = os.path.join(td, "models")
        os.makedirs(models)
        for name in ("456.json", "123.json"):
            open(os.path.join(models, name), "w", encoding="utf-8").close()
        for name in ("readme.json", "abc.txt"):
            open(os.path.join(models, name), "w", encoding="utf-8").close()
        mod.MODELS_DIR = models
        out = os.path.join(td, "out", "modeled-sids.json")
        os.makedirs(os.path.dirname(out))
        mod.OUT_PATH = out
        assert mod.collect_ids() == ["123", "456"]
        assert run_main(mod, []) == 0
        with open(out, encoding="utf-8") as f:
            data = json.load(f)
        assert data == {"schema": "aoqi-modeled-sids/1", "ids": ["123", "456"]}, data
        assert run_main(mod, ["--check"]) == 0
        with open(out, "w", encoding="utf-8") as f:
            json.dump({"schema": "aoqi-modeled-sids/1", "ids": ["123"]}, f)
        assert run_main(mod, ["--check"]) == 1
        os.unlink(out)
        assert run_main(mod, ["--check"]) == 1
    print("  ok  收集 id、生成文件与 --check 一致/不一致/缺文件三种结果")


def main():
    test_collect_and_cli()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()
