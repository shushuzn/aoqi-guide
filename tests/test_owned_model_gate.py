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

        # 图鉴补充与名称归一化：双形态括号属性按 attr 消歧、•/· 标点归一、
        # 同目录 spirits-h5-extra.json 补齐旧图鉴未收录精灵（sid=raceId）。
        idx_dir = os.path.join(tmp, "data")
        os.makedirs(idx_dir)
        index_path = os.path.join(idx_dir, "spirits-index.json")
        with open(index_path, "w", encoding="utf-8") as f:
            json.dump({"rows": [
                [1001, "不灭者·巴兰(神光)", "历代", "神光", "", "超级英雄", 0, "", ""],
                [1002, "不灭者·巴兰(神暗)", "历代", "神暗", "", "超级英雄", 0, "", ""],
                [1003, "启元碧海•蓝蓝露", "历代", "神水", "", "神攻", 0, "", ""],
            ]}, f, ensure_ascii=False)
        with open(os.path.join(idx_dir, "spirits-h5-extra.json"), "w", encoding="utf-8") as f:
            json.dump({"rows": [
                ["1004", "万圣学渣鬼", "历代", "暗", "", "魔法", 0, "", ""],
            ]}, f, ensure_ascii=False)
        resolve_owned = {"pets": [
            {"raceId": 3907, "id": 1, "name": "不灭者·巴兰", "bag": "vip", "attr": "神光"},
            {"raceId": 4163, "id": 2, "name": "启元碧海·蓝蓝露", "bag": "vip", "attr": "神水"},
            {"raceId": 2772, "id": 3, "name": "万圣学渣鬼", "bag": "vip", "attr": "暗"},
        ]}
        resolve_path = os.path.join(tmp, "resolve-owned.json")
        with open(resolve_path, "w", encoding="utf-8") as f:
            json.dump(resolve_owned, f, ensure_ascii=False)
        empty_models = os.path.join(tmp, "empty-models")
        os.makedirs(empty_models)
        res = gate.check_owned_models(resolve_path, models_dir=empty_models, index_path=index_path)
        missing_sids = sorted(x["sid"] for x in res["missingModels"])
        check("gate: 解析归一化与图鉴补充命中 sid",
              res["unresolvedCount"] == 0 and missing_sids == ["1001", "1003", "1004"], res)
        return finish()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
