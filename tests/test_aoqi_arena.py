#!/usr/bin/env python3
"""aoqi-arena.py 经典/传奇竞技场接口包装离线测试。"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import re
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod():
    path = os.path.join(SCRIPTS, "aoqi-arena.py")
    spec = importlib.util.spec_from_file_location("aoqi_arena_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


SEE = (
    "62369|626508453|王可37632581|0@token|0|3047359|鹿鸣丶169|0|0@@626508453@王可37632581#"
    "64351|32345522|筑梦奥奇0556097|0@token|0|3047359|时修丶057|0|0@@32345522@筑梦奥奇0556097#"
    "65592|835769793|恋璇宇|0@token|6|3047359|Irina丶养心殿|0|0@@835769793@恋璇宇#"
    "70603|749322114|筑梦奥奇0135607|0@token|0|3047359|菲比丶155|0|0@@749322114@筑梦奥奇0135607#"
    "72953|17065466|征战保卫徒宾|0@token|6|3047359|神霄绛阙|0|0@@17065466@征战保卫徒宾"
)


def raw_state(ct=1, curp=67842, hsf=True, curz=100, see=SEE, tp=None, ppz=""):
    return {
        "season": 109,
        "buyChallengePrice": 20,
        "zao1": {
            "cd": 0, "mz": 0, "ct": ct, "bct": 0, "curz": curz, "rh": 0,
            "hsf": hsf, "ppz": ppz, "wcf": curp, "tp": curp if tp is None else tp, "curp": curp,
            "see": see,
        },
        "zao2": {"cd": 0, "mz": 0, "ct": 0, "bct": 0, "curz": 0, "hsf": False,
                 "ppz": "", "wcf": 0, "tp": 0, "curp": 0, "see": ""},
    }


def test_normalize_info_and_plan():
    mod = load_mod()
    state = mod.normalize_info(raw_state(), 1)
    assert state["joined"] is True and state["fieldName"] == "经典竞技场"
    assert state["myRank"] == 67842 and state["remainingAttempts"] == 7
    assert state["canFight"] is True
    assert len(state["players"]) == 5
    p0 = state["players"][0]
    assert p0["rank"] == 62369 and p0["username"] == "626508453" and p0["nickName"] == "王可37632581"
    assert p0["unionName"] == "鹿鸣丶169" and p0["vipLevel"] == 0

    ok = mod.make_plan("fight", state, 64351, 1)
    assert ok["allowed"] is True and ok["needsWrite"] is True
    assert ok["request"]["cmd"] == "16_24_E" and ok["request"]["payload"] == {"p": 64351, "t": 1, "i": False}
    assert ok["request"]["arenaChangeSet"] is True

    assert mod.make_plan("fight", state, 67842, 1)["allowed"] is False
    assert mod.make_plan("fight", state, 99999, 1)["allowed"] is False
    assert mod.make_plan("fight", state, None, 1)["allowed"] is False
    assert mod.make_plan("fight", mod.normalize_info(raw_state(hsf=False), 1), 64351, 1)["allowed"] is False
    assert mod.make_plan("fight", mod.normalize_info(raw_state(curz=0), 1), 64351, 1)["allowed"] is False
    assert mod.make_plan("fight", mod.normalize_info(raw_state(ct=8), 1), 64351, 1)["allowed"] is False
    assert mod.make_plan("info", state)["allowed"] is True

    unjoined = mod.normalize_info(raw_state(), 2)
    assert unjoined["joined"] is False and unjoined["remainingAttempts"] == 0

    st7 = mod.normalize_info(raw_state(curp=35314, tp=35314), 1)
    assert st7["oncePrizeTierIdx"] == 7
    assert [p["idx"] for p in st7["oncePrizes"] if p["canClaim"]] == [7]
    p7 = mod.make_plan("claim-once", st7, None, 1)
    assert p7["allowed"] is True and p7["targets"][0]["serverZoneId"] == 107
    assert p7["targets"][0]["request"]["cmd"] == "16_24_K"
    assert p7["targets"][0]["request"]["payload"] == {"t": 1, "id": 107}
    assert p7["targets"][0]["request"]["withCi"] is True
    done7 = mod.normalize_info(raw_state(curp=35314, tp=35314, ppz="107"), 1)
    assert [p for p in done7["oncePrizes"] if p["canClaim"]] == []
    assert mod.make_plan("claim-once", done7, None, 1)["allowed"] is False
    st4 = mod.normalize_info(raw_state(curp=5000, tp=5000, ppz="106"), 1)
    assert [p["idx"] for p in st4["oncePrizes"] if p["canClaim"]] == [4, 5, 7]
    st_none = mod.normalize_info(raw_state(curp=60000, tp=60000), 1)
    assert st_none["oncePrizeTierIdx"] is None
    assert mod.make_plan("claim-once", st_none, None, 1)["allowed"] is False
    print("  ok  竞技场状态归一化与挑战/排名奖励计划门禁")


def test_defend_fight_result_and_js():
    mod = load_mod()
    raw_def = {
        "r": 1,
        "p": {
            "n": "对手甲", "sp": 6404, "isd": True,
            "cf": {"zdl": 198409, "id": 17, "lv": 10, "ps": "2#4#9#6#3#5#0#0#0",
                   "hs": 306603, "pcs": 806471, "hr": True},
            "cl": [{"n": "暗黑"}, {"n": "爱心"}],
        },
    }
    d = mod.normalize_defend(raw_def, 70603, 1)
    assert d["power"] == 198409 and d["speed"] == 6404 and d["petCount"] == 2
    assert d["ps"] == "2#4#9#6#3#5#0#0#0" and d["heroSkill"] == 306603
    assert d["defendSet"] is True

    fr = mod.parse_fight_result({"r": 1, "br": {"win": 0, "bi": 99}})
    assert fr["ok"] is True and fr["win"] is True and fr["battleId"] == 99
    assert mod.parse_fight_result({"r": 1, "a": 1})["win"] is True
    assert mod.parse_fight_result({"r": 1, "br": {"win": 1}})["win"] is False
    assert mod.parse_fight_result({"r": 1})["ok"] is False

    js = mod.build_xt_js("ArenaService", "16_24_E", {"p": 64351, "t": 1, "i": False},
                         5000, arena_change_set=True)
    assert '"arenaChangeSet": true' in js and "payload.c = cid" in js and "payload.ci" in js
    js_info = mod.build_xt_js("ArenaService", "16_24_A", None, 5000)
    assert '"cmd": "16_24_A"' in js_info and '"arenaChangeSet": false' in js_info

    assert mod._wrap_resp({"r": 1, "$": "3--117"}, allow_r_optional=False)["r"] == 1
    for bad in ({"r": 1020}, {"r": 1022}, {"$": "1-1000"}, {"__timeout": True}, []):
        try:
            mod._wrap_resp(bad, allow_r_optional=False)
            raise AssertionError("应当报错: %r" % (bad,))
        except RuntimeError:
            pass
    print("  ok  守阵/战报解析与 JS 负载")


def test_live_flow():
    mod = load_mod()
    td = tempfile.mkdtemp()
    out_path = os.path.join(td, "arena.json")

    class FakeClient:
        state = None
        calls = []
        write_mode = "win"
        ranked_after = None

        def __init__(self, **kwargs):
            pass

        def connect(self):
            pass

        def __enter__(self):
            return self

        def close(self):
            pass

        def eval(self, js):
            cfg_m = re.search(r"const cfg = (\{.*?\});\n", js)
            assert cfg_m, js[:200]
            cfg = json.loads(cfg_m.group(1))
            cmd = cfg["cmd"]
            self.calls.append(cmd)
            if cmd == "16_24_A":
                return self.state
            if cmd == "16_24_F":
                return {"r": 1, "p": {"n": "对手", "sp": 6000, "isd": True,
                                      "cf": {"zdl": 198000, "id": 17, "lv": 10, "ps": "2#4",
                                             "hs": 306603, "pcs": 806471, "hr": True},
                                      "cl": [{"n": "暗黑"}]}}
            if cmd == "16_24_K":
                assert cfg["withCi"] is True
                payload = cfg["payload"]
                assert payload == {"t": 1, "id": 107}
                z = json.loads(json.dumps(self.state))
                z["zao1"]["ppz"] = "107"
                self.state = z
                return {"r": 1, "ci": "fakeci"}
            if cmd == "16_24_E":
                assert cfg["arenaChangeSet"] is True
                payload = cfg["payload"]
                assert payload["p"] == 64351 and payload["t"] == 1 and payload["i"] is False
                if self.write_mode == "reject":
                    return {"r": 1020}
                self.state = raw_state(ct=self.state["zao1"]["ct"] + 1, curp=self.ranked_after or 64351)
                if self.write_mode == "timeout":
                    return {"__timeout": True}
                return {"r": 1, "br": {"win": 0, "bi": 123, "fr": [{"rl": []}]}, "z": {}}
            raise AssertionError("unexpected cmd " + cmd)

    mod.load_api_module = lambda: type("FakeAPI", (), {"AQLibClient": FakeClient})

    def run(argv, mode="win", ranked_after=None, ct=1):
        if "--apply" in argv and "--confirm-file" not in argv:
            argv = list(argv) + ["--confirm-file", os.path.join(ROOT, 'tests', 'fixtures', 'local_confirm.json')]
        FakeClient.calls = []
        FakeClient.write_mode = mode
        FakeClient.ranked_after = ranked_after
        FakeClient.state = raw_state(ct=ct)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            rc = mod.main(argv + ["--out", out_path, "--throttle-ms", "0", "--wait-ms", "1000"])
        with open(out_path, encoding="utf-8") as f:
            return rc, json.load(f)

    rc, data = run(["--op", "info"])
    assert rc == 0 and data["ok"] is True and FakeClient.calls == ["16_24_A"]
    assert data["summary"]["myRank"] == 67842 and data["summary"]["remainingAttempts"] == 7

    rc, data = run(["--op", "defend", "--target-rank", "64351"])
    assert rc == 0 and FakeClient.calls == ["16_24_A", "16_24_F"]
    assert data["defend"]["power"] == 198000

    rc, data = run(["--op", "fight", "--target-rank", "64351"])
    assert rc == 0 and FakeClient.calls == ["16_24_A"]
    assert data["readOnly"] is True and data["summary"]["wouldWrite"] is True
    assert data["writeAttempted"] == 0

    rc, data = run(["--op", "fight", "--target-rank", "64351", "--apply", "--user-said", "去打竞技场"])
    assert rc == 0 and FakeClient.calls == ["16_24_A", "16_24_A", "16_24_E", "16_24_A"]
    assert data["ok"] is True and data["writeAttempted"] == 1 and data["writeOk"] == 1
    assert data["battleResult"]["win"] is True and data["verified"] is True
    assert data["summary"]["rankBefore"] == 67842 and data["summary"]["rankAfter"] == 64351
    assert data["summary"]["challengesUsedDelta"] == 1

    rc, data = run(["--op", "fight", "--target-rank", "67842", "--apply", "--user-said", "去打竞技场"])
    assert rc == 0 and data["blocked"] is True and data["writeAttempted"] == 0
    assert FakeClient.calls == ["16_24_A"]

    rc, data = run(["--op", "fight", "--target-rank", "64351", "--apply"])
    assert rc == 2 and data["writeAttempted"] == 0 and FakeClient.calls == []

    rc, data = run(["--op", "fight", "--target-rank", "64351", "--apply", "--user-said", "去打竞技场"],
                   mode="reject")
    assert rc == 2 and data["writeAttempted"] == 1 and data["writeOk"] == 0
    assert any("r=1020" in e or "次数" in e for e in data["errors"])
    assert any(c == "16_24_A" for c in FakeClient.calls)

    rc, data = run(["--op", "fight", "--target-rank", "64351", "--apply", "--user-said", "去打竞技场"],
                   mode="timeout", ranked_after=None, ct=1)
    # 超时回包后 Fake 已经把 ct 设为 2，读回确认；不自动重试。
    assert rc == 0 and data["writeAttempted"] == 1 and data["ambiguousWrite"] == 1
    assert data["ambiguousConfirmedWrite"] == 1 and data["verified"] is True
    assert FakeClient.calls == ["16_24_A", "16_24_A", "16_24_E", "16_24_A"]

    # 排名达标奖励：预览只读、写入并回读 ppz、已领后阻断。
    FakeClient.calls = []
    FakeClient.state = raw_state(curp=35314, tp=35314, ppz="")
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        rc = mod.main(["--op", "claim-once", "--out", out_path, "--wait-ms", "1000"])
    with open(out_path, encoding="utf-8") as f:
        data = json.load(f)
    assert rc == 0 and data["readOnly"] is True and FakeClient.calls == ["16_24_A"]
    assert data["summary"]["targets"][0]["serverZoneId"] == 107 and data["writeAttempted"] == 0

    FakeClient.calls = []
    FakeClient.state = raw_state(curp=35314, tp=35314, ppz="")
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        rc = mod.main(["--op", "claim-once", "--apply", "--user-said", "领取奖励",
                       "--out", out_path, "--throttle-ms", "0", "--wait-ms", "1000"])
    with open(out_path, encoding="utf-8") as f:
        data = json.load(f)
    assert rc == 0 and data["ok"] is True and data["writeOk"] == 1 and data["verified"] is True
    assert data["summary"]["claimedCount"] == 1
    assert data["claimedOncePrizes"][0]["idx"] == 7
    assert FakeClient.calls.count("16_24_K") == 1

    FakeClient.calls = []
    FakeClient.state = raw_state(curp=35314, tp=35314, ppz="107")
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        rc = mod.main(["--op", "claim-once", "--apply", "--user-said", "领取奖励",
                       "--out", out_path, "--wait-ms", "1000"])
    with open(out_path, encoding="utf-8") as f:
        data = json.load(f)
    assert rc == 0 and data["blocked"] is True and data["writeAttempted"] == 0
    assert FakeClient.calls == ["16_24_A"]
    print("  ok  只读/预览/挑战成功/阻断/拒绝/超时回读流程")
    print("  ok  排名达标奖励预览/领取/回读/已领阻断")


if __name__ == "__main__":
    test_normalize_info_and_plan()
    test_defend_fight_result_and_js()
    test_live_flow()
    print("ALL PASS")
