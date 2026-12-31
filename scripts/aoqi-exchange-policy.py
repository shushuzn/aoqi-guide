#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""账号级禁换策略（所有兑换商店/活动共用）。

用户在账号级别明确禁止兑换以下奖励；各兑换脚本（排位商店、月福利中心、联盟商店、
回归兑换、四期宝库等）统一通过本模块判定，禁止在单个脚本里另维护按商店 index
硬编码的禁换表。

规则按奖励名称或材料 key 匹配，不绑定商店 index：
- 直接奖励（BatchMaterial / Material）同时按名称和材料 key 判定；
- Choice 商品任选项包含禁换材料时整项阻断（例如“皮肤/皮肤碎片多选1”）；
- 强化类商品（Strengthen / CommonEnhancePrize）的 simpleParams 可能附带可选的
  材料兜底项，只按名称判定，避免误伤红星/元魂强化。
"""
from __future__ import annotations

import re
from typing import Any

SCHEMA = "aoqi-exchange-policy/1"

# 顺序即判定优先级；reason 文案保留“账号规则禁止兑换…”前缀，兼容现有预览/门禁。
FORBIDDEN_REWARDS = (
    {"name": "金币", "materialKeys": ("8:1",)},
    {"name": "皮肤碎片", "materialKeys": ("4:3063",)},
    {"name": "神觉水晶", "materialKeys": ("4:3092",)},
    {"name": "聚星精华", "materialKeys": ("4:2078",)},
    {"name": "经验元魂", "materialKeys": ("4:1384",)},
    {"name": "微灵星元", "materialKeys": ("138:90",)},
    {"name": "拓星精华", "materialKeys": ("4:3194",)},
)
FORBIDDEN_NAMES = tuple(rule["name"] for rule in FORBIDDEN_REWARDS)
FORBIDDEN_MATERIAL_KEYS = frozenset(
    key for rule in FORBIDDEN_REWARDS for key in rule["materialKeys"]
)


def material_key(mtype: Any, mid: Any) -> str:
    return f"{int(mtype)}:{int(mid)}"


def normalize_base_name(name: Any) -> str:
    text = str(name or "").strip()
    text = text.replace("＊", "*")
    return re.sub(r"\*.*$", "", text).strip()


def material_keys_from_simple_params(simple_params: Any) -> tuple[str, ...]:
    """从 simpleParams 中解析所有直接材料条目（兼容 BatchMaterial/Material/Choice）。"""
    text = str(simple_params or "")
    keys: list[str] = []
    for raw_part in text.split("|"):
        part = raw_part.strip()
        if part.startswith("Choice,"):
            part = part[len("Choice,"):].strip()
        if not part:
            continue
        m = re.match(r"^(?:BatchMaterial|Material),(\d+):(\d+)(?::\d+)?", part)
        if m:
            key = f"{int(m.group(1))}:{int(m.group(2))}"
            if key not in keys:
                keys.append(key)
    return tuple(keys)


def material_keys_from_grant(grant: Any) -> tuple[str, ...]:
    if not isinstance(grant, dict):
        return ()
    try:
        mtype = int(grant.get("type"))
        mid = int(grant.get("id"))
    except (TypeError, ValueError):
        return ()
    return (f"{mtype}:{mid}",)


def option_material_keys(options: Any) -> tuple[str, ...]:
    keys: list[str] = []
    for opt in (options or []):
        if not isinstance(opt, dict):
            continue
        ident = str(opt.get("ident") or "").strip()
        if re.fullmatch(r"\d+:\d+", ident) and ident not in keys:
            keys.append(ident)
        elif opt.get("type") is not None and opt.get("id") is not None:
            try:
                key = f"{int(opt['type'])}:{int(opt['id'])}"
            except (TypeError, ValueError):
                continue
            if key not in keys:
                keys.append(key)
    return tuple(keys)


def forbidden_reason(name: Any, *, kind: str = "", simple_params: Any = "",
                     grant: Any = None, options: Any = None) -> str | None:
    """返回商品级禁换原因；None 表示该商品不在禁换清单内。"""
    base = normalize_base_name(name)
    keys: set[str] = set()
    if kind in ("BatchMaterial", "Material", "Choice", "unknown", ""):
        keys.update(material_keys_from_simple_params(simple_params))
        keys.update(material_keys_from_grant(grant))
        keys.update(option_material_keys(options))
    else:
        # 强化类商品可能带可选材料兜底项，只按名称判定。
        keys.update(material_keys_from_grant(grant))
    for rule in FORBIDDEN_REWARDS:
        if base == rule["name"] or any(k in keys for k in rule["materialKeys"]):
            return f"账号规则禁止兑换{rule['name']}（{str(name or '').strip()}）"
    return None


def annotate_item(item: dict[str, Any]) -> str | None:
    """为商品 dict 写入 forbiddenReason 并返回原因（无则返回 None）。"""
    reason = forbidden_reason(
        item.get("name") or item.get("basicDescription") or "",
        kind=str(item.get("kind") or ""),
        simple_params=item.get("simpleParams") or "",
        grant=item.get("grant"),
        options=item.get("options"),
    )
    if reason:
        item["forbiddenReason"] = reason
    else:
        item.pop("forbiddenReason", None)
    return reason
