#!/usr/bin/env python3
"""对 challenge-candidates 产出的「直接领取/参与领取」候选做只读实时领取状态核验。

功能：
- 读取 `aoqi-challenge-candidates.py` 输出的候选 JSON（默认只看 `direct_claim`）；
- 通过 H5 页面只读协议查询各候选活动的真实状态（只调用各活动的 getInfo，不抽字、
  不点亮、不购买、不领取、不点付费/进化）；
- 按活动状态字段给出 `claimable / not_ready / already_obtained / unsupported / error`
  五类结论及证据，结果只写仓库外；
- 读取官方 `docs/data/pet-evo-config.json` 与账号拥有缓存，输出目标精灵的前置形态、
  账号是否拥有前置形态，以及活动面板的获取路线（直接领取1只1级 / 放入前置形态进化继承）。

当前内置只读探针覆盖：
- 点亮文字类：lingchukala / lingchuuriel / lingchuxi / lingchuvictoria / lingchuzhugeliang；
- 签到进度类：lingchufreeredstar（灵初辉金龙皇·阿瑞斯）；
- 拼图集字类：lingchualuoyisi（灵初堕王残冕·阿洛伊斯）、shenyunchiknight（神运熔骨赤骑士·薇科诺）；
- 购买/兑换类：perfectsuikonggainfree（灵初湮星天翼·碎空）；
- 挑战/钻石版类：lingchublackdante（永夜帝狱·但丁，联动 lingchudiamonddante）；
- 荣誉勋章签到成就：HonorMedalService（冰灵王 2025、梵天 2024）。

说明：
- 默认复用已登录页面 CDP；`--headless` 会另起登录并可能顶号，仅用户允许时使用；
- 支持 `--raw-probes <JSON>` 离线回放已保存的只读响应，便于审计与回归测试；
- 未内置探针的入口只标记 `unsupported`，不会凭离线图鉴猜测“可领取”。
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
import sys
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_aoqi_claim_check", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
DEFAULT_CANDIDATES = os.path.join(os.path.dirname(REPO), "aoqi-challenge-candidates.json")
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-claim-check.json")
DEFAULT_EVO_CONFIG = os.path.join(REPO, "docs", "data", "pet-evo-config.json")
DEFAULT_OWNED = os.path.join(os.path.dirname(REPO), "aoqi-owned.json")

# 活动入口 -> 面板实际目标 raceId（诸葛亮的候选 dictRaceId=7363 与活动配置 6575 不一致，按活动配置校正）。
ACTIVITY_TARGET_RACE = {
    "lingchukala": 7688,
    "lingchuuriel": 6718,
    "lingchuxi": 7410,
    "lingchuvictoria": 7758,
    "lingchuzhugeliang": 6575,
}
EVO_TYPE_LABELS = {1: "仅新获得", 2: "仅放入进化", 3: "新获得或进化"}

# 只读探针定义：全部只调用 getInfo / 状态读取，不包含任何 draw/lightUp/buy/claim 命令。
PROBES: dict[str, dict[str, Any]] = {
    "lingchukala": {"label": "万圣奇境·卡拉", "mode": "xt", "cmd": "1008_20261106_lckl_0", "payload": None},
    "lingchuuriel": {"label": "寂暗神终·尤列尔", "mode": "xt", "cmd": "1008_20250919_lczgl_0", "payload": None},
    "lingchufreeredstar": {"label": "辉金龙皇·阿瑞斯", "mode": "sa", "actId": 5660},
    "lingchualuoyisi": {"label": "堕王残冕·阿洛伊斯", "mode": "xt", "cmd": "1008_20250801_lfw_0", "payload": {}},
    "lingchuxi": {"label": "圣翎启世·夕", "mode": "xt", "cmd": "1008_20260731_lcxi_0", "payload": None},
    "lingchuvictoria": {"label": "凛霜誓刃·维多利亚", "mode": "xt", "cmd": "1008_20261218_lcvictoria_0", "payload": None},
    "perfectsuikonggainfree": {"label": "湮星天翼·碎空", "mode": "sa", "actId": 5843},
    "lingchuzhugeliang": {"label": "谋定千算·诸葛亮", "mode": "xt", "cmd": "1008_20250718_lczgl_0", "payload": None},
    "dante_black": {"label": "永夜帝狱·但丁挑战", "mode": "sa", "actId": 5963},
    "dante_diamond": {"label": "永夜帝狱·但丁钻石版", "mode": "sa", "actId": 5954},
    "wujinqskinfreeget": {"label": "熔骨赤骑士·薇科诺", "mode": "xt", "cmd": "1008_20240223_lfw_0", "payload": {}},
    "honor_medal": {"label": "荣誉勋章成就", "mode": "xt", "cmd": "131_1", "payload": None},
}

TOKEN_OPEN_REQUIRED = 8
LINGCHU_FREEREDSTAR_PROGRESS = [1, 2, 3, 4, 5, 6]
LINGCHU_FREEREDSTAR_PET_PROGRESS = 6
DIAMOND_DANTE_COST_TOKEN = 620
FRAGMENT_TOTAL = 9
HONOR_LOGIN_TARGET = 200

# 候选入口 -> (探针列表, 判定器, 参数)
ACTIVITY_SPEC: dict[str, dict[str, Any]] = {
    "lingchukala": {"probes": ["lingchukala"], "evaluator": "token_open", "options": {"requiredTokens": TOKEN_OPEN_REQUIRED}},
    "lingchuuriel": {"probes": ["lingchuuriel"], "evaluator": "token_open", "options": {"requiredTokens": TOKEN_OPEN_REQUIRED}},
    "lingchuxi": {"probes": ["lingchuxi"], "evaluator": "token_open", "options": {"requiredTokens": TOKEN_OPEN_REQUIRED}},
    "lingchuvictoria": {"probes": ["lingchuvictoria"], "evaluator": "token_open", "options": {"requiredTokens": TOKEN_OPEN_REQUIRED}},
    "lingchuzhugeliang": {"probes": ["lingchuzhugeliang"], "evaluator": "token_open", "options": {"requiredTokens": TOKEN_OPEN_REQUIRED}},
    "lingchufreeredstar": {
        "probes": ["lingchufreeredstar"], "evaluator": "progress_reward",
        "options": {"rewardProgress": LINGCHU_FREEREDSTAR_PROGRESS, "petProgress": LINGCHU_FREEREDSTAR_PET_PROGRESS},
    },
    "lingchualuoyisi": {"probes": ["lingchualuoyisi"], "evaluator": "fragments", "options": {"total": FRAGMENT_TOTAL}},
    "shenyunchiknight": {"probes": ["wujinqskinfreeget"], "evaluator": "fragments", "options": {"total": FRAGMENT_TOTAL}},
    "perfectsuikonggainfree": {"probes": ["perfectsuikonggainfree"], "evaluator": "pet_flags", "options": {}},
    "lingchublackdante": {
        "probes": ["dante_black", "dante_diamond"], "evaluator": "diamond_dante",
        "options": {"costToken": DIAMOND_DANTE_COST_TOKEN},
    },
}

HONOR_RACE_TO_ACHIEVEMENT = {"6470": 53, "7743": 53, "5554": 44, "7187": 44}
HONOR_ACHIEVEMENT_YEARS = {53: 2025, 44: 2024}

PROBE_JS_TEMPLATE = r"""
(async () => {
  const cfg = __CONFIG__;
  const A = window.AQLib;
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  function xt(cmd, payload) {
    return new Promise((resolve) => {
      const sock = A.SocketClient.instance;
      let done = false;
      const cleanup = () => { try { sock.removeEventListener(cmd, on); } catch (e) {} clearTimeout(t); };
      const on = (e) => { if (done) return; done = true; cleanup(); resolve((e && e.params) ? e.params : (e || {})); };
      const t = setTimeout(() => { if (done) return; done = true; cleanup(); resolve({ __timeout: true }); }, cfg.timeoutMs);
      try {
        sock.addEventListener(cmd, on);
        sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, payload);
      } catch (e) {
        if (done) return; done = true; cleanup(); resolve({ __error: (e && e.message) || String(e) });
      }
    });
  }
  const out = {};
  for (const req of cfg.requests) {
    out[req.key] = await xt(req.cmd, req.payload);
    await sleep(cfg.throttleMs);
  }
  return out;
})()
"""


def read_json(path: str, *, label: str = "JSON 文件") -> Any:
    return WRITE_UTILS.load_json_file(path, label=label)


def assert_outside_repo(path: str) -> str:
    try:
        return WRITE_UTILS.assert_outside_repo(path, label="输出文件", repo_root=REPO)
    except ValueError as exc:
        raise ValueError(f"输出文件必须写到仓库外：{path}") from exc


def load_evo_config(path: str | None) -> dict[str, dict[str, Any]]:
    """读取 docs/data/pet-evo-config.json 的 entries（官方 evoType 2/3 配置快照）。"""
    if not path:
        return {}
    data = read_json(path, label="进化配置")
    entries = data.get("entries") if isinstance(data, dict) else None
    if not isinstance(entries, dict):
        raise ValueError(f"进化配置缺少 entries 对象：{path}")
    out: dict[str, dict[str, Any]] = {}
    for key, value in entries.items():
        if not isinstance(value, dict):
            raise ValueError(f"进化配置 entries[{key!r}] 必须是对象：{path}")
        if "requiredRaces" in value and value.get("requiredRaces") is not None:
            try:
                WRITE_UTILS.parse_int_list(
                    value.get("requiredRaces"), label=f"进化配置 entries[{key!r}].requiredRaces",
                    source=path, positive=True, dedupe=False)
            except ValueError as exc:
                raise ValueError(f"进化配置 entries[{key!r}].requiredRaces 非法：{exc}") from exc
        if "requiredNames" in value and value.get("requiredNames") is not None:
            names = value.get("requiredNames")
            if not isinstance(names, list) or any(not isinstance(x, str) for x in names):
                raise ValueError(f"进化配置 entries[{key!r}].requiredNames 必须是字符串列表：{path}")
        out[str(key)] = value
    return out


def load_owned_races(path: str | None) -> set[int] | None:
    """读取账号拥有精灵 raceId 集合；文件不存在时返回 None（表示未知，不猜没有）。"""
    if not path or not os.path.exists(path):
        return None
    data = read_json(path, label="拥有精灵缓存")
    if isinstance(data, dict):
        rows = None
        for key in ("pets", "items", "value"):
            if isinstance(data.get(key), list):
                rows = data[key]
                break
        if rows is None:
            raise ValueError(f"拥有精灵缓存缺少 pets/items/value 列表：{path}")
    elif isinstance(data, list):
        rows = data
    else:
        raise ValueError(f"拥有精灵缓存必须是对象或数组：{path}")
    races: set[int] = set()

    def add(value: Any, label: str) -> None:
        if value is None or value == "":
            return
        if isinstance(value, bool):
            raise ValueError(f"{label} 存在非法 raceId：{value!r}：{path}")
        try:
            rid = int(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{label} 存在非法 raceId：{value!r}：{path}") from exc
        if rid > 0:
            races.add(rid)

    for index, row in enumerate(rows):
        if isinstance(row, dict):
            pet_build = row.get("petBuild") if isinstance(row.get("petBuild"), dict) else None
            add(row.get("raceId"), f"拥有精灵缓存第 {index} 项")
            if pet_build is not None:
                add(pet_build.get("raceId"), f"拥有精灵缓存第 {index} 项 petBuild")
        elif isinstance(row, (int, str)) and not isinstance(row, bool):
            add(row, f"拥有精灵缓存第 {index} 项")
        else:
            raise ValueError(f"拥有精灵缓存第 {index} 项必须是对象或 raceId：{path}")
    return races


def resolve_target_race(candidate: dict[str, Any]) -> int | None:
    activity = str(candidate.get("entryActivity") or "").strip()
    if activity in ACTIVITY_TARGET_RACE:
        return ACTIVITY_TARGET_RACE[activity]
    try:
        return int(candidate.get("dictRaceId"))
    except (TypeError, ValueError):
        return None


def predecessor_inherit(name: str) -> str:
    """官方面板说明：神运精灵进化继承全部养成，非神运精灵进化继承部分养成。"""
    return "all" if str(name or "").startswith("[神运]") else "partial"


def build_evolution_info(candidate: dict[str, Any], evo_config: dict[str, dict[str, Any]],
                         owned_races: set[int] | None) -> dict[str, Any] | None:
    """结合官方进化配置与账号缓存，给出前置形态与可走的获取路线。"""
    race_id = resolve_target_race(candidate)
    if race_id is None:
        return None
    cfg = evo_config.get(str(race_id))
    if not cfg:
        return None
    evo_type = int(cfg.get("evoType") or 0)
    req_races = [int(x) for x in cfg.get("requiredRaces") or []]
    req_names = [str(x) for x in cfg.get("requiredNames") or []]
    required = []
    for idx, rid in enumerate(req_races):
        name = req_names[idx] if idx < len(req_names) and req_names[idx] else f"raceId {rid}"
        owned = None if owned_races is None else (rid in owned_races)
        inherit = predecessor_inherit(name)
        required.append({
            "raceId": rid,
            "name": name,
            "owned": owned,
            "inherit": inherit,
            "inheritLabel": "继承全部养成" if inherit == "all" else "仅继承部分养成",
        })
    predecessor_owned = None if owned_races is None else any(x["owned"] for x in required)
    direct_available = evo_type in (1, 3)
    evolve_available = evo_type in (2, 3)
    owned_req = next((x for x in required if x.get("owned") is True), None)
    can_evolve_now = bool(evolve_available and predecessor_owned)

    if can_evolve_now and owned_req:
        rec = f"放入 {owned_req['name']} 进化（{owned_req['inheritLabel']}）"
        if direct_available:
            rec += "；也可直接领取1只1级"
    elif direct_available:
        if predecessor_owned is False:
            missing = "、".join(x["name"] for x in required)
            rec = f"直接领取1只1级（未拥有前置形态 {missing}，无法走放入进化继承）"
        elif predecessor_owned is None:
            req_text = "、".join(x["name"] for x in required)
            rec = f"直接领取1只1级；若已拥有前置形态 {req_text}，也可放入进化继承"
        else:
            rec = "直接领取1只1级"
    elif evolve_available:
        req_text = "、".join(x["name"] for x in required)
        rec = f"需先获得前置形态 {req_text}，当前无法进化"
    else:
        rec = ""

    options = [
        {"key": "direct_one_level", "label": "直接领取1只1级", "available": direct_available},
        {
            "key": "evolve_inherit",
            "label": "放入前一形态进化继承",
            "available": evolve_available,
            "ready": can_evolve_now,
        },
    ]
    return {
        "targetRace": race_id,
        "targetName": cfg.get("name"),
        "evoType": evo_type,
        "evoTypeLabel": cfg.get("evoTypeLabel") or EVO_TYPE_LABELS.get(evo_type, ""),
        "required": required,
        "predecessorOwned": predecessor_owned,
        "directOneLevelAvailable": direct_available,
        "evolveAvailable": evolve_available,
        "canEvolveInheritNow": can_evolve_now,
        "options": options,
        "recommendedPath": rec,
    }


def load_direct_claim_candidates(path: str) -> list[dict[str, Any]]:
    data = read_json(path, label="候选文件")
    candidates = data.get("candidates") if isinstance(data, dict) else data
    if not isinstance(candidates, list):
        raise ValueError(f"候选文件缺少 candidates 列表：{path}")
    WRITE_UTILS.require_object_list(candidates, label="候选文件 candidates", source=path)
    out = []
    for c in candidates:
        if c.get("isDirectClaim") is True or c.get("acquisitionType") == "direct_claim":
            out.append(c)
    return out


def resolve_honor_achievement(candidate: dict[str, Any]) -> int | None:
    race = str(candidate.get("dictRaceId") or "").strip()
    if race in HONOR_RACE_TO_ACHIEVEMENT:
        return HONOR_RACE_TO_ACHIEVEMENT[race]
    birth = str(candidate.get("birth") or "")
    if "2025" in birth:
        return 53
    if "2024" in birth:
        return 44
    return None


def resolve_candidate_spec(candidate: dict[str, Any]) -> dict[str, Any] | None:
    """把候选映射到只读探针；未内置的返回 None（后续标记 unsupported）。"""
    entry_activity = str(candidate.get("entryActivity") or "").strip()
    send = str(candidate.get("send") or "").strip()
    if entry_activity in ACTIVITY_SPEC:
        spec = dict(ACTIVITY_SPEC[entry_activity])
        spec["probe"] = spec["probes"][0] if len(spec["probes"]) == 1 else ",".join(spec["probes"])
        return spec
    if entry_activity == "HonorMedalService" or send == "service_HonorMedalService_showMainPanel":
        ach_id = resolve_honor_achievement(candidate)
        if ach_id is None:
            return None
        return {
            "probes": ["honor_medal"], "evaluator": "honor_achievement",
            "probe": "honor_medal", "options": {"achievementId": ach_id},
        }
    return None


def build_probe_requests(candidates: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """返回 (接口请求列表, 每个候选对应的探针计划)。相同探针只请求一次。"""
    requests_by_key: dict[str, dict[str, Any]] = {}
    planned: list[dict[str, Any]] = []
    for c in candidates:
        spec = resolve_candidate_spec(c)
        item = {"name": c.get("name"), "spec": spec}
        planned.append(item)
        if not spec:
            continue
        for key in spec["probes"]:
            if key in requests_by_key:
                continue
            pdef = PROBES[key]
            if pdef["mode"] == "sa":
                req = {"key": key, "cmd": "1019_0", "payload": {"ai": pdef["actId"]}}
            else:
                req = {"key": key, "cmd": pdef["cmd"], "payload": pdef.get("payload")}
            requests_by_key[key] = req
    return list(requests_by_key.values()), planned


def build_probe_js(requests: list[dict[str, Any]], timeout_ms: int = 6000, throttle_ms: int = 300) -> str:
    cfg = {"requests": requests, "timeoutMs": max(500, int(timeout_ms)),
           "throttleMs": max(0, int(throttle_ms))}
    return PROBE_JS_TEMPLATE.replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False, separators=(",", ":")))


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def probe_error(raw: Any) -> str | None:
    if not isinstance(raw, dict):
        return "响应不是对象"
    if raw.get("__timeout"):
        return "只读请求超时"
    if raw.get("__error"):
        return f"只读请求异常：{raw.get('__error')}"
    if "r" in raw and str(raw.get("r")) != "1":
        return f"服务端返回 r={raw.get('r')}"
    return None


def evaluate_probe(kind: str, raw: Any, options: dict[str, Any] | None = None) -> tuple[bool | None, str, str, dict[str, Any]]:
    """按 known evaluator 返回 (claimable, status, reason, evidence)；claimable=None 表示无法判定。"""
    options = options or {}
    err = probe_error(raw)
    if err:
        return None, "error", err, {"error": err}
    if not isinstance(raw, dict):
        return None, "error", "响应不是对象", {"error": "响应不是对象"}

    if kind == "token_open":
        ho = bool(raw.get("ho"))
        hg = bool(raw.get("hg"))
        tokens = _as_int(raw.get("i"))
        required = _as_int(options.get("requiredTokens"), TOKEN_OPEN_REQUIRED)
        words = raw.get("w") if isinstance(raw.get("w"), list) else []
        lit = sum(1 for x in words if x)
        evidence = {
            "opened": ho, "gained": hg, "tokens": tokens, "requiredTokens": required,
            "hasUnlocked": ho or hg, "litWords": lit, "wordCount": len(words),
        }
        if hg:
            return False, "already_obtained", f"已获得（hg=true），文字能量 {tokens}/{required}", evidence
        if ho:
            return True, "claimable", (
                f"已达成开启条件（ho=true, hg=false，文字能量 {tokens}/{required}）；"
                "活动页点宠物主按钮「开启进化/灵初进化/精灵进化」，进入精灵获得/进化面板确认"
                "（不是普通奖励的「领取」按钮）"
            ), evidence
        if tokens >= required:
            return False, "not_ready", f"文字能量已满 {tokens}/{required}，但服务端未标记开启，需刷新活动确认", evidence
        return False, "not_ready", f"文字能量 {tokens}/{required}，还差 {required - tokens}", evidence

    if kind == "progress_reward":
        po = bool(raw.get("po"))
        pg = bool(raw.get("pg"))
        current = _as_int(raw.get("c"))
        claimed_flags = raw.get("b") if isinstance(raw.get("b"), list) else []
        progress = options.get("rewardProgress") or LINGCHU_FREEREDSTAR_PROGRESS
        pet_progress = _as_int(options.get("petProgress"), LINGCHU_FREEREDSTAR_PET_PROGRESS)
        material_claimable = 0
        for idx, need in enumerate(progress):
            if current >= _as_int(need) and idx < len(claimed_flags) and not claimed_flags[idx]:
                material_claimable += 1
        evidence = {
            "opened": po, "gained": pg, "progress": current, "petProgress": pet_progress,
            "materialRewardsClaimable": material_claimable,
        }
        if pg:
            return False, "already_obtained", f"已获得精灵（pg=true），当前进度 {current}/{pet_progress}", evidence
        if po:
            return True, "claimable", f"已达成开启条件（po=true, pg=false），当前进度 {current}/{pet_progress}", evidence
        tail = f"；有 {material_claimable} 档进度材料可领，但精灵不在其中" if material_claimable else ""
        return False, "not_ready", f"精灵为第 {pet_progress} 档奖励，当前进度 {current}/{pet_progress}{tail}", evidence

    if kind == "pet_flags":
        po = bool(raw.get("po"))
        pg = bool(raw.get("pg"))
        evidence = {"opened": po, "gained": pg, "buyCount": raw.get("bt", 0)}
        if pg:
            return False, "already_obtained", "已获得精灵（pg=true）", evidence
        if po:
            return True, "claimable", "已开启待领取（po=true, pg=false）", evidence
        return False, "not_ready", "当前精灵未开启；活动内为购买/兑换获取，不是直接领取", evidence

    if kind == "fragments":
        p = raw.get("p") if isinstance(raw.get("p"), list) else []
        total = _as_int(options.get("total"), FRAGMENT_TOTAL) or len(p)
        collected = sum(1 for x in p if _as_int(x) > 0)
        po = bool(raw.get("po"))
        pg = bool(raw.get("pg"))
        evidence = {"opened": po, "gained": pg, "collected": collected, "total": total}
        if pg:
            return False, "already_obtained", f"已获得精灵（pg=true），拼图 {collected}/{total}", evidence
        if collected >= total:
            return True, "claimable", f"拼图已集齐（{collected}/{total}），等待领取", evidence
        if po:
            return False, "not_ready", f"拼图 {collected}/{total} 尚未集齐；po=true 仅表示已开启进化资格（需前置形态或集齐拼图领取），不等同于可直接领取", evidence
        return False, "not_ready", f"拼图 {collected}/{total}，尚未集齐", evidence

    if kind == "diamond_dante":
        # 需要 dante_black 与 dante_diamond 两个探针；由 evaluate_candidate 组装后传入 combined
        combined = raw.get("__combined__") if isinstance(raw, dict) else None
        if not isinstance(combined, dict):
            return None, "error", "缺少组合探针数据", {"error": "missing combined"}
        black = combined.get("black") or {}
        diamond = combined.get("diamond") or {}
        b_po = black.get("po") if isinstance(black.get("po"), list) else []
        b_pg = black.get("pg") if isinstance(black.get("pg"), list) else []
        diamond_open = bool(b_po[0]) if b_po else False
        diamond_gain = bool(b_pg[0]) if b_pg else False
        d_po = bool(diamond.get("po"))
        d_pg = bool(diamond.get("pg"))
        tokens = _as_int(diamond.get("gc0"))
        cost = _as_int(options.get("costToken"), DIAMOND_DANTE_COST_TOKEN)
        passed = sum(1 for key in ("p1", "p2", "p3") if _as_int(black.get(key)) > 0)
        gained = diamond_gain or d_pg
        opened = diamond_open or d_po or tokens >= cost
        evidence = {
            "opened": opened, "gained": gained, "diamondTokens": tokens, "costToken": cost,
            "challengePassed": passed, "challengeTotal": 3,
        }
        if gained:
            return False, "already_obtained", "已获得钻石但丁", evidence
        if opened:
            return True, "claimable", f"钻石但丁已达成开启条件（进度 {tokens}/{cost}）", evidence
        return False, "not_ready", (
            f"钻石但丁进度 {tokens}/{cost}（差 {max(0, cost - tokens)}），"
            f"黑金但丁挑战 {passed}/3，均未开启"
        ), evidence

    if kind == "honor_achievement":
        ach_id = _as_int(options.get("achievementId"))
        year = HONOR_ACHIEVEMENT_YEARS.get(ach_id, 0)
        label = f"{year}年签到成就" if year else f"成就 {ach_id}"
        row = raw.get(f"t{ach_id}") if isinstance(raw.get(f"t{ach_id}"), dict) else {}
        progress = _as_int(row.get("p"))
        lv = _as_int(row.get("lv"))
        level_id = ach_id * 100 + 1
        expected_id = ach_id * 100 + 1
        claimed = lv >= expected_id
        evidence = {
            "achievementId": ach_id, "progress": progress, "target": HONOR_LOGIN_TARGET,
            "level": lv, "levelRewardId": level_id, "year": year,
        }
        if claimed:
            return False, "already_obtained", f"{label}已达成且奖励已领取", evidence
        if progress >= HONOR_LOGIN_TARGET:
            return True, "claimable", f"{label}进度 {progress}/{HONOR_LOGIN_TARGET}，已达成可领取", evidence
        return False, "not_ready", f"{label}进度 {progress}/{HONOR_LOGIN_TARGET}，未达成", evidence

    return None, "error", f"未知判定器：{kind}", {"error": f"unknown evaluator {kind}"}


def evaluate_candidate(candidate: dict[str, Any], spec: dict[str, Any] | None,
                       raw_probes: dict[str, Any],
                       evolution: dict[str, Any] | None = None) -> dict[str, Any]:
    base: dict[str, Any] = {
        "name": candidate.get("name"),
        "dictRaceId": candidate.get("dictRaceId"),
        "entryType": candidate.get("entryType"),
        "entryActivity": candidate.get("entryActivity"),
        "send": candidate.get("send"),
        "birth": candidate.get("birth"),
    }
    def finish(payload: dict[str, Any]) -> dict[str, Any]:
        if evolution is not None:
            payload["evolution"] = evolution
            if payload.get("status") == "claimable" and evolution.get("recommendedPath"):
                payload["reason"] = f"{payload.get('reason', '')}；获得方式：{evolution['recommendedPath']}"
        return payload

    if not spec:
        base.update({
            "probe": None, "claimable": None, "status": "unsupported",
            "reason": "未内置该入口的只读领取状态探针，未凭离线图鉴猜测",
            "evidence": {},
        })
        return finish(base)
    base["probe"] = spec.get("probe")
    probes = spec["probes"]
    evaluator = spec["evaluator"]
    options = spec.get("options") or {}
    if evaluator == "diamond_dante":
        errs = []
        for key in probes:
            raw = raw_probes.get(key)
            err = probe_error(raw)
            if err:
                errs.append(f"{key}: {err}")
        if errs:
            base.update({"claimable": None, "status": "error", "reason": "；".join(errs), "evidence": {}})
            return finish(base)
        combined = {"__combined__": {"black": raw_probes.get("dante_black"), "diamond": raw_probes.get("dante_diamond")}}
        claimable, status, reason, evidence = evaluate_probe(evaluator, combined, options)
        base.update({"claimable": claimable, "status": status, "reason": reason, "evidence": evidence})
        return finish(base)

    key = probes[0]
    raw = raw_probes.get(key)
    claimable, status, reason, evidence = evaluate_probe(evaluator, raw, options)
    base.update({"claimable": claimable, "status": status, "reason": reason, "evidence": evidence})
    return finish(base)


def summarize_results(results: list[dict[str, Any]]) -> dict[str, int]:
    summary = {"checked": len(results), "claimable": 0, "notReady": 0, "alreadyObtained": 0,
               "unsupported": 0, "errors": 0}
    for item in results:
        status = item.get("status")
        if status == "claimable":
            summary["claimable"] += 1
        elif status == "not_ready":
            summary["notReady"] += 1
        elif status == "already_obtained":
            summary["alreadyObtained"] += 1
        elif status == "unsupported":
            summary["unsupported"] += 1
        else:
            summary["errors"] += 1
    return summary


def load_api_module():
    path = os.path.join(HERE, "aoqi-api.py")
    spec = importlib.util.spec_from_file_location("aoqi_api_for_claim_check", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_live_probes(requests: list[dict[str, Any]], cdp: str | None = None, headless: bool = False,
                    chromium: str | None = None, timeout_ms: int = 6000, throttle_ms: int = 300) -> dict[str, Any]:
    api = load_api_module()
    client = api.AQLibClient(
        cdp=cdp, headless=bool(headless),
        chromium=chromium or os.environ.get("AOQI_CHROMIUM"),
        startup_timeout=60,
    )
    with client:
        return client.eval(build_probe_js(requests, timeout_ms=timeout_ms, throttle_ms=throttle_ms))


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="只读核验「直接领取/参与领取」候选的实时领取状态（不领取、不写账号）")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--cdp", help="已登录 H5 浏览器的 CDP 地址（默认复用 127.0.0.1:9333，不重新登录）")
    group.add_argument("--headless", action="store_true", help="改用保存的账号凭据另起无头浏览器；会换会话并可能顶号，仅用户允许时使用")
    ap.add_argument("--chromium", help="配合 --headless 指定 Chromium 可执行文件")
    ap.add_argument("--candidates", default=DEFAULT_CANDIDATES,
                    help=f"候选 JSON（aoqi-challenge-candidates.py 输出；默认 {DEFAULT_CANDIDATES}）")
    ap.add_argument("--raw-probes", help="离线回放已保存的只读探针响应 JSON（不连接游戏，用于审计/测试）")
    ap.add_argument("--pet-evo-config", default=DEFAULT_EVO_CONFIG,
                    help=f"官方精灵进化配置快照（默认 {DEFAULT_EVO_CONFIG}）")
    ap.add_argument("--owned", default=DEFAULT_OWNED,
                    help=f"账号拥有精灵缓存（只读，默认 {DEFAULT_OWNED}；文件不存在时前置形态拥有状态记为未知）")
    ap.add_argument("--timeout-ms", type=int, default=6000, help="单个只读探针超时毫秒（默认 6000）")
    ap.add_argument("--throttle-ms", type=int, default=300, help="相邻只读探针间隔毫秒（默认 300）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON（仓库外，默认 {DEFAULT_OUT}）")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        out_path = assert_outside_repo(args.out)
        candidates = load_direct_claim_candidates(args.candidates)
        evo_config = load_evo_config(args.pet_evo_config)
        owned_races = load_owned_races(args.owned)
        requests, planned = build_probe_requests(candidates)
        if args.raw_probes:
            raw_data = read_json(args.raw_probes, label="只读探针回放文件")
            raw_probes = raw_data.get("probes") if isinstance(raw_data, dict) and isinstance(raw_data.get("probes"), dict) else raw_data
            if not isinstance(raw_probes, dict):
                raise ValueError(f"raw probes 文件应为对象：{args.raw_probes}")
            mode = "replay"
        else:
            raw_probes = run_live_probes(
                requests, cdp=args.cdp, headless=bool(args.headless), chromium=args.chromium,
                timeout_ms=args.timeout_ms, throttle_ms=args.throttle_ms,
            )
            mode = "live"
            if not isinstance(raw_probes, dict):
                raise ValueError("实时探针返回格式异常")
    except (OSError, ValueError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1

    results = []
    evolution_summary = {
        "checked": 0, "withEvoConfig": 0, "predecessorOwned": 0, "predecessorMissing": 0,
        "unknownOwnership": 0, "directOneLevelAvailable": 0, "canEvolveInheritNow": 0,
    }
    for candidate, plan in zip(candidates, planned):
        evolution = build_evolution_info(candidate, evo_config, owned_races)
        item = evaluate_candidate(candidate, plan.get("spec"), raw_probes, evolution=evolution)
        results.append(item)
        if evolution:
            evolution_summary["withEvoConfig"] += 1
            owned = evolution.get("predecessorOwned")
            if owned is True:
                evolution_summary["predecessorOwned"] += 1
            elif owned is False:
                evolution_summary["predecessorMissing"] += 1
            else:
                evolution_summary["unknownOwnership"] += 1
            if evolution.get("directOneLevelAvailable"):
                evolution_summary["directOneLevelAvailable"] += 1
            if evolution.get("canEvolveInheritNow"):
                evolution_summary["canEvolveInheritNow"] += 1
    evolution_summary["checked"] = len(results)

    summary = summarize_results(results)
    result = {
        "schema": "aoqi-claim-check/1",
        "generatedAt": dt.datetime.now(dt.timezone.utc).isoformat(),
        "mode": mode,
        "readOnly": True,
        "inputs": {"candidates": os.path.abspath(args.candidates),
                   "rawProbes": os.path.abspath(args.raw_probes) if args.raw_probes else None,
                   "petEvoConfig": os.path.abspath(args.pet_evo_config) if args.pet_evo_config else None,
                   "owned": os.path.abspath(args.owned) if owned_races is not None and args.owned else None},
        "probeCount": len(requests),
        "summary": summary,
        "evolutionSummary": evolution_summary,
        "candidates": results,
    }
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    WRITE_UTILS.atomic_write_json(out_path, result, indent=2)

    print(f"已只读核验 {len(results)} 只 direct_claim 候选：可领取 {summary['claimable']}，"
          f"未达标 {summary['notReady']}，已获得 {summary['alreadyObtained']}，"
          f"未支持 {summary['unsupported']}，错误 {summary['errors']}；模式：{mode}；结果：{out_path}")
    for i, item in enumerate(results, 1):
        mark = {"claimable": "✅", "not_ready": "❌", "already_obtained": "已获得",
                "unsupported": "未支持", "error": "错误"}.get(item.get("status"), "?")
        print(f"{i}. {mark} {item.get('name')} | {item.get('status')} | {item.get('reason')}")
        evo = item.get("evolution") or {}
        if item.get("status") == "claimable" and evo:
            req = "、".join(
                f"{x.get('name')}（{'已拥有' if x.get('owned') is True else '未拥有' if x.get('owned') is False else '拥有状态未知'}）"
                for x in evo.get("required") or []
            )
            print(f"    前置形态：{req or '无'}；获取方式：{evo.get('recommendedPath')}")
    return 0 if summary["errors"] == 0 else 2


if __name__ == "__main__":
    sys.exit(main())
