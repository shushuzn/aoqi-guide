#!/usr/bin/env python3
"""把账号培养快照导出为模拟器输入（全部写仓库外）。

输出目录：
- panels.json     {sid: {life, pa, pd, ma, md, speed}}  实际六维面板（唯一属性来源，已含全部属性养成）
- stargods.json   {sid: [{index, defineId, name, quality, level, starGodType, ...}]}  星神槽位
- effects.json    {sid: {"mods": [["dealt", 0.05], ["taken", -0.05]]}}  面板之外已确认的战斗效果
- meta.json       来源快照时间、导出数量、各养成系统的防重复计算口径

只读本地快照，不连接游戏、不写账号、不写入仓库。
用法::

    python3 scripts/aoqi-sim-profile.py \
        --state ../aoqi-cultivation-state.json \
        --stargod-state ../aoqi-stargod-state.json \
        --out-dir ../aoqi-sim-profile
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re

STAT_KEYS = ("life", "pa", "pd", "ma", "md", "speed")


def _as_int(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def load_panels(state: dict, eras: list[str] | None = None) -> dict:
    out = {}
    for pet in state.get("pets") or []:
        sid = pet.get("id")
        panel = pet.get("panel")
        if sid is None or not isinstance(panel, dict):
            continue
        if eras and not any(str(pet.get("name") or "").startswith(f"[{e}]") for e in eras):
            continue
        six = {}
        for k in STAT_KEYS:
            v = _as_int(panel.get(k))
            if v is not None and v > 0:
                six[k] = v
        if len(six) == len(STAT_KEYS):
            out[str(sid)] = six
    return out


def load_stargods(stargod_state: dict, keep_sids: set[str] | None = None) -> dict:
    items = {}
    for it in stargod_state.get("items") or []:
        iid = it.get("id")
        if iid is not None:
            items[str(iid)] = it
    out = {}
    for pet in stargod_state.get("pets") or []:
        sid = str(pet.get("id"))
        if keep_sids is not None and sid not in keep_sids:
            continue
        slots = []
        for sl in pet.get("slots") or []:
            if sl.get("state") != 1:
                continue
            define_id = sl.get("defineId")
            if not define_id:
                continue
            meta = items.get(str(define_id)) or {}
            name = meta.get("name") or sl.get("name")
            if not name:
                continue
            slots.append({
                "index": sl.get("index"),
                "defineId": define_id,
                "defineIdSource": sl.get("defineIdSource"),
                "name": name,
                "quality": sl.get("quality"),
                "level": sl.get("level"),
                "isMaxLevel": sl.get("isMaxLevel"),
                "changeable": bool(sl.get("changeable")),
                "starGodType": meta.get("starGodType"),
                "description": meta.get("description"),
            })
        if slots:
            out[sid] = slots
    return out




# ---------------------------------------------------------------------------
# 面板之外的战斗效果（属性类加成一律不在这里导出，避免与 panels.json 重复）
# ---------------------------------------------------------------------------
EFFECT_RULES = (
    # (字段关键字, 引擎 mod 类型, 正负号)
    ("伤害", "dealt", 1.0),
    ("减伤", "taken", -1.0),
)


def parse_nonstat_effects(effect_desc: str) -> tuple[list[tuple[str, str, float]], list[str]]:
    """从元魂专属效果描述中只提取非六维战斗效果。

    返回 (mods, skipped_stat_lines)：
    - mods: [(mod_kind, text, value), ...] 如 ("dealt", "伤害+5%", 0.05)
    - skipped_stat_lines: 只含六维属性的描述行（已由实际面板承载，跳过）
    """
    mods: list[tuple[str, str, float]] = []
    skipped: list[str] = []
    if not effect_desc:
        return mods, skipped
    for raw in re.split(r"[，,；;。\n]+", str(effect_desc)):
        line = raw.strip()
        if not line:
            continue
        matched = False
        for keyword, kind, sign in EFFECT_RULES:
            m = re.fullmatch(rf"{keyword}\+\s*(\d+(?:\.\d+)?)\s*%", line)
            if m:
                mods.append((kind, line, sign * float(m.group(1)) / 100.0))
                matched = True
                break
        if not matched:
            # 六维属性行（超物攻/超魔攻/超物防/超魔防/生命/速度 等）已在面板里
            skipped.append(line)
    return mods, skipped


def load_effects(state: dict, keep_sids: set[str] | None = None) -> tuple[dict, dict]:
    """导出面板之外的确定效果：当前只取已激活的元魂专属「伤害+% / 减伤+%」。

    速度、攻防、生命等属性一律不从元魂、星神、星轮、源兽、天赋、专精、装备导出，
    因为这些数值已经全部聚合在 battleProperty 六维面板里。
    """
    effects: dict = {}
    audit = {"activeYuanhunExclusives": 0, "skippedStatLines": [], "unmodeled": []}
    for pet in state.get("pets") or []:
        sid = str(pet.get("id"))
        if keep_sids is not None and sid not in keep_sids:
            continue
        yh = pet.get("yuanhun") or {}
        seen = set()
        mods = []
        sources = []
        for sl in yh.get("slots") or []:
            if not sl.get("isActivateExclusive"):
                continue
            ex = sl.get("exclusive") or {}
            effect_desc = ex.get("effectDesc") or ""
            if not effect_desc:
                continue
            audit["activeYuanhunExclusives"] += 1
            parsed, skipped = parse_nonstat_effects(effect_desc)
            for line in skipped:
                if line not in audit["skippedStatLines"]:
                    audit["skippedStatLines"].append(line)
            for kind, text, value in parsed:
                key = (sl.get("exclusiveId"), kind, round(value, 6))
                if key in seen:
                    continue
                seen.add(key)
                mods.append([kind, round(value, 6)])
                sources.append({"source": "yuanhun", "defineId": sl.get("exclusiveId"),
                                "name": ex.get("name") or "", "line": text})
        if mods:
            effects[sid] = {"mods": mods, "sources": sources}
    return effects, audit


def export_profile(state_path: str, stargod_path: str | None, out_dir: str,
                   eras: list[str] | None = None) -> dict:
    with open(state_path, "r", encoding="utf-8") as f:
        state = json.load(f)
    panels = load_panels(state, eras)
    effects, effect_audit = load_effects(state, set(panels))
    stargods = {}
    stargod_collected_at = None
    if stargod_path:
        with open(stargod_path, "r", encoding="utf-8") as f:
            sg_state = json.load(f)
        stargod_collected_at = sg_state.get("collectedAt")
        # 只导出有实际面板的精灵，避免把旧时代/无面板精灵混进模拟器输入
        stargods = load_stargods(sg_state, set(panels))
    os.makedirs(out_dir, exist_ok=True)
    paths = {
        "panels": os.path.join(out_dir, "panels.json"),
        "stargods": os.path.join(out_dir, "stargods.json"),
        "effects": os.path.join(out_dir, "effects.json"),
        "meta": os.path.join(out_dir, "meta.json"),
    }
    meta = {
        "schema": "aoqi-sim-profile/1",
        "exportedAt": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sources": {
            "cultivationState": os.path.abspath(state_path),
            "cultivationCollectedAt": state.get("collectedAt"),
            "stargodState": os.path.abspath(stargod_path) if stargod_path else None,
            "stargodCollectedAt": stargod_collected_at,
        },
        "filters": {"eras": eras or []},
        "counts": {"panels": len(panels), "stargods": len(stargods), "effects": len(effects)},
        "cultivationAudit": {
            "panelSource": "battleProperty 实际六维（唯一属性来源）",
            "panelIncludes": [
                "等级", "天赋", "星神属性", "星轮属性", "源兽属性", "元魂属性", "专精属性", "装备属性",
            ],
            "noDoubleCountRule": "所有属性加成只读 panels.json；任何子系统都不再重复加生命/攻防/速度",
            "nonPanelModeled": {
                "stargod": ["气吞山河/气贯星河的开局气势（stargods.json）"],
                "yuanhun": ["已激活专属的伤害+% / 减伤+%（effects.json）"],
            },
            "nonPanelUnmodeled": [
                "星轮外圈/节点特殊效果（快照只有点亮布尔值，缺节点效果定义；属性部分已在面板）",
                "概率类星神（暴击/格挡/闪避/命中/破击/防暴）",
                "天煞孤星等需要逐回合气势状态的特殊星神",
                "未取得精确数值的星神（如诛敌不息）",
                "未接入的设备/专精/装备特殊效果（当前账号为空或快照无描述）",
            ],
            "yuanhunAudit": effect_audit,
        },
    }
    for key, data in (("panels", panels), ("stargods", stargods), ("effects", effects), ("meta", meta)):
        with open(paths[key], "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    return {"outDir": os.path.abspath(out_dir), **meta["counts"], "paths": paths}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="导出模拟器用的账号实际面板与星神槽位（仓库外）")
    ap.add_argument("--state", required=True, help="aoqi-cultivation-state.json")
    ap.add_argument("--stargod-state", default=None, help="aoqi-stargod-state.json")
    ap.add_argument("--out-dir", required=True, help="输出目录（放仓库外）")
    ap.add_argument("--eras", default="", help="只导出这些时代的精灵，逗号分隔；留空=全部")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    eras = [x.strip() for x in args.eras.replace("，", ",").split(",") if x.strip()] or None
    out = export_profile(args.state, args.stargod_state, args.out_dir, eras)
    if not args.quiet:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
