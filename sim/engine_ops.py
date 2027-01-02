# -*- coding: utf-8 -*-
"""战斗条件判定、目标解析与操作符执行 mixin（从 engine.py 拆出，Battle 门面保持兼容）。"""
from __future__ import annotations

import copy
from typing import Optional

from engine_types import STAT_KEYS, Unit, counter_attr


class BattleOpsMixin:
    def _cond_ok(self, cond: Optional[dict], unit: Unit, ctx: dict) -> bool:
        if not cond:
            return True
        if "round_le" in cond and self.round > cond["round_le"]:
            return False
        if "round_ge" in cond and self.round < cond["round_ge"]:
            return False
        if "round_eq" in cond and self.round != int(cond["round_eq"]):
            return False
        if "has_shield" in cond and (unit.shield > 0) != cond["has_shield"]:
            return False
        if "alive" in cond and unit.alive != cond["alive"]:
            return False
        if "mult_gte" in cond and ctx.get("mult", 0.0) < cond["mult_gte"]:
            return False
        if "mult_le" in cond and ctx.get("mult", 0.0) > cond["mult_le"]:
            return False
        if "crit" in cond and bool(ctx.get("crit")) != bool(cond["crit"]):
            return False
        if "any_transmigrate_round_eq" in cond:
            if int(self._trans_counts.get(self.round, 0)) != int(cond["any_transmigrate_round_eq"]):
                return False
        if "any_transmigrate_round_gte" in cond:
            if int(self._trans_counts.get(self.round, 0)) < int(cond["any_transmigrate_round_gte"]):
                return False
        if "hp_below" in cond and unit.hp > unit.max_hp * cond["hp_below"]:
            return False
        if "flag_unset" in cond and unit.flags.get(cond["flag_unset"]):
            return False
        if "target_flag_unset" in cond:
            t = ctx.get("target")
            if t is None or t.flags.get(cond["target_flag_unset"], 0) > 0:
                return False
        if "flag_pos" in cond and unit.flags.get(cond["flag_pos"], 0) <= 0:
            return False
        if "eff_gte_base_pct" in cond:
            # 当前生命值 + 灵盾值 ≥ 基础生命值上限 × pct
            if unit.hp + unit.shield + 1e-6 < unit.base_life * float(cond["eff_gte_base_pct"]):
                return False
        if "eff_lt_base_pct" in cond:
            if unit.hp + unit.shield + 1e-6 >= unit.base_life * float(cond["eff_lt_base_pct"]):
                return False
        if "actor_not_self" in cond:
            actor = ctx.get("actor")
            if actor is None or actor.uid == unit.uid:
                return False
        if "actor_flag_pos" in cond:
            actor = ctx.get("actor")
            if actor is None or actor.flags.get(cond["actor_flag_pos"], 0) <= 0:
                return False
        if "actor_role_in" in cond:
            actor = ctx.get("actor")
            roles = cond["actor_role_in"]
            roles = [roles] if isinstance(roles, str) else list(roles)
            if actor is None or not any(r in actor.role for r in roles):
                return False
        if "actor_flag_pos" in cond:
            actor = ctx.get("actor")
            if actor is None or actor.flags.get(cond["actor_flag_pos"], 0) <= 0:
                return False
        if "defender_flag_pos" in cond:
            d = ctx.get("defender")
            if d is None or d.flags.get(cond["defender_flag_pos"], 0) <= 0:
                return False
        if "attacker_flag_pos" in cond:
            att = ctx.get("attacker")
            if att is None or att.flags.get(cond["attacker_flag_pos"], 0) <= 0:
                return False
        if "attacker_flag" in cond:
            att = ctx.get("attacker")
            if att is None or att.flags.get(cond["attacker_flag"], 0) <= 0:
                return False
        if "stage_mode" in cond:
            if cond["stage_mode"] not in (self.stage.get("modes") or []):
                return False
        if "target_flag_pos" in cond:
            t = ctx.get("target")
            if t is None or t.flags.get(cond["target_flag_pos"], 0) <= 0:
                return False
        if "dead_flag_pos" in cond:
            d = ctx.get("dead")
            if d is None or d.flags.get(cond["dead_flag_pos"], 0) <= 0:
                return False
        if "killer_flag_pos" in cond:
            k = ctx.get("killer")
            if k is None or k.flags.get(cond["killer_flag_pos"], 0) <= 0:
                return False
        if "defender_sid_in" in cond:
            d = ctx.get("defender")
            want = cond["defender_sid_in"]
            want = [want] if isinstance(want, str) else list(want)
            if d is None or d.sid not in want:
                return False
        if "defender_hp_below" in cond:
            d = ctx.get("defender")
            if d is None or d.hp > d.max_hp * float(cond["defender_hp_below"]):
                return False
        if "defender_role_in" in cond:
            d = ctx.get("defender")
            if d is None or not any(r in d.role for r in cond["defender_role_in"]):
                return False
        if "defender_role_not_in" in cond:
            d = ctx.get("defender")
            if d is not None and any(r in d.role for r in cond["defender_role_not_in"]):
                return False
        if "defender_has_focus" in cond:
            d = ctx.get("defender")
            has = d is not None and d.focus_until is not None and self.round <= d.focus_until
            if has != bool(cond["defender_has_focus"]):
                return False
        if "consumed_soul_gte" in cond:
            if int(ctx.get("consumed", 0)) < int(cond["consumed_soul_gte"]):
                return False
        if "transformed" in cond and unit.transformed != cond["transformed"]:
            return False
        if "kind" in cond and ctx.get("kind") != cond["kind"]:
            return False
        if "elem_le" in cond and ctx.get("elem", 1.0) > cond["elem_le"]:
            return False
        if "elem_gte" in cond and ctx.get("elem", 1.0) < cond["elem_gte"]:
            return False
        if "hp_gte_v" in cond and unit.hp < cond["hp_gte_v"]:
            return False
        if "hp_lt_v" in cond and unit.hp >= cond["hp_lt_v"]:
            return False
        if "flag_gte" in cond:
            pairs = cond["flag_gte"]
            if pairs and isinstance(pairs[0], str):
                pairs = [pairs]
            for name, v in pairs:
                if unit.flags.get(name, 0) < v:
                    return False
        if "team_attr_kinds_gte" in cond:
            if len({x.attr for x in self.by_side[unit.side]}) < cond["team_attr_kinds_gte"]:
                return False
        if "team_same_attr_others_gte" in cond:
            n = sum(1 for x in self.by_side[unit.side]
                    if x.uid != unit.uid and x.attr == unit.attr)
            if n < cond["team_same_attr_others_gte"]:
                return False
        if "team_has_sid" in cond:
            want = cond["team_has_sid"]
            if isinstance(want, str):
                want = [want]
            if not any(x.sid in want for x in self.by_side[unit.side]):
                return False
        if "col" in cond and unit.cell % 3 != cond["col"]:
            return False
        if "col_in" in cond and unit.cell % 3 not in cond["col_in"]:
            return False
        if "target_lingchu_negative" in cond:
            t = ctx.get("target")
            neg = bool(t is not None and (
                t.dots or t.heal_decay or t.stun > 0
                or t.flags.get("灵力枷锁", 0) > 0
                or t.flags.get("超杀封印", 0) > 0
                or any(k == "taken" and v > 0 for k, v, _ in t.mods)))
            if neg != bool(cond["target_lingchu_negative"]):
                return False
        if "target_role_in" in cond:
            t = ctx.get("target")
            if t is None or not any(r in t.role for r in cond["target_role_in"]):
                return False
        if "target_role_not_in" in cond:
            t = ctx.get("target")
            if t is not None and any(r in t.role for r in cond["target_role_not_in"]):
                return False
        if "col_ne" in cond and unit.cell % 3 == cond["col_ne"]:
            return False
        if "target_dead" in cond:
            t = ctx.get("target")
            dead = t is not None and not t.alive
            if bool(cond["target_dead"]) != dead:
                return False
        if "any_ally_dead" in cond:
            has = any(not x.alive for x in self.by_side[unit.side])
            if has != bool(cond["any_ally_dead"]):
                return False
        if "no_ally_focus" in cond and cond["no_ally_focus"]:
            if any(a.alive and a.focus_until is not None and self.round <= a.focus_until
                   for a in self.by_side[unit.side]):
                return False
        if "row_speed_gt" in cond and cond["row_speed_gt"]:
            r = unit.cell // 3
            foe_side = "B" if unit.side == "A" else "A"
            mine = sum(x.st["speed"] for x in self.by_side[unit.side]
                       if x.alive and x.cell // 3 == r)
            theirs = sum(x.st["speed"] for x in self.by_side[foe_side]
                         if x.alive and x.cell // 3 == r)
            if not (mine > theirs):
                return False
        if "team_role_count_gte" in cond:
            role, nr = cond["team_role_count_gte"]
            if sum(1 for x in self.by_side[unit.side] if role in x.role) < int(nr):
                return False
        if "team_role_counts_gte" in cond:
            for role, nr in cond["team_role_counts_gte"]:
                if sum(1 for x in self.by_side[unit.side] if role in x.role) < int(nr):
                    return False
        if "team_roles_count_gte" in cond:
            roles, nr = cond["team_roles_count_gte"]
            roles = [roles] if isinstance(roles, str) else list(roles)
            if sum(1 for x in self.by_side[unit.side]
                   if any(r in x.role for r in roles)) < int(nr):
                return False
        if "hp_loss_zero" in cond:
            if (float(ctx.get("hp_loss", 0.0)) == 0.0) != bool(cond["hp_loss_zero"]):
                return False
        if "team_attr_count_gte" in cond:
            attrs, n = cond["team_attr_count_gte"]
            if sum(1 for x in self.by_side[unit.side] if x.alive and x.attr in attrs) < int(n):
                return False
        if "first_power_gt" in cond:
            mine = min((x for x in self.by_side[unit.side] if x.alive), key=lambda x: x.cell, default=None)
            other = "B" if unit.side == "A" else "A"
            theirs = min((x for x in self.by_side[other] if x.alive), key=lambda x: x.cell, default=None)
            if mine is not None and theirs is not None:
                if (mine.power > theirs.power) != bool(cond["first_power_gt"]):
                    return False
        if "hp_gte_pct" in cond and unit.hp < unit.max_hp * float(cond["hp_gte_pct"]):
            return False
        if "row_attr_kinds_gte" in cond:
            r = unit.cell // 3
            attrs = {x.attr for x in self.units if x.alive and x.cell // 3 == r}
            if len(attrs) < int(cond["row_attr_kinds_gte"]):
                return False
        if "enemy_dead_max" in cond or "enemy_dead_min" in cond:
            other = "B" if unit.side == "A" else "A"
            nd = sum(1 for x in self.by_side[other] if not x.alive)
            if "enemy_dead_max" in cond and nd > int(cond["enemy_dead_max"]):
                return False
            if "enemy_dead_min" in cond and nd < int(cond["enemy_dead_min"]):
                return False
        if "team_full" in cond:
            full = sum(1 for x in self.by_side[unit.side] if x.alive) >= 9
            if full != bool(cond["team_full"]):
                return False
        if "round_mult_of" in cond:
            if self.round % int(cond["round_mult_of"]) != 0:
                return False
        if "targets_count_gte" in cond:
            ts = ctx.get("targets") or []
            if len(ts) < int(cond["targets_count_gte"]):
                return False
        if "stunned_same_row" in cond:
            st = ctx.get("stunned")
            if st is not None:
                same = st.cell // 3 == unit.cell // 3
                if same != bool(cond["stunned_same_row"]):
                    return False
            elif cond["stunned_same_row"]:
                return False
        if "dead_ally_count_gte" in cond:
            nd = sum(1 for x in self.by_side[unit.side] if not x.alive)
            if nd < int(cond["dead_ally_count_gte"]):
                return False
        if "ally_alive_lt_enemy" in cond:
            other = "B" if unit.side == "A" else "A"
            mine = sum(1 for x in self.by_side[unit.side] if x.alive)
            theirs = sum(1 for x in self.by_side[other] if x.alive)
            if (mine < theirs) != bool(cond["ally_alive_lt_enemy"]):
                return False
        if "target_row_count_gte" in cond:
            t = ctx.get("target")
            if t is None:
                return False
            if sum(1 for x in self.foes(unit) if x.cell // 3 == t.cell // 3) < int(cond["target_row_count_gte"]):
                return False
        if "enemy_same_row_empty" in cond:
            empty = not any(x.cell // 3 == unit.cell // 3 for x in self.foes(unit))
            if empty != bool(cond["enemy_same_row_empty"]):
                return False
        if "enemy_same_row_count_gte" in cond:
            r = unit.cell // 3
            if sum(1 for x in self.foes(unit) if x.cell // 3 == r) < int(cond["enemy_same_row_count_gte"]):
                return False
        if "enemy_stunned_count_gte" in cond:
            if sum(1 for x in self.foes(unit) if x.stun > 0) < int(cond["enemy_stunned_count_gte"]):
                return False
        if "enemy_stunned_max" in cond:
            if sum(1 for x in self.foes(unit) if x.stun > 0) > int(cond["enemy_stunned_max"]):
                return False
        if "team_base_role_kinds_gte" in cond:
            base_roles = {"神攻", "神平衡", "神速度", "神盾"}
            if len({x.role for x in self.by_side[unit.side] if x.role in base_roles}) < int(cond["team_base_role_kinds_gte"]):
                return False
        if "hp_full" in cond:
            if (unit.hp >= unit.max_hp - 1e-6) != bool(cond["hp_full"]):
                return False
        if "self_stunned" in cond:
            if (unit.stun > 0) != bool(cond["self_stunned"]):
                return False
        if "target_has_dot" in cond:
            t = ctx.get("target")
            has = bool(t is not None and t.dots)
            if has != bool(cond["target_has_dot"]):
                return False
        if "any_target_has_shield" in cond:
            ts = ctx.get("targets")
            if ts is None:
                ts = [ctx["target"]] if ctx.get("target") is not None else []
            has = any(t.shield > 0 for t in ts)
            if has != bool(cond["any_target_has_shield"]):
                return False
        if "super_count_eq" in cond:
            if unit.used.get(f"_supers:{self.round}", 0) != int(cond["super_count_eq"]):
                return False
        if "super_count_gte" in cond:
            if unit.used.get(f"_supers:{self.round}", 0) < int(cond["super_count_gte"]):
                return False
        if "team_tag_count_gte" in cond:
            tag, nt = cond["team_tag_count_gte"]
            if sum(1 for x in self.by_side[unit.side]
                   if tag in x.spec.get("tags", [])) < int(nt):
                return False
        if "team_tag_back_n" in cond:
            tag, nb = cond["team_tag_back_n"]
            al = sorted([x for x in self.by_side[unit.side]
                         if x.alive and tag in x.spec.get("tags", [])],
                        key=lambda x: -x.cell)[:int(nb)]
            if unit.uid not in {x.uid for x in al}:
                return False
        if "team_role_count_lte" in cond:
            role, nr = cond["team_role_count_lte"]
            if sum(1 for x in self.by_side[unit.side] if role in x.role) > int(nr):
                return False
        if "team_act_count_eq" in cond:
            if self.act_count.get(unit.side, 0) != int(cond["team_act_count_eq"]):
                return False
        if "own_act_count_eq" in cond:
            if int(unit.used.get(f"_acts:{self.round}", 0)) != int(cond["own_act_count_eq"]):
                return False
        if "own_act_count_gte" in cond:
            if int(unit.used.get(f"_acts:{self.round}", 0)) < int(cond["own_act_count_gte"]):
                return False
        if "own_act_count_lte" in cond:
            if int(unit.used.get(f"_acts:{self.round}", 0)) > int(cond["own_act_count_lte"]):
                return False
        if "all_flagholders_dead" in cond:
            name = cond["all_flagholders_dead"]
            holders = [x for x in self.by_side[unit.side] if x.flags.get(name, 0) > 0]
            if not (bool(holders) and all(not x.alive for x in holders)):
                return False
        if "not_all_flagholders_dead" in cond:
            name = cond["not_all_flagholders_dead"]
            holders = [x for x in self.by_side[unit.side] if x.flags.get(name, 0) > 0]
            if bool(holders) and all(not x.alive for x in holders):
                return False
        if "immune_gt" in cond:
            if unit.immune <= int(cond["immune_gt"]):
                return False
        if "defender_immune_eq" in cond:
            d = ctx.get("defender")
            if d is None or d.immune != int(cond["defender_immune_eq"]):
                return False
        if "defender_flag_unset" in cond:
            d = ctx.get("defender")
            if d is not None and d.flags.get(cond["defender_flag_unset"]):
                return False
        if "acted_via_link" in cond:
            # 本次（当前大回合）的这次出手是由[连携]触发的
            if (unit.used.get("_link_turn_round") == self.round) != bool(cond["acted_via_link"]):
                return False
        if "has_ally_named" in cond:
            names = cond["has_ally_named"]
            names = [names] if isinstance(names, str) else list(names)
            if not any(x.alive and any(w in x.name for w in names) for x in self.by_side[unit.side]):
                return False
        if "ally_named_absent" in cond:
            names = cond["ally_named_absent"]
            names = [names] if isinstance(names, str) else list(names)
            if any(x.alive and any(w in x.name for w in names) for x in self.by_side[unit.side]):
                return False
        if "flag_lte" in cond:
            pairs = cond["flag_lte"]
            if pairs and isinstance(pairs[0], str):
                pairs = [pairs]
            for name, v in pairs:
                if unit.flags.get(name, 0) > v:
                    return False
        if "target_power_gte_self_plus" in cond:
            t = ctx.get("target") or ctx.get("defender")
            if t is None or t.power < unit.power + int(cond["target_power_gte_self_plus"]):
                return False
        if "team_role_count_gt" in cond:
            ra, rb = cond["team_role_count_gt"]
            ca = sum(1 for x in self.by_side[unit.side] if ra in x.role)
            cb = sum(1 for x in self.by_side[unit.side] if rb in x.role)
            if not (ca > cb):
                return False
        if "team_role_count_le_other" in cond:
            ra, rb = cond["team_role_count_le_other"]
            ca = sum(1 for x in self.by_side[unit.side] if ra in x.role)
            cb = sum(1 for x in self.by_side[unit.side] if rb in x.role)
            if not (ca <= cb):
                return False
        # ---- 有副作用的次数限制条件放最后：前面的纯条件都通过才计数 ----
        if "per_round_actor_max" in cond:
            name, n = cond["per_round_actor_max"]
            actor = ctx.get("actor")
            key = f"prma:{name}:{self.round}:{actor.uid if actor is not None else '-'}"
            if unit.used.get(key, 0) >= int(n):
                return False
            unit.used[key] = unit.used.get(key, 0) + 1
        if "per_round_max" in cond:
            name, n = cond["per_round_max"]
            k = f"prm:{name}:{self.round}"
            if unit.used.get(k, 0) >= n:
                return False
            unit.used[k] = unit.used.get(k, 0) + 1
        if "once_per_round" in cond:
            d = ctx.get("defender")
            key = f"pr:{cond['once_per_round']}:{self.round}:{d.uid if d is not None else '-'}"
            if unit.used.get(key):
                return False
            unit.used[key] = 1
        if "once" in cond:
            key = "once:" + cond["once"]
            if unit.used.get(key):
                return False
            unit.used[key] = 1
        return True

    def _resolve_who(self, who: str, unit: Unit, ctx: dict, op: Optional[dict] = None) -> list[Unit]:
        n = int((op or {}).get("n", 1))
        if who == "self":
            return [unit] if unit.alive else []
        if who == "team":
            return self.allies(unit)
        if who == "target":
            t = ctx.get("target")
            return [t] if t is not None and t.alive else []
        if who == "attacker":
            a = ctx.get("attacker")
            return [a] if a is not None and a.alive else []
        if who == "defender":
            d = ctx.get("defender")
            return [d] if d is not None and d.alive else []
        if who == "actor":
            a = ctx.get("actor")
            return [a] if a is not None and a.alive else []
        if who == "lowest_ally":
            al = sorted(self.allies(unit), key=lambda x: (x.hp_frac(), x.cell))
            return al[:n]
        if who == "top_hp_ally":
            al = sorted(self.allies(unit), key=lambda x: (-x.max_hp, x.cell))
            return al[:n]
        if who == "lowest_ally_same_col":
            al = [x for x in self.allies(unit) if x.cell % 3 == unit.cell % 3]
            al.sort(key=lambda x: (x.hp_frac(), x.cell))
            return al[:n]
        if who == "ally_sid":
            return [x for x in self.allies(unit) if x.sid == str((op or {}).get("sid", ""))]
        if who == "ally_last":
            al = sorted(self.allies(unit), key=lambda x: -x.cell)
            return al[:n]
        if who == "team_attr":
            attrs = (op or {}).get("attrs") or []
            xs = [x for x in self.allies(unit) if x.attr in attrs]
            return xs[:n] if (op or {}).get("n") is not None else xs
        if who == "allies_same_sid":
            return [x for x in self.allies(unit) if x.sid == unit.sid]
        if who == "next_role_ally":
            role = (op or {}).get("role", "神攻")
            al = [x for x in self.allies(unit) if x.uid != unit.uid and role in x.role]
            al.sort(key=lambda x: (x.acted_round == self.round, -x.st["speed"], x.cell))
            return al[:n]
        if who == "next_attr_ally":
            al = [x for x in self.allies(unit) if x.uid != unit.uid and x.attr == unit.attr]
            al.sort(key=lambda x: (x.acted_round == self.round, -x.st["speed"], x.cell))
            return al[:n]
        if who == "next_attr_in_ally":
            attrs = (op or {}).get("attrs") or []
            attrs = [attrs] if isinstance(attrs, str) else list(attrs)
            al = [x for x in self.allies(unit) if x.uid != unit.uid and x.attr in attrs]
            al.sort(key=lambda x: (x.acted_round == self.round, -x.st["speed"], x.cell))
            return al[:n]
        if who == "top_hp_enemy":
            foes = sorted(self.foes(unit), key=lambda x: (-x.max_hp, x.cell))
            return foes[:n]
        if who == "enemy_first":
            fs = sorted(self.foes(unit), key=lambda x: x.cell)
            return fs[:n]
        if who == "enemy_prefer_unstunned":
            fs = sorted(self.foes(unit), key=lambda x: (0 if x.stun == 0 else 1, x.cell))
            return fs[:n]
        if who == "stunned_enemies":
            return [x for x in self.foes(unit) if x.stun > 0][:n]
        if who == "lowest_hp_enemy":
            foes = sorted(self.foes(unit), key=lambda x: (x.hp, x.cell))
            return foes[:n]
        if who == "same_row_top_hp_ally":
            al = [x for x in self.allies(unit) if x.cell // 3 == unit.cell // 3]
            al.sort(key=lambda x: (-x.max_hp, x.cell))
            return al[:n]
        if who == "ally_sid_any":
            sids = [str(x) for x in ((op or {}).get("sids") or [])]
            al = [x for x in self.allies(unit) if x.sid in sids]
            al.sort(key=lambda x: x.cell)
            return al[:n] if (op or {}).get("n") is not None else al
        if who == "lowest_row_ally":
            al = [x for x in self.allies(unit)
                  if x.uid != unit.uid and x.cell // 3 == unit.cell // 3]
            al.sort(key=lambda x: (x.hp_frac(), x.cell))
            return al[:n]
        if who == "target_row":
            t = ctx.get("target")
            if t is None:
                return []
            row = sorted([x for x in self.foes(unit) if x.cell // 3 == t.cell // 3],
                         key=lambda x: x.cell)
            if t in row:
                row.remove(t)
                row.insert(0, t)
            if (op or {}).get("n") is not None:
                return row[:n]
            return row
        if who == "enemy_same_row_ends":
            row = [x for x in self.foes(unit) if x.cell // 3 == unit.cell // 3]
            if not row:
                return []
            row.sort(key=lambda x: x.cell)
            ends = [row[0]]
            if row[-1].uid != row[0].uid:
                ends.append(row[-1])
            return ends
        if who == "row_ally_front":
            attrs = op.get("attrs") if op else None
            role = op.get("role") if op else None
            al = [x for x in self.allies(unit)
                  if x.uid != unit.uid and x.cell // 3 == unit.cell // 3
                  and (not attrs or x.attr in attrs)
                  and (not role or role in x.role)]
            al.sort(key=lambda x: x.cell)
            return al[:n]
        if who == "enemy_front_each_row":
            out = []
            for r in range(3):
                row = [x for x in self.foes(unit) if x.cell // 3 == r]
                if row:
                    out.append(min(row, key=lambda x: x.cell))
            return out
        if who == "clone_target":
            tgt_uid = unit.used.get("_clone_target_uid")
            if tgt_uid is None:
                return []
            return [x for x in self.units if x.uid == tgt_uid and x.alive]
        if who == "enemy_same_cell":
            for x in self.units:
                if x.side != unit.side and x.cell == unit.cell and x.alive:
                    return [x]
            return []
        if who == "enemy_team":
            return self.foes(unit)
        if who == "enemy_soulmaster":
            sm = self._soul_master("B" if unit.side == "A" else "A")
            return [sm] if sm and sm.alive else []
        if who == "top_power_ally":
            al = sorted(self.allies(unit), key=lambda x: (-x.power, x.cell))
            return al[:n]
        if who == "team_tag":
            tag = (op or {}).get("tag", "")
            al = [x for x in self.allies(unit) if tag in x.spec.get("tags", [])]
            if (op or {}).get("order") == "back":
                al.sort(key=lambda x: -x.cell)
            else:
                al.sort(key=lambda x: x.cell)
            return al if (op or {}).get("n") is None else al[:n]
        if who == "team_role":
            role = (op or {}).get("role", "")
            al = [x for x in self.allies(unit) if role in x.role]
            if (op or {}).get("order") == "back":
                al.sort(key=lambda x: -x.cell)
            else:
                al.sort(key=lambda x: x.cell)
            return al if (op or {}).get("n") is None else al[:n]
        if who == "team_flag":
            fname = (op or {}).get("flag", "")
            al = [x for x in self.allies(unit) if x.flags.get(fname, 0) > 0]
            if (op or {}).get("order") == "back":
                al.sort(key=lambda x: -x.cell)
            else:
                al.sort(key=lambda x: x.cell)
            return al if (op or {}).get("n") is None else al[:n]
        if who == "team_flag_min":
            fname = (op or {}).get("flag", "")
            by = (op or {}).get("by_flag", "")
            al = [x for x in self.allies(unit) if x.flags.get(fname, 0) > 0]
            al.sort(key=lambda x: (x.flags.get(by, 0), x.cell))
            return al[:n]
        if who == "enemy_top_power_role_priority":
            roles = (op or {}).get("roles") or []
            fs = self.foes(unit)
            for role in roles:
                in_role = [x for x in fs if role in x.role]
                if in_role:
                    in_role.sort(key=lambda x: (-x.power, x.cell))
                    return in_role[:n]
            fs = sorted(fs, key=lambda x: (-x.power, x.cell))
            return fs[:n]
        if who == "enemy_front_same_row":
            row = [x for x in self.foes(unit) if x.cell // 3 == unit.cell // 3]
            row.sort(key=lambda x: x.cell)
            return row[:1]
        if who == "ally_same_row_or_col":
            return [x for x in self.allies(unit)
                    if x.cell // 3 == unit.cell // 3 or x.cell % 3 == unit.cell % 3]
        if who == "target_row_top_atk":
            t = ctx.get("target")
            if t is None:
                return []
            row = [x for x in self.foes(unit) if x.cell // 3 == t.cell // 3]
            row.sort(key=lambda x: (-x.top_atk(), x.cell))
            return row[:n]
        if who == "lowest_power_enemy":
            fs = sorted(self.foes(unit), key=lambda x: (x.power, x.cell))
            return fs[:n]
        if who == "same_col_ally":
            return [x for x in self.allies(unit) if x.cell % 3 == unit.cell % 3]
        if who == "top_power_role_ally":
            role = (op or {}).get("role", "")
            al = [x for x in self.allies(unit) if role in x.role]
            al.sort(key=lambda x: (-x.power, x.cell))
            return al[:n]
        if who == "adjacent_ally":
            al = [x for x in self.allies(unit) if x.uid != unit.uid]
            front = [x for x in al if x.cell == unit.cell - 3]
            if front:
                return front[:n]
            ur, uc = divmod(unit.cell, 3)
            near = [x for x in al if abs(x.cell // 3 - ur) + abs(x.cell % 3 - uc) == 1]
            near.sort(key=lambda x: x.cell)
            return near[:n]
        if who == "team_named":
            names = (op or {}).get("names") or ((op or {}).get("names_str") or [])
            names = [names] if isinstance(names, str) else list(names)
            return [x for x in self.allies(unit) if any(w in x.name for w in names)]
        if who == "ally_named":
            names = (op or {}).get("names") or []
            names = [names] if isinstance(names, str) else list(names)
            return [x for x in self.allies(unit) if any(w in x.name for w in names)]
        if who == "ally_named_any":
            names = (op or {}).get("names") or []
            names = [names] if isinstance(names, str) else list(names)
            return [x for x in self.by_side[unit.side] if any(w in x.name for w in names)]
        if who == "front_ally_each_row":
            out = []
            for r in range(3):
                row = [x for x in self.allies(unit) if x.cell // 3 == r]
                if row:
                    out.append(min(row, key=lambda x: x.cell))
            return out
        if who == "targets_last":
            ts = [t for t in (ctx.get("targets") or []) if t.alive]
            ts.sort(key=lambda x: -x.cell)
            return ts[:n]
        if who == "targets":
            return [t for t in (ctx.get("targets") or []) if t.alive]
        if who == "next_enemy":
            fs = [x for x in self.foes(unit) if x.acted_round != self.round]
            if not fs:
                fs = self.foes(unit)
            fs.sort(key=lambda x: (-x.st["speed"], x.cell))
            return fs[:n]
        if who == "enemy_same_row_top_atk":
            row = [x for x in self.foes(unit) if x.cell // 3 == unit.cell // 3]
            row.sort(key=lambda x: (-x.top_atk(), x.cell))
            return row[:n]
        if who == "last4_balance_ally":
            # 站位最后的 4 位神平衡精灵（不含自己）
            al = [x for x in self.allies(unit)
                  if x.role == "神平衡" and x.uid != unit.uid]
            al.sort(key=lambda x: -x.cell)
            return al[:4]
        if who == "team_back":
            # 站位最后的 n 位存活友军（含自己；用于无气势条时近似「气势最高且站位最后」）
            al = sorted(self.allies(unit), key=lambda x: -x.cell)
            return al[:n]
        if who == "target_row_lowest_life":
            # 与当前目标同横排、生命上限最低的 n 位存活敌阵精灵
            t = ctx.get("target")
            if t is None:
                return []
            row = [x for x in self.foes(unit) if x.cell // 3 == t.cell // 3]
            row.sort(key=lambda x: (x.max_hp, x.cell))
            return row[:n]
        if who == "team_col":
            # 己阵指定纵列（col=0 即各横排首位所在的第 1 纵列）
            c = int((op or {}).get("col", 0))
            return [x for x in self.allies(unit) if x.cell % 3 == c]
        if who == "top_hp_dead_ally":
            # 己阵阵亡精灵中生命上限最高的 n 位；契约伴随单位不进入普通复活目标
            al = [x for x in self.by_side[unit.side]
                  if not x.alive and x.uid not in self.contract_uids]
            al.sort(key=lambda x: (-x.max_hp, x.cell))
            return al[:n]
        if who == "enemy_top_eff":
            fs = sorted(self.foes(unit), key=lambda x: (-x.eff(), x.cell))
            return fs[:n]
        if who == "front_tag_without_flag":
            tag = (op or {}).get("tag")
            flag = (op or {}).get("flag")
            al = [x for x in self.allies(unit)
                  if x.uid != unit.uid
                  and tag in x.spec.get("tags", []) and x.flags.get(flag, 0) <= 0]
            al.sort(key=lambda x: -x.cell if unit.side == "A" else x.cell)
            return al[:n]
        if who == "front_each_row_team":
            # 各横排首位 = 每个纵列最靠前（y 最小）的存活单位；A/B 均以 y=0 为前排。
            out = []
            for col in range(3):
                colu = [x for x in self.allies(unit) if x.cell % 3 == col]
                if colu:
                    out.append(min(colu, key=lambda x: x.cell))
            return out
        if who == "front_each_row_foes":
            out = []
            for r in range(3):
                row = [x for x in self.foes(unit) if x.cell // 3 == r]
                if row:
                    out.append(min(row, key=lambda x: x.cell) if unit.side == "A"
                               else max(row, key=lambda x: x.cell))
            return out
        raise ValueError(f"unknown who: {who}")

    def _op_clone_enemy_row_front(self, unit: Unit) -> None:
        """以撒天命技3：进战克隆敌阵同横排最前1位，克隆体落在己阵最靠前空位。

        面板沿用克隆发起者（以撒）当前六维（含关卡面板覆盖），模型/技能沿用被克隆对象；
        克隆体获得[造物之力]：受击后以自身双攻最大值 50% 对克隆对象造成毁灭伤害。
        同时上阵多位以撒仅极限战力最高者执行克隆。
        """
        if unit.used.get("_clone_uid") is not None:
            return
        same = [x for x in self.by_side[unit.side] if x.alive and x.sid == unit.sid]
        if any(x.power > unit.power for x in same):
            return
        opp = "A" if unit.side == "B" else "B"
        target = self._row_front_unit(opp, unit.cell // 3)
        if target is None:
            return
        occupied = {x.cell for x in self.by_side[unit.side]}
        cell = next((c for c in range(9) if c not in occupied), None)
        if cell is None:
            return
        clone = self._make_unit(unit.side, cell, target.sid)
        clone.st = dict(unit.st)
        clone.base_life = clone.st["life"]
        clone.hp = clone.st["life"]
        clone.name = unit.name
        clone.spec = copy.deepcopy(target.spec)
        clone.spec.setdefault("triggers", []).append({
            "on": "after_damaged",
            "cond": {"flag_pos": "造物之力"},
            "do": [{"op": "true_damage", "who": "clone_target", "v": 0.5}],
        })
        clone.flags["造物之力"] = 1
        clone.used["_clone_target_uid"] = target.uid
        clone.used["_clone_owner_uid"] = unit.uid
        unit.used["_clone_uid"] = clone.uid
        self.units.append(clone)
        self.by_side[unit.side].append(clone)
        self._log(f"R{self.round} {unit.name}[{unit.side}{unit.cell}] 克隆 {target.name}[{target.side}{target.cell}] → [{clone.side}{cell}]")

    def _op_clone_support(self, unit: Unit, op: dict) -> None:
        """以撒超杀后支援克隆体：60% 基础生命灵盾、400 格挡之力、[集中·全体]。"""
        clone = next((x for x in self.units
                      if x.uid == unit.used.get("_clone_uid") and x.alive), None)
        amt = unit.base_life * float(op.get("shield_pct", 0.6))
        if clone is not None:
            clone.shield += amt
            if op.get("block") and not unit.used.get("_clone_block_given"):
                clone.flags["格挡之力"] = clone.flags.get("格挡之力", 0) + float(op["block"])
                unit.used["_clone_block_given"] = 1
            if op.get("focus") and not unit.used.get("_clone_focus_given"):
                clone.focus_until = 9999
                clone.focus_src = unit.uid
                clone.focus_remove_below = 0.5
                unit.used["_clone_focus_given"] = 1
        else:
            unit.shield += amt

    def _do_op(self, op: dict, unit: Unit, ctx: dict, tag: str) -> None:
        kind = op["op"]
        times = op.get("times")
        if times is not None:
            key = f"op:{tag}"
            n = unit.used.get(key, 0)
            if n >= times:
                return
            unit.used[key] = n + 1

        if kind == "clone_enemy_row_front":
            self._op_clone_enemy_row_front(unit)
            return
        if kind == "clone_support":
            self._op_clone_support(unit, op)
            return

        who = op.get("who", "self")
        targets = self._resolve_who(who, unit, ctx, op)
        taboo_owner = None
        taboo_redirected = False
        if kind in ("shield", "shield_src", "shield_src_split", "shield_actor_src",
                    "shield_flat", "defense_shield", "fiction_shield",
                    "heal", "heal_flat", "heal_lowest_incl_dead"):
            taboo_owner = self._taboo_owner()
            mapped_targets = self._taboo_redirect_targets(targets, unit)
            taboo_redirected = (mapped_targets != targets) and taboo_owner is not None
            targets = mapped_targets

        if kind == "mod_dealt":
            for t in targets:
                t.mods.append(("dealt", float(op["v"]), self._until(op)))
        elif kind == "mod_taken":
            for t in targets:
                v = float(op["v"])
                if "cap" in op and v > 0:
                    cap = float(op["cap"])
                    cur = sum(vv for k, vv, until in t.mods
                              if k == "taken" and vv > 0
                              and (until is None or until >= self.round))
                    v = min(v, max(0.0, cap - cur))
                    if v <= 0:
                        continue
                t.mods.append(("taken", v, self._until(op)))
        elif kind == "stat_add":
            for t in targets:
                for k, v in op["v"].items():
                    t.st[k] += float(v)
                    if k == "life":
                        t.hp += float(v)
        elif kind == "stat_mul":
            for t in targets:
                for k, v in op["v"].items():
                    old = t.st[k]
                    t.st[k] = old * float(v)
                    if k == "life":
                        t.hp = t.hp * float(v) if t.hp > 0 else t.st[k]
        elif kind == "stat_mul_ally_named":
            # 按己方存活友军（不含自身）中名称匹配的只数计算乘区：1 + per * count。
            names = op.get("names") or []
            names = [names] if isinstance(names, str) else list(names)
            per = op.get("per") or {}
            cnt = sum(1 for x in self.by_side[unit.side]
                      if x.alive and x.uid != unit.uid
                      and any(w in x.name for w in names))
            for t in targets:
                for k, v in per.items():
                    factor = 1.0 + float(v) * cnt
                    old = t.st[k]
                    t.st[k] = old * factor
                    if k == "life":
                        t.hp = t.hp * factor if t.hp > 0 else t.st[k]
        elif kind == "hunt_accumulate":
            if not (ctx.get("attacker") and ctx["attacker"].flags.get("精英", 0) > 0):
                return
            per = float(op.get("per", 400))
            cap = int(op.get("times", 3))
            acc = float(unit.used.get("狩猎累计", 0.0)) + float(ctx.get("mult", 0.0)) * 100.0
            done = int(unit.used.get("狩猎触发", 0))
            while acc + 1e-9 >= per and done < cap:
                acc -= per
                done += 1
                unit.shield += unit.base_life * float(op.get("shield_pct", 0.3))
                unit.mods.append(("dealt", float(op.get("dealt", 0.3)), None))
                self._log(f"R{self.round} [天兔猎鹰]{unit.name}[{unit.side}] 第{done}次：+{float(op.get('shield_pct', 0.3)):.0%}生命上限灵盾，伤害提升+{float(op.get('dealt', 0.3)):.0%}")
            unit.used["狩猎累计"] = acc
            unit.used["狩猎触发"] = done
        elif kind == "defense_shield":
            for t in targets:
                if not t.alive:
                    continue
                amt = (t.st["pd"] + t.st["md"]) * float(op.get("frac", 0.0))
                t.shield += amt
                if taboo_redirected and taboo_owner:
                    self._taboo_accum_add(taboo_owner, "value", amt)
                self._log(f"R{self.round} {t.name}[{t.side}] 护盾·Ⅲ +{amt:,.0f}")
        elif kind == "hit_guard":
            for t in targets:
                t.hit_guards.append({"reduce": float(op.get("reduce", 0.0)),
                                     "hits": int(op.get("hits", 1)),
                                     "soul_drain": int(op.get("soul_drain", 0))})
                self._log(f"R{self.round} {t.name}[{t.side}] 获得受击守卫：减伤{float(op.get('reduce', 0.0)):.0%}×{int(op.get('hits', 1))}次")
        elif kind == "shield":
            for t in targets:
                amt = t.max_hp * float(op["pct"])
                t.shield += amt
                if taboo_redirected and taboo_owner:
                    self._taboo_accum_add(taboo_owner, "value", amt)
        elif kind == "shield_src_split":
            if targets:
                each = unit.max_hp * float(op["pct"]) / len(targets)
                for t in targets:
                    t.shield += each
                    if taboo_redirected and taboo_owner:
                        self._taboo_accum_add(taboo_owner, "value", each)
        elif kind == "shield_src":
            # 灵盾值按「效果来源精灵」的生命上限算（原文：获得自身 x% 基础生命值上限的灵盾值）
            # base=true 时用基础生命值上限（不含战斗内加成）
            src_life = unit.base_life if op.get("base") else unit.max_hp
            for t in targets:
                amt = src_life * float(op["pct"])
                t.shield += amt
                if taboo_redirected and taboo_owner:
                    self._taboo_accum_add(taboo_owner, "value", amt)
        elif kind == "shield_actor_src":
            # 按 ctx.actor（本次出手友军）的基础生命值上限给目标灵盾
            actor = ctx.get("actor") or unit
            src_life = actor.base_life if op.get("base", True) else actor.max_hp
            for t in targets:
                amt = src_life * float(op["pct"])
                t.shield += amt
                if taboo_redirected and taboo_owner:
                    self._taboo_accum_add(taboo_owner, "value", amt)
        elif kind == "consume_block":
            # [格挡之力]：受击前消耗等于本次攻击伤害倍率×100 的点数，令本次受击伤害减半
            # _fire 会复制 ctx，所以用受击者 used 上的本次受击标记传回 _hit
            att = ctx.get("attacker")
            if att is not None and att.flags.get("无视格挡", 0) > 0:
                return
            cost = float(ctx.get("mult", 0.0)) * 100.0
            if cost <= 0:
                return
            for t in targets:
                if t.used.get("_blocked_this_hit"):
                    continue
                have = float(t.flags.get("格挡之力", 0))
                if have + 1e-6 >= cost:
                    t.flags["格挡之力"] = have - cost
                    t.used["_blocked_this_hit"] = 1
                    self._log(f"R{self.round} {t.name}[{t.side}] 消耗 {cost:g} 点[格挡之力]触发格挡")
                    break
        elif kind == "crit_charge":
            # [暴击蓄力·N%]：持续 1 次完整出手，由 _take_turn 快照并清空
            for t in targets:
                t.crit_charge.append(float(op.get("v", 1.0)))
        elif kind == "crit_dmg_up":
            # [暴伤提升·N%]：持续 1 次完整出手，由 _take_turn 快照并清空
            for t in targets:
                t.crit_dmg_bonus.append(float(op.get("v", 0.5)))
        elif kind == "fiction_shield":
            pct = op.get("pct")
            hp_loss_pct = op.get("hp_loss_pct")
            for t in targets:
                if not t.alive:
                    continue
                amt = (float(ctx.get("hp_loss", 0.0) or 0.0) * float(hp_loss_pct)
                       if hp_loss_pct is not None else t.max_hp * float(pct or 0.0))
                if amt <= 0:
                    continue
                t.shield += amt
                if taboo_redirected and taboo_owner:
                    self._taboo_accum_add(taboo_owner, "value", amt)
                unit.used["虚构神力累计"] = float(unit.used.get("虚构神力累计", 0.0)) + amt
                self._log(f"R{self.round} [虚构神力]{t.name}[{t.side}] 灵盾+{amt:,.0f}（累计 {unit.used['虚构神力累计']:,.0f}）")
                self._fiction_upgrade(unit)
        elif kind == "fiction_domain_save":
            if unit.flags.get("虚构领域", 0) <= 0:
                return
            t = ctx.get("defender")
            if t is None or not t.alive:
                return
            key = f"_domain:{self.round}:{t.uid}:{int(unit.used.get('_domain_seq', 0)) + 1}"
            if t.used.get(key):
                return
            unit.flags["虚构领域"] = unit.flags.get("虚构领域", 0) - 1
            t.shield += 800000.0
            unit.used["_domain_seq"] = int(unit.used.get("_domain_seq", 0)) + 1
            self._log(f"R{self.round} [虚构领域]{t.name}[{t.side}] 致命前获 800,000 灵盾（剩 {unit.flags['虚构领域']} 次）")
        elif kind == "log":
            self._log(f"R{self.round} {unit.name}[{unit.side}] {op.get('msg', '')}")
        elif kind == "stun":
            # `n` 在 who 选择里是目标个数；`turns` 为每个目标叠加的无法行动次数（不写按 n）
            # [灵力枷锁] 属灵初负面，标准被动不免疫；仅原文明确「免疫无法行动效果」的精灵免疫。
            kill_sides = {str(x).upper() for x in ((self.stage.get("rule") or {}).get("stun_kill_sides") or [])}
            curse_cost = float(op.get("curse_cost", 0) or 0)
            for t in targets:
                if t.immune_unstoppable:
                    self._log(f"R{self.round} {t.name}[{t.side}] 免疫无法行动")
                    continue
                curse_have = float(t.flags.get("咒缚之力", 0) or 0)
                if curse_cost > 0 and curse_have >= curse_cost:
                    t.flags["咒缚之力"] = curse_have - curse_cost
                    self._log(f"R{self.round} {t.name}[{t.side}] 消耗 {curse_cost:,.0f} 点[咒缚之力]令无法行动无效（剩 {curse_have - curse_cost:,.0f}）")
                    continue
                t.stun += int(op.get("turns", op.get("n", 1)))
                self._on_stunned(t)
                if t.alive and t.side != unit.side and unit.side in kill_sides:
                    self._log(f"R{self.round} 关卡规则：{unit.name}[{unit.side}] 打出无法行动，秒杀 {t.name}[{t.side}]")
                    self._kill(t, killer=unit)
        elif kind == "break_armor":
            # [崩甲]：每层超物防、超魔防 -10%，最多 6 层（永久）
            add = int(op.get("add", op.get("n", 1)))
            for t in targets:
                for _ in range(add):
                    if t.flags.get("崩甲", 0) >= 6:
                        break
                    t.flags["崩甲"] = t.flags.get("崩甲", 0) + 1
                    t.st["pd"] *= 0.9
                    t.st["md"] *= 0.9
        elif kind == "flag_set":
            for t in targets:
                t.flags[op["name"]] = int(op.get("v", 0))
        elif kind == "revive_flat":
            # 阵亡精灵原地复活并恢复固定生命值（不超过生命上限）；契约伴随单位不参与普通复活
            for t in targets:
                if t.alive or t.uid in self.contract_uids:
                    continue
                t.alive = True
                t.hp = min(t.max_hp, float(op.get("v", 1.0)))
                t.shield = 0.0
                t.dots.clear()
                t.focus_until = None
                t.focus_src = None
                t.focus_remove_below = None
                t.focus_remove_shield = None
                t.taunt = 0
                t.stun = 0
                t.confuse = 0
                self._log(f"R{self.round} {t.name}[{t.side}] 复活 ({t.hp:,.0f})")
                self._fire("after_revive", t)
        elif kind == "revive_from_src":
            # 复活阵亡目标并按「效果来源」生命上限的 pct 恢复生命，可同时给目标免疫次数；
            # 契约伴随单位随主人阵亡后不可被普通复活变成不可选中的存活单位
            for t in targets:
                if t.alive or t.uid in self.contract_uids:
                    continue
                t.alive = True
                base_life = float((getattr(unit, "spec", {}) or {}).get("stats", {}).get("life", unit.max_hp))
                t.hp = min(t.max_hp, base_life * float(op.get("pct", 1.0)))
                t.shield = 0.0
                t.dots.clear()
                t.focus_until = None
                t.focus_src = None
                t.focus_remove_below = None
                t.focus_remove_shield = None
                t.taunt = 0
                t.stun = 0
                t.confuse = 0
                self._log(f"R{self.round} {t.name}[{t.side}] 复活 ({t.hp:,.0f})")
                self._fire("after_revive", t)
                self._fire_team_after_heal(t, unit)
                if op.get("immune"):
                    t.immune += int(op["immune"])
        elif kind == "flag_spend_immune":
            # [免疫之力]：受击前消耗与本次攻击倍率挂钩的格挡之力获得 1 层免疫
            fname = op.get("flag", "格挡之力")
            cost = float(ctx.get("mult", 0.0)) * 100.0 * float(op.get("k", 2))
            for t in targets:
                have = float(t.flags.get(fname, 0))
                if cost > 0 and have + 1e-6 >= cost:
                    t.flags[fname] = have - cost
                    t.immune += int(op.get("charges", 1))
        elif kind == "copy_buffs":
            # 复制目标身上的正面 mod（正向 dealt / 负向 taken）给自身；不改动目标。
            # 其他 flag 类资源/状态未纳入复制，模型 notes 需写明。
            copied = 0
            for t in targets:
                if not t.alive:
                    continue
                for kk, vv, until in list(t.mods):
                    if (kk == "dealt" and vv > 0) or (kk == "taken" and vv < 0):
                        unit.mods.append((kk, vv, until))
                        copied += 1
            if copied:
                self._log(f"R{self.round} {unit.name}[{unit.side}] 领悟目标增益 {copied} 项")
        elif kind == "dispel_buff":
            # [强化消除]：按现有 mod 近似移除 1 层正面增伤/减伤（优先 dealt，其次 taken）
            n_disp = int(op.get("n", 1))
            for t in targets:
                for _ in range(n_disp):
                    idx = None
                    for i in range(len(t.mods) - 1, -1, -1):
                        kk, vv, _until = t.mods[i]
                        if kk == "dealt" and vv > 0:
                            idx = i
                            break
                    if idx is None:
                        for i in range(len(t.mods) - 1, -1, -1):
                            kk, vv, _until = t.mods[i]
                            if kk == "taken" and vv < 0:
                                idx = i
                                break
                    if idx is not None:
                        t.mods.pop(idx)
                    t.flags["强化消除"] = t.flags.get("强化消除", 0) + 1
        elif kind == "soul":
            side = unit.side if op.get("side") == "self" else ("B" if unit.side == "A" else "A")
            self._gain_soul(side, int(op["delta"]), unit)
        elif kind == "heal":
            for t in targets:
                # 默认按效果来源最大生命；base=true 按被治疗者基础生命上限（[生命补给·x%] 口径）
                heal_base = t.base_life if op.get("base") else unit.max_hp
                amt = heal_base * float(op["pct"])
                if t.heal_decay:
                    ent = t.heal_decay[0]
                    amt = max(0.0, amt - ent[0] * ent[1])
                    ent[2] -= 1
                    if ent[2] <= 0:
                        t.heal_decay.pop(0)
                before_hp = t.hp
                t.hp = min(t.max_hp, t.hp + amt)
                if taboo_redirected and taboo_owner:
                    self._taboo_accum_add(taboo_owner, "value", max(0.0, t.hp - before_hp))
                if (not op.get("require_recovery")) or t.hp > before_hp + 1e-9:
                    self._fire("after_heal", t, {"src": unit})
                    self._fire_team_after_heal(t, unit)
        elif kind == "heal_lowest_incl_dead":
            cand = [x for x in self.by_side[unit.side]
                    if x.alive or x.uid not in self.contract_uids]
            al = sorted(cand,
                        key=lambda x: (-1.0 if not x.alive else x.hp_frac(), x.cell))[:int(op.get("n", 2))]
            for t in al:
                amt = unit.max_hp * float(op.get("pct", 0.2))
                if not t.alive:
                    t.alive = True
                    t.hp = min(t.max_hp, amt)
                    t.shield = 0.0
                    t.dots.clear()
                    t.focus_until = None
                    t.focus_src = None
                    t.focus_remove_below = None
                    t.focus_remove_shield = None
                    t.taunt = 0
                    t.stun = 0
                    t.confuse = 0
                    self._log(f"R{self.round} {unit.name}[{unit.side}] 令阵亡的{t.name}[{t.side}]复活 {amt:,.0f}")
                else:
                    if t.heal_decay:
                        ent = t.heal_decay[0]
                        amt = max(0.0, amt - ent[0] * ent[1])
                        ent[2] -= 1
                        if ent[2] <= 0:
                            t.heal_decay.pop(0)
                    t.hp = min(t.max_hp, t.hp + amt)
                    self._log(f"R{self.round} {unit.name}[{unit.side}] 令{t.name}[{t.side}]恢复 {amt:,.0f}")
                self._fire("after_heal", t, {"src": unit})
                self._fire_team_after_heal(t, unit)
        elif kind == "heal_flat":
            for t in targets:
                amt = float(op["v"])
                if t.heal_decay:
                    ent = t.heal_decay[0]
                    amt = max(0.0, amt - ent[0] * ent[1])
                    ent[2] -= 1
                    if ent[2] <= 0:
                        t.heal_decay.pop(0)
                before_hp = t.hp
                t.hp = min(t.max_hp, t.hp + amt)
                if taboo_redirected and taboo_owner:
                    self._taboo_accum_add(taboo_owner, "value", max(0.0, t.hp - before_hp))
                if (not op.get("require_recovery")) or t.hp > before_hp + 1e-9:
                    self._fire("after_heal", t, {"src": unit})
                    self._fire_team_after_heal(t, unit)
        elif kind == "confuse":
            for t in targets:
                t.confuse += int(op.get("n", 1))
        elif kind == "next_round_revive":
            self.pending_revives.append([unit.uid, float(op.get("pct", 1.0)), self.round + 1])
        elif kind == "next_round_heal":
            for t in targets:
                self.pending_heals.append([unit.uid, t.uid, float(op.get("pct", 1.0)),
                                           self.round + 1, bool(op.get("base", False))])
        elif kind == "next_round_heal_flat":
            for t in targets:
                self.pending_heals_flat.append([unit.uid, t.uid, float(op.get("v", 0.0)), self.round + 1])
        elif kind == "heal_decay":
            for t in targets:
                t.heal_decay.append([float(op.get("pct", 0.0)), unit.max_hp, int(op.get("n", 1))])
        elif kind == "taunt":
            for t in targets:
                t.taunt += int(op.get("hits", 1))
        elif kind == "focus":
            for t in targets:
                t.focus_until = self._until(op) if op.get("rounds") else 9999
                t.focus_src = unit.uid if not op.get("rounds") else None
                t.focus_remove_below = (float(op["remove_below"])
                                        if op.get("remove_below") is not None else None)
                t.focus_remove_shield = (0.0 if op.get("remove_when_shield_zero")
                                         else (float(op["remove_shield_at"])
                                               if op.get("remove_shield_at") is not None else None))
        elif kind == "immune":
            for t in targets:
                t.immune += int(op.get("charges", op.get("n", 1)))
        elif kind == "dot":
            for t in targets:
                new_dot = {"owner": unit.uid, "ratio": float(op.get("ratio", 0.75)),
                           "until": self.round + int(op.get("rounds", 3))}
                same = [d for d in t.dots if d["owner"] == unit.uid]
                for d in same:
                    t.dots.remove(d)          # 同名持续状态只刷新，不叠加
                t.dots.append(new_dot)
        elif kind == "soul_silence":
            for t in targets:
                t.silence_until = max(t.silence_until, self.round + int(op.get("rounds", 2)))
        elif kind == "stealth":
            for t in targets:
                t.stealth_until = self.round + int(op.get("rounds", 1))
        elif kind == "form":
            unit.flags["form"] = op["value"]
        elif kind == "transform":
            # 变身（持续 1 次出手）：只替换目标模型/技能与属性，保留六维与生命条；
            # 下次完整出手结束后由 _expire_transform 还原。目标模型缺失则不生效并记录。
            tsid = str(op.get("sid") or op.get("to_sid") or "")
            spec = (self.rules.get("spirits") or {}).get(tsid)
            if not spec:
                self._log(f"R{self.round} 变身目标模型 {tsid} 缺失：{unit.name}")
                return
            flag = str(op.get("unless_flag") or "")
            cost = int(op.get("flag_cost", 0) or 0)
            for t in targets:
                if not t.alive:
                    continue
                if flag and t.flags.get(flag, 0) >= cost:
                    t.flags[flag] -= cost
                    self._log(f"R{self.round} {t.name}[{t.side}] 消耗 {cost} 点[{flag}]令变身无效")
                    continue
                if "_transform" not in t.used:
                    removed_mods = []
                    for tr in t.spec.get("triggers") or []:
                        if tr.get("on") != "battle_start":
                            continue
                        for top in tr.get("do") or []:
                            kind = top.get("op")
                            if kind not in ("mod_dealt", "mod_taken"):
                                continue
                            if top.get("who", "self") != "self":
                                continue
                            mkind = "dealt" if kind == "mod_dealt" else "taken"
                            mval = float(top.get("v", 0.0))
                            for idx, mod in enumerate(t.mods):
                                if mod[0] == mkind and abs(mod[1] - mval) < 1e-9:
                                    removed_mods.append(t.mods.pop(idx))
                                    break
                    t.used["_transform"] = {
                        "spec": t.spec, "name": t.name, "attr": t.attr,
                        "st": dict(t.st), "removed_mods": removed_mods,
                    }
                # 变身按目标模型与对应面板重算六维（保留当前生命/护盾与额外增减伤）。
                tst = {k: float(spec["stats"][k]) for k in STAT_KEYS}
                panel = ((self.stage.get("own_panel") if t.side == "A"
                          else self.stage.get("enemy_panel")) or {}).get(tsid)
                if isinstance(panel, dict):
                    for k, v in panel.items():
                        if k in tst:
                            tst[k] = float(v)
                mults = ((self.stage.get("own_panel_mult") if t.side == "A"
                          else self.stage.get("enemy_panel_mult")) or {}).get(tsid)
                if isinstance(mults, dict):
                    for k, m in mults.items():
                        if k in tst:
                            tst[k] = tst[k] * float(m)
                if t.side == "B" and isinstance(panel, dict):
                    for k in ("pa", "ma"):
                        try:
                            lb = float(panel.get(f"min_{k}") or 0.0)
                        except (TypeError, ValueError):
                            continue
                        lb *= float((mults if isinstance(mults, dict) else {}).get(k, 1.0) or 1.0)
                        if lb > tst[k]:
                            tst[k] = lb
                if "_transform" in t.used and isinstance(t.used["_transform"], dict):
                    tst["life"] = float(t.used["_transform"]["st"]["life"]) if isinstance(t.used["_transform"].get("st"), dict) else tst["life"]
                t.st = tst
                t.spec = spec
                if spec.get("name"):
                    t.name = str(spec.get("name"))
                if spec.get("attr"):
                    t.attr = str(spec.get("attr"))
                # after_act 触发的变身服务于之后的额外出手：本次出手结束时不立即还原，
                # 等下一次完整出手结束后由 _expire_transform 还原。
                if "kind" in ctx:
                    t.used["_transform_fresh"] = 1
                self._log(f"R{self.round} {t.name}[{t.side}] 变身为 {spec.get('name')}（持续 1 次出手）")
        elif kind == "taboo_field":
            if unit.flags.get("龙尊权能", 0) <= 0:
                return
            rounds = int(op.get("rounds", 4))
            was_active = self._taboo_active(unit.side)
            if was_active:
                # 多次触发叠加回合数，并保留当前领域累计点数
                until = int(self.taboo_until.get(unit.side, self.round)) + rounds
            else:
                until = self.round + rounds - 1
                self.taboo_accum[unit.side] = {"soul": 0, "value": 0.0}
            self.taboo_until[unit.side] = until
            unit.used["_taboo_released"] = 1
            self._log(f"R{self.round} {unit.name}[{unit.side}] 释放[禁忌领域]（至 R{until}）")
        elif kind == "holy_avatar_mark":
            if unit.flags.get("圣像现世", 0) <= 0:
                return
            foe_side = "B" if unit.side == "A" else "A"
            self.pending_holy_avatar.setdefault(foe_side, []).append({
                "src": unit.uid,
                "round": self.round,
                "resist_cost": int(op.get("resist_cost", 480)),
            })
            self._log(f"R{self.round} {unit.name}[{unit.side}] [圣像现世]：令敌阵下1位出手精灵获得[圣像附身]")
        elif kind == "inspire":
            v = float(op.get("v", 0.0))
            for t in targets:
                t.used["_inspire_add"] = float(t.used.get("_inspire_add", 0.0)) + v
                self._log(f"R{self.round} {t.name}[{t.side}] 获得[战意激增·{int(round(v * 100))}%]（下次攻击倍率 +{v:g}）")
        elif kind == "hemi_field":
            for t in targets:
                t.used["_hemi_until"] = max(int(t.used.get("_hemi_until", 0) or 0), self.round + int(op.get("rounds", 2)))
                t.flags["骸笔成界"] = 1
                self._log(f"R{self.round} {t.name}[{t.side}] 获得[骸笔成界]（持续至 R{t.used['_hemi_until']}）")
        elif kind == "flag":
            name = op["name"]
            if op.get("total") is not None:
                total = int(op["total"])
                i = 0
                while total > 0 and targets:
                    t = targets[i % len(targets)]
                    t.flags[name] = t.flags.get(name, 0) + 1
                    total -= 1
                    i += 1
            else:
                for t in targets:
                    val = t.flags.get(name, 0) + int(op.get("add", 1))
                    if op.get("cap") is not None:
                        val = min(val, int(op["cap"]))
                    t.flags[name] = val
        elif kind == "grant_revive":
            if op.get("sid") is not None:
                targets = [a for a in self.allies(unit) if a.sid == op["sid"]]
            for a in targets:
                a.revives.append({"pct": float(op["pct"]), "times": int(op.get("n", 1))})
        elif kind == "soul_drain_tag":
            tag, cap = op.get("tag", ""), int(op.get("cap", 99))
            cnt = sum(1 for a in self.allies(unit) if tag in a.spec.get("tags", []))
            if cnt:  # type: ignore[attr-defined]
                self._gain_soul("B" if unit.side == "A" else "A", -min(cnt, cap), unit)
        elif kind == "shield_flat":
            for t in targets:
                amt = float(op["v"])
                t.shield += amt
                if taboo_redirected and taboo_owner:
                    self._taboo_accum_add(taboo_owner, "value", amt)
        elif kind == "hp_loss":
            for t in targets:
                t.hp -= float(op["v"])
                self._check_focus_removal(t)
                if t.hp <= 0:
                    self._kill(t)
        elif kind == "sacrifice_shield_flags":
            # 献祭己阵带 from_flag 的存活友军全部当前生命值，令带 to_flag 的存活友军合计获得等量灵盾（均分）
            f_from = op.get("from_flag", "")
            f_to = op.get("to_flag", "")
            srcs = [a for a in self.allies(unit) if a.flags.get(f_from, 0) > 0]
            recips = [a for a in self.allies(unit) if a.flags.get(f_to, 0) > 0]
            if srcs and recips:
                total = sum(max(0.0, a.hp) for a in srcs)
                if total > 0:
                    each = total / len(recips)
                    for r in recips:
                        r.shield += each
                    self._log(f"R{self.round} {unit.name} 献祭[{f_from}]×{len(srcs)} → [{f_to}] 灵盾合计 {total:,.0f}")
                for a in srcs:
                    a.hp = 0.0
                    self._kill(a)
        elif kind == "flat_taken":
            for t in targets:
                t.mods.append(("flat_taken", float(op["v"]), self._until(op)))
        elif kind == "flat_dealt":
            # [固伤提升·N]：攻击伤害提升 x 点，x = 攻击伤害倍率 × 100 × N
            for t in targets:
                t.mods.append(("flat", float(op["v"]), self._until(op)))
        elif kind == "attr_counter":
            src = ctx.get(op.get("by", "target"))
            if src is not None:
                ca = counter_attr(src.attr)
                if ca:
                    unit.attr = ca
        elif kind == "attr_set":
            for t in targets:
                t.attr = op["v"]
        elif kind == "flag_add_mult":
            unit.flags[op["name"]] = unit.flags.get(op["name"], 0) + int(round(
                float(ctx.get("mult", 0.0)) * float(op.get("k", 100))))
        elif kind == "super_mult_add":
            # 超杀倍率永久 +v（记在精灵身上，_skill_for 取超杀时叠加）
            unit.used["_super_mult_add"] = float(unit.used.get("_super_mult_add", 0.0)) + float(op["v"])
        elif kind == "super_seal":
            hit_uids = ctx.get("hitUids")
            if op.get("who") == "target" and isinstance(hit_uids, (set, list, tuple)):
                targets = [t for t in targets if t.uid in hit_uids]
            for t in targets:
                t.flags["超杀封印"] = t.flags.get("超杀封印", 0) + int(op.get("n", 1))
        elif kind == "revive_self":
            fname = op.get("flag")
            if fname:
                unit.flags[fname] = unit.flags.get(fname, 0) - 1
            if not unit.alive:
                pct = float(op.get("pct", 1.0))
                unit.alive = True
                unit.hp = max(1.0, unit.max_hp * pct)
                unit.shield = 0.0
                unit.dots.clear()
                unit.focus_until = None
                unit.focus_src = None
                unit.focus_remove_below = None
                unit.focus_remove_shield = None
                unit.taunt = 0
                unit.stun = 0
                unit.confuse = 0
                self._log(f"R{self.round} {unit.name}[{unit.side}] 复活 ({pct:.0%})")
                self._fire("after_revive", unit)
        elif kind == "true_damage":
            # 毁灭伤害：无视防御/减伤，按攻击方双攻最大值 × v（split=合计均摊；v_flag=[flag, k] 按目标持有该 flag 次数 ×k）
            for t in targets:
                if not t.alive:
                    continue
                orig_t = t
                t = self._taboo_true_damage_target(t, unit)
                if t is None or not t.alive:
                    continue
                if "v_flag" in op:
                    fname, k = op["v_flag"]
                    v = float(t.flags.get(fname, 0)) * float(k)
                else:
                    v = float(op["v"])
                dmg = unit.top_atk() * v
                if op.get("split") and targets:
                    dmg /= len(targets)
                if t is not orig_t:
                    self._taboo_accum_add(orig_t.side, "value", dmg)
                self._record_damage(unit.side, dmg)
                absorbed = min(t.shield, dmg)
                t.shield -= absorbed
                t.hp -= (dmg - absorbed)
                self._check_focus_removal(t)
                self._log(f"R{self.round} {unit.name} 毁灭伤害→{t.name} {dmg:,.0f} hp={max(0, t.hp):,.0f}")
                if t.hp <= 0:
                    self._kill(t, unit)
        elif kind == "non_direct_damage":
            # 非直接伤害（预留 op）：按与真伤同口径作引擎约定，但会被「受到的非直接伤害降为0」免疫。
            # 当前模型未把任何技能归类为此 op；[灵力枷锁]等灵初负面与毁灭伤害都不走这里。
            for t in targets:
                if not t.alive:
                    continue
                if t.non_direct_immune:
                    self._log(f"R{self.round} {t.name}[{t.side}] 受到的非直接伤害降为0")
                    continue
                dmg = unit.top_atk() * float(op.get("v", 1.0))
                if op.get("split") and targets:
                    dmg /= len(targets)
                self._record_damage(unit.side, dmg)
                absorbed = min(t.shield, dmg)
                t.shield -= absorbed
                t.hp -= (dmg - absorbed)
                self._check_focus_removal(t)
                self._log(f"R{self.round} {unit.name} 非直接伤害→{t.name} {dmg:,.0f} hp={max(0, t.hp):,.0f}")
                if t.hp <= 0:
                    self._kill(t, unit)
        elif kind == "link":
            for t in targets:
                if self.link_gained[unit.side] >= 4:
                    break
                self.link_gained[unit.side] += 1
                t.used["_links"] = t.used.get("_links", 0) + 1
        elif kind == "hit_mod":
            for t in targets:
                t.hit_mods.append([op.get("kind", "taken"), float(op["v"]), int(op.get("hits", 1))])
        elif kind == "soul_per_ally_immune":
            cnt = sum(1 for x in self.allies(unit) if x.immune > 0)
            if cnt:
                self._gain_soul("B" if unit.side == "A" else "A", int(op.get("delta", -1)) * cnt, unit)
        elif kind == "marked_strike":
            t = ctx.get(op.get("by", "stunned"))
            if t is not None and t.alive and t.flags.get(op["flag"], 0) > 0:
                dmg = unit.top_atk() * float(op.get("v", 1.5))
                self._record_damage(unit.side, dmg)
                absorbed = min(t.shield, dmg)
                t.shield -= absorbed
                t.hp -= (dmg - absorbed)
                self._log(f"R{self.round} {unit.name} [{op['flag']}] 毁灭伤害→{t.name} {dmg:,.0f} hp={max(0, t.hp):,.0f}")
                cnt_key = op["flag"] + "_cnt"
                cnt = t.flags.get(cnt_key, 0) + 1
                if cnt >= int(op.get("max", 3)):
                    t.flags[op["flag"]] = 0
                    t.flags[cnt_key] = 0
                else:
                    t.flags[cnt_key] = cnt
                if t.hp <= 0:
                    self._kill(t, unit)
        elif kind == "counter_to_soul":
            acc = float(unit.used.get("_counter_acc", 0.0))
            per = float(op.get("per", 200))
            cnt = int(acc // per)
            if cnt:
                unit.used["_counter_acc"] = acc - cnt * per
                self._gain_soul("B" if unit.side == "A" else "A", int(op["delta"]) * cnt, unit)
        else:
            raise ValueError(f"unknown op: {kind}")

