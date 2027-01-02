"""逐梦之途敌方战报反推有效面板与起始生命对齐核心。

从 `aoqi/newbie/newbietraining_fallback.py` 的模型 battle_start 修正、战报观测反推与
`align_enemy_panel_life_with_battle_start` 迁出，回退入口保留同名再导出。
"""
from __future__ import annotations

import json
import os
from typing import Any

from aoqi.core import write_utils as WRITE_UTILS
from aoqi.newbie.newbietraining_errors import FallbackError
from sim._sim_bootstrap import ensure_sim_path

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SIM_DIR = os.path.join(REPO, "sim")

_MODEL_NAME_MAP = None
_REPLAY_GATE = None


def _load_replay_gate():
    global _REPLAY_GATE
    if _REPLAY_GATE is None:
        ensure_sim_path()
        import replay_gate as replay_gate_mod
        _REPLAY_GATE = replay_gate_mod
    return _REPLAY_GATE


def build_model_name_map() -> dict[str, str]:
    """模型名 → sid；同名多形态优先非「敌方版本」的唯一模型，否则视为歧义不猜测。"""
    global _MODEL_NAME_MAP
    if _MODEL_NAME_MAP is not None:
        return _MODEL_NAME_MAP
    groups: dict[str, list[tuple[str, bool]]] = {}
    models_dir = os.path.join(SIM_DIR, "models")
    for fn in os.listdir(models_dir):
        if not fn.endswith(".json"):
            continue
        try:
            with open(os.path.join(models_dir, fn), encoding="utf-8") as fh:
                md = json.load(fh)
        except Exception:
            continue
        if not isinstance(md, dict):
            continue
        name = str(md.get("name") or "")
        sid = str(md.get("sid") or fn[:-5])
        if not name:
            continue
        is_enemy = str(md.get("notes") or "").startswith("敌方版本")
        groups.setdefault(name, []).append((sid, is_enemy))
    names: dict[str, str] = {}
    for name, items in groups.items():
        unique = sorted({sid for sid, _ in items})
        if len(unique) == 1:
            names[name] = unique[0]
            continue
        own_like = sorted({sid for sid, is_enemy in items if not is_enemy})
        if len(own_like) == 1:
            names[name] = own_like[0]
    _MODEL_NAME_MAP = names
    return names


def observe_first_actions(br: dict[str, Any] | None) -> dict[int, dict[Any, dict[str, Any]]]:
    """按服务端主行动序列取每个队伍单位首次出手的类型（普攻/超杀）。

    额外出手/通灵连击/伴随单位的首次动作不代表主行动开场气势；仅取主行动。
    用于识别「初始气势 < 100 但首次主行动是超杀」的关卡初始回气储备。
    """
    out: dict[int, dict[Any, dict[str, Any]]] = {0: {}, 1: {}}
    if not isinstance(br, dict):
        return out
    for action in _load_replay_gate().extract_main_actions(br):
        side = 0 if action.get("side") == "A" else 1
        uid = action.get("uid")
        if uid is None or uid in out[side]:
            continue
        out[side][uid] = {"kind": action.get("kind"), "pr": action.get("pr")}
    return out


def _model_battle_start_dealt_bonus(model: dict[str, Any]) -> tuple[float, list[str]]:
    """模型在战斗开始无条件获得的增伤（mod_dealt self/team），用于伤害反推修正。"""
    bonus = 0.0
    sources: list[str] = []
    for tr in model.get("triggers") or []:
        if not isinstance(tr, dict) or tr.get("on") != "battle_start":
            continue
        if tr.get("cond"):
            continue
        for op in tr.get("do") or []:
            if not isinstance(op, dict) or op.get("op") != "mod_dealt":
                continue
            if op.get("who") not in ("self", "team"):
                continue
            try:
                v = float(op.get("v") or 0.0)
            except (TypeError, ValueError):
                continue
            if v:
                bonus += v
                sources.append(f"battle_start:{op.get('who')}:{v:g}")
    return bonus, sources


def _model_battle_start_mods_by_scope(model: dict[str, Any], kind: str) -> tuple[float, float]:
    """返回模型 battle_start 无条件触发的 (team 合计, self 合计) mod_dealt / mod_taken 值。"""
    team = 0.0
    self_v = 0.0
    for tr in model.get("triggers") or []:
        if not isinstance(tr, dict) or tr.get("on") != "battle_start" or tr.get("cond"):
            continue
        for op in tr.get("do") or []:
            if not isinstance(op, dict) or op.get("op") != kind:
                continue
            who = op.get("who")
            if who not in ("self", "team"):
                continue
            try:
                v = float(op.get("v") or 0.0)
            except (TypeError, ValueError):
                continue
            if who == "team":
                team += v
            else:
                self_v += v
    return team, self_v


def _stage_enemy_stat_add(stage: dict[str, Any]) -> float:
    rule = stage.get("rule") if isinstance(stage.get("rule"), dict) else {}
    lc = rule.get("lingchu_lunhui") if isinstance(rule.get("lingchu_lunhui"), dict) else {}
    try:
        return float(lc.get("enemy_stat_add") or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _stage_enemy_taken_mod(stage: dict[str, Any]) -> float:
    rule = stage.get("rule") if isinstance(stage.get("rule"), dict) else {}
    lc = rule.get("lingchu_lunhui") if isinstance(rule.get("lingchu_lunhui"), dict) else {}
    try:
        return float(lc.get("enemy_taken_mod") or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _load_model_json(sid: str | None) -> dict[str, Any] | None:
    if not sid:
        return None
    path = os.path.join(SIM_DIR, "models", f"{sid}.json")
    if not os.path.exists(path):
        return None
    try:
        return WRITE_UTILS.load_json_object(path, label=f"精灵模型 {sid}")
    except ValueError as exc:
        raise FallbackError(str(exc)) from exc


def _numeric_stat_panel(path: str | None) -> dict[str, dict[str, float]]:
    if not path or not os.path.exists(path):
        return {}
    try:
        data = WRITE_UTILS.load_json_object(path, label="己方数值面板")
    except ValueError as exc:
        raise FallbackError(str(exc)) from exc
    out: dict[str, dict[str, float]] = {}
    for sid, row in data.items():
        if not isinstance(row, dict):
            raise FallbackError(f"己方数值面板 {sid} 必须是对象：{path}")
        stats: dict[str, float] = {}
        for key, value in row.items():
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise FallbackError(f"己方数值面板 {sid}.{key} 必须是数值：{path}")
            stats[str(key)] = float(value)
        out[str(sid)] = stats
    return out


def build_own_chance_map(
    effects: dict[str, Any] | None,
    stargods: dict[str, Any] | None,
    affix_id: int | None = 0,
) -> dict[str, dict[str, float]]:
    """按引擎口径汇总己方星神/效果/百变阵的 chance，用于从战报结果反推敌方概率下界。"""
    ensure_sim_path()
    from affix import get_affix  # type: ignore
    from stargod import star_god_effects  # type: ignore

    out: dict[str, dict[str, float]] = {}
    for sid in set(effects or {}) | set(stargods or {}):
        ch: dict[str, float] = {}
        sg = star_god_effects((stargods or {}).get(sid))
        for k, v in (sg.get("chance") or {}).items():
            ch[str(k)] = round(ch.get(str(k), 0.0) + float(v), 6)
        eff = (effects or {}).get(sid) if isinstance((effects or {}).get(sid), dict) else {}
        for k, v in (eff.get("chance") or {}).items():
            try:
                ch[str(k)] = round(ch.get(str(k), 0.0) + float(v), 6)
            except (TypeError, ValueError):
                continue
        affix = get_affix(affix_id)
        for k, v in (affix.get("chance") or {}).items():
            ch[str(k)] = round(ch.get(str(k), 0.0) + float(v), 6)
        if ch:
            out[str(sid)] = ch
    return out


def infer_enemy_build_from_battle_log(
    stage: dict[str, Any],
    log_obs: dict[str, Any],
    own_obs: dict[str, Any] | None,
    log_br: dict[str, Any] | None,
    own_panel_file: str | None = None,
    allow_single_sample: bool = False,
    own_chance: dict[str, dict[str, float]] | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """从服务端战斗日志反推敌方有效面板，替代官方推荐/满配假设。

    只写入有观测证据的字段：
    - 生命：由 ``extract_enemy_observations`` 的 ``maxHp`` 经 battle_start 反推后已在
      ``enemy_panel.life`` 对齐；
    - 物防/魔防：己方攻击敌方时，按引擎伤害公式
      ``raw = max(0, atk - def) * mult + 0.05 * atk`` 反解，取多命中位数；
    - 物攻/魔攻：敌方攻击己方时，按同一公式反解，取多命中位数。
    反解前按属性克制、暴击 2 倍、格挡 0.5 倍修正，并扣除攻击方模型在 battle_start
    无条件获得的 mod_dealt 增伤（self/team）；目标被击杀导致的实际伤害截断
    不能作为精确样本，但敌方击杀己方时的伤害可作为攻击力下界写入
    ``min_pa/min_ma``（引擎取其与模型/面板攻击的较大值）。免疫、未命中和非正样本不纳入。
    样本不足或分离不出技能附加效果时不写字段，列入 ``unmodeled``；不猜测星神/星轨/
    元魂配置，也不按属性率补未观测属性。
    """
    if not isinstance(log_br, dict) or not isinstance(log_obs, dict) or not log_obs.get("found"):
        return stage, []
    try:
        ensure_sim_path()
        from engine import STAT_KEYS, elem_mult  # type: ignore
    except Exception:
        return stage, []
    out = json.loads(json.dumps(stage, ensure_ascii=False))
    panels = out.setdefault("enemy_panel", {})
    panel_file_map = _numeric_stat_panel(own_panel_file)
    name_map = build_model_name_map()
    if not isinstance(own_obs, dict):
        own_obs = {}

    enemy_entries = [e for e in (out.get("enemy") or []) if isinstance(e, dict)]
    enemy_by_id: dict[Any, dict[str, Any]] = {}
    for u in log_obs.get("units") or []:
        if not isinstance(u, dict) or u.get("teamPetId") is None:
            continue
        race = str(u.get("raceId")) if u.get("raceId") is not None else ""
        cell = u.get("cell")
        candidates = [e for e in enemy_entries
                      if str(e.get("sid")) and (e.get("raceId") is not None
                      and str(e.get("raceId")) == race)]
        exact = [e for e in candidates if cell is not None and int(e.get("cell", -1)) == int(cell)]
        entry = (exact or candidates or [e for e in enemy_entries
                 if str(e.get("sid")) == race])[0] if candidates or any(
                 str(e.get("sid")) == race for e in enemy_entries) else None
        if entry is None:
            continue
        sid = str(entry.get("sid"))
        md = _load_model_json(sid)
        if md is None:
            continue
        enemy_by_id[u["teamPetId"]] = {
            "sid": sid, "model": md, "attr": md.get("attr") or "",
            "stats": md.get("stats") if isinstance(md.get("stats"), dict) else {},
        }

    # battle_start 团队/自身增减伤：校准反推必须与引擎实际生效的 mod 一致，否则敌方面板会重复计算。
    unique_enemy_models: dict[str, dict[str, Any]] = {}
    for info in enemy_by_id.values():
        unique_enemy_models.setdefault(str(info.get("sid")), info["model"])
    team_dealt_start = 0.0
    team_taken_start = 0.0
    self_dealt_start: dict[str, float] = {}
    self_taken_start: dict[str, float] = {}
    for sid_key, model in unique_enemy_models.items():
        td, sd = _model_battle_start_mods_by_scope(model, "mod_dealt")
        tt, st = _model_battle_start_mods_by_scope(model, "mod_taken")
        team_dealt_start += td
        team_taken_start += tt
        self_dealt_start[sid_key] = sd
        self_taken_start[sid_key] = st
    stage_add = _stage_enemy_stat_add(out)
    stage_taken = _stage_enemy_taken_mod(out)

    own_by_id: dict[Any, dict[str, Any]] = {}
    for u in own_obs.get("units") or []:
        if not isinstance(u, dict) or u.get("teamPetId") is None:
            continue
        sid = name_map.get(str(u.get("name") or ""))
        md = _load_model_json(sid)
        panel = panel_file_map.get(str(sid)) if sid else None
        if not sid or md is None or not panel:
            continue
        own_by_id[u["teamPetId"]] = {
            "sid": str(sid), "model": md, "attr": md.get("attr") or "",
            "stats": panel, "chance": (own_chance or {}).get(str(sid)) or {},
        }

    def skill_spec(model: dict[str, Any], si: Any) -> dict[str, Any] | None:
        key = "super" if str(si).startswith("2") else "normal"
        sk = model.get(key)
        if not isinstance(sk, dict):
            return None
        use = sk.get("use")
        mult = float(sk.get("mult") or 0.0)
        if use not in ("pa", "ma") or mult <= 0:
            return None
        return {"use": use, "mult": mult}

    def damage_of(target: dict[str, Any]) -> tuple[float, bool]:
        tn = target.get("tn") if isinstance(target.get("tn"), dict) else {}
        try:
            hp_loss = max(0.0, -float(tn.get("att_hps") or 0.0))
            shield_loss = max(0.0, -float(tn.get("att_shps") or 0.0))
            remain = tn.get("ahp")
            lethal = remain is not None and float(remain) <= 0.0
            return hp_loss + shield_loss, lethal
        except (TypeError, ValueError):
            return 0.0, False

    samples: dict[str, dict[str, list[float]]] = {}
    lower_samples: dict[str, dict[str, list[float]]] = {}
    outcomes: dict[str, dict[str, dict[str, int]]] = {}
    rejected: dict[str, dict[str, int]] = {}
    chance_bounds: dict[str, dict[str, float]] = {}
    attacker_bonus_by_sid: dict[str, tuple[float, list[str]]] = {}

    def _valid_value(value: float) -> bool:
        return value > 0.0 and value == value and value not in (float("inf"), float("-inf"))

    def add_sample(sid: str, stat: str, value: float, *, adopted_stat: str) -> None:
        if not _valid_value(value):
            rejected.setdefault(sid, {})[stat] = rejected.setdefault(sid, {}).get(stat, 0) + 1
            return
        samples.setdefault(sid, {}).setdefault(stat, []).append(float(value))
        _ = adopted_stat

    def add_lower_bound(sid: str, stat: str, value: float) -> None:
        if not _valid_value(value):
            rejected.setdefault(sid, {})[stat] = rejected.setdefault(sid, {}).get(stat, 0) + 1
            return
        lower_samples.setdefault(sid, {}).setdefault(stat, []).append(float(value))

    for seg in log_br.get("fr") or []:
        if not isinstance(seg, dict):
            continue
        for action in seg.get("rl") or []:
            if not isinstance(action, dict) or action.get("si") is None:
                continue
            cti = action.get("cti")
            cci = action.get("cci")
            targets = action.get("trl")
            if cti not in (0, 1) or cci is None or not isinstance(targets, list):
                continue
            if cti == 0:
                attacker = own_by_id.get(cci)
                if not attacker:
                    continue
                sk = skill_spec(attacker["model"], action.get("si"))
                if not sk:
                    continue
                atk = float(attacker["stats"].get(sk["use"], 0.0) or 0.0)
                if atk <= 0.0:
                    continue
                att_bonus, _att_src = _model_battle_start_dealt_bonus(attacker["model"])
                att_factor = max(0.05, 1.0 + att_bonus)
                for target in targets:
                    if not isinstance(target, dict) or target.get("tti") != 1:
                        continue
                    defender = enemy_by_id.get(target.get("tci"))
                    if not defender:
                        continue
                    sid = defender["sid"]
                    out_row = outcomes.setdefault(sid, {}).setdefault("taken", {"hits": 0, "crits": 0, "blocks": 0, "misses": 0})
                    if target.get("ishit") is False:
                        out_row["misses"] += 1
                        continue
                    if target.get("isIm"):
                        continue
                    out_row["hits"] += 1
                    if target.get("iscr"):
                        out_row["crits"] += 1
                    if target.get("isbl"):
                        out_row["blocks"] += 1
                    own_ch = attacker["chance"]
                    if not target.get("iscr") and own_ch.get("crit_rate"):
                        need = round(float(own_ch["crit_rate"]) + 0.01, 4)
                        row = chance_bounds.setdefault(sid, {})
                        row["anti_crit_rate"] = max(float(row.get("anti_crit_rate", 0.0)), need)
                    if target.get("isbl") and own_ch.get("pierce_rate"):
                        need = round(float(own_ch["pierce_rate"]) + 0.01, 4)
                        row = chance_bounds.setdefault(sid, {})
                        row["block_rate"] = max(float(row.get("block_rate", 0.0)), need)
                    dmg, lethal = damage_of(target)
                    if dmg <= 0.0 or lethal:
                        # 己方击杀敌方属于伤害截断，不能反推敌方防御
                        continue
                    k = float(elem_mult(attacker["attr"], defender["attr"]))
                    if target.get("iscr"):
                        k *= 2.0
                    # 服务端 isbl 是格挡标记（本次伤害减半）；护盾吸收另见 att_shps/shp，不是 isbl。
                    if target.get("isbl"):
                        k *= 0.5
                    if k <= 0.0:
                        continue
                    taken_factor = max(0.4, 1.0 + stage_taken + team_taken_start
                                       + self_taken_start.get(str(sid), 0.0))
                    raw = dmg / (k * att_factor * taken_factor)
                    stat = "pd" if sk["use"] == "pa" else "md"
                    # raw = (atk - def) * mult + 0.05 * atk；反解的是含关卡加成的有效防御，需减 stage_add 回填基础面板
                    implied = atk - (raw - 0.05 * atk) / sk["mult"] - stage_add
                    add_sample(sid, stat, implied, adopted_stat=stat)
            else:
                attacker = enemy_by_id.get(cci)
                if not attacker:
                    continue
                sk = skill_spec(attacker["model"], action.get("si"))
                if not sk:
                    continue
                att_bonus_self, att_src = _model_battle_start_dealt_bonus(attacker["model"])
                # _model_battle_start_dealt_bonus 已含本模型的 team 项；改按全队 team 光环 + 自身 self 项统一计算。
                t_dealt, s_dealt = _model_battle_start_mods_by_scope(attacker["model"], "mod_dealt")
                att_bonus = team_dealt_start + self_dealt_start.get(str(attacker["sid"]), 0.0)
                att_src = list(att_src)
                if team_dealt_start:
                    att_src.append(f"enemy_team_start:{team_dealt_start:g}")
                attacker_bonus_by_sid[attacker["sid"]] = (att_bonus, att_src)
                att_factor = max(0.05, 1.0 + att_bonus)
                for target in targets:
                    if not isinstance(target, dict) or target.get("tti") != 0:
                        continue
                    defender = own_by_id.get(target.get("tci"))
                    if not defender:
                        continue
                    sid = attacker["sid"]
                    out_row = outcomes.setdefault(sid, {}).setdefault("dealt", {"hits": 0, "crits": 0, "blocks": 0, "misses": 0})
                    if target.get("ishit") is False:
                        out_row["misses"] += 1
                        continue
                    if target.get("isIm"):
                        continue
                    out_row["hits"] += 1
                    if target.get("iscr"):
                        out_row["crits"] += 1
                    if target.get("isbl"):
                        out_row["blocks"] += 1
                    def_ch = defender["chance"]
                    if def_ch.get("dodge_rate"):
                        need = round(float(def_ch["dodge_rate"]) + 0.01, 4)
                        row = chance_bounds.setdefault(sid, {})
                        row["hit_rate"] = max(float(row.get("hit_rate", 0.0)), need)
                    if target.get("iscr") and def_ch.get("anti_crit_rate"):
                        need = round(float(def_ch["anti_crit_rate"]) + 0.01, 4)
                        row = chance_bounds.setdefault(sid, {})
                        row["crit_rate"] = max(float(row.get("crit_rate", 0.0)), need)
                    dmg, lethal = damage_of(target)
                    if dmg <= 0.0:
                        continue
                    k = float(elem_mult(attacker["attr"], defender["attr"]))
                    if target.get("iscr"):
                        k *= 2.0
                    if target.get("isbl"):
                        k *= 0.5
                    if k <= 0.0:
                        continue
                    raw = dmg / (k * att_factor)
                    dfn = float(defender["stats"].get("pd" if sk["use"] == "pa" else "md", 0.0) or 0.0)
                    stat = "pa" if sk["use"] == "pa" else "ma"
                    # raw = (atk - dfn) * mult + 0.05 * atk；反解有效攻击后减去关卡加回填基础面板
                    implied = (raw + sk["mult"] * dfn) / (sk["mult"] + 0.05) - stage_add
                    if lethal:
                        # 击杀时日志 att_hps 是至少打出的生命损失，反推值只作攻击力下界
                        add_lower_bound(sid, stat, implied)
                    else:
                        add_sample(sid, stat, implied, adopted_stat=stat)

    first_actions = observe_first_actions(log_br)
    obs_by_id = {u.get("teamPetId"): u for u in log_obs.get("units") or []
                 if isinstance(u, dict) and u.get("teamPetId") is not None}
    inference_units: dict[str, Any] = {}
    diffs: list[dict[str, Any]] = []
    for team_pet_id, info in enemy_by_id.items():
        sid = info["sid"]
        obs = obs_by_id.get(team_pet_id) or {}
        panel = panels.get(sid) if isinstance(panels.get(sid), dict) else {}
        fields: dict[str, Any] = {}
        unit_samples = samples.get(sid) or {}
        adopted_any = False
        for stat in ("pa", "pd", "ma", "md"):
            vals = unit_samples.get(stat) or []
            if len(vals) >= 3:
                value = float(sorted(vals)[len(vals) // 2]) if len(vals) % 2 else (
                    sum(sorted(vals)[len(vals) // 2 - 1:len(vals) // 2 + 1]) / 2.0)
                method = "damage_inversion_median"
            elif len(vals) == 2 and min(vals) > 0 and max(vals) / min(vals) <= 1.35:
                value = sum(vals) / 2.0
                method = "damage_inversion_mean_2"
            elif allow_single_sample and len(vals) == 1:
                value = float(vals[0])
                method = "damage_inversion_single_sample"
            else:
                continue
            if value <= 0:
                continue
            value_int = int(round(value))
            detail = {
                "value": value_int,
                "samples": len(vals),
                "min": int(round(min(vals))),
                "max": int(round(max(vals))),
                "method": method,
                "adopted": stat not in panel,
            }
            if sid in attacker_bonus_by_sid and attacker_bonus_by_sid[sid][0]:
                detail["attackerDealtBonus"] = round(attacker_bonus_by_sid[sid][0], 4)
                detail["attackerBonusSources"] = attacker_bonus_by_sid[sid][1]
            fields[stat] = detail
            if stat in panel:
                continue
            panel[stat] = value_int
            adopted_any = True
            diffs.append({
                "sid": sid, "field": f"enemy_panel.{stat}", "value": value_int,
                "sampleCount": len(vals), "source": f"server_br 伤害反推{method}",
            })
        for stat in ("pa", "ma"):
            vals = (lower_samples.get(sid) or {}).get(stat) or []
            if not vals:
                continue
            lb = int(round(max(vals)))
            if lb <= 0:
                continue
            key = f"min_{stat}"
            old_lb = panel.get(key)
            detail = {
                "value": lb, "samples": len(vals),
                "min": int(round(min(vals))), "max": lb,
                "method": "damage_inversion_lethal_lower_bound",
                "adopted": True, "lowerBound": True,
            }
            if sid in attacker_bonus_by_sid and attacker_bonus_by_sid[sid][0]:
                detail["attackerDealtBonus"] = round(attacker_bonus_by_sid[sid][0], 4)
                detail["attackerBonusSources"] = attacker_bonus_by_sid[sid][1]
            fields[key] = detail
            if old_lb is None or float(old_lb) != float(lb):
                panel[key] = lb
                adopted_any = True
                diffs.append({
                    "sid": sid, "field": f"enemy_panel.{key}", "value": lb,
                    "sampleCount": len(vals),
                    "source": "server_br 致死伤害反推攻击力下界",
                })
        out_row = outcomes.get(sid) or {}
        chance_row = chance_bounds.get(sid) or {}
        if chance_row:
            target_chance = out.setdefault("enemy_chance", {}).setdefault(sid, {})
            for key, value in sorted(chance_row.items()):
                rounded = round(float(value), 4)
                fields[f"chance.{key}"] = {
                    "value": rounded,
                    "samples": sum(int((out_row.get(side) or {}).get("hits", 0)) for side in ("dealt", "taken")),
                    "method": "battle_log_outcome_lower_bound",
                    "adopted": True,
                    "lowerBound": True,
                }
                if target_chance.get(key) != rounded:
                    diffs.append({
                        "sid": sid, "field": f"enemy_chance.{key}", "value": rounded,
                        "source": "server_br 命中/暴击/格挡结果下界",
                    })
                    target_chance[key] = rounded
            adopted_any = True
        if "life" in panel:
            fields["life"] = {
                "value": panel.get("life"), "samples": 1,
                "method": "server_maxHp_battle_start_inverse",
                "adopted": True,
                "observedMaxHp": obs.get("maxHp"),
            }
        if "speed" in panel:
            fields["speed"] = {"value": panel.get("speed"), "samples": 1,
                               "method": "stage.enemy_panel", "adopted": True}
        unmodeled: list[str] = []
        for stat in STAT_KEYS:
            if stat in panel:
                continue
            if stat == "speed":
                unmodeled.append("speed: 服务端战报无速度字段，主行动按站位轮转，保留模型基础值")
            elif stat in ("pa", "pd", "ma", "md"):
                n = len(unit_samples.get(stat) or [])
                lb = panel.get(f"min_{stat}") if stat in ("pa", "ma") else None
                if lb is not None:
                    unmodeled.append(f"{stat}: 仅有致死伤害下界 min_{stat}={lb}，缺少非致死精确样本（n={n}）")
                else:
                    unmodeled.append(f"{stat}: 战斗日志伤害反推有效样本不足（n={n}）")
            else:
                unmodeled.append(f"{stat}: 未观测到可反推数据，保留模型基础值")
        if chance_row:
            rest = sorted(set(("hit_rate", "dodge_rate", "crit_rate", "anti_crit_rate",
                               "pierce_rate", "block_rate")) - set(chance_row))
            unmodeled.append(
                "概率属性精确值未知；按日志命中/暴击/格挡结果写入下界 "
                + ", ".join(f"{k}={round(float(v), 4)}" for k, v in sorted(chance_row.items()))
                + (f"；其余未观测概率保留模型基础值：{','.join(rest)}" if rest else "")
            )
        elif out_row:
            unmodeled.append(
                "概率属性（暴击/格挡/命中/闪避/破击）未取得可反推样本：日志样本 "
                + ", ".join(f"{k} hits={v.get('hits', 0)}, crits={v.get('crits', 0)}, blocks={v.get('blocks', 0)}, misses={v.get('misses', 0)}"
                            for k, v in sorted(out_row.items()))
                + "，受技能必暴/必格挡/必中影响，不能与养成概率分离"
            )
        else:
            unmodeled.append("概率属性（暴击/格挡/命中/闪避/破击）未取得可反推样本：无有效出手/受击样本")
        fa = (first_actions.get(1) or {}).get(team_pet_id)
        fields_note = "battle_log_damage_inversion"
        status = ("battle_log_inferred" if (adopted_any or any(
            f.get("adopted") and f.get("method", "").startswith("damage_inversion")
            for f in fields.values())) else ("observed_panel" if panel else "unobserved"))
        inference_units[sid] = {
            "status": status,
            "source": fields_note if status == "battle_log_inferred" else "stage.enemy_panel",
            "fields": fields,
            "evidence": {
                "battleId": log_obs.get("battleId"),
                "maxHp": obs.get("maxHp"),
                "vigour": obs.get("vigour"),
                "firstAction": fa.get("kind") if isinstance(fa, dict) else None,
                "modelStats": info["stats"],
            },
            "observed": {
                "outcomes": out_row,
                "rejectedSamples": rejected.get(sid) or {},
            },
            "unmodeled": unmodeled,
        }
        # 清掉已删除的旧官方模式字段，避免审计里继续出现假设口径。
    if "enemy_stargod_mode" in out:
        before = out.pop("enemy_stargod_mode")
        diffs.append({
            "sid": None, "field": "enemy_stargod_mode", "before": before, "after": None,
            "source": "删除官方推荐/满配假设",
        })
    out["enemy_inference"] = {
        "schema": "aoqi-enemy-inference/1",
        "source": "battle_log",
        "battleId": log_obs.get("battleId"),
        "formula": "raw = max(0, atk - def) * mult + 0.05 * atk; 反推前按属性克制/暴击/格挡修正; 概率字段按日志结果反推下界",
        "units": inference_units,
    }
    if diffs:
        out.setdefault("calibrationDiffs", []).extend(diffs)
    return out, diffs


def align_enemy_panel_life_with_battle_start(
    stage: dict[str, Any],
    log_obs: dict[str, Any],
    enemy_units: list[dict[str, Any]],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """按引擎 battle_start 后 max_hp 对齐日志观测值。

    服务端 br 的 maxHp 已包含进场属性光环（如英雄技+50000）以及模型自带的
    生命上限倍率；直接把 maxHp 当 enemy_panel.life 会让引擎再乘一次倍率/再加一次
    光环。这里用同一引擎探测单位对 panel.life 的线性响应，反推出真正的前面板值。
    """
    if not isinstance(log_obs, dict) or not log_obs.get("found"):
        return stage, []
    try:
        ensure_sim_path()
        from engine import Battle, load_rules  # type: ignore
        rules = load_rules()
    except Exception:
        return stage, []
    out = json.loads(json.dumps(stage, ensure_ascii=False))
    panel = out.setdefault("enemy_panel", {})
    obs_by_race = {str(u.get("raceId")): u for u in log_obs.get("units") or []
                   if isinstance(u, dict) and u.get("raceId") is not None}
    obs_by_name = {str(u.get("name") or ""): u for u in log_obs.get("units") or []
                   if isinstance(u, dict) and u.get("name")}
    try:
        enemy = [(int(e["cell"]), str(e["sid"])) for e in out.get("enemy") or []]
        if not enemy:
            return stage, []
    except Exception:
        return stage, []

    targets: dict[str, float] = {}
    for cell, sid in enemy:
        unit_spec = next((x for x in enemy_units if str(x.get("sid")) == sid), None)
        if unit_spec is None:
            continue
        obs = None
        if unit_spec.get("raceId") is not None:
            obs = obs_by_race.get(str(unit_spec["raceId"]))
        if obs is None and unit_spec.get("name"):
            obs = obs_by_name.get(str(unit_spec["name"]))
        if obs is None or obs.get("maxHp") is None:
            continue
        try:
            targets[sid] = float(obs["maxHp"])
        except (TypeError, ValueError):
            continue
    if not targets:
        return stage, []

    def measure(st: dict[str, Any]) -> dict[str, float]:
        b = Battle(rules, st, [], enemy, max_rounds=1, seed=1, policy="column")
        b._assign_dragon_lord_authority()
        b._fire_battle_start()
        return {str(u.sid): float(u.max_hp) for u in b.units if u.side == "B"}

    before_life = {sid: panel.get(sid, {}).get("life") for sid in targets
                   if isinstance(panel.get(sid), dict)}
    for _ in range(4):
        cur_pred = measure(out)
        probe = json.loads(json.dumps(out, ensure_ascii=False))
        probe_panel = probe.setdefault("enemy_panel", {})
        delta_life = 100000.0
        for sid in targets:
            if isinstance(probe_panel.get(sid), dict) and probe_panel[sid].get("life") is not None:
                probe_panel[sid]["life"] = float(probe_panel[sid]["life"]) + delta_life
        probe_pred = measure(probe)
        changed = False
        for sid, actual in targets.items():
            if sid not in cur_pred or sid not in probe_pred:
                continue
            if not isinstance(panel.get(sid), dict) or panel[sid].get("life") is None:
                continue
            cur_life = float(panel[sid]["life"])
            if abs(cur_pred[sid] - actual) <= max(1.0, actual * 0.0005):
                continue
            slope = (probe_pred[sid] - cur_pred[sid]) / delta_life
            if slope <= 1e-9:
                continue
            new_life = cur_life + (actual - cur_pred[sid]) / slope
            if new_life <= 0:
                continue
            new_int = int(round(new_life))
            if new_int != int(cur_life):
                panel[sid]["life"] = new_int
                changed = True
        if not changed:
            break
    diffs: list[dict[str, Any]] = []
    for sid, actual in targets.items():
        old = before_life.get(sid)
        cur = panel.get(sid, {}).get("life")
        if old is not None and cur is not None and int(old) != int(cur):
            diffs.append({
                "sid": sid, "field": "enemy_panel.life",
                "before": old, "after": cur,
                "source": "server_br.or.team[1] maxHp 经引擎 battle_start 线性反推前面板",
            })
    if diffs:
        out.setdefault("calibrationDiffs", []).extend(diffs)
    return out, diffs
