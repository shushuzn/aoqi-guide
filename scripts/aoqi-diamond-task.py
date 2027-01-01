#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""月福利中心日/周钻石任务与日常任务活动接口包装。

协议来源（H5 客户端 `dailytaskservice.js` / 各活动脚本）：
- 日/周任务状态 `TimelinessActExtension` `1008_20170623_dt_0`，字段：
  `av/wav` 日/周活跃度，`bi/wbi` 活跃奖励已领状态（5 档），`ti/wti` 日/周任务进度，
  `wdti` 周任务的今日进度（受每日上限约束）。
- 活跃奖励 `1008_20170623_dt_1 {ci, bi}` / `1008_20170623_dt_2 {ci, bi}`；
  `ci` 由 `AQLib.ActUtil.getNewChangeSetId()` 生成；回包 `ids` 为本次服务端
  标记已领的全部档位索引（发送一次可一次领取当前全部可领档位），客户端按
  `ids` 逐项写入 `bi/wbi`。
- 日常任务补齐动作：
  联盟签到 `LeagueExtension 1015_1_1/1015_1_2`；
  领取红钻 `RobotAssistExtension 88_66_2_0/88_66_2_3`；
  源兽之门 `PJXExtension 2_36_1/2_36_8`（百星/VIP 一键完成，`ci` 取
  `AmountUpdateService.getServerMaterialKey()`）；
  采摘缤纷树 `TimelinessActExtension 1008_20190531_gbt_1/1008_20190531_gbt_6`；
  星轮探险 `TimelinessActExtension 1008_20220603_swa_0_0/1008_20220603_swa_0_1`；
  灵骑破封 `129_0/129_0_0/129_0_1`；
  农场收获 `1008_20260522_nf_0/nf_2/nf_3`。

行为：默认只读；`--apply --user-said <原话>` 还需 `--task <任务契约>` 通过
`aoqi-op-guard.py check/step` 后才发送写请求；写后重读校验，结果只写仓库外 JSON。
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
import subprocess
import sys
import time
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_diamond_task", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
REPO = os.path.realpath(os.path.join(HERE, ".."))
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-diamond-task.json")
GUARD = os.path.join(HERE, "aoqi-op-guard.py")

TASK_EXT = "TimelinessActExtension"
PJX_EXT = "PJXExtension"
LEAGUE_EXT = "LeagueExtension"
DAY_THRESHOLDS = [10, 20, 30, 60, 100]
WEEK_THRESHOLDS = [150, 300, 600, 900, 1200]
DAY_TASK_IDS = [1, 2, 4, 6, 7, 12, 19, 21, 22, 24, 30]
WEEK_TASK_IDS = [1, 2, 4, 6, 7, 8, 12, 21, 22, 24, 30, 38, 39]
TASK_META = {
    1: {"name": "猎取星神", "day": 1, "dayActive": 15, "week": 15, "weekDailyMax": 3, "weekActive": 15},
    2: {"name": "农场收获", "day": 1, "dayActive": 15, "week": 6, "weekDailyMax": 2, "weekActive": 32},
    4: {"name": "采摘缤纷树", "day": 1, "dayActive": 15, "week": 13, "weekDailyMax": None, "weekActive": 15},
    6: {"name": "竞技场", "day": 1, "dayActive": 20, "week": 32, "weekDailyMax": 8, "weekActive": 15},
    7: {"name": "源兽之门", "day": 1, "dayActive": 15, "week": 13, "weekDailyMax": None, "weekActive": 15},
    8: {"name": "在线奖励", "day": 0, "dayActive": 0, "week": 5, "weekDailyMax": None, "weekActive": 15},
    12: {"name": "参与灵骑破封", "day": 1, "dayActive": 5, "week": 90, "weekDailyMax": 30, "weekActive": 4},
    19: {"name": "领取红钻", "day": 1, "dayActive": 15, "week": 0, "weekDailyMax": 0, "weekActive": 0},
    21: {"name": "联盟签到", "day": 1, "dayActive": 10, "week": 7, "weekDailyMax": 1, "weekActive": 15},
    22: {"name": "参与排位赛", "day": 1, "dayActive": 15, "week": 15, "weekDailyMax": None, "weekActive": 15},
    24: {"name": "每日签到", "day": 1, "dayActive": 15, "week": 7, "weekDailyMax": 1, "weekActive": 15},
    30: {"name": "参与星轮探险", "day": 1, "dayActive": 15, "week": 10, "weekDailyMax": None, "weekActive": 15},
    38: {"name": "vip周签到", "day": 0, "dayActive": 0, "week": 1, "weekDailyMax": 1, "weekActive": 15},
    39: {"name": "抵御入侵领奖", "day": 0, "dayActive": 0, "week": 8, "weekDailyMax": None, "weekActive": 15},
}
ACTION_META = {
    "league-sign": {"name": "联盟签到", "surface": "日钻石任务：联盟签到", "taskId": 21},
    "redbank": {"name": "领取红钻", "surface": "日钻石任务：领取红钻", "taskId": 19},
    "source-gate": {"name": "源兽之门", "surface": "日钻石任务：源兽之门", "taskId": 7},
    "goldbean": {"name": "采摘缤纷树", "surface": "日钻石任务：采摘缤纷树", "taskId": 4},
    "starwheel": {"name": "参与星轮探险", "surface": "日钻石任务：参与星轮探险", "taskId": 30},
    "ride": {"name": "参与灵骑破封", "surface": "日钻石任务：参与灵骑破封", "taskId": 12},
    "farm-harvest": {"name": "农场收获", "surface": "日钻石任务：农场收获", "taskId": 2},
}


def load_api_module() -> Any:
    path = os.path.join(HERE, "aoqi-api.py")
    spec = importlib.util.spec_from_file_location("aoqi_api_for_diamond_task", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _as_int(value: Any) -> int | None:
    if value is None or value == "" or isinstance(value, bool):
        return None
    try:
        return int(value)
    except Exception:
        return None


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    return str(value).strip().lower() in ("1", "true", "yes")


def build_read_js(ext: str, cmd: str, payload: dict[str, Any] | None = None,
                  wait_ms: int = 8000) -> str:
    cfg = {"ext": ext, "cmd": cmd, "payload": payload or {}, "waitMs": max(1000, int(wait_ms))}
    return r"""(() => new Promise((resolve) => {
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) { resolve({ __error: 'SocketClient 未就绪' }); return; }
  const cfg = __CONFIG__;
  let done = false;
  const finish = (v) => {
    if (done) return;
    done = true;
    try { sock.removeEventListener(cfg.cmd, on); } catch (e) {}
    clearTimeout(timer);
    resolve(v);
  };
  const on = (e) => finish((e && e.params) ? e.params : (e || {}));
  const timer = setTimeout(() => finish({ __timeout: true }), cfg.waitMs);
  try {
    let ext = cfg.ext;
    if (!ext && A.ExtMap && typeof A.ExtMap.getExtNameFromCmd === 'function') {
      ext = A.ExtMap.getExtNameFromCmd(cfg.cmd);
    }
    if (!ext) { finish({ __error: '无法解析扩展名：' + cfg.cmd }); return; }
    sock.addEventListener(cfg.cmd, on);
    sock.sendXtMessage(ext, cfg.cmd, cfg.payload);
  } catch (err) {
    finish({ __error: String((err && err.message) || err) });
  }
}))()""".replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False))


def build_xt_js(ext: str, cmd: str, payload: dict[str, Any] | None = None,
                wait_ms: int = 8000, ci_mode: str | None = None) -> str:
    cfg = {
        "ext": ext, "cmd": cmd, "payload": payload or {},
        "waitMs": max(1000, int(wait_ms)), "ciMode": ci_mode or "",
    }
    return r"""(() => new Promise((resolve) => {
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) { resolve({ __error: 'SocketClient 未就绪' }); return; }
  const cfg = __CONFIG__;
  const payload = Object.assign({}, cfg.payload);
  try {
    if (cfg.ciMode === 'act') {
      if (!A.ActUtil || typeof A.ActUtil.getNewChangeSetId !== 'function') {
        throw new Error('AQLib.ActUtil.getNewChangeSetId 不可用');
      }
      payload.ci = A.ActUtil.getNewChangeSetId();
    } else if (cfg.ciMode === 'amount') {
      const SC = A.ServiceContainer;
      const aus = SC && typeof SC.getService === 'function' ? SC.getService('AmountUpdateService') : null;
      if (!aus || typeof aus.getServerMaterialKey !== 'function') {
        throw new Error('AmountUpdateService.getServerMaterialKey 不可用');
      }
      payload.ci = aus.getServerMaterialKey();
    }
  } catch (e) {
    resolve({ __error: String((e && e.message) || e) });
    return;
  }
  let done = false;
  const finish = (v) => {
    if (done) return;
    done = true;
    try { sock.removeEventListener(cfg.cmd, on); } catch (e) {}
    clearTimeout(timer);
    resolve(v);
  };
  const on = (e) => finish((e && e.params) ? e.params : (e || {}));
  const timer = setTimeout(() => finish({ __timeout: true }), cfg.waitMs);
  try {
    let ext = cfg.ext;
    if (!ext && A.ExtMap && typeof A.ExtMap.getExtNameFromCmd === 'function') {
      ext = A.ExtMap.getExtNameFromCmd(cfg.cmd);
    }
    if (!ext) { finish({ __error: '无法解析扩展名：' + cfg.cmd }); return; }
    sock.addEventListener(cfg.cmd, on);
    sock.sendXtMessage(ext, cfg.cmd, payload);
  } catch (err) {
    finish({ __error: String((err && err.message) || err) });
  }
}))()""".replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False))


def read_xt(client: Any, ext: str, cmd: str, payload: dict[str, Any] | None = None,
            wait_ms: int = 8000) -> dict[str, Any]:
    raw = client.eval(build_read_js(ext, cmd, payload, wait_ms))
    if not isinstance(raw, dict):
        raise RuntimeError(f"{cmd} 回包不是对象")
    if raw.get("__timeout"):
        raise RuntimeError(f"等待 {cmd} 回包超时")
    if raw.get("__error"):
        raise RuntimeError(f"{cmd} 调用失败：{raw['__error']}")
    if "$" in raw and not WRITE_UTILS.is_nonfatal_dollar(raw.get("$")):
        raise RuntimeError(f"{cmd} 服务端异常 $={raw['$']}")
    return raw


def send_xt(client: Any, ext: str, cmd: str, payload: dict[str, Any] | None = None,
            wait_ms: int = 8000, ci_mode: str | None = None) -> dict[str, Any]:
    raw = client.eval(build_xt_js(ext, cmd, payload, wait_ms, ci_mode))
    return raw if isinstance(raw, dict) else {"__error": "回包不是对象"}


def normalize_task_state(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise RuntimeError("dt_0 回包不是对象")
    if raw.get("__timeout"):
        raise RuntimeError("等待 1008_20170623_dt_0 回包超时")
    if raw.get("__error"):
        raise RuntimeError(f"读取日/周任务状态失败：{raw['__error']}")
    if "$" in raw and not WRITE_UTILS.is_nonfatal_dollar(raw.get("$")):
        raise RuntimeError(f"读取日/周任务状态服务端异常：$={raw['$']}")
    av, wav = _as_int(raw.get("av")), _as_int(raw.get("wav"))
    if av is None or av < 0 or wav is None or wav < 0:
        raise RuntimeError(f"活跃度字段无效：av={raw.get('av')!r} wav={raw.get('wav')!r}")
    bi_raw, wbi_raw = raw.get("bi"), raw.get("wbi")
    if not isinstance(bi_raw, list) or len(bi_raw) != 5:
        raise RuntimeError("bi 字段必须为长度 5 的数组")
    if not isinstance(wbi_raw, list) or len(wbi_raw) != 5:
        raise RuntimeError("wbi 字段必须为长度 5 的数组")
    bi = [_as_bool(x) for x in bi_raw]
    wbi = [_as_bool(x) for x in wbi_raw]
    ti_raw, wti_raw, wdti_raw = raw.get("ti"), raw.get("wti"), raw.get("wdti")
    if not isinstance(ti_raw, list) or len(ti_raw) != len(DAY_TASK_IDS):
        raise RuntimeError("ti 字段长度与日任务配置不一致")
    if not isinstance(wti_raw, list) or len(wti_raw) != len(WEEK_TASK_IDS):
        raise RuntimeError("wti 字段长度与周任务配置不一致")
    if not isinstance(wdti_raw, list) or len(wdti_raw) != len(WEEK_TASK_IDS):
        raise RuntimeError("wdti 字段长度与周任务配置不一致")
    ti = [_as_int(x) for x in ti_raw]
    wti = [_as_int(x) for x in wti_raw]
    wdti = [_as_int(x) for x in wdti_raw]
    if any(x is None or x < 0 for x in ti + wti + wdti):
        raise RuntimeError("任务进度字段包含非法值")
    daily_tasks = []
    for idx, tid in enumerate(DAY_TASK_IDS):
        meta = TASK_META[tid]
        target = int(meta["day"])
        daily_tasks.append({
            "id": tid, "name": meta["name"], "progress": ti[idx], "target": target,
            "finished": ti[idx] >= target, "active": int(meta["dayActive"]),
        })
    weekly_tasks = []
    for idx, tid in enumerate(WEEK_TASK_IDS):
        meta = TASK_META[tid]
        target = int(meta["week"])
        cap = meta["weekDailyMax"]
        weekly_tasks.append({
            "id": tid, "name": meta["name"], "progress": wti[idx], "target": target,
            "finished": wti[idx] >= target,
            "dailyProgress": wdti[idx],
            "dailyMax": cap,
            "dailyCapped": cap is not None and wdti[idx] >= cap,
            "active": int(meta["weekActive"]),
        })
    claimable_daily = [
        {"index": i, "threshold": DAY_THRESHOLDS[i]} for i in range(5)
        if av >= DAY_THRESHOLDS[i] and not bi[i]
    ]
    claimable_weekly = [
        {"index": i, "threshold": WEEK_THRESHOLDS[i]} for i in range(5)
        if wav >= WEEK_THRESHOLDS[i] and not wbi[i]
    ]
    return {
        "dailyActive": av, "weeklyActive": wav,
        "dailyPrizeStates": bi, "weeklyPrizeStates": wbi,
        "dailyTaskValues": ti, "weeklyTaskValues": wti, "weeklyDailyTaskValues": wdti,
        "dailyTasks": daily_tasks, "weeklyTasks": weekly_tasks,
        "claimableDaily": claimable_daily, "claimableWeekly": claimable_weekly,
    }


def summarize_task_state(state: dict[str, Any]) -> dict[str, Any]:
    return {
        "dailyActive": state["dailyActive"],
        "weeklyActive": state["weeklyActive"],
        "claimableDaily": state["claimableDaily"],
        "claimableWeekly": state["claimableWeekly"],
        "unfinishedDaily": [
            {"id": t["id"], "name": t["name"], "progress": t["progress"], "target": t["target"]}
            for t in state["dailyTasks"] if not t["finished"]
        ],
        "unfinishedWeekly": [
            {"id": t["id"], "name": t["name"], "progress": t["progress"], "target": t["target"],
             "dailyProgress": t["dailyProgress"], "dailyMax": t["dailyMax"], "dailyCapped": t["dailyCapped"]}
            for t in state["weeklyTasks"] if not t["finished"]
        ],
        "finishedDailyCount": sum(1 for t in state["dailyTasks"] if t["finished"]),
        "finishedWeeklyCount": sum(1 for t in state["weeklyTasks"] if t["finished"]),
    }


def read_task_state(client: Any, wait_ms: int = 8000) -> dict[str, Any]:
    raw = read_xt(client, TASK_EXT, "1008_20170623_dt_0", None, wait_ms)
    return normalize_task_state(raw)


def make_claim_plan(state: dict[str, Any], side: str) -> dict[str, Any]:
    targets = []
    if side in ("daily", "both"):
        for item in state["claimableDaily"]:
            targets.append({
                "side": "daily", "index": item["index"], "threshold": item["threshold"],
                "cmd": "1008_20170623_dt_1", "surface": "日钻石任务：活跃奖励",
            })
    if side in ("weekly", "both"):
        for item in state["claimableWeekly"]:
            targets.append({
                "side": "weekly", "index": item["index"], "threshold": item["threshold"],
                "cmd": "1008_20170623_dt_2", "surface": "周钻石任务：活跃奖励",
            })
    return {
        "op": "claim-active", "side": side, "targets": targets,
        "allowed": bool(targets),
        "blockedReasons": [] if targets else ["没有可领取的日/周活跃奖励"],
    }


def _action_request(ext: str, cmd: str, payload: dict[str, Any] | None = None,
                    ci_mode: str | None = None) -> dict[str, Any]:
    return {"type": "xt", "ext": ext, "cmd": cmd, "payload": payload or {}, "ciMode": ci_mode}


def read_action_state(client: Any, action: str, wait_ms: int = 8000) -> dict[str, Any]:
    if action == "league-sign":
        raw = read_xt(client, LEAGUE_EXT, "1015_1_1", None, wait_ms)
        if "ihs" not in raw:
            raise RuntimeError("联盟签到回包缺少 ihs")
        wsc = _as_int(raw.get("wsc"))
        if wsc is None:
            raise RuntimeError(f"联盟签到回包 wsc 无效：{raw.get('wsc')!r}")
        return {"raw": raw, "signed": _as_bool(raw.get("ihs")), "weekSign": wsc}
    if action == "redbank":
        raw = read_xt(client, "", "88_66_2_0", None, wait_ms)
        if "is" not in raw:
            raise RuntimeError("红钻银行回包缺少 is")
        return {"raw": raw, "signed": _as_bool(raw.get("is"))}
    if action == "source-gate":
        raw = read_xt(client, PJX_EXT, "2_36_1", None, wait_ms)
        t, cclt = _as_int(raw.get("t")), _as_int(raw.get("cclt"))
        if t is None or cclt is None:
            raise RuntimeError(f"源兽之门回包字段无效：t={raw.get('t')!r} cclt={raw.get('cclt')!r}")
        return {"raw": raw, "remain": t, "playTimes": cclt}
    if action == "goldbean":
        raw = read_xt(client, TASK_EXT, "1008_20190531_gbt_1", None, wait_ms)
        ti, wp, cd = _as_int(raw.get("ti")), _as_int(raw.get("wp")), _as_int(raw.get("cd"))
        if ti is None or wp is None or cd is None:
            raise RuntimeError(f"金豆树回包字段无效：ti={raw.get('ti')!r} wp={raw.get('wp')!r} cd={raw.get('cd')!r}")
        return {"raw": raw, "leftTimes": ti, "weeklyCompleted": wp, "inPool": cd > 0}
    if action == "starwheel":
        raw = read_xt(client, "", "1008_20220603_swa_0_0", None, wait_ms)
        ti, wgt = _as_int(raw.get("ti")), _as_int(raw.get("wgt"))
        if ti is None or wgt is None:
            raise RuntimeError(f"星轮探险回包字段无效：ti={raw.get('ti')!r} wgt={raw.get('wgt')!r}")
        return {"raw": raw, "leftTimes": ti, "weekPlayed": wgt}
    if action == "ride":
        info = read_xt(client, "", "129_0", None, wait_ms)
        seal = read_xt(client, "", "129_0_0", None, wait_ms)
        uc = info.get("uc")
        if not isinstance(uc, list):
            raise RuntimeError("灵骑材料回包缺少 uc 数组")
        counts: dict[int, int] = {}
        for item in uc:
            if not isinstance(item, dict):
                continue
            mid, n = _as_int(item.get("i")), _as_int(item.get("n"))
            if mid is not None and n is not None:
                counts[mid] = n
        lst, st = _as_int(seal.get("lst")), _as_int(seal.get("st"))
        if lst is None or st is None:
            raise RuntimeError(f"灵骑解封次数回包无效：lst={seal.get('lst')!r} st={seal.get('st')!r}")
        return {"raw": info, "seal": seal, "counts": counts, "remainChance": lst, "usedChance": st}
    if action == "farm-harvest":
        raw = read_xt(client, "", "1008_20260522_nf_0", None, wait_ms)
        fds, fus = raw.get("fds"), raw.get("fus")
        if not isinstance(fds, list) or not isinstance(fus, list) or len(fds) != len(fus):
            raise RuntimeError("农场回包 fds/fus 结构无效")
        return {
            "raw": raw, "farmLevels": [_as_int(x) for x in fds],
            "picked": [_as_bool(x) for x in fus],
            "weekPickTimes": _as_int(raw.get("wp")) or 0,
        }
    raise ValueError(f"未知任务动作：{action}")


def _choose_ride_material(state: dict[str, Any], material_id: int | None) -> int | None:
    if material_id is not None:
        return material_id if state["counts"].get(material_id, 0) > 0 else None
    positive = [(mid, n) for mid, n in state["counts"].items() if n > 0]
    if not positive:
        return None
    positive.sort(key=lambda item: (-item[1], item[0]))
    return positive[0][0]


def make_action_plan(action: str, state: dict[str, Any],
                     material_id: int | None = None) -> dict[str, Any]:
    name = ACTION_META[action]["name"]
    plan: dict[str, Any] = {"action": action, "name": name, "allowed": False,
                            "blockedReasons": [], "requests": [], "preview": {}}
    if action == "league-sign":
        plan["preview"] = {"signed": state["signed"], "weekSign": state["weekSign"]}
        if state["signed"]:
            plan["blockedReasons"].append("今日联盟已签到")
        else:
            plan["requests"] = [_action_request(LEAGUE_EXT, "1015_1_2", {}, "act")]
    elif action == "redbank":
        plan["preview"] = {"signed": state["signed"]}
        if state["signed"]:
            plan["blockedReasons"].append("今日红钻银行已签到")
        else:
            plan["requests"] = [_action_request("", "88_66_2_3", {}, "act")]
    elif action == "source-gate":
        plan["preview"] = {"remain": state["remain"], "playTimes": state["playTimes"]}
        if state["remain"] <= 0:
            plan["blockedReasons"].append("今日源兽之门剩余次数为 0")
        else:
            plan["requests"] = [_action_request(PJX_EXT, "2_36_8", {}, "amount")]
    elif action == "goldbean":
        plan["preview"] = {"leftTimes": state["leftTimes"], "weeklyCompleted": state["weeklyCompleted"],
                           "inPool": state["inPool"]}
        if state["leftTimes"] <= 0:
            plan["blockedReasons"].append("今日采摘次数为 0")
        elif state["inPool"]:
            plan["blockedReasons"].append("当前仍在采摘池中，等待本轮结算后再一键采摘")
        else:
            plan["requests"] = [_action_request(TASK_EXT, "1008_20190531_gbt_6", {}, "act")]
    elif action == "starwheel":
        plan["preview"] = {"leftTimes": state["leftTimes"], "weekPlayed": state["weekPlayed"]}
        if state["leftTimes"] <= 0:
            plan["blockedReasons"].append("今日星轮探险剩余次数为 0")
        else:
            plan["requests"] = [_action_request("", "1008_20220603_swa_0_1", {}, "act")]
    elif action == "ride":
        mid = _choose_ride_material(state, material_id)
        plan["preview"] = {"remainChance": state["remainChance"], "usedChance": state["usedChance"],
                           "materialId": mid, "materialCount": state["counts"].get(mid, 0) if mid is not None else 0}
        if state["remainChance"] <= 0:
            plan["blockedReasons"].append("灵骑破封剩余解封次数为 0")
        elif mid is None:
            plan["blockedReasons"].append("没有可用的灵骑破封材料")
        else:
            plan["requests"] = [_action_request("", "129_0_1", {"i": mid}, "act")]
    elif action == "farm-harvest":
        unpicked = [i for i, picked in enumerate(state["picked"]) if not picked]
        plan["preview"] = {"farmLevels": state["farmLevels"], "unpickedFarms": unpicked,
                           "weekPickTimes": state["weekPickTimes"]}
        if not unpicked:
            plan["blockedReasons"].append("所有农场今日均已收获")
        else:
            plan["farmIndex"] = unpicked[0]
            plan["requests"] = [
                _action_request("", "1008_20260522_nf_2", {"fi": unpicked[0]}, None),
                _action_request("", "1008_20260522_nf_3", {"fi": 0}, None),
            ]
    plan["allowed"] = not plan["blockedReasons"]
    return plan


def response_error(resp: Any) -> tuple[str | None, bool]:
    status = WRITE_UTILS.classify_write_resp(resp, require_r=False, allow_r_zero=True)
    if status.get("ok"):
        return None, False
    text = WRITE_UTILS.write_resp_error_text(
        resp, status, empty_text="回包不是对象", timeout_text="等待服务器回包超时",
        dollar_prefix="服务端异常", missing_r_text="回包缺少 r",
        r_formatter=lambda r: f"服务器返回失败 r={r!r}",
    )
    return text or status.get("error") or "未知写失败", bool(status.get("ambiguous"))


def guard_check(task_path: str) -> None:
    proc = subprocess.run([sys.executable, GUARD, "check", "--task", os.path.abspath(task_path)],
                          capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError("任务契约校验失败：" + (proc.stderr or proc.stdout).strip())


def guard_step(task_path: str, surface: str) -> None:
    proc = subprocess.run([sys.executable, GUARD, "step", "--task", os.path.abspath(task_path),
                           "--surface", surface], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError("任务门禁拦截：" + (proc.stderr or proc.stdout).strip())


def verify_action_after(action: str, before: dict[str, Any], after: dict[str, Any],
                        plan: dict[str, Any], pick_field: int | None = None) -> list[str]:
    errors: list[str] = []
    if action == "league-sign":
        if not after["signed"]:
            errors.append("写后回读：ihs 仍为未签到")
        if after["weekSign"] != before["weekSign"] + 1:
            errors.append(f"写后回读：周签到数 {before['weekSign']} → {after['weekSign']}，应为 +1")
    elif action == "redbank":
        if not after["signed"]:
            errors.append("写后回读：红钻银行 is 仍未签到")
    elif action == "source-gate":
        if after["remain"] != before["remain"] - 1:
            errors.append(f"写后回读：源兽之门剩余次数 {before['remain']} → {after['remain']}，应为 -1")
        if after["playTimes"] != before["playTimes"] + 1:
            errors.append(f"写后回读：源兽之门参与次数 {before['playTimes']} → {after['playTimes']}，应为 +1")
    elif action == "goldbean":
        if after["leftTimes"] != before["leftTimes"] - 1:
            errors.append(f"写后回读：采摘次数 {before['leftTimes']} → {after['leftTimes']}，应为 -1")
        if after["weeklyCompleted"] != before["weeklyCompleted"] + 1:
            errors.append(f"写后回读：周完成次数 {before['weeklyCompleted']} → {after['weeklyCompleted']}，应为 +1")
    elif action == "starwheel":
        if after["leftTimes"] != before["leftTimes"] - 1:
            errors.append(f"写后回读：星轮探险剩余次数 {before['leftTimes']} → {after['leftTimes']}，应为 -1")
        if after["weekPlayed"] != before["weekPlayed"] + 1:
            errors.append(f"写后回读：周参与次数 {before['weekPlayed']} → {after['weekPlayed']}，应为 +1")
    elif action == "ride":
        mid = plan.get("preview", {}).get("materialId")
        if after["remainChance"] != before["remainChance"] - 1:
            errors.append(f"写后回读：解封剩余次数 {before['remainChance']} → {after['remainChance']}，应为 -1")
        if after["usedChance"] != before["usedChance"] + 1:
            errors.append(f"写后回读：已用解封次数 {before['usedChance']} → {after['usedChance']}，应为 +1")
        if mid is None or after["counts"].get(mid, 0) != before["counts"].get(mid, 0) - 1:
            errors.append(f"写后回读：材料 {mid} 数量未按预期 -1")
    elif action == "farm-harvest":
        fi = plan.get("farmIndex")
        if fi is None or fi >= len(after["picked"]) or not after["picked"][fi]:
            errors.append(f"写后回读：农场 {fi} 的 fus 未变为已收获")
    return errors


def _claimable_for_side(state: dict[str, Any], side: str) -> list[dict[str, Any]]:
    return state["claimableDaily"] if side == "daily" else state["claimableWeekly"]


def apply_claim_active(client: Any, task_path: str, user_said: str, side: str,
                       wait_ms: int, throttle_ms: int, result: dict[str, Any]) -> dict[str, Any]:
    state = read_task_state(client, wait_ms)
    result["stateBefore"] = summarize_task_state(state)
    plan = make_claim_plan(state, side)
    result["plan"] = plan
    if not plan["allowed"]:
        result["ok"] = True
        result["blocked"] = True
        result["summary"] = {"blockedReasons": plan["blockedReasons"]}
        return result
    sides = [s for s in ("daily", "weekly") if side in (s, "both")]
    verified_items: list[dict[str, Any]] = []
    before = state
    for current_side in sides:
        while True:
            claimable = _claimable_for_side(before, current_side)
            if not claimable:
                break
            item = claimable[0]
            target = {
                "side": current_side, "index": item["index"], "threshold": item["threshold"],
                "cmd": "1008_20170623_dt_1" if current_side == "daily" else "1008_20170623_dt_2",
                "surface": "日钻石任务：活跃奖励" if current_side == "daily" else "周钻石任务：活跃奖励",
            }
            guard_step(task_path, target["surface"])
            time.sleep(max(0, throttle_ms) / 1000.0)
            resp = send_xt(client, TASK_EXT, target["cmd"], {"bi": target["index"]}, wait_ms, "act")
            result["writes"].append({"target": target, "response": resp})
            result["writeAttempted"] += 1
            err, ambiguous = response_error(resp)
            if err:
                if ambiguous:
                    result["ambiguousWrite"] += 1
                    result["errors"].append(f"领取{current_side}活跃奖励 index={target['index']} 回包不确定：{err}")
                else:
                    result["errors"].append(f"领取{current_side}活跃奖励 index={target['index']} 失败：{err}")
                result["ok"] = False
                break
            ids = resp.get("ids") if isinstance(resp, dict) else None
            if not isinstance(ids, list) or not all(isinstance(x, int) and not isinstance(x, bool) and 0 <= x < 5 for x in ids):
                result["errors"].append(f"领取{current_side}活跃奖励回包 ids 无效：{ids!r}")
                result["ok"] = False
                break
            result["writeOk"] += 1
            time.sleep(max(0, throttle_ms) / 1000.0)
            after = read_task_state(client, wait_ms)
            states = after["dailyPrizeStates"] if current_side == "daily" else after["weeklyPrizeStates"]
            before_states = before["dailyPrizeStates"] if current_side == "daily" else before["weeklyPrizeStates"]
            unmarked = [idx for idx in ids if idx >= len(states) or not states[idx]]
            if unmarked:
                result["errors"].append(
                    f"写后回读：{current_side} 活跃奖励回包 ids={ids} 中 {unmarked} 仍未标记已领"
                )
                result["ok"] = False
                result["stateAfter"] = summarize_task_state(after)
                break
            newly_claimed = [t for t in claimable if states[t["index"]]]
            if not newly_claimed:
                result["errors"].append(
                    f"写后回读：{current_side} 活跃奖励 index={target['index']} 领取后仍未标记已领"
                )
                result["ok"] = False
                result["stateAfter"] = summarize_task_state(after)
                break
            for item in newly_claimed:
                if not before_states[item["index"]]:
                    verified_items.append({"side": current_side, "index": item["index"],
                                           "threshold": item["threshold"]})
            before = after
        if result.get("ok") is False:
            break
    if result.get("ok") is not False:
        result["stateAfter"] = summarize_task_state(before)
        result["verification"] = {"items": verified_items}
        result["verified"] = True
        result["applied"] = True
        result["ok"] = True
        remaining_daily = len(before["claimableDaily"]) if side in ("daily", "both") else 0
        remaining_weekly = len(before["claimableWeekly"]) if side in ("weekly", "both") else 0
        result["summary"] = {
            "claimed": verified_items, "claimedCount": len(verified_items),
            "dailyActive": before["dailyActive"], "weeklyActive": before["weeklyActive"],
            "remainingDaily": remaining_daily, "remainingWeekly": remaining_weekly,
        }
    return result


def _apply_one_action(client: Any, action: str, task_path: str, user_said: str,
                      material_id: int | None, wait_ms: int, throttle_ms: int,
                      result: dict[str, Any]) -> dict[str, Any]:
    before = read_action_state(client, action, wait_ms)
    plan = make_action_plan(action, before, material_id)
    result["plan"] = plan
    if not plan["allowed"]:
        result["ok"] = True
        result["blocked"] = True
        result["summary"] = {"action": action, "name": ACTION_META[action]["name"],
                             "blockedReasons": plan["blockedReasons"], "wouldWrite": False}
        return result
    guard_step(task_path, ACTION_META[action]["surface"])
    if action == "farm-harvest":
        farm_index = plan["farmIndex"]
        guard_step(task_path, ACTION_META[action]["surface"])
        time.sleep(max(0, throttle_ms) / 1000.0)
        enter_resp = send_xt(client, "", "1008_20260522_nf_2", {"fi": farm_index}, wait_ms, None)
        result["writes"].append({"action": action, "step": "enterFarm", "response": enter_resp})
        err, _ = response_error(enter_resp)
        fls = enter_resp.get("fls") if isinstance(enter_resp, dict) else None
        if err or not isinstance(fls, list):
            result["errors"].append(f"进入农场 {farm_index} 失败：{err or '缺少 fls'}")
            result["ok"] = False
            return result
        field_index = next((i for i, crop in enumerate(fls) if (_as_int(crop) or 0) > 0), None)
        if field_index is None:
            result["errors"].append(f"农场 {farm_index} 没有可收获作物")
            result["ok"] = False
            return result
        time.sleep(max(0, throttle_ms) / 1000.0)
        resp = send_xt(client, "", "1008_20260522_nf_3", {"fi": field_index}, wait_ms, None)
        result["writes"].append({"action": action, "step": "pickField", "fieldIndex": field_index,
                                 "response": resp})
        result["writeAttempted"] += 1
        err, ambiguous = response_error(resp)
        if err:
            if ambiguous:
                result["ambiguousWrite"] += 1
            result["errors"].append(f"农场收获失败：{err}")
            result["ok"] = False
            return result
        result["writeOk"] += 1
        time.sleep(max(0, throttle_ms) / 1000.0)
        after = read_action_state(client, action, wait_ms)
        verify_errors = verify_action_after(action, before, after, plan, field_index)
        if verify_errors:
            result["errors"].extend(verify_errors)
            result["ok"] = False
            result["stateAfter"] = {k: v for k, v in after.items() if k not in ("raw", "seal")}
            return result
        result["stateAfter"] = {k: v for k, v in after.items() if k not in ("raw", "seal")}
        result["verified"] = True
        result["applied"] = True
        result["ok"] = True
        result["summary"] = {"action": action, "name": ACTION_META[action]["name"],
                             "applied": True, "farmIndex": farm_index, "fieldIndex": field_index}
        return result
    req = plan["requests"][0]
    time.sleep(max(0, throttle_ms) / 1000.0)
    resp = send_xt(client, req["ext"], req["cmd"], req.get("payload") or {}, wait_ms, req.get("ciMode"))
    result["writes"].append({"action": action, "request": req, "response": resp})
    result["writeAttempted"] += 1
    err, ambiguous = response_error(resp)
    if err:
        if ambiguous:
            result["ambiguousWrite"] += 1
        result["errors"].append(f"{ACTION_META[action]['name']}失败：{err}")
        result["ok"] = False
        return result
    result["writeOk"] += 1
    time.sleep(max(0, throttle_ms) / 1000.0)
    after = read_action_state(client, action, wait_ms)
    verify_errors = verify_action_after(action, before, after, plan)
    if verify_errors:
        result["errors"].extend(verify_errors)
        result["ok"] = False
        result["stateAfter"] = {k: v for k, v in after.items() if k not in ("raw", "seal")}
        return result
    result["stateAfter"] = {k: v for k, v in after.items() if k not in ("raw", "seal")}
    result["verified"] = True
    result["applied"] = True
    result["ok"] = True
    result["summary"] = {"action": action, "name": ACTION_META[action]["name"], "applied": True}
    return result


def apply_action_or_all(client: Any, action: str, task_path: str, user_said: str,
                        material_id: int | None, wait_ms: int, throttle_ms: int,
                        result: dict[str, Any]) -> dict[str, Any]:
    actions = ["league-sign", "redbank", "source-gate", "goldbean", "starwheel", "ride", "farm-harvest"] \
        if action == "all-daily" else [action]
    finished_daily: set[int] = set()
    if action == "all-daily":
        task_state_before = read_task_state(client, wait_ms)
        result["taskStateBefore"] = summarize_task_state(task_state_before)
        finished_daily = {t["id"] for t in task_state_before["dailyTasks"] if t["finished"]}
    outcomes = []
    for name in actions:
        task_id = ACTION_META[name]["taskId"]
        if task_id in finished_daily:
            skipped = {
                "ok": True, "blocked": True, "skipped": True, "action": name,
                "writes": [], "errors": [], "plan": None,
                "writeAttempted": 0, "writeOk": 0, "ambiguousWrite": 0,
                "writeUncertain": False, "verifiedByReadback": False,
                "summary": {"action": name, "name": ACTION_META[name]["name"],
                            "blockedReasons": ["日钻石任务已完成"], "wouldWrite": False},
            }
            outcomes.append(skipped)
            continue
        sub: dict[str, Any] = {
            "ok": False, "action": name, "writes": [], "errors": [], "plan": None,
            "writeAttempted": 0, "writeOk": 0, "ambiguousWrite": 0,
            "writeUncertain": False, "verifiedByReadback": False,
        }
        try:
            sub = _apply_one_action(client, name, task_path, user_said, material_id,
                                    wait_ms, throttle_ms, sub)
        except Exception as exc:
            sub["ok"] = False
            sub["errors"].append(str(exc))
        outcomes.append(sub)
        result["writes"].extend(sub.get("writes") or [])
        result["errors"].extend(f"{ACTION_META[name]['name']}：{e}" for e in sub.get("errors") or [])
        result["writeAttempted"] += sub.get("writeAttempted", 0)
        result["writeOk"] += sub.get("writeOk", 0)
        result["ambiguousWrite"] += sub.get("ambiguousWrite", 0)
        if not sub.get("ok"):
            result["ok"] = False
            break
    result["outcomes"] = outcomes
    if result.get("ok") is not False:
        result["applied"] = any(o.get("applied") for o in outcomes)
        result["verified"] = all(o.get("verified") or o.get("blocked") for o in outcomes)
        result["ok"] = True
        result["summary"] = {
            "actions": [o.get("summary") for o in outcomes],
            "appliedCount": sum(1 for o in outcomes if o.get("applied")),
            "blockedCount": sum(1 for o in outcomes if o.get("blocked")),
        }
    return result


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="月福利中心日/周钻石任务与日常任务活动接口包装（默认只读预览，写操作须 --apply --user-said --task）"
    )
    ap.add_argument("--op", choices=["info", "claim-active", "action"], default="info",
                    help="info 只读任务状态 / claim-active 活跃奖励 / action 日常任务动作")
    ap.add_argument("--action",
                    choices=list(ACTION_META) + ["all-daily"],
                    help="action 操作：联盟签到/领取红钻/源兽之门/采摘缤纷树/星轮探险/灵骑破封/农场收获 或 all-daily")
    ap.add_argument("--side", choices=["daily", "weekly", "both"], default="both",
                    help="claim-active 领取侧：daily / weekly / both")
    ap.add_argument("--material-id", type=int, default=None, help="灵骑破封指定材料 id（默认选数量最多的材料）")
    ap.add_argument("--apply", action="store_true", help="发送写命令（必须同时提供 --user-said 与 --task）")
    ap.add_argument("--user-said", help="用户明确要求执行该写操作的原话")
    ap.add_argument("--task", help="已通过 aoqi-op-guard.py 的任务契约 JSON（仓库外）")
    ap.add_argument("--cdp", help="已打开游戏的 Chrome CDP 地址")
    ap.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", help="Chromium 可执行文件路径")
    ap.add_argument("--wait-ms", type=int, default=8000, help="等待接口回包毫秒数（默认 8000）")
    ap.add_argument("--throttle-ms", type=int, default=1000, help="相邻请求间隔毫秒数（默认 1000）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}，必须放仓库外）")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.op == "info" and args.apply:
        print("提示：--op info 只读，不需要 --apply。", file=sys.stderr)
        args.apply = False
    if args.op == "action" and not args.action:
        raise SystemExit("--op action 必须提供 --action")
    if args.op == "claim-active" and not args.apply:
        pass
    if args.apply:
        if not str(args.user_said or "").strip():
            raise SystemExit("--apply 必须提供 --user-said")
        if not args.task or not os.path.isfile(args.task):
            raise SystemExit("--apply 必须提供已存在的 --task 任务契约（仓库外）")
        try:
            guard_check(args.task)
        except Exception as exc:
            raise SystemExit(str(exc))

    out_path = WRITE_UTILS.assert_outside_repo(args.out, label="输出文件")
    started = dt.datetime.now(dt.timezone.utc)
    timings: dict[str, float] = {}
    result: dict[str, Any] = {
        "schema": "aoqi-diamond-task/1", "generatedAt": started.isoformat(),
        "op": args.op, "action": args.action, "side": args.side,
        "readOnly": not args.apply, "applied": False, "plan": None,
        "stateBefore": None, "stateAfter": None, "writes": [],
        "verification": {}, "verified": False,
        "writeAttempted": 0, "writeOk": 0, "ambiguousWrite": 0,
        "ambiguousConfirmedWrite": 0, "errors": [], "warnings": [],
    }
    client = None
    try:
        api = load_api_module()
        client = api.AQLibClient(
            cdp=args.cdp, headless=bool(args.headless),
            chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"),
            startup_timeout=60, settle_sec=0,
        )
        t0 = time.time()
        client.connect()
        timings["connectSec"] = round(time.time() - t0, 2)
        client.__enter__()

        if args.op == "info":
            t1 = time.time()
            state = read_task_state(client, args.wait_ms)
            timings["readSec"] = round(time.time() - t1, 2)
            result["stateBefore"] = summarize_task_state(state)
            result["ok"] = True
            result["summary"] = result["stateBefore"]
        elif args.op == "claim-active":
            if args.apply:
                result = apply_claim_active(client, args.task, args.user_said, args.side,
                                            args.wait_ms, args.throttle_ms, result)
            else:
                state = read_task_state(client, args.wait_ms)
                result["stateBefore"] = summarize_task_state(state)
                plan = make_claim_plan(state, args.side)
                result["plan"] = plan
                result["ok"] = True
                result["blocked"] = not plan["allowed"]
                result["summary"] = {
                    "wouldWrite": bool(plan["targets"]), "targets": plan["targets"],
                    "blockedReasons": plan["blockedReasons"],
                }
        elif args.op == "action":
            if args.apply:
                result = apply_action_or_all(client, args.action, args.task, args.user_said,
                                             args.material_id, args.wait_ms, args.throttle_ms, result)
            else:
                if args.action == "all-daily":
                    plans = []
                    for name in ["league-sign", "redbank", "source-gate", "goldbean",
                                 "starwheel", "ride", "farm-harvest"]:
                        st = read_action_state(client, name, args.wait_ms)
                        time.sleep(max(0, args.throttle_ms) / 1000.0)
                        plans.append(make_action_plan(name, st, args.material_id))
                    result["plan"] = plans
                    result["ok"] = True
                    result["summary"] = {"plans": plans}
                else:
                    st = read_action_state(client, args.action, args.wait_ms)
                    plan = make_action_plan(args.action, st, args.material_id)
                    result["plan"] = plan
                    result["ok"] = True
                    result["blocked"] = not plan["allowed"]
                    result["summary"] = plan["preview"]
                    result["blockedReasons"] = plan["blockedReasons"]
    except Exception as exc:
        result["ok"] = False
        result["errors"].append(str(exc))
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass

    result["timings"] = timings
    result["finishedAt"] = dt.datetime.now(dt.timezone.utc).isoformat()
    result.setdefault("ok", False)
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    WRITE_UTILS.finalize_write_result(result, action="请先只读复核单写结果")
    WRITE_UTILS.atomic_write_json(out_path, result, indent=2)
    status = "OK" if result.get("ok") else "FAILED"
    print(f"{status} op={args.op} out={out_path}")
    summary = result.get("summary")
    if isinstance(summary, dict):
        for key in ("dailyActive", "weeklyActive", "claimableDaily", "claimableWeekly",
                    "unfinishedDaily", "unfinishedWeekly", "blockedReasons", "wouldWrite",
                    "targets", "claimedCount", "appliedCount", "blockedCount"):
            if key in summary:
                print(f"  {key}: {json.dumps(summary[key], ensure_ascii=False)}")
    for err in result.get("errors") or []:
        print(f"  error: {err}", file=sys.stderr)
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
