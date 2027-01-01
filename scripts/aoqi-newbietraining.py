#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""主线「逐梦之途」活动接口包装（活动 newbietraining，ACT_ID=5545）。

协议来源：H5 客户端 `js/activities/20260618/newbietraining.js` 的
`NT_Client`（继承 AQLib.ClientXT），全部通过 SocketClient 直发 XT 命令：

- 只读查询：`1034_2_0`，payload `{}`
- 写命令：
  - `1034_2_1` 切换地图 `{mapId}`
  - `1034_2_2` 移动节点 `{mapId, node}`
  - `1034_2_3` 普通关卡挑战 `{ci}`
  - `1034_2_4` Boss 关卡挑战 `{ci}`
  - `1034_2_5` 快速通过 `{ci}`
  - `1034_2_6` 开启宝箱 `{ci}`
  - `1034_2_7` 使用通行证挑战 `{ci}`
  - `1034_2_8` 观看视频通过 `{ci}`
  - `1034_2_20` 领取节点通关奖励 `{ci, mi, ni}`（mi=mapId，ni=nodeId）
  - `1034_2_21` 领取任务奖励 `{ci, tk: taskId}`
  - `1034_2_22` 完成引导任务 `{id}`
  - `1034_2_23` 老玩家补偿领取 `{ci, ch}`

安全约束：
1. 默认只读预览，只有显式 `--apply` 才发送写命令；
2. `--apply` 必须同时提供用户明确指令原话 `--user-said`；
3. 写前先读取一次状态并展示，写后重新读取 `1034_2_0` 回读校验；
4. 结果只写仓库外，不提交账号数据。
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


def _load_challenge_policy():
    path = os.path.join(HERE, "aoqi-challenge-policy.py")
    spec = importlib.util.spec_from_file_location("aoqi_challenge_policy_newbietraining", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


CHALLENGE_POLICY = _load_challenge_policy()


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_aoqi_newbietraining", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
REPO = os.path.dirname(HERE)
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-newbietraining.json")
DEFAULT_STRATEGY_OUT = os.path.join(os.path.dirname(REPO), "aoqi-challenge-strategy.json")
DEFAULT_OWNED = os.path.join(os.path.dirname(REPO), "aoqi-owned.json")
DEFAULT_TASK_CONFIG = os.path.join(HERE, "data", "newbietraining-tasks.json")
DEFAULT_STAGE_CONFIG = os.path.join(HERE, "data", "newbietraining-stages.json")
DEFAULT_EVO_CONFIG = os.path.join(REPO, "docs", "data", "pet-evo-config.json")

REWARD_KIND_LABELS = {
    "PetOpen": "开启进化",
    "PetGain": "直接获得",
    "PetGainNewHand": "新手直接获得",
}

ACTIVITY_NAME = "newbietraining"
ACT_ID = 5545

CMD_GET_INFO = "1034_2_0"
CMD_CHANGE_MAP = "1034_2_1"
CMD_MOVE = "1034_2_2"
CMD_CHALLENGE = "1034_2_3"
CMD_CHALLENGE_BOSS = "1034_2_4"
CMD_QUICK_PASS = "1034_2_5"
CMD_OPEN_BOX = "1034_2_6"
CMD_TRY_USE_PASS = "1034_2_7"
CMD_VIDEO = "1034_2_8"
CMD_PASS_NODE_REWARD = "1034_2_20"
CMD_TASK_PRIZE = "1034_2_21"
CMD_FINISH_INTRODUCE_TASK = "1034_2_22"
CMD_OLD_PLAYER_COMPENSATE = "1034_2_23"

COMMANDS = {
    "change-map": CMD_CHANGE_MAP,
    "move": CMD_MOVE,
    "challenge": CMD_CHALLENGE,
    "challenge-boss": CMD_CHALLENGE_BOSS,
    "quick-pass": CMD_QUICK_PASS,
    "open-box": CMD_OPEN_BOX,
    "try-use-pass": CMD_TRY_USE_PASS,
    "video": CMD_VIDEO,
    "pass-reward": CMD_PASS_NODE_REWARD,
    "task-prize": CMD_TASK_PRIZE,
    "finish-introduce": CMD_FINISH_INTRODUCE_TASK,
    "old-player-bonus": CMD_OLD_PLAYER_COMPENSATE,
}

OPS = ["info", "claimable", "claim-tasks", "auto-challenge", "set-formation", "enemy-team", "strategy", *COMMANDS.keys()]
READ_ONLY_OPS = ("info", "claimable", "enemy-team", "strategy")
BATTLE_OPS = ("challenge", "challenge-boss", "try-use-pass")

ERR_MESSAGES = {
    -1: "参数错误",
    -2: "未通过",
    -3: "当前地图ID错误",
    -4: "节点关卡进度错误",
    -5: "任务未通过",
    -6: "BATTLE_FAIL",
    -7: "已领取",
    -8: "UN_SUPPORT",
    -9: "战斗力不达标",
    -10: "非指引任务",
    -11: "TASK_COMPLETE",
}


class ConfigError(RuntimeError):
    """参数或配置错误。"""


def load_api_module():
    path = os.path.join(HERE, "aoqi-api.py")
    spec = importlib.util.spec_from_file_location("aoqi_api_for_newbietraining", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_challenge_module():
    path = os.path.join(HERE, "aoqi-challenge.py")
    spec = importlib.util.spec_from_file_location("aoqi_challenge_for_newbie", path)
    if spec is None or spec.loader is None:
        raise ConfigError(f"无法加载战斗日志解析模块：{path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_strategy_module():
    path = os.path.join(HERE, "aoqi-challenge-strategies.py")
    spec = importlib.util.spec_from_file_location("aoqi_challenge_strategies_for_newbie", path)
    if spec is None or spec.loader is None:
        raise ConfigError(f"无法加载官方攻略模块：{path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def save_server_battle_log(br: dict[str, Any], battle_log_dir: str, seq: int) -> tuple[str, dict[str, Any]]:
    """把服务端 br 保存为仓库外可回放日志，返回 (path, summary)。"""
    mod = load_challenge_module()
    log = mod.normalize_battle_log(br)
    os.makedirs(battle_log_dir, exist_ok=True)
    base = f"battle-{int(seq):03d}-{br.get('bi') or 'unknown'}"
    path = os.path.join(battle_log_dir, base + ".json")
    suffix = 1
    while os.path.exists(path):
        suffix += 1
        path = os.path.join(battle_log_dir, f"{base}-{suffix}.json")
    WRITE_UTILS.atomic_write_json(path, log, indent=1)
    return path, mod.summarize_battle_log(log)

def battle_result(raw: Any) -> dict[str, Any] | None:
    """响应里带 br 时返回战斗结果对象（br.win：0 胜 / 1 负）；否则返回 None。"""
    if not isinstance(raw, dict):
        return None
    br = raw.get("br")
    if isinstance(br, dict):
        return br
    return None


def classify_response(raw: Any) -> dict[str, Any]:
    # 战斗回包可能同时带 r=-6 / $ 等字段，但 br 才是有效战斗结果，不能当成协议错误。
    if isinstance(raw, dict) and not raw.get("__timeout") and not raw.get("__error"):
        if battle_result(raw) is not None:
            return {"ok": True, "definiteFail": False, "ambiguous": False,
                    "kind": "battle", "error": ""}
    # 其它响应历史兼容缺失 r / r=1，r=0 视为失败。
    return WRITE_UTILS.classify_write_resp(raw, require_r=False, allow_r_zero=False)


def response_ok(raw: Any) -> bool:
    return bool(classify_response(raw)["ok"])


def response_error(raw: Any) -> str:
    if not isinstance(raw, dict):
        return "empty response"
    if raw.get("__timeout"):
        return "timeout"
    if raw.get("__error"):
        return str(raw.get("__error"))
    br = battle_result(raw)
    if br is not None:
        win = br.get("win")
        try:
            code = int(win)
        except (TypeError, ValueError):
            return f"battle response win={win}"
        if code != 0:
            return f"battle lost（br.win={code}）"
        return "battle response"
    status = classify_response(raw)
    if status["ok"]:
        return "unknown"
    if status.get("kind") == "dollar":
        return f"server $={raw.get('$')}"
    if status.get("kind") == "r":
        r = raw.get("r")
        try:
            code = int(r)
        except (TypeError, ValueError):
            return f"server r={r}"
        return f"server r={code}（{ERR_MESSAGES.get(code, '未知错误')}）"
    return status.get("error") or "unknown"


def load_task_config(path: str = DEFAULT_TASK_CONFIG) -> dict[int, dict[str, Any]]:
    """读取从 H5 客户端 TASK_CONFIG 归档的任务配置（公开配置，不含账号数据）。"""
    try:
        data = WRITE_UTILS.load_json_object(path, label="逐梦之途任务配置")
    except ValueError as e:
        raise ConfigError(str(e)) from e
    tasks = data.get("tasks")
    if not isinstance(tasks, list):
        raise ConfigError(f"逐梦之途任务配置缺少 tasks 列表：{path}")
    out: dict[int, dict[str, Any]] = {}
    for index, raw in enumerate(tasks):
        if not isinstance(raw, dict):
            raise ConfigError(f"逐梦之途任务配置第 {index} 项必须是对象：{path}")
        if isinstance(raw.get("taskId"), bool):
            raise ConfigError(f"逐梦之途任务配置第 {index} 项 taskId 非法：{path}")
        try:
            tid = int(raw.get("taskId") or 0)
        except (TypeError, ValueError) as e:
            raise ConfigError(f"逐梦之途任务配置第 {index} 项 taskId 非法：{path}") from e
        if tid > 0:
            out[tid] = dict(raw)
    if not out:
        raise ConfigError("逐梦之途任务配置为空")
    return out


def load_stage_config(path: str = DEFAULT_STAGE_CONFIG) -> dict[int, list[dict[str, Any]]]:
    """读取从 H5 客户端 NODE_CONFIG / LEVEL_CONFIG 归档的逐梦之途关卡结构。"""
    try:
        data = WRITE_UTILS.load_json_object(path, label="逐梦之途关卡配置")
    except ValueError as e:
        raise ConfigError(str(e)) from e
    maps = data.get("maps")
    if not isinstance(maps, dict):
        raise ConfigError(f"逐梦之途关卡配置缺少 maps 对象：{path}")
    out: dict[int, list[dict[str, Any]]] = {}
    for key, nodes in maps.items():
        try:
            map_id = int(key)
        except (TypeError, ValueError) as e:
            raise ConfigError(f"逐梦之途关卡配置地图键非法：{key!r}：{path}") from e
        if not isinstance(nodes, list):
            raise ConfigError(f"逐梦之途关卡配置地图 {key} 节点必须是列表：{path}")
        normalized: list[dict[str, Any]] = []
        for index, node in enumerate(nodes):
            if not isinstance(node, dict):
                raise ConfigError(
                    f"逐梦之途关卡配置地图 {key} 第 {index} 个节点必须是对象：{path}")
            normalized.append(dict(node))
        if normalized:
            out[map_id] = normalized
    if not out:
        raise ConfigError("逐梦之途关卡配置为空")
    return out


def resolve_stage_level_team_id(
    stages: dict[int, list[dict[str, Any]]],
    map_id: int,
    node_id: int,
    level_index: int,
) -> int:
    """按地图/节点/1 基关卡序号从关卡配置解析敌方队伍 id（仅实战关卡）。"""
    nodes = stages.get(int(map_id))
    if not nodes:
        raise ConfigError(f"不存在地图 {map_id} 的关卡配置")
    node = next((n for n in nodes if int(n.get("nodeId") or 0) == int(node_id)), None)
    if node is None:
        raise ConfigError(f"地图 {map_id} 不存在节点 {node_id}")
    levels = list(node.get("levels") or [])
    idx = int(level_index) - 1
    if idx < 0 or idx >= len(levels):
        raise ConfigError(f"地图 {map_id} 节点 {node_id} 关卡序号必须在 1..{len(levels)}：{level_index}")
    level = levels[idx] or {}
    try:
        level_type = int(level.get("levelType") or 0)
    except (TypeError, ValueError):
        level_type = 0
    if level_type not in (1, 5):
        raise ConfigError(
            f"地图 {map_id} 节点 {node_id} 第 {level_index} 关类型为 {level.get('levelType')}，不是可解析敌队的实战关卡"
        )
    text = str(level.get("typeParams") or "").strip()
    if not text.isdigit() or int(text) <= 0:
        raise ConfigError(
            f"地图 {map_id} 节点 {node_id} 第 {level_index} 关 typeParams 不是有效敌方队伍 id：{text!r}"
        )
    return int(text)


def parse_maps(text: str | None) -> list[int]:
    raw = str(text or "").strip()
    parts = [x.strip() for x in raw.split(",") if x.strip()] if raw else []
    if not parts:
        return [1, 2, 3, 4, 5, 6]
    out: list[int] = []
    for part in parts:
        try:
            mid = int(part)
        except ValueError as e:
            raise ConfigError(f"--maps 含非法地图 id：{part}") from e
        if mid < 1 or mid > 6:
            raise ConfigError(f"--maps 地图 id 必须在 1..6：{mid}")
        if mid not in out:
            out.append(mid)
    return out


def map_node_list(raw: Any, map_id: int) -> list[Any]:
    if not isinstance(raw, dict):
        return []
    val = raw.get(f"m{map_id}")
    return list(val) if isinstance(val, list) else []


def map_progress(raw: Any, map_id: int, node_index: int) -> int:
    if not isinstance(raw, dict):
        return 0
    ps = raw.get("ps")
    if not isinstance(ps, list) or node_index < 0 or node_index >= len(ps):
        return 0
    try:
        return int(ps[node_index] or 0)
    except (TypeError, ValueError):
        return 0


def _state_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def verify_op_effect_by_state(
    op: str,
    payload: Any,
    before_raw: Any,
    after_raw: Any,
) -> bool:
    """用写前/写后 1034_2_0 状态变化确认不确定写是否实际生效。"""
    if not isinstance(before_raw, dict) or not isinstance(after_raw, dict):
        return False
    if not response_ok(after_raw):
        return False
    pl = payload if isinstance(payload, dict) else {}
    if op == "change-map":
        map_id = _state_int(pl.get("mapId"))
        return map_id is not None and _state_int(after_raw.get("curm")) == map_id
    if op == "move":
        map_id = _state_int(pl.get("mapId"))
        node = _state_int(pl.get("node"))
        return (
            map_id is not None and node is not None
            and _state_int(after_raw.get("curm")) == map_id
            and _state_int(after_raw.get("curn")) == node
        )
    if op == "pass-reward":
        map_id = _state_int(pl.get("mi"))
        node = _state_int(pl.get("ni"))
        if map_id is None or node is None:
            return False
        flags_before = map_node_list(before_raw, map_id)
        flags_after = map_node_list(after_raw, map_id)
        idx = node - 1
        if 0 <= idx < len(flags_after):
            before_flag = bool(flags_before[idx]) if idx < len(flags_before) else False
            if bool(flags_after[idx]) and not before_flag:
                return True
        # nodeId 与 nodeIndex 不一定相同；当前节点匹配且恰有节点位翻真时也视为生效。
        return (
            _state_int(after_raw.get("curn")) == node
            and any(bool(flags_after[i]) and not (bool(flags_before[i]) if i < len(flags_before) else False)
                    for i in range(len(flags_after)))
        )
    if op == "task-prize":
        tk = _state_int(pl.get("tk"))
        if tk is None:
            return False
        return any(_state_int(x) == tk for x in (after_raw.get("tr") or []))
    if op == "finish-introduce":
        guide_id = _state_int(pl.get("id"))
        if guide_id is None:
            return False
        states = after_raw.get("in")
        return isinstance(states, list) and 0 <= guide_id < len(states) and bool(states[guide_id])
    if op == "old-player-bonus":
        ch = _state_int(pl.get("ch"))
        if ch is None:
            return False
        key = f"ohp{ch}"
        if key not in after_raw:
            return False
        return before_raw.get(key) != after_raw.get(key)
    if op in ("open-box", "quick-pass", "try-use-pass", "challenge", "challenge-boss", "video"):
        ps_before = before_raw.get("ps")
        ps_after = after_raw.get("ps")
        if isinstance(ps_before, list) and isinstance(ps_after, list):
            if len(ps_after) > len(ps_before):
                return True
            for b, a in zip(ps_before, ps_after):
                bi, ai = _state_int(b), _state_int(a)
                if bi is not None and ai is not None and ai > bi:
                    return True
        map_id = _state_int(after_raw.get("curm")) or _state_int(before_raw.get("curm"))
        if map_id is None:
            return False
        flags_before = map_node_list(before_raw, map_id)
        flags_after = map_node_list(after_raw, map_id)
        for i, flag in enumerate(flags_after):
            was = bool(flags_before[i]) if i < len(flags_before) else False
            if bool(flag) and not was:
                return True
        return False
    return False


def load_pet_name_index(path: str | None = None) -> dict[int, str]:
    """读取官方 pet-evo-config.json，返回 raceId -> 精灵名，用于把奖励编号翻译成人名/精灵名。"""
    target = path or DEFAULT_EVO_CONFIG
    try:
        data = WRITE_UTILS.load_json_object(target, label="官方精灵进化配置")
        entries = data.get("entries")
        if not isinstance(entries, dict):
            raise ValueError(f"官方精灵进化配置缺少 entries 对象：{target}")
        out: dict[int, str] = {}
        for key, row in entries.items():
            if not isinstance(row, dict):
                raise ValueError(f"官方精灵进化配置 entries[{key!r}] 必须是对象：{target}")
            raw_rid = row.get("raceId")
            if raw_rid is None:
                continue
            if isinstance(raw_rid, bool):
                raise ValueError(f"官方精灵进化配置 entries[{key!r}].raceId 非法：{target}")
            try:
                rid = int(raw_rid)
            except (TypeError, ValueError) as e:
                raise ValueError(f"官方精灵进化配置 entries[{key!r}].raceId 非法：{target}") from e
            name = str(row.get("name") or "").strip()
            if rid > 0 and name:
                out[rid] = name
        return out
    except ValueError as e:
        raise ConfigError(str(e)) from e


def load_evo_entries(path: str | None = None) -> dict[str, dict[str, Any]]:
    """读取官方 pet-evo-config.json 的 entries（raceId -> 官方进化/新获得配置）。"""
    target = path or DEFAULT_EVO_CONFIG
    try:
        data = WRITE_UTILS.load_json_object(target, label="官方精灵进化配置")
        entries = data.get("entries")
        if not isinstance(entries, dict):
            raise ValueError(f"官方精灵进化配置缺少 entries 对象：{target}")
        for key, row in entries.items():
            if not isinstance(row, dict):
                raise ValueError(f"官方精灵进化配置 entries[{key!r}] 必须是对象：{target}")
        return entries
    except ValueError as e:
        raise ConfigError(str(e)) from e


def describe_reward_code(code: Any, name_index: dict[int, str] | None = None,
                         evo_entries: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    """把 finishBonus 这类奖励编号翻译为可读名称，保留原始编号便于追溯。

    支持 PetOpen:<raceId> / PetGain:<raceId> / PetGainNewHand:<raceId>:<n> 等宠物类奖励；
    PetOpen 额外读取官方 pet-evo-config 的 evoType：evoType=3（新获得或进化）标记
    `directNewGain=True` 并在文案提示“可直接新获得”，避免把可领取精灵误当缺精灵阻塞；
    未收录或非宠物奖励原样保留，不猜测名称。
    """
    raw = str(code or "").strip()
    names = name_index if isinstance(name_index, dict) else load_pet_name_index()
    evos = evo_entries if isinstance(evo_entries, dict) else load_evo_entries()
    items: list[dict[str, Any]] = []
    labels: list[str] = []
    for token in [x.strip() for x in raw.split("#") if x.strip()]:
        parts = token.split(":")
        kind = parts[0] if parts else ""
        rid: int | None = None
        if len(parts) > 1 and str(parts[1]).isdigit():
            rid = int(parts[1])
        kind_label = REWARD_KIND_LABELS.get(kind, "")
        pet_name = names.get(rid) if rid is not None else None
        evo = evos.get(str(rid)) if rid is not None and isinstance(evos.get(str(rid)), dict) else {}
        evo_type = int(evo.get("evoType") or 0) if evo else 0
        evo_label = str(evo.get("evoTypeLabel") or "")
        direct_new = bool(kind == "PetOpen" and (evo_type in (1, 3) or "新获得" in evo_label))
        if kind == "PetOpen" and direct_new and pet_name:
            label = f"{kind_label} / 可直接新获得 {pet_name}（{token}，evoType={evo_type}）"
        elif kind_label and pet_name:
            label = f"{kind_label} {pet_name}（{token}）"
        elif pet_name:
            label = f"{pet_name}（{token}）"
        else:
            label = token
        item = {"raw": token, "kind": kind, "kindLabel": kind_label, "raceId": rid,
                "petName": pet_name, "label": label}
        if kind == "PetOpen":
            item.update({"evoType": evo_type or None, "evoTypeLabel": evo_label or None,
                         "directNewGain": direct_new})
        items.append(item)
        labels.append(label)
    return {
        "raw": raw,
        "items": items,
        "names": [it["petName"] for it in items if it.get("petName")],
        "directNewGain": any(it.get("directNewGain") for it in items),
        "label": "、".join(labels) if labels else raw,
    }


def build_auto_plan(raw: Any, stages: dict[int, list[dict[str, Any]]], maps: list[int]) -> list[dict[str, Any]]:
    """只读列出按配置仍需处理的节点；不修改账号状态。"""
    plan: list[dict[str, Any]] = []
    if not isinstance(raw, dict) or not response_ok(raw):
        return plan
    for map_id in maps:
        nodes = stages.get(map_id) or []
        passed_flags = map_node_list(raw, map_id)
        for node in nodes:
            idx = int(node.get("nodeIndex") or 0) - 1
            already = bool(passed_flags[idx]) if 0 <= idx < len(passed_flags) else False
            if already:
                continue
            # ps 只对当前地图有效；未切换到的地图不能拿当前地图进度套用。
            done = map_progress(raw, map_id, idx) if raw.get("curm") == map_id else 0
            total = len(node.get("levels") or [])
            bonus_desc = describe_reward_code(node.get("finishBonus") or "")
            plan.append({
                "mapId": map_id,
                "nodeId": node.get("nodeId"),
                "name": node.get("name"),
                "nodeIndex": idx + 1,
                "doneLevels": done,
                "totalLevels": total,
                "finishBonus": node.get("finishBonus") or "",
                "finishBonusLabel": bonus_desc["label"],
                "finishBonusDirectNewGain": bool(bonus_desc.get("directNewGain")),
            })
    return plan


def parse_progress(value: Any) -> tuple[int, int]:
    text = str(value or "").strip()
    if not text or ":" not in text:
        return 0, 0
    a, b = text.split(":", 1)
    try:
        return int(a), int(b)
    except ValueError:
        return 0, 0


def build_claim_plan(raw_state: Any, tasks: dict[int, dict[str, Any]]) -> list[dict[str, Any]]:
    """按当前 1034_2_0 回包列出已完成且未领取的固定任务奖励。"""
    if not isinstance(raw_state, dict) or not response_ok(raw_state):
        return []
    claimed = {int(x) for x in (raw_state.get("tr") or []) if str(x).isdigit()}
    plan: list[dict[str, Any]] = []
    for raw in sorted(tasks.values(), key=lambda x: int(x["taskId"])):
        tid = int(raw["taskId"])
        reward = str(raw.get("reward") or "").strip()
        if not reward:
            continue
        cur, target = parse_progress(raw_state.get(f"tk{tid}", ""))
        if target <= 0 or cur < target or tid in claimed:
            continue
        plan.append({
            "taskId": tid,
            "desc": raw.get("desc") or "",
            "progress": cur,
            "target": target,
            "progressText": f"{cur}/{target}",
            "reward": reward,
            "rewardText": raw.get("rewardText") or reward,
        })
    return plan


def build_action(
    op: str,
    *,
    map_id: int | None = None,
    node: int | None = None,
    task_id: int | None = None,
    guide_id: int | None = None,
    ch: int | None = None,
    ci: str | None = None,
) -> dict[str, Any]:
    """按客户端 NT_Client 协议生成写命令 payload；只构造不发送。"""
    if op in ("info", "claimable"):
        return {"op": op, "cmd": CMD_GET_INFO, "payload": {}, "requiresCi": False}
    if op == "claim-tasks":
        return {"op": op, "cmd": CMD_TASK_PRIZE, "payload": {}, "requiresCi": True, "batch": True}
    if op not in COMMANDS:
        raise ConfigError(f"不支持的操作：{op}（可选：{', '.join(OPS)}）")
    cmd = COMMANDS[op]
    payload: dict[str, Any] = {}
    requires_ci = False
    if op == "change-map":
        if map_id is None:
            raise ConfigError("change-map 需要 --map-id")
        payload = {"mapId": int(map_id)}
    elif op == "move":
        if map_id is None or node is None:
            raise ConfigError("move 需要 --map-id 和 --node")
        payload = {"mapId": int(map_id), "node": int(node)}
    elif op in ("challenge", "challenge-boss", "quick-pass", "open-box", "try-use-pass", "video"):
        requires_ci = True
    elif op == "pass-reward":
        if map_id is None or node is None:
            raise ConfigError("pass-reward 需要 --map-id 和 --node")
        requires_ci = True
        payload = {"mi": int(map_id), "ni": int(node)}
    elif op == "task-prize":
        if task_id is None:
            raise ConfigError("task-prize 需要 --task-id")
        requires_ci = True
        payload = {"tk": int(task_id)}
    elif op == "finish-introduce":
        if guide_id is None:
            raise ConfigError("finish-introduce 需要 --guide-id")
        payload = {"id": int(guide_id)}
    elif op == "old-player-bonus":
        if ch is None:
            raise ConfigError("old-player-bonus 需要 --ch")
        requires_ci = True
        payload = {"ch": int(ch)}
    if ci:
        text = str(ci).strip()
        payload["ci"] = int(text) if text.isdigit() else ci
        requires_ci = False
    return {
        "op": op,
        "cmd": cmd,
        "payload": payload,
        "requiresCi": requires_ci,
        "helperFormation": op == "try-use-pass",
        "activity": ACTIVITY_NAME,
        "actId": ACT_ID,
    }


def parse_state(raw: Any, tasks: dict[int, dict[str, Any]] | None = None) -> dict[str, Any]:
    """把 1034_2_0 回包整理成可读状态，同时保留关键原始字段。"""
    if not isinstance(raw, dict):
        return {"ok": False, "error": "empty response", "raw": raw}
    ok = response_ok(raw)
    out: dict[str, Any] = {
        "ok": ok,
        "error": None if ok else response_error(raw),
        "r": raw.get("r"),
        "currentMap": raw.get("curm"),
        "currentNode": raw.get("curn"),
        "nodeLevelProgress": raw.get("ps"),
        "nodePassStates": {},
        "mapNodes": {},
        "newbieFlag": raw.get("nh"),
        "lingchuBattlePower": raw.get("lczdl"),
        "taskRewardClaimed": raw.get("tr") or [],
        "tasks": {},
        "introStates": raw.get("in") or [],
        "currentNodePetOpen": raw.get("curpo") or [],
        "currentNodePetGain": raw.get("curpg") or [],
        "oldPlayerBonus": {},
    }
    for key in sorted(k for k in raw if isinstance(k, str) and k.startswith("m") and k[1:].isdigit()):
        val = raw.get(key)
        out["mapNodes"][key] = val if isinstance(val, list) else []
        out["nodePassStates"][key] = {
            "total": len(val) if isinstance(val, list) else 0,
            "passed": sum(1 for x in val if x is True),
        }
    for key in sorted(k for k in raw if isinstance(k, str) and k.startswith("tk") and k[2:].isdigit()):
        out["tasks"][key] = raw.get(key)
    for key in sorted(k for k in raw if isinstance(k, str) and k.startswith("ohp") and k[3:].isdigit()):
        out["oldPlayerBonus"][key] = raw.get(key)
    if tasks is not None:
        plan = build_claim_plan(raw, tasks)
        out["claimableCount"] = len(plan)
        out["claimableTasks"] = plan
        out["claimableRewardSummary"] = {}
        for item in plan:
            key = item["rewardText"]
            out["claimableRewardSummary"][key] = out["claimableRewardSummary"].get(key, 0) + 1
        out["claimedTaskIds"] = sorted({int(x) for x in (raw.get("tr") or []) if str(x).isdigit()})
    return out


def build_js(action: dict[str, Any] | None, apply: bool, wait_ms: int) -> str:
    cfg = {
        "command": action.get("cmd") if action else None,
        "payload": (action or {}).get("payload") or {},
        "requiresCi": bool((action or {}).get("requiresCi")),
        "helperFormation": bool((action or {}).get("helperFormation")),
        "fixedCi": ((action or {}).get("payload") or {}).get("ci") or None,
        "apply": bool(apply),
        "waitMs": max(1000, int(wait_ms)),
    }
    return WRITE_UTILS.inject_write_resp_classifier(r"""
(async () => {
  const A = window.AQLib;
  const cfg = __CONFIG__;
  __WRITE_RESP_CLASSIFIER__
  const out = {
    ok: false,
    applied: !!cfg.apply,
    infoCmd: '1034_2_0',
    command: cfg.command || null,
    payload: cfg.payload || null,
    requiresCi: !!cfg.requiresCi,
    before: null,
    response: null,
    after: null,
    errors: [],
  };
  const sock = A && A.SocketClient && A.SocketClient.instance;
  function xt(cmd, payload) {
    return new Promise((resolve) => {
      let done = false;
      const on = (e) => {
        if (done) return;
        done = true;
        cleanup();
        resolve((e && e.params) ? e.params : (e || {}));
      };
      const cleanup = () => {
        try { sock.removeEventListener(cmd, on); } catch (e) {}
        clearTimeout(t);
      };
      const t = setTimeout(() => {
        if (done) return;
        done = true;
        cleanup();
        resolve({ __timeout: true });
      }, cfg.waitMs);
      try {
        sock.addEventListener(cmd, on);
        sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, payload);
      } catch (e) {
        if (done) return;
        done = true;
        cleanup();
        resolve({ __error: (e && e.message) || String(e) });
      }
    });
  }
  function freshCi() {
    if (!A.ActUtil || typeof A.ActUtil.getNewChangeSetId !== 'function') {
      throw new Error('AQLib.ActUtil.getNewChangeSetId 不可用');
    }
    return A.ActUtil.getNewChangeSetId();
  }
  function withFsvc() {
    return new Promise((resolve, reject) => {
      try {
        if (typeof A.forSvc !== 'function') throw new Error('AQLib.forSvc 不可用');
        A.forSvc(A.ServiceConfig.FormationService, resolve);
      } catch (e) { reject(e); }
    });
  }
  function ok(r) {
    if (!r || r.__timeout || r.__error) return false;
    if (r.br && typeof r.br === 'object') return true;
    return classifyWriteResp(r, false, false).ok;
  }
  try {
    if (!sock) throw new Error('SocketClient 未就绪');
    out.before = await xt('1034_2_0', {});
    out.beforeOk = ok(out.before);
    if (!out.beforeOk) out.errors.push('getInfo 失败：' + JSON.stringify(out.before).slice(0, 300));
    if (cfg.apply && cfg.command) {
      if (out.beforeOk) {
        let payload = Object.assign({}, cfg.payload || {});
        if (cfg.helperFormation) {
          const svc = await withFsvc();
          const f = svc.getCurrentFormation();
          const formObj = f.toServerObj();
          payload = Object.assign({}, formObj, cfg.payload || {});
        }
        if (cfg.requiresCi && !payload.ci) payload.ci = freshCi();
        out.payload = payload;
        out.response = await xt(cfg.command, payload);
        out.responseOk = ok(out.response);
        if (!out.responseOk) out.errors.push('写命令失败：' + JSON.stringify(out.response).slice(0, 300));
        out.after = await xt('1034_2_0', {});
        out.afterOk = ok(out.after);
        if (!out.afterOk) out.errors.push('写后回读失败：' + JSON.stringify(out.after).slice(0, 300));
      } else {
        out.errors.push('写前状态读取失败，已拒绝发送写请求');
      }
    }
    out.ok = out.errors.length === 0 && out.beforeOk && (!cfg.apply || !!out.responseOk);
  } catch (e) {
    out.errors.push('fatal: ' + ((e && e.message) || String(e)));
    out.ok = false;
  }
  return out;
})()
""".replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False)))


def build_claim_tasks_js(task_ids: list[int], wait_ms: int) -> str:
    cfg = {"taskIds": [int(x) for x in task_ids], "waitMs": max(1000, int(wait_ms))}
    return WRITE_UTILS.inject_write_resp_classifier(r"""
(async () => {
  const A = window.AQLib;
  const cfg = __CONFIG__;
  __WRITE_RESP_CLASSIFIER__
  const out = { ok: false, applied: true, command: '1034_2_21', taskIds: cfg.taskIds, claims: [], after: null, errors: [] };
  const sock = A && A.SocketClient && A.SocketClient.instance;
  function xt(cmd, payload) {
    return new Promise((resolve) => {
      let done = false;
      const on = (e) => {
        if (done) return;
        done = true;
        cleanup();
        resolve((e && e.params) ? e.params : (e || {}));
      };
      const cleanup = () => {
        try { sock.removeEventListener(cmd, on); } catch (e) {}
        clearTimeout(t);
      };
      const t = setTimeout(() => {
        if (done) return;
        done = true;
        cleanup();
        resolve({ __timeout: true });
      }, cfg.waitMs);
      try {
        sock.addEventListener(cmd, on);
        sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, payload);
      } catch (e) {
        if (done) return;
        done = true;
        cleanup();
        resolve({ __error: (e && e.message) || String(e) });
      }
    });
  }
  function freshCi() {
    if (!A.ActUtil || typeof A.ActUtil.getNewChangeSetId !== 'function') {
      throw new Error('AQLib.ActUtil.getNewChangeSetId 不可用');
    }
    return A.ActUtil.getNewChangeSetId();
  }
  function ok(r) {
    if (!r || r.__timeout || r.__error) return false;
    if (r.br && typeof r.br === 'object') return true;
    return classifyWriteResp(r, false, false).ok;
  }
  try {
    if (!sock) throw new Error('SocketClient 未就绪');
    if (!Array.isArray(cfg.taskIds) || cfg.taskIds.length === 0) {
      throw new Error('没有可领取任务');
    }
    for (const taskId of cfg.taskIds) {
      const response = await xt('1034_2_21', { ci: freshCi(), tk: taskId });
      const passed = ok(response);
      out.claims.push({ taskId: taskId, ok: passed, response: response });
      if (!passed) {
        out.errors.push('任务 ' + taskId + ' 领取失败：' + JSON.stringify(response).slice(0, 300));
        break;
      }
    }
    out.after = await xt('1034_2_0', {});
    out.afterOk = ok(out.after);
    if (!out.afterOk) out.errors.push('写后回读失败：' + JSON.stringify(out.after).slice(0, 300));
    out.ok = out.errors.length === 0 && out.afterOk && out.claims.every((x) => x.ok);
  } catch (e) {
    out.errors.push('fatal: ' + ((e && e.message) || String(e)));
    out.ok = false;
  }
  return out;
})()
""".replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False)))

def build_enemy_team_js(team_id: int) -> str:
    """查询敌方队伍配置并解析成可与离线阵容脚本对接的 pose 结构（只读）。"""
    tid = int(team_id)
    if tid <= 0:
        raise ConfigError(f"敌方队伍 id 必须为正整数：{team_id!r}")
    return r"""
(async () => {
  const A = window.AQLib;
  const teamId = __TEAM_ID__;
  return await new Promise((resolve) => {
    let done = false;
    const timer = setTimeout(() => {
      if (!done) { done = true; resolve({ ok: false, error: 'timeout' }); }
    }, 8000);
    const finish = (value) => {
      if (done) return;
      done = true;
      clearTimeout(timer);
      resolve(value);
    };
    try {
      if (!A || !A.forSvc || !A.ServiceConfig) {
        finish({ ok: false, error: 'AQLib 未就绪' });
        return;
      }
      A.forSvc(A.ServiceConfig.ConfigureFormation, (fs) => {
        A.forSvc(A.ServiceConfig.PetDictionaryDataService, (ds) => {
          try {
            const r = fs.getFormationObjByTeamId(teamId);
            if (!r) {
              finish({ ok: false, teamId, error: '敌方队伍配置为空' });
              return;
            }
            const ps = String(r.ps || '').split('#');
            const byId = {};
            (r.pets || []).forEach((p) => { byId[p.id] = p; });
            const pose = [];
            for (let i = 0; i < ps.length; i++) {
              const raw = ps[i];
              const v = parseInt(raw, 10);
              const ent = { slot: i + 1, raw, pet: null };
              if (v > 0 && byId[v]) {
                const p = byId[v];
                let d = null;
                try { d = ds.getDataItemByRaceId(p.r); } catch (e) {}
                ent.pet = {
                  teamPetId: p.id,
                  raceId: p.r,
                  name: (d && (d._orgName || d.name)) || p.n || '',
                  attr: (d && (d._att1Desc || d.att1Desc || d._attribute1)) || '',
                  job: d ? (d._job !== undefined ? d._job : (d.job !== undefined ? d.job : null)) : null,
                  pos: (d && (d._positionDesc || d.positionDesc)) || ''
                };
              }
              pose.push(ent);
            }
            finish({
              ok: true,
              teamId,
              ps: r.ps,
              heroSkill: r.heroSkill,
              pcs: r.pcs,
              transformSkill: r.transformSkill,
              addpi: r.addpi,
              pose
            });
          } catch (e) {
            finish({ ok: false, teamId, error: String((e && e.message) || e) });
          }
        });
      });
    } catch (e) {
      finish({ ok: false, teamId, error: String((e && e.message) || e) });
    }
  });
})()
""".replace("__TEAM_ID__", json.dumps(tid))


def build_formation_js(
    ps: str,
    wait_ms: int = 10000,
    *,
    hero_skill: int | None = None,
    psychics_skill: int | None = None,
    affix_attribute_id: int | None = None,
    transform_target: int | None = None,
) -> str:
    """把指定 9 槽阵型串写入当前阵型（FormationService 2_2_14），回读并校验。

    省略 hero_skill / psychics_skill / affix_attribute_id 时沿用当前阵型；
    传入时一并写入，避免换阵后英雄技或阵法属性被静默清空。
    transform_target 非空时把当前阵型的赋能技指定到该精灵实例 id（写入 tsd 目标）。
    """
    text = str(ps or "").strip()
    parts = text.split("#") if text else []
    if len(parts) != 9 or not all(p.isdigit() for p in parts):
        raise ConfigError(f"阵型串格式应为 9 段数字：{ps!r}")
    if affix_attribute_id is not None and not (0 <= int(affix_attribute_id) <= 9):
        raise ConfigError(f"阵法属性 id 应为 0..9：{affix_attribute_id!r}")
    if transform_target is not None and int(transform_target) <= 0:
        raise ConfigError(f"赋能技目标精灵 id 应为正整数：{transform_target!r}")
    cfg = {
        "ps": text,
        "waitMs": max(1000, int(wait_ms)),
        "heroSkill": int(hero_skill) if hero_skill is not None else None,
        "psychicsSkill": int(psychics_skill) if psychics_skill is not None else None,
        "affixAttributeId": int(affix_attribute_id) if affix_attribute_id is not None else None,
        "transformTarget": int(transform_target) if transform_target is not None else None,
    }
    return r"""
(async () => {
  return await new Promise((resolve) => {
    const A = window.AQLib;
    const cfg = __CONFIG__;
    const sock = A && A.SocketClient && A.SocketClient.instance;
    if (!sock) { resolve({ ok: false, error: 'SocketClient 未就绪', svc_ps: null }); return; }
    try {
      if (typeof A.forSvc !== 'function') throw new Error('AQLib.forSvc 不可用');
      A.forSvc(A.ServiceConfig.FormationService, (svc) => {
        let done = false;
        let timer = null;
        function finish(extra) {
          if (done) return;
          done = true;
          try { sock.removeEventListener('2_2_14', onEvt); } catch (e) {}
          if (timer) clearTimeout(timer);
          setTimeout(() => {
            try {
              const f = svc.getCurrentFormation();
              const got = String(f.ps || '');
              const matched = got === String(cfg.ps);
              const gotTransform = (f && typeof f.transformSkillToString === 'function') ? String(f.transformSkillToString()) : '';
              const evtFl = extra && extra.params && Array.isArray(extra.params.fl) ? extra.params.fl : [];
              const evtTsd = evtFl.length && evtFl[0] ? String(evtFl[0].tsd || '') : '';
              const transformNeedle = cfg.transformTarget === null ? '' : ('&' + cfg.transformTarget + ':0');
              const transformMatched = cfg.transformTarget === null
                || gotTransform.indexOf(transformNeedle) >= 0 || evtTsd.indexOf(transformNeedle) >= 0;
              resolve(Object.assign({
                ok: matched && transformMatched && !(extra && extra.error),
                svc_ps: got,
                svc_power: svc.formationBattlePower,
                svc_hero_skill: f.heroSkill,
                svc_psychics_skill: f.psychicsSkill,
                svc_affix: f.affixAttributeId,
                svc_transform: gotTransform,
                event_transform: evtTsd,
                error: (extra && extra.error) || (matched ? null : 'readback-mismatch')
                  || (transformMatched ? null : 'transform-readback-mismatch'),
              }, extra || {}));
            } catch (e) {
              resolve({ ok: false, svc_ps: null, error: String((e && e.message) || e) });
            }
          }, 500);
        }
        function onEvt(ev) {
          const p = (ev && ev.params) ? ev.params : null;
          finish({ event: true, params: p });
        }
        try {
          const f0 = svc.getCurrentFormation();
          const planId = svc.getCurrentFormationPlanId();
          sock.addEventListener('2_2_14', onEvt, null);
          timer = setTimeout(() => finish({ timeout: true, error: 'timeout' }), cfg.waitMs);
          let transform = (f0 && typeof f0.transformSkillToString === 'function') ? f0.transformSkillToString() : '';
          if (cfg.transformTarget !== null) {
            let skillId = 0;
            try {
              const ti = f0.transformSkillInfo || f0._transformSkillInfo;
              skillId = Number((ti && (ti.transformSkill || ti._transformSkill)) || 0);
            } catch (e) {}
            if (!(skillId > 0)) skillId = parseInt(String(transform).split('&')[0], 10) || 0;
            if (!(skillId > 0)) throw new Error('当前阵型没有可指定的赋能技');
            transform = String(skillId) + '&' + cfg.transformTarget + ':0';
          }
          const heroSkill = cfg.heroSkill !== null ? cfg.heroSkill : f0.heroSkill;
          const psychicsSkill = cfg.psychicsSkill !== null ? cfg.psychicsSkill : f0.psychicsSkill;
          const affixAttributeId = cfg.affixAttributeId !== null ? cfg.affixAttributeId : f0.affixAttributeId;
          svc.setFormPositionWithPlans(
            [f0.id], [planId], [cfg.ps],
            [affixAttributeId], [heroSkill], [psychicsSkill], [transform]
          );
        } catch (e) {
          finish({ error: String((e && e.message) || e) });
        }
      });
    } catch (e) {
      resolve({ ok: false, svc_ps: null, error: String((e && e.message) || e) });
    }
  });
})()
""".replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False))

def formation_ps_diff(requested: str, actual: Any) -> dict[str, Any] | None:
    """比较请求阵型与回读阵型，返回按 1 基槽位编号的差异；回读缺失或格式异常返回 None。"""
    if not isinstance(actual, str):
        return None
    try:
        req_parts = [int(x) for x in str(requested or "").split("#")]
        act_parts = [int(x) for x in actual.split("#")]
    except (TypeError, ValueError):
        return None
    if len(req_parts) != 9 or len(act_parts) != 9:
        return None
    changed: list[dict[str, Any]] = []
    dropped: list[dict[str, Any]] = []
    unexpected: list[dict[str, Any]] = []
    for idx, (req, act) in enumerate(zip(req_parts, act_parts)):
        if req == act:
            continue
        item = {"slot": idx + 1, "requested": req, "actual": act}
        changed.append(item)
        if req != 0 and act == 0:
            dropped.append(item)
        elif req == 0 and act != 0:
            unexpected.append(item)
    return {"changed": changed, "dropped": dropped, "unexpected": unexpected}


def load_owned_pets(path: str) -> list[dict[str, Any]]:
    """读取仓库外 aoqi-owned.json 的 pets 列表；文件缺失时返回空列表，损坏直接报错。"""
    if not os.path.exists(path):
        return []
    try:
        data = WRITE_UTILS.load_json_file(path, label="拥有精灵快照")
    except ValueError as exc:
        raise ConfigError(str(exc)) from exc
    if isinstance(data, dict):
        pets = data.get("pets")
    elif isinstance(data, list):
        pets = data
    else:
        raise ConfigError(f"拥有精灵快照必须是对象或数组：{path}")
    if not isinstance(pets, list):
        raise ConfigError(f"拥有精灵快照缺少 pets 列表：{path}")
    try:
        return WRITE_UTILS.require_object_list(pets, label="拥有精灵快照 pets", source=path)
    except ValueError as exc:
        raise ConfigError(str(exc)) from exc


MAX_FORMATION_ACTIVE_SLOTS = 7


def validate_formation_contracts(ps: str, owned_pets: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """校验阵型有效位数量与契约兽：九宫格 9 槽最多 7 只上阵，契约兽必须与召唤师同时上阵。"""
    try:
        parts = [int(x) for x in str(ps or "").split("#")]
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"阵型串格式应为 9 段数字：{ps!r}") from exc
    if len(parts) != 9:
        raise ConfigError(f"阵型串格式应为 9 段数字：{ps!r}")
    active = [pid for pid in parts if pid > 0]
    if len(active) > MAX_FORMATION_ACTIVE_SLOTS:
        raise ConfigError(
            f"阵型最多只能上阵 {MAX_FORMATION_ACTIVE_SLOTS} 只精灵（9 槽中最多 7 个有效位，服务端只接收 7 只），"
            f"当前 {len(active)} 只：{ps!r}"
        )
    by_id: dict[int, dict[str, Any]] = {}
    for pet in owned_pets or []:
        try:
            pid = int(pet.get("id") or 0)
        except (TypeError, ValueError):
            continue
        if pid > 0:
            by_id[pid] = pet
    on_field = set(active)
    contracts: list[tuple[int, int, int, str]] = []
    for slot, pid in enumerate(parts, start=1):
        if pid <= 0:
            continue
        pet = by_id.get(pid)
        if not pet:
            continue
        try:
            owner = int(pet.get("summonerId") or pet.get("_summonerId") or 0)
        except (TypeError, ValueError):
            owner = 0
        if owner > 0:
            contracts.append((slot, pid, owner, str(pet.get("name") or "")))
    if not contracts:
        return []
    errors: list[str] = []
    for slot, pid, owner, contract_name in contracts:
        owner_pet = by_id.get(owner)
        owner_name = str(owner_pet.get("name") or "") if owner_pet else ""
        owner_label = f"实例 {owner}" + (f"（{owner_name}）" if owner_name else "")
        if owner not in on_field:
            errors.append(
                f"契约兽实例 {pid}（{contract_name}）的召唤师{owner_label}必须同时上阵，当前阵型缺少召唤师"
            )
    if errors:
        raise ConfigError("阵型契约兽校验失败：" + "；".join(errors))
    return [
        {"slot": slot, "contractId": pid, "summonerId": owner}
        for slot, pid, owner, _name in contracts
    ]


def evaluate_formation_write(requested_ps: str, response: Any) -> dict[str, Any]:
    """分类阵型写响应并结合服务端回读阵型判定是否生效。"""
    res = response if isinstance(response, dict) else None
    actual_ps = res.get("svc_ps") if res else None
    matched = res is not None and isinstance(actual_ps, str) and str(actual_ps) == str(requested_ps)
    stats = {
        "writeAttempted": 1,
        "writeOk": 0,
        "ambiguousWrite": 0,
        "ambiguousConfirmedWrite": 0,
        "ambiguousPendingWrite": 0,
        "verifiedByReadback": False,
        "warnings": [],
    }
    if res and res.get("ok") and matched:
        return {**stats, "ok": True, "writeOk": 1, "verifiedByReadback": True,
                "errors": [], "diff": None}
    if res and res.get("timeout") and matched:
        msg = "写响应不确定（timeout），但写后回读已确认成功"
        return {
            **stats,
            "ok": True,
            "ambiguousWrite": 1,
            "ambiguousConfirmedWrite": 1,
            "ambiguousPendingWrite": 0,
            "verifiedByReadback": True,
            "warnings": [msg],
            "errors": [],
            "diff": None,
        }
    timeout = bool(res and (res.get("timeout") or res.get("__timeout")))
    if timeout:
        stats["ambiguousWrite"] = 1
        stats["ambiguousPendingWrite"] = 1
    diff = formation_ps_diff(requested_ps, actual_ps)
    errors: list[str] = []
    err = (res or {}).get("error") if res else "empty response"
    if timeout and not err:
        err = "timeout"
    errors.append(f"阵型写入失败：{err or 'unknown'}")
    if diff and diff.get("dropped"):
        parts = "、".join(f"槽位{x['slot']}的{x['requested']}" for x in diff["dropped"])
        errors.append(f"服务端回读丢弃：{parts}")
    if diff and diff.get("unexpected"):
        parts = "、".join(f"槽位{x['slot']}的{x['actual']}" for x in diff["unexpected"])
        errors.append(f"服务端回读多出：{parts}")
    if diff and diff.get("changed"):
        errors.append("当前账号阵型已与请求不一致（可能已部分变更），挑战前必须恢复并重新校验有效阵容")
    return {**stats, "ok": False, "errors": errors, "diff": diff}


def build_set_formation_result(
    requested_ps: str,
    response: Any,
    *,
    hero_skill: int | None = None,
    psychics_skill: int | None = None,
    affix_attribute_id: int | None = None,
    transform_target: int | None = None,
) -> dict[str, Any]:
    """整理 set-formation 回读结果；不一致时保留差异并提示当前阵型可能已部分变更。"""
    res = response if isinstance(response, dict) else None
    actual_ps = res.get("svc_ps") if res else None
    ev = evaluate_formation_write(requested_ps, response)
    ok = bool(ev["ok"])
    return {
        "ok": ok,
        "applied": True,
        "before": None,
        "after": {"r": 1 if ok else None, "ps": actual_ps},
        "response": response,
        "errors": ev["errors"],
        "ps": requested_ps,
        "formationDiff": ev["diff"],
        "heroSkill": hero_skill,
        "psychicsSkill": psychics_skill,
        "affixAttributeId": affix_attribute_id,
        "transformTarget": transform_target,
        "writeAttempted": ev["writeAttempted"],
        "writeOk": ev["writeOk"],
        "ambiguousWrite": ev["ambiguousWrite"],
        "ambiguousConfirmedWrite": ev["ambiguousConfirmedWrite"],
        "ambiguousPendingWrite": ev["ambiguousPendingWrite"],
        "verifiedByReadback": ev["verifiedByReadback"],
        "warnings": ev["warnings"],
    }


def load_lineup_candidates(path: str) -> list[str]:
    """读取 aoqi-newbietraining-lineup.py 生成的候选计划，返回去重后的 ps 列表。"""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        raise ConfigError(f"读取阵容候选文件失败：{e}") from e
    items = data.get("candidates") if isinstance(data, dict) else data
    if not isinstance(items, list) or not items:
        raise ConfigError("阵容候选文件缺少非空 candidates 列表")
    out: list[str] = []
    seen: set[str] = set()
    for item in items:
        ps = item.get("ps") if isinstance(item, dict) else item
        text = str(ps or "").strip()
        parts = text.split("#") if text else []
        if len(parts) != 9 or not all(p.isdigit() for p in parts):
            raise ConfigError(f"阵容候选 ps 格式错误：{ps!r}")
        if not any(int(p) > 0 for p in parts):
            raise ConfigError(f"阵容候选 ps 为空阵：{ps!r}")
        if text not in seen:
            seen.add(text)
            out.append(text)
    if not out:
        raise ConfigError("阵容候选文件没有有效 ps")
    return out


def time_budget_exhausted(started_at: float, limit_sec: float, now: float | None = None) -> bool:
    """判断是否达到单批次时间上限；limit_sec<=0 表示不限制。"""
    limit = max(0.0, float(limit_sec or 0))
    if limit <= 0:
        return False
    return ((time.time() if now is None else float(now)) - float(started_at)) >= limit


def derive_direct_failure_context(state_raw: Any, stages: dict[int, list[dict[str, Any]]]) -> dict[str, Any]:
    """按挑战前状态与关卡配置定位直接单次挑战失败的关卡，供本地模拟校准使用。"""
    if not isinstance(state_raw, dict):
        raise ConfigError("挑战前状态为空，无法定位失败关卡")
    try:
        map_id = int(state_raw.get("curm"))
        node_id = int(state_raw.get("curn"))
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"挑战前状态缺少 curm/curn：{state_raw.get('curm')!r}/{state_raw.get('curn')!r}") from exc
    nodes = stages.get(map_id)
    if not nodes:
        raise ConfigError(f"不存在地图 {map_id} 的关卡配置")
    node = next((n for n in nodes if int(n.get("nodeId") or 0) == node_id), None)
    if node is None:
        raise ConfigError(f"地图 {map_id} 不存在节点 {node_id}")
    node_index = int(node.get("nodeIndex") or 0) - 1
    levels = list(node.get("levels") or [])
    prog = map_progress(state_raw, map_id, node_index)
    if prog < 0 or prog >= len(levels):
        raise ConfigError(f"地图 {map_id} 节点 {node_id} 当前进度无法定位待挑战小关：progress={prog}, levels={len(levels)}")
    lvl = levels[prog] or {}
    level_type = int(lvl.get("levelType") or 0)
    params = str(lvl.get("typeParams") or "").strip()
    enemy_team_id = int(params) if level_type in (1, 5) and params.isdigit() and int(params) > 0 else None
    return {
        "mapId": map_id,
        "nodeId": node_id,
        "nodeName": node.get("name") or "",
        "levelIndex": prog + 1,
        "levelId": lvl.get("levelId"),
        "levelType": level_type,
        "typeParams": params,
        "enemyTeamId": enemy_team_id,
        "stageId": f"newbietraining-m{map_id}n{node_id}l{prog + 1}",
    }


def direct_failure_paths(out_path: str, battle_log_dir: str | None = None) -> dict[str, str]:
    """生成直接单次挑战失败后的仓库外日志/敌队/回退输出路径。"""
    base_dir = os.path.dirname(os.path.abspath(out_path))
    if os.path.commonpath([REPO, base_dir]) == REPO:
        base_dir = os.path.dirname(REPO)
    stem = os.path.splitext(os.path.basename(out_path))[0]
    log_dir = os.path.abspath(battle_log_dir) if battle_log_dir else os.path.join(base_dir, f"{stem}-battlelogs")
    if os.path.commonpath([REPO, log_dir]) == REPO:
        log_dir = os.path.join(base_dir, f"{stem}-battlelogs")
    return {
        "baseDir": base_dir,
        "logDir": log_dir,
        "enemyTeamPath": os.path.join(base_dir, f"{stem}-enemy.json"),
        "fallbackOut": os.path.join(base_dir, f"{stem}-fallback.json"),
        "fallbackStage": os.path.join(base_dir, f"{stem}.stage.json"),
    }


def direct_failure_fallback_command(
    result_path: str,
    paths: dict[str, str],
    *,
    enemy_team_path: str | None = None,
    battle_log_path: str | None = None,
) -> list[str]:
    """构造直接单次挑战失败后的本地模拟校准命令。"""
    script = os.path.join(HERE, "aoqi-newbietraining-fallback.py")
    cmd = [
        sys.executable, script,
        "--result", result_path,
        "--out", paths["fallbackOut"],
        "--stage-out", paths["fallbackStage"],
    ]
    if enemy_team_path:
        cmd.extend(["--enemy-team", enemy_team_path])
    if battle_log_path:
        cmd.extend(["--battle-log", battle_log_path])
    return cmd


def start_direct_failure_fallback(
    result_path: str,
    paths: dict[str, str],
    *,
    enemy_team_path: str | None = None,
    battle_log_path: str | None = None,
) -> dict[str, Any]:
    """挑战失败后异步启动本地回退，立即返回让外层进程在战斗结果落盘后退出。"""
    cmd = direct_failure_fallback_command(
        result_path, paths, enemy_team_path=enemy_team_path, battle_log_path=battle_log_path)
    log_path = paths["fallbackOut"] + ".log"
    out: dict[str, Any] = {
        "triggered": True,
        "status": "running",
        "mode": "background",
        "out": paths["fallbackOut"],
        "stagePath": paths["fallbackStage"],
        "enemyTeamPath": enemy_team_path,
        "battleLogPath": battle_log_path,
        "command": cmd,
        "logPath": log_path,
    }
    try:
        os.makedirs(os.path.dirname(log_path), exist_ok=True)
        log_file = open(log_path, "ab")
        try:
            proc = subprocess.Popen(
                cmd, cwd=REPO, stdin=subprocess.DEVNULL, stdout=log_file,
                stderr=subprocess.STDOUT, start_new_session=True,
            )
        finally:
            log_file.close()
    except OSError as exc:
        out.update({"status": "failed", "error": f"{type(exc).__name__}: {exc}"})
        return out
    out["pid"] = proc.pid
    return out


def run_direct_failure_fallback(
    result_path: str,
    paths: dict[str, str],
    *,
    enemy_team_path: str | None = None,
    battle_log_path: str | None = None,
    timeout: float = 240.0,
) -> dict[str, Any]:
    """直接单次挑战失败后自动调用本地模拟校准回退，只读账号数据、不发游戏写请求。"""
    cmd = direct_failure_fallback_command(
        result_path, paths, enemy_team_path=enemy_team_path, battle_log_path=battle_log_path)
    out: dict[str, Any] = {
        "triggered": True,
        "out": paths["fallbackOut"],
        "stagePath": paths["fallbackStage"],
        "enemyTeamPath": enemy_team_path,
        "battleLogPath": battle_log_path,
        "command": cmd,
    }
    try:
        proc = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True, timeout=float(timeout))
    except subprocess.TimeoutExpired as exc:
        out.update({
            "status": "timeout",
            "error": f"本地模拟校准超过 {timeout}s",
            "stdoutTail": str(exc.stdout or "")[-1000:],
            "stderrTail": str(exc.stderr or "")[-1000:],
        })
        return out
    except OSError as exc:
        out.update({"status": "failed", "error": f"{type(exc).__name__}: {exc}"})
        return out
    out["returncode"] = proc.returncode
    out["stdoutTail"] = (proc.stdout or "")[-1000:]
    out["stderrTail"] = (proc.stderr or "")[-1000:]
    fallback_doc: dict[str, Any] = {}
    if os.path.exists(paths["fallbackOut"]):
        try:
            with open(paths["fallbackOut"], encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                fallback_doc = loaded
        except (OSError, json.JSONDecodeError) as exc:
            out["parseError"] = f"{type(exc).__name__}: {exc}"
    if fallback_doc:
        sim = fallback_doc.get("sim") if isinstance(fallback_doc.get("sim"), dict) else {}
        out.update({
            "stageSource": fallback_doc.get("stageSource"),
            "sim": {
                "status": sim.get("status"),
                "outPath": sim.get("outPath"),
                "reason": sim.get("reason"),
                "error": sim.get("error"),
                "command": sim.get("command"),
            },
            "missingModels": fallback_doc.get("missingModels") or [],
            "missingLocalInputs": fallback_doc.get("missingLocalInputs") or [],
            "calibrationDiffs": fallback_doc.get("calibrationDiffs") or [],
            "errors": fallback_doc.get("errors") or [],
        })
        if fallback_doc.get("ok"):
            out["status"] = "ok"
        elif sim.get("status") == "blocked-missing-data":
            out["status"] = "blocked-missing-data"
        else:
            out["status"] = "blocked"
    elif proc.returncode == 0:
        out["status"] = "ok"
    elif proc.returncode == 3:
        out["status"] = "blocked-missing-data"
    else:
        out["status"] = "failed"
        try:
            err_doc = json.loads((proc.stdout or "").strip() or "{}")
            if isinstance(err_doc, dict) and err_doc.get("error"):
                out["error"] = err_doc["error"]
        except json.JSONDecodeError:
            pass
    return out


def run_auto_challenge(
    client: Any,
    stages: dict[int, list[dict[str, Any]]],
    maps: list[int],
    *,
    apply: bool,
    wait_ms: int,
    lineup_candidates: list[str] | None = None,
    max_lineup_tries: int | None = None,
    battle_interval_ms: int = 0,
    battle_retry_limit: int = 3,
    same_lineup_tries: int = CHALLENGE_POLICY.SAME_LINEUP_DEFAULT_TRIES,
    progress_cb: Any = None,
    max_nodes: int = 0,
    hero_skill: int | None = None,
    psychics_skill: int | None = None,
    affix_attribute_id: int | None = None,
    transform_target: int | None = None,
    max_duration_sec: float = 120.0,
    battle_log_dir: str | None = None,
) -> dict[str, Any]:
    """按地图/节点顺序推进逐梦之途：优先快速通过，失败则实战，完成后领节点奖励。

    可选传入 lineup_candidates（9 槽阵型串列表）：首次进入战斗前写入候选 0，
    战斗失败时依次切换到下一候选重试同一小关；无候选时保持原阵型并交回本地模拟回退，流程不得停止。
    """
    started_at = time.time()
    max_same_lineup_tries = CHALLENGE_POLICY.require_same_lineup_tries(
        same_lineup_tries, flag="same_lineup_tries",
    )
    initial = client.eval(build_js(None, False, wait_ms))
    raw = initial.get("before") if isinstance(initial, dict) else None
    before_raw = raw
    candidates = [str(x).strip() for x in (lineup_candidates or []) if str(x).strip()]
    max_tries = len(candidates) if max_lineup_tries is None else max(1, min(int(max_lineup_tries), len(candidates)))
    out: dict[str, Any] = {
        "ok": False,
        "applied": bool(apply),
        "before": before_raw,
        "after": before_raw,
        "maps": maps,
        "lineupCandidatesCount": len(candidates),
        "maxLineupTries": max_tries if candidates else 0,
        "sameLineupTries": max_same_lineup_tries,
        "plan": build_auto_plan(raw, stages, maps),
        "steps": [],
        "progress": [],
        "stopReason": None,
        "writeAttempted": 0,
        "writeOk": 0,
        "ambiguousWrite": 0,
        "ambiguousConfirmedWrite": 0,
        "ambiguousPendingWrite": 0,
        "verifiedByReadback": False,
        "warnings": [],
        "errors": [],
        "batchLimitReached": False,
        "timeBudgetReached": False,
        "maxDurationSec": max(0.0, float(max_duration_sec or 0)),
    }
    if not isinstance(raw, dict) or not response_ok(raw):
        out["errors"].append("逐梦之途状态读取失败：" + response_error(raw))
        out["stopReason"] = "initial-state-failed"
        return out
    if not apply:
        out["ok"] = True
        out["stopReason"] = "preview"
        return out

    def emit(message: str, **fields: Any) -> None:
        rec = {
            "elapsedSec": round(time.time() - started_at, 1),
            "message": message,
            **fields,
        }
        out["progress"].append(rec)
        if callable(progress_cb):
            try:
                progress_cb(rec)
            except Exception:
                pass

    def current_lineup_ps() -> str | None:
        if current_lineup_idx is None or current_lineup_idx < 0 or current_lineup_idx >= len(candidates):
            return None
        return candidates[current_lineup_idx]

    def emit_level_cleared(map_id: int, node: dict[str, Any], node_id: int, prog_after: int, total: int, method: str, **fields: Any) -> None:
        emit(
            f"完成 地图{map_id} 节点{node_id}「{node.get('name') or ''}」第 {prog_after}/{total} 关（{method}），阵容={current_lineup_ps() or '当前阵型'}",
            event="level-cleared", mapId=map_id, nodeId=node_id, level=prog_after, totalLevels=total,
            method=method, lineup=current_lineup_ps(), **fields,
        )

    def cell(value: Any) -> int | None:
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    def record_step(entry: dict[str, Any]) -> dict[str, Any]:
        entry = {"seq": len(out["steps"]) + 1, **entry}
        out["steps"].append(entry)
        return entry

    def exec_op(op: str, **kw: Any) -> tuple[dict[str, Any], Any]:
        action = build_action(op, **kw)
        val = client.eval(build_js(action, True, wait_ms))
        resp = val.get("response") if isinstance(val, dict) else None
        resp_dict = resp if isinstance(resp, dict) else {}
        br = resp_dict.get("br") if isinstance(resp_dict.get("br"), dict) else {}
        new_raw = val.get("after") if isinstance(val, dict) else None
        write_status = classify_response(resp) if resp is not None else None
        readback_ok = bool(isinstance(new_raw, dict) and response_ok(new_raw))
        confirmed_ambiguous = False
        if write_status is not None:
            out["writeAttempted"] = int(out.get("writeAttempted") or 0) + 1
            if write_status["ok"]:
                out["writeOk"] = int(out.get("writeOk") or 0) + 1
            elif write_status["ambiguous"]:
                out["ambiguousWrite"] = int(out.get("ambiguousWrite") or 0) + 1
                out["ambiguousPendingWrite"] = int(out.get("ambiguousPendingWrite") or 0) + 1
                payload = val.get("payload") if isinstance(val, dict) and isinstance(val.get("payload"), dict) else action.get("payload")
                before_raw = val.get("before") if isinstance(val, dict) else None
                if readback_ok and verify_op_effect_by_state(op, payload, before_raw, new_raw):
                    confirmed_ambiguous = True
                    out["ambiguousConfirmedWrite"] = int(out.get("ambiguousConfirmedWrite") or 0) + 1
                    out["ambiguousPendingWrite"] = max(0, int(out.get("ambiguousPendingWrite") or 0) - 1)
                    out["verifiedByReadback"] = True
                    msg = f"写响应不确定（{response_error(resp)}），但写后回读已确认成功"
                    warnings = out.setdefault("warnings", [])
                    if msg not in warnings:
                        warnings.append(msg)
                    if isinstance(val, dict):
                        val["ok"] = True
                        errs = [e for e in (val.get("errors") or []) if not str(e).startswith("写命令失败：")]
                        val["errors"] = errs
        entry = {
            "op": op,
            "payload": val.get("payload") if isinstance(val, dict) else action.get("payload"),
            "ok": bool(val.get("ok")) if isinstance(val, dict) else False,
            "r": resp_dict.get("r") if resp else None,
            "ambiguousWrite": bool(write_status and write_status.get("ambiguous") and not write_status.get("ok")),
            "ambiguousConfirmedWrite": confirmed_ambiguous,
            "verifiedByReadback": confirmed_ambiguous,
            "readbackAvailable": readback_ok,
            "error": (None if confirmed_ambiguous else (response_error(resp) if resp is not None and not response_ok(resp) else None)),
            "battleWin": br.get("win") if br else None,
            "battleId": br.get("bi") if br else None,
            "battleLogPath": None,
            "battleLogSummary": None,
            "battleLogError": None,
            "progressAfter": None,
            "nodePassedAfter": None,
        }
        if br and battle_log_dir:
            try:
                log_path, log_summary = save_server_battle_log(br, battle_log_dir, len(out["steps"]) + 1)
                entry["battleLogPath"] = log_path
                entry["battleLogSummary"] = log_summary
            except Exception as exc:  # 保存日志失败不能改写挑战请求结果
                entry["battleLogError"] = f"{type(exc).__name__}: {exc}"
        if isinstance(new_raw, dict) and response_ok(new_raw):
            entry["progressAfter"] = (new_raw.get("ps") or [])
        if resp is None and isinstance(val, dict) and val.get("errors"):
            entry["error"] = "; ".join(str(x) for x in val.get("errors") or [])
        record_step(entry)
        return (val if isinstance(val, dict) else {}), (new_raw if isinstance(new_raw, dict) and response_ok(new_raw) else None)

    def stop(reason: str, message: str = "") -> None:
        if reason:
            out["stopReason"] = reason
        if message:
            out["errors"].append(message)

    def set_stop_context(map_id: int, node: dict[str, Any], node_id: int, prog: int, lvl: dict[str, Any]) -> None:
        level_type = int(lvl.get("levelType") or 0)
        params = str(lvl.get("typeParams") or "").strip()
        enemy_team_id = int(params) if level_type in (1, 5) and params.isdigit() and int(params) > 0 else None
        out["stopContext"] = {
            "mapId": map_id,
            "nodeId": node_id,
            "nodeName": node.get("name") or "",
            "levelIndex": prog + 1,
            "levelId": lvl.get("levelId"),
            "levelType": level_type,
            "typeParams": params,
            "enemyTeamId": enemy_team_id,
            "stageId": f"newbietraining-m{map_id}n{node_id}l{prog + 1}",
        }

    def enforce_time_budget() -> bool:
        """达到批次时间上限时在关卡/战斗边界停止，避免长时间静默尝试。"""
        if time_budget_exhausted(started_at, max_duration_sec):
            out["timeBudgetReached"] = True
            stop("time-budget", f"达到批次时间上限 {out['maxDurationSec']:g}s，已提前停止；可重跑继续")
            return True
        return False

    current_lineup_idx: int | None = None
    lineup_attempts = 0
    last_battle_ts = 0.0
    battle_interval_sec = max(0.0, float(battle_interval_ms) / 1000.0)

    def wait_battle_slot() -> None:
        nonlocal last_battle_ts
        if battle_interval_sec > 0 and last_battle_ts > 0:
            remain = battle_interval_sec - (time.time() - last_battle_ts)
            if remain > 0:
                time.sleep(remain)
        last_battle_ts = time.time()

    formation_opts: dict[str, Any] = {}
    if hero_skill is not None:
        formation_opts["hero_skill"] = int(hero_skill)
    if psychics_skill is not None:
        formation_opts["psychics_skill"] = int(psychics_skill)
    if affix_attribute_id is not None:
        formation_opts["affix_attribute_id"] = int(affix_attribute_id)
    if transform_target is not None:
        formation_opts["transform_target"] = int(transform_target)

    def apply_lineup(idx: int) -> bool:
        nonlocal current_lineup_idx
        ps = candidates[idx]
        res = client.eval(build_formation_js(ps, wait_ms, **formation_opts))
        ev = evaluate_formation_write(ps, res)
        ok = bool(ev["ok"])
        out["writeAttempted"] = int(out.get("writeAttempted") or 0) + int(ev["writeAttempted"])
        out["writeOk"] = int(out.get("writeOk") or 0) + int(ev["writeOk"])
        out["ambiguousWrite"] = int(out.get("ambiguousWrite") or 0) + int(ev["ambiguousWrite"])
        out["ambiguousConfirmedWrite"] = int(out.get("ambiguousConfirmedWrite") or 0) + int(ev["ambiguousConfirmedWrite"])
        out["ambiguousPendingWrite"] = int(out.get("ambiguousPendingWrite") or 0) + int(ev.get("ambiguousPendingWrite") or 0)
        if ev["verifiedByReadback"]:
            out["verifiedByReadback"] = True
        for msg in ev.get("warnings") or []:
            if msg not in out.setdefault("warnings", []):
                out["warnings"].append(msg)
        entry = {
            "op": "set-formation",
            "payload": {"lineupIndex": idx, "ps": ps, **formation_opts},
            "ok": ok,
            "r": None,
            "error": None if ok else ((res or {}).get("error") if isinstance(res, dict) else "formation response missing"),
            "writeAttempted": ev["writeAttempted"],
            "writeOk": ev["writeOk"],
            "ambiguousWrite": ev["ambiguousWrite"],
            "ambiguousConfirmedWrite": ev["ambiguousConfirmedWrite"],
            "ambiguousPendingWrite": ev.get("ambiguousPendingWrite", 0),
            "verifiedByReadback": ev["verifiedByReadback"],
            "warnings": ev["warnings"],
            "battleWin": None,
            "battleId": None,
            "progressAfter": None,
            "nodePassedAfter": None,
            "lineupIndex": idx,
            "ps": ps,
            "svc_ps": res.get("svc_ps") if isinstance(res, dict) else None,
            "svc_power": res.get("svc_power") if isinstance(res, dict) else None,
            "svc_hero_skill": res.get("svc_hero_skill") if isinstance(res, dict) else None,
            "svc_psychics_skill": res.get("svc_psychics_skill") if isinstance(res, dict) else None,
            "svc_affix": res.get("svc_affix") if isinstance(res, dict) else None,
        }
        record_step(entry)
        if ok:
            current_lineup_idx = idx
        return ok

    baseline_lczdl = before_raw.get("lczdl") if isinstance(before_raw, dict) else None
    changed = False
    processed_nodes = 0
    for map_id in maps:
        nodes = stages.get(map_id) or []
        if not nodes:
            continue
        flags = map_node_list(raw, map_id)
        if len(flags) >= len(nodes) and all(bool(x) for x in flags[:len(nodes)]):
            continue
        if raw.get("curm") != map_id:
            val, new_raw = exec_op("change-map", map_id=map_id)
            if new_raw is not None:
                raw = new_raw
            elif val.get("after") is not None:
                raw = val.get("after")
            if not val.get("ok"):
                stop("change-map-failed", f"切换到地图 {map_id} 失败：{response_error(val.get('response'))}")
                break
            changed = True
        ps_now = raw.get("ps")
        if not isinstance(ps_now, list) or len(ps_now) != len(nodes):
            stop("map-progress-mismatch", f"地图 {map_id} 切换后节点进度数组长度异常：ps={ps_now}，期望 {len(nodes)} 项")
            break
        for node in nodes:
            if out.get("stopReason"):
                break
            if enforce_time_budget():
                break
            node_id = int(node.get("nodeId") or 0)
            idx = int(node.get("nodeIndex") or 0) - 1
            flags = map_node_list(raw, map_id)
            if 0 <= idx < len(flags) and bool(flags[idx]):
                continue
            processed_nodes += 1
            levels = list(node.get("levels") or [])
            if raw.get("curm") != map_id or raw.get("curn") != node_id:
                val, new_raw = exec_op("move", map_id=map_id, node=node_id)
                if new_raw is not None:
                    raw = new_raw
                elif val.get("after") is not None:
                    raw = val.get("after")
                if not val.get("ok"):
                    stop("move-failed", f"移动到地图 {map_id} 节点 {node_id} 失败：{response_error(val.get('response'))}")
                    break
                changed = True
            prog = map_progress(raw, map_id, idx)
            if prog < 0 or prog > len(levels):
                stop("bad-progress", f"地图 {map_id} 节点 {node_id} 进度异常：{prog}/{len(levels)}")
                break
            while prog < len(levels):
                if enforce_time_budget():
                    break
                lvl = levels[prog]
                level_type = int(lvl.get("levelType") or 0)
                if level_type == 2:
                    val, new_raw = exec_op("open-box")
                    if new_raw is not None:
                        raw = new_raw
                    elif val.get("after") is not None:
                        raw = val.get("after")
                    new_prog = map_progress(raw, map_id, idx)
                    changed = True
                    if val.get("ok") and new_prog > prog:
                        prog = new_prog
                        emit_level_cleared(map_id, node, node_id, prog, len(levels), "open-box")
                        continue
                    stop("open-box-failed", f"地图 {map_id} 节点 {node_id} 宝箱开启失败：{response_error(val.get('response'))}")
                    break
                if level_type in (1, 4, 5):
                    val, new_raw = exec_op("quick-pass")
                    if new_raw is not None:
                        raw = new_raw
                    elif val.get("after") is not None:
                        raw = val.get("after")
                    changed = True
                    new_prog = map_progress(raw, map_id, idx)
                    if val.get("ok") and new_prog > prog:
                        prog = new_prog
                        emit_level_cleared(map_id, node, node_id, prog, len(levels), "quick-pass")
                        continue
                    resp = val.get("response") if isinstance(val.get("response"), dict) else {}
                    code = cell(resp.get("r"))
                    # 快速通过不满足条件（战力/不支持）时，改用真实战斗；失败可按候选阵轮换重试。
                    if not val.get("ok") and code in (-4, -8, -9):
                        battle_op = "challenge-boss" if level_type == 5 else "challenge"
                        lineup_attempts = 0
                        not_settled_attempts = 0
                        same_lineup_losses = 0
                        while True:
                            if candidates and current_lineup_idx is None:
                                if not apply_lineup(0):
                                    stop("formation-failed", f"地图 {map_id} 节点 {node_id} 第 {prog + 1} 小关写入阵容候选 0 失败")
                                    break
                            if enforce_time_budget():
                                break
                            wait_battle_slot()
                            val2, new_raw2 = exec_op(battle_op)
                            if new_raw2 is not None:
                                raw = new_raw2
                            elif val2.get("after") is not None:
                                raw = val2.get("after")
                            resp2 = val2.get("response") if isinstance(val2.get("response"), dict) else {}
                            br = resp2.get("br") if isinstance(resp2.get("br"), dict) else {}
                            new_prog2 = map_progress(raw, map_id, idx)
                            win_code = cell(br.get("win"))
                            if val2.get("ok") and win_code == 0 and new_prog2 > prog:
                                prog = new_prog2
                                lineup_attempts = 0
                                emit_level_cleared(map_id, node, node_id, prog, len(levels), battle_op, battleWin=0, battleId=br.get("bi"))
                                break
                            if not br:
                                # 没有 br 说明不是已结算的战斗（例如挑战太频繁/回包异常），不轮换阵容，退避后同阵重试。
                                not_settled_attempts += 1
                                reason = f"地图 {map_id} 节点 {node_id} 第 {prog + 1} 小关挑战未结算：{response_error(val2.get('response'))}"
                                if not_settled_attempts < max(1, int(battle_retry_limit)):
                                    continue
                                stop("challenge-failed", reason + f"；同阵重试 {not_settled_attempts} 次仍未结算")
                                break
                            not_settled_attempts = 0
                            reason = f"地图 {map_id} 节点 {node_id} 第 {prog + 1} 小关战斗失败（br.win={br.get('win')}）"
                            same_lineup_losses += 1
                            if same_lineup_losses < max_same_lineup_tries:
                                emit(f"{reason}，同阵刷关 {same_lineup_losses}/{max_same_lineup_tries}（继续原阵第 {same_lineup_losses + 1} 次）",
                                     event="battle-retry", mapId=map_id, nodeId=node_id, level=prog + 1,
                                     lineup=current_lineup_ps(), sameLineupTry=same_lineup_losses,
                                     maxTries=max_same_lineup_tries)
                                continue
                            same_lineup_losses = 0
                            lineup_attempts += 1
                            if candidates:
                                next_idx = (current_lineup_idx if current_lineup_idx is not None else 0) + 1
                                if next_idx < len(candidates) and lineup_attempts < max_tries:
                                    emit(f"{reason}，同阵已刷 {max_same_lineup_tries} 次，切换阵容候选 {next_idx + 1}/{len(candidates)}", event="battle-lost", mapId=map_id, nodeId=node_id, level=prog + 1, lineup=current_lineup_ps())
                                    if apply_lineup(next_idx):
                                        continue
                                    stop("formation-failed", reason + f"；写入阵容候选 {next_idx} 失败")
                                    break
                                set_stop_context(map_id, node, node_id, prog, lvl)
                                stop("battle-lost", reason + f"；每套阵容同阵刷关 {max_same_lineup_tries} 次，已尝试 {lineup_attempts} 个阵容候选")
                            else:
                                set_stop_context(map_id, node, node_id, prog, lvl)
                                stop("battle-lost", reason + f"；同阵已刷关 {max_same_lineup_tries} 次")
                            break
                        if out.get("stopReason"):
                            break
                        continue
                    stop("quick-pass-failed", f"地图 {map_id} 节点 {node_id} 第 {prog + 1} 小关快速通过失败：{response_error(resp)}")
                    break
                if level_type == 3:
                    val, new_raw = exec_op("quick-pass")
                    if new_raw is not None:
                        raw = new_raw
                    elif val.get("after") is not None:
                        raw = val.get("after")
                    changed = True
                    new_prog = map_progress(raw, map_id, idx)
                    if val.get("ok") and new_prog > prog:
                        prog = new_prog
                        emit_level_cleared(map_id, node, node_id, prog, len(levels), "quick-pass")
                        continue
                    # 快速通过失败：走 1034_2_7 通行证/助力挑战，payload 需合并当前阵型 toServerObj()。
                    lineup_attempts = 0
                    not_settled_attempts = 0
                    same_lineup_losses = 0
                    while True:
                        if candidates and current_lineup_idx is None:
                            if not apply_lineup(0):
                                stop("formation-failed", f"地图 {map_id} 节点 {node_id} 第 {prog + 1} 小关写入阵容候选 0 失败")
                                break
                        if enforce_time_budget():
                            break
                        wait_battle_slot()
                        val2, new_raw2 = exec_op("try-use-pass")
                        if new_raw2 is not None:
                            raw = new_raw2
                        elif val2.get("after") is not None:
                            raw = val2.get("after")
                        resp2 = val2.get("response") if isinstance(val2.get("response"), dict) else {}
                        br = resp2.get("br") if isinstance(resp2.get("br"), dict) else {}
                        new_prog2 = map_progress(raw, map_id, idx)
                        win_code = cell(br.get("win"))
                        if val2.get("ok") and win_code == 0 and new_prog2 > prog:
                            prog = new_prog2
                            lineup_attempts = 0
                            emit_level_cleared(map_id, node, node_id, prog, len(levels), "try-use-pass", battleWin=0, battleId=br.get("bi"))
                            break
                        if not br:
                            not_settled_attempts += 1
                            reason = f"地图 {map_id} 节点 {node_id} 第 {prog + 1} 小关助力挑战未结算：{response_error(val2.get('response'))}"
                            if not_settled_attempts < max(1, int(battle_retry_limit)):
                                continue
                            stop("challenge-failed", reason + f"；同阵重试 {not_settled_attempts} 次仍未结算")
                            break
                        not_settled_attempts = 0
                        reason = f"地图 {map_id} 节点 {node_id} 第 {prog + 1} 小关助力挑战失败（br.win={br.get('win')}）"
                        same_lineup_losses += 1
                        if same_lineup_losses < max_same_lineup_tries:
                            emit(f"{reason}，同阵刷关 {same_lineup_losses}/{max_same_lineup_tries}（继续原阵第 {same_lineup_losses + 1} 次）",
                                 event="battle-retry", mapId=map_id, nodeId=node_id, level=prog + 1,
                                 lineup=current_lineup_ps(), sameLineupTry=same_lineup_losses,
                                 maxTries=max_same_lineup_tries)
                            continue
                        same_lineup_losses = 0
                        lineup_attempts += 1
                        if candidates:
                            next_idx = (current_lineup_idx if current_lineup_idx is not None else 0) + 1
                            if next_idx < len(candidates) and lineup_attempts < max_tries:
                                emit(f"{reason}，同阵已刷 {max_same_lineup_tries} 次，切换阵容候选 {next_idx + 1}/{len(candidates)}", event="battle-lost", mapId=map_id, nodeId=node_id, level=prog + 1, lineup=current_lineup_ps())
                                if apply_lineup(next_idx):
                                    continue
                                stop("formation-failed", reason + f"；写入阵容候选 {next_idx} 失败")
                                break
                            set_stop_context(map_id, node, node_id, prog, lvl)
                            stop("battle-lost", reason + f"；每套阵容同阵刷关 {max_same_lineup_tries} 次，已尝试 {lineup_attempts} 个阵容候选")
                        else:
                            set_stop_context(map_id, node, node_id, prog, lvl)
                            stop("battle-lost", reason + f"；同阵已刷关 {max_same_lineup_tries} 次")
                        break
                    if out.get("stopReason"):
                        break
                    continue
                stop("unsupported-level-type", f"地图 {map_id} 节点 {node_id} 第 {prog + 1} 小关类型 {level_type} 暂不支持自动挑战")
                break
            if out.get("stopReason"):
                break
            flags = map_node_list(raw, map_id)
            passed = bool(flags[idx]) if 0 <= idx < len(flags) else False
            if not passed:
                if str(node.get("finishBonus") or "").strip():
                    val, new_raw = exec_op("pass-reward", map_id=map_id, node=node_id)
                    if new_raw is not None:
                        raw = new_raw
                    elif val.get("after") is not None:
                        raw = val.get("after")
                    changed = True
                    flags = map_node_list(raw, map_id)
                    passed = bool(flags[idx]) if 0 <= idx < len(flags) else False
                    if not passed:
                        stop("pass-reward-failed", f"地图 {map_id} 节点 {node_id} 通关奖励领取失败：{response_error(val.get('response'))}")
                        break
                    reward = describe_reward_code(node.get("finishBonus"))
                    if out.get("steps") and out["steps"][-1].get("op") == "pass-reward":
                        out["steps"][-1]["rewardLabel"] = reward["label"]
                        out["steps"][-1]["rewardNames"] = reward["names"]
                    reward_text = f"：{reward['label']}" if reward.get("label") else ""
                    emit(
                        f"完成 地图{map_id} 节点{node_id}「{node.get('name') or ''}」并领取通关奖励{reward_text}",
                        event="node-reward", mapId=map_id, nodeId=node_id,
                        finishBonus=node.get("finishBonus"), finishBonusLabel=reward["label"],
                        finishBonusNames=reward["names"],
                    )
                else:
                    stop("node-not-passed", f"地图 {map_id} 节点 {node_id} 小关已打完但节点未标记通关")
                    break
            if max_nodes and processed_nodes >= int(max_nodes):
                out["batchLimitReached"] = True
                break
        if out.get("stopReason"):
            break
        if max_nodes and processed_nodes >= int(max_nodes):
            break
    out["after"] = raw
    out["ok"] = not out.get("stopReason")
    if out.get("stopReason") and out["stopReason"] not in ("preview",) and not out["errors"]:
        out["errors"].append(out["stopReason"])
    out["changed"] = changed
    out["lczdlBefore"] = baseline_lczdl
    out["lczdlAfter"] = raw.get("lczdl") if isinstance(raw, dict) else None
    out["stepCounts"] = {}
    for st in out["steps"]:
        key = str(st.get("op"))
        out["stepCounts"][key] = out["stepCounts"].get(key, 0) + 1
    if out.get("stopReason"):
        emit(f"已停止：{out.get('stopReason')} {('；'.join(str(x) for x in (out.get('errors') or [])))[:300]}", event="stopped", stopReason=out.get("stopReason"))
    out["failedStepCount"] = sum(1 for st in out["steps"] if not st.get("ok"))
    battle_ops = ("challenge", "challenge-boss", "try-use-pass")
    out["battleCount"] = sum(1 for st in out["steps"] if st.get("op") in battle_ops)
    out["battleWinCount"] = sum(1 for st in out["steps"] if st.get("op") in battle_ops and st.get("ok") and st.get("battleWin") == 0)
    out["battleLossCount"] = sum(1 for st in out["steps"] if st.get("op") in battle_ops and st.get("ok") and st.get("battleWin") == 1)
    return out

def annotate_generic_write_result(val: dict[str, Any], op: str, action: dict[str, Any]) -> dict[str, Any]:
    """给普通写回包补齐写统计，并用写后状态确认不确定写。"""
    if not isinstance(val, dict):
        return val
    wstatus = classify_response(val.get("response"))
    val["writeAttempted"] = 1
    val["writeOk"] = 1 if wstatus["ok"] else 0
    val["ambiguousWrite"] = 1 if (wstatus["ambiguous"] and not wstatus["ok"]) else 0
    val["ambiguousConfirmedWrite"] = 0
    val["ambiguousPendingWrite"] = 1 if (wstatus["ambiguous"] and not wstatus["ok"]) else 0
    val["verifiedByReadback"] = False
    val["warnings"] = list(val.get("warnings") or [])
    if wstatus["ambiguous"] and not wstatus["ok"]:
        before_raw = val.get("before")
        after_raw = val.get("after")
        before_ok = (val.get("beforeOk") if "beforeOk" in val
                     else bool(isinstance(before_raw, dict) and response_ok(before_raw)))
        after_ok = (val.get("afterOk") if "afterOk" in val
                    else bool(isinstance(after_raw, dict) and response_ok(after_raw)))
        payload = val.get("payload") if isinstance(val.get("payload"), dict) else (action or {}).get("payload")
        if before_ok and after_ok and verify_op_effect_by_state(op, payload, before_raw, after_raw):
            val["ambiguousConfirmedWrite"] = 1
            val["ambiguousPendingWrite"] = 0
            val["verifiedByReadback"] = True
            val["errors"] = [
                e for e in (val.get("errors") or [])
                if not str(e).startswith("写命令失败：")
            ]
            msg = f"写响应不确定（{response_error(val.get('response'))}），但写后回读已确认成功"
            if msg not in val["warnings"]:
                val["warnings"].append(msg)
            val["ok"] = bool(before_ok and after_ok and not val["errors"])
    return val


def summarize(val: dict[str, Any], tasks: dict[int, dict[str, Any]] | None = None) -> dict[str, Any]:
    counts = WRITE_UTILS.summarize_write_counts(
        val.get("writeAttempted"), val.get("writeOk"),
        val.get("ambiguousWrite"), val.get("ambiguousConfirmedWrite"),
    )
    before = parse_state(val.get("before"), tasks) if val.get("before") is not None else None
    after = parse_state(val.get("after"), tasks) if val.get("after") is not None else None
    response = val.get("response") if isinstance(val.get("response"), dict) else None
    battle = None
    battle_win = val.get("battleWin")
    if isinstance(response, dict) and isinstance(response.get("br"), dict):
        br = response["br"]
        if battle_win is None:
            battle_win = br.get("win")
        battle = {
            "win": br.get("win"),
            "battleId": br.get("bi"),
            "roundCount": br.get("rc"),
            "keys": sorted(br.keys()),
        }
    return {
        "ok": val.get("ok"),
        "applied": val.get("applied"),
        "command": val.get("command"),
        "payload": val.get("payload"),
        "before": {
            "ok": before and before.get("ok"),
            "currentMap": before and before.get("currentMap"),
            "currentNode": before and before.get("currentNode"),
            "nodePassStates": before and before.get("nodePassStates"),
            "tasks": before and before.get("tasks"),
            "taskRewardClaimed": before and before.get("taskRewardClaimed"),
            "newbieFlag": before and before.get("newbieFlag"),
            "lingchuBattlePower": before and before.get("lingchuBattlePower"),
            "claimableCount": before and before.get("claimableCount"),
            "claimableRewardSummary": before and before.get("claimableRewardSummary"),
            "claimableTasks": before and before.get("claimableTasks"),
            "claimedTaskIds": before and before.get("claimedTaskIds"),
        } if before else None,
        "after": {
            "ok": after and after.get("ok"),
            "currentMap": after and after.get("currentMap"),
            "currentNode": after and after.get("currentNode"),
            "nodePassStates": after and after.get("nodePassStates"),
            "tasks": after and after.get("tasks"),
            "taskRewardClaimed": after and after.get("taskRewardClaimed"),
            "claimableCount": after and after.get("claimableCount"),
            "claimableRewardSummary": after and after.get("claimableRewardSummary"),
            "claimableTasks": after and after.get("claimableTasks"),
            "claimedTaskIds": after and after.get("claimedTaskIds"),
        } if after else None,
        "response": {
            "r": response.get("r"),
            "error": response_error(response) if response is not None and not response_ok(response) else None,
            "battle": battle,
        } if response is not None else None,
        "claimPlan": val.get("claimPlan"),
        "claims": [
            {
                "taskId": c.get("taskId"),
                "ok": c.get("ok"),
                "r": (c.get("response") or {}).get("r") if isinstance(c.get("response"), dict) else None,
            }
            for c in (val.get("claims") or []) if isinstance(c, dict)
        ],
        "battleWin": battle_win,
        "battleLost": bool(val.get("battleLost")),
        "stopReason": val.get("stopReason"),
        "stopContext": val.get("stopContext"),
        "battleLogPath": val.get("battleLogPath"),
        "fallback": val.get("fallback"),
        "writeAttempted": counts["writeAttempted"],
        "writeOk": counts["writeOk"],
        "ambiguousWrite": counts["ambiguousWrite"],
        "ambiguousConfirmedWrite": counts["ambiguousConfirmedWrite"],
        "ambiguousPendingWrite": counts["ambiguousPendingWrite"],
        "verifiedByReadback": bool(val.get("verifiedByReadback")),
        "warnings": val.get("warnings") or [],
        "errors": val.get("errors") or [],
    }


def summarize_auto(val: dict[str, Any], tasks: dict[int, dict[str, Any]] | None = None) -> dict[str, Any]:
    counts = WRITE_UTILS.summarize_write_counts(
        val.get("writeAttempted"), val.get("writeOk"),
        val.get("ambiguousWrite"), val.get("ambiguousConfirmedWrite"),
    )
    before = parse_state(val.get("before"), tasks)
    after = parse_state(val.get("after"), tasks)
    steps = list(val.get("steps") or [])
    return {
        "ok": val.get("ok"),
        "applied": val.get("applied"),
        "op": "auto-challenge",
        "appliedUserSaid": val.get("userSaid"),
        "maps": val.get("maps"),
        "stopReason": val.get("stopReason"),
        "errors": val.get("errors") or [],
        "planCount": len(val.get("plan") or []),
        "plan": (val.get("plan") or [])[:30],
        "stepCounts": val.get("stepCounts") or {},
        "failedStepCount": val.get("failedStepCount"),
        "battleCount": val.get("battleCount"),
        "battleWinCount": val.get("battleWinCount"),
        "battleLossCount": val.get("battleLossCount"),
        "lineupCandidatesCount": val.get("lineupCandidatesCount"),
        "maxLineupTries": val.get("maxLineupTries"),
        "sameLineupTries": val.get("sameLineupTries"),
        "writeAttempted": counts["writeAttempted"],
        "writeOk": counts["writeOk"],
        "ambiguousWrite": counts["ambiguousWrite"],
        "ambiguousConfirmedWrite": counts["ambiguousConfirmedWrite"],
        "ambiguousPendingWrite": counts["ambiguousPendingWrite"],
        "verifiedByReadback": bool(val.get("verifiedByReadback")),
        "warnings": val.get("warnings") or [],
        "changed": val.get("changed"),
        "lczdlBefore": val.get("lczdlBefore"),
        "lczdlAfter": val.get("lczdlAfter"),
        "before": {
            "currentMap": before.get("currentMap"),
            "currentNode": before.get("currentNode"),
            "nodePassStates": before.get("nodePassStates"),
            "lingchuBattlePower": before.get("lingchuBattlePower"),
        },
        "after": {
            "currentMap": after.get("currentMap"),
            "currentNode": after.get("currentNode"),
            "nodePassStates": after.get("nodePassStates"),
            "lingchuBattlePower": after.get("lingchuBattlePower"),
        },
        "lastSteps": steps[-20:],
        "progressCount": len(val.get("progress") or []),
        "lastProgress": (val.get("progress") or [])[-10:],
        "out": val.get("out"),
        "elapsedSec": val.get("elapsedSec"),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="主线「逐梦之途」（newbietraining）接口包装：默认只读预览，--apply 才发送写命令",
    )
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--cdp", help="已登录 H5 浏览器的 CDP 地址（默认复用 127.0.0.1:9333）")
    group.add_argument("--headless", action="store_true", help="改用保存的账号凭据另起无头浏览器（会顶掉现有会话）")
    ap.add_argument("--chromium", help="配合 --headless 指定 Chromium 可执行文件")
    ap.add_argument("--op", default="info", choices=OPS, help="操作（默认 info 只读查询）")
    ap.add_argument("--map-id", type=int, help="地图 id（change-map / move / pass-reward / enemy-team / strategy）")
    ap.add_argument("--node", type=int, help="节点 id（move / pass-reward / enemy-team / strategy）")
    ap.add_argument("--level-index", type=int, help="enemy-team / strategy 解析关卡用的 1 基关卡序号")
    ap.add_argument("--team-id", type=int, help="enemy-team / strategy 敌方队伍 id（省略时按 --map-id/--node/--level-index 解析）")
    ap.add_argument("--task-id", type=int, help="任务 id（task-prize）")
    ap.add_argument("--guide-id", type=int, help="引导任务 id（finish-introduce）")
    ap.add_argument("--ch", type=int, help="老玩家补偿选项（old-player-bonus）")
    ap.add_argument("--maps", default="1,2,3,4,5,6", help="auto-challenge 要推进的地图 id，逗号分隔（默认 1,2,3,4,5,6）")
    ap.add_argument("--max-nodes", type=int, default=0, help="auto-challenge 单次最多处理的未通关节点数（0=不限）")
    ap.add_argument("--max-duration-sec", type=float, default=120.0, help="auto-challenge 单批次时间上限秒数（默认120；到点在关卡/战斗边界停止，0=不限）")
    ap.add_argument("--lineup-file", help="可选：aoqi-newbietraining-lineup.py 生成的阵容候选 JSON；auto-challenge 战斗失败时自动轮换候选阵")
    ap.add_argument("--max-lineup-tries", type=int, default=0, help="配合 --lineup-file：单小关最多尝试的候选数（默认 0=全部候选）")
    ap.add_argument("--battle-interval-ms", type=int, default=6000, help="auto-challenge 相邻两次实战挑战的最小间隔毫秒数（默认 6000，避免挑战过频未结算）")
    ap.add_argument("--battle-retry-limit", type=int, default=3, help="挑战回包无 br（未结算）时同阵重试次数（默认 3）")
    ap.add_argument("--same-lineup-tries", type=int, default=CHALLENGE_POLICY.SAME_LINEUP_DEFAULT_TRIES,
                    help="同一小关同一阵容连续刷关次数（默认 10，不得低于 10）：已结算战败后继续原阵刷关，刷满才切换下一候选阵/停止；直接挑战与 auto-challenge 共用")
    ap.add_argument("--battle-log-dir", help="auto-challenge 或直接挑战可选：把服务端 br 保存为该目录下逐回合日志（请放仓库外）")
    ap.add_argument("--ps", help="set-formation 要写入的 9 槽阵型串，例如 1#2#3#0#5#6#0#8#9")
    ap.add_argument("--owned", default=DEFAULT_OWNED,
                    help=f"拥有精灵快照路径（用于阵型契约兽校验，默认 {DEFAULT_OWNED}）")
    ap.add_argument("--hero-skill", type=int, help="set-formation / auto-challenge 阵容写入时可选：设置英雄技 id")
    ap.add_argument("--psychics-skill", type=int, help="set-formation / auto-challenge 阵容写入时可选：设置通灵/战术技 id")
    ap.add_argument("--affix", type=int, help="set-formation / auto-challenge 阵容写入时可选：阵法属性 id（0..9，0=无）")
    ap.add_argument("--transform-target", type=int, help="set-formation / auto-challenge 阵容写入时可选：把当前赋能技指定到该精灵实例 id")
    ap.add_argument("--ci", help="可选：指定 changeSetId；省略时 --apply 现场生成")
    ap.add_argument("--apply", action="store_true", help="发送写命令（必须同时提供 --user-said）")
    ap.add_argument("--user-said", help="用户明确要求执行该写操作的原话")
    ap.add_argument("--confirm-file", default="", help="挑战写前必填：sim/confirm.py 输出 JSON（verdict=confirmed）")
    ap.add_argument("--confirm-stage", default="", help="可选：指定本地确认结果中的目标关卡 ID；省略时要求至少一个 cleared 关卡")
    ap.add_argument("--wait-ms", type=int, default=8000, help="等待接口回包毫秒数（默认 8000）")
    ap.add_argument("--fallback-mode", choices=["background", "sync", "none"], default="background",
                    help="直接挑战失败后的本地回退方式：background=异步启动后立即退出（默认），sync=阻塞等待，none=不启动")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}，必须放仓库外）")
    args = ap.parse_args(argv)
    lineup_error = CHALLENGE_POLICY.validate_same_lineup_tries(args.same_lineup_tries, flag="--same-lineup-tries")
    if lineup_error:
        print(lineup_error, file=sys.stderr)
        return 2

    if args.apply and args.op in READ_ONLY_OPS:
        print(f"提示：--op {args.op} 是只读查询，不需要 --apply。", file=sys.stderr)
    if args.apply and not str(args.user_said or "").strip():
        raise SystemExit("--apply 必须提供用户明确指令原话 --user-said")
    CHALLENGE_WRITE_OPS = ("challenge", "challenge-boss", "auto-challenge", "try-use-pass")
    if args.apply and args.op in CHALLENGE_WRITE_OPS:
        want = [str(args.confirm_stage).strip()] if str(args.confirm_stage or "").strip() else None
        ok_confirm, confirm_issues, local_confirm_summary = WRITE_UTILS.validate_local_confirm_file(args.confirm_file, want)
        if not ok_confirm:
            print("错误：本地模拟确认门禁未通过，已阻断挑战且未发送任何写请求：", file=sys.stderr)
            for issue in confirm_issues:
                print(" - " + issue, file=sys.stderr)
            return 2
    strategy_team_id: int | None = None
    try:
        tasks = load_task_config()
        if args.op == "auto-challenge":
            action = None
            stages = load_stage_config()
            maps = parse_maps(args.maps)
            lineup_candidates = load_lineup_candidates(args.lineup_file) if args.lineup_file else []
            max_lineup_tries = args.max_lineup_tries if args.max_lineup_tries > 0 else None
            owned_pets = load_owned_pets(args.owned)
            for candidate_ps in lineup_candidates:
                validate_formation_contracts(candidate_ps, owned_pets)
        elif args.op == "set-formation":
            if not args.ps:
                raise ConfigError("set-formation 需要 --ps")
            build_formation_js(args.ps, args.wait_ms, hero_skill=args.hero_skill, psychics_skill=args.psychics_skill, affix_attribute_id=args.affix, transform_target=args.transform_target)
            validate_formation_contracts(args.ps, load_owned_pets(args.owned))
            action = None
            stages = None
            maps = []
            lineup_candidates = []
            max_lineup_tries = None
        elif args.op == "enemy-team":
            action = None
            stages = load_stage_config() if args.team_id is None else None
            if args.team_id is not None:
                if int(args.team_id) <= 0:
                    raise ConfigError(f"--team-id 必须为正整数：{args.team_id}")
                enemy_team_id = int(args.team_id)
            else:
                if args.map_id is None or args.node is None or args.level_index is None:
                    raise ConfigError("enemy-team 需要 --team-id，或同时提供 --map-id、--node、--level-index")
                enemy_team_id = resolve_stage_level_team_id(stages or {}, int(args.map_id), int(args.node), int(args.level_index))
            build_enemy_team_js(enemy_team_id)
            maps = []
            lineup_candidates = []
            max_lineup_tries = None
        elif args.op == "strategy":
            action = None
            stages = load_stage_config()
            strategy_team_id = args.team_id
            if strategy_team_id is None:
                if args.map_id is None or args.node is None or args.level_index is None:
                    raise ConfigError("strategy 需要 --team-id，或同时提供 --map-id、--node、--level-index")
                strategy_team_id = resolve_stage_level_team_id(stages or {}, int(args.map_id), int(args.node), int(args.level_index))
            if int(strategy_team_id) <= 0:
                raise ConfigError(f"--team-id 必须为正整数：{strategy_team_id}")
            load_strategy_module().build_query_js(int(strategy_team_id), args.wait_ms)
            maps = []
            lineup_candidates = []
            max_lineup_tries = None
        else:
            enemy_team_id = None
            action = build_action(
                args.op,
                map_id=args.map_id,
                node=args.node,
                task_id=args.task_id,
                guide_id=args.guide_id,
                ch=args.ch,
                ci=args.ci,
            )
            stages = None
            maps = []
            lineup_candidates = []
            max_lineup_tries = None
    except ConfigError as e:
        raise SystemExit(str(e))

    out_arg = args.out
    if args.op == "strategy" and out_arg == DEFAULT_OUT:
        out_arg = DEFAULT_STRATEGY_OUT
    try:
        out_path = WRITE_UTILS.assert_outside_repo(out_arg, label="--out", repo_root=REPO)
        if args.battle_log_dir:
            WRITE_UTILS.assert_outside_repo(args.battle_log_dir, label="--battle-log-dir", repo_root=REPO)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    if args.op == "set-formation" and not args.apply:
        preview = {
            "ok": True,
            "applied": False,
            "op": "set-formation",
            "ps": args.ps,
            "heroSkill": args.hero_skill,
            "psychicsSkill": args.psychics_skill,
            "affixAttributeId": args.affix,
            "transformTarget": args.transform_target,
            "writeAttempted": 0,
            "writeOk": 0,
            "ambiguousWrite": 0,
            "ambiguousConfirmedWrite": 0,
            "ambiguousPendingWrite": 0,
            "verifiedByReadback": False,
            "warnings": [],
            "note": "只读预览，未连接游戏；加 --apply --user-said 才写入阵型",
        }
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        WRITE_UTILS.atomic_write_json(out_path, preview, indent=1)
        print(json.dumps(preview, ensure_ascii=False, indent=1))
        return 0

    api = load_api_module()
    client = api.AQLibClient(
        cdp=args.cdp,
        headless=bool(args.headless),
        chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"),
        startup_timeout=60,
    )
    started = time.time()

    def emit_progress(message: str) -> None:
        print(f"[progress +{time.time() - started:.1f}s] {message}", file=sys.stderr, flush=True)

    direct_failure: dict[str, Any] | None = None
    emit_progress(f"开始 {args.op}（连接已登录会话）")
    with client:
        emit_progress("会话已连接，发送请求")
        if args.op == "auto-challenge":
            def _progress_printer(rec: dict[str, Any]) -> None:
                print(f"[progress +{rec.get('elapsedSec')}s] {rec.get('message')}", file=sys.stderr, flush=True)

            val = run_auto_challenge(
                client, stages or {}, maps, apply=bool(args.apply), wait_ms=args.wait_ms,
                lineup_candidates=lineup_candidates, max_lineup_tries=max_lineup_tries,
                battle_interval_ms=args.battle_interval_ms, battle_retry_limit=args.battle_retry_limit,
                same_lineup_tries=args.same_lineup_tries,
                progress_cb=_progress_printer, max_nodes=max(0, int(args.max_nodes)),
                hero_skill=args.hero_skill, psychics_skill=args.psychics_skill,
                affix_attribute_id=args.affix, transform_target=args.transform_target,
                max_duration_sec=args.max_duration_sec,
                battle_log_dir=os.path.abspath(args.battle_log_dir) if args.battle_log_dir else None,
            )
        elif args.op == "strategy":
            smod = load_strategy_module()
            raw_res = client.eval(smod.build_query_js(int(strategy_team_id or 0), args.wait_ms))
            owned_pets = load_owned_pets(args.owned)
            val = smod.build_strategy_doc(
                raw_res, team_id=int(strategy_team_id or 0), owned_pets=owned_pets,
                evo_entries=load_evo_entries(), stages=stages or {}, state=None,
            )
            val["applied"] = False
        elif args.op == "enemy-team":
            res = client.eval(build_enemy_team_js(enemy_team_id))
            if isinstance(res, dict):
                val = dict(res)
            else:
                val = {"ok": False, "error": "敌方队伍查询返回为空"}
            val["applied"] = False
            if not isinstance(val.get("errors"), list):
                val["errors"] = [str(val.get("error"))] if val.get("error") else []
            val["teamId"] = val.get("teamId") or enemy_team_id
        elif args.op == "set-formation":
            res = client.eval(build_formation_js(
                args.ps, args.wait_ms, hero_skill=args.hero_skill, psychics_skill=args.psychics_skill,
                affix_attribute_id=args.affix, transform_target=args.transform_target,
            ))
            val = build_set_formation_result(
                args.ps, res,
                hero_skill=args.hero_skill, psychics_skill=args.psychics_skill,
                affix_attribute_id=args.affix, transform_target=args.transform_target,
            )
        elif args.op == "claim-tasks":
            val = dict(client.eval(build_js(action, False, args.wait_ms)))
            plan = build_claim_plan(val.get("before"), tasks) if val.get("ok") else []
            val["claimPlan"] = plan
            val["claims"] = []
            val["applied"] = False
            val["after"] = None
            val["payload"] = None
            if args.apply and val.get("ok") and plan:
                batch = client.eval(build_claim_tasks_js([x["taskId"] for x in plan], args.wait_ms))
                val["applied"] = True
                val["payload"] = {"taskIds": [x["taskId"] for x in plan]}
                val["claims"] = batch.get("claims") or []
                val["after"] = batch.get("after")
                val["afterOk"] = batch.get("afterOk")
                raw_errors = list(val.get("errors") or []) + list(batch.get("errors") or [])
                after_raw = val.get("after")
                after_ok = bool(isinstance(after_raw, dict) and response_ok(after_raw))
                claimed_ids = set()
                if after_ok:
                    for x in after_raw.get("tr") or []:
                        tid = _state_int(x)
                        if tid is not None:
                            claimed_ids.add(tid)
                claim_statuses: list[dict[str, Any]] = []
                claimed_effective: list[bool] = []
                attempted_ids: list[int] = []
                confirmed_ids: set[int] = set()
                for claim in val["claims"]:
                    if not isinstance(claim, dict):
                        continue
                    st = classify_response(claim.get("response"))
                    claim_statuses.append(st)
                    tid = _state_int(claim.get("taskId")) or 0
                    attempted_ids.append(tid)
                    eff_ok = bool(st["ok"])
                    if not eff_ok and st["ambiguous"] and tid in claimed_ids:
                        eff_ok = True
                        confirmed_ids.add(tid)
                        claim["ok"] = True
                        claim["verifiedByReadback"] = True
                        claim["ambiguousConfirmedWrite"] = True
                    claimed_effective.append(eff_ok)
                val["errors"] = [
                    e for e in raw_errors
                    if not any(str(e).startswith(f"任务 {tid} 领取失败：") for tid in confirmed_ids)
                ]
                val["writeAttempted"] = len(claim_statuses)
                val["writeOk"] = sum(1 for st in claim_statuses if st["ok"])
                val["ambiguousWrite"] = sum(1 for st in claim_statuses if st["ambiguous"] and not st["ok"])
                val["ambiguousConfirmedWrite"] = len(confirmed_ids)
                val["ambiguousPendingWrite"] = max(0, val["ambiguousWrite"] - len(confirmed_ids))
                val["verifiedByReadback"] = bool(confirmed_ids)
                val["warnings"] = list(val.get("warnings") or [])
                if confirmed_ids:
                    msg = f"写响应不确定（共 {len(confirmed_ids)} 个任务），但写后回读 tr 已确认领取成功"
                    if msg not in val["warnings"]:
                        val["warnings"].append(msg)
                plan_ids = [int(x["taskId"]) for x in plan]
                all_attempted = sorted(attempted_ids) == sorted(plan_ids) and len(attempted_ids) == len(plan_ids)
                all_effective_ok = bool(claimed_effective) and all(claimed_effective)
                effective_ok = after_ok and all_attempted and all_effective_ok and not val["errors"]
                val["ok"] = bool(val.get("ok")) and (bool(batch.get("ok")) or effective_ok)
            elif args.apply and val.get("ok") and not plan:
                val["ok"] = True
                val["errors"] = []
            else:
                val["ok"] = bool(val.get("ok"))
        else:
            write_apply = bool(args.apply) and args.op not in READ_ONLY_OPS
            val = client.eval(build_js(action, write_apply, args.wait_ms))
            if write_apply and isinstance(val, dict):
                annotate_generic_write_result(val, args.op, action)
            if write_apply and args.op in BATTLE_OPS:
                max_same_tries = CHALLENGE_POLICY.require_same_lineup_tries(
                    args.same_lineup_tries, flag="--same-lineup-tries",
                )
                write_totals = {
                    "writeAttempted": int((val or {}).get("writeAttempted") or 0) if isinstance(val, dict) else 0,
                    "writeOk": int((val or {}).get("writeOk") or 0) if isinstance(val, dict) else 0,
                    "ambiguousWrite": int((val or {}).get("ambiguousWrite") or 0) if isinstance(val, dict) else 0,
                    "ambiguousConfirmedWrite": int((val or {}).get("ambiguousConfirmedWrite") or 0) if isinstance(val, dict) else 0,
                    "ambiguousPendingWrite": int((val or {}).get("ambiguousPendingWrite") or 0) if isinstance(val, dict) else 0,
                    "verifiedByReadback": bool((val or {}).get("verifiedByReadback")) if isinstance(val, dict) else False,
                    "warnings": list((val or {}).get("warnings") or []) if isinstance(val, dict) else [],
                }

                def direct_attempt_summary(v: dict[str, Any], idx: int) -> dict[str, Any]:
                    r = v.get("response") if isinstance(v, dict) and isinstance(v.get("response"), dict) else None
                    b = battle_result(r)
                    return {
                        "attempt": idx,
                        "ok": v.get("ok") if isinstance(v, dict) else False,
                        "battleWin": b.get("win") if isinstance(b, dict) else None,
                        "battleId": b.get("bi") if isinstance(b, dict) else None,
                        "elapsedSec": v.get("elapsedSec") if isinstance(v, dict) else None,
                    }

                attempts = [direct_attempt_summary(val, 1)]
                resp = val.get("response") if isinstance(val.get("response"), dict) else None
                br = battle_result(resp)
                win_code = None
                if br is not None:
                    try:
                        win_code = int(br.get("win"))
                    except (TypeError, ValueError):
                        win_code = None
                # 同一阵容已结算战败后继续刷关，默认至少 10 次，中途获胜即停。
                while (br is not None and win_code is not None and win_code != 0
                       and len(attempts) < max_same_tries):
                    if args.battle_interval_ms and args.battle_interval_ms > 0:
                        time.sleep(float(args.battle_interval_ms) / 1000.0)
                    emit_progress(f"同阵刷关：第 {len(attempts)}/{max_same_tries} 次挑战失败"
                                  f"（battleId={br.get('bi')}），继续原阵第 {len(attempts) + 1} 次")
                    val = client.eval(build_js(action, write_apply, args.wait_ms))
                    if isinstance(val, dict):
                        annotate_generic_write_result(val, args.op, action)
                        for key in ("writeAttempted", "writeOk", "ambiguousWrite", "ambiguousConfirmedWrite",
                                    "ambiguousPendingWrite"):
                            write_totals[key] += int(val.get(key) or 0)
                        if val.get("verifiedByReadback"):
                            write_totals["verifiedByReadback"] = True
                        for msg in val.get("warnings") or []:
                            if msg not in write_totals["warnings"]:
                                write_totals["warnings"].append(msg)
                    attempts.append(direct_attempt_summary(val, len(attempts) + 1))
                    resp = val.get("response") if isinstance(val.get("response"), dict) else None
                    br = battle_result(resp)
                    win_code = None
                    if br is not None:
                        try:
                            win_code = int(br.get("win"))
                        except (TypeError, ValueError):
                            win_code = None
                if isinstance(val, dict):
                    val.update(write_totals)
                    val["battleAttempts"] = attempts
                    val["sameLineupTries"] = max_same_tries
                if br is not None and win_code is not None and win_code != 0:
                    direct_failure = {"br": br, "win": win_code, "error": None}
                    try:
                        direct_failure["stopContext"] = derive_direct_failure_context(val.get("before"), load_stage_config())
                    except Exception as exc:
                        direct_failure["error"] = f"{type(exc).__name__}: {exc}"
                    team_id = (direct_failure.get("stopContext") or {}).get("enemyTeamId")
                    if team_id:
                        try:
                            eres = client.eval(build_enemy_team_js(int(team_id)))
                            if isinstance(eres, dict) and eres.get("ok"):
                                direct_failure["enemyTeam"] = eres
                            else:
                                direct_failure["enemyTeamError"] = (
                                    eres.get("error") if isinstance(eres, dict) else "敌方队伍查询返回为空"
                                ) or "敌方队伍查询失败"
                        except Exception as exc:
                            direct_failure["enemyTeamError"] = f"{type(exc).__name__}: {exc}"
    val["schema"] = "aoqi-newbietraining/1"
    val["activity"] = ACTIVITY_NAME
    val["actId"] = ACT_ID
    val["op"] = args.op
    val["userSaid"] = args.user_said
    val["collectedAt"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    val["elapsedSec"] = round(time.time() - started, 1)
    if args.op not in ("set-formation", "enemy-team", "strategy"):
        val["stateBefore"] = parse_state(val.get("before"), tasks)
        if val.get("after") is not None:
            val["stateAfter"] = parse_state(val.get("after"), tasks)
    if args.op == "claimable" and isinstance(val, dict) and val.get("ok"):
        try:
            val["claimablePets"] = load_strategy_module().build_claimable_pets_report(
                val.get("before"),
                owned_pets=load_owned_pets(args.owned),
                evo_entries=load_evo_entries(),
                stages=load_stage_config() or {},
            )
        except Exception as exc:
            val["claimablePets"] = {
                "schema": "aoqi-claimable-pets/1", "readOnly": True, "ok": False,
                "error": f"{type(exc).__name__}: {exc}", "currentMap": None,
                "summary": {"totalRewards": 0, "directClaimableCount": 0, "statusCounts": {}},
                "directClaimablePets": [], "rewards": [],
            }
    direct_fallback_paths: dict[str, str] | None = None
    if direct_failure is not None:
        direct_fallback_paths = direct_failure_paths(out_path, args.battle_log_dir)
        val["battleLost"] = True
        val["battleWin"] = direct_failure["win"]
        val["fallback"] = {
            "triggered": False,
            "status": "pending",
            "out": direct_fallback_paths["fallbackOut"],
            "stagePath": direct_fallback_paths["fallbackStage"],
        }
        ctx = direct_failure.get("stopContext")
        if ctx:
            val["stopReason"] = "battle-lost"
            val["stopContext"] = ctx
        try:
            log_path, log_summary = save_server_battle_log(direct_failure["br"], direct_fallback_paths["logDir"], 1)
            val["battleLogPath"] = log_path
            val["battleLogSummary"] = log_summary
            val["steps"] = [{
                "seq": 1,
                "op": args.op,
                "payload": val.get("payload"),
                "ok": val.get("ok"),
                "r": (val.get("response") or {}).get("r") if isinstance(val.get("response"), dict) else None,
                "error": None,
                "battleWin": direct_failure["win"],
                "battleId": direct_failure["br"].get("bi"),
                "battleLogPath": log_path,
                "battleLogSummary": log_summary,
            }]
        except Exception as exc:
            val["battleLogError"] = f"{type(exc).__name__}: {exc}"
        if direct_failure.get("enemyTeam"):
            try:
                enemy_path = direct_fallback_paths["enemyTeamPath"]
                WRITE_UTILS.atomic_write_json(enemy_path, direct_failure["enemyTeam"], indent=1)
                val["enemyTeamPath"] = enemy_path
            except OSError as exc:
                val["enemyTeamError"] = f"{type(exc).__name__}: {exc}"
        elif direct_failure.get("enemyTeamError"):
            val["enemyTeamError"] = direct_failure["enemyTeamError"]
    WRITE_UTILS.finalize_write_result(val, action="请先只读复核逐梦之途结果")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    WRITE_UTILS.atomic_write_json(out_path, val, indent=1)
    if direct_failure is not None and direct_fallback_paths is not None:
        if direct_failure.get("error") or not val.get("stopContext"):
            val["fallback"] = {
                "triggered": False,
                "status": "blocked-missing-context",
                "out": direct_fallback_paths["fallbackOut"],
                "stagePath": direct_fallback_paths["fallbackStage"],
                "error": direct_failure.get("error") or "缺少 stopContext",
            }
        elif not val.get("battleLogPath"):
            val["fallback"] = {
                "triggered": False,
                "status": "blocked-missing-log",
                "out": direct_fallback_paths["fallbackOut"],
                "stagePath": direct_fallback_paths["fallbackStage"],
                "error": val.get("battleLogError") or "未保存失败场次服务端战斗日志",
            }
        elif args.fallback_mode == "none":
            val["fallback"] = {
                "triggered": False,
                "status": "skipped",
                "mode": "none",
                "out": direct_fallback_paths["fallbackOut"],
                "stagePath": direct_fallback_paths["fallbackStage"],
            }
        elif args.fallback_mode == "sync":
            fallback = run_direct_failure_fallback(
                out_path,
                direct_fallback_paths,
                enemy_team_path=val.get("enemyTeamPath"),
                battle_log_path=val.get("battleLogPath"),
            )
            if val.get("enemyTeamError") and "enemyTeamError" not in fallback:
                fallback["enemyTeamError"] = val["enemyTeamError"]
            val["fallback"] = fallback
        else:
            fallback = start_direct_failure_fallback(
                out_path,
                direct_fallback_paths,
                enemy_team_path=val.get("enemyTeamPath"),
                battle_log_path=val.get("battleLogPath"),
            )
            if val.get("enemyTeamError") and "enemyTeamError" not in fallback:
                fallback["enemyTeamError"] = val["enemyTeamError"]
            val["fallback"] = fallback
        WRITE_UTILS.finalize_write_result(val, action="请先只读复核逐梦之途结果")
        WRITE_UTILS.atomic_write_json(out_path, val, indent=1)
        if val.get("fallback", {}).get("status") == "running":
            emit_progress(f"战败结果已落盘，本地回退后台运行 pid={val['fallback'].get('pid')}；立即退出")
        else:
            emit_progress(f"本地回退状态：{val.get('fallback', {}).get('status')}")
    if args.op == "auto-challenge":
        summary = summarize_auto(val, tasks)
        summary["appliedUserSaid"] = args.user_said
    elif args.op == "set-formation":
        res = val.get("response") if isinstance(val.get("response"), dict) else {}
        summary = {
            "ok": val.get("ok"),
            "applied": val.get("applied"),
            "op": "set-formation",
            "ps": args.ps,
            "svc_ps": res.get("svc_ps"),
            "svc_power": res.get("svc_power"),
            "svcHeroSkill": res.get("svc_hero_skill"),
            "svcPsychicsSkill": res.get("svc_psychics_skill"),
            "svcAffix": res.get("svc_affix"),
            "error": res.get("error"),
            "errors": val.get("errors") or [],
        }
    elif args.op == "strategy":
        analysis = val.get("analysis") if isinstance(val.get("analysis"), dict) else {}
        asummary = analysis.get("summary") if isinstance(analysis.get("summary"), dict) else {}
        missing = []
        for mp in analysis.get("missingPets") or []:
            missing.append({
                "raceId": mp.get("raceId"),
                "name": mp.get("name"),
                "directClaimAvailable": mp.get("directClaimAvailable"),
                "directClaimSources": mp.get("directClaimSources") or [],
            })
        form = analysis.get("accountFormation") if isinstance(analysis.get("accountFormation"), dict) else {}
        summary = {
            "ok": val.get("ok"),
            "applied": False,
            "op": "strategy",
            "teamId": val.get("teamId") or strategy_team_id,
            "officialAvailable": analysis.get("officialAvailable"),
            "totalPets": asummary.get("totalPets", 0),
            "ownedCount": asummary.get("ownedCount", 0),
            "missingCount": asummary.get("missingCount", 0),
            "missingDirectClaimCount": asummary.get("missingDirectClaimCount", 0),
            "missingPets": missing,
            "formationValid": form.get("valid"),
            "formationPs": form.get("ps"),
            "error": val.get("error"),
            "errors": val.get("errors") or [],
        }
    elif args.op == "claimable":
        rep = val.get("claimablePets") if isinstance(val.get("claimablePets"), dict) else {}
        rsum = rep.get("summary") if isinstance(rep.get("summary"), dict) else {}
        pets_rows = []
        for item in rep.get("directClaimablePets") or []:
            pets_rows.append({
                "mapId": item.get("mapId"),
                "nodeId": item.get("nodeId"),
                "nodeName": item.get("nodeName"),
                "raceId": item.get("raceId"),
                "name": item.get("name"),
                "evoType": item.get("evoType"),
                "rewardKind": item.get("rewardKind"),
                "status": item.get("status"),
                "directClaimAvailable": item.get("directClaimAvailable"),
                "actionHint": item.get("actionHint"),
            })
        summary = {
            "ok": val.get("ok") and rep.get("ok") is not False,
            "applied": False,
            "op": "claimable",
            "currentMap": rep.get("currentMap"),
            "totalRewards": rsum.get("totalRewards", 0),
            "directClaimableCount": rsum.get("directClaimableCount", len(pets_rows)),
            "directClaimablePets": pets_rows,
            "statusCounts": rsum.get("statusCounts") or {},
            "note": rep.get("note"),
            "error": rep.get("error") or val.get("error"),
            "errors": val.get("errors") or [],
        }
    elif args.op == "enemy-team":
        pose = val.get("pose") if isinstance(val.get("pose"), list) else []
        attr_counts: dict[str, int] = {}
        units = []
        for entry in pose:
            pet = entry.get("pet") if isinstance(entry, dict) and isinstance(entry.get("pet"), dict) else None
            if not pet:
                continue
            units.append({
                "slot": entry.get("slot"),
                "raceId": pet.get("raceId"),
                "name": pet.get("name"),
                "attr": pet.get("attr"),
                "pos": pet.get("pos"),
            })
            attr = str(pet.get("attr") or "")
            if attr:
                attr_counts[attr] = attr_counts.get(attr, 0) + 1
        summary = {
            "ok": val.get("ok"),
            "applied": False,
            "op": "enemy-team",
            "teamId": val.get("teamId") or enemy_team_id,
            "ps": val.get("ps"),
            "heroSkill": val.get("heroSkill"),
            "unitCount": len(units),
            "attrCounts": attr_counts,
            "units": units,
            "error": val.get("error"),
            "errors": val.get("errors") or [],
        }
    else:
        summary = summarize(val, tasks)
    summary["out"] = out_path
    summary["elapsedSec"] = val.get("elapsedSec")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0 if summary["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
