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

    # 畸形候选池必须明确失败，不能静默跳过条目或生成 "None"
    import confirm as confirm_mod  # noqa: E402

    cases = [
        (json.dumps({"own_pool": {}}), "需要 sid"),
        (json.dumps({"own_pool": "bad"}), "需要 sid"),
        (json.dumps({"own_pool": ["321299", ""]}), "sid 为空或非法"),
        (json.dumps({"own_pool": ["321299", "bad", None]}), "sid 非法"),
        (json.dumps({"own_pool": [{"name": "缺 sid"}]}), "缺少 sid/id"),
        ("{broken", "读取候选池失败"),
    ]
    for content, keyword in cases:
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
            tf.write(content)
            bad_path = tf.name
        for loader, label in ((solve_mod.load_own_file, "solve"), (confirm_mod.load_own_pool, "confirm")):
            try:
                loader(bad_path)
            except SystemExit as exc:
                check(f"{label}: 畸形候选池拒绝（{keyword}）", keyword in str(exc), str(exc))
            else:
                check(f"{label}: 畸形候选池拒绝（{keyword}）", False, content)
        os.unlink(bad_path)
    return finish()


if __name__ == "__main__":
    raise SystemExit(main())
