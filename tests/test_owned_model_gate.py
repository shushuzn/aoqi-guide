#!/usr/bin/env python3
"""拥有精灵全量建模门禁自测：`python3 tests/test_owned_model_gate.py`。"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile

from sim_test_common import SIM_DIR, check, finish

sys.path.insert(0, SIM_DIR)
import owned_model_gate as gate  # noqa: E402


def _pet(sid_name: str) -> dict:
    return {"raceId": 6471, "id": 154, "name": sid_name, "level": 120,
            "bag": "pack", "power": 30000, "attr": "神暗"}


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="owned-gate-")
    try:
        owned = {"pets": [_pet("[灵初]圣佑御魂·暗黑")]}
        owned_path = os.path.join(tmp, "owned.json")
        with open(owned_path, "w", encoding="utf-8") as f:
            json.dump(owned, f, ensure_ascii=False)
        models = os.path.join(tmp, "models")
        os.makedirs(models)
        # 空模型目录：缺模型 → complete=false，enforce 抛 exit 2
        res = gate.check_owned_models(owned_path, models_dir=models)
        check("gate: 缺模型判不完整", res["complete"] is False and res["missingCount"] == 1, res)
        report = gate.format_report(res)
        check("gate: 缺模型报告含名称/sid",
              "圣佑御魂" in report and "318792" in report, report)
        try:
            gate.enforce_for_simulation(owned_path, models_dir=models, quiet=True)
        except SystemExit as exc:
            check("gate: 不完整阻断模拟 exit 2", exc.code == 2, str(exc))
        else:
            check("gate: 不完整阻断模拟 exit 2", False)
        # 复制真实模型后 complete=true，enforce 放行
        shutil.copy(os.path.join(SIM_DIR, "models", "318792.json"), os.path.join(models, "318792.json"))
        res = gate.check_owned_models(owned_path, models_dir=models)
        check("gate: 全部拥有精灵已建模放行", res["complete"] is True, res)
        try:
            gate.enforce_for_simulation(owned_path, models_dir=models, quiet=True)
            check("gate: 完整拥有清单通过", True)
        except SystemExit as exc:
            check("gate: 完整拥有清单通过", False, str(exc))
        # 占位 model_assumptions → 不完整
        with open(os.path.join(models, "318792.json"), "r", encoding="utf-8") as f:
            model = json.load(f)
        model["model_assumptions"] = ["占位倍率"]
        with open(os.path.join(models, "318792.json"), "w", encoding="utf-8") as f:
            json.dump(model, f, ensure_ascii=False)
        res = gate.check_owned_models(owned_path, models_dir=models)
        check("gate: 占位假设模型算未完成", res["complete"] is False and res["placeholderCount"] == 1, res)
        # 无法解析名称 → unresolved
        owned["pets"].append({"raceId": 999999, "id": 999999, "name": "未知测试精灵", "bag": "pack"})
        with open(owned_path, "w", encoding="utf-8") as f:
            json.dump(owned, f, ensure_ascii=False)
        res = gate.check_owned_models(owned_path, models_dir=models)
        check("gate: 无法解析算未建模", res["complete"] is False and res["unresolvedCount"] == 1, res)
        # CLI 退出码 2
        rc = gate.main(["--owned-file", owned_path, "--models-dir", models])
        check("gate: CLI 不完整 exit 2", rc == 2, str(rc))
        return finish()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
