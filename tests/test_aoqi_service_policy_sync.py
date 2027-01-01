#!/usr/bin/env python3
"""aoqi-service-policy-sync.py 离线回归测试：策略漂移、重建、复核清单与 --policy 参数。"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod(filename, name):
    path = os.path.join(SCRIPTS, filename)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def write_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def test_current_policy_and_review_are_synced():
    mod = load_mod("aoqi-service-policy-sync.py", "aoqi_policy_sync_for_test")
    catalog = mod.SC.load_catalog()
    policy = mod.SC.load_policy()
    review = mod.load_review()
    report = mod.audit(catalog, policy, review, mod.DEFAULT_REVIEW)
    assert report["ok"] is True, report
    assert report["drift"] == {"addedServices": [], "removedServices": [], "changedServices": []}
    assert report["summary"] == {"services": 99, "methods": 1909, "read": 828, "writeGuarded": 944, "blocked": 137}
    assert report["reviewServiceCount"] == 17 and report["reviewMethodCount"] == 278
    assert report["metaErrors"] == [] and report["reviewErrors"] == []
    # Node.js 侧独立脚本也通过 --policy 读取同一清单
    td = tempfile.mkdtemp()
    cp = os.path.join(td, "policy.json")
    write_json(cp, policy)
    out = os.path.join(td, "list.json")
    with contextlib.redirect_stdout(io.StringIO()):
        rc = mod.SC.main(["--op", "list", "--filter", "YearPay", "--policy", cp, "--out", out])
    assert rc == 0
    assert json.load(open(out, encoding="utf-8"))["coverage"]["ok"] is True
    # 策略 summary 被篡改时必须失败
    bad = json.loads(json.dumps(policy))
    bad["summary"]["read"] += 1
    cov = mod.SC.validate_policy_coverage(catalog, bad)
    assert cov["ok"] is False and any("summary.read" in e for e in cov["errors"]), cov["errors"]
    print("  ok  当前策略与 17 个高风险服务/278 个写方法复核清单完全同步，--policy 参数可用")


def test_drift_apply_restores_policy_and_requires_confirmation():
    mod = load_mod("aoqi-service-policy-sync.py", "aoqi_policy_sync_apply_test")
    catalog = mod.SC.load_catalog()
    policy = mod.SC.load_policy()
    review = mod.load_review()
    td = tempfile.mkdtemp()
    policy_path = os.path.join(td, "policy.json")
    drifted = json.loads(json.dumps(policy))
    drifted["services"]["PlantService"]["read"].remove("getMyFarmInfo")
    drifted["summary"]["read"] -= 1
    write_json(policy_path, drifted)
    report = mod.audit(catalog, drifted, review, mod.DEFAULT_REVIEW)
    assert report["ok"] is False
    changed = {x["service"]: x for x in report["drift"]["changedServices"]}
    assert "getMyFarmInfo" in changed["PlantService"]["read"]["added"]
    assert any("summary" in e for e in report["metaErrors"])
    out = os.path.join(td, "sync.json")
    # 没有用户确认原话禁止重建写回
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            mod.main(["--policy", policy_path, "--out", out, "--apply"])
        raise AssertionError("--apply 缺少 --user-said 应拒绝")
    except SystemExit as exc:
        assert "--user-said" in str(exc)
    with contextlib.redirect_stdout(io.StringIO()):
        rc = mod.main(["--policy", policy_path, "--out", out, "--apply", "--user-said", "确认同步测试"])
    assert rc == 0
    after = json.load(open(policy_path, encoding="utf-8"))
    assert mod.audit(catalog, after, review, mod.DEFAULT_REVIEW)["ok"] is True
    assert json.load(open(out, encoding="utf-8"))["applied"] is True
    print("  ok  策略漂移检测、确认门槛与 --apply 原子重建恢复")


def test_review_mismatch_and_repo_out_rejected():
    mod = load_mod("aoqi-service-policy-sync.py", "aoqi_policy_sync_review_test")
    catalog = mod.SC.load_catalog()
    policy = mod.SC.load_policy()
    review = mod.load_review()
    bad = json.loads(json.dumps(review))
    bad["services"]["RentPetService"]["reviewedMethods"].popitem()
    report = mod.audit(catalog, policy, bad, mod.DEFAULT_REVIEW)
    assert report["ok"] is False and any("RentPetService" in e for e in report["reviewErrors"])
    missing = json.loads(json.dumps(review))
    missing["services"].pop("YearPay") if "YearPay" in missing["services"] else missing["services"].pop("ChatService")
    report2 = mod.audit(catalog, policy, missing, mod.DEFAULT_REVIEW)
    assert report2["ok"] is False and any("缺少服务" in e for e in report2["reviewErrors"])
    # 逐方法决策：writeGuarded 缺回读方法/错决策/回读方法不在只读集合都必须失败
    no_rb = json.loads(json.dumps(review))
    first_guarded = next(m for m, r in no_rb["services"]["RentPetService"]["reviewedMethods"].items()
                         if r["decision"] == "guarded")
    no_rb["services"]["RentPetService"]["reviewedMethods"][first_guarded]["readbackMethods"] = []
    r3 = mod.audit(catalog, policy, no_rb, mod.DEFAULT_REVIEW)
    assert r3["ok"] is False and any("未配置必填只读回读方法" in e for e in r3["reviewErrors"]), r3["reviewErrors"]
    bad_dec = json.loads(json.dumps(review))
    bad_dec["services"]["RentPetService"]["reviewedMethods"][first_guarded]["decision"] = "blocked"
    r4 = mod.audit(catalog, policy, bad_dec, mod.DEFAULT_REVIEW)
    assert r4["ok"] is False and any("与策略分类" in e for e in r4["reviewErrors"]), r4["reviewErrors"]
    bad_rb = json.loads(json.dumps(review))
    bad_rb["services"]["RentPetService"]["reviewedMethods"][first_guarded]["readbackMethods"] = ["notAReadMethod"]
    r5 = mod.audit(catalog, policy, bad_rb, mod.DEFAULT_REVIEW)
    assert r5["ok"] is False and any("回读方法不在同服务只读方法中" in e for e in r5["reviewErrors"]), r5["reviewErrors"]
    try:
        mod.main(["--out", os.path.join(ROOT, "sync-test.json")])
        raise AssertionError("仓库内输出应被拒绝")
    except SystemExit as exc:
        assert "仓库外" in str(exc)
    print("  ok  高风险复核清单缺失/方法不一致会失败，审计输出限制在仓库外")


if __name__ == "__main__":
    test_current_policy_and_review_are_synced()
    test_drift_apply_restores_policy_and_requires_confirmation()
    test_review_mismatch_and_repo_out_rejected()
    print("aoqi-service-policy-sync 测试通过")
