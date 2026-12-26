#!/usr/bin/env python3
"""把账号培养快照导出为模拟器输入（全部写仓库外）。

输出目录：
- panels.json     {sid: {life, pa, pd, ma, md, speed}}  实际六维面板（含星神等属性养成）
- stargods.json   {sid: [{index, defineId, name, quality, level, starGodType, ...}]}  星神槽位
- meta.json       来源快照时间、导出数量等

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


def export_profile(state_path: str, stargod_path: str | None, out_dir: str,
                   eras: list[str] | None = None) -> dict:
    with open(state_path, "r", encoding="utf-8") as f:
        state = json.load(f)
    panels = load_panels(state, eras)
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
        "counts": {"panels": len(panels), "stargods": len(stargods)},
        "stargodEffects": {
            "included": ["开局气势：气吞山河、气贯星河"],
            "excluded": [
                "星神属性加成（已包含在 panels.json 实际面板里，不重复叠）",
                "概率类星神（暴击/格挡/闪避/命中/破击/防暴）",
                "天煞孤星等需要逐回合气势状态的特殊星神",
                "未取得精确数值的星神（如诛敌不息）",
            ],
        },
    }
    for key, data in (("panels", panels), ("stargods", stargods), ("meta", meta)):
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
