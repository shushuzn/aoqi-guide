#!/usr/bin/env python3
"""基于账号拥有精灵，对可获取精灵做只读收益排序（挑战 / 挑战进化 / 活动进化 / 直接领取）。

数据来源（全部本地只读）：
- 账号培养快照（默认仓库外 ../aoqi-cultivation-state.json）：已拥有精灵、战力；
- H5 图鉴字典缓存（.spirits-cache/pet-dict.json）：获得方式文字 birth 与入口按钮 send；
  按 birth 区分 `direct_challenge`（直接挑战）、`evolution_challenge`（挑战进化）、
  `event_evolution`（活动进化）、`direct_claim`（可直接领取/参与领取）四类；
- 图鉴归档 docs/data/spirits/*.json：时代 / 职业 / 属性 / 图鉴战力；
- docs/data/modeled-sids.json 与 sim/stages/*.json：本地模型和关卡建模情况。

排序口径（透明可复算，不代表官方强度结论）：
- benefitScore（收益）= 35% 时代 + 25% 图鉴战力 + 25% 职业缺口 + 15% 属性覆盖；
  - 时代：灵初 100，神运 65；默认只筛这两个时代；
  - 图鉴战力：相对账号当前最高战力归一；
  - 职业缺口：账号同职业数量越少、相对同职业最高战力越高，得分越高；
  - 属性覆盖：账号同属性越少得分越高；
- readinessScore（可执行性）= 70% 本地关卡建模 + 30% 入口识别；
- priorityScore = 75% benefitScore + 25% readinessScore。
- 职业/属性缺口默认只统计灵初/神运已拥有精灵（`--stats-scope modern`），`--stats-scope all` 改为统计全部拥有；战力基准仍取账号最高战力。

默认按 priorityScore 排序；传 `--sort benefit` 可改按 benefitScore 排序，`--challenges-only`
只看直接挑战与挑战进化。每个候选附带 nextAction / nextActionHint，结果顶层附 recommendation，
明确下一步是可本地确认、补关卡模型、补前置/核入口还是走直接领取核验。进化类候选按官方
`pet-evo-config.json` 输出 prereqKnown / prereqNames / prereqRaces / prereqMet / prereqMissing，
并用名称与 raceId 双匹配拥有清单；同时递归展开多步前置链（prereqChain / firstMissing /
chainTruncated），标记每个节点的获取状态，前置未满足时 nextAction=get_prerequisite 并降权。

注意：本脚本只做本地只读评估，不验证活动入口当前是否在线，也不发送挑战请求。
即使排第一，也只有 canLocalConfirm=true 且属于挑战类（direct_challenge / evolution_challenge）
的候选才可继续走 solve/confirm；入口是否仍开放、活动进化的具体规则与领取条件需在已登录游戏页面只读核对。
`direct_claim` 候选可用 `scripts/aoqi-claim-check.py` 调用活动只读 getInfo 协议核验真实领取状态。
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import importlib.util
import json
import os
import re
import sys
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_aoqi_challenge_candidates", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()


def _load_policy():
    path = os.path.join(HERE, "aoqi-cultivation-policy.py")
    spec = importlib.util.spec_from_file_location("aoqi_cultivation_policy_for_candidates", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


POLICY = _load_policy()
DEFAULT_STATE = os.path.join(os.path.dirname(REPO), "aoqi-cultivation-state.json")
DEFAULT_DICT = os.path.join(REPO, ".spirits-cache", "pet-dict.json")
DEFAULT_DOCS_DIR = os.path.join(REPO, "docs", "data", "spirits")
DEFAULT_MODELED = os.path.join(REPO, "docs", "data", "modeled-sids.json")
DEFAULT_EVO_CONFIG = os.path.join(REPO, "docs", "data", "pet-evo-config.json")
DEFAULT_STAGES_DIR = os.path.join(REPO, "sim", "stages")
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-challenge-candidates.json")

ERA_SCORE = {"灵初": 100.0, "神运": 65.0}
MODERN_ERAS = ("灵初", "神运")
EVOLUTION_TYPES = ("evolution_challenge", "event_evolution")
OFFLINE_MARKERS = ("已下线", "已绝版")
ERA_RE = re.compile(r"^\[([^\]]+)\]")
MAX_CHAIN_DEPTH = 16
OBTAIN_STATUS_LABELS = {
    "old_era": "旧时代",
    "offline": "已下线",
    "paid": "付费/商城",
    "unknown": "获取方式待核对",
    "missing": "图鉴未找到",
}
OBTAIN_STATUS_SUMMARY_LABELS = {"available": "已可用", **OBTAIN_STATUS_LABELS}
OBTAIN_STATUS_ORDER = ("available", "old_era", "offline", "paid", "unknown", "missing")
PREREQ_FILTER_LABELS = {
    "all": "全部前置",
    "met": "前置已满足",
    "actionable": "前置可补",
    "blocked": "前置已断",
    "check": "前置待核对",
}
PREREQ_FILTERS = tuple(PREREQ_FILTER_LABELS)
PREREQ_CATEGORIES = ("met", "actionable", "blocked", "check", "none")
ACQUISITION_TYPES = ("direct_challenge", "evolution_challenge", "event_evolution", "direct_claim")
CHALLENGE_TYPES = ("direct_challenge", "evolution_challenge")
ACQUISITION_LABELS = {
    "direct_challenge": "直接挑战",
    "evolution_challenge": "挑战进化",
    "event_evolution": "活动进化",
    "direct_claim": "直接领取/参与领取",
}
DIRECT_CLAIM_MARKERS = (
    "点亮文字", "全民", "活跃", "签到", "拼图", "领取", "赠送",
    "福利中心领取", "免费得", "全民得",
)
NON_CLAIM_MARKERS = (
    "皮肤", "VIP", "充值", "抽奖", "兑钻", "花钻", "购买", "商城",
    "通行证", "兑换商店", "特惠", "圣冕秘阁",
)


def clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


def read_json(path: str) -> Any:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_state_pets(path: str) -> list[dict[str, Any]]:
    try:
        data = read_json(path)
    except (OSError, ValueError) as exc:
        raise ValueError(f"账号状态文件读取失败：{path}：{exc}") from exc
    if isinstance(data, dict):
        pets = data.get("pets")
    elif isinstance(data, list):
        pets = data
    else:
        pets = None
    if not isinstance(pets, list):
        raise ValueError(f"账号状态文件缺少 pets 列表：{path}")
    return WRITE_UTILS.require_object_list(pets, label="账号状态文件 pets", source=path)


def load_dictionary(path: str) -> list[dict[str, Any]]:
    try:
        data = read_json(path)
    except (OSError, ValueError) as exc:
        raise ValueError(f"图鉴字典读取失败：{path}：{exc}") from exc
    if isinstance(data, dict):
        for key in ("items", "data", "pets"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
    if not isinstance(data, list):
        raise ValueError(f"图鉴字典应为数组或含 items 的 JSON：{path}")
    return WRITE_UTILS.require_object_list(data, label="图鉴字典", source=path)


def load_docs_details(docs_dir: str) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for path in sorted(glob.glob(os.path.join(docs_dir, "*.json"))):
        try:
            data = read_json(path)
        except (OSError, ValueError) as exc:
            raise ValueError(f"图鉴归档读取失败：{path}：{exc}") from exc
        items = data.get("items") if isinstance(data, dict) else data
        if not isinstance(items, list):
            raise ValueError(f"图鉴归档必须为数组或含 items 列表的 JSON：{path}")
        WRITE_UTILS.require_object_list(items, label="图鉴归档条目", source=path)
        for item in items:
            name = str(item.get("name") or "").strip()
            if name and name not in out:
                out[name] = item
    return out


def load_modeled_ids(path: str) -> set[str]:
    if not os.path.exists(path):
        return set()
    try:
        data = read_json(path)
    except (OSError, ValueError) as exc:
        raise ValueError(f"已建模清单读取失败：{path}：{exc}") from exc
    ids = data.get("ids") if isinstance(data, dict) else data
    if not isinstance(ids, list):
        raise ValueError(f"已建模清单必须为数组或含 ids 列表的 JSON：{path}")
    out: set[str] = set()
    for index, item in enumerate(ids):
        if isinstance(item, bool) or not isinstance(item, (str, int)):
            raise ValueError(f"已建模清单存在非字符串/整数条目（第 {index} 项）：{path}")
        text = str(item).strip()
        if text:
            out.add(text)
    return out


def load_stage_targets(stages_dir: str) -> dict[str, dict[str, list[str]]]:
    """扫描关卡元数据的 target_name(s) / target_sids / target_race_ids。

    若关卡声明了 target_sids 或 target_race_ids，则只按精确 sid/raceId 匹配，
    不再按同名核心名泛匹配（避免把同名不同代/不同形态的精灵误判为已建模关卡）。
    """
    out: dict[str, dict[str, list[str]]] = {"names": {}, "sids": {}, "raceIds": {}}
    for path in sorted(glob.glob(os.path.join(stages_dir, "*.json"))):
        try:
            data = read_json(path)
        except (OSError, ValueError) as exc:
            raise ValueError(f"关卡文件读取失败：{path}：{exc}") from exc
        if not isinstance(data, dict):
            raise ValueError(f"关卡文件根节点必须是对象：{path}")
        stage_id = str(data.get("id") or os.path.splitext(os.path.basename(path))[0])

        def _target_list(field: str) -> list[str]:
            raw = data.get(field)
            if raw is None:
                return []
            if not isinstance(raw, list):
                raise ValueError(f"关卡文件 {field} 必须是列表：{path}")
            values = []
            for index, item in enumerate(raw):
                if isinstance(item, bool) or not isinstance(item, (str, int)):
                    raise ValueError(f"关卡文件 {field} 存在非法条目（第 {index} 项）：{path}")
                text = str(item).strip()
                if text:
                    values.append(text)
            return values

        sids = _target_list("target_sids")
        race_ids = _target_list("target_race_ids")
        for sid in dict.fromkeys(sids):
            out["sids"].setdefault(sid, []).append(stage_id)
        for rid in dict.fromkeys(race_ids):
            out["raceIds"].setdefault(rid, []).append(stage_id)
        if sids or race_ids:
            continue
        names: list[str] = []
        single = data.get("target_name")
        if single is not None and not isinstance(single, str):
            raise ValueError(f"关卡文件 target_name 必须是字符串：{path}")
        if isinstance(single, str) and single.strip():
            names.append(single.strip())
        names.extend(_target_list("target_names"))
        for name in dict.fromkeys(names):
            out["names"].setdefault(name, []).append(stage_id)
    for bucket in out.values():
        for ids in bucket.values():
            ids.sort()
    return out


def norm_match_name(name: str) -> str:
    """与网页 buildIndex/matchPets 一致的名字规范化。"""
    text = str(name or "").strip()
    text = re.sub(r"\s+", "", text)
    text = text.replace("（", "(").replace("）", ")")
    text = re.sub(r"[•・．‧]", "·", text)
    return text


def strip_era_prefix(name: str) -> str:
    return re.sub(r"^\[[^\]]*\]", "", str(name or ""))


def levenshtein(a: str, b: str) -> int:
    m, n = len(a), len(b)
    if not m:
        return n
    if not n:
        return m
    prev = list(range(n + 1))
    for i in range(1, m + 1):
        cur = [i] + [0] * n
        for j in range(1, n + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
        prev = cur
    return prev[n]


def load_spirits_index(path: str) -> list[dict[str, Any]] | None:
    """读取公开图鉴索引（与网页 matchPets 使用同一份数据）；不存在时返回 None，损坏报错。"""
    if not path or not os.path.exists(path):
        return None
    try:
        data = read_json(path)
    except (OSError, ValueError) as exc:
        raise ValueError(f"公开图鉴索引读取失败：{path}：{exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("rows"), list):
        raise ValueError(f"公开图鉴索引必须是含 rows 列表的对象：{path}")
    out: list[dict[str, Any]] = []
    for index, r in enumerate(data["rows"]):
        if not isinstance(r, list) or len(r) < 7:
            raise ValueError(f"公开图鉴索引 rows 第 {index} 项格式非法：{path}")
        if isinstance(r[0], bool) or not isinstance(r[0], (str, int)) or not str(r[0]).strip():
            raise ValueError(f"公开图鉴索引 rows 第 {index} 项 id 非法：{path}")
        if r[1] is not None and not isinstance(r[1], str):
            raise ValueError(f"公开图鉴索引 rows 第 {index} 项 name 非法：{path}")
        try:
            power = float(r[6] or 0)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"公开图鉴索引 rows 第 {index} 项 power 非法：{path}") from exc
        aliases_raw = r[8] if len(r) > 8 and r[8] is not None else ""
        out.append({
            "id": str(r[0]),
            "name": str(r[1] or ""),
            "era": str(r[2] or ""),
            "attr": str(r[3] or ""),
            "role": str(r[5] or ""),
            "power": power,
            "aliases": [x.strip() for x in str(aliases_raw).split("|") if x.strip()],
        })
    return out


def docs_as_index_rows(docs: dict[str, dict[str, Any]] | None) -> list[dict[str, Any]]:
    """无公开索引时用图鉴目录合成同结构行，保持同一匹配与统计口径。"""
    out: list[dict[str, Any]] = []
    for doc_name, item in (docs or {}).items():
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or doc_name or "").strip()
        if not name:
            continue
        out.append({
            "id": str(item.get("id") or name),
            "name": name,
            "era": str(item.get("era") or "").strip() or parse_era(name, item),
            "attr": str(item.get("attr") or "未知").strip() or "未知",
            "role": str(item.get("role") or "未知").strip() or "未知",
            "power": float(item.get("power") or 0),
            "aliases": [],
        })
    return out


def match_owned_to_catalog(pets: list[dict[str, Any]], index_rows: list[dict[str, Any]] | None,
                           docs: dict[str, dict[str, Any]] | None) -> tuple[dict[str, dict[str, Any]], int]:
    """按网页 matchPets 的规则把账号精灵匹配到公开图鉴行，返回（去重匹配行, 未匹配记录数）。"""
    rows = index_rows if index_rows is not None else docs_as_index_rows(docs)
    by_id: dict[str, dict[str, Any]] = {}
    by_name: dict[str, list[str]] = {}
    by_alias: dict[str, list[str]] = {}
    by_suffix_base: dict[str, list[str]] = {}
    by_era: dict[str, list[dict[str, str]]] = {}

    def add_unique(mapping: dict[str, list[str]], key: str, rid: str) -> None:
        if not key:
            return
        bucket = mapping.setdefault(key, [])
        if rid not in bucket:
            bucket.append(rid)

    for row in rows:
        rid = str(row.get("id") or "")
        if not rid:
            continue
        by_id[rid] = row
        key = norm_match_name(row.get("name") or "")
        add_unique(by_name, key, rid)
        match_names = [key]
        for alias in row.get("aliases") or []:
            ak = norm_match_name(alias)
            if ak:
                add_unique(by_alias, ak, rid)
                match_names.append(ak)
        for nk in match_names:
            base = re.sub(r"\([^()]*\)$", "", nk)
            if base and base != nk:
                add_unique(by_suffix_base, base, rid)
        by_era.setdefault(str(row.get("era") or ""), []).append(
            {"id": rid, "base": strip_era_prefix(key)}
        )

    def exact(key: str) -> list[str] | None:
        if key in by_name:
            return list(by_name[key])
        if key in by_alias:
            return list(by_alias[key])
        return None

    def lookup(name: str) -> list[str] | None:
        key = norm_match_name(name)
        ids = exact(key)
        stripped = re.sub(r"\(旧\)$", "", key)
        if ids is None and stripped != key:
            ids = exact(stripped)
        if ids is None and stripped in by_suffix_base:
            ids = list(by_suffix_base[stripped])
        if ids is None:
            era_match = re.match(r"^\[([^\]]+)\]", stripped)
            era = era_match.group(1) if era_match else "历代"
            base = strip_era_prefix(stripped)
            cands = [c for c in by_era.get(era, []) if levenshtein(base, c["base"]) <= 1]
            if len(cands) == 1:
                ids = [cands[0]["id"]]
        return ids

    matched: dict[str, dict[str, Any]] = {}
    unmatched_count = 0
    for pet in pets:
        name = str(pet.get("name") or "")
        ids = lookup(name)
        if not ids:
            unmatched_count += 1
            continue
        pet_power = float(pet.get("power") or 0)
        for sid in ids:
            row = by_id.get(sid)
            if not row:
                continue
            prev = matched.get(sid)
            if prev is None:
                matched[sid] = {
                    "id": sid,
                    "name": str(row.get("name") or ""),
                    "era": str(row.get("era") or "").strip(),
                    "role": str(row.get("role") or "未知").strip() or "未知",
                    "attr": str(row.get("attr") or "未知").strip() or "未知",
                    "power": pet_power if pet_power > 0 else float(row.get("power") or 0),
                }
            elif pet_power > prev["power"]:
                prev["power"] = pet_power
    return matched, unmatched_count


def build_docs_lookup(docs: dict[str, dict[str, Any]] | None) -> dict[str, Any]:
    """建立公开图鉴名称索引，供 CLI 把字典候选解析为规范图鉴形态。"""
    by_id: dict[str, dict[str, Any]] = {}
    by_name: dict[str, list[str]] = {}
    by_suffix_base: dict[str, list[str]] = {}
    by_era: dict[str, list[dict[str, str]]] = {}

    def add_unique(mapping: dict[str, list[str]], key: str, rid: str) -> None:
        if not key:
            return
        bucket = mapping.setdefault(key, [])
        if rid not in bucket:
            bucket.append(rid)

    for doc_name, item in (docs or {}).items():
        if not isinstance(item, dict):
            continue
        rid = str(item.get("id") or "").strip()
        name = str(item.get("name") or doc_name or "").strip()
        if not rid or not name:
            continue
        key = norm_match_name(name)
        if not key:
            continue
        era = str(item.get("era") or "").strip() or parse_era(name, item)
        by_id[rid] = {"id": rid, "name": name, "era": era, "doc": item}
        add_unique(by_name, key, rid)
        base = re.sub(r"\([^()]*\)$", "", key)
        if base and base != key:
            add_unique(by_suffix_base, base, rid)
        by_era.setdefault(era, []).append({"id": rid, "base": strip_era_prefix(key)})
    return {"by_id": by_id, "by_name": by_name, "by_suffix_base": by_suffix_base, "by_era": by_era}


def resolve_docs_forms(name: str, lookup: dict[str, Any] | None) -> list[dict[str, Any]]:
    """把字典名解析为一个或多个公开图鉴形态：精确名、去（旧）后缀、去形态括号、同时代错字唯一匹配。"""
    if not lookup:
        return []
    by_id = lookup.get("by_id") or {}
    by_name = lookup.get("by_name") or {}
    by_suffix_base = lookup.get("by_suffix_base") or {}
    by_era = lookup.get("by_era") or {}
    key = norm_match_name(name)
    stripped = re.sub(r"\(旧\)$", "", key)
    ids: list[str] | None = None
    if key in by_name:
        ids = list(by_name[key])
    elif stripped != key and stripped in by_name:
        ids = list(by_name[stripped])
    if ids is None and stripped in by_suffix_base:
        ids = list(by_suffix_base[stripped])
    if ids is None:
        era_match = re.match(r"^\[([^\]]+)\]", stripped)
        era = era_match.group(1) if era_match else "历代"
        base = strip_era_prefix(stripped)
        cands = [c for c in by_era.get(era, []) if levenshtein(base, c["base"]) <= 1]
        if len(cands) == 1:
            ids = [cands[0]["id"]]
    return [by_id[rid] for rid in (ids or []) if rid in by_id]


def docs_form_available(row: dict[str, Any]) -> bool:
    """公开图鉴条目必须有可归类的公开获取方式，才与公开候选池实体一致。"""
    item = row.get("doc") or {}
    raw = item.get("obtain")
    if isinstance(raw, str):
        obtains = [raw]
    elif isinstance(raw, list):
        obtains = [str(x).strip() for x in raw if str(x).strip()]
    else:
        obtains = []
    if not obtains:
        return False
    acquisition_type, _ = classify_obtain(obtains)
    return bool(acquisition_type)


def normalize_name(name: str) -> str:
    """去掉末尾形态括号（如「(神平衡)」）后再匹配官方进化配置。"""
    return re.sub(r"[（(][^()（）]*[）)]$", "", str(name or "")).strip()


def load_evo_config(path: str) -> dict[str, dict[str, Any]]:
    """按规范化名称索引官方进化配置的前置形态名称与 raceId；文件损坏或结构非法直接报错。"""
    if not os.path.exists(path):
        raise ValueError(f"官方进化配置不存在：{path}")
    try:
        data = read_json(path)
    except (OSError, ValueError) as exc:
        raise ValueError(f"官方进化配置读取失败：{path}：{exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("entries"), dict):
        raise ValueError(f"官方进化配置必须是含 entries 对象的 JSON：{path}")
    entries = data["entries"]
    index: dict[str, dict[str, Any]] = {}
    for key, entry in entries.items():
        if not isinstance(entry, dict):
            raise ValueError(f"官方进化配置 entries[{key!r}] 必须是对象：{path}")
        raw_names = entry.get("requiredNames")
        if raw_names is None:
            raw_names = []
        if not isinstance(raw_names, list) or any(not isinstance(x, str) for x in raw_names):
            raise ValueError(f"官方进化配置 entries[{key!r}].requiredNames 必须是字符串列表：{path}")
        req_names = [x.strip() for x in raw_names if x.strip()]
        raw_races = entry.get("requiredRaces")
        if raw_races is None:
            raw_races = []
        if not isinstance(raw_races, list):
            raise ValueError(f"官方进化配置 entries[{key!r}].requiredRaces 必须是列表：{path}")
        req_races: list[int] = []
        for raw in raw_races:
            if isinstance(raw, bool):
                raise ValueError(f"官方进化配置 entries[{key!r}].requiredRaces 存在非法值：{raw!r}")
            try:
                req_races.append(int(raw))
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"官方进化配置 entries[{key!r}].requiredRaces 存在非法值：{raw!r}") from exc
        raw_name = entry.get("name")
        if raw_name is not None and not isinstance(raw_name, str):
            raise ValueError(f"官方进化配置 entries[{key!r}].name 必须是字符串：{path}")
        name = normalize_name(raw_name or "")
        if name and (req_names or req_races):
            race_raw = entry.get("raceId")
            if race_raw is not None and (isinstance(race_raw, bool) or not isinstance(race_raw, (int, str))):
                raise ValueError(f"官方进化配置 entries[{key!r}].raceId 非法：{race_raw!r}")
            try:
                race_id = int(race_raw) if race_raw is not None else None
            except (TypeError, ValueError) as exc:
                raise ValueError(f"官方进化配置 entries[{key!r}].raceId 非法：{race_raw!r}") from exc
            index[name] = {"name": str(raw_name or "").strip(),
                           "raceId": race_id,
                           "requiredNames": req_names, "requiredRaces": req_races}
    return index


def evaluate_prereq(name: str, evo_index: dict[str, dict[str, Any]],
                    owned_names_norm: set[str], owned_race_ids: set[str]) -> dict[str, Any]:
    """按名称 + raceId 双匹配判断进化前置是否已拥有。"""
    entry = evo_index.get(normalize_name(name)) if evo_index else None
    names = list((entry or {}).get("requiredNames") or [])
    races = list((entry or {}).get("requiredRaces") or [])
    if not (names or races):
        return {"prereqKnown": False, "prereqNames": [], "prereqRaces": [],
                "prereqMet": None, "prereqMissing": []}
    missing: list[str] = []
    for i in range(max(len(names), len(races))):
        req_name = names[i] if i < len(names) else ""
        req_race = races[i] if i < len(races) else None
        met = bool((req_name and normalize_name(req_name) in owned_names_norm)
                   or (req_race is not None and str(req_race) in owned_race_ids))
        if not met:
            missing.append(req_name or f"raceId {req_race}")
    return {"prereqKnown": True, "prereqNames": names, "prereqRaces": races,
            "prereqMet": not missing, "prereqMissing": missing}


def build_prereq_chain(target_name: str, evo_prereqs: dict[str, dict[str, Any]],
                       catalog_by_norm: dict[str, dict[str, Any]]) -> tuple[list[dict[str, Any]], bool]:
    """按官方进化配置递归展开多步前置链，返回（最早形态→直接前置, 是否因深度上限截断）。"""
    chain: list[dict[str, Any]] = []
    seen = {normalize_name(target_name)}
    cur = evo_prereqs.get(normalize_name(target_name)) if evo_prereqs else None
    depth = 0
    truncated = False
    while cur and depth < MAX_CHAIN_DEPTH:
        names = list(cur.get("requiredNames") or [])
        races = list(cur.get("requiredRaces") or [])
        count = max(len(names), len(races))
        if not count:
            break
        next_entry = None
        next_norm = ""
        for i in range(count):
            req_name = names[i] if i < len(names) else ""
            req_race = races[i] if i < len(races) else None
            norm_req = normalize_name(req_name)
            doc = catalog_by_norm.get(norm_req) if norm_req else None
            display_name = (doc or {}).get("name") or req_name or (f"raceId {req_race}" if req_race is not None else "")
            node: dict[str, Any] = {"name": display_name}
            if req_race is not None:
                node["raceId"] = req_race
            if doc:
                doc_id = doc.get("id")
                if doc_id not in (None, ""):
                    node["id"] = str(doc_id)
                obtains = [str(x).strip() for x in (doc.get("obtain") or []) if str(x).strip()]
                acq, _ = classify_obtain(obtains)
                if acq:
                    node["acquisitionType"] = acq
                era = str(doc.get("era") or "").strip() or parse_era(display_name, doc)
                status = chain_node_status(obtains, acq, era)
            else:
                status = "missing"
            if status != "available":
                node["obtainStatus"] = status
            chain.append(node)
            if norm_req and norm_req not in seen and evo_prereqs.get(norm_req):
                next_norm = norm_req
                next_entry = evo_prereqs.get(norm_req)
        depth += 1
        if not next_entry or not next_norm:
            break
        if depth >= MAX_CHAIN_DEPTH:
            truncated = True
            break
        seen.add(next_norm)
        cur = next_entry
    chain.reverse()
    return chain, truncated


def parse_era(name: str, details: dict[str, Any] | None = None) -> str:
    m = ERA_RE.match(str(name or ""))
    if m:
        return m.group(1)
    if details and details.get("era"):
        return str(details["era"])
    return "未知"


def classify_acquisition(birth: str) -> str:
    """按图鉴 birth 文字分类获取方式；无法归入四类的返回 other（不进入候选）。"""
    text = str(birth or "").strip()
    has_challenge = "挑战" in text
    if "进化" in text:
        return "evolution_challenge" if has_challenge else "event_evolution"
    if has_challenge:
        return "direct_challenge"
    if any(marker in text for marker in NON_CLAIM_MARKERS):
        return "other"
    if any(marker in text for marker in DIRECT_CLAIM_MARKERS):
        return "direct_claim"
    return "other"


def classify_obtain(obtains: list[str]) -> tuple[str | None, str]:
    """返回 (获取方式, 主获取文字)；优先取未标注下线的条目。"""
    for raw in obtains or []:
        text = str(raw or "").strip()
        if not text or any(marker in text for marker in OFFLINE_MARKERS):
            continue
        acquisition_type = classify_acquisition(text)
        if acquisition_type in ACQUISITION_TYPES:
            return acquisition_type, text
    return None, ""


def chain_node_status(obtains: list[str], acquisition_type: str | None, era: str) -> str:
    """链节点获取状态：available（已归类可获取）/ old_era / offline / paid / unknown。"""
    if acquisition_type:
        if era and era not in MODERN_ERAS:
            return "old_era"
        return "available"
    joined = " ".join(str(x) for x in (obtains or []))
    if any(marker in joined for marker in OFFLINE_MARKERS):
        return "offline"
    if any(marker in joined for marker in NON_CLAIM_MARKERS):
        return "paid"
    if era and era not in MODERN_ERAS:
        return "old_era"
    return "unknown"


def chain_step_label(step: dict[str, Any] | None) -> str:
    """把链节点获取方式与状态拼成中文标签（如「旧时代·挑战进化」）。"""
    if not isinstance(step, dict):
        return ""
    parts: list[str] = []
    status = str(step.get("obtainStatus") or "")
    if status in OBTAIN_STATUS_LABELS:
        parts.append(OBTAIN_STATUS_LABELS[status])
    acq = str(step.get("acquisitionType") or "")
    if acq in ACQUISITION_LABELS:
        parts.append(ACQUISITION_LABELS[acq])
    return "·".join(parts)


def chain_node_status_key(node: dict[str, Any] | None) -> str:
    """把节点归入汇总状态键：available/old_era/offline/paid/unknown/missing。"""
    if not isinstance(node, dict):
        return "unknown"
    status = str(node.get("obtainStatus") or "")
    if status in OBTAIN_STATUS_SUMMARY_LABELS:
        return status
    if str(node.get("acquisitionType") or "") in ACQUISITION_TYPES:
        return "available"
    return "unknown"


def prereq_category(candidate: dict[str, Any] | None) -> str:
    if not isinstance(candidate, dict):
        return "none"
    if candidate.get("acquisitionType") not in EVOLUTION_TYPES:
        return "none"
    if not candidate.get("prereqKnown"):
        return "check"
    if candidate.get("prereqMet"):
        return "met"
    status = chain_node_status_key(candidate.get("firstMissing"))
    if status == "available":
        return "actionable"
    if status in ("old_era", "offline", "missing"):
        return "blocked"
    return "check"


def summarize_prereq(candidates: list[dict[str, Any]]) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "known": 0,
        "met": 0,
        "missing": 0,
        "unknown": 0,
        "chainTruncated": 0,
        "missingByStatus": {key: 0 for key in OBTAIN_STATUS_ORDER},
        "categories": {key: 0 for key in PREREQ_CATEGORIES},
    }
    for c in candidates or []:
        summary["categories"][prereq_category(c)] += 1
        if c.get("chainTruncated"):
            summary["chainTruncated"] += 1
        if c.get("acquisitionType") not in EVOLUTION_TYPES:
            continue
        if not c.get("prereqKnown"):
            summary["unknown"] += 1
            continue
        summary["known"] += 1
        if c.get("prereqMet"):
            summary["met"] += 1
            continue
        summary["missing"] += 1
        status = chain_node_status_key(c.get("firstMissing"))
        summary["missingByStatus"][status] += 1
    return summary


def core_name(name: str) -> str:
    text = ERA_RE.sub("", str(name or "").strip(), count=1).strip()
    if "·" in text:
        text = text.rsplit("·", 1)[-1]
    return text.strip()


def parse_entry(send: str) -> dict[str, Any]:
    """从图鉴 sendPlace 拆出入口类型与活动名。"""
    raw = str(send or "").strip()
    if raw.startswith("btnNewAct_"):
        parts = raw.split("_")
        return {
            "entryType": "activity",
            "entryActivity": parts[1] if len(parts) > 1 else "",
            "entryAction": "_".join(parts[2:]) if len(parts) > 2 else "",
            "send": raw,
        }
    if raw.startswith("arrow_"):
        parts = raw.split("_")
        return {
            "entryType": "arrow",
            "entryActivity": parts[1] if len(parts) > 1 else "",
            "entryAction": "",
            "send": raw,
        }
    if raw.startswith("btnService_"):
        parts = raw.split("_")
        return {
            "entryType": "service",
            "entryActivity": parts[1] if len(parts) > 1 else "",
            "entryAction": "_".join(parts[2:]) if len(parts) > 2 else "",
            "send": raw,
        }
    return {"entryType": "other" if raw else "none", "entryActivity": "", "entryAction": "", "send": raw}


def score_candidate(candidate: dict[str, Any], owned_stats: dict[str, Any]) -> dict[str, Any]:
    era = candidate["era"]
    power = float(candidate.get("power") or 0)
    role = candidate["role"]
    attr = candidate["attr"]

    era_score = ERA_SCORE.get(era, 25.0)
    max_owned_power = float(owned_stats["maxPower"] or 0)
    power_score = clamp(100.0 * power / max(max_owned_power, 1.0)) if power > 0 else 0.0

    role_count = int(owned_stats["roleCounts"].get(role, 0))
    role_best = float(owned_stats["roleBestPower"].get(role, 0.0))
    if role == "未知":
        role_score = 30.0
    elif role_count == 0:
        role_score = 100.0
    else:
        scarcity = max(0.0, 100.0 - 25.0 * role_count)
        upgrade = clamp(100.0 * (power - role_best) / max(power, 1.0)) if power > 0 else 0.0
        role_score = 0.6 * scarcity + 0.4 * upgrade

    attr_count = int(owned_stats["attrCounts"].get(attr, 0))
    if attr == "未知":
        attr_score = 30.0
    elif attr_count == 0:
        attr_score = 100.0
    elif attr_count == 1:
        attr_score = 60.0
    elif attr_count == 2:
        attr_score = 35.0
    else:
        attr_score = 15.0

    benefit = (0.35 * era_score + 0.25 * power_score
               + 0.25 * role_score + 0.15 * attr_score)
    stage_count = len(candidate.get("stages") or [])
    if stage_count > 0:
        stage_score = 100.0
    elif candidate.get("modeled"):
        stage_score = 60.0
    else:
        stage_score = 15.0
    entry_score = 100.0 if candidate.get("entryType") in ("activity", "arrow") else (50.0 if candidate.get("send") else 0.0)
    readiness = 0.7 * stage_score + 0.3 * entry_score
    priority = 0.75 * benefit + 0.25 * readiness

    reasons = [f"时代 {era}"]
    if role == "未知":
        reasons.append("图鉴未收录职业")
    elif role_count == 0:
        reasons.append(f"补缺职业 {role}")
    else:
        reasons.append(f"职业 {role}（已有 {role_count} 只）")
    if attr == "未知":
        reasons.append("图鉴未收录属性")
    else:
        reasons.append(f"属性 {attr}（已有 {attr_count} 只）")
    if power > 0:
        reasons.append(f"图鉴战力 {int(power)}")
    else:
        reasons.append("图鉴未收录战力")
    reasons.extend([
        (f"本地关卡已建模：{','.join(candidate.get('stages') or [])}" if stage_count
         else ("仅有技能模型，尚未建关卡" if candidate.get("modeled") else "尚无本地模型/关卡")),
        f"获得方式：{candidate.get('birth') or '未知'}",
    ])
    return {
        "benefitScore": round(benefit, 2),
        "readinessScore": round(readiness, 2),
        "priorityScore": round(priority, 2),
        "scores": {
            "era": round(era_score, 2),
            "power": round(power_score, 2),
            "roleGap": round(role_score, 2),
            "attrGap": round(attr_score, 2),
            "stageModel": round(stage_score, 2),
            "entry": round(entry_score, 2),
        },
        "reasons": reasons,
    }


def load_bridge_index(path: str | None) -> dict[str, dict[str, Any]]:
    """读取一个或多个 aoqi-challenge-bridge/1 结果，按 stageId 建索引。"""
    if not path:
        return {}
    try:
        data = read_json(path)
    except (OSError, ValueError) as exc:
        raise ValueError(f"桥接文件读取失败：{path}：{exc}") from exc
    entries: list[dict[str, Any]] = []
    expected_schema = "aoqi-challenge-bridge/1"
    if isinstance(data, dict) and data.get("schema") == expected_schema:
        entries = [data]
    elif isinstance(data, list):
        entries = [x for x in data if isinstance(x, dict)]
        if len(entries) != len(data):
            raise ValueError(f"桥接文件列表存在非对象条目：{path}")
    elif isinstance(data, dict):
        if "schema" in data:
            raise ValueError(f"不支持的桥接文件 schema：{data.get('schema')!r}")
        container_keys = ("bridges", "results", "plans", "byStage")
        present = [key for key in container_keys if key in data]
        if not present:
            raise ValueError(f"无法识别的桥接文件容器结构（缺少 bridges/results/plans/byStage）：{path}")
        if len(present) != 1:
            raise ValueError(f"桥接文件容器键必须恰好一个，实际：{', '.join(present)}：{path}")
        key = present[0]
        if key == "byStage":
            stage_entries = data["byStage"]
            if not isinstance(stage_entries, dict):
                raise ValueError(f"桥接文件 byStage 必须是对象：{path}")
            for stage_id, item in stage_entries.items():
                if not isinstance(item, dict):
                    raise ValueError(f"桥接文件 byStage[{stage_id!r}] 存在非对象条目：{path}")
                entries.append({**item, "stageId": item.get("stageId") or stage_id})
        else:
            raw_entries = data[key]
            if not isinstance(raw_entries, list):
                raise ValueError(f"桥接文件 {key} 必须是列表：{path}")
            if any(not isinstance(x, dict) for x in raw_entries):
                raise ValueError(f"桥接文件 {key} 列表存在非对象条目：{path}")
            entries.extend(raw_entries)
    else:
        raise ValueError(f"桥接文件根节点必须是对象或列表：{path}")
    for entry in entries:
        if entry.get("schema") != expected_schema:
            raise ValueError(f"桥接条目 schema 不符合 {expected_schema}：{entry.get('schema')!r}")
    index: dict[str, dict[str, Any]] = {}
    for entry in entries:
        target = entry.get("target")
        if target is not None and not isinstance(target, dict):
            raise ValueError(f"桥接条目 target 必须是对象：{path}")
        stage = entry.get("stage")
        if stage is not None and not isinstance(stage, dict):
            raise ValueError(f"桥接条目 stage 必须是对象：{path}")
        target = target or {}
        stage = stage or {}
        stage_id = str(entry.get("stageId") or target.get("stageId") or stage.get("id") or "").strip()
        if not stage_id:
            raise ValueError(f"桥接条目缺少 stageId：{path}")
        if stage_id in index:
            raise ValueError(f"桥接文件 stageId 重复：{stage_id}：{path}")
        raw_actions = entry.get("recommendedActions")
        if raw_actions is None:
            actions: list[dict[str, Any]] = []
        elif not isinstance(raw_actions, list):
            raise ValueError(f"桥接条目 {stage_id} 的 recommendedActions 必须是列表：{path}")
        else:
            actions = WRITE_UTILS.require_object_list(
                raw_actions, label=f"桥接条目 {stage_id} recommendedActions", source=path)
        top = actions[0] if actions else None
        if top is not None:
            try:
                POLICY.validate_action(top)
            except ValueError as exc:
                raise ValueError(f"桥接文件 {stage_id} 的 recommendedActions[0] 不符合培养策略：{exc}") from exc
        raw_bottlenecks = entry.get("bottlenecks")
        if raw_bottlenecks is None:
            bottlenecks: list[dict[str, Any]] = []
        elif not isinstance(raw_bottlenecks, list):
            raise ValueError(f"桥接条目 {stage_id} 的 bottlenecks 必须是列表：{path}")
        else:
            bottlenecks = WRITE_UTILS.require_object_list(
                raw_bottlenecks, label=f"桥接条目 {stage_id} bottlenecks", source=path)
        raw_lineup = entry.get("lineupPets")
        if raw_lineup is None:
            lineup_pets: list[dict[str, Any]] = []
        elif not isinstance(raw_lineup, list):
            raise ValueError(f"桥接条目 {stage_id} 的 lineupPets 必须是列表：{path}")
        else:
            lineup_pets = WRITE_UTILS.require_object_list(
                raw_lineup, label=f"桥接条目 {stage_id} lineupPets", source=path)
        next_command = entry.get("nextCommand")
        if next_command is None:
            next_command = {}
        elif not isinstance(next_command, dict):
            raise ValueError(f"桥接条目 {stage_id} 的 nextCommand 必须是对象：{path}")
        index[stage_id] = {
            "stageId": stage_id,
            "confirmStatus": entry.get("confirmStatus"),
            "solveVerdict": entry.get("solveVerdict"),
            "lineupPetCount": len(lineup_pets),
            "bottleneckPets": [
                {"petId": b.get("petId"), "name": b.get("name"), "severity": b.get("severity")}
                for b in bottlenecks[:5]
            ],
            "recommendedActionCount": len(actions),
            "topAction": ({
                "petId": top.get("petId"), "name": top.get("name"), "op": top.get("op"),
                "command": top.get("command"), "priorityScore": top.get("priorityScore"),
                "resourceWeight": top.get("resourceWeight"),
                "expectedPowerGain": top.get("expectedPowerGain"),
            } if top else None),
            "nextCommand": next_command,
            "stateStale": bool(entry.get("stateStale")),
            "battleReportApplied": bool(entry.get("battleReportApplied")),
            "readOnly": entry.get("readOnly", True),
        }
    return index


def next_action(candidate: dict[str, Any]) -> tuple[str, str]:
    """按候选状态给出下一步只读动作代码与中文提示。"""
    acq = candidate.get("acquisitionType")
    prereq_met = candidate.get("prereqMet")
    if acq in EVOLUTION_TYPES and candidate.get("prereqKnown") and prereq_met is False:
        first = candidate.get("firstMissing") or {}
        missing = str(first.get("name") or "") or " / ".join(candidate.get("prereqMissing") or candidate.get("prereqNames") or [])
        label = chain_step_label(first)
        how = f"（{label}）" if label else ""
        return "get_prerequisite", f"先获取前置形态：{missing}{how}；之后再回来核对进化入口与条件。"
    prefix = ""
    if acq in EVOLUTION_TYPES:
        prefix = "前置形态已拥有；" if prereq_met is True else "前置形态待核对；"
    if acq == "direct_claim":
        return "claim_check", "用 scripts/aoqi-claim-check.py 只读核验活动当前是否可领取；离线图鉴记录不等于现在能领。"
    bridge = candidate.get("cultivationBridge") if isinstance(candidate.get("cultivationBridge"), dict) else None
    if bridge:
        status = str(bridge.get("confirmStatus") or "")
        if status == "confirmed":
            return "ready_to_challenge", (
                f"{prefix}本地确认已通过（{bridge.get('stageId')}）；仍需用户明确授权并从指定入口进入挑战。")
        if status in ("no_solution_found", "failed", "provisional", "unmodeled_rule",
                      "missing_panel", "missing_model", "needs_refresh", "needs_confirm", "stale_state"):
            top = bridge.get("topAction") if isinstance(bridge.get("topAction"), dict) else {}
            cmd = str(top.get("command") or "").strip()
            if cmd:
                return "cultivate_for_stage", (
                    f"{prefix}本地确认未通过（{status}）；先按桥接计划培养目标精灵：{cmd}"
                    "（只读预览命令，写操作需用户单独明确授权），完成后重跑本地求解/确认。")
            hint = (bridge.get("nextCommand") or {}).get("hint") if isinstance(bridge.get("nextCommand"), dict) else ""
            if status in ("no_solution_found", "failed", "provisional"):
                return "cultivate_for_stage", (
                    f"{prefix}本地确认未通过（{status}）；{hint or '先补齐瓶颈精灵培养或刷新状态/面板后重跑确认。'}")
            if status == "unmodeled_rule":
                return "add_stage_model", f"{prefix}关卡规则模型不完整；先补齐官方规则建模再做本地确认。"
            if status in ("missing_panel", "needs_refresh", "stale_state"):
                return "refresh_state", f"{prefix}{hint or '先刷新账号状态或面板画像。'}"
    if candidate.get("canLocalConfirm"):
        return "solve_confirm", f"{prefix}本地已有该关卡模型，可先做本地求解/确认预览，再决定是否进游戏挑战。"
    if candidate.get("modeled"):
        return "add_stage_model", f"{prefix}已有技能模型但缺关卡模型；先补关卡建模，或在游戏内核对入口与规则。"
    if acq in EVOLUTION_TYPES:
        return "live_check_evolution", f"{prefix}先核对活动/入口是否开放，再补技能与关卡模型。"
    return "live_check", "先在游戏内核对挑战入口是否仍开放，再补技能与关卡模型。"


def sort_candidates(candidates: list[dict[str, Any]], sort_by: str = "priority") -> list[dict[str, Any]]:
    """前置未满足的候选降权，其余按 priority（综合分）或 benefit（收益分）降序排序。"""
    def needs_prereq(c: dict[str, Any]) -> int:
        return 1 if c.get("prereqKnown") and c.get("prereqMet") is False else 0

    if sort_by == "benefit":
        candidates.sort(key=lambda c: (needs_prereq(c), -c["benefitScore"], -c["priorityScore"],
                                       -int(c["power"]), c["name"]))
    else:
        candidates.sort(key=lambda c: (needs_prereq(c), -c["priorityScore"], -c["benefitScore"],
                                       -int(c["power"]), c["name"]))
    return candidates


def build_candidates(state: dict[str, Any] | list[Any], dictionary: list[dict[str, Any]],
                     docs: dict[str, dict[str, Any]], modeled_ids: set[str],
                     stage_targets: dict[str, dict[str, list[str]]], eras: tuple[str, ...] | None = None,
                     acquisition_types: tuple[str, ...] | None = None,
                     sort_by: str = "priority",
                     evo_index: dict[str, dict[str, Any]] | None = None,
                     stats_scope: str = "modern",
                     index_rows: list[dict[str, Any]] | None = None,
                     prereq_filter: str = "all",
                     bridge_index: dict[str, dict[str, Any]] | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if prereq_filter not in PREREQ_FILTERS:
        raise ValueError(f"未知前置筛选：{prereq_filter}（可选 {', '.join(PREREQ_FILTERS)}）")
    pets = state.get("pets") if isinstance(state, dict) else state
    if pets is None:
        pets = []
    pets = WRITE_UTILS.require_object_list(pets, label="账号状态 pets")

    owned_names: set[str] = set()
    owned_names_norm: set[str] = set()
    owned_race_ids: set[str] = set()
    for pet in pets:
        name = str(pet.get("name") or "").strip()
        if name:
            owned_names.add(name)
            owned_names_norm.add(normalize_name(name))
        race_id = str(pet.get("raceId") or "").strip()
        if race_id:
            owned_race_ids.add(race_id)

    owned_role_counts: dict[str, int] = {}
    owned_role_best: dict[str, float] = {}
    owned_attr_counts: dict[str, int] = {}
    scoped_count = 0
    scope_mode = "all" if stats_scope == "all" else "modern"
    evo_index = evo_index or {}
    catalog_by_norm: dict[str, dict[str, Any]] = {}
    for doc_name, item in (docs or {}).items():
        if not isinstance(item, dict):
            continue
        item_name = str(item.get("name") or doc_name or "").strip()
        norm = normalize_name(item_name)
        if norm and norm not in catalog_by_norm:
            catalog_by_norm[norm] = {**item, "name": item_name}

    # 已拥有统计：职业/属性只统计匹配公开图鉴的去重精灵，未匹配记录单独计数，不制造“未知”职业/属性。
    # 匹配规则与网页 matchPets 一致（含别名、末尾形态括号、同时代编辑距离容错）。
    matched_rows, unmatched_count = match_owned_to_catalog(pets, index_rows, docs)
    max_power = max(
        [float(p.get("power") or 0) for p in pets]
        + [float(r.get("power") or 0) for r in matched_rows.values()]
        + [0.0]
    )
    for row in matched_rows.values():
        pet_era = row["era"]
        if scope_mode == "modern" and pet_era not in ("", "未知") and pet_era not in MODERN_ERAS:
            continue
        scoped_count += 1
        role = row["role"]
        attr = row["attr"]
        power = row["power"]
        owned_role_counts[role] = owned_role_counts.get(role, 0) + 1
        owned_role_best[role] = max(owned_role_best.get(role, 0.0), power)
        owned_attr_counts[attr] = owned_attr_counts.get(attr, 0) + 1

    owned_stats = {
        "ownedCount": len(pets),
        "matchedCount": len(matched_rows),
        "unmatchedCount": unmatched_count,
        "scopedCount": scoped_count,
        "statsScope": scope_mode,
        "maxPower": max_power,
        "roleCounts": owned_role_counts,
        "roleBestPower": owned_role_best,
        "attrCounts": owned_attr_counts,
    }

    candidates: list[dict[str, Any]] = []
    excluded: dict[str, int] = {
        "notObtainable": 0,
        "typeFiltered": 0,
        "offline": 0,
        "noEntry": 0,
        "oldEra": 0,
        "alreadyOwned": 0,
        "duplicate": 0,
        "notInPublicCatalog": 0,
        "publicCatalogUnavailable": 0,
    }
    allowed_types = set(acquisition_types) if acquisition_types is not None else set(ACQUISITION_TYPES)
    seen_raw_names: set[str] = set()
    seen_candidate_keys: set[str] = set()
    docs_lookup = build_docs_lookup(docs)
    for row in dictionary:
        raw_name = str(row.get("name") or "").strip()
        if not raw_name:
            continue
        birth = str(row.get("birth") or "").strip()
        send = str(row.get("send") or "").strip()
        race_raw = row.get("raceId")
        race_id = str(race_raw) if race_raw is not None else ""
        acquisition_type = classify_acquisition(birth)

        if acquisition_type == "other":
            excluded["notObtainable"] += 1
            continue
        if acquisition_type not in allowed_types:
            excluded["typeFiltered"] += 1
            continue
        if any(marker in birth for marker in OFFLINE_MARKERS):
            excluded["offline"] += 1
            continue
        if not send:
            excluded["noEntry"] += 1
            continue
        raw_details = docs.get(raw_name) or {}
        raw_era = parse_era(raw_name, raw_details)
        if eras is not None and raw_era not in eras:
            excluded["oldEra"] += 1
            continue
        if raw_name in owned_names or (race_id and race_id in owned_race_ids):
            excluded["alreadyOwned"] += 1
            continue
        if raw_name in seen_raw_names:
            excluded["duplicate"] += 1
            continue
        seen_raw_names.add(raw_name)

        forms = resolve_docs_forms(raw_name, docs_lookup)
        if not forms:
            excluded["notInPublicCatalog"] += 1
            continue
        available_forms = [form for form in forms if docs_form_available(form)]
        if not available_forms:
            excluded["publicCatalogUnavailable"] += 1
            continue
        kept_forms: list[dict[str, Any]] = []
        for form in available_forms:
            sid = str(form.get("id") or "")
            if sid in matched_rows:
                excluded["alreadyOwned"] += 1
                continue
            if sid in seen_candidate_keys:
                excluded["duplicate"] += 1
                continue
            seen_candidate_keys.add(sid)
            kept_forms.append(form)
        if not kept_forms:
            continue

        entry = parse_entry(send)
        for form in kept_forms:
            canonical_name = str(form.get("name") or raw_name)
            details = form.get("doc") or {}
            model_sid = str(form.get("id") or "").strip() or None
            era = str(form.get("era") or "").strip() or raw_era
            target = core_name(canonical_name)
            raw_target = core_name(raw_name)
            stages: list[str] = []
            names_map = stage_targets.get("names") or {}
            for key in dict.fromkeys([target, raw_target]):
                if key:
                    stages.extend(names_map.get(key) or [])
            for key in dict.fromkeys([canonical_name, raw_name]):
                if key:
                    stages.extend(names_map.get(key) or [])
            if model_sid:
                stages.extend((stage_targets.get("sids") or {}).get(model_sid) or [])
            if race_id:
                stages.extend((stage_targets.get("raceIds") or {}).get(race_id) or [])
            stages = sorted(dict.fromkeys(stages))
            role = str(details.get("role") or "").strip() or "未知"
            attr = str(details.get("attr") or "").strip() or "未知"
            power = int(details.get("power") or 0)
            candidate: dict[str, Any] = {
                "id": model_sid or "",
                "name": canonical_name,
                "coreName": target,
                "dictRaceId": race_raw,
                "modelSid": model_sid,
                "era": era,
                "role": role,
                "attr": attr,
                "power": power,
                "birth": birth,
                "send": send,
                "acquisitionType": acquisition_type,
                "acquisitionLabel": ACQUISITION_LABELS[acquisition_type],
                "isChallenge": acquisition_type in ("direct_challenge", "evolution_challenge"),
                "isDirectClaim": acquisition_type == "direct_claim",
                "needsEvolution": acquisition_type in ("evolution_challenge", "event_evolution"),
                **entry,
                "modeled": bool(model_sid and model_sid in modeled_ids),
                "stages": stages,
                "canLocalConfirm": bool(stages),
                "requiresLiveCheck": True,
            }
            if canonical_name != raw_name:
                candidate["dictName"] = raw_name
            thumb = str(details.get("thumb") or "").strip()
            if thumb:
                candidate["thumb"] = thumb
            if bridge_index:
                for stage_id in stages:
                    if stage_id in bridge_index:
                        candidate["cultivationBridge"] = bridge_index[stage_id]
                        break
            candidate.update(score_candidate(candidate, owned_stats))
            if acquisition_type in EVOLUTION_TYPES:
                prereq = evaluate_prereq(canonical_name, evo_index, owned_names_norm, owned_race_ids)
                chain, chain_truncated = build_prereq_chain(canonical_name, evo_index, catalog_by_norm)
                for node in chain:
                    node_name = str(node.get("name") or "")
                    node_race = node.get("raceId")
                    node["owned"] = bool(
                        (node_name and normalize_name(node_name) in owned_names_norm)
                        or (node_race is not None and str(node_race) in owned_race_ids)
                    )
                candidate.update(prereq)
                first_missing = None
                if prereq["prereqKnown"] and prereq["prereqMet"] is False:
                    first_missing = next((n for n in chain if not n["owned"]), None)
                    if first_missing is None:
                        missing_name = (prereq["prereqMissing"] or [""])[0]
                        first_missing = {"name": missing_name, "owned": False}
                candidate["prereqChain"] = chain
                candidate["firstMissing"] = first_missing
                candidate["chainTruncated"] = bool(chain_truncated)
            else:
                prereq = {"prereqKnown": False, "prereqNames": [], "prereqRaces": [],
                          "prereqMet": None, "prereqMissing": []}
                candidate.update(prereq)
                candidate["prereqChain"] = []
                candidate["firstMissing"] = None
                candidate["chainTruncated"] = False
            if acquisition_type in EVOLUTION_TYPES:
                if not prereq["prereqKnown"]:
                    candidate["reasons"].append("前置形态待核对（官方进化配置未匹配）")
                elif prereq["prereqMet"]:
                    req_text = " / ".join(prereq["prereqNames"]) or " / ".join(str(x) for x in prereq["prereqRaces"])
                    candidate["reasons"].append(f"前置形态已拥有：{req_text}")
                else:
                    candidate["reasons"].append(f"前置形态未拥有：{' / '.join(prereq['prereqMissing'])}")
                    if candidate.get("firstMissing"):
                        fm = candidate["firstMissing"]
                        label = chain_step_label(fm)
                        how = f"（{label}）" if label else ""
                        candidate["reasons"].append(f"最早缺失形态：{fm['name']}{how}")
            action, hint = next_action(candidate)
            candidate["nextAction"] = action
            candidate["nextActionHint"] = hint
            candidates.append(candidate)

    if prereq_filter != "all":
        candidates = [c for c in candidates if prereq_category(c) == prereq_filter]
    acquisition_summary = {key: 0 for key in ACQUISITION_TYPES}
    for c in candidates:
        acquisition_summary[c["acquisitionType"]] += 1
    sort_candidates(candidates, sort_by)
    prereq_summary = summarize_prereq(candidates)
    summary = {
        "ownedSummary": owned_stats,
        "dictionaryCount": len(dictionary),
        "excluded": excluded,
        "acquisitionSummary": acquisition_summary,
        "prereqSummary": prereq_summary,
        "prereqFilter": prereq_filter,
        "candidateCount": len(candidates),
        "bridgeAppliedCount": sum(1 for c in candidates if c.get("cultivationBridge")),
    }
    return candidates, summary

def assert_outside_repo(path: str) -> str:
    try:
        return WRITE_UTILS.assert_outside_repo(path, label="输出文件", repo_root=REPO)
    except ValueError as exc:
        raise ValueError(f"输出文件必须写到仓库外：{path}") from exc


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="基于账号拥有精灵，对挑战获得的可获取精灵做只读收益排序")
    ap.add_argument("--state", default=DEFAULT_STATE, help=f"账号培养/拥有快照 JSON（默认 {DEFAULT_STATE}）")
    ap.add_argument("--dict-file", default=DEFAULT_DICT,
                    help=f"图鉴字典 JSON（含 birth/send；默认 {DEFAULT_DICT}）")
    ap.add_argument("--docs-dir", default=DEFAULT_DOCS_DIR, help="图鉴归档目录（docs/data/spirits）")
    ap.add_argument("--modeled-file", default=DEFAULT_MODELED, help="已建模 sid 列表 JSON")
    ap.add_argument("--evo-config-file", default=DEFAULT_EVO_CONFIG,
                    help=f"官方进化配置（默认 {DEFAULT_EVO_CONFIG}）")
    ap.add_argument("--stages-dir", default=DEFAULT_STAGES_DIR, help="关卡目录（sim/stages）")
    ap.add_argument("--eras", default="灵初,神运",
                    help="纳入候选的时代，逗号分隔；传 all 表示不过滤时代（默认 灵初,神运）")
    ap.add_argument("--acquisition-types", default="",
                    help="只筛指定获取方式，逗号分隔：direct_challenge,evolution_challenge,event_evolution,direct_claim；默认四类全含")
    ap.add_argument("--challenges-only", action="store_true", help="只看直接挑战与挑战进化类（direct_challenge,evolution_challenge）")
    ap.add_argument("--evolutions-only", action="store_true", help="只看进化类（evolution_challenge,event_evolution）")
    ap.add_argument("--claims-only", action="store_true", help="只看直接领取/参与领取类（direct_claim）")
    ap.add_argument("--sort", choices=("priority", "benefit"), default="priority",
                    help="排序方式：priority 综合分（默认）或 benefit 收益分")
    ap.add_argument("--stats-scope", choices=("modern", "all"), default="modern",
                    help="职业/属性缺口统计口径：modern 仅灵初/神运（默认）或 all 全部拥有")
    ap.add_argument("--prereq-filter", choices=PREREQ_FILTERS, default="all",
                    help="前置筛选：all 全部（默认）/ met 前置已满足 / actionable 前置可补 / blocked 前置已断 / check 前置待核对")
    ap.add_argument("--top", type=int, default=10, help="控制台显示前 N 名（默认 10）")
    ap.add_argument("--bridge-file", default=None,
                    help="aoqi-challenge-bridge.py 输出 JSON；按 stageId 合并 cultivationBridge 并细化 nextAction")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"结构化结果输出（仓库外，默认 {DEFAULT_OUT}）")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        out_path = assert_outside_repo(args.out)
        state = load_state_pets(args.state)
        dictionary = load_dictionary(args.dict_file)
        docs = load_docs_details(args.docs_dir)
        modeled = load_modeled_ids(args.modeled_file)
        evo_index = load_evo_config(args.evo_config_file)
        stage_targets = load_stage_targets(args.stages_dir)
        bridge_index = load_bridge_index(args.bridge_file)
        index_path = os.path.join(os.path.dirname(os.path.abspath(args.docs_dir)), "spirits-index.json")
        index_rows = load_spirits_index(index_path)
        era_arg = str(args.eras or "").strip()
        eras = None if era_arg.lower() in ("all", "*", "") else tuple(
            x.strip() for x in era_arg.split(",") if x.strip()
        )
        shortcuts = (args.challenges_only, args.evolutions_only, args.claims_only)
        if sum(1 for x in shortcuts if x) > 1:
            raise ValueError("--challenges-only / --evolutions-only / --claims-only 只能选一个")
        if any(shortcuts) and str(args.acquisition_types or "").strip():
            raise ValueError("--acquisition-types 不能与 --challenges-only / --evolutions-only / --claims-only 同时使用")
        if args.challenges_only:
            acquisition_types: tuple[str, ...] | None = CHALLENGE_TYPES
        elif args.evolutions_only:
            acquisition_types = ("evolution_challenge", "event_evolution")
        elif args.claims_only:
            acquisition_types = ("direct_claim",)
        elif str(args.acquisition_types or "").strip():
            acquisition_types = tuple(
                x.strip() for x in args.acquisition_types.split(",") if x.strip()
            )
            bad = [x for x in acquisition_types if x not in ACQUISITION_TYPES]
            if bad:
                raise ValueError(f"未知获取方式：{bad}（可选 {', '.join(ACQUISITION_TYPES)}）")
        else:
            acquisition_types = None
        candidates, summary = build_candidates(
            state, dictionary, docs, modeled, stage_targets, eras=eras,
            acquisition_types=acquisition_types, sort_by=args.sort,
            evo_index=evo_index, stats_scope=args.stats_scope, index_rows=index_rows,
            prereq_filter=args.prereq_filter, bridge_index=bridge_index,
        )
    except (OSError, ValueError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1

    result = {
        "schema": "aoqi-challenge-candidates/2",
        "generatedAt": dt.datetime.now(dt.timezone.utc).isoformat(),
        "inputs": {
            "state": os.path.abspath(args.state),
            "dictFile": os.path.abspath(args.dict_file),
            "docsDir": os.path.abspath(args.docs_dir),
            "modeledFile": os.path.abspath(args.modeled_file),
            "evoConfigFile": os.path.abspath(args.evo_config_file),
            "bridgeFile": os.path.abspath(args.bridge_file) if args.bridge_file else None,
            "stagesDir": os.path.abspath(args.stages_dir),
            "eras": list(eras) if eras is not None else "all",
            "acquisitionTypes": list(acquisition_types) if acquisition_types is not None else list(ACQUISITION_TYPES),
            "sortBy": args.sort,
            "statsScope": args.stats_scope,
            "prereqFilter": args.prereq_filter,
            "prereqFilterLabel": PREREQ_FILTER_LABELS[args.prereq_filter],
            "indexFile": index_path if index_rows is not None else None,
        },
        **summary,
        "scoringNote": "只读收益估计，不代表官方强度结论；requiresLiveCheck=true 表示入口在线状态需另行核对。",
        "top": candidates[:1],
        "recommendation": ({
            key: candidates[0].get(key)
            for key in ("name", "acquisitionType", "acquisitionLabel", "benefitScore",
                        "readinessScore", "priorityScore", "canLocalConfirm",
                        "requiresLiveCheck", "prereqKnown", "prereqNames", "prereqRaces",
                        "prereqMet", "prereqMissing", "prereqChain", "firstMissing",
                        "chainTruncated", "cultivationBridge", "nextAction", "nextActionHint")
        } if candidates else None),
        "candidates": candidates,
    }
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    WRITE_UTILS.atomic_write_json(out_path, result, indent=2)

    type_counts = summary.get("acquisitionSummary") or {}
    type_text = "，".join(f"{ACQUISITION_LABELS[k]} {type_counts.get(k, 0)}" for k in ACQUISITION_TYPES)
    owned_summary = summary["ownedSummary"]
    print(f"可获取候选 {len(candidates)} 只（账号拥有 {owned_summary['ownedCount']} 只，图鉴匹配 {owned_summary['matchedCount']} 只，未匹配 {owned_summary['unmatchedCount']} 条；{type_text}）；结果：{out_path}")
    print("说明：仅本地只读评估；入口是否仍开放、活动进化/直接领取的具体条件需在游戏内核对，未建模关卡不可直接挑战。")
    for i, c in enumerate(candidates[:max(0, args.top)], 1):
        stages = ",".join(c["stages"]) if c["stages"] else "无"
        print(f"{i}. {c['name']} | {c['acquisitionLabel']} | 优先级 {c['priorityScore']}"
              f"（收益 {c['benefitScore']} / 可执行 {c['readinessScore']}）"
              f" | {c['role']}/{c['attr']} 战力{c['power']} | 关卡:{stages} | 入口:{c['send']}")
    if candidates:
        top = candidates[0]
        print(f"推荐优先核对：{top['name']}（{top['acquisitionLabel']}）；canLocalConfirm={top['canLocalConfirm']}")
        print(f"下一步：{top['nextActionHint']}（nextAction={top['nextAction']}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
