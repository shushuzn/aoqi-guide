# -*- coding: utf-8 -*-
"""逐梦之途协议响应解析、奖励翻译与自动计划公共函数。

从 `aoqi/newbie/newbietraining.py` 拆出，供主入口与 `aoqi.newbie.newbietraining_auto` 静态共用，
避免自动挑战循环通过模块代理反向读取主入口。
"""
from __future__ import annotations

import os
from typing import Any

from aoqi.challenges import challenge as CHALLENGE
from aoqi.core import write_utils as WRITE_UTILS

from .newbietraining_config import (
    DEFAULT_EVO_CONFIG,
    ERR_MESSAGES,
    REWARD_KIND_LABELS,
    ConfigError,
    map_node_list,
    map_progress,
)


def save_server_battle_log(br: dict[str, Any], battle_log_dir: str, seq: int) -> tuple[str, dict[str, Any]]:
    """把服务端 br 保存为仓库外可回放日志，返回 (path, summary)。"""
    log = CHALLENGE.normalize_battle_log(br)
    os.makedirs(battle_log_dir, exist_ok=True)
    base = f"battle-{int(seq):03d}-{br.get('bi') or 'unknown'}"
    path = os.path.join(battle_log_dir, base + ".json")
    suffix = 1
    while os.path.exists(path):
        suffix += 1
        path = os.path.join(battle_log_dir, f"{base}-{suffix}.json")
    WRITE_UTILS.atomic_write_json(path, log, indent=1)
    return path, CHALLENGE.summarize_battle_log(log)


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
