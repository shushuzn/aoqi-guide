#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""导出公开挑战候选池 docs/data/challenge-pool.json。

只读取公开图鉴归档 docs/data/spirits/*.json 与公开关卡元数据 sim/stages/*.json：
- 按公开获取方式文字分类为直接挑战 / 挑战进化 / 活动进化 / 直接领取（复用
  aoqi-challenge-candidates.py 的分类与评分口径逻辑，但不读取账号数据）；
- 排除已下线/已绝版、付费/皮肤/商城/抽奖等未归类途径与非灵初/神运精灵；
- 补头像路径、官方进化前置名称/raceId 与多步进化前置链，供「我的精灵」页在浏览器本地计算候选优先级；
- 只保留页面计算所需字段，去掉可由获取方式推导的冗余标记。

用法::

    python3 scripts/export_challenge_pool.py          # 重新生成
    python3 scripts/export_challenge_pool.py --check  # 只校验是否与公开图鉴一致
"""
from __future__ import annotations

import argparse
import glob
import importlib.util
import json
import os
import re
import sys
from typing import Any

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")


def _load_write_utils():
    path = os.path.join(SCRIPTS, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_export_challenge_pool", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load_candidates_module():
    path = os.path.join(SCRIPTS, "aoqi-challenge-candidates.py")
    spec = importlib.util.spec_from_file_location("aoqi_candidates_for_export_challenge_pool", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
CANDIDATES = _load_candidates_module()
SPIRITS_DIR = os.path.join(ROOT, "docs", "data", "spirits")
STAGES_DIR = os.path.join(ROOT, "sim", "stages")
MODELED_PATH = os.path.join(ROOT, "docs", "data", "modeled-sids.json")
EVO_CONFIG_PATH = os.path.join(ROOT, "docs", "data", "pet-evo-config.json")
OUT_PATH = os.path.join(ROOT, "docs", "data", "challenge-pool.json")

SCHEMA = "aoqi-challenge-pool/4"
ERAS = ("灵初", "神运")
ACQUISITION_TYPES = CANDIDATES.ACQUISITION_TYPES
ACQUISITION_LABELS = CANDIDATES.ACQUISITION_LABELS


def read_json(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def iter_spirit_items(spirits_dir: str):
    for path in sorted(glob.glob(os.path.join(spirits_dir, "*.json"))):
        if os.path.basename(path) == "api-extra.json":
            continue
        data = read_json(path)
        items = data.get("items") if isinstance(data, dict) else data
        if not isinstance(items, list):
            continue
        for item in items:
            if isinstance(item, dict):
                yield item


def classify_obtain(obtains: list[str]) -> tuple[str | None, str]:
    """返回 (获取方式, 主获取文字)；复用候选脚本的获取方式分类。"""
    return CANDIDATES.classify_obtain(obtains)


def normalize_name(name: str) -> str:
    """去掉末尾形态括号（如「(神平衡)」）后再匹配官方进化配置。"""
    return re.sub(r"[（(][^()（）]*[）)]$", "", str(name or "")).strip()


def load_evo_prereqs(path: str) -> dict[str, dict[str, Any]]:
    """按规范化名称索引官方进化配置（复用候选脚本口径）。"""
    return CANDIDATES.load_evo_config(path)


def find_stages(item: dict[str, Any], stage_targets: dict[str, dict[str, list[str]]]) -> list[str]:
    name = str(item.get("name") or "").strip()
    sid = str(item.get("id") or "").strip()
    stages: list[str] = []
    stages.extend((stage_targets.get("names") or {}).get(CANDIDATES.core_name(name)) or [])
    if name in (stage_targets.get("names") or {}):
        stages.extend(stage_targets["names"][name])
    if sid:
        stages.extend((stage_targets.get("sids") or {}).get(sid) or [])
    return sorted(dict.fromkeys(stages))


def validate_challenge_pool(payload: dict[str, Any]) -> dict[str, Any]:
    """校验公开候选池结构：共享节点引用完整、状态枚举合法、链无重复且截断与深度上限一致。"""
    if not isinstance(payload, dict) or payload.get("schema") != SCHEMA:
        raise ValueError(f"challenge-pool schema 必须为 {SCHEMA}")
    items = payload.get("items")
    nodes = payload.get("prereqNodes")
    if not isinstance(items, list) or not items:
        raise ValueError("challenge-pool.items 必须是非空数组")
    if not isinstance(nodes, dict):
        raise ValueError("challenge-pool.prereqNodes 必须是对象")
    allowed_status = set(CANDIDATES.OBTAIN_STATUS_SUMMARY_LABELS)
    for key, node in nodes.items():
        if not isinstance(key, str) or not key:
            raise ValueError("prereqNodes 存在空键")
        if not isinstance(node, dict) or not str(node.get("name") or "").strip():
            raise ValueError(f"前置节点缺少 name：{key}")
        if node.get("obtainStatus") is not None and node["obtainStatus"] not in allowed_status:
            raise ValueError(f"前置节点状态非法：{key} -> {node.get('obtainStatus')}")
        if node.get("acquisitionType") is not None and node["acquisitionType"] not in ACQUISITION_TYPES:
            raise ValueError(f"前置节点获取方式非法：{key} -> {node.get('acquisitionType')}")
        if str(key).isdigit() and node.get("raceId") is not None and str(node["raceId"]) != str(key):
            raise ValueError(f"前置节点键与 raceId 不一致：{key} / {node['raceId']}")
    seen_ids: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("challenge-pool.items 存在非对象条目")
        sid = str(item.get("id") or "").strip()
        name = str(item.get("name") or "").strip()
        if not sid or not name:
            raise ValueError("候选条目缺少 id 或 name")
        if sid in seen_ids:
            raise ValueError(f"候选 id 重复：{sid}")
        seen_ids.add(sid)
        if item.get("acquisitionType") not in ACQUISITION_TYPES:
            raise ValueError(f"候选获取方式非法：{sid} -> {item.get('acquisitionType')}")
        if "prereqChainTruncated" in item and item["prereqChainTruncated"] is not True:
            raise ValueError(f"prereqChainTruncated 只允许为 true：{sid}")
        chain = item.get("prereqChain")
        if "prereqChainTruncated" in item and chain is None:
            raise ValueError(f"prereqChainTruncated 缺少前置链：{sid}")
        if chain is None:
            continue
        if not isinstance(chain, list) or not chain:
            raise ValueError(f"prereqChain 必须是非空数组：{sid}")
        if len(chain) > CANDIDATES.MAX_CHAIN_DEPTH:
            raise ValueError(f"prereqChain 超过深度上限：{sid}")
        if len(set(chain)) != len(chain):
            raise ValueError(f"prereqChain 存在重复节点或环：{sid}")
        for ref in chain:
            if not isinstance(ref, str) or ref not in nodes:
                raise ValueError(f"prereqChain 引用了缺失节点：{sid} -> {ref}")
        if item.get("prereqChainTruncated") is True and len(chain) != CANDIDATES.MAX_CHAIN_DEPTH:
            raise ValueError(f"prereqChainTruncated 与链深度不一致：{sid}")
    return payload


def build_payload(spirits_dir: str = SPIRITS_DIR, stages_dir: str = STAGES_DIR,
                  modeled_path: str = MODELED_PATH,
                  evo_config_path: str = EVO_CONFIG_PATH) -> dict[str, Any]:
    modeled_ids = CANDIDATES.load_modeled_ids(modeled_path)
    stage_targets = CANDIDATES.load_stage_targets(stages_dir)
    evo_prereqs = load_evo_prereqs(evo_config_path)
    all_raw = list(iter_spirit_items(spirits_dir))
    catalog_by_norm: dict[str, dict[str, Any]] = {}
    for raw in all_raw:
        sid = str(raw.get("id") or "").strip()
        name = str(raw.get("name") or "").strip()
        if not sid or not name:
            continue
        norm = normalize_name(name)
        if norm and norm not in catalog_by_norm:
            catalog_by_norm[norm] = {
                "id": sid,
                "name": name,
                "era": str(raw.get("era") or "").strip() or CANDIDATES.parse_era(name, raw),
                "obtain": [str(x).strip() for x in (raw.get("obtain") or []) if str(x).strip()],
            }
    items: dict[str, dict[str, Any]] = {}
    for raw in all_raw:
        sid = str(raw.get("id") or "").strip()
        name = str(raw.get("name") or "").strip()
        if not sid or not name:
            continue
        era = str(raw.get("era") or "").strip() or CANDIDATES.parse_era(name, raw)
        if era not in ERAS:
            continue
        obtains = [str(x).strip() for x in (raw.get("obtain") or []) if str(x).strip()]
        acquisition_type, primary_obtain = classify_obtain(obtains)
        if not acquisition_type:
            continue
        stages = find_stages(raw, stage_targets)
        item: dict[str, Any] = {
            "id": sid,
            "name": name,
            "era": era,
            "attr": str(raw.get("attr") or "未知").strip() or "未知",
            "role": str(raw.get("role") or "未知").strip() or "未知",
            "power": int(raw.get("power") or 0),
            "primaryObtain": primary_obtain,
            "acquisitionType": acquisition_type,
            "modeled": sid in modeled_ids,
            "localStage": bool(stages),
            "requiresLiveCheck": True,
        }
        thumb = str(raw.get("thumb") or "").strip()
        if thumb:
            item["thumb"] = thumb
        if acquisition_type in ("evolution_challenge", "event_evolution"):
            prereq_entry = evo_prereqs.get(normalize_name(name)) or {}
            req_names = list(prereq_entry.get("requiredNames") or [])
            req_races = list(prereq_entry.get("requiredRaces") or [])
            item["prereqKnown"] = bool(req_names or req_races)
            item["prereqNames"] = req_names
            if req_races:
                item["prereqRaces"] = req_races
        items[sid] = item
    prereq_nodes: dict[str, dict[str, Any]] = {}
    for item in items.values():
        if item["acquisitionType"] not in ("evolution_challenge", "event_evolution") or not item.get("prereqKnown"):
            continue
        chain, truncated = CANDIDATES.build_prereq_chain(item["name"], evo_prereqs, catalog_by_norm)
        if chain:
            refs: list[str] = []
            for node in chain:
                if node.get("raceId") is not None:
                    key = str(node["raceId"])
                else:
                    key = "name:" + normalize_name(node.get("name") or "")
                prereq_nodes.setdefault(key, node)
                refs.append(key)
            item["prereqChain"] = refs
            if truncated:
                item["prereqChainTruncated"] = True
    ordered = [items[sid] for sid in sorted(items, key=lambda x: (int(x) if x.isdigit() else 10**12, x))]
    ordered_nodes = {key: prereq_nodes[key] for key in sorted(prereq_nodes)}
    payload = {
        "schema": SCHEMA,
        "eras": list(ERAS),
        "source": "docs/data/spirits/*.json + sim/stages/*.json + docs/data/modeled-sids.json + docs/data/pet-evo-config.json",
        "scoring": {
            "benefit": {"era": 0.35, "power": 0.25, "roleGap": 0.25, "attrGap": 0.15},
            "readiness": {"stageModel": 0.7, "entry": 0.3},
            "priority": {"benefit": 0.75, "readiness": 0.25},
        },
        "prereqNodes": ordered_nodes,
        "items": ordered,
    }
    return validate_challenge_pool(payload)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="导出公开挑战候选池（只读公开图鉴/关卡归档）")
    ap.add_argument("--spirits-dir", default=SPIRITS_DIR, help=f"图鉴归档目录（默认 {SPIRITS_DIR}）")
    ap.add_argument("--stages-dir", default=STAGES_DIR, help=f"关卡目录（默认 {STAGES_DIR}）")
    ap.add_argument("--modeled-file", default=MODELED_PATH, help=f"已建模 sid 列表（默认 {MODELED_PATH}）")
    ap.add_argument("--evo-config-file", default=EVO_CONFIG_PATH, help=f"官方进化配置（默认 {EVO_CONFIG_PATH}）")
    ap.add_argument("--out", default=OUT_PATH, help=f"输出 JSON（默认 {OUT_PATH}）")
    ap.add_argument("--check", action="store_true", help="只校验是否与公开图鉴一致，不写文件")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        payload = build_payload(args.spirits_dir, args.stages_dir, args.modeled_file, args.evo_config_file)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    if args.check:
        try:
            current = read_json(args.out)
        except (OSError, ValueError):
            print(f"缺少或无法读取 {args.out}，请重跑 scripts/export_challenge_pool.py")
            return 1
        if current != payload:
            print("docs/data/challenge-pool.json 与公开图鉴/关卡归档不一致，请重跑 scripts/export_challenge_pool.py")
            return 1
        print("challenge-pool.json 与公开图鉴归档一致 ✓")
        return 0
    WRITE_UTILS.atomic_write_json(args.out, payload, indent=None, separators=(",", ":"))
    print(f"已写出 {args.out}（{len(payload['items'])} 个候选）")
    return 0


if __name__ == "__main__":
    sys.exit(main())