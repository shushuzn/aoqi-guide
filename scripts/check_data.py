#!/usr/bin/env python3
"""校验仓库内 JSON 数据文件可正常解析，避免损坏数据进入 Pages 或求解器。

用法::

    python3 scripts/check_data.py
"""
from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCAN_DIRS = ('docs/data', 'sim/models', 'sim/stages')


def iter_json_files():
    for rel in SCAN_DIRS:
        base = os.path.join(ROOT, rel)
        if not os.path.isdir(base):
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames.sort()
            for name in sorted(filenames):
                if name.endswith('.json'):
                    yield os.path.join(dirpath, name)


def main() -> int:
    checked = 0
    failed = 0
    for path in iter_json_files():
        checked += 1
        try:
            with open(path, 'r', encoding='utf-8') as fh:
                json.load(fh)
        except Exception as exc:
            failed += 1
            print(f'JSON 校验失败：{os.path.relpath(path, ROOT)}：{exc}')
    if failed:
        print(f'失败 {failed} 个文件（共检查 {checked} 个）')
        return 1
    print(f'JSON 数据校验通过（{checked} 个文件）')
    return 0


if __name__ == '__main__':
    sys.exit(main())