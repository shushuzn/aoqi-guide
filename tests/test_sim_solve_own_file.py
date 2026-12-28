#!/usr/bin/env python3
"""sim 求解器外部输入 CLI 自测：`python3 tests/test_sim_solve_own_file.py`。"""
from __future__ import annotations

import json
import os
import sys
import tempfile

from sim_test_common import SIM_DIR, check, finish

sys.path.insert(0, SIM_DIR)
import solve as solve_mod  # noqa: E402
from engine import load_stage  # noqa: E402


def main() -> int:
    stage = load_stage("wen1")
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
        json.dump({"own_pool": stage["own_pool"]}, tf)
        tmp = tf.name
    rc = solve_mod.main(["--own-file", tmp, "--restarts", "0", "--quiet"])
    os.unlink(tmp)
    check("solve: --own-file 跑通", rc == 0)
    return finish()


if __name__ == "__main__":
    raise SystemExit(main())
