#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""官方通用挑战攻略（normalchallengestrategies / XT 1036_1）只读包装与可获取性判定。

协议来源：H5 活动 `normalchallengestrategies` 客户端 `NCSClient extends AQLib.ClientXT`：
- `1036_1 {id: teamId}`：读取该关卡官方攻略阵容 `{r, ofl, fl, is}`（本脚本只读调用）；
- `ofl.ps` 的 9 段数字是槽位到 `ofl.cl` 中 `id`（1 基）的映射，不是 raceId；
- 官方客户端用 `PetDataService.getPetRelatives(ori)` 检查背包+仓库是否拥有同进化链任意形态；
- 缺失精灵若 `docs/data/pet-evo-config.json` 的 `evoType` 为 3（新获得或进化）且逐梦之途对应
  `PetOpen:<raceId>` 节点已通过并已领取节点奖励开启 `PetOpen`，可通过 `1022_1 {pi:-1, ch:0}` 直接新获得；
  节点仅通关但 `PetOpen` 未开启（curpo=false）或已领取过（curpg=true/已进化为后续形态）时不得判为可直接领取。

约束：
1. 仅发送只读 `1036_1`，不发送 `1036_5/6/7`（上传模式/点赞/复制阵容）等写命令；
2. 结果只写仓库外 JSON，不提交账号或攻略阵容数据；
3. 缺失精灵只给出可领取来源与命令提示，不代发领取/进化写请求。
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_aoqi_challenge_strategies", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()


def _load_pet_status_utils():
    path = os.path.join(HERE, "aoqi-pet-status-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_pet_status_utils_for_challenge_strategies", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


PET_STATUS = _load_pet_status_utils()
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-challenge-strategy.json")
DEFAULT_OWNED = os.path.join(os.path.dirname(REPO), "aoqi-owned.json")
DEFAULT_EVO_CONFIG = os.path.join(REPO, "docs", "data", "pet-evo-config.json")
DEFAULT_STAGES = os.path.join(HERE, "data", "newbietraining-stages.json")
CMD_STRATEGY = "1036_1"
EVO_TYPE_LABELS = {1: "直接新获得", 2: "放入前置进化", 3: "新获得或进化"}


def load_api_module():
    path = os.path.join(HERE, "aoqi-api.py")
    spec = importlib.util.spec_from_file_location("aoqi_api_for_challenge_strategies", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def read_json(path: str, *, label: str = "JSON 文件") -> Any:
    return WRITE_UTILS.load_json_file(path, label=label)


def assert_outside_repo(path: str) -> str:
    try:
        return WRITE_UTILS.assert_outside_repo(path, label="输出", repo_root=REPO)
    except ValueError as exc:
        raise ValueError(f"输出必须位于仓库外，避免提交账号/攻略运行数据：{path}") from exc


def build_query_js(team_id: int, wait_ms: int = 8000) -> str:
    """构造只读 `1036_1 {id: teamId}` 查询 JS（等待 SocketClient 就绪）。"""
    tid = int(team_id)
    if tid <= 0:
        raise ValueError(f"teamId 必须为正整数：{team_id!r}")
    return r"""
(async () => {
  const A = window.AQLib;
  const cfg = {teamId: __TEAM_ID__, waitMs: __WAIT_MS__};
  const out = {ok: false, command: '1036_1', teamId: cfg.teamId, params: null, errors: []};
  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const deadline = Date.now() + cfg.waitMs;
  let lastErr = '';
  while (Date.now() < deadline) {
    try {
      const sock = A && A.SocketClient && A.SocketClient.instance;
      if (sock && typeof sock.sendXtMessage === 'function' && A.ExtMap
          && typeof A.ExtMap.getExtNameFromCmd === 'function') break;
      lastErr = 'SocketClient/ExtMap 未就绪';
    } catch (e) { lastErr = String((e && e.message) || e); }
    await sleep(100);
  }
  try {
    const sock = A && A.SocketClient && A.SocketClient.instance;
    if (!sock || typeof sock.sendXtMessage !== 'function' || !A.ExtMap) {
      throw new Error(lastErr || 'SocketClient 未就绪');
    }
    const resp = await new Promise((resolve) => {
      let done = false;
      const cleanup = () => { try { sock.removeEventListener('1036_1', on); } catch (e) {} clearTimeout(t); };
      const on = (e) => {
        if (done) return;
        done = true;
        cleanup();
        resolve((e && e.params) ? e.params : (e || {}));
      };
      const t = setTimeout(() => {
        if (done) return;
        done = true;
        cleanup();
        resolve({__timeout: true});
      }, cfg.waitMs);
      try {
        sock.addEventListener('1036_1', on);
        sock.sendXtMessage(A.ExtMap.getExtNameFromCmd('1036_1'), '1036_1', {id: cfg.teamId});
      } catch (e) {
        if (done) return;
        done = true;
        cleanup();
        resolve({__error: (e && e.message) || String(e)});
      }
    });
    out.params = resp;
    if (!resp || resp.__timeout || resp.__error) {
      out.errors.push(resp && resp.__error ? String(resp.__error) : 'timeout');
    } else if (Number(resp.r) !== 1) {
      out.errors.push('server r=' + String(resp.r));
    }
    out.ok = out.errors.length === 0;
  } catch (e) {
    out.errors.push(String((e && e.message) || e));
  }
  return out;
})()
""".replace("__TEAM_ID__", json.dumps(tid)).replace("__WAIT_MS__", json.dumps(max(1000, int(wait_ms))))


def load_evo_entries(path: str | None = None) -> dict[str, dict[str, Any]]:
    target = path or DEFAULT_EVO_CONFIG
    data = read_json(target, label="官方进化配置")
    if not isinstance(data, dict) or not isinstance(data.get("entries"), dict):
        raise ValueError(f"官方进化配置必须是含 entries 对象的 JSON：{target}")
    entries = data["entries"]
    for key, row in entries.items():
        if not isinstance(row, dict):
            raise ValueError(f"官方进化配置 entries[{key!r}] 必须是对象：{target}")
        raw_races = row.get("requiredRaces")
        if raw_races is not None:
            if not isinstance(raw_races, list):
                raise ValueError(f"官方进化配置 entries[{key!r}].requiredRaces 必须是列表：{target}")
            try:
                WRITE_UTILS.parse_int_list(
                    raw_races, label=f"官方进化配置 entries[{key!r}].requiredRaces", source=target,
                    positive=True, dedupe=False)
            except ValueError as exc:
                raise ValueError(
                    f"官方进化配置 entries[{key!r}].requiredRaces 存在非法值：{exc}") from exc
        race_raw = row.get("raceId")
        if race_raw is not None and (isinstance(race_raw, bool) or not isinstance(race_raw, (int, str))):
            raise ValueError(f"官方进化配置 entries[{key!r}].raceId 非法：{race_raw!r}")
    return entries


def load_stages(path: str | None = None) -> dict[str, list[dict[str, Any]]]:
    target = path or DEFAULT_STAGES
    data = read_json(target, label="关卡配置")
    if not isinstance(data, dict) or not isinstance(data.get("maps"), dict):
        raise ValueError(f"关卡配置必须是含 maps 对象的 JSON：{target}")
    out: dict[str, list[dict[str, Any]]] = {}
    for key, nodes in data["maps"].items():
        if not isinstance(nodes, list):
            raise ValueError(f"关卡配置 maps[{key!r}] 必须是节点列表：{target}")
        for index, node in enumerate(nodes):
            if not isinstance(node, dict):
                raise ValueError(f"关卡配置 maps[{key!r}] 第 {index} 个节点必须是对象：{target}")
        out[str(key)] = list(nodes)
    return out


def resolve_stage_level_team_id(stages: dict[str, list[dict[str, Any]]], map_id: int,
                                node_id: int, level_index: int) -> int:
    nodes = stages.get(str(int(map_id))) or []
    node = next((n for n in nodes if int(n.get("nodeIndex") or 0) == int(node_id)), None)
    if not node:
        node = next((n for n in nodes if int(n.get("nodeId") or 0) == int(node_id)), None)
    if not node:
        raise ValueError(f"关卡配置中未找到地图 {map_id} 节点 {node_id}")
    levels = node.get("levels") if isinstance(node.get("levels"), list) else []
    if int(level_index) < 1 or int(level_index) > len(levels):
        raise ValueError(f"地图 {map_id} 节点 {node_id} 关卡序号超出范围：{level_index}")
    level = levels[int(level_index) - 1]
    level_type = int(level.get("levelType") or 0)
    if level_type not in (1, 5):
        raise ValueError(f"地图 {map_id} 节点 {node_id} 第 {level_index} 关不是实战关卡（levelType={level_type}）")
    text = str(level.get("typeParams") or "").strip()
    if not text.isdigit() or int(text) <= 0:
        raise ValueError(f"地图 {map_id} 节点 {node_id} 第 {level_index} 关 typeParams 无效：{text!r}")
    return int(text)


def load_owned_pets(path: str | None = None) -> list[dict[str, Any]]:
    target = path or DEFAULT_OWNED
    data = read_json(target, label="拥有精灵快照")
    if not isinstance(data, dict) or not isinstance(data.get("pets"), list):
        raise ValueError(f"拥有精灵快照必须是含 pets 列表的对象：{target}")
    return WRITE_UTILS.require_object_list(data["pets"], label="pets", source=target)


def build_evo_graphs(entries: dict[str, dict[str, Any]]) -> tuple[dict[int, list[int]], dict[int, list[int]]]:
    """按官方 pet-evo-config 的 requiredRaces 构造有向进化图（前置 -> 结果、结果 -> 前置）。"""
    children: dict[int, set[int]] = {}
    parents: dict[int, set[int]] = {}
    for key, row in entries.items():
        if not isinstance(row, dict):
            continue
        try:
            rid = int(row.get("raceId") or key)
        except (TypeError, ValueError):
            continue
        if rid <= 0:
            continue
        children.setdefault(rid, set())
        parents.setdefault(rid, set())
        for req in row.get("requiredRaces") or []:
            try:
                req_id = int(req)
            except (TypeError, ValueError):
                continue
            if req_id <= 0 or req_id == rid:
                continue
            children.setdefault(req_id, set()).add(rid)
            parents.setdefault(rid, set()).add(req_id)
    return (
        {k: sorted(v) for k, v in children.items()},
        {k: sorted(v) for k, v in parents.items()},
    )


def _reachable(start: int, graph: dict[int, list[int]]) -> set[int]:
    found: set[int] = set()
    stack = list(graph.get(start) or [])
    while stack:
        cur = stack.pop()
        if cur in found:
            continue
        found.add(cur)
        stack.extend(graph.get(cur) or [])
    return found


def build_relatives_map(entries: dict[str, dict[str, Any]]) -> dict[int, list[int]]:
    """按官方 pet-evo-config 的 requiredRaces 构造无向进化链族（含自身）。"""
    adj: dict[int, set[int]] = {}
    for key, row in entries.items():
        if not isinstance(row, dict):
            continue
        try:
            rid = int(row.get("raceId") or key)
        except (TypeError, ValueError):
            continue
        if rid <= 0:
            continue
        adj.setdefault(rid, set())
        for req in row.get("requiredRaces") or []:
            try:
                req_id = int(req)
            except (TypeError, ValueError):
                continue
            if req_id <= 0 or req_id == rid:
                continue
            adj.setdefault(rid, set()).add(req_id)
            adj.setdefault(req_id, set()).add(rid)
    out: dict[int, list[int]] = {}
    seen: set[int] = set()
    for start in adj:
        if start in seen:
            continue
        stack = [start]
        comp: set[int] = set()
        while stack:
            cur = stack.pop()
            if cur in comp:
                continue
            comp.add(cur)
            stack.extend(adj.get(cur, ()))
        seen.update(comp)
        ordered = sorted(comp)
        for rid in comp:
            out[rid] = ordered
    return out


def _short_error(value: Any, limit: int = 200) -> str:
    text = " ".join(str(value or "").split())
    return text if len(text) <= limit else text[:limit] + "…"


def normalize_strategy(raw: Any) -> dict[str, Any]:
    """解析 `1036_1` 回包（支持 `{ok, params}` 包装或直接 `params`）。"""
    if not isinstance(raw, dict):
        return {"ok": False, "error": "empty response", "official": None, "players": []}
    resp = raw.get("params") if isinstance(raw.get("params"), dict) else raw
    if raw.get("ok") is False and resp is raw:
        errs = raw.get("errors")
        message = "；".join(str(x) for x in errs) if isinstance(errs, list) else str(errs or raw.get("error") or "query failed")
        return {"ok": False, "error": _short_error(message), "official": None, "players": []}
    if resp.get("__timeout"):
        return {"ok": False, "error": "timeout", "official": None, "players": []}
    if resp.get("__error"):
        return {"ok": False, "error": _short_error(resp.get("__error")), "official": None, "players": []}
    r = resp.get("r")
    if r is not None and str(r) != "1":
        return {"ok": False, "error": f"server r={r}", "official": None, "players": []}

    def parse_lineup(obj: Any, source: str) -> dict[str, Any] | None:
        if not isinstance(obj, dict):
            return None
        ps = str(obj.get("ps") or "").strip()
        cl = obj.get("cl") if isinstance(obj.get("cl"), list) else []
        by_team_id: dict[str, dict[str, Any]] = {}
        for idx, p in enumerate(cl):
            if not isinstance(p, dict):
                continue
            tid = str(p.get("id") or (idx + 1))
            by_team_id[tid] = p
        ps_parts = [x.strip() for x in ps.split("#")] if ps else []
        slots: list[dict[str, Any]] = []
        pets: list[dict[str, Any]] = []
        for i in range(9):
            raw_val = ps_parts[i] if i < len(ps_parts) else "0"
            if not raw_val.isdigit() or int(raw_val) == 0:
                slots.append({"slot": i + 1, "teamPetId": 0, "pet": None})
                continue
            p = by_team_id.get(str(int(raw_val))) or by_team_id.get(raw_val)
            if not p:
                slots.append({"slot": i + 1, "teamPetId": int(raw_val), "pet": None,
                              "error": "ps 引用了 cl 中不存在的 id"})
                continue
            try:
                race_id = int(p.get("r") or p.get("raceId") or 0)
            except (TypeError, ValueError):
                race_id = 0
            pet = {
                "teamPetId": int(p.get("id") or raw_val),
                "raceId": race_id,
                "sid": p.get("s") if p.get("s") is not None else p.get("sid"),
                "name": str(p.get("n") or p.get("name") or ""),
                "level": p.get("lv") if p.get("lv") is not None else p.get("level"),
            }
            slots.append({"slot": i + 1, "teamPetId": pet["teamPetId"], "pet": pet})
            pets.append({"slot": i + 1, **pet})
        return {
            "source": source,
            "id": obj.get("id"),
            "ps": ps,
            "heroSkill": obj.get("hs") if obj.get("hs") is not None else obj.get("heroSkill"),
            "psychicsSkill": obj.get("sp") if obj.get("sp") is not None else obj.get("psychicsSkill"),
            "pcs": obj.get("pcs"),
            "power": obj.get("zdl"),
            "level": obj.get("lv"),
            "slots": slots,
            "pets": pets,
        }

    official = parse_lineup(resp.get("ofl"), "ofl")
    players: list[dict[str, Any]] = []
    fl = resp.get("fl") if isinstance(resp.get("fl"), list) else []
    for idx, item in enumerate(fl):
        if not isinstance(item, dict):
            continue
        formation = item.get("p") if isinstance(item.get("p"), dict) else item
        parsed = parse_lineup(formation, f"fl[{idx}]")
        if parsed:
            parsed["favoriteId"] = item.get("id")
            parsed["favoriteCount"] = item.get("fId") if item.get("fId") is not None else item.get("fid")
            players.append(parsed)
    return {
        "ok": True,
        "official": official,
        "players": players,
        "hasOfficialLineup": bool(official and official.get("pets")),
        "isSolid": bool(resp.get("is")),
    }


def find_newbietraining_nodes(race_id: int, stages: dict[str, list[dict[str, Any]]],
                              state: Any = None) -> list[dict[str, Any]]:
    """查找逐梦之途配置中奖励包含指定 raceId 的节点及当前通关状态。"""
    rid = int(race_id)
    out: list[dict[str, Any]] = []
    cur_map = None
    curpo = None
    curpg = None
    if isinstance(state, dict):
        cur_map = state.get("curm") if state.get("curm") is not None else state.get("currentMap")
        raw_po = state.get("curpo") if isinstance(state.get("curpo"), list) else state.get("currentNodePetOpen")
        raw_pg = state.get("curpg") if isinstance(state.get("curpg"), list) else state.get("currentNodePetGain")
        curpo = raw_po if isinstance(raw_po, list) else None
        curpg = raw_pg if isinstance(raw_pg, list) else None
    for map_key in sorted(stages, key=lambda x: int(x) if x.isdigit() else 0):
        try:
            map_id = int(map_key)
        except ValueError:
            continue
        passed_raw = state.get(f"m{map_id}") if isinstance(state, dict) else None
        passed_flags = passed_raw if isinstance(passed_raw, list) else None
        for node in stages.get(map_key) or []:
            bonus = str(node.get("finishBonus") or "").strip()
            if not bonus:
                continue
            for token in [x.strip() for x in bonus.split("#") if x.strip()]:
                parts = token.split(":")
                if len(parts) < 2 or not str(parts[1]).isdigit() or int(parts[1]) != rid:
                    continue
                kind = parts[0]
                if kind not in ("PetOpen", "PetGain", "PetGainNewHand"):
                    continue
                idx = int(node.get("nodeIndex") or 0) - 1
                node_passed = None
                if passed_flags is not None and 0 <= idx < len(passed_flags):
                    node_passed = bool(passed_flags[idx])
                pet_open_opened = None
                pet_gain_obtained = None
                try:
                    same_map = cur_map is not None and int(cur_map) == map_id
                except (TypeError, ValueError):
                    same_map = False
                if same_map:
                    if curpo is not None and 0 <= idx < len(curpo):
                        pet_open_opened = curpo[idx]
                    if curpg is not None and 0 <= idx < len(curpg):
                        pet_gain_obtained = curpg[idx]
                out.append({
                    "mapId": map_id,
                    "nodeId": node.get("nodeId"),
                    "nodeIndex": node.get("nodeIndex"),
                    "nodeName": str(node.get("name") or ""),
                    "finishBonus": bonus,
                    "rewardKind": kind,
                    "rewardToken": token,
                    "nodePassed": node_passed,
                    "petOpenOpened": pet_open_opened,
                    "petGainObtained": pet_gain_obtained,
                })
    return out


def analyze_strategy(strategy: dict[str, Any], *, owned_pets: list[dict[str, Any]],
                     evo_entries: dict[str, dict[str, Any]],
                     stages: dict[str, list[dict[str, Any]]] | None = None,
                     state: Any = None) -> dict[str, Any]:
    """分析官方攻略阵容：拥有情况、缺失精灵是否可直接新获得/领取、能否映射账号阵型串。"""
    official = strategy.get("official") if isinstance(strategy, dict) else None
    if not isinstance(official, dict) or not isinstance(official.get("slots"), list):
        return {"officialAvailable": False, "missingPets": [], "pets": [], "summary": {
            "totalPets": 0, "ownedCount": 0, "missingCount": 0, "missingDirectClaimCount": 0,
            "availabilityCounts": {},
        }, "accountFormation": None}
    families = build_relatives_map(evo_entries)
    children, parents = build_evo_graphs(evo_entries)
    owned_all: set[int] = set()
    pack_by_race: dict[int, list[dict[str, Any]]] = {}
    usable_by_race: dict[int, list[dict[str, Any]]] = {}
    for p in owned_pets:
        try:
            race = int(p.get("raceId") or 0)
        except (TypeError, ValueError):
            continue
        if race <= 0:
            continue
        owned_all.add(race)
        if p.get("id") is None or int(p.get("summonerId") or 0) > 0:
            continue
        bag = str(p.get("bag") or "")
        if bag in ("pack", "vip"):
            usable_by_race.setdefault(race, []).append(p)
        if bag == "pack":
            pack_by_race.setdefault(race, []).append(p)
    for race, lst in usable_by_race.items():
        lst.sort(key=lambda p: (0 if str(p.get("bag") or "") == "pack" else 1,
                                -int(p.get("power") or p.get("zdl") or 0),
                                -int(p.get("level") or 0), int(p.get("id") or 0)))

    pets_out: list[dict[str, Any]] = []
    missing_pets: list[dict[str, Any]] = []
    for slot_entry in official["slots"]:
        pet = slot_entry.get("pet") if isinstance(slot_entry, dict) else None
        if not isinstance(pet, dict):
            continue
        race = int(pet.get("raceId") or 0)
        family = sorted(set(families.get(race, [race])) | {race})
        owned_family = sorted(owned_all & set(family))
        owned_exact = race in owned_all
        owned_descendants = sorted(owned_all & _reachable(race, children))
        owned_predecessors = sorted(owned_all & _reachable(race, parents))
        pack_cands = pack_by_race.get(race) or []
        usable_cands = usable_by_race.get(race) or []
        vip_cands = [p for p in usable_cands if str(p.get("bag") or "") == "vip"]
        if owned_exact:
            if usable_cands:
                status_row = PET_STATUS.classify_instances(usable_cands)
            else:
                status_row = PET_STATUS.status_result(PET_STATUS.OWNED_NOT_DEPLOYABLE)
        elif owned_family:
            status_row = PET_STATUS.status_result(PET_STATUS.OWNED_RELATIVE_ONLY)
        else:
            status_row = PET_STATUS.status_result(PET_STATUS.NOT_OWNED_EXACT)
        row = {
            "slot": slot_entry.get("slot"),
            "raceId": race,
            "sid": pet.get("sid"),
            "name": pet.get("name"),
            "owned": bool(owned_family),
            "ownedExact": owned_exact,
            "ownedFamilyRaces": owned_family,
            "ownedViaRelatives": [r for r in owned_family if r != race],
            "ownedDescendantRaces": owned_descendants,
            "ownedPredecessorRaces": owned_predecessors,
            "alreadyObtainedEvolved": bool(owned_descendants),
            "packInstanceIds": [int(p["id"]) for p in pack_cands],
            "warehouseInstanceIds": [int(p["id"]) for p in vip_cands],
            "formationUsable": bool(usable_cands),
            "warehouseNeedsRetrieve": status_row["availability"] == PET_STATUS.WAREHOUSE_NEEDS_RETRIEVE,
            "availability": status_row["availability"],
            "availabilityMessage": status_row["availabilityMessage"],
        }
        if owned_family:
            row["status"] = "owned"
            if owned_descendants and not owned_exact:
                row["note"] = (
                    "账号已拥有后续进化形态（"
                    + "、".join(str(x) for x in owned_descendants)
                    + "），说明该形态此前已获得并进化；不可重复直接领取，也不能作为目标形态写入阵型"
                )
            elif not owned_exact and not usable_cands:
                row["note"] = "仅拥有进化链前置/其它形态，需先进化/切换为目标形态后才能写入阵型"
        else:
            row["status"] = "missing"
            evo = evo_entries.get(str(race)) if isinstance(evo_entries, dict) else None
            evo = evo if isinstance(evo, dict) else {}
            try:
                evo_type = int(evo.get("evoType") or 0)
            except (TypeError, ValueError):
                evo_type = 0
            evo_label = str(evo.get("evoTypeLabel") or EVO_TYPE_LABELS.get(evo_type) or "")
            can_direct_new = evo_type in (1, 3) or "新获得" in evo_label
            cmd_evi = int(evo.get("cmdEvoId") or 0)
            required = [int(x) for x in (evo.get("requiredRaces") or []) if str(x).isdigit() and int(x) > 0]
            nodes = find_newbietraining_nodes(race, stages or {}, state)
            open_nodes = [n for n in nodes if n.get("rewardKind") == "PetOpen"]
            node_ready = True
            if open_nodes:
                flags = [n.get("nodePassed") for n in open_nodes]
                node_ready = any(x is True for x in flags) if any(x is not None for x in flags) else None
            open_known = [n.get("petOpenOpened") for n in open_nodes if n.get("petOpenOpened") is not None]
            pet_open_opened = True if any(x is True for x in open_known) else (False if open_known else None)
            already_gained_by_node = any(
                n.get("petGainObtained") is True
                for n in nodes
                if n.get("rewardKind") in ("PetOpen", "PetGain", "PetGainNewHand")
            )
            direct_sources: list[dict[str, Any]] = []
            if can_direct_new and cmd_evi > 0:
                pet_open_ready = bool(
                    not already_gained_by_node
                    and ((pet_open_opened is True) or (pet_open_opened is None and node_ready is True))
                )
                direct_sources.append({
                    "kind": "pet-evo-new",
                    "command": "1022_1",
                    "payloadTemplate": {"pi": -1, "ri": race, "evi": cmd_evi, "ch": 0},
                    "applyHint": f"python3 scripts/aoqi-pet-evo.py --ri {race} --pi -1",
                    "requiresPetOpen": True,
                    "petOpenNodePassed": node_ready,
                    "petOpenOpened": pet_open_opened,
                    "available": pet_open_ready,
                    "note": "官方 evoType 支持直接新获得（pi=-1, ch=0）；需该精灵的 PetOpen 已开启后由用户确认领取",
                })
            for node in nodes:
                if node.get("rewardKind") in ("PetGain", "PetGainNewHand") or (
                        node.get("rewardKind") == "PetOpen" and can_direct_new):
                    ready = node.get("nodePassed")
                    node_available = bool(
                        ready is True
                        and node.get("petGainObtained") is not True
                        and not (node.get("rewardKind") == "PetOpen" and node.get("petOpenOpened") is False)
                    )
                    direct_sources.append({
                        "kind": "newbietraining-node-reward",
                        "mapId": node.get("mapId"),
                        "nodeId": node.get("nodeId"),
                        "nodeIndex": node.get("nodeIndex"),
                        "nodeName": node.get("nodeName"),
                        "rewardKind": node.get("rewardKind"),
                        "rewardToken": node.get("rewardToken"),
                        "nodePassed": ready,
                        "petOpenOpened": node.get("petOpenOpened"),
                        "petGainObtained": node.get("petGainObtained"),
                        "available": node_available,
                        "note": "逐梦之途节点奖励可开启 PetOpen/直接获得；通关并领取 pass-reward 后按提示执行",
                    })
            direct_available = any(src.get("available") for src in direct_sources)
            direct_reward_nodes = [
                n for n in nodes
                if n.get("rewardKind") in ("PetGain", "PetGainNewHand")
                or (n.get("rewardKind") == "PetOpen" and can_direct_new)
            ]
            if direct_available:
                blocked_reason = None
            elif already_gained_by_node:
                blocked_reason = "节点 PetGain 状态显示已获得过（可能已进化为其它形态），不可重复直接新获得"
            elif can_direct_new and pet_open_opened is False and any(n.get("nodePassed") is True for n in open_nodes):
                blocked_reason = "对应节点已通过但通关奖励尚未领取（PetOpen=false），需先执行 1034_2_20 领取节点奖励开启 PetOpen"
            elif can_direct_new and any(n.get("nodePassed") is False for n in direct_reward_nodes):
                blocked_reason = "对应逐梦之途 PetOpen 节点尚未通过，需先通关并领取节点奖励后才会开启直接新获得"
            elif direct_reward_nodes:
                blocked_reason = "逐梦之途节点奖励可直接获得，需先确认对应节点通关与奖励领取状态"
            elif can_direct_new:
                blocked_reason = "官方 evoType 支持直接新获得，但需先在游戏内确认该精灵 PetOpen 面板已开启"
            elif required:
                blocked_reason = "可通过进化链前置形态进化获得（需先取得/补齐前置）"
            else:
                blocked_reason = "官方配置未提供可直接新获得的 PetOpen/奖励来源，需人工核验获取入口"
            row.update({
                "evoType": evo_type,
                "evoTypeLabel": evo_label,
                "cmdEvoId": cmd_evi or None,
                "requiredRaces": required,
                "requiredNames": evo.get("requiredNames") or [],
                "canDirectNewGain": can_direct_new,
                "canDirectGainByReward": bool(direct_reward_nodes),
                "petOpenOpened": pet_open_opened,
                "alreadyObtainedByNode": already_gained_by_node,
                "directClaimAvailable": direct_available,
                "directClaimSources": direct_sources,
                "newbietrainingNodes": nodes,
                "blockedReason": blocked_reason,
            })
            missing_pets.append(row)
        pets_out.append(row)

    ps_parts: list[str] = []
    mapping: list[dict[str, Any]] = []
    move_to_pack: list[dict[str, Any]] = []
    unplaceable_slots: list[dict[str, Any]] = []
    for i in range(9):
        slot_entry = official["slots"][i] if i < len(official["slots"]) else {"pet": None}
        pet = slot_entry.get("pet") if isinstance(slot_entry, dict) else None
        if not isinstance(pet, dict):
            ps_parts.append("0")
            continue
        race = int(pet.get("raceId") or 0)
        cands = usable_by_race.get(race) or []
        if not cands:
            ps_parts.append("0")
            unplaceable_slots.append({"slot": i + 1, "raceId": race, "name": pet.get("name")})
            continue
        chosen = cands[0]
        from_bag = str(chosen.get("bag") or "")
        ps_parts.append(str(int(chosen["id"])))
        rec = {"slot": i + 1, "raceId": race, "name": pet.get("name"),
               "petId": int(chosen["id"]), "petName": chosen.get("name"), "fromBag": from_bag}
        mapping.append(rec)
        if from_bag != "pack":
            move_to_pack.append({k: rec[k] for k in ("slot", "raceId", "name", "petId", "petName")})
    account_formation = {
        "ps": "#".join(ps_parts),
        "valid": not unplaceable_slots and len(mapping) > 0,
        "mapping": mapping,
        "moveToPack": move_to_pack,
        "unplaceableSlots": unplaceable_slots,
    }
    availability_counts: dict[str, int] = {}
    for row in pets_out:
        key = str(row.get("availability") or "")
        availability_counts[key] = availability_counts.get(key, 0) + 1
    return {
        "officialAvailable": True,
        "officialLineupId": official.get("id"),
        "heroSkill": official.get("heroSkill"),
        "psychicsSkill": official.get("psychicsSkill"),
        "pets": pets_out,
        "missingPets": missing_pets,
        "warehouseNeedsRetrievePets": [
            row for row in pets_out if row.get("availability") == PET_STATUS.WAREHOUSE_NEEDS_RETRIEVE
        ],
        "accountFormation": account_formation,
        "summary": {
            "totalPets": len(pets_out),
            "ownedCount": sum(1 for p in pets_out if p.get("owned")),
            "missingCount": len(missing_pets),
            "missingDirectClaimCount": sum(1 for p in missing_pets if p.get("directClaimAvailable")),
            "formationValid": account_formation["valid"],
            "moveToPackCount": len(move_to_pack),
            "availabilityCounts": availability_counts,
        },
    }


def build_claimable_pets_report(state: Any, *, owned_pets: list[dict[str, Any]],
                                evo_entries: dict[str, dict[str, Any]],
                                stages: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    """只读汇总逐梦之途 PetOpen/PetGain 奖励的可领取状态。

    判定口径：
    - 已拥有目标形态 -> owned；已拥有后续进化形态 -> already_obtained_evolved（不可重复领取）；
    - 节点未通过 -> locked；
    - 当前地图用 1034_2_0 的 curpo（PetOpen 是否已开启）与 curpg（PetGain 是否已领取）精确判断：
      curpo=false 表示节点通关奖励 1034_2_20 尚未领取；curpg=true 表示已领取过；
    - 非当前地图缺少 curpo/curpg -> needs_verification，不凭节点通过就宣称可直接领取。
    """
    families = build_relatives_map(evo_entries)
    children, parents = build_evo_graphs(evo_entries)
    owned: set[int] = set()
    for p in owned_pets:
        try:
            race = int(p.get("raceId") or 0)
        except (TypeError, ValueError):
            continue
        if race > 0:
            owned.add(race)
    cur_map = state.get("curm") if isinstance(state, dict) else None
    if cur_map is None and isinstance(state, dict):
        cur_map = state.get("currentMap")
    raw_po = state.get("curpo") if isinstance(state, dict) and isinstance(state.get("curpo"), list) else None
    if raw_po is None and isinstance(state, dict) and isinstance(state.get("currentNodePetOpen"), list):
        raw_po = state.get("currentNodePetOpen")
    raw_pg = state.get("curpg") if isinstance(state, dict) and isinstance(state.get("curpg"), list) else None
    if raw_pg is None and isinstance(state, dict) and isinstance(state.get("currentNodePetGain"), list):
        raw_pg = state.get("currentNodePetGain")
    rewards: list[dict[str, Any]] = []
    for map_key in sorted(stages, key=lambda x: int(x) if str(x).isdigit() else 0):
        try:
            map_id = int(map_key)
        except (TypeError, ValueError):
            continue
        passed_raw = state.get(f"m{map_id}") if isinstance(state, dict) else None
        passed_flags = passed_raw if isinstance(passed_raw, list) else None
        for node in stages.get(map_key) or []:
            bonus = str(node.get("finishBonus") or "").strip()
            if not bonus:
                continue
            idx = int(node.get("nodeIndex") or 0) - 1
            node_passed = None
            if passed_flags is not None and 0 <= idx < len(passed_flags):
                node_passed = bool(passed_flags[idx])
            try:
                same_map = cur_map is not None and int(cur_map) == map_id
            except (TypeError, ValueError):
                same_map = False
            po = raw_po[idx] if same_map and raw_po is not None and 0 <= idx < len(raw_po) else None
            pg = raw_pg[idx] if same_map and raw_pg is not None and 0 <= idx < len(raw_pg) else None
            for token in [x.strip() for x in bonus.split("#") if x.strip()]:
                parts = token.split(":")
                kind = parts[0]
                if kind not in ("PetOpen", "PetGain", "PetGainNewHand"):
                    continue
                if len(parts) < 2 or not str(parts[1]).strip().isdigit():
                    continue
                race = int(parts[1])
                evo = evo_entries.get(str(race)) if isinstance(evo_entries, dict) else None
                evo = evo if isinstance(evo, dict) else {}
                try:
                    evo_type = int(evo.get("evoType") or 0)
                except (TypeError, ValueError):
                    evo_type = 0
                evo_label = str(evo.get("evoTypeLabel") or EVO_TYPE_LABELS.get(evo_type) or "")
                can_direct_new = evo_type in (1, 3) or "新获得" in evo_label
                cmd_evi = int(evo.get("cmdEvoId") or 0) if str(evo.get("cmdEvoId") or "").isdigit() else 0
                required = [int(x) for x in (evo.get("requiredRaces") or []) if str(x).isdigit() and int(x) > 0]
                fam = sorted((set(families.get(race, [race])) | {race}) & owned)
                descendants = sorted(_reachable(race, children) & owned)
                predecessors_owned = sorted(_reachable(race, parents) & owned)
                name = str(evo.get("name") or "")
                status = "manual_review"
                available = False
                reason = None
                action_hint = None
                if race in owned:
                    status = "owned"
                    reason = "账号已拥有目标形态"
                elif descendants:
                    status = "already_obtained_evolved"
                    reason = (
                        "账号已拥有后续进化形态（"
                        + "、".join(str(x) for x in descendants)
                        + "），说明此前已获得并进化，不能重复直接新获得"
                    )
                elif node_passed is not True:
                    status = "locked" if node_passed is False else "node_state_unknown"
                    reason = "对应节点尚未通过" if node_passed is False else "缺少节点通关状态，需查询 1034_2_0"
                elif kind == "PetOpen":
                    if not can_direct_new:
                        if predecessors_owned:
                            status = "evolvable_with_predecessor"
                            reason = "该形态为放入前置进化，已拥有前置形态 " + "、".join(str(x) for x in predecessors_owned)
                            action_hint = (
                                f"python3 scripts/aoqi-pet-evo.py --ri {race} --pi -1"
                                if evo_type in (1, 3) else f"python3 scripts/aoqi-pet-evo.py --ri {race}"
                            )
                        elif required:
                            status = "requires_predecessor"
                            reason = "需要前置形态 " + "、".join(str(x) for x in required) + "，当前未拥有"
                        else:
                            status = "manual_review"
                            reason = "官方配置未提供可直接新获得的来源，需人工核验"
                    elif pg is True:
                        status = "already_gained"
                        reason = "节点 PetGain 状态显示已获得过（curpg=true），不可重复直接新获得"
                    elif po is True:
                        status = "direct_claim_available"
                        available = True
                        action_hint = f"python3 scripts/aoqi-pet-evo.py --ri {race} --pi -1"
                    elif po is False:
                        status = "pass_reward_pending"
                        reason = "节点已通过但通关奖励尚未领取（curpo=false），需先领取节点奖励开启 PetOpen"
                        action_hint = (
                            f"python3 scripts/aoqi-newbietraining.py --op pass-reward --map-id {map_id} "
                            f"--node {node.get('nodeId')} --apply --user-said 领取"
                        )
                    else:
                        status = "needs_verification"
                        reason = "该节点不在当前地图（无 curpo/curpg 状态），需切到对应地图或领取节点奖励后确认"
                else:  # PetGain / PetGainNewHand
                    if pg is True:
                        status = "already_gained"
                        reason = "节点 PetGain 状态显示已领取过（curpg=true）"
                    elif pg is False:
                        status = "direct_claim_available"
                        available = True
                        action_hint = (
                            f"python3 scripts/aoqi-newbietraining.py --op pass-reward --map-id {map_id} "
                            f"--node {node.get('nodeId')} --apply --user-said 领取"
                        )
                    else:
                        status = "needs_verification"
                        reason = "该节点不在当前地图（无 curpg 状态），需切到对应地图确认"
                rewards.append({
                    "mapId": map_id,
                    "nodeId": node.get("nodeId"),
                    "nodeIndex": node.get("nodeIndex"),
                    "nodeName": str(node.get("name") or ""),
                    "rewardKind": kind,
                    "rewardToken": token,
                    "raceId": race,
                    "name": name,
                    "evoType": evo_type,
                    "evoTypeLabel": evo_label,
                    "cmdEvoId": cmd_evi or None,
                    "requiredRaces": required,
                    "ownedExact": race in owned,
                    "ownedFamilyRaces": fam,
                    "ownedDescendantRaces": descendants,
                    "ownedPredecessorRaces": predecessors_owned,
                    "nodePassed": node_passed,
                    "petOpenOpened": po,
                    "petGainObtained": pg,
                    "status": status,
                    "directClaimAvailable": available,
                    "actionHint": action_hint,
                    "blockedReason": reason,
                })
    direct = [x for x in rewards if x.get("directClaimAvailable")]
    status_counts: dict[str, int] = {}
    for x in rewards:
        key = str(x.get("status") or "")
        status_counts[key] = status_counts.get(key, 0) + 1
    return {
        "schema": "aoqi-claimable-pets/1",
        "readOnly": True,
        "currentMap": cur_map,
        "summary": {
            "totalRewards": len(rewards),
            "directClaimableCount": len(direct),
            "statusCounts": status_counts,
        },
        "directClaimablePets": direct,
        "rewards": rewards,
        "note": (
            "只读汇总；directClaimAvailable 仅在节点已通过、当前地图 curpo/curpg 已确认、"
            "未拥有目标或后续进化形态时为 true；非当前地图返回 needs_verification。"
        ),
    }


def build_strategy_doc(raw: Any, *, team_id: int | None = None, owned_pets: list[dict[str, Any]] | None = None,
                       evo_entries: dict[str, dict[str, Any]] | None = None,
                       stages: dict[str, list[dict[str, Any]]] | None = None,
                       state: Any = None) -> dict[str, Any]:
    normalized = normalize_strategy(raw)
    analysis = analyze_strategy(
        normalized,
        owned_pets=owned_pets or [],
        evo_entries=evo_entries if evo_entries is not None else load_evo_entries(),
        stages=stages if stages is not None else load_stages(),
        state=state,
    )
    out = {
        "schema": "aoqi-challenge-strategy/1",
        "ok": bool(normalized.get("ok")),
        "applied": False,
        "command": CMD_STRATEGY,
        "teamId": team_id,
        "queriedAt": dt.datetime.now(dt.timezone.utc).isoformat(),
        "strategy": normalized,
        "analysis": analysis,
        "error": normalized.get("error"),
    }
    if not out["ok"]:
        out["errors"] = [out.get("error") or "查询失败"]
    else:
        out["errors"] = []
    return out


def print_summary(doc: dict[str, Any], out_path: str) -> None:
    analysis = doc.get("analysis") or {}
    summary = analysis.get("summary") or {}
    missing = []
    for p in analysis.get("missingPets") or []:
        missing.append({
            "raceId": p.get("raceId"),
            "name": p.get("name"),
            "directClaimAvailable": p.get("directClaimAvailable"),
            "sources": [
                {k: s.get(k) for k in ("kind", "mapId", "nodeName", "rewardKind", "nodePassed", "applyHint", "note")}
                for s in (p.get("directClaimSources") or [])
            ],
        })
    form = analysis.get("accountFormation") or {}
    summary_out = {
        "ok": doc.get("ok"),
        "applied": False,
        "command": CMD_STRATEGY,
        "teamId": doc.get("teamId"),
        "officialAvailable": analysis.get("officialAvailable"),
        "totalPets": summary.get("totalPets", 0),
        "ownedCount": summary.get("ownedCount", 0),
        "packReadyCount": sum(
            1 for p in (analysis.get("pets") or [])
            if p.get("availability") == PET_STATUS.PACK_READY
        ),
        "warehouseNeedsRetrieveCount": sum(
            1 for p in (analysis.get("pets") or [])
            if p.get("availability") == PET_STATUS.WAREHOUSE_NEEDS_RETRIEVE
        ),
        "warehouseNeedsRetrievePets": [
            {
                "raceId": p.get("raceId"),
                "name": p.get("name"),
                "warehouseInstanceIds": p.get("warehouseInstanceIds") or [],
            }
            for p in (analysis.get("warehouseNeedsRetrievePets") or [])
        ],
        "missingCount": summary.get("missingCount", 0),
        "missingDirectClaimCount": summary.get("missingDirectClaimCount", 0),
        "missingPets": missing,
        "formationValid": form.get("valid"),
        "formationPs": form.get("ps"),
        "moveToPackCount": len(form.get("moveToPack") or []),
        "error": doc.get("error"),
        "errors": doc.get("errors") or [],
        "out": out_path,
    }
    print(json.dumps(summary_out, ensure_ascii=False, indent=1))


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="官方通用挑战攻略 1036_1 只读查询与缺失精灵可获取性判定")
    ap.add_argument("--team-id", type=int, help="攻略所属敌方队伍/关卡 teamId（也可用 --map-id/--node/--level-index 解析）")
    ap.add_argument("--map-id", type=int, help="逐梦之途地图 id")
    ap.add_argument("--node", type=int, help="逐梦之途节点 id（nodeIndex 或 nodeId）")
    ap.add_argument("--level-index", type=int, help="小关序号（1 基）")
    ap.add_argument("--raw", help="离线回放已保存的 1036_1 回包 JSON（不连接游戏）")
    ap.add_argument("--state", help="可选：已保存的 1034_2_0 状态 JSON，用于判断逐梦之途节点是否已通过")
    ap.add_argument("--owned", default=DEFAULT_OWNED, help=f"拥有精灵快照（默认 {DEFAULT_OWNED}）")
    ap.add_argument("--evo-config", default=DEFAULT_EVO_CONFIG, help="官方 pet-evo-config.json 路径")
    ap.add_argument("--stages", default=DEFAULT_STAGES, help="逐梦之途关卡配置 JSON 路径")
    ap.add_argument("--cdp", help="已登录 H5 浏览器的 CDP 地址")
    ap.add_argument("--headless", action="store_true", help="使用保存的账号凭据另起无头浏览器（会顶掉现有会话）")
    ap.add_argument("--chromium", help="Chromium 可执行文件路径")
    ap.add_argument("--wait-ms", type=int, default=8000, help="等待接口回包毫秒数（默认 8000）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}，必须位于仓库外）")
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        stages = load_stages(args.stages)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    team_id = args.team_id
    if team_id is None:
        if args.map_id is None or args.node is None or args.level_index is None:
            raise SystemExit("需要 --team-id，或同时提供 --map-id --node --level-index")
        try:
            team_id = resolve_stage_level_team_id(stages, int(args.map_id), int(args.node), int(args.level_index))
        except ValueError as e:
            raise SystemExit(str(e)) from e
    if int(team_id) <= 0:
        raise SystemExit(f"--team-id 必须为正整数：{team_id}")
    try:
        out_path = assert_outside_repo(args.out)
    except ValueError as e:
        raise SystemExit(str(e)) from e
    state = read_json(args.state) if args.state else None
    try:
        owned_pets = load_owned_pets(args.owned)
        evo_entries = load_evo_entries(args.evo_config)
    except Exception as e:
        raise SystemExit(f"读取本地配置/快照失败：{e}") from e
    if args.raw:
        raw = read_json(args.raw)
    else:
        try:
            api = load_api_module()
            client = api.AQLibClient(
                cdp=args.cdp, headless=bool(args.headless),
                chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"),
                startup_timeout=60, settle_sec=0,
            )
            with client:
                raw = client.eval(build_query_js(int(team_id), args.wait_ms))
        except Exception as e:
            raw = {"ok": False, "errors": [f"{type(e).__name__}: {e}"], "params": None}
    doc = build_strategy_doc(
        raw, team_id=int(team_id), owned_pets=owned_pets, evo_entries=evo_entries,
        stages=stages, state=state,
    )
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    WRITE_UTILS.atomic_write_json(out_path, doc, indent=1)
    print_summary(doc, out_path)
    return 0 if doc.get("ok") else 2


if __name__ == "__main__":
    raise SystemExit(main())