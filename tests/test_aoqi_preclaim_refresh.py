#!/usr/bin/env python3
"""aoqi-preclaim-refresh.py 与领取入口刷新门禁的离线回归测试。"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod(filename, name):
    path = os.path.join(SCRIPTS, filename)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def snapshot():
    return {
        "ok": True,
        "errors": [],
        "pets": [
            {"id": 1, "raceId": 7115, "name": "[灵初]业火虚无·伏妖", "level": 100, "bag": "pack"},
            {"id": 2, "raceId": 7688, "name": "[灵初]万圣奇境·卡拉", "level": 1, "bag": "warehouse"},
        ],
    }


def test_refresh_writes_cache_and_reports_changes():
    mod = load_mod("aoqi-preclaim-refresh.py", "aoqi_preclaim_refresh_test")
    td = tempfile.mkdtemp()
    path = os.path.join(td, "aoqi-owned.json")
    panel = {"life": 100, "pa": 1, "pd": 2, "ma": 3, "md": 4, "speed": 5}
    with open(path, "w", encoding="utf-8") as f:
        json.dump({
            "schema": "aoqi-owned/1", "scannedAt": "2026-12-26T02:20:51Z",
            "pets": [{"raceId": 1, "name": "[旧]过期精灵"},
                     {"raceId": 7115, "id": 1, "name": "[灵初]业火虚无·伏妖", "bag": "pack",
                      "power": 123, "panel": panel}],
            "nicknameCards": {"owned": ["旧卡"], "ownedCount": 1},
            "refresh": {"ownedAt": "2026-12-26T02:20:51Z", "panelsAt": "2026-12-26T02:20:51Z",
                        "cardsAt": "2026-12-26T02:20:51Z"},
        }, f, ensure_ascii=False)
    info = mod.refresh_owned_from_snapshot(snapshot(), out_path=path, source="unit-test", now="2026-12-27T07:30:00Z")
    assert info["ok"] is True and info["source"] == "unit-test"
    assert info["scannedAt"] == "2026-12-27T07:30:00Z"
    assert info["previousScannedAt"] == "2026-12-26T02:20:51Z"
    assert info["petCount"] == 2 and info["ownedCount"] == 2 and info["unmatchedCount"] == 0
    assert info["added"] == ["[灵初]万圣奇境·卡拉"]
    assert info["removed"] == ["[旧]过期精灵"]
    data = json.load(open(path, encoding="utf-8"))
    assert data["scannedAt"] == "2026-12-27T07:30:00Z" and data["refreshSource"] == "unit-test"
    assert len(data["pets"]) == 2 and sorted(data["owned"]) == ["320510", "322228"]
    assert data["nicknameCards"]["owned"] == ["旧卡"]  # 刷新不丢失昵称卡旧缓存
    assert os.path.exists(os.path.join(td, "aoqi-own-pool.json"))  # 同步刷新已建模候选池
    assert info["poolUpdated"] is True and info["refreshedScopes"] == ["owned"]
    p0 = next(p for p in data["pets"] if p["raceId"] == 7115)
    assert p0["panel"] == panel and p0["power"] == 123  # 只刷新身份字段，保留旧面板/战力
    assert next(p for p in data["pets"] if p["raceId"] == 7688)["bag"] == "vip"  # 仓库 bag 与 scan 统一
    assert data["refresh"]["ownedAt"] == "2026-12-27T07:30:00Z"
    assert data["refresh"]["panelsAt"] == "2026-12-26T02:20:51Z"
    assert data["refresh"]["cardsAt"] == "2026-12-26T02:20:51Z"
    info2 = mod.refresh_owned_from_snapshot(snapshot(), out_path=path, source="unit-test", now="2026-12-27T07:31:00Z")
    assert info2["poolUpdated"] is False  # 候选池没变就不重写 updatedAt


def test_refresh_failure_does_not_overwrite_cache():
    mod = load_mod("aoqi-preclaim-refresh.py", "aoqi_preclaim_refresh_fail_test")
    td = tempfile.mkdtemp()
    path = os.path.join(td, "aoqi-owned.json")
    old = {"schema": "aoqi-owned/1", "scannedAt": "old", "pets": [{"raceId": 1, "name": "旧精灵"}]}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(old, f, ensure_ascii=False)
    for bad in (
        {"ok": True, "errors": [], "pets": []},
        {"ok": False, "errors": ["warehouse: timeout"], "pets": snapshot()["pets"]},
        "not-a-dict",
    ):
        try:
            mod.refresh_owned_from_snapshot(bad, out_path=path, source="unit-test")
        except mod.RefreshError:
            pass
        else:
            raise AssertionError(f"应拒绝刷新：{bad}")
    assert json.load(open(path, encoding="utf-8")) == old


def test_read_and_refresh_uses_live_client_and_require_gate():
    mod = load_mod("aoqi-preclaim-refresh.py", "aoqi_preclaim_refresh_client_test")
    td = tempfile.mkdtemp()
    path = os.path.join(td, "aoqi-owned.json")
    seen = {}

    class FakeClient:
        def eval(self, js):
            seen["js"] = js
            return snapshot()

    info = mod.read_and_refresh_owned(FakeClient(), out_path=path, source="test-client", wait_ms=2000)
    assert "PetDataService" in seen["js"] and "PetWarehouseService" in seen["js"]
    assert info["ok"] is True and info["source"] == "test-client"
    assert mod.require_refresh_ok(info, "领取精灵") == info
    for bad in (None, {"ok": False, "error": "timeout"}, {"ok": True, "petCount": 0}):
        try:
            mod.require_refresh_ok(bad, "领取精灵")
        except mod.RefreshError:
            pass
        else:
            raise AssertionError(f"门禁应拒绝：{bad}")


def test_owned_read_js_retries_until_pet_package_ready():
    mod = load_mod("aoqi-preclaim-refresh.py", "aoqi_preclaim_refresh_ready_test")
    js = mod.build_owned_read_js(wait_ms=1500)
    node_script = r"""
const fs = require('fs');
const vm = require('vm');
(async () => {
  const code = fs.readFileSync(0, 'utf8');
  const started = Date.now();
  let ready = false;
  const sandbox = { console, setTimeout, clearTimeout, window: {} };
  sandbox.window.AQLib = {
    PetDataType: { PK_PET: 0 },
    ServiceContainer: {
      getService(name) {
        if (name === 'PetDataService') return {
          getMyPets() {
            if (!ready) throw new Error("Cannot read properties of undefined (reading 'myPetArr')");
            return [{ id: 11, raceId: 7495, name: '[灵初]辰光星钥·启', level: 100 }];
          },
        };
        if (name === 'PetWarehouseService') return {
          viewAllPetInWarehouse(cb) {
            setTimeout(() => cb([{ id: 12, raceId: 123, name: '仓库精灵', level: 1 }]), 5);
          },
        };
        return null;
      },
    },
  };
  setTimeout(() => { ready = true; }, 250);
  const out = await vm.runInNewContext(code, sandbox);
  out.elapsedMs = Date.now() - started;
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(e && e.stack || e); process.exit(1); });
"""
    proc = subprocess.run(
        ["node", "-e", node_script], input=js, text=True,
        capture_output=True, timeout=10, check=True,
    )
    out = json.loads(proc.stdout)
    assert out["ok"] is True and out["errors"] == [], out
    assert out["elapsedMs"] >= 200, out
    assert sorted((p["raceId"], p["bag"]) for p in out["pets"]) == [(123, "vip"), (7495, "pack")], out
    print("  ok  拥有快照等待 PetDataService.petPackageDate 就绪后重试读取背包")


def test_pool_refresh_failure_reports_warning_without_failing_cache():
    mod = load_mod("aoqi-preclaim-refresh.py", "aoqi_preclaim_refresh_pool_fail_test")
    td = tempfile.mkdtemp()
    path = os.path.join(td, "aoqi-owned.json")
    from aoqi import preclaim as preclaim_pkg
    orig_write = preclaim_pkg.atomic_write_text

    def fail_pool(target, content, mode=None):
        if str(target).endswith("aoqi-own-pool.json"):
            raise OSError("pool disk full")
        return orig_write(target, content, mode=mode)

    preclaim_pkg.atomic_write_text = fail_pool
    try:
        info = mod.refresh_owned_from_snapshot(snapshot(), out_path=path, source="pool-fail")
    finally:
        preclaim_pkg.atomic_write_text = orig_write
    assert info["ok"] is True
    assert info["poolError"] == "pool disk full"
    assert info["warnings"] == ["候选池刷新失败：pool disk full"]
    assert os.path.exists(path) and not os.path.exists(os.path.join(td, "aoqi-own-pool.json"))
    data = json.load(open(path, encoding="utf-8"))
    assert data["scannedAt"] == info["scannedAt"]
    assert mod.WRITE_UTILS.refresh_warning_messages(info) == ["候选池刷新失败：pool disk full"]
    result = {"ownedRefreshAfter": info}
    fields = mod.WRITE_UTILS.attach_refresh_status(result, wrote=True)
    assert fields["cacheStale"] is False
    assert result["warnings"] == ["候选池刷新失败：pool disk full"]
    inside = os.path.join(ROOT, "owned-inside-test.json")
    try:
        mod.refresh_owned_from_snapshot(snapshot(), out_path=inside, source="inside-test")
    except mod.RefreshError as e:
        assert "仓库外" in str(e), str(e)
    else:
        raise AssertionError("拥有缓存写入仓库内路径必须被拒绝")
    assert not os.path.exists(inside)
    print("  ok  候选池刷新失败保留拥有缓存并返回 poolError/warnings，仓库内输出路径被拒绝")


def test_atomic_write_preserves_old_cache_on_replace_failure():
    mod = load_mod("aoqi-preclaim-refresh.py", "aoqi_preclaim_refresh_atomic_test")
    td = tempfile.mkdtemp()
    path = os.path.join(td, "aoqi-owned.json")
    old_text = json.dumps({
        "schema": "aoqi-owned/1", "scannedAt": "old",
        "pets": [{"raceId": 1, "name": "旧精灵"}],
    }, ensure_ascii=False)
    mod.atomic_write_text(path, old_text)
    orig_replace = mod.os.replace

    def boom(src, dst):
        raise OSError("disk full")

    mod.os.replace = boom
    try:
        try:
            mod.refresh_owned_from_snapshot(snapshot(), out_path=path, source="atomic-fail")
        except mod.RefreshError as e:
            assert "disk full" in str(e)
        else:
            raise AssertionError("原子替换失败应抛 RefreshError")
    finally:
        mod.os.replace = orig_replace
    assert open(path, encoding="utf-8").read() == old_text
    leftovers = [f for f in os.listdir(td) if f.startswith(".aoqi-owned.json.")]
    assert leftovers == [], leftovers
    assert not os.path.exists(os.path.join(td, "aoqi-own-pool.json"))
    wrapper_src = open(os.path.join(SCRIPTS, "aoqi-preclaim-refresh.py"), encoding="utf-8").read()
    assert "from aoqi.preclaim import *" in wrapper_src and "def refresh_owned_from_snapshot(" not in wrapper_src
    src = open(os.path.join(ROOT, "aoqi", "preclaim.py"), encoding="utf-8").read()
    assert 'with open(path, "w"' not in src and 'with open(pool_path, "w"' not in src
    assert "from . import write_utils as WRITE_UTILS" in src and "WRITE_UTILS.atomic_write_text" in src
    utils_src = open(os.path.join(ROOT, "aoqi", "write_utils.py"), encoding="utf-8").read()
    assert "from .state import" in utils_src
    state_src = open(os.path.join(ROOT, "aoqi", "state.py"), encoding="utf-8").read()
    assert "os.replace(tmp_path, target)" in state_src and "os.fsync(fh.fileno())" in state_src
    print("  ok  原子写入失败时清理临时文件并保留旧拥有缓存/候选池")


def test_claim_apply_and_activity_call_refresh_before_write():
    apply_src = open(os.path.join(SCRIPTS, "aoqi-claim-apply.py"), encoding="utf-8").read()
    act_src = open(os.path.join(SCRIPTS, "aoqi-activity.py"), encoding="utf-8").read()
    act_src += open(os.path.join(os.path.dirname(SCRIPTS), "aoqi", "activity_cli.py"), encoding="utf-8").read()
    assert "refresh_owned_from_snapshot" in apply_src
    assert "领取前拥有精灵刷新失败，未发送任何写请求" in apply_src
    assert "read_and_refresh_owned" in act_src
    assert "needs_owned_refresh_before_apply" in act_src
    assert "aoqi-activity postwrite" in act_src and "ownedRefreshAfter" in act_src
    evo_src = open(os.path.join(ROOT, "aoqi", "pet_evo.py"), encoding="utf-8").read()
    assert "aoqi-pet-evo postwrite" in evo_src and "ownedRefreshAfter" in evo_src
    evo_wrapper = open(os.path.join(SCRIPTS, "aoqi-pet-evo.py"), encoding="utf-8").read()
    assert "from aoqi.pet_evo import *" in evo_wrapper and "def plan_evolve(" not in evo_wrapper
    mod = load_mod("aoqi-activity.py", "aoqi_activity_refresh_gate_test")
    assert mod.needs_owned_refresh_before_apply(["reback-login"], {"choice": "x"}, None) is True
    assert mod.needs_owned_refresh_before_apply(["qjfk"], None, {"choice": "x", "rewardType": "Strengthen"}) is True
    assert mod.needs_owned_refresh_before_apply(["qjfk"], None, {"choice": "x", "rewardType": "PetPool"}) is True
    assert mod.needs_owned_refresh_before_apply(["qjfk"], None, {"choice": "x", "rewardType": "Material"}) is False
    assert mod.needs_owned_refresh_before_apply(["reback-task"], None, None) is True
    assert mod.needs_owned_refresh_before_apply(["fiveday"], None, None) is False
    apply_mod = load_mod("aoqi-claim-apply.py", "aoqi_claim_apply_refresh_gate_test")
    assert apply_mod.load_refresh_module().DEFAULT_OWNED_FILE.endswith("aoqi-owned.json")




def test_corrupt_old_cache_refuses_overwrite():
    mod = load_mod("aoqi-preclaim-refresh.py", "aoqi_preclaim_refresh_corrupt_old_test")
    td = tempfile.mkdtemp()
    path = os.path.join(td, "aoqi-owned.json")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("{bad")
    try:
        mod.refresh_owned_from_snapshot(snapshot(), out_path=path, source="corrupt-old")
    except mod.RefreshError as e:
        assert "旧拥有精灵缓存损坏" in str(e) and path in str(e)
    else:
        raise AssertionError("旧缓存损坏时应拒绝覆盖")
    assert open(path, encoding="utf-8").read() == "{bad"
    print("  ok  旧拥有缓存损坏时拒绝覆盖并保留原文件")


def test_corrupt_old_pool_reports_error_without_overwrite():
    mod = load_mod("aoqi-preclaim-refresh.py", "aoqi_preclaim_refresh_corrupt_pool_test")
    td = tempfile.mkdtemp()
    path = os.path.join(td, "aoqi-owned.json")
    pool_path = os.path.join(td, "aoqi-own-pool.json")
    with open(pool_path, "w", encoding="utf-8") as fh:
        fh.write("{bad")
    info = mod.refresh_owned_from_snapshot(snapshot(), out_path=path, source="corrupt-pool")
    assert info["ok"] is True and "读取失败" in info["poolError"], info
    assert open(pool_path, encoding="utf-8").read() == "{bad"
    with open(pool_path, "w", encoding="utf-8") as fh:
        json.dump({"own_pool": "bad"}, fh)
    info2 = mod.refresh_owned_from_snapshot(snapshot(), out_path=path, source="bad-pool-shape")
    assert info2["ok"] is True and "缺少 own_pool 列表" in info2["poolError"], info2
    assert json.load(open(pool_path, encoding="utf-8")) == {"own_pool": "bad"}
    print("  ok  旧候选池损坏拒绝覆盖并保留原文件")


def test_owned_read_js_reports_malformed_pet_entries():
    mod = load_mod("aoqi-preclaim-refresh.py", "aoqi_preclaim_refresh_js_malformed_test")
    js = mod.build_owned_read_js(wait_ms=1000)
    node_script = r"""
const vm = require('vm');
(async () => {
  const code = require('fs').readFileSync(0, 'utf8');
  const sandbox = { console, setTimeout, clearTimeout, window: {} };
  sandbox.window.AQLib = {
    PetDataType: { PK_PET: 0 },
    ServiceContainer: {
      getService(name) {
        if (name === 'PetDataService') return {
          getMyPets() { return [{ id: 11, raceId: 0, name: '坏精灵', level: 100 }]; },
        };
        if (name === 'PetWarehouseService') return {
          viewAllPetInWarehouse(cb) { cb([]); },
        };
        return null;
      },
    },
  };
  console.log(JSON.stringify(await vm.runInNewContext(code, sandbox)));
})();
"""
    proc = subprocess.run(
        ["node", "-e", node_script], input=js, text=True,
        capture_output=True, timeout=10, check=True,
    )
    out = json.loads(proc.stdout)
    assert out["ok"] is False
    assert any("pack[0] 精灵记录非法" in e for e in out["errors"]), out
    print("  ok  拥有读取 JS 遇到畸形精灵记录返回 ok=false 并带下标错误")


def test_malformed_snapshot_pets_refuse_refresh_without_overwrite():
    mod = load_mod("aoqi-preclaim-refresh.py", "aoqi_preclaim_refresh_malformed_test")
    td = tempfile.mkdtemp()
    path = os.path.join(td, "aoqi-owned.json")
    old = {"schema": "aoqi-owned/1", "scannedAt": "old", "pets": []}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(old, f, ensure_ascii=False)
    bad_snapshots = [
        {"ok": True, "errors": [], "pets": ["bad"]},
        {"ok": True, "errors": [], "pets": [{"id": 1, "name": "缺 raceId"}]},
        {"ok": True, "errors": [], "pets": [{"id": 1, "raceId": 7115, "level": "bad"}]},
        {"ok": True, "errors": [], "pets": [{"id": 1, "raceId": 7115, "power": "999"}]},
        {"ok": True, "errors": [], "pets": "not-a-list"},
    ]
    for bad in bad_snapshots:
        try:
            mod.refresh_owned_from_snapshot(bad, out_path=path, source="malformed")
        except mod.RefreshError as exc:
            assert "拥有精灵快照记录非法" in str(exc), exc
        else:
            raise AssertionError(f"应拒绝畸形快照：{bad}")
    assert json.load(open(path, encoding="utf-8")) == old
    print("  ok  畸形实时快照拒绝写入拥有缓存并保留旧文件")


def test_owned_read_js_hydrates_missing_pet_data():
    mod = load_mod("aoqi-preclaim-refresh.py", "aoqi_preclaim_refresh_hydrate_test")
    js = mod.build_owned_read_js(wait_ms=1000)
    assert "petdata.json.aqz" in js and "ensurePetDataHydrated" in js
    node_script = r"""
const vm = require('vm');
(async () => {
  const code = require('fs').readFileSync(0, 'utf8');
  function JSZip() {}
  JSZip.loadAsync = async () => ({ file: () => ({ async: async () => JSON.stringify([{ raceId: 7495 }]) }) });
  const pd = {
    _petData: {},
    getMyPets() {
      if (!this._petData || Object.keys(this._petData).length === 0) {
        throw new Error("Cannot read properties of undefined (reading 'myPetArr')");
      }
      return [{ id: 11, raceId: 7495, name: '[灵初]辰光星钥·启', level: 100 }];
    },
  };
  const sandbox = {
    console, setTimeout, clearTimeout, JSZip,
    fetch: async () => ({ ok: true, arrayBuffer: async () => new ArrayBuffer(0) }),
    window: {},
  };
  sandbox.window.AQLib = {
    PetDataType: { PK_PET: 0 },
    PetDataItem: { create: (row) => ({ raceId: Number(row.raceId) }) },
    ServiceContainer: {
      getService(name) {
        if (name === 'PetDataService') return pd;
        if (name === 'PetWarehouseService') return { viewAllPetInWarehouse(cb) { cb([]); } };
        return null;
      },
    },
  };
  const out = await vm.runInNewContext(code, sandbox);
  out.loaded = Object.keys(pd._petData).length;
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(e && e.stack || e); process.exit(1); });
"""
    proc = subprocess.run(
        ["node", "-e", node_script], input=js, text=True,
        capture_output=True, timeout=10, check=True,
    )
    out = json.loads(proc.stdout)
    assert out["ok"] is True and out["errors"] == [], out
    assert out["loaded"] == 1 and out["pets"][0]["raceId"] == 7495, out
    print("  ok  拥有读取 JS 先加载 petdata.json.aqz 再读背包，修复 myPetArr 未初始化")


def test_owned_read_js_preserves_summoner_contract_fields():
    mod = load_mod("aoqi-preclaim-refresh.py", "aoqi_preclaim_refresh_contract_test")
    js = mod.build_owned_read_js(wait_ms=1000)
    node_script = r"""
const vm = require('vm');
(async () => {
  const code = require('fs').readFileSync(0, 'utf8');
  const sandbox = { console, setTimeout, clearTimeout, window: {} };
  sandbox.window.AQLib = {
    PetDataType: { PK_PET: 0 },
    ServiceContainer: {
      getService(name) {
        if (name === 'PetDataService') return {
          getMyPets() { return [
            { id: 205, raceId: 6645, name: '契约兽', level: 120, _summonerId: 247, _summonerRaceId: 6631 },
            { id: 247, raceId: 6631, name: '召唤师', level: 120 },
          ]; },
        };
        if (name === 'PetWarehouseService') return {
          viewAllPetInWarehouse(cb) { cb([{ id: 266, raceId: 6621, name: '仓库契约兽', level: 120, summonerId: 153, summonerRaceId: 6491 }]); },
        };
        return null;
      },
    },
  };
  console.log(JSON.stringify(await vm.runInNewContext(code, sandbox)));
})();
"""
    proc = subprocess.run(["node", "-e", node_script], input=js, text=True,
                          capture_output=True, timeout=10, check=True)
    out = json.loads(proc.stdout)
    by_id = {p["id"]: p for p in out["pets"]}
    assert out["ok"] is True and by_id[205]["summonerId"] == 247 and by_id[205]["summonerRaceId"] == 6631, out
    assert by_id[266]["summonerId"] == 153 and by_id[266]["summonerRaceId"] == 6491, out
    assert "summonerId" not in by_id[247], out
    print("  ok  拥有读取 JS 保留背包/仓库契约归属 summonerId/summonerRaceId")


def run():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in tests:
        fn()
    print(f"aoqi-preclaim-refresh 测试通过：{len(tests)} 项")


if __name__ == "__main__":
    run()
