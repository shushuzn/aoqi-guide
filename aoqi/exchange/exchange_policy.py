#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""账号级禁换策略（所有兑换商店/活动共用）。

用户在账号级别明确禁止兑换以下奖励；各兑换脚本（排位商店、月福利中心、联盟商店、
回归兑换、四期宝库等）统一通过本模块判定，禁止在单个脚本里另维护按商店 index
硬编码的禁换表。

规则按奖励名称或材料 key 匹配，不绑定商店 index：
- 直接奖励（BatchMaterial / Material）同时按名称和材料 key 判定；
- Choice 商品按任选项判定：禁换项只写入选项 forbiddenReason，仅当全部选项都禁换时
  才整项阻断（例如“皮肤/皮肤碎片多选1”允许选皮肤，皮肤碎片选项被阻断）；
- 强化类商品（Strengthen / CommonEnhancePrize）的 simpleParams 可能附带可选的
  材料兜底项，只按名称判定，避免误伤红星/元魂强化；
- 亲密度道具（鲜花，材料 type=19）按材料 key 前缀 `19:` 或名称（永恒誓言/鲜花等）拦截。
"""
from __future__ import annotations

import json
import os
import re
from typing import Any

SCHEMA = "aoqi-exchange-policy/1"


def _material_key(mtype: Any, mid: Any) -> str:
    return f"{int(mtype)}:{int(mid)}"


def _load_experience_fruit_keys() -> tuple[str, ...]:
    repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    path = os.path.join(repo_root, "scripts", "data", "experience-fruits.json")
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list) or not items:
        raise RuntimeError(f"经验果目录为空或结构非法：{path}")
    keys: list[str] = []
    for pos, item in enumerate(items):
        if not isinstance(item, dict):
            raise RuntimeError(f"经验果目录 items[{pos}] 必须是对象：{path}")
        try:
            key = _material_key(item["type"], item["id"])
        except (KeyError, TypeError, ValueError) as exc:
            raise RuntimeError(f"经验果目录 items[{pos}] 缺少合法 type/id：{path}") from exc
        if key not in keys:
            keys.append(key)
    return tuple(keys)


EXPERIENCE_FRUIT_KEYS = _load_experience_fruit_keys()

# 顺序即判定优先级；reason 文案保留“账号规则禁止兑换…”前缀，兼容现有预览/门禁。
FORBIDDEN_REWARDS = (
    {"name": "金币", "materialKeys": ("8:1",)},
    {"name": "皮肤碎片", "materialKeys": ("4:3063",)},
    {"name": "高级皮肤碎片", "materialKeys": ("4:3262",)},
    {"name": "神觉水晶", "materialKeys": ("4:3092",)},
    {"name": "神觉源灵", "materialKeys": ("4:3091",)},
    {"name": "聚星石", "materialKeys": ("4:2076",)},
    {"name": "聚星结晶", "materialKeys": ("4:2077",)},
    {"name": "聚星精华", "materialKeys": ("4:2078",)},
    {"name": "源兽碎片", "materialKeys": ("4:1359",)},
    {"name": "炫彩喇叭", "materialKeys": ("4:718",)},
    {"name": "经验元魂", "materialKeys": ("4:1384",)},
    {"name": "元魂觉醒碎片", "materialKeys": ("4:1389",)},
    {"name": "金豆", "materialKeys": ("8:33",)},
    {"name": "经验果", "materialKeys": EXPERIENCE_FRUIT_KEYS, "nameSuffixes": ("经验果",)},
    {"name": "潜能果", "materialKeys": ("4:1098",)},
    {"name": "微灵星元", "materialKeys": ("138:90",)},
    {"name": "拓星精华", "materialKeys": ("4:3194",)},
    {"name": "永恒战勋", "materialKeys": ("4:3237",)},
    {
        "name": "亲密度道具",
        "materialKeys": ("19:3", "19:4", "19:7", "19:21", "19:22", "19:43"),
        "materialKeyPrefixes": ("19:",),
        "names": ("永恒誓言", "心之花语", "倾世玫瑰", "绝世流星"),
        "nameSuffixes": ("鲜花",),
    },
)
FORBIDDEN_NAMES = tuple(rule["name"] for rule in FORBIDDEN_REWARDS)
FORBIDDEN_MATERIAL_KEYS = frozenset(
    key for rule in FORBIDDEN_REWARDS for key in rule["materialKeys"]
)
FORBIDDEN_MATERIAL_PREFIXES = tuple(
    prefix for rule in FORBIDDEN_REWARDS for prefix in rule.get("materialKeyPrefixes", ())
)


def material_key(mtype: Any, mid: Any) -> str:
    return _material_key(mtype, mid)


def normalize_base_name(name: Any) -> str:
    text = str(name or "").strip()
    text = text.replace("＊", "*")
    return re.sub(r"\*.*$", "", text).strip()


def _rule_name_matches(base: str, rule: dict[str, Any]) -> bool:
    if base == rule["name"] or base in rule.get("names", ()):
        return True
    return any(base.endswith(suffix) for suffix in rule.get("nameSuffixes", ()))


def _rule_for_name(name: Any) -> dict[str, Any] | None:
    base = normalize_base_name(name)
    for rule in FORBIDDEN_REWARDS:
        if _rule_name_matches(base, rule):
            return rule
    return None


def _rule_key_matches(key: str, rule: dict[str, Any]) -> bool:
    if key in rule["materialKeys"]:
        return True
    return any(key.startswith(prefix) for prefix in rule.get("materialKeyPrefixes", ()))


def _rule_for_key(key: str) -> dict[str, Any] | None:
    for rule in FORBIDDEN_REWARDS:
        if _rule_key_matches(key, rule):
            return rule
    return None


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
            continue
        if opt.get("type") is not None and opt.get("id") is not None:
            try:
                key = f"{int(opt['type'])}:{int(opt['id'])}"
            except (TypeError, ValueError):
                continue
            if key not in keys:
                keys.append(key)
            continue
        raw = str(opt.get("raw") or "").strip()
        m = re.match(r"^(?:BatchMaterial|Material),(\d+):(\d+)", raw)
        if m:
            key = f"{int(m.group(1))}:{int(m.group(2))}"
            if key not in keys:
                keys.append(key)
    return tuple(keys)


def option_material_key(opt: Any) -> str:
    if not isinstance(opt, dict):
        return ""
    ident = str(opt.get("ident") or "").strip()
    if re.fullmatch(r"\d+:\d+", ident):
        return ident
    if opt.get("type") is not None and opt.get("id") is not None:
        try:
            return f"{int(opt['type'])}:{int(opt['id'])}"
        except (TypeError, ValueError):
            return ""
    raw = str(opt.get("raw") or "").strip()
    m = re.match(r"^(?:BatchMaterial|Material),(\d+):(\d+)", raw)
    if m:
        return f"{int(m.group(1))}:{int(m.group(2))}"
    return ""


def option_display(opt: Any) -> str:
    if not isinstance(opt, dict):
        return str(opt or "").strip()
    for key in ("label", "name", "ident", "raw"):
        val = str(opt.get(key) or "").strip()
        if val:
            return val
    return ""


def option_forbidden_reason(opt: Any) -> str | None:
    """返回单个 Choice 任选项的禁换原因；None 表示该选项允许兑换。"""
    key = option_material_key(opt)
    rule = _rule_for_key(key) if key else None
    if rule:
        return f"账号规则禁止兑换{rule['name']}（{option_display(opt) or key}）"
    if not isinstance(opt, dict):
        return None
    label = opt.get("label") or opt.get("name")
    rule = _rule_for_name(label) if label else None
    if rule:
        return f"账号规则禁止兑换{rule['name']}（{option_display(opt) or str(label)}）"
    return None


def _choice_option_specs(simple_params: Any, options: Any) -> list[dict[str, Any]]:
    if isinstance(options, list) and options:
        return [opt for opt in options if isinstance(opt, dict)]
    text = str(simple_params or "")
    if not text.startswith("Choice,"):
        return []
    specs: list[dict[str, Any]] = []
    for raw in text.split("|")[1:]:
        seg = raw.strip()
        if not seg:
            continue
        parts = seg.split(",")
        kind = parts[0].strip()
        spec: dict[str, Any] = {"kind": kind, "raw": seg}
        if kind in ("Material", "BatchMaterial") and len(parts) >= 2:
            m = re.match(r"^(\d+):(\d+)", parts[1].strip())
            if m:
                spec["type"] = int(m.group(1))
                spec["id"] = int(m.group(2))
                spec["ident"] = f"{int(m.group(1))}:{int(m.group(2))}"
        specs.append(spec)
    return specs


def _choice_option_reasons(simple_params: Any, options: Any) -> list[str]:
    reasons: list[str] = []
    for opt in _choice_option_specs(simple_params, options):
        reason = option_forbidden_reason(opt)
        if reason:
            reasons.append(reason)
    return reasons


def forbidden_reason(name: Any, *, kind: str = "", simple_params: Any = "",
                     grant: Any = None, options: Any = None) -> str | None:
    """返回商品级禁换原因；None 表示该商品不在禁换清单内或仍有可选允许项。"""
    rule = _rule_for_name(name)
    if rule:
        return f"账号规则禁止兑换{rule['name']}（{str(name or '').strip()}）"
    if kind == "Choice":
        specs = _choice_option_specs(simple_params, options)
        reasons = _choice_option_reasons(simple_params, options)
        if specs and len(reasons) == len(specs):
            return reasons[0]
        return None
    keys: set[str] = set()
    if kind in ("BatchMaterial", "Material", "unknown", ""):
        keys.update(material_keys_from_simple_params(simple_params))
        keys.update(material_keys_from_grant(grant))
    else:
        # 强化类商品可能带可选材料兜底项，只按名称判定。
        keys.update(material_keys_from_grant(grant))
    for key in keys:
        rule = _rule_for_key(key)
        if rule:
            return f"账号规则禁止兑换{rule['name']}（{str(name or '').strip()}）"
    return None


def annotate_item(item: dict[str, Any]) -> str | None:
    """为商品 dict 写入 forbiddenReason，并给 Choice 各任选项写入选项级 forbiddenReason。"""
    options = item.get("options")
    kind = str(item.get("kind") or "")
    if kind == "Choice" and isinstance(options, list) and options:
        for opt in options:
            if not isinstance(opt, dict):
                continue
            reason = option_forbidden_reason(opt)
            if reason:
                opt["forbiddenReason"] = reason
            else:
                opt.pop("forbiddenReason", None)
    reason = forbidden_reason(
        item.get("name") or item.get("basicDescription") or "",
        kind=kind,
        simple_params=item.get("simpleParams") or "",
        grant=item.get("grant"),
        options=options,
    )
    if reason:
        item["forbiddenReason"] = reason
    else:
        item.pop("forbiddenReason", None)
    return reason
