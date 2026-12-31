#!/usr/bin/env python3
"""aoqi-qualifying.py 排位赛单局包装测试。"""
from __future__ import annotations

import contextlib
import datetime as dt
import importlib.util
import io
import json
import os
import subprocess
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod():
    path = os.path.join(SCRIPTS, "aoqi-qualifying.py")
    spec = importlib.util.spec_from_file_location("aoqi_qualifying_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def cst_ms(*args):
    return int(dt.datetime(*args, tzinfo=dt.timezone(dt.timedelta(hours=8))).timestamp() * 1000)


def raw_state(*, wp=30, lt=2, lmt=0, tc=12, st=12, ws=1, wc=7, sc=4, ur=100, isk=0,
              dinfo=None):
    if dinfo is None:
        dinfo = {
            "bi": 3,
            "p": {
                "n": "排位守阵",
                "sp": 1200,
                "cf": {"ps": "101#102#0#0#0#0#0#0#0", "zdl": 123456},
            },
        }
    return {
        "r": 1, "wp": wp, "lt": lt, "lmt": lmt, "tc": tc, "st": st, "ws": ws, "wc": wc,
        "sc": sc, "ur": ur, "isk": isk, "ebs": st, "lst": 10, "islsk": 0, "ifo": 0,
        "dinfo": dinfo,
    }


def envelope(raw, now_ms):
    return {"ok": True, "resp": raw, "serverNowMs": now_ms}


def finish_fixture(outcome="win"):
    if outcome == "win":
        return {"r": 1, "rec": {"as": 6, "ds": 2, "newStar": 13, "newScore": 5, "nr": 123, "gc": 10, "bi": 777},
                "br": {"win": 0}, "srd": 0}
    if outcome == "lose":
        return {"r": 1, "rec": {"as": 1, "ds": 6, "newStar": 11, "newScore": 3, "nr": 124, "gc": 5, "bi": 778},
                "br": {"win": 1}, "srd": 0}
    if outcome == "draw":
        return {"r": 1, "rec": {"as": 3, "ds": 3, "newStar": 12, "newScore": 4, "nr": 123, "gc": 0, "bi": 779},
                "br": {"win": 2}, "srd": 0}
    if outcome == "opponent_left":
        return {"r": -104, "rec": {"as": 0, "ds": 0, "bi": 780}}
    raise ValueError(outcome)


def real_shape_finish_fixture():
    """真实 16_6_12 回包形状（账号昵称/精灵名已脱敏）：rec 缺省 newStar/newScore/nr，带完整 br。"""
    return {
        "r": 1,
        "rec": {
            "wcl": "脱敏记录",
            "abid": 9001,
            "as": 0,
            "ds": 7,
            "wn": 0,
            "dbid": 9000,
            "rcl": "脱敏对手",
            "rn": "玩家乙",
            "wdi": 1,
            "iw": -7,
            "fi": {"afi": [], "dfi": []},
        },
        "br": {
            "ver": 1,
            "bi": 45328866430,
            "win": 1,
            "pve": False,
            "or": {
                "team": [
                    {
                        "id": 0,
                        "players": [{
                            "nn": "玩家甲",
                            "fp": 366193,
                            "sp": 9036,
                            "hs": 306486,
                            "cts": [
                                {"id": 1, "raceId": 1001, "name": "[灵初]精灵甲", "maxHp": 4000000, "nskill": 100101},
                                {"id": 2, "raceId": 1002, "name": "[灵初]精灵乙", "maxHp": 3000000, "nskill": 100201},
                            ],
                        }],
                    },
                    {
                        "id": 1,
                        "players": [{
                            "nn": "玩家乙",
                            "fp": 379241,
                            "sp": 9324,
                            "hs": 307217,
                            "cts": [
                                {"id": 11, "raceId": 2001, "name": "[灵初]对手主力", "maxHp": 3300000, "nskill": 107238},
                                {"id": 12, "raceId": 2002, "name": "[灵初]对手契约", "maxHp": 500000, "nskill": 107239},
                            ],
                        }],
                    },
                ],
            },
            "fr": [{
                "bfn": 0,
                "isf": True,
                "pr": {"dl": [], "ml": []},
                "rl": [
                    {
                        "cpn": "玩家乙", "cti": 1, "si": 107238, "pr": 1,
                        "trl": [{
                            "tci": 1, "tpn": "玩家甲", "ishi": True,
                            "tn": {"ahp": 0, "att_hps": "-4000000"},
                        }],
                        "csn": 1,
                    },
                    {
                        "cpn": "玩家甲", "cti": 0, "si": 100201, "pr": 1,
                        "trl": [{
                            "tci": 11, "tpn": "玩家乙", "ishi": True,
                            "tn": {"ahp": 0, "att_hps": "-3300000"},
                        }],
                        "csn": 1,
                    },
                    {
                        "cpn": "玩家乙", "cti": 1, "si": 107239, "pr": 2,
                        "trl": [{
                            "tci": 11, "tpn": "玩家乙", "ishi": True,
                            "tn": {"ahp": 3300000},
                        }],
                        "csn": 1,
                    },
                    {
                        "cpn": "玩家乙", "cti": 1, "si": 107238, "pr": 2,
                        "trl": [{
                            "tci": 2, "tpn": "玩家甲", "ishi": True,
                            "tn": {"ahp": 0, "att_hps": "-3000000"},
                        }],
                        "csn": 1,
                    },
                ],
            }],
        },
        "srd": 0,
    }


def test_state_normalization_and_plan():
    mod = load_mod()
    now = cst_ms(2026, 12, 29, 12, 0, 0)
    st = mod.normalize_read_envelope(envelope(raw_state(), now))
    assert st["serverHour"] == 12 and st["withinOpenHours"] is True
    notice = raw_state()
    notice["$"] = "3--117"
    assert mod.normalize_read_envelope(envelope(notice, now))["serverHour"] == 12
    bad_notice = raw_state()
    bad_notice["$"] = "1-1000"
    try:
        mod.normalize_read_envelope(envelope(bad_notice, now))
        raise AssertionError("1 类 $ 应报错")
    except RuntimeError:
        pass
    assert st["rank"]["name"] == "黄金3" and st["rank"]["starInRank"] == 3
    assert st["defendFormation"]["hasFormation"] is True
    assert st["defendFormation"]["power"] == 123456 and st["defendFormation"]["speed"] == 1200
    assert st["defendFormation"]["slotCount"] == 9
    assert st["defendFormation"]["filledSlots"] == 2
    assert st["defendFormation"]["emptySlots"] == 7
    assert st["defendFormation"]["emptySlotIndexes"] == [3, 4, 5, 6, 7, 8, 9]
    assert st["defendFormation"]["duplicateSlotIds"] == []
    assert st["matchCooldownRemainingSec"] == 0 and st["canMatch"] is True
    plan = mod.build_plan(st)
    assert plan["allowed"] is True and plan["autoSetDefendFormation"] is False
    assert any("仅上阵 2/9 格" in w and "空位 3,4,5,6,7,8,9" in w for w in plan["warnings"])
    # 6/9 上阵（常见半空位阵型）也提示但不阻断
    six_slots = {"bi": 3, "p": {"n": "排位守阵", "sp": 7142,
                                 "cf": {"ps": "43#-1#42#25#37#-1#51#-1#52", "zdl": 260251}}}
    st_six = mod.normalize_read_envelope(envelope(raw_state(dinfo=six_slots), now))
    assert st_six["defendFormation"]["slotCount"] == 9
    assert st_six["defendFormation"]["filledSlots"] == 6
    assert st_six["defendFormation"]["emptySlots"] == 3
    assert st_six["defendFormation"]["emptySlotIndexes"] == [2, 6, 8]
    plan_six = mod.build_plan(st_six)
    assert plan_six["allowed"] is True
    assert any("仅上阵 6/9 格" in w for w in plan_six["warnings"])
    # 重复槽位 id 只给非阻断提醒
    dup_slots = {"bi": 3, "p": {"n": "排位守阵", "sp": 1200,
                                 "cf": {"ps": "101#101#0#0#0#0#101#0#0", "zdl": 123456}}}
    st_dup = mod.normalize_read_envelope(envelope(raw_state(dinfo=dup_slots), now))
    assert st_dup["defendFormation"]["duplicateSlotIds"] == ["101"]
    assert st_dup["defendFormation"]["filledSlots"] == 3
    plan_dup = mod.build_plan(st_dup)
    assert plan_dup["allowed"] is True
    assert any("重复上阵槽位 id：101" in w for w in plan_dup["warnings"])

    # 冷却中：lmt 为上一场匹配时间，20 秒冷却
    st_cd = mod.normalize_read_envelope(envelope(raw_state(lmt=now - 5000), now))
    assert st_cd["matchCooldownRemainingSec"] == 15 and st_cd["canMatch"] is False
    assert any("匹配冷却中" in x for x in mod.build_plan(st_cd)["blockedReasons"])

    # 官方开放时间：03:00-05:00、08:00-22:00
    assert mod.normalize_read_envelope(envelope(raw_state(), cst_ms(2026, 12, 29, 3, 0)))["withinOpenHours"] is True
    for hour in (0, 2, 5, 7, 22, 23):
        st_h = mod.normalize_read_envelope(envelope(raw_state(), cst_ms(2026, 12, 29, hour, 0)))
        assert st_h["withinOpenHours"] is False, hour
        assert any("未到排位开放时间" in x for x in mod.build_plan(st_h)["blockedReasons"])
    for hour in (4, 8, 12, 21):
        assert mod.normalize_read_envelope(
            envelope(raw_state(), cst_ms(2026, 12, 29, hour, 0))
        )["withinOpenHours"] is True, hour

    # 未设置守阵（全 0 ps / 空 dinfo）阻断，脚本不自动改阵
    no_def = {"bi": 0, "p": {"sp": 0, "cf": {"ps": "0#0#0#0#0#0#0#0#0", "zdl": 0}}}
    st_nd = mod.normalize_read_envelope(envelope(raw_state(dinfo=no_def), now))
    assert st_nd["defendFormation"]["hasFormation"] is False and st_nd["canMatch"] is False
    assert st_nd["defendFormation"]["slotCount"] == 9
    assert st_nd["defendFormation"]["filledSlots"] == 0
    assert st_nd["defendFormation"]["emptySlots"] == 9
    assert st_nd["defendFormation"]["emptySlotIndexes"] == [1, 2, 3, 4, 5, 6, 7, 8, 9]
    plan_nd = mod.build_plan(st_nd)
    assert any("未设置排位守阵" in x for x in plan_nd["blockedReasons"])
    assert plan_nd["autoSetDefendFormation"] is False
    st_empty = mod.normalize_read_envelope(envelope(raw_state(dinfo={}), now))
    assert st_empty["defendFormation"]["hasFormation"] is False

    # 王者标记 / 无段位
    wk = mod.normalize_read_envelope(envelope(raw_state(st=31, isk=1), now))
    assert wk["rank"]["name"] == "王者" and wk["rank"]["id"] == 12
    wl = mod.normalize_read_envelope(envelope(raw_state(st=31, isk=0), now))
    assert wl["rank"]["name"] == "传说"
    wn = mod.normalize_read_envelope(envelope(raw_state(st=0), now))
    assert wn["rank"]["name"] == "无段位"
    print("  ok  排位状态归一化、开放时间、冷却与守阵阻断")


def test_match_finish_normalization_and_readback():
    mod = load_mod()
    now = cst_ms(2026, 12, 29, 12, 0, 0)
    before = mod.normalize_read_envelope(envelope(raw_state(tc=12, wc=7, st=12, wp=30), now))
    after = mod.normalize_read_envelope(
        envelope(raw_state(tc=13, wc=8, st=13, wp=40, ws=2, lmt=now), now + 1000)
    )
    info = mod.normalize_match_event({
        "rn": "对手A", "rs": 14, "score": 88, "isk": 0, "ai": 0, "lmt": now,
        "p": {"sp": 1300, "cf": {"ps": "1#2#0", "zdl": 99999}},
    })
    assert info["rivalNick"] == "对手A" and info["rivalPower"] == 99999
    assert info["rivalRank"]["name"] == "黄金2" and info["hasRivalFormation"] is True

    win = mod.normalize_finish_event(finish_fixture("win"))
    assert win["outcome"] == "win" and win["matchCompleted"] is True
    assert win["mySurvivals"] == 6 and win["rivalSurvivals"] == 2
    assert win["newStar"] == 13 and win["newStarRank"]["name"] == "黄金2"
    assert win["newScore"] == 5 and win["newMyRank"] == 123 and win["gainCoin"] == 10
    assert win["newStarRank"]["name"] == "黄金2"

    lose = mod.normalize_finish_event(finish_fixture("lose"))
    assert lose["outcome"] == "lose" and lose["matchCompleted"] is True
    draw = mod.normalize_finish_event(finish_fixture("draw"))
    assert draw["outcome"] == "draw" and draw["matchCompleted"] is True
    left = mod.normalize_finish_event(finish_fixture("opponent_left"))
    assert left["outcome"] == "opponent_left" and left["opponentLeft"] is True
    assert left["matchCompleted"] is False
    # 没有 rec.as/ds 时从 br.win 兜底
    br_finish = mod.normalize_finish_event({"r": 1, "br": {"win": 0}})
    assert br_finish["outcome"] == "win"
    # 未知回包不猜测胜负
    unknown = mod.normalize_finish_event({"r": 1, "rec": {}})
    assert unknown["outcome"] == "unknown" and unknown["matchCompleted"] is False

    rb = mod.build_readback(before, after, win)
    assert rb["verified"] is True and rb["terminalOutcome"] is True
    assert rb["deltas"] == {
        "totalFights": 1, "wins": 1, "stars": 1, "score": 0, "weekProgress": 10, "winStreak": 1
    }
    # 没有状态变化时回读不通过
    rb_same = mod.build_readback(before, before, win)
    assert rb_same["verified"] is False
    # 对方离开也要求回读有匹配时间或战绩变化
    rb_left = mod.build_readback(before, after, left)
    assert rb_left["verified"] is True and rb_left["terminalOutcome"] is True
    assert mod.build_readback(before, before, left)["verified"] is False
    print("  ok  匹配/结算归一化、胜负判定与回读校验")


def test_strength_comparison_and_cleanup_status():
    mod = load_mod()
    now = cst_ms(2026, 12, 29, 12, 0, 0)
    state = mod.normalize_read_envelope(envelope(raw_state(st=12), now))
    match_info = mod.normalize_match_event({
        "rn": "高战力对手", "rs": 24, "score": 200, "isk": 0, "lmt": now,
        "p": {"sp": 9324, "cf": {"ps": "1#2#0", "zdl": 379241}},
    })
    comp = mod.build_strength_comparison(state, match_info)
    assert comp["basis"] == "defendFormation"
    assert comp["myStars"] == 12 and comp["rivalStars"] == 24
    assert comp["rankGapStars"] == 12 and comp["rivalHigherRank"] is True
    assert comp["powerGap"] == 379241 - 123456
    assert comp["powerGapPct"] == round((379241 - 123456) * 100.0 / 123456, 1)
    assert comp["speedGap"] == 9324 - 1200
    assert comp["speedGapPct"] == round((9324 - 1200) * 100.0 / 1200, 1)
    assert any("按守阵面板对比，对手战力明显高于" in w for w in comp["warnings"])
    assert any("按守阵面板对比，对手速度明显高于" in w for w in comp["warnings"])
    assert any("按段位面板对比" in w and "越级挑战" in w for w in comp["warnings"])
    assert all("不自动取消匹配" in w for w in comp["warnings"])

    weak_match = mod.normalize_match_event({
        "rn": "低战力对手", "rs": 12, "score": 10, "isk": 0, "lmt": now,
        "p": {"sp": 1200, "cf": {"ps": "1#2#0", "zdl": 123456}},
    })
    assert mod.build_strength_comparison(state, weak_match)["warnings"] == []
    report = mod.build_battle_summary(real_shape_finish_fixture()["br"], my_name="玩家甲")
    actual = mod.build_actual_battle_comparison(state, comp, report)
    assert actual["basis"] == "battleReport" and actual["preMatchBasis"] == "defendFormation"
    assert actual["myPower"] == 366193 and actual["rivalPower"] == 379241
    assert actual["powerGap"] == 379241 - 366193
    assert actual["powerGapPct"] == round((379241 - 366193) * 100.0 / 366193, 1)
    assert actual["speedGap"] == 9324 - 9036
    assert actual["warnings"] == []
    assert "实战面板对比" in mod.format_actual_battle_comparison(actual)
    heavy_report = dict(report, teams=[
        report["teams"][0],
        {**report["teams"][1], "power": 800000, "speed": 15000},
    ])
    actual_warn = mod.build_actual_battle_comparison(state, comp, heavy_report)
    assert any("按结算实战面板对比" in w and "战力明显高于" in w for w in actual_warn["warnings"])
    assert any("按结算实战面板对比" in w and "速度明显高于" in w for w in actual_warn["warnings"])

    assert mod.cleanup_status({}) == "not_needed"
    assert mod.cleanup_status({"canceled": True, "cancelMatch": {"ok": True}}) == "cancel_ok"
    assert mod.cleanup_status({"canceled": True, "cancelMatch": {"ambiguous": True}}) == "cancel_uncertain"
    assert mod.cleanup_status({"canceled": True, "cancelMatch": {"sent": False}}) == "cancel_failed"
    assert mod.cleanup_status({"giveUpSent": True, "giveUp": {"ok": True}}) == "giveup_ok"
    assert mod.cleanup_status({"giveUpSent": True, "giveUp": {"ambiguous": True}}) == "giveup_uncertain"
    assert mod.cleanup_status({"giveUpSent": True, "giveUp": {"definiteFail": True}}) == "giveup_failed"
    print("  ok  对手强度对比告警与清理状态枚举")


def test_js_builders_contract():
    mod = load_mod()
    all_js = {
        "read": mod.build_read_js(),
        "matchStart": mod.build_match_start_js(),
        "matchPoll": mod.build_match_poll_js(),
        "cancel": mod.build_cancel_match_js(),
        "ready": mod.build_ready_start_js(),
        "finishPoll": mod.build_finish_poll_js(),
        "giveUp": mod.build_give_up_js(),
        "cleanup": mod.build_cleanup_js(),
    }
    assert "16_6_0" in all_js["read"] and "sendXtMessage" in all_js["read"]
    assert "DateUtil.getServerTimeInMS" in all_js["read"]
    assert "16_6_5" in all_js["matchStart"] and "16_6_11" in all_js["matchStart"]
    assert "16_6_13" in all_js["matchStart"]
    assert "16_6_11" in all_js["matchPoll"] and "16_6_13" in all_js["matchPoll"]
    assert "16_6_6" in all_js["cancel"]
    ready = all_js["ready"]
    assert "16_6_7" in ready and "getNewChangeSetId" in ready and "to: null" in ready
    assert "16_6_12" in ready and "16_6_13" in ready
    assert "16_6_12" in all_js["finishPoll"] and "16_6_13" in all_js["finishPoll"]
    assert "16_6_14" in all_js["giveUp"]
    assert "removeEventListener" in all_js["cleanup"]
    # 只包装出战流程，不包含自动改守阵/改默认阵等写命令
    joined = "\n".join(all_js.values())
    for forbidden in ("16_6_2", "16_6_3", "16_6_4", "16_6_9", "16_6_30"):
        assert forbidden not in joined, forbidden
    print("  ok  JS 协议构造与不碰守阵/奖励命令")


def run_js_sequence(mod, js_list, scenario):
    """用 Node mock 在同一 window 上顺序执行多段 JS，验证跨调用事件监听。"""
    node_script = r"""
const fs = require('fs');
const scripts = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const sc = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
let state = JSON.parse(JSON.stringify(sc.stateBefore));
const stateAfter = JSON.parse(JSON.stringify(sc.stateAfter));
const listeners = {};
const calls = [];
let ci = 100;
let canceled = false;
let gaveUp = false;
function dispatch(cmd, params) {
  const fns = listeners[cmd] ? Array.from(listeners[cmd]) : [];
  setImmediate(() => fns.forEach((fn) => fn({ params: JSON.parse(JSON.stringify(params)) })));
}
const sock = {
  addEventListener: (cmd, fn) => { (listeners[cmd] = listeners[cmd] || new Set()).add(fn); },
  removeEventListener: (cmd, fn) => { if (listeners[cmd]) listeners[cmd].delete(fn); },
  sendXtMessage: (ext, cmd, payload) => {
    calls.push({ ext, cmd, payload: payload == null ? null : JSON.parse(JSON.stringify(payload)) });
    if (cmd === '16_6_0') {
      dispatch(cmd, state);
    } else if (cmd === '16_6_5') {
      if (sc.matchError) {
        dispatch(cmd, { r: sc.matchError });
        return;
      }
      dispatch(cmd, { r: 1 });
      if (!sc.noMatch) {
        setTimeout(() => dispatch('16_6_11', sc.match), 20);
      }
    } else if (cmd === '16_6_6') {
      canceled = true;
      dispatch(cmd, { r: 1 });
    } else if (cmd === '16_6_7') {
      if (sc.readyError) {
        dispatch(cmd, { r: sc.readyError });
        return;
      }
      dispatch(cmd, { r: 1 });
      setTimeout(() => {
        if (sc.finish) {
          dispatch('16_6_12', sc.finish);
          state = JSON.parse(JSON.stringify(stateAfter));
        }
      }, 20);
    } else if (cmd === '16_6_14') {
      gaveUp = true;
      dispatch(cmd, { r: 1 });
    } else {
      dispatch(cmd, { r: -99 });
    }
  },
};
global.window = { AQLib: {
  ActUtil: { getNewChangeSetId: () => ++ci },
  ExtMap: { getExtNameFromCmd: (c) => c },
  DateUtil: { getServerTimeInMS: () => sc.nowMs },
  SocketClient: { instance: sock },
} };
(async () => {
  const outs = [];
  for (const code of scripts) outs.push(await eval(code));
  console.log(JSON.stringify({ outs, calls, canceled, gaveUp, listeners: Object.keys(listeners).filter((k) => listeners[k].size > 0) }));
})();
"""
    with tempfile.TemporaryDirectory() as td:
        scripts_path = os.path.join(td, "scripts.json")
        scenario_path = os.path.join(td, "scenario.json")
        node_path = os.path.join(td, "mock.js")
        with open(scripts_path, "w", encoding="utf-8") as f:
            json.dump(js_list, f, ensure_ascii=False)
        with open(scenario_path, "w", encoding="utf-8") as f:
            json.dump(scenario, f, ensure_ascii=False)
        with open(node_path, "w", encoding="utf-8") as f:
            f.write(node_script)
        proc = subprocess.run(["node", node_path, scripts_path, scenario_path],
                              capture_output=True, text=True, timeout=20)
        if proc.returncode != 0:
            raise AssertionError(f"node mock failed: {proc.stderr}\n{proc.stdout}")
        return json.loads(proc.stdout.strip())


def test_js_mock_flow():
    mod = load_mod()
    now = cst_ms(2026, 12, 29, 12, 0, 0)
    scenario = {
        "nowMs": now,
        "stateBefore": raw_state(tc=12, wc=7, st=12, wp=30),
        "stateAfter": raw_state(tc=13, wc=8, st=13, wp=40, ws=2, lmt=now),
        "match": {"rn": "对手A", "rs": 14, "score": 88, "isk": 0, "lmt": now,
                  "p": {"sp": 1300, "cf": {"ps": "1#2#0", "zdl": 99999}}},
        "finish": finish_fixture("win"),
    }
    seq = [
        mod.build_read_js(500), mod.build_match_start_js(500), mod.build_match_poll_js(500),
        mod.build_ready_start_js(500), mod.build_finish_poll_js(500), mod.build_read_js(500),
        mod.build_cleanup_js(),
    ]
    out = run_js_sequence(mod, seq, scenario)
    outs = out["outs"]
    assert outs[0]["ok"] is True and outs[0]["resp"]["r"] == 1 and outs[0]["resp"]["tc"] == 12
    assert outs[1]["sent"] is True and outs[1]["ack"]["r"] == 1
    assert outs[2]["state"] == "matched" and outs[2]["match"]["rn"] == "对手A"
    assert outs[3]["sent"] is True and outs[3]["ack"]["r"] == 1
    assert outs[3]["ci"] == 101 and outs[3]["payload"] == {"ci": 101, "to": None}
    assert outs[4]["state"] == "finished" and outs[4]["finish"]["rec"]["as"] == 6
    assert outs[5]["resp"]["tc"] == 13 and outs[5]["resp"]["st"] == 13
    assert outs[6] == {"ok": True}
    assert [c["cmd"] for c in out["calls"]] == ["16_6_0", "16_6_5", "16_6_7", "16_6_0"]
    assert out["calls"][1]["payload"] is None and out["calls"][2]["payload"] == {"ci": 101, "to": None}
    assert out["canceled"] is False and out["gaveUp"] is False
    assert out["listeners"] == []

    # 匹配超时：不匹配时不发送 16_6_6，由脚本在 deadline 后调用 cancel 段
    scenario_to = {
        "nowMs": now, "stateBefore": raw_state(), "stateAfter": raw_state(),
        "noMatch": True, "match": {},
    }
    seq_to = [mod.build_read_js(500), mod.build_match_start_js(500), mod.build_match_poll_js(50),
              mod.build_cancel_match_js(500), mod.build_read_js(500), mod.build_cleanup_js()]
    out_to = run_js_sequence(mod, seq_to, scenario_to)
    assert out_to["outs"][2]["state"] == "waiting"
    assert out_to["outs"][3]["sent"] is True and out_to["outs"][3]["ack"]["r"] == 1
    assert out_to["canceled"] is True
    assert [c["cmd"] for c in out_to["calls"]] == ["16_6_0", "16_6_5", "16_6_6", "16_6_0"]
    assert out_to["listeners"] == []

    # 对方离开：16_6_12 r=-104 原样解析为 opponent_left
    scenario_left = {
        "nowMs": now, "stateBefore": raw_state(lmt=0), "stateAfter": raw_state(lmt=now),
        "match": scenario["match"], "finish": finish_fixture("opponent_left"),
    }
    seq_left = [mod.build_read_js(500), mod.build_match_start_js(500), mod.build_match_poll_js(500),
                mod.build_ready_start_js(500), mod.build_finish_poll_js(500), mod.build_cleanup_js()]
    out_left = run_js_sequence(mod, seq_left, scenario_left)
    fin = out_left["outs"][4]
    assert fin["state"] == "finished" and fin["finish"]["r"] == -104
    assert mod.normalize_finish_event(fin["finish"])["outcome"] == "opponent_left"
    print("  ok  Node mock：匹配→准备→结算、超时取消、对方离开")


def make_fake_client(mod, responses, *, match_poll_default=None, cancel_response=None,
                     give_up_response=None):
    class FakeClient:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            self.evals = []
            self.responses = list(responses)
            self.closed = False
            self.connected = False
            self.match_poll_default = match_poll_default

        def connect(self):
            self.connected = True
            return self

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def eval(self, js):
            self.evals.append(js)
            if "delete window.__aoqiQualifying" in js:
                return {"ok": True}
            if 'const cfg = {"cmd": "16_6_6"' in js:
                return cancel_response or {"sent": True, "ack": {"r": 1}}
            if 'const cfg = {"cmd": "16_6_14"' in js:
                return give_up_response or {"sent": True, "ack": {"r": 1}}
            if "if (ev.cmd === '16_6_11')" in js:
                if self.match_poll_default is not None:
                    return self.match_poll_default
                return self.responses.pop(0)
            if "if (ev.cmd === '16_6_12')" in js:
                return self.responses.pop(0)
            return self.responses.pop(0)

        def close(self):
            self.closed = True

    return FakeClient


def run_main(mod, argv, fake_cls):
    fake_holder = {}
    fake_module = type("FakeApi", (), {})()

    def make_client(**kwargs):
        c = fake_cls(**kwargs)
        fake_holder["client"] = c
        return c

    fake_module.AQLibClient = make_client
    old = mod.load_api_module
    mod.load_api_module = lambda: fake_module
    stdout, stderr = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            rc = mod.main(argv)
    finally:
        mod.load_api_module = old
    return rc, stdout.getvalue(), stderr.getvalue(), fake_holder.get("client")


def test_main_preview_and_gates():
    mod = load_mod()
    now = cst_ms(2026, 12, 29, 12, 0, 0)
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "q.json")
        preview_blog = os.path.join(td, "preview-battle.json")
        fake = make_fake_client(mod, [envelope(raw_state(), now)])
        rc, stdout, stderr, client = run_main(
            mod, ["--out", out, "--battle-log-out", preview_blog], fake
        )
        assert rc == 0 and os.path.isfile(out)
        res = json.load(open(out, encoding="utf-8"))
        assert res["ok"] is True and res["readOnly"] is True and res["writeAttempted"] == 0
        assert res["stateBefore"]["rank"]["name"] == "黄金3"
        assert res["stateBefore"]["defendFormation"]["filledSlots"] == 2
        assert any("仅上阵 2/9 格" in w for w in res["warnings"])
        assert not any("未收到可保存的完整战斗日志" in w for w in res["warnings"])
        assert not os.path.exists(preview_blog)
        assert res["cleanupStatus"] == "not_needed"
        assert "当前可开赛" in stdout and "结果：" in stdout
        assert "守阵=已设置（2/9 格，战力 123456，速度 1200，空位 3,4,5,6,7,8,9）" in stdout
        assert client is not None and client.connected and client.closed
        assert len(client.evals) == 2  # 1 次只读 + cleanup
        assert all("16_6_5" not in js and "16_6_7" not in js for js in client.evals)

        # 冷却中只读预览：显示阻断但不发写请求
        out2 = os.path.join(td, "q2.json")
        fake2 = make_fake_client(mod, [envelope(raw_state(lmt=now - 5000), now)])
        rc, stdout, stderr, client2 = run_main(mod, ["--out", out2], fake2)
        assert rc == 0
        res2 = json.load(open(out2, encoding="utf-8"))
        assert res2["ok"] is True and res2["blockedReasons"]
        assert any("匹配冷却中" in x for x in res2["blockedReasons"])
        assert "当前暂不可开赛" in stdout and "当前可开赛" not in stdout
        assert res2["writeAttempted"] == 0

        # apply 必须带 --user-said，且不得连接客户端
        called = {"n": 0}

        def bad_make(**kwargs):
            called["n"] += 1
            raise AssertionError("不应连接")

        fake_module = type("FakeApi", (), {})()
        fake_module.AQLibClient = bad_make
        old = mod.load_api_module
        mod.load_api_module = lambda: fake_module
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                rc3 = mod.main(["--apply", "--out", os.path.join(td, "q3.json")])
        finally:
            mod.load_api_module = old
        assert rc3 == 2 and called["n"] == 0

        # 预览阻断（未设守阵）时 apply 直接阻断，零写请求
        out4 = os.path.join(td, "q4.json")
        no_def = {"bi": 0, "p": {"sp": 0, "cf": {"ps": "0#0#0#0#0#0#0#0#0", "zdl": 0}}}
        fake4 = make_fake_client(mod, [envelope(raw_state(dinfo=no_def), now)])
        rc, stdout, stderr, client4 = run_main(
            mod, ["--apply", "--user-said", "去打一局排位", "--out", out4], fake4
        )
        assert rc == 0
        res4 = json.load(open(out4, encoding="utf-8"))
        assert res4["ok"] is True and res4["blocked"] is True and res4["applied"] is False
        assert res4["writeAttempted"] == 0
        assert "已阻断" in stdout and "未发送任何写请求" in stdout
        assert len(client4.evals) == 2
        assert all("16_6_5" not in js and "16_6_7" not in js for js in client4.evals)

        # 输出落到仓库内被拒绝
        with contextlib.redirect_stderr(io.StringIO()):
            rc5 = mod.main(["--out", os.path.join(ROOT, "tmp-q.json")])
        assert rc5 == 2

        # 连接失败时不得打印“排位状态：None/当前可开赛”
        class BrokenClient:
            def __init__(self, **kwargs):
                self.connected = False
                self.closed = False

            def connect(self):
                raise RuntimeError("连接 http://127.0.0.1:9333 失败：页面未就绪")

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def eval(self, js):
                return {"ok": True}

            def close(self):
                self.closed = True

        out6 = os.path.join(td, "q6.json")
        rc6, stdout6, stderr6, client6 = run_main(mod, ["--out", out6], BrokenClient)
        assert rc6 == 1
        assert "当前可开赛" not in stdout6 and "排位状态：" not in stdout6
        assert "连接 http://127.0.0.1:9333 失败" in stderr6
        assert "结果：" in stdout6 and client6.closed
    print("  ok  CLI 只读预览、apply 用户原话门禁、阻断零写、连接失败输出与仓库外输出")


def test_main_apply_win_and_ambiguous_ready():
    mod = load_mod()
    now = cst_ms(2026, 12, 29, 12, 0, 0)
    before = envelope(raw_state(tc=12, wc=7, st=12, wp=30), now)
    after = envelope(raw_state(tc=13, wc=8, st=13, wp=40, ws=2, lmt=now), now + 1000)
    match_env = {"sent": True, "ack": {"r": 1}}
    poll_match = {"state": "matched", "match": {
        "rn": "对手A", "rs": 14, "score": 88, "isk": 0, "lmt": now,
        "p": {"sp": 1300, "cf": {"ps": "1#2#0", "zdl": 99999}},
    }}
    ready_env = {"sent": True, "ci": 101, "payload": {"ci": 101, "to": None}, "ack": {"r": 1}}
    poll_finish = {"state": "finished", "finish": finish_fixture("win")}
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "win.json")
        fake = make_fake_client(mod, [before, match_env, poll_match, ready_env, poll_finish, after])
        rc, stdout, stderr, client = run_main(
            mod,
            ["--apply", "--user-said", "去打一局排位", "--out", out,
             "--match-timeout", "2", "--ready-timeout", "2", "--poll-ms", "50"],
            fake,
        )
        assert rc == 0, (rc, stdout, stderr)
        res = json.load(open(out, encoding="utf-8"))
        assert res["ok"] is True and res["applied"] is True and res["matched"] is True
        assert res["outcome"] == "win" and res["matchCompleted"] is True
        assert res["verified"] is True and res["match"]["rivalNick"] == "对手A"
        assert res["finish"]["mySurvivals"] == 6 and res["finish"]["newMyRank"] == 123
        assert res["readback"]["deltas"]["totalFights"] == 1
        assert res["readback"]["deltas"]["wins"] == 1
        assert res["readback"]["deltas"]["stars"] == 1
        assert res["readback"]["deltas"]["weekProgress"] == 10
        assert res["writeAttempted"] == 2 and res["writeOk"] == 2
        assert res["ready"]["ci"] == 101 and res["ready"]["payload"] == {"ci": 101, "to": None}
        assert res["cleanupStatus"] == "not_needed"
        assert res["battleSummary"] is None
        assert "br" not in (res.get("finishWait") or {}).get("finish", {"br": None})
        comparison = res.get("strengthComparison") or {}
        assert comparison.get("powerGap") == 99999 - 123456
        assert comparison.get("speedGap") == 1300 - 1200
        assert "排位单局：ok=True outcome=win" in stdout and "回读变化" in stdout
        assert any("'16_6_7'" in js or "16_6_7" in js for js in client.evals)
        assert all("16_6_3" not in js and "16_6_4" not in js for js in client.evals)

        # 准备回包超时但 16_6_12 已到：回包不确定但由结果事件确认
        out2 = os.path.join(td, "amb.json")
        ready_amb = {"sent": True, "ci": 101, "payload": {"ci": 101, "to": None},
                     "ack": {"__timeout": True}}
        fake2 = make_fake_client(mod, [before, match_env, poll_match, ready_amb, poll_finish, after])
        rc, stdout, stderr, client = run_main(
            mod,
            ["--apply", "--user-said", "去打一局排位", "--out", out2,
             "--match-timeout", "2", "--ready-timeout", "2", "--poll-ms", "50"],
            fake2,
        )
        assert rc == 0, (rc, stdout, stderr)
        res2 = json.load(open(out2, encoding="utf-8"))
        assert res2["ok"] is True and res2["matched"] is True
        assert res2["writeAttempted"] == 2 and res2["writeOk"] == 1
        assert res2["ambiguousWrite"] == 1 and res2["ambiguousConfirmedWrite"] == 1
        assert res2["verifiedByReadback"] is True
        assert any("准备出战回包不确定" in w for w in res2["warnings"])

        # --apply 实际结算但回包缺 br 时只提示一次；预览/未结算不提示
        fx_no_br = finish_fixture("win")
        fx_no_br.pop("br", None)
        out3 = os.path.join(td, "no-br.json")
        blog3 = os.path.join(td, "no-br-battle.json")
        fake3 = make_fake_client(mod, [before, match_env, poll_match, ready_env,
                                       {"state": "finished", "finish": fx_no_br}, after])
        rc, stdout, stderr, client = run_main(
            mod,
            ["--apply", "--user-said", "去打一局排位", "--out", out3, "--battle-log-out", blog3,
             "--match-timeout", "2", "--ready-timeout", "2", "--poll-ms", "50"],
            fake3,
        )
        assert rc == 0, (rc, stdout, stderr)
        res3 = json.load(open(out3, encoding="utf-8"))
        assert res3["ok"] is True and res3["matched"] is True
        assert any("未收到可保存的完整战斗日志 br" in w for w in res3["warnings"])
        assert not os.path.exists(blog3)
        assert stderr.count("未收到可保存的完整战斗日志 br") == 1
    print("  ok  CLI apply 单局胜负流程与不确定回包由结果确认")


def test_real_shape_finish_battle_summary_and_battle_log():
    mod = load_mod()
    fx = real_shape_finish_fixture()
    fin = mod.normalize_finish_event(fx)
    assert fin["outcome"] == "lose" and fin["matchCompleted"] is True
    assert fin["mySurvivals"] == 0 and fin["rivalSurvivals"] == 7
    assert fin["newStar"] is None and fin["newScore"] is None and fin["newMyRank"] is None
    assert "rec" in fin["rawKeys"] and "br" in fin["rawKeys"]
    report = mod.build_battle_summary(fx["br"], my_name="玩家甲")
    assert report["schema"] == "aoqi-battle-report/1"
    assert report["teamCount"] == 2 and report["actionCount"] == 4 and report["turnCount"] == 2
    teams = {t["side"]: t for t in report["teams"]}
    assert teams["me"]["name"] == "玩家甲" and teams["me"]["unitCount"] == 2
    assert teams["me"]["aliveAtEnd"] == 0
    assert teams["rival"]["name"] == "玩家乙" and teams["rival"]["aliveAtEnd"] == 2
    assert report["damageTotal"] == {"me": 3300000, "rival": 7000000}
    top = report["topHits"][0]
    assert top["sourceName"] == "[灵初]对手主力" and top["targetName"] == "[灵初]精灵甲"
    assert top["damage"] == 4000000
    assert report["deathCount"] == 3 and report["reviveCount"] == 1
    assert any(e["unitName"] == "[灵初]对手主力" for e in report["revives"])
    me_units = {u["name"]: u for u in teams["me"]["units"]}
    rival_units = {u["name"]: u for u in teams["rival"]["units"]}
    assert me_units["[灵初]精灵甲"]["damageTaken"] == 4000000
    assert me_units["[灵初]精灵甲"]["deathCount"] == 1
    assert me_units["[灵初]精灵甲"]["deathTurns"] == [1]
    assert me_units["[灵初]精灵甲"]["aliveAtEnd"] is False
    assert me_units["[灵初]精灵乙"]["damageDealt"] == 3300000
    assert me_units["[灵初]精灵乙"]["damageTaken"] == 3000000
    assert me_units["[灵初]精灵乙"]["deathTurns"] == [2]
    assert rival_units["[灵初]对手主力"]["damageDealt"] == 7000000
    assert rival_units["[灵初]对手主力"]["deathCount"] == 1
    assert rival_units["[灵初]对手主力"]["reviveCount"] == 1
    assert rival_units["[灵初]对手主力"]["deathTurns"] == [1]
    assert rival_units["[灵初]对手主力"]["reviveTurns"] == [2]
    assert rival_units["[灵初]对手主力"]["aliveAtEnd"] is True
    assert report["topDamageUnits"][0]["name"] == "[灵初]对手主力"
    assert report["topDamageUnits"][0]["damageDealt"] == 7000000
    assert report["topDamageTakenUnits"][0]["name"] == "[灵初]精灵甲"
    assert report["topDamageTakenUnits"][0]["damageTaken"] == 4000000
    text = mod.format_battle_summary(report)
    assert "战斗摘要" in text and "最高单次" in text and "死亡事件 3" in text
    assert "最高输出单位：[灵初]对手主力" in text and "复活：[灵初]对手主力" in text

    now = cst_ms(2026, 12, 29, 12, 0, 0)
    before = envelope(raw_state(tc=12, wc=7, st=12, wp=30), now)
    after = envelope(raw_state(tc=13, wc=7, st=11, wp=40, ws=0, lmt=now), now + 1000)
    match_env = {"sent": True, "ack": {"r": 1}}
    poll_match = {"state": "matched", "match": {
        "rn": "玩家乙", "rs": 24, "score": 200, "isk": 0, "lmt": now,
        "p": {"sp": 9324, "cf": {"ps": "1#2#0", "zdl": 379241}},
    }}
    ready_env = {"sent": True, "ci": 101, "payload": {"ci": 101, "to": None}, "ack": {"r": 1}}
    poll_finish = {"state": "finished", "finish": fx}
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "real.json")
        blog = os.path.join(td, "battle-log.json")
        fake = make_fake_client(mod, [before, match_env, poll_match, ready_env, poll_finish, after])
        rc, stdout, stderr, client = run_main(
            mod,
            ["--apply", "--user-said", "去打一局排位", "--out", out, "--battle-log-out", blog,
             "--match-timeout", "2", "--ready-timeout", "2", "--poll-ms", "50"],
            fake,
        )
        assert rc == 0, (rc, stdout, stderr)
        res = json.load(open(out, encoding="utf-8"))
        assert res["ok"] is True and res["outcome"] == "lose" and res["verified"] is True
        assert res["battleSummary"]["damageTotal"] == {"me": 3300000, "rival": 7000000}
        assert "br" not in res["finishWait"]["finish"]
        assert res["battleLogPath"] == blog and os.path.isfile(blog)
        saved = json.load(open(blog, encoding="utf-8"))
        assert saved["schema"] == "aoqi-qualifying-battle-log/1"
        assert saved["battleId"] == 45328866430
        assert saved["br"]["or"]["team"][0]["players"][0]["nn"] == "玩家甲"
        assert any("按守阵面板对比" in w and "战力明显高于" in w for w in res["warnings"])
        actual = res["actualBattleComparison"]
        assert actual["basis"] == "battleReport" and actual["myPower"] == 366193
        assert actual["rivalPower"] == 379241 and actual["warnings"] == []
        assert res["summary"]["actualBattleComparison"]["myPower"] == 366193
        assert "战斗摘要" in stdout and "最高单次" in stdout and "实战面板对比" in stdout
        assert stdout.count("战斗摘要：") == 1
        assert stdout.count("实战面板对比：") == 1
        for warning in res["warnings"]:
            assert stderr.count(warning) == 1, (warning, stderr)
        # --battle-log-out 不允许写进仓库、与 --out 同路径或覆盖已有文件
        with contextlib.redirect_stderr(io.StringIO()):
            rc_bad = mod.main([
                "--out", out, "--battle-log-out", os.path.join(ROOT, "tmp-battle-log.json")
            ])
        assert rc_bad == 2
        with contextlib.redirect_stderr(io.StringIO()):
            rc_same = mod.main(["--out", out, "--battle-log-out", out])
        assert rc_same == 2
        existing_blog = os.path.join(td, "existing-battle.json")
        with open(existing_blog, "w", encoding="utf-8") as f:
            json.dump({"keep": True}, f)
        out_existing = os.path.join(td, "out-existing.json")
        with contextlib.redirect_stderr(io.StringIO()):
            rc_existing = mod.main(["--out", out_existing, "--battle-log-out", existing_blog])
        assert rc_existing == 2 and not os.path.exists(out_existing)
        assert json.load(open(existing_blog, encoding="utf-8")) == {"keep": True}
    print("  ok  真实形状 16_6_12 脱敏夹具、战斗摘要、实战对比与 --battle-log-out 剥离")


def test_battle_log_write_failure_keeps_main_result():
    mod = load_mod()
    now = cst_ms(2026, 12, 29, 12, 0, 0)
    before = envelope(raw_state(tc=12, wc=7, st=12, wp=30), now)
    after = envelope(raw_state(tc=13, wc=7, st=11, wp=40, ws=0, lmt=now), now + 1000)
    match_env = {"sent": True, "ack": {"r": 1}}
    poll_match = {"state": "matched", "match": {
        "rn": "玩家乙", "rs": 24, "score": 200, "isk": 0, "lmt": now,
        "p": {"sp": 9324, "cf": {"ps": "1#2#0", "zdl": 379241}},
    }}
    ready_env = {"sent": True, "ci": 101, "payload": {"ci": 101, "to": None}, "ack": {"r": 1}}
    poll_finish = {"state": "finished", "finish": real_shape_finish_fixture()}
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "res.json")
        blog = os.path.join(td, "fail-battle.json")
        fake = make_fake_client(mod, [before, match_env, poll_match, ready_env, poll_finish, after])
        old_write = mod.WRITE_UTILS.atomic_write_json

        def failing_write(path, payload, **kwargs):
            if os.path.realpath(path) == os.path.realpath(blog):
                raise OSError("disk full")
            return old_write(path, payload, **kwargs)

        mod.WRITE_UTILS.atomic_write_json = failing_write
        try:
            rc, stdout, stderr, client = run_main(
                mod,
                ["--apply", "--user-said", "去打一局排位", "--out", out, "--battle-log-out", blog,
                 "--match-timeout", "2", "--ready-timeout", "2", "--poll-ms", "50"],
                fake,
            )
        finally:
            mod.WRITE_UTILS.atomic_write_json = old_write
        assert rc == 0, (rc, stdout, stderr)
        res = json.load(open(out, encoding="utf-8"))
        assert res["ok"] is True and res["battleLogPath"] is None
        assert res["battleSummary"]["damageTotal"] == {"me": 3300000, "rival": 7000000}
        assert any("写入 --battle-log-out 失败" in w and "disk full" in w for w in res["warnings"])
        assert not os.path.exists(blog)
    print("  ok  --battle-log-out 写入失败记 warning 且主结果仍落盘")


def test_give_up_ambiguous_cleanup_status():
    mod = load_mod()
    now = cst_ms(2026, 12, 29, 12, 0, 0)
    before = envelope(raw_state(), now)
    after = envelope(raw_state(lmt=now), now + 1000)
    match_env = {"sent": True, "ack": {"r": 1}}
    poll_match = {"state": "matched", "match": {
        "rn": "对手C", "rs": 0, "score": 0, "isk": 0, "lmt": now,
        "p": {"sp": 1000, "cf": {"ps": "1#2#0", "zdl": 10000}},
    }}
    ready_env = {"sent": True, "ci": 101, "payload": {"ci": 101, "to": None}, "ack": {"r": -106}}
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "giveup-amb.json")
        fake = make_fake_client(
            mod, [before, match_env, poll_match, ready_env, after],
            give_up_response={"sent": True, "ack": {"__timeout": True}},
        )
        rc, stdout, stderr, client = run_main(
            mod,
            ["--apply", "--user-said", "去打一局排位", "--out", out,
             "--match-timeout", "2", "--ready-timeout", "2", "--poll-ms", "50"],
            fake,
        )
        assert rc == 1
        res = json.load(open(out, encoding="utf-8"))
        assert res["giveUp"]["ambiguous"] is True
        assert res["cleanupStatus"] == "giveup_uncertain"
        assert any("认输清理回包不确定" in w for w in res["warnings"])
    print("  ok  CLI 认输清理不确定回包告警与 cleanupStatus=giveup_uncertain")


def test_main_match_timeout_cancel_and_opponent_left():
    mod = load_mod()
    now = cst_ms(2026, 12, 29, 12, 0, 0)
    before = envelope(raw_state(), now)
    after = envelope(raw_state(lmt=now + 1000), now + 2000)
    match_env = {"sent": True, "ack": {"r": 1}}
    with tempfile.TemporaryDirectory() as td:
        # 匹配一直 waiting，超时后自动 16_6_6 取消，只读回读 lmt 变化
        out = os.path.join(td, "timeout.json")
        cancel_env = {"sent": True, "ack": {"r": 1}}
        fake = make_fake_client(
            mod, [before, match_env, after], match_poll_default={"state": "waiting"},
            cancel_response=cancel_env,
        )
        rc, stdout, stderr, client = run_main(
            mod,
            ["--apply", "--user-said", "去打一局排位", "--out", out,
             "--match-timeout", "1", "--ready-timeout", "1", "--poll-ms", "20"],
            fake,
        )
        assert rc == 0, (rc, stdout, stderr)
        res = json.load(open(out, encoding="utf-8"))
        assert res["ok"] is True and res["matched"] is False and res["matchCompleted"] is False
        assert res["outcome"] == "match_timeout" and res["canceled"] is True
        assert res["cancelMatch"]["ok"] is True
        assert res["cleanupStatus"] == "cancel_ok"
        assert res["writeAttempted"] == 2  # match + cancel
        assert any("自动取消匹配" in w for w in res["warnings"])
        assert any('const cfg = {"cmd": "16_6_6"' in js for js in client.evals)
        assert "已发送匹配请求" in stdout

        # 对方离开：16_6_12 r=-104，不计胜负但读取回读确认
        before_left = envelope(raw_state(lmt=0), now)
        after_left = envelope(raw_state(lmt=now), now + 1000)
        poll_match = {"state": "matched", "match": {
            "rn": "对手B", "rs": 0, "score": 0, "isk": 0, "lmt": now,
            "p": {"sp": 1000, "cf": {"ps": "1#2#0", "zdl": 10000}},
        }}
        ready_env = {"sent": True, "ci": 101, "payload": {"ci": 101, "to": None}, "ack": {"r": 1}}
        poll_left = {"state": "finished", "finish": finish_fixture("opponent_left")}
        out2 = os.path.join(td, "left.json")
        fake2 = make_fake_client(mod, [before_left, match_env, poll_match, ready_env, poll_left, after_left])
        rc, stdout, stderr, client = run_main(
            mod,
            ["--apply", "--user-said", "去打一局排位", "--out", out2,
             "--match-timeout", "2", "--ready-timeout", "2", "--poll-ms", "50"],
            fake2,
        )
        assert rc == 0, (rc, stdout, stderr)
        res2 = json.load(open(out2, encoding="utf-8"))
        assert res2["ok"] is True and res2["matched"] is True
        assert res2["outcome"] == "opponent_left" and res2["matchCompleted"] is False
        assert res2["verified"] is True
        assert any("对方已离开" in w for w in res2["warnings"])
    print("  ok  CLI 匹配超时自动取消与对方离开结算")


def test_ready_failure_gives_up():
    mod = load_mod()
    now = cst_ms(2026, 12, 29, 12, 0, 0)
    before = envelope(raw_state(), now)
    after = envelope(raw_state(lmt=now), now + 1000)
    match_env = {"sent": True, "ack": {"r": 1}}
    poll_match = {"state": "matched", "match": {
        "rn": "对手C", "rs": 0, "score": 0, "isk": 0, "lmt": now,
        "p": {"sp": 1000, "cf": {"ps": "1#2#0", "zdl": 10000}},
    }}
    ready_env = {"sent": True, "ci": 101, "payload": {"ci": 101, "to": None}, "ack": {"r": -106}}
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "readyfail.json")
        fake = make_fake_client(mod, [before, match_env, poll_match, ready_env, after])
        rc, stdout, stderr, client = run_main(
            mod,
            ["--apply", "--user-said", "去打一局排位", "--out", out,
             "--match-timeout", "2", "--ready-timeout", "2", "--poll-ms", "50"],
            fake,
        )
        assert rc == 1
        res = json.load(open(out, encoding="utf-8"))
        assert res["ok"] is False and res["outcome"] == "ready_failed"
        assert res["giveUpSent"] is True and res["giveUp"]["sent"] is True
        assert res["cleanupStatus"] == "giveup_ok"
        assert any("设置阵型失败" in e for e in res["errors"])
        assert any('const cfg = {"cmd": "16_6_14"' in js for js in client.evals)
    print("  ok  CLI 准备失败发送 16_6_14 清理并报错")


if __name__ == "__main__":
    test_state_normalization_and_plan()
    test_match_finish_normalization_and_readback()
    test_strength_comparison_and_cleanup_status()
    test_js_builders_contract()
    test_js_mock_flow()
    test_main_preview_and_gates()
    test_main_apply_win_and_ambiguous_ready()
    test_real_shape_finish_battle_summary_and_battle_log()
    test_battle_log_write_failure_keeps_main_result()
    test_give_up_ambiguous_cleanup_status()
    test_main_match_timeout_cancel_and_opponent_left()
    test_ready_failure_gives_up()
    print("ALL PASS")