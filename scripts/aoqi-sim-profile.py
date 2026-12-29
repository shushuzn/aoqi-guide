#!/usr/bin/env python3
"""把账号培养快照导出为模拟器输入（全部写仓库外）。

输出目录：
- panels.json     {sid: {life, pa, pd, ma, md, speed}}  实际六维面板（唯一属性来源，已含全部属性养成）
- stargods.json   {sid: [{index, defineId, name, quality, level, starGodType, ...}]}  星神槽位
- astrolabe.json  {sid: {raw, breakthrough, twinkleCount, selected: [...], chance: {...}}}  星轨（天迹星轮）选中星迹
- yuanhun.json    {sid: {slots: [{jobId, jobName, jobLevel, effectDesc, chance, ...}], chance: {...}}}  元魂等阶
- effects.json    {sid: {"mods": [...], "chance": {...}, "flags": {...}, "sources": [...]}}  面板之外已确认的战斗效果
- meta.json       来源快照时间、导出数量、各养成系统的防重复计算口径

防重复计算口径：
- 六维属性只读 ``panels.json``（实际 battleProperty 已聚合等级/天赋/星神/星轮/源兽/元魂/专精/装备）；
- 星轮选中星迹与元魂等阶里的暴击/防暴/命中/闪避/破击/格挡属于面板外概率属性，
  汇总到 ``effects.json.chance``；生命率/攻防/速度等仍跳过，不重复叠；
- 星轮/元魂等阶里的抵抗之力、强化之力按官方属性串原值汇总到 ``effects.json.flags``；
  特殊触发文本暂不硬猜，写入审计字段。

只读本地快照与官方公开配置，不连接游戏、不写账号、不写入仓库。
用法::

    python3 scripts/aoqi-sim-profile.py \
        --state ../aoqi-cultivation-state.json \
        --stargod-state ../aoqi-stargod-state.json \
        --raw-pets ../aoqi-raw-pets.json \
        --out-dir ../aoqi-sim-profile
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
import re
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_sim_profile", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()

STAT_KEYS = ("life", "pa", "pd", "ma", "md", "speed")

# 面板外概率属性：配置 propsStr 字段名 → 引擎/JSON 键名
CHANCE_FIELDS = {
    "暴击率": "crit_rate",
    "防暴率": "anti_crit_rate",
    "命中率": "hit_rate",
    "闪避率": "dodge_rate",
    "破击率": "pierce_rate",
    "格挡率": "block_rate",
}
CHANCE_LABELS = {v: k for k, v in CHANCE_FIELDS.items()}
# 元魂等阶 propsStr 中属于六维面板的属性（已聚合进 battleProperty，跳过）
PANEL_STAT_PROPS = {"超物攻", "超魔攻", "超物防", "超魔防", "生命", "速度", "生命率"}
ASTROLABE_CONFIG_URL = "https://aoqi.100bt.com/h5/config/astrolabe/astrolabeconfig.json"
BADGE_CONFIG_URL = "https://aoqi.100bt.com/h5/config/petbadge/petbadgeconfig.json"


def _as_int(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def _as_bool(v):
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return bool(v)
    if isinstance(v, str):
        s = v.strip().lower()
        if s in ("1", "true", "yes"):
            return True
        if s in ("0", "false", "no", ""):
            return False
    return None


def make_sid_resolver():
    """账号快照里的宠物实例 id → 模拟器模型 sid（按图鉴名/属性匹配）。

    与原扫描脚本 aoqi-scan.py 的 match_pets 共用同一套规则；匹配不到时保留实例 id，
    并在 meta 里记录 unmapped，避免静默把面板挂到战斗永远不会用到的键上。
    """
    scan_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "aoqi-scan.py")
    index_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                              "docs", "data", "spirits-index.json")
    if not (os.path.exists(scan_path) and os.path.exists(index_path)):
        return None
    spec = importlib.util.spec_from_file_location("aoqi_scan_for_profile", scan_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    resolve = mod.make_pet_sid_resolver()
    return resolve


def _pet_sid(pet: dict, sid_of=None) -> str:
    raw_id = pet.get("id")
    if sid_of is not None:
        mapped = sid_of(pet)
        if mapped:
            return str(mapped)
    return str(raw_id)


def load_panels(state: dict, eras: list[str] | None = None, sid_of=None) -> dict:
    out = {}
    for pet in state.get("pets") or []:
        sid = _pet_sid(pet, sid_of)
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


def load_stargods(stargod_state: dict, keep_sids: set[str] | None = None, sid_of=None) -> dict:
    items = {}
    for it in stargod_state.get("items") or []:
        iid = it.get("id")
        if iid is not None:
            items[str(iid)] = it
    out = {}
    for pet in stargod_state.get("pets") or []:
        sid = _pet_sid(pet, sid_of)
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
# 配置加载（官方公开静态 JSON）
# ---------------------------------------------------------------------------
def _normalize_config_map(data) -> dict[int, dict]:
    """把官方配置（list 或 dict）统一成 {defineId: entry}。"""
    out: dict[int, dict] = {}
    if isinstance(data, list):
        for entry in data:
            if not isinstance(entry, dict):
                continue
            did = _as_int(entry.get("defineId"))
            if did is not None:
                out[did] = entry
    elif isinstance(data, dict):
        for key, entry in data.items():
            if not isinstance(entry, dict):
                continue
            did = _as_int(entry.get("defineId") if entry.get("defineId") is not None else key)
            if did is not None:
                out[did] = entry
    return out


def load_config_data(path: str | None = None, url: str | None = None, label: str = "配置") -> dict[int, dict]:
    """读取官方配置：优先本地 path，否则从公开 url 获取。"""
    if path:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    elif url:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    else:
        raise ValueError(f"未提供 {label} 路径或 URL")
    return _normalize_config_map(data)


def load_raw_pet_meta(path: str | None) -> dict[str, dict]:
    """从 PetDataService.getMyPets 原始快照补取星轮突破与可选星迹上限。"""
    if not path:
        return {}
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    rows = data.get("value") if isinstance(data, dict) else data
    if isinstance(rows, dict):
        rows = rows.get("pets") or rows.get("list") or []
    if not isinstance(rows, list):
        return {}
    out = {}
    for x in rows:
        if not isinstance(x, dict) or x.get("id") is None:
            continue
        out[str(x.get("id"))] = {
            "hasAstrolabeBreakthrough": x.get("hasAstrolabeBreakthrough"),
            "isCanAstrolabeBreakthrough": x.get("isCanAstrolabeBreakthrough"),
            "astrolabeMaxTwinkleCounts": x.get("astrolabeMaxTwinkleCounts"),
        }
    return out


# ---------------------------------------------------------------------------
# 星轨（天迹星轮）与元魂等阶：面板外概率属性解析
# ---------------------------------------------------------------------------
def parse_chance_props(props: str | None) -> tuple[dict[str, float], list[str]]:
    """解析 propsStr（# 分隔）里的概率属性，返回 (chance, 其余属性行)。

    例：``暴击率+0.15#格挡率+0.2#抵抗之力+76``
      → ``({"crit_rate": 0.15, "block_rate": 0.2}, ["抵抗之力+76"])``
    同时兼容带 % 的写法（1% 记作 0.01）。
    """
    chance: dict[str, float] = {}
    rest: list[str] = []
    text = str(props or "").strip()
    if not text:
        return chance, rest
    for raw in re.split(r"[#\n]+", text):
        line = raw.strip()
        if not line:
            continue
        m = re.fullmatch(r"(暴击率|防暴率|命中率|闪避率|破击率|格挡率)\+\s*(\d+(?:\.\d+)?)\s*(%)?", line)
        if not m:
            rest.append(line)
            continue
        val = float(m.group(2))
        if m.group(3):
            val /= 100.0
        key = CHANCE_FIELDS[m.group(1)]
        chance[key] = round(chance.get(key, 0.0) + val, 6)
    return chance, rest


def chance_modeled_lines(chance: dict[str, float]) -> list[str]:
    out = []
    for key, val in chance.items():
        cn = CHANCE_LABELS.get(key)
        if cn and abs(val) > 1e-12:
            out.append(f"{cn}+{round(val * 100, 4):g}%")
    return out


def parse_astrolabe_raw(raw: str | None) -> list[dict]:
    """解析 petAstrolabeStr：链间 |，链内 #，字段 defineId:lighted[:twinkled]。"""
    out = []
    text = str(raw or "").strip()
    if not text:
        return out
    for ci, chain_text in enumerate(text.split("|")):
        if not chain_text.strip():
            continue
        for si, slot_text in enumerate(chain_text.split("#")):
            parts = slot_text.split(":")
            if len(parts) < 2:
                continue
            did = _as_int(parts[0])
            if did is None:
                continue
            try:
                lighted = bool(int(parts[1]))
                twinkled = bool(int(parts[2])) if len(parts) > 2 else False
            except ValueError:
                continue
            out.append({
                "chainIndex": ci, "slotIndex": si, "defineId": did,
                "isLighted": lighted, "isTwinkled": twinkled,
            })
    return out


def _astrolabe_define_view(define: dict) -> dict:
    """单条星迹定义 → 可导出结构（只抽概率属性；属性类跳过）。"""
    exclusive = _as_bool(define.get("exclusive"))
    chance, rest = parse_chance_props(define.get("twinkleProps") or "")
    skipped_panel = []
    unmodeled = []
    for line in rest:
        head = line.split("+", 1)[0].strip()
        if head in PANEL_STAT_PROPS:
            skipped_panel.append(line)
        else:
            unmodeled.append(line)
    return {
        "defineId": _as_int(define.get("defineId")),
        "name": define.get("name") or "",
        "exclusive": bool(exclusive),
        "basicBuff": define.get("basicBuff") or "",
        "twinkleBuff": define.get("twinkleBuff") or "",
        "twinkleProps": define.get("twinkleProps") or "",
        "chance": chance,
        "modeled": chance_modeled_lines(chance),
        "unmodeled": unmodeled,
        "skippedPanelProps": skipped_panel,
    }


_FLAG_PROPS = ("抵抗之力", "强化之力")


def extract_flag_points(lines) -> dict[str, int]:
    """从面板外属性串（如 ``抵抗之力+60``）中提取可加和的引擎初始 flag。"""
    out: dict[str, int] = {}
    for line in lines or []:
        m = re.match(r"^\s*(抵抗之力|强化之力)\+\s*([0-9]+)\s*$", str(line))
        if not m:
            continue
        out[m.group(1)] = out.get(m.group(1), 0) + int(m.group(2))
    return out


def load_astrolabe(state: dict, config_map: dict[int, dict] | None,
                    raw_meta: dict[str, dict] | None = None,
                    keep_sids: set[str] | None = None, sid_of=None) -> tuple[dict, dict]:
    """导出天迹星轮：只取「选中」（isTwinkled）星迹；未选中/仅点亮不参与战斗。"""
    out: dict = {}
    audit = {
        "petsWithSelectedTraces": 0,
        "selectedTraceCount": 0,
        "candidateTraceCount": 0,
        "twinkleablePets": 0,
        "skippedPanelProps": [],
        "unmodeledProps": [],
        "missingDefineIds": [],
        "breakthroughPets": [],
        "configLoaded": bool(config_map),
    }
    config_map = config_map or {}
    raw_meta = raw_meta or {}
    for pet in state.get("pets") or []:
        raw_id = str(pet.get("id"))
        sid = _pet_sid(pet, sid_of)
        if keep_sids is not None and sid not in keep_sids:
            continue
        a = pet.get("astrolabe") or {}
        raw = a.get("raw")
        if not raw:
            continue
        slots = parse_astrolabe_raw(raw)
        twinkled = [s for s in slots if s.get("isTwinkled")]
        # 每条链最后一个槽位是资深星迹（可闪耀候选）；单槽链（核心/专属）不参与闪耀。
        by_chain: dict[int, list[dict]] = {}
        for sl in slots:
            by_chain.setdefault(int(sl["chainIndex"]), []).append(sl)
        senior_slots = []
        for ci in sorted(by_chain):
            chain_slots = sorted(by_chain[ci], key=lambda x: int(x["slotIndex"]))
            if len(chain_slots) >= 2:
                senior_slots.append(chain_slots[-1])

        def build_view(sl: dict) -> dict | None:
            define = config_map.get(sl["defineId"])
            if not define:
                if sl["defineId"] not in audit["missingDefineIds"]:
                    audit["missingDefineIds"].append(sl["defineId"])
                return None
            view = _astrolabe_define_view(define)
            view["chainIndex"] = sl["chainIndex"]
            view["slotIndex"] = sl["slotIndex"]
            for line in view.pop("skippedPanelProps"):
                if line not in audit["skippedPanelProps"]:
                    audit["skippedPanelProps"].append(line)
            for line in view.get("unmodeled") or []:
                if line not in audit["unmodeledProps"]:
                    audit["unmodeledProps"].append(line)
            return view

        candidates = []
        for sl in senior_slots:
            if not sl.get("isLighted"):
                continue
            view = build_view(sl)
            if view is not None:
                view["isTwinkled"] = bool(sl.get("isTwinkled"))
                candidates.append(view)
        selected = []
        chance: dict[str, float] = {}
        flags: dict[str, int] = {}
        for sl in twinkled:
            view = build_view(sl)
            if view is None:
                continue
            for k, v in view["chance"].items():
                chance[k] = round(chance.get(k, 0.0) + v, 6)
            for k, v in extract_flag_points(view.get("unmodeled")).items():
                flags[k] = flags.get(k, 0) + v
            selected.append(view)
        if not raw and not selected:
            continue
        meta = raw_meta.get(raw_id) or raw_meta.get(sid) or {}
        breakthrough = _as_bool(pet.get("hasAstrolabeBreakthrough"))
        if breakthrough is None:
            breakthrough = _as_bool(a.get("hasBreakthrough"))
        if breakthrough is None:
            breakthrough = _as_bool(a.get("breakthrough"))
        if breakthrough is None:
            breakthrough = _as_bool(meta.get("hasAstrolabeBreakthrough"))
        max_twinkle = a.get("maxTwinkleCounts")
        if max_twinkle is None:
            max_twinkle = meta.get("astrolabeMaxTwinkleCounts")
        entry = {
            "raw": raw,
            "breakthrough": breakthrough,
            "canBreakthrough": _as_bool(a.get("canBreakthrough"))
            if a.get("canBreakthrough") is not None
            else _as_bool(meta.get("isCanAstrolabeBreakthrough")),
            "maxTwinkleCount": max_twinkle,
            "twinkleCount": len(twinkled),
            "selected": selected,
            "candidates": candidates,
            "chance": chance,
            "flags": flags,
        }
        out[sid] = entry
        if selected:
            audit["petsWithSelectedTraces"] += 1
            audit["selectedTraceCount"] += len(selected)
        if candidates:
            audit["candidateTraceCount"] += len(candidates)
            audit["twinkleablePets"] += 1
        if breakthrough:
            audit["breakthroughPets"].append(sid)
    return out, audit


def load_yuanhun_grades(state: dict, badge_map: dict[int, dict] | None,
                        keep_sids: set[str] | None = None, sid_of=None) -> tuple[dict, dict]:
    """导出元魂等阶（jobId + jobLevel）及面板外概率属性。

    元魂两个槽：一个通常给属性（六维，已聚合进面板），另一个「锤炼技巧」给
    暴击/防暴/命中/闪避/破击/格挡等概率属性；只把后者导出到 chance。
    """
    out: dict = {}
    audit = {
        "petsWithGrades": 0,
        "gradeSlots": 0,
        "skippedPanelProps": [],
        "unmodeledProps": [],
        "missingJobIds": [],
        "missingLevels": [],
        "configLoaded": bool(badge_map),
    }
    badge_map = badge_map or {}
    for pet in state.get("pets") or []:
        sid = _pet_sid(pet, sid_of)
        if keep_sids is not None and sid not in keep_sids:
            continue
        yh = pet.get("yuanhun") or {}
        in_slots = yh.get("slots") or []
        if not in_slots:
            continue
        slots = []
        pet_chance: dict[str, float] = {}
        pet_flags: dict[str, int] = {}
        for sl in in_slots:
            jid = _as_int(sl.get("jobId"))
            lvl = _as_int(sl.get("jobLevel"))
            if jid is None:
                continue
            job = badge_map.get(jid)
            if not job:
                if jid not in audit["missingJobIds"]:
                    audit["missingJobIds"].append(jid)
                continue
            levels = job.get("l") or []
            lv = next((x for x in levels if _as_int(x.get("level")) == lvl), None)
            if lv is None:
                if f"{jid}:{lvl}" not in audit["missingLevels"]:
                    audit["missingLevels"].append(f"{jid}:{lvl}")
                continue
            chance, rest = parse_chance_props(lv.get("propsStr") or "")
            unmodeled = []
            for line in rest:
                head = line.split("+", 1)[0].strip()
                if head in PANEL_STAT_PROPS:
                    if line not in audit["skippedPanelProps"]:
                        audit["skippedPanelProps"].append(line)
                else:
                    unmodeled.append(line)
                    if line not in audit["unmodeledProps"]:
                        audit["unmodeledProps"].append(line)
            for k, v in chance.items():
                pet_chance[k] = round(pet_chance.get(k, 0.0) + v, 6)
            for k, v in extract_flag_points(unmodeled).items():
                pet_flags[k] = pet_flags.get(k, 0) + v
            slots.append({
                "jobId": jid,
                "jobName": job.get("name") or "",
                "jobLevel": lvl,
                "levelName": lv.get("name") or "",
                "effectDesc": lv.get("effectDesc") or "",
                "chance": chance,
                "modeled": chance_modeled_lines(chance),
                "unmodeled": unmodeled,
            })
        if not slots:
            continue
        out[sid] = {"raw": yh.get("raw") or "", "slots": slots, "chance": pet_chance,
                    "flags": pet_flags}
        audit["petsWithGrades"] += 1
        audit["gradeSlots"] += len(slots)
    return out, audit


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


def load_effects(state: dict, keep_sids: set[str] | None = None, sid_of=None) -> tuple[dict, dict]:
    """导出面板之外的确定效果：已激活的元魂专属「伤害+% / 减伤+%」及其概率属性。

    速度、攻防、生命等属性一律不从元魂、星神、星轮、源兽、天赋、专精、装备导出，
    因为这些数值已经全部聚合在 battleProperty 六维面板里。
    """
    effects: dict = {}
    audit = {"activeYuanhunExclusives": 0, "skippedStatLines": [], "unmodeled": []}
    for pet in state.get("pets") or []:
        sid = _pet_sid(pet, sid_of)
        if keep_sids is not None and sid not in keep_sids:
            continue
        yh = pet.get("yuanhun") or {}
        seen = set()
        mods = []
        chance: dict[str, float] = {}
        sources = []
        for sl in yh.get("slots") or []:
            if not sl.get("isActivateExclusive"):
                continue
            ex = sl.get("exclusive") or {}
            effect_desc = ex.get("effectDesc") or ""
            props_str = ex.get("propsStr") or ""
            if not effect_desc and not props_str:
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
                sources.append({"source": "yuanhun_exclusive", "defineId": sl.get("exclusiveId"),
                                "name": ex.get("name") or "", "line": text})
            ex_chance, ex_rest = parse_chance_props(props_str)
            if ex_chance:
                for k, v in ex_chance.items():
                    chance[k] = round(chance.get(k, 0.0) + v, 6)
                sources.append({"source": "yuanhun_exclusive", "defineId": sl.get("exclusiveId"),
                                "name": ex.get("name") or "",
                                "line": "#".join(ex_rest + chance_modeled_lines(ex_chance)),
                                "chance": ex_chance})
            for line in ex_rest:
                head = line.split("+", 1)[0].strip()
                if head not in PANEL_STAT_PROPS:
                    item = {"source": "yuanhun_exclusive", "defineId": sl.get("exclusiveId"),
                            "name": ex.get("name") or "", "line": line}
                    if item not in audit["unmodeled"]:
                        audit["unmodeled"].append(item)
        if mods or chance:
            eff = {"mods": mods, "sources": sources}
            if chance:
                eff["chance"] = chance
            effects[sid] = eff
    return effects, audit


def _merge_chance(effects: dict, sid: str, chance: dict[str, float], source: dict) -> None:
    if not chance:
        return
    eff = effects.setdefault(sid, {"mods": [], "sources": []})
    cur = eff.setdefault("chance", {})
    for k, v in chance.items():
        cur[k] = round(cur.get(k, 0.0) + float(v), 6)
    eff.setdefault("sources", []).append(source)


def _merge_flags(effects: dict, sid: str, flags: dict[str, int]) -> None:
    if not flags:
        return
    eff = effects.setdefault(sid, {"mods": [], "sources": []})
    cur = eff.setdefault("flags", {})
    for k, v in flags.items():
        cur[k] = int(cur.get(k, 0)) + int(v)


def export_profile(state_path: str, stargod_path: str | None, out_dir: str,
                   eras: list[str] | None = None,
                   astrolabe_config: dict[int, dict] | None = None,
                   badge_config: dict[int, dict] | None = None,
                   raw_pets_path: str | None = None) -> dict:
    with open(state_path, "r", encoding="utf-8") as f:
        state = json.load(f)
    sid_of = make_sid_resolver()
    mapped = []
    unmapped = []
    for pet in state.get("pets") or []:
        raw_id = str(pet.get("id"))
        mapped_sid = sid_of(pet) if sid_of is not None else None
        if mapped_sid:
            mapped.append({"petId": raw_id, "sid": str(mapped_sid), "name": pet.get("name", "")})
        else:
            unmapped.append({"petId": raw_id, "name": pet.get("name", "")})
    panels = load_panels(state, eras, sid_of=sid_of)
    keep = set(panels)
    raw_meta = load_raw_pet_meta(raw_pets_path)
    astrolabe, astrolabe_audit = load_astrolabe(state, astrolabe_config, raw_meta, keep,
                                                sid_of=sid_of)
    yuanhun, yuanhun_audit = load_yuanhun_grades(state, badge_config, keep, sid_of=sid_of)
    effects, effect_audit = load_effects(state, keep, sid_of=sid_of)

    # 星轨选中星迹 + 元魂等阶：概率属性统一汇总到 effects.json.chance（不改六维）
    for sid, a in astrolabe.items():
        if a.get("chance"):
            _merge_chance(effects, sid, a["chance"], {
                "source": "astrolabe",
                "selected": [{"defineId": t.get("defineId"), "name": t.get("name")} for t in a.get("selected") or []],
                "chance": a["chance"],
            })
        _merge_flags(effects, sid, a.get("flags") or {})
    for sid, y in yuanhun.items():
        if y.get("chance"):
            _merge_chance(effects, sid, y["chance"], {
                "source": "yuanhun_grade",
                "slots": [{"jobId": sl.get("jobId"), "jobLevel": sl.get("jobLevel"),
                           "jobName": sl.get("jobName"), "chance": sl.get("chance")}
                          for sl in y.get("slots") or [] if sl.get("chance")],
                "chance": y["chance"],
            })
        _merge_flags(effects, sid, y.get("flags") or {})
    # 按 sid 稳定排序，便于复现
    effects = {k: effects[k] for k in sorted(effects, key=lambda x: (len(x), x))}

    stargods = {}
    stargod_collected_at = None
    if stargod_path:
        with open(stargod_path, "r", encoding="utf-8") as f:
            sg_state = json.load(f)
        stargod_collected_at = sg_state.get("collectedAt")
        # 只导出有实际面板的精灵，避免把旧时代/无面板精灵混进模拟器输入
        stargods = load_stargods(sg_state, keep, sid_of=sid_of)
    os.makedirs(out_dir, exist_ok=True)
    paths = {
        "panels": os.path.join(out_dir, "panels.json"),
        "stargods": os.path.join(out_dir, "stargods.json"),
        "astrolabe": os.path.join(out_dir, "astrolabe.json"),
        "yuanhun": os.path.join(out_dir, "yuanhun.json"),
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
            "rawPets": os.path.abspath(raw_pets_path) if raw_pets_path else None,
            "astrolabeConfig": "official astrolabeconfig.json" if astrolabe_config is not None else None,
            "badgeConfig": "official petbadgeconfig.json" if badge_config is not None else None,
        },
        "filters": {"eras": eras or []},
        "sidMapping": {
            "source": "docs/data/spirits-index.json 名称/属性匹配（与 aoqi-scan.py 同规则）",
            "mappedCount": len(mapped),
            "unmapped": unmapped,
        },
        "counts": {
            "panels": len(panels), "stargods": len(stargods),
            "astrolabe": len(astrolabe), "yuanhun": len(yuanhun), "effects": len(effects),
        },
        "cultivationAudit": {
            "panelSource": "battleProperty 实际六维（唯一属性来源）",
            "panelIncludes": [
                "等级", "天赋", "星神属性", "星轮属性", "源兽属性", "元魂属性", "专精属性", "装备属性",
            ],
            "noDoubleCountRule": "所有属性加成只读 panels.json；任何子系统都不再重复加生命/攻防/速度",
            "nonPanelModeled": {
                "stargod": ["气吞山河/气贯星河等星神的开局气势与面板外概率属性（暴击/防暴/命中/闪避/破击/格挡，stargods.json → sim/stargod.py 按官方等级表接入）"],
                "yuanhun": [
                    "已激活专属的伤害+% / 减伤+%（effects.json.mods）",
                    "元魂等阶（jobLevel）的面板外概率属性：暴击/防暴/命中/闪避/破击/格挡（effects.json.chance，yuanhun.json）",
                    "元魂等阶明示的抵抗之力/强化之力（effects.json.flags，yuanhun.json）",
                ],
                "astrolabe": [
                    "天迹星轮选中星迹的面板外概率属性：暴击/防暴/命中/闪避/破击/格挡（effects.json.chance，astrolabe.json）",
                    "星轨选中星迹明示的抵抗之力/强化之力（effects.json.flags，astrolabe.json）",
                ],
            },
            "nonPanelUnmodeled": [
                "模型技能原文里尚未手工建模的概率触发（当前 chance 覆盖星轨/元魂等阶/星神等面板外养成概率属性）",
                "星轮/元魂等阶里的特殊触发文本（无确定数值时保持未建模）",
                "天煞孤星等需要逐回合气势状态的特殊星神",
                "未取得精确数值的星神（如诛敌不息）",
                "未接入的设备/专精/装备特殊效果（当前账号为空或快照无描述）",
            ],
            "yuanhunAudit": effect_audit,
            "yuanhunGradeAudit": yuanhun_audit,
            "astrolabeAudit": astrolabe_audit,
        },
    }
    for key, data in (("panels", panels), ("stargods", stargods), ("astrolabe", astrolabe),
                      ("yuanhun", yuanhun), ("effects", effects), ("meta", meta)):
        WRITE_UTILS.atomic_write_json(paths[key], data, indent=2)
    return {"outDir": os.path.abspath(out_dir), **meta["counts"], "paths": paths}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="导出模拟器用的账号实际面板、星神、星轨与元魂等阶（仓库外）")
    ap.add_argument("--state", required=True, help="aoqi-cultivation-state.json")
    ap.add_argument("--stargod-state", default=None, help="aoqi-stargod-state.json")
    ap.add_argument("--raw-pets", default=None, help="aoqi-raw-pets.json（补取星轮突破与可选星迹上限）")
    ap.add_argument("--astrolabe-config", default=None, help="官方 astrolabeconfig.json 本地路径（默认在线获取）")
    ap.add_argument("--badge-config", default=None, help="官方 petbadgeconfig.json 本地路径（默认在线获取）")
    ap.add_argument("--no-fetch-config", action="store_true", help="不联网获取官方配置（则星轨/元魂等阶只导出原始状态）")
    ap.add_argument("--out-dir", required=True, help="输出目录（放仓库外）")
    ap.add_argument("--eras", default="", help="只导出这些时代的精灵，逗号分隔；留空=全部")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    try:
        out_dir = WRITE_UTILS.assert_outside_repo(args.out_dir, label="--out-dir", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    eras = [x.strip() for x in args.eras.replace("，", ",").split(",") if x.strip()] or None

    astro_cfg = badge_cfg = None
    if not args.no_fetch_config or args.astrolabe_config:
        try:
            astro_cfg = load_config_data(args.astrolabe_config, ASTROLABE_CONFIG_URL, "星迹配置")
        except Exception as exc:
            raise SystemExit(f"无法读取星迹配置：{exc}；可用 --astrolabe-config 指定本地 astrolabeconfig.json")
    if not args.no_fetch_config or args.badge_config:
        try:
            badge_cfg = load_config_data(args.badge_config, BADGE_CONFIG_URL, "元魂配置")
        except Exception as exc:
            raise SystemExit(f"无法读取元魂配置：{exc}；可用 --badge-config 指定本地 petbadgeconfig.json")
    out = export_profile(args.state, args.stargod_state, out_dir, eras,
                         astrolabe_config=astro_cfg, badge_config=badge_cfg,
                         raw_pets_path=args.raw_pets)
    if not args.quiet:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
