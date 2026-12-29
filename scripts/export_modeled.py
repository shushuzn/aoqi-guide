#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 sim/models/<sid>.json 里的精灵 id 导出到 docs/data/modeled-sids.json。

「我的精灵」页用它把扫描到的拥有精灵分成「已建模」与「未建模」，导出求解器可用的
候选池（sim/solve.py --own-file）。

用法::

    python3 scripts/export_modeled.py          # 重新生成
    python3 scripts/export_modeled.py --check  # 只校验是否与 sim/models 一致
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load_write_utils():
    path = os.path.join(ROOT, "scripts", "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_export_modeled", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
MODELS_DIR = os.path.join(ROOT, 'sim', 'models')
OUT_PATH = os.path.join(ROOT, 'docs', 'data', 'modeled-sids.json')


def collect_ids() -> list[str]:
    ids = sorted(
        f[:-5] for f in os.listdir(MODELS_DIR)
        if f.endswith('.json') and f[:-5].isdigit()
    )
    return ids


def main() -> int:
    ap = argparse.ArgumentParser(description='导出已建模精灵 id 列表')
    ap.add_argument('--check', action='store_true', help='只校验，不写文件')
    args = ap.parse_args()

    ids = collect_ids()
    payload = {'schema': 'aoqi-modeled-sids/1', 'ids': ids}

    if args.check:
        try:
            with open(OUT_PATH, 'r', encoding='utf-8') as fh:
                cur = json.load(fh)
        except FileNotFoundError:
            print(f'缺少 {OUT_PATH}')
            return 1
        if cur != payload:
            print('docs/data/modeled-sids.json 与 sim/models 不一致，请重跑 scripts/export_modeled.py')
            return 1
        print('modeled-sids.json 与 sim/models 一致 ✓')
        return 0

    WRITE_UTILS.atomic_write_json(OUT_PATH, payload, indent=1)
    print(f'已写出 {OUT_PATH}（{len(ids)} 个 id）')
    return 0


if __name__ == '__main__':
    sys.exit(main())