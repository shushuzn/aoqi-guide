# -*- coding: utf-8 -*-
"""战斗条件判定、目标解析与克隆辅助 mixin（从 engine_ops.py 拆出）。"""
from __future__ import annotations

import copy
from typing import Optional

from engine_types import Unit


class BattleOpsTargetMixin:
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
