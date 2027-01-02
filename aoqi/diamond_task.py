"""月福利中心日/周钻石任务与日常任务动作（读回/归一、计划、读写 JS 构造）核心。

从 `scripts/aoqi-diamond-task.py` 迁入的纯只读解析与计划逻辑；写操作门禁、
实际发送与回读循环仍由脚本入口调度。
"""
from __future__ import annotations

import argparse
import json
import os
from typing import Any

from aoqi import write_utils as WRITE_UTILS

REPO = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
HERE = os.path.join(REPO, "scripts")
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

