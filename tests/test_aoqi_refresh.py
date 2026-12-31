#!/usr/bin/env python3
"""scripts/aoqi-refresh.py 按需刷新规划器回归测试。"""
from __future__ import annotations

import contextlib
import datetime as dt
import importlib.util
import io
import json
import math
import os
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod():
    path = os.path.join(SCRIPTS, "aoqi-refresh.py")
    spec = importlib.util.spec_from_file_location("aoqi_refresh", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def write(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)


def test_check_and_plan_only_refresh_stale_needed_scopes():
    mod = load_mod()
    now = dt.datetime(2026, 12, 27, 8, 0, tzinfo=dt.UTC)
    with tempfile.TemporaryDirectory() as td:
        write(os.path.join(td, "aoqi-owned.json"), {
            "pets": [{"id": 1, "raceId": 2, "name": "测试", "bag": "pack"}],
            "owned": ["123"], "unmatched": [],
            "nicknameCards": {"owned": [], "ownedCount": 0},
            "refresh": {
                "ownedAt": "2026-12-27T07:50:00Z",
                "cardsAt": "2026-12-27T07:50:00Z",
                "panelsAt": "2026-12-27T07:50:00Z",
                "panelSidAt": {"123": "2026-12-27T07:50:00Z"},
            },
        })
        write(os.path.join(td, "aoqi-own-pool.json"),
              {"schema": "aoqi-own-pool/1", "updatedAt": "2026-12-27T07:55:00Z", "own_pool": ["123"]})
        write(os.path.join(td, "aoqi-own-panels.json"),
              {"123": {"life": 1, "pa": 1, "pd": 1, "ma": 1, "md": 1, "speed": 1}})
        checks = mod.check_freshness(td, ["owned", "pool", "panels", "cards"], max_age_minutes=30, now=now)
        assert all(c["fresh"] for c in checks.values()), checks
        assert mod.plan_refresh(checks, ["owned", "pool", "panels", "cards"]) == []
        assert mod.plan_refresh(checks, ["owned", "cards"], force=True) == ["owned", "cards"]

        # 目标 sid 缺失 → 只该刷新 panels，不牵连其他新鲜域
        checks2 = mod.check_freshness(td, ["owned", "pool", "panels", "cards"], max_age_minutes=30, now=now,
                                      panel_sids=["456"])
        assert checks2["owned"]["fresh"] is True and checks2["cards"]["fresh"] is True
        assert checks2["panels"]["fresh"] is False and "456" in checks2["panels"]["reason"]
        assert mod.plan_refresh(checks2, ["owned", "panels", "cards", "pool"]) == ["panels"]

        # 拥有缓存比候选池新 → pool 判定过期，仅刷新 pool
        write(os.path.join(td, "aoqi-own-pool.json"),
              {"schema": "aoqi-own-pool/1", "updatedAt": "2026-12-27T07:40:00Z", "own_pool": ["123"]})
        checks3 = mod.check_freshness(td, ["pool"], max_age_minutes=30, now=now)
        assert checks3["pool"]["fresh"] is False and "拥有精灵缓存比候选池更新" in checks3["pool"]["reason"]
        assert mod.plan_refresh(checks3, ["pool"]) == ["pool"]

        # 超时过期
        old_now = dt.datetime(2026, 12, 27, 9, 0, tzinfo=dt.UTC)
        checks4 = mod.check_freshness(td, ["owned", "cards"], max_age_minutes=30, now=old_now)
        assert checks4["owned"]["fresh"] is False and checks4["cards"]["fresh"] is False
    print("  ok  check_freshness/plan_refresh 只挑出需要刷新的域（含目标 sid 与依赖过期）")


def test_build_commands_minimal_and_targeted():
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        cmd = mod.build_commands(td, ["pool"], cdp="http://127.0.0.1:9333", python="python3")[0]
        assert cmd[1].endswith("aoqi-scan.py") and "--need" in cmd and cmd[cmd.index("--need") + 1] == "pool"
        assert "--out-dir" in cmd and cmd[cmd.index("--out-dir") + 1] == os.path.abspath(td)

        cmd_panels = mod.build_commands(td, ["panels", "cards"], cdp="http://127.0.0.1:9333",
                                        panel_sids=["321581"], python="python3")[0]
        assert cmd_panels[cmd_panels.index("--need") + 1] == "panels,cards"
        assert cmd_panels[cmd_panels.index("--panel-sids") + 1] == "321581"
        assert "--refresh-panels" not in cmd_panels

        cmd_all_panels = mod.build_commands(td, ["panels"], refresh_panels=True, python="python3")[0]
        assert "--refresh-panels" in cmd_all_panels

        cmd_cult = mod.build_commands(td, ["cultivation"], cdp="http://127.0.0.1:9333", python="python3")[0]
        assert cmd_cult[1].endswith("aoqi-cultivation-scan.py")
        assert cmd_cult[cmd_cult.index("--out") + 1] == os.path.join(os.path.abspath(td),
                                                                      "aoqi-cultivation-state.json")
    print("  ok  build_commands 只生成所选域的最小刷新命令（支持 panel-sids 定点）")


def test_other_scopes_freshness_and_scope_parsing():
    mod = load_mod()
    now = dt.datetime(2026, 12, 27, 8, 0, tzinfo=dt.UTC)
    assert mod.parse_scopes("all") == list(mod.ALL_SCOPES)
    assert mod.parse_scopes("cultivation,source") == ["cultivation", "source"]
    assert mod.parse_panel_sids("321581, 322228") == ["321581", "322228"]
    with tempfile.TemporaryDirectory() as td:
        write(os.path.join(td, "aoqi-cultivation-state.json"), {"collectedAt": "2026-12-27T07:55:00Z"})
        checks = mod.check_freshness(td, ["cultivation", "source", "stargod"], max_age_minutes=30, now=now)
        assert checks["cultivation"]["fresh"] is True
        assert checks["source"]["fresh"] is False and checks["stargod"]["fresh"] is False
        assert mod.plan_refresh(checks, ["cultivation", "source", "stargod"]) == ["source", "stargod"]
    print("  ok  其他状态缓存按 collectedAt 检查新鲜度，缺失域才刷新")


def test_profile_panels_sync_and_mismatch_detection():
    mod = load_mod()
    now = dt.datetime(2026, 12, 27, 8, 0, tzinfo=dt.UTC)
    with tempfile.TemporaryDirectory() as td:
        own_panels = {
            "123": {"life": 100, "pa": 10, "pd": 10, "ma": 10, "md": 10, "speed": 10},
            "456": {"life": 200, "pa": 20, "pd": 20, "ma": 20, "md": 20, "speed": 20},
        }
        write(os.path.join(td, "aoqi-own-panels.json"), own_panels)
        write(os.path.join(td, "aoqi-owned.json"), {
            "pets": [{"id": 1}],
            "refresh": {"ownedAt": "2026-12-27T07:50:00Z",
                        "panelsAt": "2026-12-27T07:50:00Z"},
        })
        pdir = os.path.join(td, "aoqi-sim-profile")
        os.makedirs(pdir)
        write(os.path.join(pdir, "panels.json"), {"123": own_panels["123"]})
        write(os.path.join(pdir, "meta.json"), {"counts": {"panels": 1}})

        checks = mod.check_freshness(td, ["panels"], max_age_minutes=30, now=now)
        assert checks["panels"]["fresh"] is False
        assert "未同步" in checks["panels"]["reason"]
        assert checks["panels"]["profileMissing"] == ["456"]
        assert mod.plan_refresh(checks, ["panels"]) == ["panels"]

        own_panels["123"]["pa"] = 11
        write(os.path.join(td, "aoqi-own-panels.json"), own_panels)
        checks2 = mod.check_freshness(td, ["panels"], max_age_minutes=30, now=now)
        assert checks2["panels"]["fresh"] is False
        assert checks2["panels"]["profileMismatched"] == ["123"]
        assert "内容不一致" in checks2["panels"]["reason"]

        synced = mod.sync_sim_profile_panels(td)
        assert synced["synced"] is True and synced["count"] == 2
        profile_panels = json.load(open(os.path.join(pdir, "panels.json"), encoding="utf-8"))
        assert profile_panels == own_panels
        meta = json.load(open(os.path.join(pdir, "meta.json"), encoding="utf-8"))
        assert meta["counts"]["panels"] == 2 and meta.get("panelsSyncedAt")
        checks3 = mod.check_freshness(td, ["panels"], max_age_minutes=30, now=now)
        assert checks3["panels"]["fresh"] is True, checks3
    print("  ok  panels 刷新后同步养成档案 panels.json/meta，内容不一致会判过期")


def test_profile_sync_refuses_corrupt_or_non_object_meta():
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        own_panels = {"123": {"life": 100, "pa": 10, "pd": 10, "ma": 10, "md": 10, "speed": 10}}
        write(os.path.join(td, "aoqi-own-panels.json"), own_panels)
        pdir = os.path.join(td, "aoqi-sim-profile")
        os.makedirs(pdir)
        panel_path = os.path.join(pdir, "panels.json")
        meta_path = os.path.join(pdir, "meta.json")
        with open(panel_path, "w", encoding="utf-8") as f:
            json.dump({"old": {"life": 1}}, f)
        with open(meta_path, "w", encoding="utf-8") as f:
            f.write("{broken")
        try:
            mod.sync_sim_profile_panels(td)
        except SystemExit as exc:
            assert "读取失败" in str(exc), exc
        else:
            raise AssertionError("损坏 meta.json 应拒绝同步")
        assert json.load(open(panel_path, encoding="utf-8")) == {"old": {"life": 1}}
        assert open(meta_path, encoding="utf-8").read() == "{broken"
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump([], f)
        res = mod.sync_sim_profile_panels(td)
        assert res["synced"] is False and "格式非法" in res["reason"], res
        assert json.load(open(panel_path, encoding="utf-8")) == {"old": {"life": 1}}
        with open(os.path.join(td, "aoqi-own-panels.json"), "w", encoding="utf-8") as f:
            f.write("{broken")
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump({"counts": {"panels": 1}}, f)
        try:
            mod.sync_sim_profile_panels(td)
        except SystemExit as exc:
            assert "读取失败" in str(exc), exc
        else:
            raise AssertionError("损坏账号面板缓存应报错")
        assert json.load(open(panel_path, encoding="utf-8")) == {"old": {"life": 1}}
    print("  ok  养成档案同步拒绝覆盖损坏的 panels/meta 缓存")


def test_profile_sync_rolls_back_panels_when_meta_write_fails():
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        own_panels = {"123": {"life": 100, "pa": 10, "pd": 10, "ma": 10, "md": 10, "speed": 10}}
        write(os.path.join(td, "aoqi-own-panels.json"), own_panels)
        pdir = os.path.join(td, "aoqi-sim-profile")
        os.makedirs(pdir)
        panel_path = os.path.join(pdir, "panels.json")
        meta_path = os.path.join(pdir, "meta.json")
        old_panels = {"123": {"life": 1}}
        write(panel_path, old_panels)
        write(meta_path, {"counts": {"panels": 1}})
        orig = mod._atomic_write_json
        calls = []

        def failing(path, data, indent=2):
            calls.append(path)
            if len(calls) == 2:
                raise OSError("simulated meta write failure")
            return orig(path, data, indent)

        mod._atomic_write_json = failing
        try:
            mod.sync_sim_profile_panels(td)
        except OSError as exc:
            assert "simulated" in str(exc)
        else:
            raise AssertionError("meta 写入失败应向上抛出")
        finally:
            mod._atomic_write_json = orig
        assert json.load(open(panel_path, encoding="utf-8")) == old_panels
        meta = json.load(open(meta_path, encoding="utf-8"))
        assert meta == {"counts": {"panels": 1}}, meta
        assert not os.path.exists(meta_path + ".tmp")

        # 原本没有 panels.json 时，失败回滚应删除新写入的文件
        os.remove(panel_path)
        calls[:] = []
        mod._atomic_write_json = failing
        try:
            mod.sync_sim_profile_panels(td)
        except OSError:
            pass
        else:
            raise AssertionError("meta 写入失败应向上抛出")
        finally:
            mod._atomic_write_json = orig
        assert not os.path.exists(panel_path)
    print("  ok  panels/meta 双写失败时回滚 panels.json，不留下不一致中间态")


def test_freshness_rejects_bad_limit_future_and_zero():
    mod = load_mod()
    now = dt.datetime(2026, 12, 27, 8, 0, tzinfo=dt.UTC)
    with tempfile.TemporaryDirectory() as td:
        owned_path = os.path.join(td, "aoqi-owned.json")
        base = {
            "pets": [{"id": 1, "raceId": 2, "name": "测试", "bag": "pack"}],
            "refresh": {"ownedAt": "2026-12-27T07:50:00Z"},
        }
        write(owned_path, base)
        for bad in (math.nan, math.inf, -1, True):
            try:
                mod.check_freshness(td, ["owned"], max_age_minutes=bad, now=now)
            except ValueError:
                pass
            else:
                raise AssertionError(f"应拒绝 max_age_minutes={bad!r}")
        # 上限为 0 表示必须刷新，即使时间戳正好等于当前时间也不得复用
        write(owned_path, {"pets": base["pets"], "refresh": {"ownedAt": "2026-12-27T08:00:00Z"}})
        zero = mod.check_freshness(td, ["owned"], max_age_minutes=0, now=now)
        assert zero["owned"]["fresh"] is False and "必须刷新" in zero["owned"]["reason"], zero
        # 超过 5 分钟的未来时间戳不能当作 0 分钟新鲜缓存
        write(owned_path, {"pets": base["pets"], "refresh": {"ownedAt": "2026-12-27T08:10:00Z"}})
        future = mod.check_freshness(td, ["owned"], max_age_minutes=30, now=now)
        assert future["owned"]["fresh"] is False and "晚于当前时间" in future["owned"]["reason"], future
        # 5 分钟内时钟偏差仍按 0 分钟处理
        write(owned_path, {"pets": base["pets"], "refresh": {"ownedAt": "2026-12-27T08:04:00Z"}})
        skew = mod.check_freshness(td, ["owned"], max_age_minutes=30, now=now)
        assert skew["owned"]["fresh"] is True and skew["owned"]["ageMinutes"] == 0.0, skew
        # CLI 非法上限返回 2 且不执行刷新
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc = mod.main(["--need", "owned", "--cache-dir", td, "--max-age-minutes", "nan", "--check"])
        assert rc == 2 and "必须为有限数值" in err.getvalue(), (rc, err.getvalue())
        with contextlib.redirect_stderr(io.StringIO()):
            rc2 = mod.main(["--need", "owned", "--cache-dir", td, "--max-age-minutes", "-5", "--check"])
        assert rc2 == 2
        # 朴素时间 now 也按 UTC 处理，不抛 TypeError
        naive = mod.check_freshness(td, ["owned"], max_age_minutes=30,
                                    now=dt.datetime(2026, 12, 27, 8, 0))
        assert naive["owned"]["fresh"] is True
    print("  ok  缓存新鲜度拒绝非法上限/未来时间戳，0 分钟强制刷新")


def test_cache_dir_must_be_outside_repo():
    mod = load_mod()
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        rc = mod.main(["--need", "owned", "--cache-dir", ROOT, "--check"])
    assert rc == 2, rc
    assert "--cache-dir" in err.getvalue() and "仓库外" in err.getvalue(), err.getvalue()
    try:
        mod.sync_sim_profile_panels(ROOT)
    except ValueError as exc:
        assert "缓存目录" in str(exc) and "仓库外" in str(exc), exc
    else:
        raise AssertionError("sync_sim_profile_panels 必须拒绝仓库内目录")
    print("  ok  --cache-dir 与养成档案同步拒绝写入仓库内")


def main():
    test_check_and_plan_only_refresh_stale_needed_scopes()
    test_build_commands_minimal_and_targeted()
    test_other_scopes_freshness_and_scope_parsing()
    test_profile_panels_sync_and_mismatch_detection()
    test_profile_sync_refuses_corrupt_or_non_object_meta()
    test_profile_sync_rolls_back_panels_when_meta_write_fails()
    test_freshness_rejects_bad_limit_future_and_zero()
    test_cache_dir_must_be_outside_repo()
    print("aoqi-refresh 测试通过 ✓")


if __name__ == "__main__":
    main()
