#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S4 赛季禁果圣树（赛季养成）接口包装（1008_20261231_sds0/1/2）。

协议来自 H5 `seasonservice.js` 的 `SS4Client`：
- `1008_20261231_sds0 {}` 读取状态：`level/exp/points/use/config`（10 个方案）；
- `1008_20261231_sds1 {}` 消耗道具 `4:3303` 升级，回包携带新的 `exp`，随后需重读 `sds0`；
- `1008_20261231_sds2 {id,use,name,nodes:[{talentId,talentLv}]}` 保存方案并切换使用方案。

默认只读预览；写操作必须显式 `--apply --user-said <用户原话>`，写后重读 `sds0` 回读校验，
失败或不确定立即停止且不自动重试；结果只写仓库外 JSON。
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
import sys
import time
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_ss4_tree", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
REPO = os.path.realpath(os.path.join(HERE, ".."))
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-ss4-tree.json")
DEFAULT_CONFIG = os.path.join(HERE, "data", "ss4-tree.json")

CMD_INFO = "1008_20261231_sds0"
CMD_UPGRADE = "1008_20261231_sds1"
CMD_SAVE = "1008_20261231_sds2"
ERROR_MESSAGES = {
    -2: "方案参数错误",
    -3: "升级道具不足",
    -4: "道具扣除失败",
    -5: "已达赛季等级上限",
    -6: "方案无效或禁树点数超限",
    102: "方案名称须为1至7个字",
    103: "方案名称格式错误",
    104: "方案名称含敏感词",
    1000: "服务端异常",
}


class ConfigError(RuntimeError):
    """静态配置错误。"""


class StateError(RuntimeError):
    """服务端状态无法解析或缺少必要字段。"""


def assert_outside_repo(path: str) -> str:
    try:
        return WRITE_UTILS.assert_outside_repo(path, label="输出文件", repo_root=REPO)
    except ValueError as exc:
        raise ValueError(f"输出文件必须写到仓库外：{path}") from exc


def as_int(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def require_int(value: Any, label: str, *, minimum: int | None = None, maximum: int | None = None) -> int:
    out = as_int(value)
    if out is None or (isinstance(value, float) and not value.is_integer()):
        raise StateError(f"{label} 不是有效整数：{value!r}")
    if minimum is not None and out < minimum:
        raise StateError(f"{label} 小于下限 {minimum}：{out}")
    if maximum is not None and out > maximum:
        raise StateError(f"{label} 大于上限 {maximum}：{out}")
    return out


def load_config(path: str = DEFAULT_CONFIG) -> dict[str, Any]:
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        raise ConfigError(f"无法读取禁果圣树配置：{path}：{e}") from e
    if not isinstance(raw, dict):
        raise ConfigError("禁果圣树配置根节点必须是对象")
    exp_item_id = require_int(raw.get("expItemId"), "expItemId", minimum=1)
    point_interval = require_int(raw.get("pointInterval"), "pointInterval", minimum=1)
    point_limit = require_int(raw.get("pointLimit"), "pointLimit", minimum=1)
    nodes_raw = raw.get("nodes")
    layers_raw = raw.get("layers")
    levels_raw = raw.get("levels")
    if not isinstance(nodes_raw, list) or not nodes_raw or not isinstance(layers_raw, list) or not layers_raw:
        raise ConfigError("禁果圣树配置缺少 nodes / layers")
    if not isinstance(levels_raw, list) or not levels_raw:
        raise ConfigError("禁果圣树配置缺少 levels")
    nodes: dict[int, dict[str, Any]] = {}
    for item in nodes_raw:
        if not isinstance(item, dict):
            raise ConfigError("禁果圣树 nodes 条目必须是对象")
        nid = require_int(item.get("id"), "nodes.id", minimum=1)
        prereq = require_int(item.get("prerequisite", 0), f"nodes[{nid}].prerequisite", minimum=0)
        max_level = require_int(item.get("maxLevel"), f"nodes[{nid}].maxLevel", minimum=1)
        name = item.get("name")
        desc = item.get("desc")
        if not isinstance(name, str) or not isinstance(desc, str):
            raise ConfigError(f"禁果圣树节点 {nid} 缺少 name/desc")
        layer = (nid // 10) % 10
        school = nid // 100
        if school not in (1, 2, 3) or layer not in (1, 2, 3, 4, 5):
            raise ConfigError(f"禁果圣树节点 {nid} 的学系/层号非法")
        if nid in nodes:
            raise ConfigError(f"禁果圣树节点 id 重复：{nid}")
        nodes[nid] = {
            "id": nid, "prerequisite": prereq, "maxLevel": max_level,
            "name": name, "desc": desc, "school": school, "layer": layer,
        }
    for nid, node in nodes.items():
        if node["prerequisite"] and node["prerequisite"] not in nodes:
            raise ConfigError(f"禁果圣树节点 {nid} 的前置节点不存在：{node['prerequisite']}")
    layers: list[dict[str, Any]] = []
    seen_layers: set[int] = set()
    for item in layers_raw:
        if not isinstance(item, dict):
            raise ConfigError("禁果圣树 layers 条目必须是对象")
        layer = require_int(item.get("layer"), "layers.layer", minimum=1, maximum=5)
        if layer in seen_layers:
            raise ConfigError(f"禁果圣树层号重复：{layer}")
        points = require_int(item.get("points"), f"layers[{layer}].points", minimum=0)
        open_date = item.get("openDate")
        if not isinstance(open_date, str) or len(open_date) != 10:
            raise ConfigError(f"禁果圣树 layers[{layer}].openDate 非法：{open_date!r}")
        seen_layers.add(layer)
        layers.append({"layer": layer, "points": points, "openDate": open_date})
    layers.sort(key=lambda x: x["layer"])
    levels: list[dict[str, Any]] = []
    for idx, item in enumerate(levels_raw, 1):
        if not isinstance(item, dict):
            raise ConfigError("禁果圣树 levels 条目必须是对象")
        level = require_int(item.get("level"), "levels.level", minimum=1)
        if level != idx:
            raise ConfigError(f"禁果圣树等级不连续：期望 {idx}，实际 {level}")
        exp_acc = require_int(item.get("expAccumulate"), f"levels[{level}].expAccumulate", minimum=0)
        exp_next = require_int(item.get("expToNext"), f"levels[{level}].expToNext", minimum=0)
        open_date = item.get("openDate")
        if not isinstance(open_date, str) or len(open_date) != 10:
            raise ConfigError(f"禁果圣树 levels[{level}].openDate 非法：{open_date!r}")
        levels.append({
            "level": level, "expAccumulate": exp_acc, "expToNext": exp_next, "openDate": open_date,
        })
    return {
        "expItemId": exp_item_id, "pointInterval": point_interval, "pointLimit": point_limit,
        "nodes": nodes, "layers": layers, "levels": levels,
    }


def _normalize_nodes(raw_nodes: Any, nodes_cfg: dict[int, dict[str, Any]], label: str) -> tuple[dict[int, int], list[dict[str, int]]]:
    if not isinstance(raw_nodes, list):
        raise StateError(f"{label}.nodes 必须是数组")
    ranks: dict[int, int] = {}
    canonical: list[dict[str, int]] = []
    for idx, item in enumerate(raw_nodes):
        if not isinstance(item, dict) or "talentId" not in item or "talentLv" not in item:
            raise StateError(f"{label}.nodes[{idx}] 缺少 talentId/talentLv")
        nid = require_int(item.get("talentId"), f"{label}.nodes[{idx}].talentId", minimum=1)
        lv = require_int(item.get("talentLv"), f"{label}.nodes[{idx}].talentLv", minimum=0)
        node = nodes_cfg.get(nid)
        if node is None:
            raise StateError(f"{label}.nodes[{idx}] 未知天赋节点：{nid}")
        if lv > node["maxLevel"]:
            raise StateError(f"{label}.nodes[{idx}] 等级超过上限：{nid} lv={lv}>{node['maxLevel']}")
        if nid in ranks:
            raise StateError(f"{label}.nodes 天赋节点重复：{nid}")
        if lv > 0:
            ranks[nid] = lv
            canonical.append({"talentId": nid, "talentLv": lv})
    return ranks, canonical


def parse_info(info: Any, cfg: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(info, dict):
        raise StateError("sds0 回包不是对象")
    r = as_int(info.get("r"))
    if r is not None and r != 1:
        raise StateError(f"sds0 读取失败：r={r}")
    level = require_int(info.get("level"), "level", minimum=1, maximum=len(cfg["levels"]))
    exp = require_int(info.get("exp"), "exp", minimum=0)
    points = require_int(info.get("points"), "points", minimum=0, maximum=cfg["pointLimit"])
    use = require_int(info.get("use"), "use", minimum=0, maximum=9)
    config_raw = info.get("config")
    if not isinstance(config_raw, list) or len(config_raw) != 10:
        raise StateError("sds0 config 必须为 10 个方案")
    plans: list[dict[str, Any]] = []
    for pid, item in enumerate(config_raw):
        if not isinstance(item, dict):
            raise StateError(f"config[{pid}] 不是对象")
        name = item.get("name")
        if not isinstance(name, str):
            raise StateError(f"config[{pid}].name 不是字符串")
        raw_nodes = item.get("nodes")
        ranks, canonical = _normalize_nodes(raw_nodes, cfg["nodes"], f"config[{pid}]")
        plans.append({
            "id": pid, "name": name, "nodes": canonical, "ranks": ranks,
            "spent": sum(ranks.values()),
        })
    lv_cfg = cfg["levels"][level - 1]
    exp_acc = lv_cfg["expAccumulate"]
    if exp < exp_acc:
        raise StateError(f"exp 低于当前等级起点：exp={exp} < {exp_acc}")
    exp_next = lv_cfg["expToNext"]
    points_at_level = min(cfg["pointLimit"], level // cfg["pointInterval"])
    return {
        "level": level, "exp": exp, "points": points, "use": use,
        "pointsAtLevel": points_at_level,
        "levelExpAccumulate": exp_acc,
        "expInLevel": max(0, exp - exp_acc),
        "expToNext": exp_next,
        "expRemaining": max(0, exp_next - max(0, exp - exp_acc)),
        "maxLevel": len(cfg["levels"]),
        "plans": plans,
    }


def parse_state(raw: Any, cfg: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise StateError("状态根节点不是对象")
    if isinstance(raw.get("info"), dict):
        info = raw["info"]
        item_raw = raw.get("item3303")
        server_now = raw.get("serverNow")
    else:
        info = raw
        item_raw = raw.get("item3303")
        server_now = raw.get("serverNow")
    parsed = parse_info(info, cfg)
    item_count = require_int(item_raw, "item3303", minimum=0) if item_raw is not None else None
    server_now_int = as_int(server_now) or 0
    parsed["item3303"] = item_count
    parsed["serverNow"] = server_now_int
    parsed["today"] = today_from_server_now(server_now_int)
    for plan in parsed["plans"]:
        ev = evaluate_plan(plan["ranks"], parsed["points"], cfg, parsed["today"])
        plan["evaluation"] = ev
    return parsed


def today_from_server_now(server_now_ms: int) -> str:
    if server_now_ms > 0:
        tz = dt.timezone(dt.timedelta(hours=8))
        return dt.datetime.fromtimestamp(server_now_ms / 1000, tz).strftime("%Y%m%d")
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).strftime("%Y%m%d")


def _date_key(text: str) -> str:
    return str(text).replace("-", "")


def evaluate_plan(ranks: dict[int, int], points: int, cfg: dict[str, Any], today: str) -> dict[str, Any]:
    errors: list[str] = []
    spent = sum(ranks.values())
    if spent > points:
        errors.append(f"禁树点数超限：已用 {spent} > 可用 {points}")
    for nid, lv in ranks.items():
        if lv <= 0:
            continue
        node = cfg["nodes"].get(nid)
        if node is None:
            errors.append(f"未知节点 {nid}")
            continue
        if lv > node["maxLevel"]:
            errors.append(f"节点 {nid} 等级 {lv} 超过上限 {node['maxLevel']}")
    for school in (1, 2, 3):
        live_before = 0
        for layer in cfg["layers"]:
            layer_nodes = [
                n for n in cfg["nodes"].values()
                if n["school"] == school and n["layer"] == layer["layer"]
            ]
            for node in layer_nodes:
                rank = ranks.get(node["id"], 0)
                if rank <= 0:
                    continue
                if today < _date_key(layer["openDate"]):
                    errors.append(f"节点 {node['id']} 所在第 {layer['layer']} 层尚未开放（{layer['openDate']}）")
                if live_before < layer["points"]:
                    errors.append(
                        f"节点 {node['id']} 所在第 {layer['layer']} 层需本系上方有效投入 {layer['points']} 点，当前 {live_before} 点"
                    )
                prereq = node["prerequisite"]
                if prereq and ranks.get(prereq, 0) != cfg["nodes"][prereq]["maxLevel"]:
                    errors.append(
                        f"节点 {node['id']} 需先点满前置节点 {prereq}（{cfg['nodes'][prereq]['name']}）"
                    )
            live_before += sum(ranks.get(n["id"], 0) for n in layer_nodes)
    return {
        "spent": spent, "remaining": max(0, points - spent),
        "valid": not errors, "errors": errors,
    }


def parse_nodes_arg(text: str, nodes_cfg: dict[int, dict[str, Any]]) -> dict[int, int]:
    raw = str(text or "").strip()
    if raw in ("", "clear", "none"):
        return {}
    ranks: dict[int, int] = {}
    for part in raw.split(","):
        token = part.strip()
        if not token:
            raise ValueError("--nodes 含空项")
        if ":" in token:
            id_text, lv_text = token.split(":", 1)
        else:
            id_text, lv_text = token, "1"
        nid = as_int(id_text)
        lv = as_int(lv_text)
        if nid is None or lv is None:
            raise ValueError(f"--nodes 项格式错误：{token}")
        node = nodes_cfg.get(nid)
        if node is None:
            raise ValueError(f"--nodes 含未知天赋节点：{nid}")
        if lv < 1 or lv > node["maxLevel"]:
            raise ValueError(f"--nodes 节点 {nid} 等级须在 1..{node['maxLevel']}：{lv}")
        if nid in ranks:
            raise ValueError(f"--nodes 节点重复：{nid}")
        ranks[nid] = lv
    return ranks


def canonical_nodes(ranks: dict[int, int], cfg: dict[str, Any]) -> list[dict[str, int]]:
    return [
        {"talentId": nid, "talentLv": ranks[nid]}
        for nid in sorted(ranks) if ranks[nid] > 0
    ]


def build_plan(op: str, state: dict[str, Any], cfg: dict[str, Any], args: argparse.Namespace) -> dict[str, Any]:
    plan: dict[str, Any] = {"op": op, "kind": op, "allowed": True, "blockedReasons": []}
    if op == "info":
        return plan
    if op == "upgrade":
        times = int(args.times)
        if times < 1 or times > 500:
            plan["allowed"] = False
            plan["blockedReasons"].append("--times 须在 1..500")
            return plan
        item_count = state.get("item3303")
        if item_count is None:
            plan["allowed"] = False
            plan["blockedReasons"].append("未读取到禁果升级道具 4:3303 数量")
            return plan
        if item_count <= 0:
            plan["allowed"] = False
            plan["blockedReasons"].append("禁果升级道具 4:3303 不足")
            return plan
        max_level = len(cfg["levels"])
        if state["level"] >= max_level and state["expRemaining"] <= 0:
            plan["allowed"] = False
            plan["blockedReasons"].append("禁果圣树已达最高等级")
            return plan
        plan["request"] = {"cmd": CMD_UPGRADE, "payload": {}}
        plan["times"] = times
        plan["item3303Before"] = item_count
        return plan
    if op == "save-plan":
        plan_id = int(args.plan_id)
        if plan_id < 0 or plan_id > 9:
            plan["allowed"] = False
            plan["blockedReasons"].append("--plan-id 须在 0..9")
            return plan
        name = str(args.name or "")
        if not (1 <= len(name) <= 7):
            plan["allowed"] = False
            plan["blockedReasons"].append("方案名称须为 1..7 个字")
            return plan
        if name != name.strip() or "\n" in name or "\r" in name:
            plan["allowed"] = False
            plan["blockedReasons"].append("方案名称不能含首尾空白或换行")
            return plan
        try:
            ranks = parse_nodes_arg(args.nodes, cfg["nodes"])
        except ValueError as exc:
            plan["allowed"] = False
            plan["blockedReasons"].append(str(exc))
            return plan
        use_id = plan_id if args.use_plan else int(state["use"])
        if use_id < 0 or use_id > 9:
            use_id = plan_id
        ev = evaluate_plan(ranks, state["points"], cfg, state["today"])
        nodes = canonical_nodes(ranks, cfg)
        plan["request"] = {
            "cmd": CMD_SAVE,
            "payload": {"id": plan_id, "use": use_id, "name": name, "nodes": nodes},
        }
        plan["evaluation"] = ev
        if not ev["valid"]:
            plan["allowed"] = False
            plan["blockedReasons"].extend(ev["errors"])
        return plan
    plan["allowed"] = False
    plan["blockedReasons"].append(f"不支持的操作：{op}")
    return plan


def build_state_js(wait_ms: int = 15000) -> str:
    cmd_js = json.dumps(CMD_INFO)
    return f"""(() => new Promise((resolve) => {{
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) {{ resolve({{ __error: 'SocketClient 未就绪' }}); return; }}
  let done = false;
  const finish = (v) => {{
    if (done) return;
    done = true;
    try {{ sock.removeEventListener({cmd_js}, on); }} catch (e) {{}}
    clearTimeout(timer);
    resolve(v);
  }};
  const on = (e) => finish((e && e.params) ? e.params : e);
  const timer = setTimeout(() => finish({{ __timeout: true }}), {max(1, int(wait_ms))});
  try {{
    sock.addEventListener({cmd_js}, on);
    sock.sendXtMessage(A.ExtMap.getExtNameFromCmd({cmd_js}), {cmd_js}, {{}});
  }} catch (err) {{
    finish({{ __error: String(err && err.message || err) }});
  }}
}}))().then(async (info) => {{
  if (!info || info.__error || info.__timeout) return info;
  const A = window.AQLib;
  const SC = A && A.ServiceContainer;
  const out = {{ info, item3303: null, serverNow: 0 }};
  try {{
    out.serverNow = (A.DateUtil && typeof A.DateUtil.getServerTimeInMS === 'function')
      ? Number(A.DateUtil.getServerTimeInMS()) : Date.now();
  }} catch (e) {{ out.serverNow = Date.now(); }}
  for (let attempt = 0; attempt < 30; attempt++) {{
    try {{
      const isvc = SC && SC.getService('ItemService');
      const item = isvc && isvc.getItemById(3303);
      if (item) {{
        out.item3303 = Number(isvc.getMyItemQuantityById(3303)) || 0;
        break;
      }}
    }} catch (e) {{}}
    await new Promise((r) => setTimeout(r, 300));
  }}
  return out;
}})"""


def build_action_js(cmd: str, payload: dict[str, Any], wait_ms: int = 15000) -> str:
    """发送单个写命令并等待同命令回包（不自动重试）。"""
    cmd_js = json.dumps(cmd)
    payload_js = json.dumps(payload, ensure_ascii=False)
    return f"""(() => new Promise((resolve) => {{
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) {{ resolve({{ __error: 'SocketClient 未就绪' }}); return; }}
  const cmd = {cmd_js};
  let done = false;
  const finish = (v) => {{
    if (done) return;
    done = true;
    try {{ sock.removeEventListener(cmd, on); }} catch (e) {{}}
    clearTimeout(timer);
    resolve(v);
  }};
  const on = (e) => finish((e && e.params) ? e.params : e);
  const timer = setTimeout(() => finish({{ __timeout: true }}), {max(1, int(wait_ms))});
  try {{
    const payload = {payload_js};
    sock.addEventListener(cmd, on);
    sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, payload);
  }} catch (err) {{
    finish({{ __error: String(err && err.message || err) }});
  }}
}}))()"""


def load_api_module():
    path = os.path.join(HERE, "aoqi-api.py")
    spec = importlib.util.spec_from_file_location("aoqi_api_for_ss4_tree", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def classify_write(resp: Any) -> dict[str, Any]:
    if not isinstance(resp, dict):
        return {"ok": False, "ambiguous": True, "error": f"回包不是对象：{resp!r}", "r": None}
    if resp.get("__timeout"):
        return {"ok": False, "ambiguous": True, "error": "等待回包超时", "r": None}
    if resp.get("__error"):
        return {"ok": False, "ambiguous": True, "error": str(resp.get("__error")), "r": None}
    r = as_int(resp.get("r"))
    if r == 1:
        return {"ok": True, "ambiguous": False, "error": None, "r": 1}
    return {"ok": False, "ambiguous": False, "error": ERROR_MESSAGES.get(r, f"r={r}"), "r": r}


def error_text(r: int | None) -> str:
    return ERROR_MESSAGES.get(r, f"r={r}")


def do_upgrade(client, state: dict[str, Any], plan: dict[str, Any], args: argparse.Namespace, timings: dict[str, float]) -> dict[str, Any]:
    attempts: list[dict[str, Any]] = []
    responses: list[Any] = []
    t0 = time.time()
    index = 0
    stop_reason = None
    last_exp = state["exp"]
    applied_count = 0
    for index in range(1, int(plan["times"]) + 1):
        resp = client.eval(build_action_js(CMD_UPGRADE, {}, args.wait_ms))
        responses.append(resp)
        status = classify_write(resp)
        if not status["ok"]:
            if status["r"] == -5:
                stop_reason = "已达赛季等级上限"
                break
            attempts.append({
                "index": index, "ok": False, "r": status["r"],
                "error": status["error"], "ambiguous": status["ambiguous"],
            })
            stop_reason = f"写请求失败：{status['error']}"
            break
        resp_exp = as_int(resp.get("exp"))
        if resp_exp is None or resp_exp <= last_exp:
            attempts.append({
                "index": index, "ok": False, "r": 1, "error": "回包 exp 无效或未增加",
                "expBefore": last_exp, "expAfter": resp_exp,
            })
            stop_reason = "升级回包 exp 异常"
            break
        attempts.append({
            "index": index, "ok": True, "r": 1,
            "expBefore": last_exp, "expAfter": resp_exp,
        })
        last_exp = resp_exp
        applied_count += 1
        if index < int(plan["times"]):
            time.sleep(0.15)
    timings["writeSec"] = round(time.time() - t0, 2)
    last_ok = bool(attempts and attempts[-1].get("ok"))
    ambiguous = any(a.get("ambiguous") for a in attempts)
    errors: list[str] = []
    if stop_reason and not last_ok and not ambiguous:
        errors.append(stop_reason)
    if ambiguous:
        errors.append("升级写请求响应不确定，已停止且未重试；请只读复核")
    out: dict[str, Any] = {
        "writeAttempted": 1, "appliedCount": applied_count,
        "attempts": attempts, "stopReason": stop_reason,
        "applied": applied_count > 0 or ambiguous,
        "errors": errors,
    }
    if len(responses) == 1:
        out["writeResponse"] = responses[0]
    elif responses:
        out["writeResponses"] = responses
    return out


def do_save(client, plan: dict[str, Any], args: argparse.Namespace, timings: dict[str, float]) -> dict[str, Any]:
    req = plan["request"]
    t0 = time.time()
    resp = client.eval(build_action_js(req["cmd"], req["payload"], args.wait_ms))
    timings["writeSec"] = round(time.time() - t0, 2)
    status = classify_write(resp)
    out: dict[str, Any] = {
        "writeAttempted": 1, "writeResponse": resp,
        "writeOk": status["ok"], "ambiguousWrite": status["ambiguous"],
        "applied": status["ok"] or status["ambiguous"],
    }
    if not status["ok"]:
        out["errors"] = [f"写请求失败：{status['error']}"]
    elif as_int(resp.get("use")) != int(req["payload"]["use"]):
        out["errors"] = [f"回包 use 不符：期望 {req['payload']['use']}，实际 {resp.get('use')!r}"]
    else:
        out["verifiedByResponse"] = True
    return out


def evaluate_readback(op: str, plan: dict[str, Any], before: dict[str, Any], after: dict[str, Any], write_out: dict[str, Any]) -> None:
    errors: list[str] = list(write_out.get("errors") or [])
    if op == "upgrade":
        if not write_out.get("appliedCount"):
            if write_out.get("applied") and not any("不确定" in e for e in errors):
                errors.append("写请求结果不确定，未见确认生效")
            write_out["errors"] = errors
            write_out["verified"] = False
            write_out["ok"] = False
            return
        exp_before = before["exp"]
        exp_after = after["exp"]
        item_before = before.get("item3303")
        item_after = after.get("item3303")
        if exp_after <= exp_before:
            errors.append(f"写后回读 exp 未增加：{exp_before}->{exp_after}")
        last_attempt = next((a for a in reversed(write_out.get("attempts") or []) if a.get("ok")), None)
        if last_attempt and last_attempt.get("expAfter") != exp_after:
            errors.append(f"写后回读 exp 与最后回包不符：回包 {last_attempt.get('expAfter')}，回读 {exp_after}")
        if item_before is not None and item_after is not None:
            if item_after >= item_before:
                errors.append(f"写后回读道具 4:3303 未减少：{item_before}->{item_after}")
            write_out["item3303Before"] = item_before
            write_out["item3303After"] = item_after
            write_out["item3303Consumed"] = item_before - item_after
        write_out["expBefore"] = exp_before
        write_out["expAfter"] = exp_after
        write_out["expGained"] = exp_after - exp_before
        write_out["levelBefore"] = before["level"]
        write_out["levelAfter"] = after["level"]
        write_out["pointsBefore"] = before["points"]
        write_out["pointsAfter"] = after["points"]
        if any("异常" in e or "不符" in e or "未减少" in e or "未增加" in e for e in errors):
            write_out["verified"] = False
        else:
            write_out["verified"] = not errors
        write_out["ok"] = bool(write_out["verified"] and not errors)
    elif op == "save-plan":
        req = plan["request"]["payload"]
        if write_out.get("applied"):
            after_plan = next((p for p in after["plans"] if p["id"] == req["id"]), None)
            if after_plan is None:
                errors.append(f"写后回读缺少方案 {req['id']}")
            else:
                if after_plan["name"] != req["name"]:
                    errors.append(f"写后回读方案名称不符：{after_plan['name']!r} != {req['name']!r}")
                expected_nodes = sorted((n["talentId"], n["talentLv"]) for n in req["nodes"])
                actual_nodes = sorted((n["talentId"], n["talentLv"]) for n in after_plan["nodes"])
                if actual_nodes != expected_nodes:
                    errors.append(f"写后回读方案节点不符：{actual_nodes} != {expected_nodes}")
            if after["use"] != req["use"]:
                errors.append(f"写后回读使用方案不符：{after['use']} != {req['use']}")
            if after["points"] != before["points"] or after["exp"] != before["exp"]:
                errors.append("写后回读点数或经验发生变化")
            write_out["verified"] = not errors
            write_out["verifiedByReadback"] = not errors
            write_out["ok"] = not errors
        else:
            write_out["verified"] = False
            write_out["ok"] = False
    write_out["errors"] = errors


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="S4 赛季禁果圣树标准接口包装（默认只读）")
    ap.add_argument("--op", choices=["info", "upgrade", "save-plan"], default="info")
    ap.add_argument("--times", type=int, default=1, help="upgrade 在同一会话内连续升级次数（1-500，遇上限即停）")
    ap.add_argument("--plan-id", type=int, default=0, help="save-plan 方案位 0-9")
    ap.add_argument("--name", default="", help="save-plan 方案名称（1-7 字）")
    ap.add_argument("--nodes", default="", help="save-plan 加点，如 121:3,122:1；clear 表示清空")
    ap.add_argument("--use-plan", action="store_true", help="save-plan 时把该方案切换为使用中方案")
    ap.add_argument("--apply", action="store_true", help="真正发送写请求（需同时 --user-said）")
    ap.add_argument("--user-said", default="", help="用户明确指令原话（写操作必填）")
    ap.add_argument("--offline", action="store_true", help="离线模式：只读取 --state-file，不连接游戏")
    ap.add_argument("--state-file", default="", help="离线状态 JSON（sds0 回包或含 info/item3303/serverNow）")
    ap.add_argument("--out", default=DEFAULT_OUT, help="输出 JSON 路径（必须放仓库外）")
    ap.add_argument("--cdp", default="", help="CDP 地址（默认走 aoqi-api.py 默认值）")
    ap.add_argument("--headless", action="store_true", help="复用共享无头登录会话")
    ap.add_argument("--chromium", default="", help="Chromium 可执行文件路径")
    ap.add_argument("--wait-ms", type=int, default=15000, help="等待回包毫秒数（>=1）")
    return ap


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.wait_ms < 1:
        print("错误：--wait-ms 必须 >= 1", file=sys.stderr)
        return 2
    try:
        out_path = assert_outside_repo(args.out)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    if args.apply and not str(args.user_said or "").strip():
        print("错误：写操作必须提供 --user-said <用户原话>", file=sys.stderr)
        return 2
    if args.op in ("upgrade", "save-plan") and not args.apply and args.user_said:
        pass
    if args.offline and args.apply:
        print("错误：离线模式不能执行 --apply", file=sys.stderr)
        return 2
    if args.op == "upgrade" and not (1 <= args.times <= 500):
        print("错误：--times 须在 1..500", file=sys.stderr)
        return 2
    try:
        cfg = load_config()
    except ConfigError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    started = dt.datetime.now(dt.timezone.utc)
    timings: dict[str, float] = {}
    result: dict[str, Any] = {
        "op": args.op, "ok": False, "errors": [],
        "timings": timings, "userSaid": args.user_said if args.apply else None,
        "stateFile": args.state_file or None,
    }
    client = None
    try:
        if args.offline:
            if not args.state_file:
                raise RuntimeError("--offline 需要 --state-file")
            with open(args.state_file, encoding="utf-8") as f:
                raw_state = json.load(f)
            state = parse_state(raw_state, cfg)
        else:
            api = load_api_module()
            client = api.AQLibClient(
                cdp=args.cdp or None, headless=bool(args.headless),
                chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"),
                startup_timeout=60, settle_sec=0,
            )
            t0 = time.time()
            client.connect()
            timings["connectSec"] = round(time.time() - t0, 2)
            client.__enter__()
            t0 = time.time()
            raw_state = client.eval(build_state_js(args.wait_ms))
            timings["stateBeforeSec"] = round(time.time() - t0, 2)
            if not isinstance(raw_state, dict) or raw_state.get("__error") or raw_state.get("__timeout"):
                raise RuntimeError(f"读取禁果圣树状态失败：{raw_state!r}")
            state = parse_state(raw_state, cfg)
        result["stateBefore"] = state
        plan = build_plan(args.op, state, cfg, args)
        result["plan"] = plan
        result["command"] = (plan.get("request") or {}).get("cmd") or CMD_INFO
        if args.op == "info":
            result["ok"] = True
            result["summary"] = state
        elif not plan.get("allowed"):
            result["ok"] = True
            result["blocked"] = True
            result["summary"] = {"blockedReasons": plan.get("blockedReasons") or []}
        elif not args.apply:
            result["ok"] = True
            result["summary"] = {"wouldWrite": True, "request": plan.get("request")}
        else:
            if client is None:
                raise RuntimeError("离线模式不能执行 --apply")
            if args.op == "upgrade":
                write_out = do_upgrade(client, state, plan, args, timings)
            else:
                write_out = do_save(client, plan, args, timings)
            result.update(write_out)
            t0 = time.time()
            after_wrap = client.eval(build_state_js(args.wait_ms))
            timings["stateAfterSec"] = round(time.time() - t0, 2)
            if not isinstance(after_wrap, dict) or after_wrap.get("__error") or after_wrap.get("__timeout"):
                result["errors"].append(f"写后回读失败：{after_wrap!r}；已停止，禁止自动重试")
                result["ok"] = False
            else:
                after_state = parse_state(after_wrap, cfg)
                result["stateAfter"] = after_state
                evaluate_readback(args.op, plan, state, after_state, result)
                result["verified"] = bool(result.get("verified"))
                result["ok"] = bool(result.get("verified") and not result.get("errors"))
    except Exception as exc:
        result["errors"].append(f"{type(exc).__name__}: {exc}")
        result["ok"] = False
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass
    ended = dt.datetime.now(dt.timezone.utc)
    timings["totalSec"] = round((ended - started).total_seconds(), 2)
    WRITE_UTILS.finalize_write_result(result, action="请先只读复核写结果")
    WRITE_UTILS.atomic_write_json(out_path, result, indent=2)
    if args.op == "info":
        print(
            f"禁果圣树：等级 {state['level']}/{state['maxLevel']}，经验 {state['exp']}，"
            f"点数 {state['points']}，道具3303 {state.get('item3303')}，使用方案 {state['use']}"
        )
    elif result.get("blocked"):
        print("阻断：" + "；".join(str(x) for x in (result.get("summary") or {}).get("blockedReasons") or []))
    elif not args.apply:
        print(f"预览请求：{(plan.get('request') or {}).get('cmd')} {json.dumps((plan.get('request') or {}).get('payload'), ensure_ascii=False)}")
    else:
        print(
            f"执行结果：ok={result.get('ok')} verified={result.get('verified')} "
            f"level={result.get('levelBefore')}->{result.get('levelAfter')} "
            f"exp={result.get('expBefore')}->{result.get('expAfter')} "
            f"item3303={result.get('item3303Before')}->{result.get('item3303After')} "
            f"errors={result.get('errors')}"
        )
    for err in result.get("errors") or []:
        print(f"错误：{err}", file=sys.stderr)
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
