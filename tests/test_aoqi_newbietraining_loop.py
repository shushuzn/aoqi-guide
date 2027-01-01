#!/usr/bin/env python3
"""逐梦之途挑战失败自动闭环回归：`python3 tests/test_aoqi_newbietraining_loop.py`。"""
from __future__ import annotations

import importlib.util
import json
import os
import tempfile
import types

from sim_test_common import ROOT as REPO
from sim_test_common import check, finish


def load_loop_module():
    path = os.path.join(REPO, "scripts", "aoqi-newbietraining-loop.py")
    spec = importlib.util.spec_from_file_location("aoqi_newbietraining_loop_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _orig_bp = mod.build_parser
    def _bp_with_confirm():
        ap = _orig_bp()
        ap.set_defaults(confirm_file=os.path.join(REPO, "tests", "fixtures", "local_confirm.json"))
        return ap
    mod.build_parser = _bp_with_confirm
    return mod


class FakeClient:
    instances = 0
    last = None

    def __init__(self, **kwargs):
        FakeClient.instances += 1
        FakeClient.last = self
        self.kwargs = kwargs
        self.challenge_calls = 0
        self.eval_codes = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def eval(self, code):
        self.eval_codes.append(code)
        if str(code).startswith("FORM:"):
            return {"ok": True, "svc_ps": "151#0#0#0#0#0#0#0#0", "svc_power": 123}
        if code == "CHALLENGE":
            self.challenge_calls += 1
            if self.challenge_calls <= 10:
                return {
                    "ok": True, "applied": True,
                    "before": {"curm": 6, "curn": 46, "cmp": [5, 2, 0, 0, 0, 0, 0]},
                    "after": {"curm": 6, "curn": 46, "cmp": [5, 2, 0, 0, 0, 0, 0]},
                    "response": {"br": {"bi": 100 + self.challenge_calls, "win": 1}},
                    "errors": [], "payload": {}, "elapsedSec": 0.5,
                }
            return {
                "ok": True, "applied": True,
                "before": {"curm": 6, "curn": 46, "cmp": [5, 2, 0, 0, 0, 0, 0]},
                "after": {"curm": 6, "curn": 46, "cmp": [5, 2, 0, 0, 0, 0, 1]},
                "response": {"br": {"bi": 222, "win": 0}},
                "errors": [], "payload": {}, "elapsedSec": 0.5,
            }
        if str(code).startswith("ENEMY:"):
            return {"ok": True, "team": {"id": 1, "name": "测试敌队"}}
        return {"ok": False, "error": f"unexpected code {str(code)[:40]}"}


def make_fake_bt():
    bt = types.SimpleNamespace()
    bt.load_api_module = lambda: types.SimpleNamespace(AQLibClient=FakeClient)
    bt.load_stage_config = lambda: {}
    bt.derive_direct_failure_context = lambda state, stages: {
        "mapId": 6, "nodeId": 46, "nodeIndex": 46, "nodeName": "精英2",
        "levelIndex": 3, "levelId": 333, "levelType": 1, "typeParams": "33263",
        "enemyTeamId": 33263, "stageId": "test-stage",
    }
    bt.battle_result = lambda raw: (raw.get("br") if isinstance(raw, dict) else None)
    bt.save_server_battle_log = lambda br, logdir, seq: (
        (lambda p: (p, {"battleId": br.get("bi"), "winner": br.get("win")}))(
            os.path.join(logdir, f"battle-{seq}.json")
        ) if (os.makedirs(logdir, exist_ok=True) or True) else None
    )
    bt.build_enemy_team_js = lambda tid: f"ENEMY:{tid}"
    bt.build_formation_js = lambda ps, wait, **kw: f"FORM:{ps}"
    bt.build_set_formation_result = lambda ps, res, **kw: {
        "ok": bool(res and res.get("ok")), "applied": True,
        "ps": ps, "response": res, "errors": [],
    }
    bt.build_action = lambda op: {"op": op}
    bt.build_js = lambda action, apply, wait: "CHALLENGE"
    return bt


def install_fake_commands(loop_mod, calls, fail_gate=False):
    def fake_run_cmd(cmd, timeout, cwd=None):
        base = os.path.basename(cmd[1]) if len(cmd) > 1 else os.path.basename(cmd[0])
        calls.append({"base": base, "cmd": cmd})
        def arg(flag, default=None):
            return cmd[cmd.index(flag) + 1] if flag in cmd else default
        if base == "aoqi-refresh.py":
            return {"returncode": 0, "stdout": "{}", "stderr": "", "elapsedSec": 0.1,
                    "timeout": False, "command": cmd}
        if base == "aoqi-newbietraining-fallback.py":
            out = arg("--out")
            stage_out = arg("--stage-out")
            with open(stage_out, "w", encoding="utf-8") as f:
                json.dump({"id": "test-stage", "own_initial_vigour": {"318831": 100},
                           "enemy": [], "enemy_panel": {}, "calibrationDiffs": []}, f)
            with open(out, "w", encoding="utf-8") as f:
                json.dump({"ok": True, "stagePath": stage_out, "calibrationDiffs": []}, f)
            return {"returncode": 0, "stdout": "{}", "stderr": "", "elapsedSec": 0.1,
                    "timeout": False, "command": cmd}
        if base == "replay_gate.py":
            out = arg("--out")
            ok = not fail_gate
            with open(out, "w", encoding="utf-8") as f:
                json.dump({"ok": ok, "checks": {
                    "initialVigour": {"ok": ok, "mismatches": []},
                    "contractRevive": {"ok": ok, "issues": []},
                    "maxHp": {"ok": ok, "mismatches": []},
                    "outcomeReplay": {"ok": ok, "matchedSeeds": [1] if ok else []},
                }}, f)
            return {"returncode": 0 if ok else 2, "stdout": "", "stderr": "",
                    "elapsedSec": 0.1, "timeout": False, "command": cmd}
        if base == "solve.py":
            out = arg("--out")
            with open(out, "w", encoding="utf-8") as f:
                json.dump({"solution_found": True, "verdict": "confirmed",
                           "results": [{"state": [[0, "318831"]]}]}, f, ensure_ascii=False)
            return {"returncode": 0, "stdout": "", "stderr": "", "elapsedSec": 0.1,
                    "timeout": False, "command": cmd}
        if base == "confirm.py":
            out = arg("--out")
            with open(out, "w", encoding="utf-8") as f:
                f.write(open(os.path.join(REPO, "tests", "fixtures", "local_confirm.json"), encoding="utf-8").read())
            return {"returncode": 0, "stdout": "", "stderr": "", "elapsedSec": 0.1,
                    "timeout": False, "command": cmd}
        return {"returncode": 1, "stdout": "", "stderr": f"unknown command {base}", "elapsedSec": 0,
                "timeout": False, "command": cmd}
    loop_mod.run_cmd = fake_run_cmd


def test_loop_end_to_end_cache():
    loop_mod = load_loop_module()
    model = json.load(open(os.path.join(REPO, "sim", "models", "318831.json"), encoding="utf-8"))
    with tempfile.TemporaryDirectory() as td:
        owned = os.path.join(td, "owned.json")
        with open(owned, "w", encoding="utf-8") as f:
            json.dump({"pets": [{"id": 151, "raceId": model.get("raceId"), "name": model.get("name"),
                                 "bag": "pack", "summonerId": 0}]}, f, ensure_ascii=False)
        pool = os.path.join(td, "pool.json")
        with open(pool, "w", encoding="utf-8") as f:
            json.dump({"own_pool": ["318831"]}, f)
        panels = os.path.join(td, "panels.json")
        with open(panels, "w", encoding="utf-8") as f:
            json.dump({}, f)
        stage = os.path.join(td, "stage.json")
        with open(stage, "w", encoding="utf-8") as f:
            json.dump({"id": "test-stage"}, f)
        out_dir = os.path.join(td, "loop")
        calls = []
        FakeClient.instances = 0
        install_fake_commands(loop_mod, calls)
        loop_mod.load_bt_module = make_fake_bt
        args = loop_mod.build_parser().parse_args([
            "--user-said", "继续挑战", "--headless",
            "--out-dir", out_dir, "--stage-file", stage, "--lineup-file",
            os.path.join(td, "lineup.json"),
            "--pool-file", pool, "--owned-file", owned, "--panel-file", panels,
            "--stargod-file", "", "--astrolabe-file", "", "--yuanhun-file", "", "--effects-file", "",
            "--hero-skill", "306718", "--psychics-skill", "806471", "--affix", "4",
            "--slots", "1", "--restarts", "1", "--top-k", "1",
            "--confirm-seeds", "1,2", "--confirm-jobs", "2", "--max-rounds", "3",
            "--max-attempts", "20", "--same-lineup-tries", "10",
        ])
        args._pending_ps = None
        code, state = loop_mod.run_loop(args)
        check("闭环: 战败→校准→门禁→求解→确认→写阵→继续挑战→过关",
              code == 0 and state.get("ok") is True and state.get("attempt") == 11,
              json.dumps(state, ensure_ascii=False)[:1200])
        check("闭环: 复用同一浏览器客户端实例", FakeClient.instances == 1, str(FakeClient.instances))
        names = [c["base"] for c in calls]
        for want in ("aoqi-newbietraining-fallback.py", "replay_gate.py", "solve.py",
                     "aoqi-refresh.py", "confirm.py"):
            check(f"闭环: 调用 {want}", want in names, str(names))
        events = [s["event"] for s in state["steps"]]
        for ev in ("battle-lost", "calibrated", "replay-gate", "solve", "confirm", "formation", "cleared"):
            check(f"闭环: 记录步骤 {ev}", ev in events, str(events))
        solve_steps = [s for s in state["steps"] if s["event"] == "solve"]
        check("闭环: 求解步带耗时输出", solve_steps and "elapsedSec" in solve_steps[0], str(solve_steps))

        # 第二轮：同输入命中求解缓存，不重复执行 solve.py
        calls2 = []
        FakeClient.instances = 0
        install_fake_commands(loop_mod, calls2)
        args2 = loop_mod.build_parser().parse_args([
            "--user-said", "继续挑战", "--headless",
            "--out-dir", out_dir, "--stage-file", stage, "--lineup-file",
            os.path.join(td, "lineup.json"),
            "--pool-file", pool, "--owned-file", owned, "--panel-file", panels,
            "--stargod-file", "", "--astrolabe-file", "", "--yuanhun-file", "", "--effects-file", "",
            "--hero-skill", "306718", "--psychics-skill", "806471", "--affix", "4",
            "--slots", "1", "--restarts", "1", "--top-k", "1",
            "--confirm-seeds", "1,2", "--confirm-jobs", "2", "--max-rounds", "3",
            "--max-attempts", "20", "--same-lineup-tries", "10",
        ])
        args2._pending_ps = None
        code2, state2 = loop_mod.run_loop(args2)
        events2 = [s["event"] for s in state2["steps"]]
        check("闭环: 第二轮命中求解缓存", code2 == 0 and "solve-cache" in events2
              and "solve.py" not in [c["base"] for c in calls2], str(events2))


def test_loop_stops_on_gate_failure():
    loop_mod = load_loop_module()
    model = json.load(open(os.path.join(REPO, "sim", "models", "318831.json"), encoding="utf-8"))
    with tempfile.TemporaryDirectory() as td:
        owned = os.path.join(td, "owned.json")
        with open(owned, "w", encoding="utf-8") as f:
            json.dump({"pets": [{"id": 151, "raceId": model.get("raceId"), "name": model.get("name"),
                                 "bag": "pack", "summonerId": 0}]}, f, ensure_ascii=False)
        pool = os.path.join(td, "pool.json")
        json.dump({"own_pool": ["318831"]}, open(pool, "w"))
        panels = os.path.join(td, "panels.json")
        json.dump({}, open(panels, "w"))
        stage = os.path.join(td, "stage.json")
        json.dump({"id": "test-stage"}, open(stage, "w"))
        calls = []
        FakeClient.instances = 0
        install_fake_commands(loop_mod, calls, fail_gate=True)
        loop_mod.load_bt_module = make_fake_bt
        args = loop_mod.build_parser().parse_args([
            "--user-said", "继续挑战", "--headless",
            "--out-dir", os.path.join(td, "loop"), "--stage-file", stage,
            "--pool-file", pool, "--owned-file", owned, "--panel-file", panels,
            "--stargod-file", "", "--astrolabe-file", "", "--yuanhun-file", "", "--effects-file", "",
            "--hero-skill", "306718", "--psychics-skill", "806471", "--affix", "4",
            "--slots", "1", "--restarts", "1", "--top-k", "1",
            "--confirm-seeds", "1", "--max-rounds", "3", "--max-attempts", "20",
            "--same-lineup-tries", "10",
        ])
        args._pending_ps = None
        code, state = loop_mod.run_loop(args)
        check("闭环: 回放门禁失败硬停止且不进入求解/写阵",
              code == 2 and state.get("stopReason") == "replay-gate-failed"
              and "solve.py" not in [c["base"] for c in calls]
              and not any(str(c).startswith("FORM") for c in (FakeClient.last.eval_codes if FakeClient.last else [])),
              json.dumps(state, ensure_ascii=False)[:800])


def test_loop_same_lineup_grind():
    """闭环同一关同一阵容默认刷 10 次：前 9 次失败继续原阵，第 10 次获胜且不触发校准/换阵。"""
    loop_mod = load_loop_module()
    model = json.load(open(os.path.join(REPO, "sim", "models", "318831.json"), encoding="utf-8"))
    with tempfile.TemporaryDirectory() as td:
        owned = os.path.join(td, "owned.json")
        with open(owned, "w", encoding="utf-8") as f:
            json.dump({"pets": [{"id": 151, "raceId": model.get("raceId"), "name": model.get("name"),
                                 "bag": "pack", "summonerId": 0}]}, f, ensure_ascii=False)
        pool = os.path.join(td, "pool.json")
        json.dump({"own_pool": ["318831"]}, open(pool, "w"))
        panels = os.path.join(td, "panels.json")
        json.dump({}, open(panels, "w"))
        stage = os.path.join(td, "stage.json")
        json.dump({"id": "test-stage"}, open(stage, "w"))
        calls = []
        install_fake_commands(loop_mod, calls)

        class GrindClient:
            instances = 0
            last = None

            def __init__(self, **kwargs):
                GrindClient.instances += 1
                GrindClient.last = self
                self.challenge_calls = 0
                self.eval_codes = []

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def eval(self, code):
                self.eval_codes.append(code)
                if str(code).startswith("FORM:"):
                    return {"ok": True, "svc_ps": "151#0#0#0#0#0#0#0#0", "svc_power": 123}
                if code == "CHALLENGE":
                    self.challenge_calls += 1
                    win = 0 if self.challenge_calls >= 10 else 1
                    before = {"curm": 6, "curn": 46, "cmp": [5, 2, 0, 0, 0, 0, 0]}
                    after = {"curm": 6, "curn": 46, "cmp": [5, 2, 0, 0, 0, 0, 1 if win == 0 else 0]}
                    return {
                        "ok": True, "applied": True, "before": before, "after": after,
                        "response": {"br": {"bi": 100 + self.challenge_calls, "win": win}},
                        "errors": [], "payload": {}, "elapsedSec": 0.5,
                    }
                return {"ok": False, "error": f"unexpected code {str(code)[:40]}"}

        bt = make_fake_bt()
        bt.load_api_module = lambda: types.SimpleNamespace(AQLibClient=GrindClient)
        loop_mod.load_bt_module = lambda: bt
        args = loop_mod.build_parser().parse_args([
            "--user-said", "继续挑战", "--headless",
            "--out-dir", os.path.join(td, "loop"), "--stage-file", stage,
            "--pool-file", pool, "--owned-file", owned, "--panel-file", panels,
            "--stargod-file", "", "--astrolabe-file", "", "--yuanhun-file", "", "--effects-file", "",
            "--hero-skill", "306718", "--psychics-skill", "806471", "--affix", "4",
            "--slots", "1", "--restarts", "1", "--top-k", "1",
            "--confirm-seeds", "1", "--max-rounds", "3", "--max-attempts", "0",
        ])
        args._pending_ps = None
        code, state = loop_mod.run_loop(args)
        events = [s["event"] for s in state["steps"]]
        retry_steps = [s for s in state["steps"] if s["event"] == "battle-retry"]
        check("闭环刷关: 默认同阵刷 10 次，第 10 次获胜",
              code == 0 and state.get("sameLineupTries") == 10
              and GrindClient.last.challenge_calls == 10 and state.get("attempt") == 10,
              json.dumps(state, ensure_ascii=False)[:800])
        check("闭环刷关: 前 9 次失败均输出同阵刷关进度且不触发校准换阵",
              len(retry_steps) == 9 and events.count("battle-retry") == 9
              and "calibrated" not in events and "solve.py" not in [c["base"] for c in calls]
              and any("9/10" in s.get("message", "") for s in retry_steps),
              str(events))


def _make_loop_args(loop_mod, td, owned_path, pool, panels, stage):
    args = loop_mod.build_parser().parse_args([
        "--user-said", "继续挑战", "--headless",
        "--out-dir", os.path.join(td, "loop"), "--stage-file", stage,
        "--pool-file", pool, "--owned-file", owned_path, "--panel-file", panels,
        "--stargod-file", "", "--astrolabe-file", "", "--yuanhun-file", "", "--effects-file", "",
        "--hero-skill", "306718", "--psychics-skill", "806471", "--affix", "4",
        "--slots", "1", "--restarts", "1", "--top-k", "1",
        "--confirm-seeds", "1", "--max-rounds", "3", "--max-attempts", "0",
        "--same-lineup-tries", "10",
    ])
    args._pending_ps = None
    return loop_mod, args


def test_loop_uses_official_strategy_before_fallback():
    """同阵刷满失败后先读 1036_1 官方攻略：拥有齐全时直接映射写阵并继续挑战，不进本地校准。"""
    loop_mod = load_loop_module()
    model = json.load(open(os.path.join(REPO, "sim", "models", "318831.json"), encoding="utf-8"))
    with tempfile.TemporaryDirectory() as td:
        owned = os.path.join(td, "owned.json")
        json.dump({"pets": [{"id": 151, "raceId": 318831, "name": model.get("name"),
                             "bag": "vip", "summonerId": 0}]}, open(owned, "w"), ensure_ascii=False)
        pool = os.path.join(td, "pool.json")
        json.dump({"own_pool": ["318831"]}, open(pool, "w"))
        panels = os.path.join(td, "panels.json")
        json.dump({}, open(panels, "w"))
        stage = os.path.join(td, "stage.json")
        json.dump({"id": "test-stage"}, open(stage, "w"))
        calls = []
        install_fake_commands(loop_mod, calls)

        class OfficialClient:
            instances = 0
            last = None

            def __init__(self, **kwargs):
                OfficialClient.instances += 1
                OfficialClient.last = self
                self.challenge_calls = 0
                self.eval_codes = []

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def eval(self, code):
                self.eval_codes.append(code)
                text = str(code)
                if "1036_1" in text:
                    return {"ok": True, "params": {
                        "r": 1, "is": True, "fl": [], "ofl": {
                            "id": 17, "ps": "1#0#0#0#0#0#0#0#0", "hs": 111, "sp": 222,
                            "cl": [{"id": 1, "r": 318831, "n": model.get("name"), "s": 318831}],
                        },
                    }}
                if "sendPet2Package" in text:
                    return {"ok": True, "moved": True, "response": {"ok": True}}
                if text.startswith("FORM:151#"):
                    return {"ok": True, "svc_ps": "151#0#0#0#0#0#0#0#0", "svc_power": 123}
                if code == "CHALLENGE":
                    self.challenge_calls += 1
                    win = 1 if self.challenge_calls <= 10 else 0
                    before = {"curm": 6, "curn": 46, "cmp": [5, 2, 0, 0, 0, 0, 0],
                              "m4": [True, True, True, True]}
                    after = {"curm": 6, "curn": 46, "cmp": [5, 2, 0, 0, 0, 0, 1 if win == 0 else 0]}
                    return {"ok": True, "applied": True, "before": before, "after": after,
                            "response": {"br": {"bi": 400 + self.challenge_calls, "win": win}},
                            "errors": [], "payload": {}, "elapsedSec": 0.5}
                return {"ok": False, "error": f"unexpected code {text[:40]}"}

        bt = make_fake_bt()
        bt.load_api_module = lambda: types.SimpleNamespace(AQLibClient=OfficialClient)
        loop_mod.load_bt_module = lambda: bt
        _, args = _make_loop_args(loop_mod, td, owned, pool, panels, stage)
        code, state = loop_mod.run_loop(args)
        events = [s["event"] for s in state["steps"]]
        check("闭环官方攻略: 刷满失败后读取 1036_1 并映射写阵继续挑战",
              code == 0 and state.get("stopReason") is None
              and OfficialClient.last.challenge_calls == 11
              and "official-strategy" in events and "move-to-pack" in events
              and "formation" in events and "cleared" in events
              and any(str(c).startswith("FORM:151#") for c in OfficialClient.last.eval_codes)
              and not any(c["base"] == "aoqi-newbietraining-fallback.py" for c in calls),
              json.dumps(state, ensure_ascii=False)[:1000])
        check("闭环官方攻略: 官方攻略结果落盘且摘要记录",
              state.get("officialStrategy", {}).get("ok") is True
              and os.path.exists(os.path.join(td, "loop", "strategy-attempt10.json")),
              json.dumps(state.get("officialStrategy"), ensure_ascii=False)[:400])


def test_loop_stops_when_official_strategy_missing_pet_direct_claimable():
    """官方攻略缺失精灵但 evoType=3 可直接新获得时，闭环必须停下提示领取而不是报缺精灵阻塞/进回退。"""
    loop_mod = load_loop_module()
    with tempfile.TemporaryDirectory() as td:
        owned = os.path.join(td, "owned.json")
        json.dump({"pets": []}, open(owned, "w"))
        pool = os.path.join(td, "pool.json")
        json.dump({"own_pool": []}, open(pool, "w"))
        panels = os.path.join(td, "panels.json")
        json.dump({}, open(panels, "w"))
        stage = os.path.join(td, "stage.json")
        json.dump({"id": "test-stage"}, open(stage, "w"))
        calls = []
        install_fake_commands(loop_mod, calls)
        ctx = {
            "mapId": 5, "nodeId": 38, "nodeName": "职业特训", "nodeIndex": 38,
            "levelIndex": 1, "levelId": 1, "levelType": 1,
            "typeParams": "33230", "enemyTeamId": 33230, "stageId": "newbietraining-m5n38l1",
        }

        class MissingClient:
            instances = 0
            last = None

            def __init__(self, **kwargs):
                MissingClient.instances += 1
                MissingClient.last = self
                self.eval_codes = []

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def eval(self, code):
                self.eval_codes.append(code)
                text = str(code)
                if "1036_1" in text:
                    return {"ok": True, "params": {
                        "r": 1, "is": True, "fl": [], "ofl": {
                            "id": 17, "ps": "1#0#0#0#0#0#0#0#0",
                            "cl": [{"id": 1, "r": 6515, "n": "[灵初]影帆破浪·尼莫妮", "s": 321581}],
                        },
                    }}
                if code == "CHALLENGE":
                    before = {"curm": 5, "curn": 38, "cmp": [5, 38, 0, 0, 0, 0, 0],
                              "m4": [True, True, True, True]}
                    return {"ok": True, "applied": True, "before": before,
                            "after": {"curm": 5, "curn": 38}, "response": {"br": {"bi": 501, "win": 1}},
                            "errors": [], "payload": {}, "elapsedSec": 0.5}
                return {"ok": False, "error": f"unexpected code {text[:40]}"}

        bt = make_fake_bt()
        bt.derive_direct_failure_context = lambda state, stages: ctx
        bt.load_api_module = lambda: types.SimpleNamespace(AQLibClient=MissingClient)
        loop_mod.load_bt_module = lambda: bt
        _, args = _make_loop_args(loop_mod, td, owned, pool, panels, stage)
        code, state = loop_mod.run_loop(args)
        missing = state.get("missingPets") or []
        events = [s["event"] for s in state["steps"]]
        check("闭环官方攻略: 缺 evoType=3 精灵时停下提示可直接新获得",
              code == 2 and state.get("stopReason") == "strategy-missing-pet-direct-claimable"
              and missing and missing[0].get("raceId") == 6515
              and missing[0].get("directClaimAvailable") is True
              and any(s.get("kind") == "pet-evo-new" and s.get("payloadTemplate", {}).get("pi") == -1
                      for s in missing[0].get("directClaimSources") or [])
              and "official-strategy" not in events
              and not any(str(c).startswith("FORM") for c in MissingClient.last.eval_codes)
              and not any(c["base"] == "aoqi-newbietraining-fallback.py" for c in calls),
              json.dumps(state, ensure_ascii=False)[:1000])


def test_loop_summon_pair_helpers():
    """闭环契约配对：快照双向校验、模型 sid 解析、实例映射、槽位数与缓存键。"""
    loop_mod = load_loop_module()
    models_dir = os.path.join(REPO, "sim", "models")
    owner = json.load(open(os.path.join(models_dir, "319497.json"), encoding="utf-8"))
    contract = json.load(open(os.path.join(models_dir, "319314.json"), encoding="utf-8"))
    with tempfile.TemporaryDirectory() as td:
        owned = os.path.join(td, "owned.json")
        with open(owned, "w", encoding="utf-8") as f:
            json.dump({"pets": [
                {"id": 224, "raceId": 6711, "name": owner["name"], "attr": owner["attr"],
                 "bag": "pack", "summonedId": 205},
                {"id": 205, "raceId": 6645, "name": contract["name"], "attr": contract["attr"],
                 "bag": "pack", "summonerId": 224},
                {"id": 151, "raceId": 1, "name": "other", "attr": "神光", "bag": "pack"},
            ]}, f, ensure_ascii=False)
        pair, audit = loop_mod.resolve_summon_pair("224:205", owned, models_dir)
        check("闭环配对: 快照双向校验并解析模型 sid",
              pair == ("319497", "319314")
              and audit["ownerPetId"] == 224 and audit["contractPetId"] == 205,
              str(audit))
        for bad in ("224:999", "224:224", "205:224", "bad"):
            try:
                loop_mod.resolve_summon_pair(bad, owned, models_dir)
                raise AssertionError(f"非法配对应拒绝：{bad}")
            except ValueError as exc:
                check(f"闭环配对: 拒绝非法配对 {bad}", bool(str(exc)), str(exc))
        lineup = [(1, "319497"), (2, "319314")]
        pet_lineup, meta = loop_mod.map_sids_to_pet_ids(
            lineup, owned, models_dir, summon_pair=pair)
        check("闭环配对: 模型 sid 映射到背包实例并保留原站位",
              pet_lineup == [(1, 224), (2, 205)]
              and meta["summonPair"]["ownerPetId"] == 224
              and meta["summonPair"]["contractPetId"] == 205, str(meta))
        free_lineup, _meta2 = loop_mod.map_sids_to_pet_ids(
            [(0, "319497"), (2, "319314")], owned, models_dir, summon_pair=pair)
        check("闭环配对: 任意合法站位映射通过",
              free_lineup == [(0, 224), (2, 205)], str(free_lineup))
        try:
            loop_mod.map_sids_to_pet_ids(
                [(0, "319497"), (2, "other")], owned, models_dir, summon_pair=pair)
            raise AssertionError("缺少契约兽应拒绝")
        except ValueError as exc:
            check("闭环配对: 映射前拦截缺少契约兽的阵容",
                  "同时包含" in str(exc), str(exc))

    args = loop_mod.build_parser().parse_args([
        "--user-said", "继续挑战", "--headless",
        "--hero-skill", "1", "--psychics-skill", "2", "--affix", "3",
        "--summon-pair", "224:205",
    ])
    check("闭环配对: 传 --summon-pair 后有效上阵数为 6+1=7",
          loop_mod.effective_slots(args) == 7, str(loop_mod.effective_slots(args)))
    args._summon_pair_sids = ["319497", "319314"]
    for attr in ("pool_file", "panel_file", "stargod_file", "astrolabe_file",
                 "yuanhun_file", "effects_file"):
        setattr(args, attr, "")
    with tempfile.TemporaryDirectory() as td:
        stage = os.path.join(td, "stage.json")
        with open(stage, "w", encoding="utf-8") as f:
            json.dump({}, f)
        key1 = loop_mod.solve_cache_key(args, stage)
        args._summon_pair_sids = None
        key2 = loop_mod.solve_cache_key(args, stage)
        check("闭环配对: 缓存键区分是否契约配对", key1 != key2, "")


def test_loop_generates_cultivation_plan_on_no_solution():
    """求解启发式无解时停止挑战，输出只读 cultivation-plan.json，不自动发送培养写请求。"""
    import datetime as dt
    loop_mod = load_loop_module()
    model = json.load(open(os.path.join(REPO, "sim", "models", "318831.json"), encoding="utf-8"))
    with tempfile.TemporaryDirectory() as td:
        owned = os.path.join(td, "owned.json")
        with open(owned, "w", encoding="utf-8") as f:
            json.dump({"pets": [{"id": 151, "raceId": model.get("raceId"), "name": model.get("name"),
                                 "bag": "pack", "summonerId": 0}]}, f, ensure_ascii=False)
        state_file = os.path.join(td, "state.json")
        with open(state_file, "w", encoding="utf-8") as f:
            json.dump({
                "collectedAt": dt.datetime.now(dt.timezone.utc).isoformat(),
                "pets": [{
                    "id": 151, "raceId": model.get("raceId"), "sid": "318831",
                    "name": model.get("name"), "power": 5000, "level": 120, "bag": "pack",
                    "powerBreakdown": {"levelPower": 100, "maxLevelPower": 100,
                                       "giftPower": 80, "maxGiftPower": 100,
                                       "stargodPower": 100, "maxStargodPower": 100},
                    "astrolabe": {"slotCount": 2, "lightedCount": 1,
                                  "chains": [{"index": 1, "slots": [
                                      {"index": 0, "isLighted": True}, {"index": 1, "isLighted": False}]}]},
                    "sourceBeast": {"slots": []}, "yuanhun": {"slots": []},
                    "stargod": {"slots": []},
                }],
            }, f, ensure_ascii=False)
        pool = os.path.join(td, "pool.json")
        json.dump({"own_pool": ["318831"]}, open(pool, "w"))
        panels = os.path.join(td, "panels.json")
        json.dump({}, open(panels, "w"))
        stage = os.path.join(td, "stage.json")
        json.dump({"id": "test-stage"}, open(stage, "w"))
        lineup = os.path.join(td, "lineup.json")
        json.dump({"test-stage": [[0, "318831"]]}, open(lineup, "w"))
        calls = []
        FakeClient.instances = 0
        install_fake_commands(loop_mod, calls)
        real_run = loop_mod.run_cmd

        def fake_unsolved(cmd, timeout, cwd=None):
            res = real_run(cmd, timeout, cwd)
            base = os.path.basename(cmd[1]) if len(cmd) > 1 else os.path.basename(cmd[0])
            if base == "solve.py":
                out = cmd[cmd.index("--out") + 1]
                with open(out, "w", encoding="utf-8") as f:
                    json.dump({"solution_found": False, "verdict": "no_solution_found",
                               "verdict_note": "启发式未找到", "results": []}, f, ensure_ascii=False)
                return {"returncode": 0, "stdout": "", "stderr": "", "elapsedSec": 0.1,
                        "timeout": False, "command": cmd}
            return res

        loop_mod.run_cmd = fake_unsolved
        loop_mod.load_bt_module = make_fake_bt
        args = loop_mod.build_parser().parse_args([
            "--user-said", "继续挑战", "--headless",
            "--out-dir", os.path.join(td, "loop"), "--stage-file", stage, "--lineup-file", lineup,
            "--pool-file", pool, "--owned-file", owned, "--panel-file", panels,
            "--state-file", state_file,
            "--stargod-file", "", "--astrolabe-file", "", "--yuanhun-file", "", "--effects-file", "",
            "--hero-skill", "306718", "--psychics-skill", "806471", "--affix", "4",
            "--slots", "1", "--restarts", "1", "--top-k", "1",
            "--confirm-seeds", "1", "--confirm-jobs", "1", "--max-rounds", "3",
            "--max-attempts", "20", "--same-lineup-tries", "10",
        ])
        args._pending_ps = None
        code, state = loop_mod.run_loop(args)
        plan_path = state.get("cultivationPlanPath")
        plan = json.load(open(plan_path, encoding="utf-8")) if plan_path and os.path.exists(plan_path) else {}
        check("闭环培养计划: 无解停止并写出 cultivation-plan.json",
              code == 2 and state.get("stopReason") == "no-solution-found"
              and plan_path == os.path.join(td, "loop", "cultivation-plan.json")
              and os.path.exists(plan_path) and plan.get("ok") is True,
              json.dumps({"state": state, "plan": plan}, ensure_ascii=False)[:1200])
        check("闭环培养计划: 只读、带触发原因、目标实例与下一步动作",
              plan.get("schema") == "aoqi-challenge-bridge/1"
              and plan.get("trigger") == "no-solution-found"
              and plan.get("readOnly") is True
              and any(p.get("petId") == 151 for p in plan.get("lineupPets") or [])
              and plan.get("nextCommand", {}).get("type") == "cultivate"
              and all("--apply" not in (a.get("command") or "")
                      for a in plan.get("recommendedActions") or []),
              json.dumps(plan, ensure_ascii=False)[:1200])
        check("闭环培养计划: 不进入确认/写阵步骤",
              "confirm.py" not in [c["base"] for c in calls]
              and not any(str(c).startswith("FORM") for c in (FakeClient.last.eval_codes if FakeClient.last else [])),
              str([c["base"] for c in calls]))


def test_cli_rejects_nonpositive_wait_ms():
    loop_mod = load_loop_module()
    rc = loop_mod.main([
        "--user-said", "继续挑战", "--hero-skill", "1", "--psychics-skill", "1", "--affix", "0",
        "--wait-ms", "0",
    ])
    check("loop 拒绝非正 --wait-ms", rc == 2, str(rc))


def main() -> int:
    test_cli_rejects_nonpositive_wait_ms()
    test_loop_same_lineup_grind()
    test_loop_uses_official_strategy_before_fallback()
    test_loop_stops_when_official_strategy_missing_pet_direct_claimable()
    test_loop_generates_cultivation_plan_on_no_solution()
    test_loop_summon_pair_helpers()
    test_loop_end_to_end_cache()
    test_loop_stops_on_gate_failure()
    print("aoqi-newbietraining-loop tests passed")
    return finish()


if __name__ == "__main__":
    raise SystemExit(main())
