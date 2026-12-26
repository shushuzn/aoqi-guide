#!/usr/bin/env python3
"""星轨（天迹星轮）与元魂等阶配置的输出整理。

口径：
- 六维属性（生命/双攻/双防/速度）已由实际面板承载，不在这里重复加；
- 选中星迹与元魂等阶带来的面板外概率属性（暴击/防暴/命中/闪避/破击/格挡）
  汇总在 ``effects.json`` 的 ``chance`` 中，由引擎挂到单位上；
- 求解结果输出本次模拟采用的星轨配置（选中星迹）与元魂等阶，便于复现。
"""
from __future__ import annotations


def astrolabe_config(entry: dict | None) -> dict:
    """整理一只精灵的星轨配置（选中星迹、突破状态与面板外概率属性）。"""
    if not isinstance(entry, dict):
        return {"breakthrough": None, "twinkleCount": 0, "selected": [], "chance": {}}
    selected = []
    for t in entry.get("selected") or []:
        if not isinstance(t, dict):
            continue
        selected.append({
            "defineId": t.get("defineId"),
            "name": t.get("name"),
            "exclusive": bool(t.get("exclusive", False)),
            "basicBuff": t.get("basicBuff") or "",
            "twinkleBuff": t.get("twinkleBuff") or "",
            "twinkleProps": t.get("twinkleProps") or "",
            "chance": dict(t.get("chance") or {}),
            "modeled": list(t.get("modeled") or []),
            "unmodeled": list(t.get("unmodeled") or []),
        })
    return {
        "breakthrough": entry.get("breakthrough"),
        "twinkleCount": entry.get("twinkleCount", len(selected)),
        "selected": selected,
        "chance": dict(entry.get("chance") or {}),
    }


def lineup_astrolabe_config(lineup: list[tuple[int, str]], own_astrolabe: dict | None) -> list[dict]:
    """按布阵输出每只上场精灵的星轨配置（未提供星轨文件时返回空配置）。"""
    own_astrolabe = own_astrolabe or {}
    out = []
    for cell, sid in sorted(lineup):
        out.append({"cell": int(cell), "sid": str(sid),
                    **astrolabe_config(own_astrolabe.get(str(sid)))})
    return out


def yuanhun_config(entry: dict | None) -> dict:
    """整理一只精灵的元魂等阶配置（各槽职业、等阶、面板外概率属性）。"""
    if not isinstance(entry, dict):
        return {"slots": [], "chance": {}}
    slots = []
    for sl in entry.get("slots") or []:
        if not isinstance(sl, dict):
            continue
        slots.append({
            "jobId": sl.get("jobId"),
            "jobName": sl.get("jobName") or "",
            "jobLevel": sl.get("jobLevel"),
            "levelName": sl.get("levelName") or "",
            "effectDesc": sl.get("effectDesc") or "",
            "chance": dict(sl.get("chance") or {}),
            "modeled": list(sl.get("modeled") or []),
            "unmodeled": list(sl.get("unmodeled") or []),
        })
    return {"slots": slots, "chance": dict(entry.get("chance") or {})}


def lineup_yuanhun_config(lineup: list[tuple[int, str]], own_yuanhun: dict | None) -> list[dict]:
    """按布阵输出每只上场精灵的元魂等阶配置（未提供元魂文件时返回空配置）。"""
    own_yuanhun = own_yuanhun or {}
    out = []
    for cell, sid in sorted(lineup):
        out.append({"cell": int(cell), "sid": str(sid),
                    **yuanhun_config(own_yuanhun.get(str(sid)))})
    return out
