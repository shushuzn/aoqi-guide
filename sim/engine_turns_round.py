# -*- coding: utf-8 -*-
"""战斗回合开始/结束与关卡规则结算 mixin（从 engine_turns.py 拆出）。"""
from __future__ import annotations

from engine_types import STAT_KEYS


class BattleRoundMixin:
    def _round_start(self) -> None:
        self.link_gained = {"A": 0, "B": 0}
        if isinstance(getattr(self, "_lczl_rule", None), dict):
            self._lczl_round_start()
        for ent in list(self.pending_revives):
            uid, pct, rnd = ent
            if self.round >= rnd:
                self.pending_revives.remove(ent)
                u = self.units[uid]
                if uid in self.contract_uids:
                    continue
                if not u.alive:
                    u.alive = True
                    u.hp = max(1.0, u.max_hp * pct)
                    u.shield = 0.0
                    u.dots.clear()
                    u.focus_until = None
                    u.focus_src = None
                    u.focus_remove_below = None
                    u.focus_remove_shield = None
                    u.taunt = 0
                    u.stun = 0
                    u.confuse = 0
                    self._log(f"R{self.round} {u.name}[{u.side}] 延迟复活 ({pct:.0%})")
                    self._fire("after_revive", u)
        for ent in list(self.pending_heals):
            src_uid, tgt_uid, pct, rnd = ent[:4]
            use_base = bool(ent[4]) if len(ent) > 4 else False
            if self.round >= rnd:
                self.pending_heals.remove(ent)
                src, t = self.units[src_uid], self.units[tgt_uid]
                redirected = False
                if t.alive:
                    mapped = self._taboo_redirect_targets([t], src)
                    if mapped and mapped[0] is not t:
                        t = mapped[0]
                        redirected = True
                heal_base = t.base_life if use_base else src.max_hp
                amt = heal_base * pct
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
                    self._log(f"R{self.round} {t.name}[{t.side}] 复生 ({amt:,.0f})")
                    self._fire("after_revive", t)
                else:
                    before_hp = t.hp
                    t.hp = min(t.max_hp, t.hp + amt)
                    if redirected:
                        owner = self._taboo_owner()
                        if owner:
                            self._taboo_accum_add(owner, "value", max(0.0, t.hp - before_hp))
                    self._fire("after_heal", t, {"src": src})
                    self._fire_team_after_heal(t, src)
        for ent in list(self.pending_heals_flat):
            src_uid, tgt_uid, amt, rnd = ent
            if self.round >= rnd:
                self.pending_heals_flat.remove(ent)
                src, t = self.units[src_uid], self.units[tgt_uid]
                redirected = False
                if t.alive:
                    mapped = self._taboo_redirect_targets([t], src)
                    if mapped and mapped[0] is not t:
                        t = mapped[0]
                        redirected = True
                if t.alive:
                    before_hp = t.hp
                    t.hp = min(t.max_hp, t.hp + amt)
                    if redirected:
                        owner = self._taboo_owner()
                        if owner:
                            self._taboo_accum_add(owner, "value", max(0.0, t.hp - before_hp))
                    self._fire("after_heal", t, {"src": src})
        # 大回合开始触发按回合开始时的形态快照触发；本回合内被变身的单位不再追加触发新形态的 round_start。
        start_specs = {u.uid: u.spec for u in self.units if u.alive}
        for u in list(self.units):
            if u.alive and u.spec is start_specs.get(u.uid):
                self._fire("round_start", u)
        # [抢占先机]：大回合开始时立刻普攻 1 次（不计入主行动队列）。
        for u in sorted(self.units, key=lambda x: (x.side, x.cell)):
            if not u.alive or u.untargetable:
                continue
            if u.flags.get("抢占先机", 0) <= 0:
                continue
            u.flags["抢占先机"] -= 1
            self._log(f"R{self.round} {u.name}[{u.side}] 触发[抢占先机]立刻普攻")
            self._take_turn(u, main=False, force_kind="normal")
            if self._over() or self._deadline_hit():
                break

    def _lczl_round_start(self) -> None:
        """灵初正理规则：己阵轮回轮转 + 敌阵最低血量回血/连携。"""
        cfg = self._lczl_rule or {}
        if cfg.get("own_mark_enabled", True):
            for u in self.by_side["A"]:
                if u.flags.get("轮回当前", 0):
                    u.flags["轮回当前"] = 0
            cand = [u for u in self.by_side["A"]
                    if u.alive and not u.soul_master and not u.flags.get("轮回历史", 0)]
            # 己阵 A 站位靠后对应高 cell（cell0/1 为前排先手）；从后往前取未轮回的 N 只
            cand.sort(key=lambda x: x.cell, reverse=True)
            for u in cand[:int(cfg.get("own_mark_count", 3) or 3)]:
                u.flags["轮回当前"] = 1
                u.flags["轮回历史"] = 1
                self._log(f"R{self.round} {u.name}[A] 获得[轮回]（记录已获得标记）")
        b_alive = [u for u in self.by_side["B"] if u.alive]
        if b_alive:
            marked = [u for u in b_alive if u.flags.get("敌标记", 0)]
            pool = marked or b_alive
            tgt = min(pool, key=lambda u: (u.hp / max(1.0, u.max_hp), u.cell))
            heal = float(cfg.get("enemy_heal", 0.0) or 0.0)
            if heal > 0:
                before = tgt.hp
                tgt.hp = min(tgt.max_hp, tgt.hp + heal)
                if tgt.hp > before:
                    self._log(f"R{self.round} 规则：{tgt.name}[B] 恢复 {tgt.hp-before:,.0f} 生命")
            tgt.used["_links"] = tgt.used.get("_links", 0) + 1
            self._log(f"R{self.round} 规则：{tgt.name}[B] 获得 1 次[连携]")

    def _round_end(self) -> None:
        # 持续伤害（[热血焚火] 等）
        for u in list(self.units):
            if not u.alive:
                continue
            for d in list(u.dots):
                if self.round > d["until"]:
                    continue
                owner = self.units[d["owner"]]
                dmg = d["ratio"] * owner.top_atk()
                self._record_damage(owner.side, dmg)
                absorbed = min(u.shield, dmg)
                u.shield -= absorbed
                u.hp -= dmg - absorbed
                self._check_focus_removal(u)
                self._log(f"R{self.round} {u.name} 持续伤害 {dmg:,.0f}")
                if u.hp <= 0:
                    self._kill(u)
                    if not u.alive:
                        break
            u.dots = [d for d in u.dots if d["until"] >= self.round]
        # 通灵技：完整回合结束的回魂
        for side in ("A", "B"):
            sm = self._soul_master(side)
            if not sm or not sm.alive or not sm.soul_cfg:
                continue
            cfg = sm.soul_cfg
            if cfg.get("periodic_rounds") and sm.transformed:
                continue
            if "round_end_if_attr_acted" in cfg:
                attrs = cfg["round_end_if_attr_acted"]
                if any(x.acted_round == self.round and x.attr in attrs for x in self.by_side[side]):
                    self._gain_soul(side, int(cfg["round_end_gain"]), sm)
            if "round_end_per_attr" in cfg:
                spec = cfg["round_end_per_attr"]
                cnt = sum(1 for x in self.by_side[side] if x.alive and x.attr == spec["attr"])
                if cnt:
                    self._gain_soul(side, min(cnt, int(spec.get("max", 99))) * int(spec.get("gain", 1)), sm)
            if "round_end_if_tag_acted" in cfg:
                tag = cfg["round_end_if_tag_acted"]
                acted = [x for x in self.by_side[side]
                         if x.acted_round == self.round and tag in x.spec.get("tags", [])]
                if acted:
                    if cfg.get("round_end_gain_each", 0):
                        unowned = [x for x in self.by_side[side]
                                   if x.alive and tag in x.spec.get("tags", [])
                                   and not x.flags.get("幻梦成真", 0)]
                        each_n = len(unowned)
                    else:
                        each_n = 0
                    gain = int(cfg["round_end_gain"]) + int(cfg.get("round_end_gain_each", 0)) * each_n
                    self._gain_soul(side, gain, sm)
            if "round_end_if_role_acted" in cfg:
                spec = cfg["round_end_if_role_acted"]
                roles = spec["roles"] if isinstance(spec["roles"], list) else [spec["roles"]]
                acted = [x for x in self.by_side[side]
                         if x.acted_round == self.round
                         and any(r in x.role for r in roles)]
                if acted:
                    if len(acted) >= int(spec.get("multi_at", 2)):
                        gain = int(spec.get("gain_multi", spec["gain"]))
                    else:
                        gain = int(spec["gain"])
                    self._gain_soul(side, gain, sm)
            if "round_end_balance_buff" in cfg:
                # 完整回合结束后：若有任意该职业精灵出手，统计存活且带正向增伤/减伤 mod 的该职业精灵
                spec = cfg["round_end_balance_buff"]
                role = spec.get("role", "神平衡")
                acted = any(x.acted_round == self.round and role in x.role
                            for x in self.by_side[side])
                if acted:
                    gain = 0
                    for x in self.by_side[side]:
                        if not x.alive or role not in x.role:
                            continue
                        has_dealt = any(k == "dealt" and (until is None or self.round <= until) and v > 0
                                        for k, v, until in x.mods)
                        has_taken = any(k == "taken" and (until is None or self.round <= until) and v < 0
                                        for k, v, until in x.mods)
                        if has_dealt and has_taken:
                            gain += 2
                        elif has_dealt or has_taken:
                            gain += 1
                    if gain:
                        self._gain_soul(side, min(gain, int(spec.get("max", 6))), sm)
            if "round_end_team_actions" in cfg:
                # 按全阵本完整回合合计出手次数分档回魂（tiers 下标为次数，超出取末档）
                spec = cfg["round_end_team_actions"]
                tiers = spec.get("tiers") or []
                if tiers:
                    total_acts = sum(int(x.used.get(f"_acts:{self.round}", 0))
                                     for x in self.by_side[side])
                    gain = int(tiers[min(total_acts, len(tiers) - 1)])
                    if gain:
                        self._gain_soul(side, gain, sm)
            if (cfg.get("periodic_rounds") and not sm.transformed
                    and self.round % int(cfg["periodic_rounds"]) == 0):
                self._do_transmigrate(sm, int(sm.soul))
            if "round_end" in (cfg.get("check_on") or []):
                self._check_transmigrate(sm)
        for u in list(self.units):
            if u.alive:
                self._fire("round_end", u)
        for u in list(self.units):
            if not u.alive:
                self._fire("round_end_dead", u)
        for x in list(self.units):
            if not x.flags.get("骸笔成界", 0):
                continue
            if self.round < int(x.used.get("_hemi_until", 0) or 0):
                continue
            x.flags.pop("骸笔成界", None)
            absorbed_amt = float(x.used.pop("_hemi_absorbed", 0.0) or 0.0)
            cand = [t for t in self.by_side[x.side] if t.alive or t.uid not in self.contract_uids]
            cand.sort(key=lambda t: (0 if not t.alive else 1, -t.power, t.cell))
            for t in cand[:2]:
                amt = x.base_life * 0.3
                if not t.alive:
                    t.alive = True
                    t.hp = min(t.max_hp, amt)
                    t.shield = 0.0
                    self._log(f"R{self.round} [骸笔成界]结束：令阵亡的{t.name}[{t.side}]复活 {amt:,.0f}")
                else:
                    t.hp = min(t.max_hp, t.hp + amt)
                    self._log(f"R{self.round} [骸笔成界]结束：令{t.name}[{t.side}]恢复 {amt:,.0f}")
            drain = int(absorbed_amt // 2_000_000)
            if drain:
                self._gain_soul("A", -drain, x)
                self._log(f"R{self.round} [骸笔成界]结束：吞噬 {absorbed_amt:,.0f} → 降低敌阵 {drain} 点通灵之魂")
        # 未消耗的[圣像附身]最多保留 1 个完整回合
        for sd in ("A", "B"):
            keep = []
            for item in self.pending_holy_avatar.get(sd, []):
                if isinstance(item, dict):
                    if self.round <= int(item.get("round", self.round)):
                        keep.append(item)
                else:
                    keep.append(item)
            self.pending_holy_avatar[sd] = keep
        self._taboo_check_removal()

    def _apply_stage_rule(self) -> None:
        rule = self.stage.get("rule") or {}
        if not rule:
            return
        applied = False
        for buff in rule.get("role_stat_buffs") or []:
            if not isinstance(buff, dict):
                continue
            roles = buff.get("roles") or ([buff.get("role")] if buff.get("role") else [])
            sides = buff.get("sides") or ([buff.get("side")] if buff.get("side") else ["A", "B"])
            stats = [k for k in (buff.get("stats") or STAT_KEYS) if k in STAT_KEYS]
            mult = float(buff.get("mult", 1.0) or 1.0)
            add = float(buff.get("add", 0.0) or 0.0)
            hit = 0
            for side in sides:
                for u in self.by_side.get(side, []):
                    if not any(str(r) in u.role for r in roles):
                        continue
                    for k in stats:
                        u.st[k] = u.st[k] * mult + add
                    hit += 1
            if hit:
                applied = True
                self._log(
                    f"关卡规则生效：{'+'.join(sides)} 方 {'/'.join(roles)} 职业 "
                    f"{','.join(stats)} ×{mult:g}+{add:,.0f}（{hit} 只）")
        own_add = self.stage.get("own_team_stats_add")
        if isinstance(own_add, dict):
            stats_add = {k: float(v or 0) for k, v in own_add.items()
                         if k in STAT_KEYS and k != "speed"}
            if stats_add:
                for u in self.by_side["A"]:
                    for k, v in stats_add.items():
                        u.st[k] += v
                    if "life" in stats_add:
                        u.hp += stats_add["life"]
                applied = True
                shown = ",".join(f"{k}+{v:,.0f}" for k, v in stats_add.items() if v)
                self._log(f"关卡规则生效：己阵全队 {shown}")
        sm = self._soul_master("A")
        if sm and sm.sid in rule.get("soul_skills_sids", []):
            add = rule.get("stats_add", 0)
            if isinstance(add, dict):
                stats_add = {k: float(v or 0) for k, v in add.items() if k in STAT_KEYS}
                for u in self.by_side["A"]:
                    for k, v in stats_add.items():
                        u.st[k] += v
                    if "life" in stats_add:
                        u.hp += stats_add["life"]
                applied = True
                shown = ",".join(f"{k}+{v:,.0f}" for k, v in stats_add.items() if v)
                self._log(f"关卡规则生效：己阵 {shown}")
            else:
                add_f = float(add or 0)
                for u in self.by_side["A"]:
                    for k in STAT_KEYS:
                        if k == "speed":
                            continue
                        u.st[k] += add_f
                    u.hp += add_f
                applied = True
                self._log(f"关卡规则生效：己阵全属性（不含速度） +{add_f:,.0f}")
        cfg = rule.get("lingchu_lunhui")
        if isinstance(cfg, dict):
            self._lczl_rule = dict(cfg)
            self._lczl_reduction_released = False
            add = float(cfg.get("enemy_stat_add", 0.0) or 0.0)
            taken = float(cfg.get("enemy_taken_mod", 0.0) or 0.0)
            marked_ids = {str(x) for x in (cfg.get("enemy_marked_sids") or [])}
            b_alive = [u for u in self.by_side["B"] if u.alive]
            for u in self.by_side["B"]:
                if u.alive:
                    for k in ("pa", "ma", "pd", "md"):
                        u.st[k] += add
                    if taken:
                        u.mods.append(("taken", taken, None))
            marked = [u for u in b_alive if u.sid in marked_ids]
            if not marked and b_alive:
                marked = [min(b_alive, key=lambda x: x.cell)]
            for u in marked:
                u.flags["敌标记"] = 1
            for u in self.by_side["A"]:
                u.flags.setdefault("轮回历史", 0)
                u.flags.setdefault("轮回当前", 0)
            applied = True
            self._log(f"关卡规则生效：敌阵双攻双防 +{add:,.0f}、减伤 {-taken:.0%}；"
                      f"标记={','.join(u.name for u in marked)}")
        if applied:
            self._stage_rule_applied = True
