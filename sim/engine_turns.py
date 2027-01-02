# -*- coding: utf-8 -*-
"""战斗回合、出手、伤害结算与运行入口 mixin（从 engine.py 拆出，Battle 门面保持兼容）。"""
from __future__ import annotations

from typing import Optional

from engine_types import STAT_KEYS, Unit, elem_mult, era_at_least_lingchu


class BattleTurnsMixin:
    def _make_unit(self, side: str, cell: int, sid: str) -> Unit:
        spec = self.rules["spirits"][sid]
        if spec.get("transform_only"):
            raise ValueError(f"模型 {sid} 是变身模板，不能直接上阵")
        st = {k: float(spec["stats"][k]) for k in STAT_KEYS}
        # 面板覆盖（截图读到的 生命 / 速度）
        panel = None
        if side == "B":
            panel = (self.stage.get("enemy_panel") or {}).get(sid)
        else:
            panel = (self.stage.get("own_panel") or {}).get(sid)
        if panel:
            for k, v in panel.items():
                if k in st:
                    st[k] = float(v)
        # 关卡专属的面板倍率（如职业特训只对己方某职业生效的生命/属性倍率），
        # 在面板覆盖后、battle_start 团队光环前生效；只写关卡草稿，不写模型。
        if side == "A":
            mults = (self.stage.get("own_panel_mult") or {}).get(sid)
            if isinstance(mults, dict):
                for k, m in mults.items():
                    if k in st:
                        st[k] = st[k] * float(m)
        else:
            # 敏感性测试/关卡倍率：只对外推敌方属性，不改模型基础值。
            mults = (self.stage.get("enemy_panel_mult") or {}).get(sid)
            if isinstance(mults, dict):
                for k, m in mults.items():
                    if k in st:
                        st[k] = st[k] * float(m)
            # 致死伤害只能反推出攻击力下界；显式覆盖 min_pa/min_ma，避免模型低估必杀伤害。
            mults = mults if isinstance(mults, dict) else {}
            for k in ("pa", "ma"):
                try:
                    lb = float((panel or {}).get(f"min_{k}"))
                except (TypeError, ValueError):
                    continue
                lb *= float(mults.get(k, 1.0) or 1.0)
                if lb > st[k]:
                    st[k] = lb
        attr = self.attr_override.get((side, sid), spec["attr"])
        pf = spec.get("passive_flags") or {}
        u = Unit(
            uid=self._uid, sid=sid, side=side, cell=cell, name=spec["name"],
            attr=attr, role=spec["role"], power=spec.get("power", 0), st=st,
            standard_passive=bool(pf.get("standard_passive")),
            round_start_full_vigour=bool(pf.get("round_start_full_vigour")),
            primary_negative_immune=bool(pf.get("primary_negative_immune")),
            control_immune=bool(pf.get("control_immune")),
            non_direct_immune=bool(pf.get("non_direct_immune")),
            immune_unstoppable=bool(pf.get("immune_unstoppable")),
        )
        _cp = float(spec.get("curse_power", 0) or 0)
        if _cp > 0:
            u.flags["咒缚之力"] = _cp
        self._uid += 1
        u.base_life = u.st["life"]
        u.hp = u.st["life"]
        if "通灵" in spec["role"] and spec.get("soul"):
            u.soul_master = True
            u.soul_cfg = spec["soul"]
        for rv in spec.get("revives", []):
            u.revives.append(dict(rv))
        u.spec = spec  # type: ignore[attr-defined]
        return u

    def _taboo_accum_add(self, owner: str, key: str, amount: float) -> None:
        if amount <= 0:
            return
        acc = self.taboo_accum.setdefault(owner, {"soul": 0, "value": 0.0})
        if key == "soul":
            acc["soul"] = int(acc.get("soul", 0)) + int(amount)
        else:
            acc["value"] = float(acc.get("value", 0.0)) + float(amount)

    def _taboo_check_removal(self) -> None:
        """双方完整回合结束后，按累计扭转点数提前移除[禁忌领域]。"""
        for side in ("A", "B"):
            if not self._taboo_active(side):
                continue
            acc = self.taboo_accum.get(side) or {"soul": 0, "value": 0.0}
            if int(acc.get("soul", 0)) >= 16 or float(acc.get("value", 0.0)) >= 16_000_000:
                self.taboo_until.pop(side, None)
                self.taboo_accum.pop(side, None)
                self._log(f"R{self.round} {side} 方[禁忌领域]达到累计阈值（魂{int(acc.get('soul', 0))} / 值{float(acc.get('value', 0.0)):,.0f}），移除")

    def _taboo_redirect_targets(self, targets: list[Unit], source: Optional[Unit] = None) -> list[Unit]:
        """敌阵获得灵盾/恢复生命时，将目标改为领域持有侧同横排首位（保留多目标各自映射）。

        source 为产生该战斗效果的单位；词条限定仅对灵初及以上来源的战斗效果生效。
        """
        owner = self._taboo_owner()
        if not owner or self._transmigrate_ctx:
            return targets
        if source is not None and not era_at_least_lingchu(source):
            return targets
        out = []
        for t in targets:
            if t.side == owner:
                mapped = t
            else:
                mapped = self._row_front_unit(owner, t.cell // 3)
                if mapped is None:
                    continue
            out.append(mapped)
        if out != targets:
            self._log(f"R{self.round} [禁忌领域]扭转目标：{[t.name for t in targets]} → {[t.name for t in out]}")
        return out

    def _taboo_true_damage_target(self, t: Unit, source: Optional[Unit] = None) -> Optional[Unit]:
        """己阵受到毁灭伤害时改打敌阵同横排首位存活精灵（无可改目标则仍打原目标）。

        source 为造成该毁灭伤害的单位；词条限定仅对灵初及以上来源的战斗效果生效。
        """
        owner = self._taboo_owner()
        if not owner or t.side != owner:
            return t
        if source is not None and not era_at_least_lingchu(source):
            return t
        foe_side = "B" if owner == "A" else "A"
        f = self._row_front_unit(foe_side, t.cell // 3)
        if f is None:
            return t
        self._log(f"R{self.round} [禁忌领域]毁灭伤害转移：{t.name} → {f.name}")
        return f

    def _wanhua_add_heart(self, n: int) -> None:
        """万化唯心：累计[心象]，每满 3 点触发一次敌阵横排首位灵盾与随机1只连携/回气。"""
        if not self.wanhua:
            return
        self.heart += int(n)
        self._log(f"R{self.round} 敌阵[心象] +{n} → {self.heart}")
        while self.heart >= 3:
            self.heart -= 3
            fronts = self._row_fronts("B")
            for f in fronts:
                f.shield += f.max_hp
                self._log(f"R{self.round} 心象触发：{f.name}[{f.side}] 获得 100% 生命上限灵盾")
            alive = [u for u in self.by_side["B"] if u.alive]
            if alive:
                # 随机 1 只的确定性代理：存活敌阵中双攻最高者（同值取 cell 小者）
                t = max(alive, key=lambda x: (x.top_atk(), -x.cell))
                if self.link_gained["B"] < 4:
                    self.link_gained["B"] += 1
                    t.used["_links"] = t.used.get("_links", 0) + 1
                t.flags["回气储备"] = t.flags.get("回气储备", 0) + 1
                self._log(f"R{self.round} 心象触发：{t.name}[{t.side}] 获得[连携]+[回气储备]")

    def _until(self, op: dict) -> Optional[int]:
        r = op.get("rounds")
        return None if r is None else self.round + int(r)

    def _fiction_upgrade(self, nf: Unit) -> None:
        """[虚构神力]累计 160 万灵盾后逐级强化（第 3 次仅记录，气势/暴击率项未写入 chance）。"""
        total = float(nf.used.get("虚构神力累计", 0.0))
        done = int(nf.used.get("虚构神力强化", 0))
        while done < 3 and total >= 1600000.0 * (done + 1):
            done += 1
            nf.used["虚构神力强化"] = done
            if done == 1:
                # 原文：累计获得160万点灵盾值后，神运奈非利塔回收[虚构神力]并获得强化效果。
                # 回收后持有者不再通过攻击/受击继续获得虚构神力灵盾。
                for u in self.by_side.get(nf.side, []):
                    if u.flags.pop("虚构神力", None) is not None:
                        self._log(f"R{self.round} [虚构神力]回收：{u.name}[{u.side}] 失去[虚构神力]")
                self._log(f"R{self.round} [虚构神力]第1次强化：命中/破击/暴击率+200%（引擎仅记录）")
            elif done == 2:
                nf.flags["虚构领域"] = 4
                self._log(f"R{self.round} [虚构神力]第2次强化：释放[虚构领域]（4 次 80 万致命护盾）")
            else:
                nf.flags["虚构领域强化"] = 1
                self._log(f"R{self.round} [虚构神力]第3次强化：虚构领域强化（每损 40 万灵盾获 1 点[心化万象]）")

    def _fire_team_after_heal(self, healed: Unit, src: Unit) -> None:
        for a in list(self.by_side[healed.side]):
            if a.alive:
                self._fire("team_after_heal", a, {"src": src, "healed": healed})

    def _check_focus_removal(self, u: Unit) -> None:
        if u.focus_until is None or self.round > u.focus_until:
            return
        removed = False
        if (u.focus_remove_below is not None
                and u.hp < u.max_hp * float(u.focus_remove_below)):
            removed = True
        if (u.focus_remove_shield is not None
                and u.shield <= float(u.focus_remove_shield) + 1e-6):
            removed = True
        if removed:
            self._log(f"R{self.round} {u.name}[{u.side}] [集中]移除")
            u.focus_until = None
            u.focus_src = None
            u.focus_remove_below = None
            u.focus_remove_shield = None

    @staticmethod
    def _is_hero_aura_trigger(tr: dict) -> bool:
        ops = tr.get("do") or []
        has_add = any(op.get("op") == "stat_add" and op.get("who") == "team" for op in ops)
        has_mod = any(op.get("op") in ("mod_dealt", "mod_taken") and op.get("who") == "team" for op in ops)
        return has_add and has_mod

    @staticmethod
    def _is_hero_aura_op(op: dict) -> bool:
        return (op.get("op") == "stat_add" and op.get("who") == "team") or (
            op.get("op") in ("mod_dealt", "mod_taken") and str(op.get("who", "")).startswith("team"))

    def _fire(self, event: str, unit: Unit, ctx: Optional[dict] = None,
              hero_aura_filter: Optional[bool] = None) -> None:
        ctx = dict(ctx or {})
        trigs = unit.spec.get("triggers") or []
        for i, tr in enumerate(trigs):  # type: ignore[attr-defined]
            if tr.get("on") != event:
                continue
            if event == "battle_start" and hero_aura_filter is not None:
                is_aura = self._is_hero_aura_trigger(tr)
                if is_aura != hero_aura_filter:
                    continue
            if not self._cond_ok(tr.get("cond"), unit, ctx):
                continue
            # 同一侧只能有一个英雄技光环生效：若己方已有英雄光环，后续英雄单位只执行自身效果，不再叠加团队光环。
            skip_aura = False
            if event == "battle_start" and self._is_hero_aura_trigger(tr):
                if self._hero_aura_applied.get(unit.side):
                    skip_aura = True
                else:
                    self._hero_aura_applied[unit.side] = True
            for j, op in enumerate(tr.get("do", [])):
                if skip_aura and self._is_hero_aura_op(op):
                    continue
                self._do_op(op, unit, ctx, tag=f"{event}:{i}:{j}")

    def _on_stunned(self, t: Unit) -> None:
        """敌阵精灵首次 / 后续获得无法行动 → 伏妖方回魂；并触发敌方的 enemy_stunned。"""
        for x in self.foes(t):
            self._fire("enemy_stunned", x, {"stunned": t})
        sm = self._soul_master("B" if t.side == "A" else "A")
        if sm and sm.soul_cfg and "on_enemy_stun" in sm.soul_cfg:
            if not t.flags.get("soul_stun_used"):
                t.flags["soul_stun_used"] = True
                self._gain_soul(sm.side, int(sm.soul_cfg["on_enemy_stun"]), sm)
            else:
                self._gain_soul(sm.side, int(sm.soul_cfg.get("on_enemy_stun_after", 0)), sm)

    def _gain_soul(self, side: str, delta: int, source: Optional[Unit] = None) -> None:
        owner = self._taboo_owner()
        if owner and (source is None or era_at_least_lingchu(source)):
            orig_side = side
            if owner == "A":
                if side == "B" and delta > 0:
                    side = "A"
                elif side == "A" and delta < 0:
                    side = "B"
            elif owner == "B":
                if side == "A" and delta > 0:
                    side = "B"
                elif side == "B" and delta < 0:
                    side = "A"
            if side != orig_side:
                self._taboo_accum_add(owner, "soul", abs(int(delta)))
                self._log(f"R{self.round} [禁忌领域]扭转通灵之魂：{orig_side} {delta:+d} → {side}")
        sm = self._soul_master(side)
        if not sm or not sm.soul_cfg:
            return
        if sm.soul_cfg.get("periodic_rounds") and sm.transformed:
            return
        sm.soul = max(0, sm.soul + delta)
        if "soul_cap" in sm.soul_cfg:
            sm.soul = min(sm.soul, int(sm.soul_cfg["soul_cap"]))
        # 周期通灵 / 指定时机通灵：存活时不在加魂瞬间检查，由回合结束或本回合时机钩子触发；
        # 通灵师自身已阵亡且满魂时仍立即触发（恢复20%生命并出手）。
        if sm.alive and (sm.soul_cfg.get("periodic_rounds") or sm.soul_cfg.get("check_on")):
            return
        self._check_transmigrate(sm)

    def _do_transmigrate(self, sm: Unit, consumed: int) -> None:
        sm.soul -= int(consumed)
        sm.heal_decay.clear()
        was_dead = not sm.alive
        if was_dead:
            # 通灵技原文：若自身死亡，则改为恢复20%生命值并立刻出手1次（不获得30%灵盾）
            sm.alive = True
            sm.hp = max(1.0, sm.max_hp * 0.2)
            sm.shield = 0.0
            sm.dots.clear()
            sm.stun = 0
            sm.confuse = 0
            sm.taunt = 0
            sm.focus_until = None
            sm.focus_src = None
            sm.focus_remove_below = None
            sm.focus_remove_shield = None
            sm.transformed = True
            self._log(f"R{self.round} {sm.name}[{sm.side}] 阵亡通灵复活（20%）")
            self._fire("after_revive", sm)
        else:
            sm.shield += 0.3 * sm.max_hp
            sm.transformed = True
            self._log(f"R{self.round} {sm.name}({sm.side}) 通灵（消耗 {int(consumed)} 魂）")
        self._trans_counts[self.round] = int(self._trans_counts.get(self.round, 0)) + 1
        trans_round_count = self._trans_counts[self.round]
        # 通灵师触发通灵获得的灵盾/生命值不被[禁忌领域]扭转。
        self._transmigrate_ctx = True
        try:
            self._fire("after_transmigrate", sm, {"consumed": int(consumed), "was_dead": was_dead})
        finally:
            self._transmigrate_ctx = False
        for x in list(self.units):
            if x.alive:
                self._fire("any_transmigrate", x,
                           {"soul_master": sm, "side": sm.side, "round_count": trans_round_count})
        sm.in_trans_turn = True
        try:
            self._take_turn(sm)  # 通灵后立刻出手 1 次
        finally:
            sm.in_trans_turn = False

    def _pick_targets(self, att: Unit, skill: dict) -> list[Unit]:
        foes = self._visible_foes(att)
        if not foes:
            return []
        # 嘲讽 > 集中 > 目标策略
        taunters = [f for f in foes if f.taunt > 0]
        if taunters:
            return [taunters[0]]
        focused = [f for f in foes if f.focus_until is not None and self.round <= f.focus_until]
        if focused:
            return [focused[0]]

        n = int(skill.get("targets", 1)) + int(att.flags.get("wide_strike", 0))
        mode = skill.get("mode")

        def key_single(f: Unit):
            if self.policy == "threat":
                return (-f.top_atk(), f.eff(), f.cell)
            if self.policy == "soul":
                return (0 if f.soul_master else 1, f.eff(), f.cell)
            return (f.eff(), -f.top_atk(), f.cell)

        if mode == "row_last":
            # 官方词条「攻击目标所在横排最后1位精灵」：先按当前策略选基础目标，再取同横排最后位
            # （A 侧前排为每行最右，最后位为每行最左；B 侧前排为每行最左，最后位为每行最右）。
            if self.policy == "random":
                base = self.rng.choice(foes)
            elif self.policy == "column":
                col = att.cell % 3
                same_col = [f for f in foes if f.cell % 3 == col]
                base = (min(same_col, key=lambda f: (f.cell // 3, f.cell))
                        if same_col else self.rng.choice(foes))
            else:
                base = min(foes, key=key_single)
            row = [f for f in foes if f.cell // 3 == base.cell // 3]
            return [max(row, key=lambda f: f.cell) if base.side == "B"
                    else min(row, key=lambda f: f.cell)]

        if mode is None and self.policy == "random":
            # 实战中「攻击1位精灵」的未指定目标在存活敌方间随机；按固定种子从 self.rng 抽取，保证可复现
            if n <= 1:
                return [self.rng.choice(foes)]
            pool = list(foes)
            self.rng.shuffle(pool)
            return pool[:max(1, min(n, len(pool)))]

        if mode is None and self.policy == "column":
            # 服务端日志观测：无特殊索敌模式的单体攻击优先同列站位最前者（x 相同、y 小到大），
            # 同列无存活目标时在存活敌方间随机（按固定种子可复现）。
            col = att.cell % 3
            same_col = [f for f in foes if f.cell % 3 == col]
            if n <= 1:
                if same_col:
                    return [min(same_col, key=lambda f: (f.cell // 3, f.cell))]
                return [self.rng.choice(foes)]
            if same_col:
                front = sorted(same_col, key=lambda f: (f.cell // 3, f.cell))[:max(1, n)]
                rest = [f for f in foes if f not in front]
                if len(front) < max(1, n):
                    self.rng.shuffle(rest)
                    front += rest[:max(1, n) - len(front)]
                return front
            pool = list(foes)
            self.rng.shuffle(pool)
            return pool[:max(1, min(n, len(pool)))]

        if mode == "lowest_power_enemy":
            return sorted(foes, key=lambda f: (f.power, f.cell))[:max(1, n)]

        if mode == "highest_power_enemy":
            return sorted(foes, key=lambda f: (-f.power, f.cell))[:max(1, n)]
        if mode == "lowest_hp_enemy":
            return sorted(foes, key=lambda f: (f.hp, f.cell))[:max(1, n)]

        if mode == "enemy_last":
            return sorted(foes, key=lambda f: -f.cell)[:max(1, n)]

        if mode == "prefer_active":
            # 优先攻击可以行动（无无法行动）的精灵
            return sorted(foes, key=lambda f: (1 if f.stun > 0 else 0,) + key_single(f))[:max(1, n)]

        if mode == "all":
            return list(foes)

        if mode == "front_each_row":
            out = []
            for r in range(3):
                row = [f for f in foes if f.cell // 3 == r]
                if row:
                    out.append(min(row, key=lambda f: f.cell))
            return out

        if n <= 1:
            return [min(foes, key=key_single)]

        if mode == "row":
            # 同一横排，最多 n 位
            rows = {}
            for f in foes:
                rows.setdefault(f.cell // 3, []).append(f)
            best_row, best_key = None, None
            for r, fs in rows.items():
                fs_sorted = sorted(fs, key=key_single)[:n]
                k = (sum(x.eff() for x in fs_sorted), r)
                if best_key is None or k < best_key:
                    best_key, best_row = k, fs_sorted
            return best_row

        if mode == "col":
            # 同一纵列，最多 n 位
            cols = {}
            for f in foes:
                cols.setdefault(f.cell % 3, []).append(f)
            best_col, best_key = None, None
            for c, fs in cols.items():
                fs_sorted = sorted(fs, key=key_single)[:n]
                k = (sum(x.eff() for x in fs_sorted), c)
                if best_key is None or k < best_key:
                    best_key, best_col = k, fs_sorted
            return best_col

        if mode == "adjacent":
            # 主目标 + 离主目标最近的其余目标
            first = min(foes, key=key_single)
            fr, fc = first.cell // 3, first.cell % 3
            rest = sorted([f for f in foes if f.uid != first.uid],
                          key=lambda f: (abs(f.cell // 3 - fr) + abs(f.cell % 3 - fc), f.eff(), f.cell))
            return [first] + rest[:max(0, n - 1)]

        return sorted(foes, key=key_single)[:n]

    def _damage(self, att: Unit, dfd: Unit, skill: dict, crit: bool = False) -> float:
        use = skill.get("use", "pa")
        atk = att.st[use]
        dfn = dfd.st["pd" if use == "pa" else "md"]
        raw = max(0.0, atk - dfn) * float(skill["mult"]) + 0.05 * atk
        flat = sum(v for k, v, until in att.mods
                   if k == "flat" and (until is None or self.round <= until))
        flat_taken = sum(v for k, v, until in dfd.mods
                         if k == "flat_taken" and (until is None or self.round <= until))
        flat = max(0.0, flat - flat_taken)
        if flat:
            raw += float(skill["mult"]) * 100.0 * flat
        k = elem_mult(att.attr, dfd.attr)
        if k < 1.0 and att.spec.get("no_disadvantage"):
            k = 1.0
        k *= max(0.05, 1.0 + att.mod_sum("dealt", self.round)
                 + sum(v for kk, v, h in att.hit_mods if kk == "dealt" and h > 0))
        # [受伤降低] 等减伤叠加后按原文上限 60% 生效（受伤倍率不得低于 0.4）。
        k *= max(0.4, 1.0 + dfd.mod_sum("taken", self.round)
                 + sum(v for kk, v, h in dfd.hit_mods if kk == "taken" and h > 0))
        if crit:
            # 暴击：基础 2 倍 + 本次出手快照的暴伤提升
            k *= 2.0 + float(att.used.get("_crit_bonus_this_action", 0.0))
        return raw * k

    def _consume_immune(self, dfd: Unit, att: Unit, mult: float, tag: str) -> None:
        """消耗 1 层免疫：记录累计免疫倍率（满 600% 触发一次）并触发 immune_triggered。"""
        dfd.immune -= 1
        self._log(f"R{self.round} {att.name}→{dfd.name} {tag}")
        self.immune_pool[dfd.side] = self.immune_pool.get(dfd.side, 0.0) + float(mult) * 100.0
        self._fire("immune_triggered", dfd, {"attacker": att, "mult": mult})
        while self.immune_pool[dfd.side] >= 600.0:
            self.immune_pool[dfd.side] -= 600.0
            for a in self.by_side[dfd.side]:
                if a.alive:
                    self._fire("immune_pool_full", a, {"src": dfd})
        sm = self._soul_master(dfd.side)
        cfg = sm.soul_cfg if (sm and sm.alive and sm.soul_cfg) else None
        pool_cfg = cfg.get("immune_pool") if cfg else None
        if pool_cfg:
            thr = float(pool_cfg.get("threshold", 600))
            gain = int(pool_cfg.get("soul_gain", 0))
            self.soul_immune_pool[dfd.side] = self.soul_immune_pool.get(dfd.side, 0.0) + float(mult) * 100.0
            while self.soul_immune_pool[dfd.side] >= thr:
                self.soul_immune_pool[dfd.side] -= thr
                if gain:
                    self._gain_soul(dfd.side, gain, sm)
                self._fire("soul_immune_pool_full", sm, {"src": dfd})

    def _hit(self, att: Unit, dfd: Unit, skill: dict, kind: str = "normal") -> bool:
        if not dfd.alive:
            return False
        if skill.get("no_damage"):
            self._log(f"R{self.round} {att.name} [{skill.get('label', '')}] 辅助（无攻击伤害）")
            return False
        mult = float(skill["mult"])
        elem = elem_mult(att.attr, dfd.attr)
        # 闪避：受击方闪避率 - 攻击方命中率；闪避成功则本次攻击完全落空
        dodge_chance = float(dfd.chance.get("dodge_rate", 0.0)) - float(att.chance.get("hit_rate", 0.0))
        if not skill.get("ignore_dodge") and self._roll_chance("dodge", dodge_chance):
            self._log(f"R{self.round} {att.name}[{att.side}{att.cell}]→{dfd.name}[{dfd.side}{dfd.cell}] 闪避")
            return False
        # 免疫（次数盾）
        if dfd.immune > 0:
            self._consume_immune(dfd, att, mult, "被免疫")
            return False
        # 受击前触发（如 药郎 [渡劫金丹]：倍率≥400% 则获得免疫）
        bctx = {"attacker": att, "defender": dfd, "mult": mult, "elem": elem}
        self._fire("before_damage", dfd, bctx)
        # 全队受击前触发（如 坎德尔 [烛烬永燃]：己阵精灵受到伤害前…）
        for a in self.by_side[dfd.side]:
            if a.alive:
                self._fire("ally_before_damage", a, bctx)
        blocked = bool(dfd.used.pop("_blocked_this_hit", 0))
        if not blocked:
            block_chance = float(dfd.chance.get("block_rate", 0.0)) - float(att.chance.get("pierce_rate", 0.0))
            blocked = self._roll_chance("block", block_chance)
        if dfd.immune > 0:
            self._consume_immune(dfd, att, mult, "被免疫(受击前获得)")
            return False

        # 暴击：显式[暴击蓄力·100%]必暴；否则按攻击方暴击率 - 受击方防暴率掷骰
        crit = bool(att.used.get("_crit_guaranteed_this_action"))
        if not crit:
            crit_chance = float(att.chance.get("crit_rate", 0.0)) - float(dfd.chance.get("anti_crit_rate", 0.0))
            crit = self._roll_chance("crit", crit_chance)
        dmg = self._damage(att, dfd, skill, crit=crit)
        if dfd.hit_guards:
            keep = []
            for g in dfd.hit_guards:
                if g["hits"] <= 0:
                    continue
                dmg *= (1.0 - g["reduce"])
                g["hits"] -= 1
                self._log(f"R{self.round} {dfd.name}[{dfd.side}] 受击守卫减伤 {g['reduce']:.0%}（剩 {g['hits']} 次）")
                if g["soul_drain"]:
                    self._gain_soul(att.side, -g["soul_drain"], dfd)
                if g["hits"] > 0:
                    keep.append(g)
            dfd.hit_guards = keep
        if blocked:
            dmg *= 0.5
        hemi_owner = None
        if att.side == "A" and dfd.side == "B" and mult <= 2.0 + 1e-9:
            for x in self.by_side["B"]:
                if x.flags.get("骸笔成界", 0) and self.round <= int(x.used.get("_hemi_until", 0) or 0):
                    hemi_owner = x
                    break
        if hemi_owner is not None:
            hemi_owner.used["_hemi_absorbed"] = float(hemi_owner.used.get("_hemi_absorbed", 0.0)) + dmg
            self._log(f"R{self.round} [骸笔成界] 吞噬 {att.name}→{dfd.name} 的 {dmg:,.0f} 伤害（累计 {hemi_owner.used['_hemi_absorbed']:,.0f}）")
            dmg = 0.0
        self._record_damage(att.side, dmg)
        # 受到致命伤害前（如 [虚构灵力]：获得 200 万点灵盾值）
        if dfd.hp + dfd.shield + 1e-6 < dmg:
            fctx = {"attacker": att, "defender": dfd, "mult": mult,
                    "incoming": dmg, "skill": skill, "kind": kind}
            self._fire("before_fatal", dfd, fctx)
            for a in list(self.by_side[dfd.side]):
                if a.alive:
                    self._fire("team_before_fatal", a, fctx)
        if att.hit_mods:
            for hm in att.hit_mods:
                if hm[0] == "dealt":
                    hm[2] -= 1
            att.hit_mods = [hm for hm in att.hit_mods if hm[2] > 0]
        absorbed = min(dfd.shield, dmg)
        dfd.shield -= absorbed
        rest = dmg - absorbed
        dfd.hp -= rest
        self._check_focus_removal(dfd)
        if dfd.hit_mods:
            for hm in dfd.hit_mods:
                hm[2] -= 1
            dfd.hit_mods = [hm for hm in dfd.hit_mods if hm[2] > 0]
        tags = (" 暴击" if crit else "") + (" 格挡" if blocked else "")
        self._log(f"R{self.round} {att.name}[{att.side}{att.cell}]→{dfd.name}[{dfd.side}{dfd.cell}] "
                  f"x{mult:g} dmg={dmg:,.0f} (盾{absorbed:,.0f}) hp={max(0, dfd.hp):,.0f}/{dfd.max_hp:,.0f}{tags}")
        if self.wanhua and att.side == "A" and dfd.side == "B" and elem <= 1.0:
            # 规则4：敌阵精灵受到非克制攻击后获得1点[心象]
            self._wanhua_add_heart(1)
        if elem > 1.0:
            # 属性克制的攻击伤害累计（究：通灵魂 / 降敌阵魂）
            att.used["_counter_acc"] = att.used.get("_counter_acc", 0.0) + mult * 100.0
            self.counter_pool[att.side] += mult * 100.0
            sm = self._soul_master(att.side)
            cs = (sm.soul_cfg or {}).get("counter_soul") if (sm and sm.alive) else None
            if cs:
                per = float(cs["per"])
                while self.counter_pool[att.side] >= per:
                    self.counter_pool[att.side] -= per
                    self._gain_soul(att.side, int(cs["gain"]), sm)
        if dfd.hp <= 0:
            self._kill(dfd, att)
        if dfd.alive:
            # [免疫之力] 等：累计失去 1 个生命上限的生命值触发一次
            pool = float(dfd.used.get("_loss_pool", 0.0)) + max(0.0, rest)
            while dfd.alive and pool >= dfd.max_hp:
                pool -= dfd.max_hp
                self._fire("loss_pool_full", dfd, {"loss": rest})
            dfd.used["_loss_pool"] = pool
            self._fire("after_damaged", dfd,
                       {"attacker": att, "elem": elem, "kind": kind, "skill": skill, "mult": mult,
                        "hp_loss": rest, "blocked": blocked})
        dctx = {"attacker": att, "defender": dfd, "elem": elem, "kind": kind, "skill": skill,
                "mult": mult, "hp_loss": rest, "blocked": blocked}
        for a in self.by_side[dfd.side]:
            if a.alive:
                self._fire("ally_damaged", a, dctx)
        if att.alive:
            hctx = {"target": dfd, "attacker": att, "kind": kind, "skill": skill,
                    "mult": mult, "elem": elem, "hp_loss": rest, "crit": bool(crit)}
            self._fire("after_hit", att, hctx)
            for a in list(self.by_side[att.side]):
                if a.alive:
                    self._fire("team_after_hit", a, hctx)
        return True

    def _kill(self, u: Unit, killer: Optional[Unit] = None) -> None:
        if not u.alive:
            return
        # 首次死亡回魂在复活分支前结算：死亡复生立即救回仍属于首次死亡
        self._first_death_soul(u)
        # 复活（死亡复生 / 天命技复活）
        for rv in u.revives:
            if rv.get("times", 0) > 0:
                rv["times"] -= 1
                u.alive = True
                u.hp = max(1.0, u.max_hp * float(rv["pct"]))
                u.shield = 0.0
                u.dots.clear()
                u.focus_until = None
                u.focus_src = None
                u.focus_remove_below = None
                u.focus_remove_shield = None
                u.taunt = 0
                u.stun = 0
                u.confuse = 0
                self._log(f"R{self.round} {u.name}[{u.side}] 复活 ({rv['pct']:.0%}, 剩 {rv['times']} 次)")
                self._fire("after_revive", u)
                return
        u.alive = False
        u.hp = 0.0
        u.shield = 0.0
        for x in self.units:
            if not x.flags.get("噬神灵界", 0):
                continue
            if int(x.used.get("_tunshi_deaths", 0)) >= 4:
                continue
            x.used["_tunshi_deaths"] = int(x.used.get("_tunshi_deaths", 0)) + 1
            x.flags["吞噬灵力"] = int(x.flags.get("吞噬灵力", 0)) + 1
            if int(x.flags.get("吞噬灵力", 0)) >= 5:
                x.flags["吞噬灵力"] = int(x.flags["吞噬灵力"]) - 2
                x.used["_hemi_until"] = max(int(x.used.get("_hemi_until", 0) or 0), self.round + 2)
                x.flags["骸笔成界"] = 1
                self._log(f"R{self.round} {x.name}[{x.side}] 消耗2点[吞噬灵力]令己阵获得[骸笔成界]（至 R{x.used['_hemi_until']}）")
        for cu in self.contracts_by_owner.get(u.sid, []):
            if cu.alive:
                cu.alive = False
                cu.hp = 0.0
                cu.shield = 0.0
                self._log(f"R{self.round} {cu.name}[{cu.side}] 随契约主人阵亡")
        u.focus_until = None
        u.focus_src = None
        u.focus_remove_below = None
        u.focus_remove_shield = None
        u.taunt = 0
        u.confuse = 0
        for x in self.units:            # 「死亡时移除」的[集中·全体]
            if x.focus_src == u.uid:
                x.focus_until = None
                x.focus_src = None
                x.focus_remove_below = None
                x.focus_remove_shield = None
        self._log(f"R{self.round} {u.name}[{u.side}] 阵亡")
        if (u.side == "B" and u.flags.get("敌标记", 0)
                and isinstance(getattr(self, "_lczl_rule", None), dict)
                and not self._lczl_reduction_released):
            self._lczl_reduction_released = True
            rel = float(self._lczl_rule.get("marked_death_release", 0.15) or 0.15)
            for e in self.by_side["B"]:
                if e.alive:
                    e.mods.append(("taken", rel, None))
            self._log(f"R{self.round} 规则：敌阵标记精灵首次阵亡，敌阵减伤降低 {rel:.0%}")
        # 阵亡者身上带[因缘果报]等标记时，给同阵持有 flag_death_gain 配置的友军发层数
        for a in self.by_side[u.side]:
            cfg = a.spec.get("flag_death_gain") if a.alive else None  # type: ignore[attr-defined]
            if not cfg:
                continue
            fname = cfg.get("flag", "")
            if u.flags.get(fname, 0) > 0 and not u.used.get("fdg:" + fname):
                u.used["fdg:" + fname] = 1
                a.flags[cfg["name"]] = a.flags.get(cfg["name"], 0) + int(cfg.get("per", 1))
        for x in self.foes(u):
            self._fire("enemy_death", x, {"dead": u, "killer": killer})
        for x in self.by_side[u.side]:
            if x.alive:
                self._fire("ally_death", x, {"dead": u, "killer": killer})
        self._fire("on_death", u)

    def _opening_turn_kind(self, u: Unit) -> str:
        """首次行动的气势判定：服务端日志实际气势优先，其次星神开局势能/回气储备。

        标准被动/原文含「大回合开始时（自身）恢复满气势（第 1 大回合除外）」的精灵，
        从第 2 大回合起即使首次主行动也按满气势超杀。
        """
        need = 100  # 超杀统一 100 气势；神攻 150 是气势上限，不是超杀门槛
        if self.round >= 2 and u.round_start_full_vigour:
            return "super"
        if u.flags.get("初始气势") is not None:
            if int(u.flags["初始气势"]) >= need:
                return "super"
            if u.flags.get("回气储备", 0) > 0:
                u.flags["回气储备"] -= 1
                return "super"
            return "normal"
        if u.flags.get("开局势能", 0) > 0:
            if 50 + u.flags["开局势能"] >= need:
                return "super"
        if u.flags.get("回气储备", 0) > 0:
            u.flags["回气储备"] -= 1   # [回气储备]：出手前气势不足 100 则恢复至 100 → 第 1 回合也能超杀
            return "super"
        return "normal"

    def _apply_holy_avatar_pending(self, u: Unit) -> None:
        """[圣像现世]：让敌阵下 1 位出手精灵获得 1 次[圣像附身]；可消耗 480[抵抗之力]无效。"""
        q = self.pending_holy_avatar.get(u.side) or []
        if not q:
            return
        item = q.pop(0)
        if isinstance(item, dict):
            src_uid = item.get("src")
            cost = float(item.get("resist_cost", 480))
            applied_round = int(item.get("round", self.round))
        else:
            src_uid = item
            cost = 480.0
            applied_round = self.round
        if self.round > applied_round + 1:
            self._log(f"R{self.round} {u.name}[{u.side}] 的[圣像附身]已超过1个完整回合失效")
            return
        have = float(u.flags.get("抵抗之力", 0) or 0)
        if have + 1e-6 >= cost:
            u.flags["抵抗之力"] = have - cost
            self._log(f"R{self.round} {u.name}[{u.side}] 消耗 {cost:g} [抵抗之力]令[圣像附身]无效（剩 {have - cost:g}）")
            return
        u.flags["圣像附身"] = int(u.flags.get("圣像附身", 0)) + 1
        u.used["_holy_avatar_src"] = src_uid
        self._log(f"R{self.round} {u.name}[{u.side}] 获得[圣像附身]（来源 uid={src_uid}）")

    def _do_holy_avatar_turn(self, u: Unit, main: bool = False) -> None:
        """[圣像附身]完整出手：出手无效果；出手后按正式服词条结算修伯里斯与强化。"""
        if int(u.flags.get("圣像附身", 0)) > 0:
            u.flags["圣像附身"] = int(u.flags.get("圣像附身", 0)) - 1
        src_uid = u.used.pop("_holy_avatar_src", None)
        if main:
            self.action_trace.append({
                "round": self.round, "side": u.side, "cell": u.cell,
                "sid": u.sid, "name": u.name, "kind": "holy_avatar",
            })
        # 根据「己阵化身为无面圣像的次数」结算（按附身目标所在阵营计数）
        cnt = int(self.holy_avatar_counts.get(u.side, 0)) + 1
        self.holy_avatar_counts[u.side] = cnt
        self._log(f"R{self.round} {u.name}[{u.side}] [圣像附身] 化身无面圣像（该侧第 {cnt} 次）：出手无效果")
        src = None
        for x in self.units:
            if x.uid == src_uid:
                src = x
                break
        if src is not None:
            # 灵初修伯里斯令自身受到自身350%双攻最大值的毁灭伤害（可被[禁忌领域]转移）
            dmg = src.top_atk() * 3.5
            target = src
            if src.alive:
                target = self._taboo_true_damage_target(src, src) or src
                if target is not src:
                    owner = self._taboo_owner()
                    if owner:
                        self._taboo_accum_add(owner, "value", dmg)
                self._record_damage(src.side, dmg)
                absorbed = min(target.shield, dmg)
                target.shield -= absorbed
                target.hp -= (dmg - absorbed)
                self._check_focus_removal(target)
                self._log(f"R{self.round} {src.name}[{src.side}] 自身毁灭伤害→{target.name} {dmg:,.0f} hp={max(0.0, target.hp):,.0f}")
                if target.hp <= 0:
                    self._kill(target, src)
            if src.alive:
                # 若修伯里斯释放了[禁忌领域]，领域额外延长1个完整回合
                if self._taboo_active(src.side):
                    self.taboo_until[src.side] = int(self.taboo_until.get(src.side, 0)) + 1
                    self._log(f"R{self.round} [圣像附身] [禁忌领域]延长1回合（至 R{self.taboo_until[src.side]}）")
                # 按己阵化身为无面圣像次数给修伯里斯强化（仅第1/2/3次）
                if cnt == 1:
                    src.chance["crit_rate"] = round(float(src.chance.get("crit_rate", 0.0)) + 0.30, 6)
                    self._log(f"R{self.round} [圣像附身]第1次：{src.name}[{src.side}] 暴击率提升30%")
                elif cnt == 2:
                    src.used["_inspire_add"] = float(src.used.get("_inspire_add", 0.0)) + 4.0
                    self._log(f"R{self.round} [圣像附身]第2次：{src.name}[{src.side}] 获得[战意激增·400%]")
                elif cnt == 3:
                    amt = src.base_life * 0.5
                    before_hp = src.hp
                    src.hp = min(src.max_hp, src.hp + amt)
                    self._log(f"R{self.round} [圣像附身]第3次：{src.name}[{src.side}] 恢复50%基础生命 + 获得[连携]")
                    if src.hp > before_hp + 1e-9:
                        self._fire("after_heal", src, {"src": src})
                    self._grant_holy_link(src)
                else:
                    self._log(f"R{self.round} [圣像附身]第{cnt}次：正式服词条只定义第1/2/3次强化，后续不重复结算")
        u.acted_round = self.round
        self.act_count[u.side] = self.act_count.get(u.side, 0) + 1

    def _take_turn(self, u: Unit, main: bool = False, force_kind: Optional[str] = None) -> None:
        if self._deadline_hit() or not u.alive:
            return
        if u.stun > 0:
            u.stun -= 1
            self._log(f"R{self.round} {u.name}[{u.side}] 无法行动（剩余 {u.stun}）")
            return
        self._apply_holy_avatar_pending(u)
        if int(u.flags.get("圣像附身", 0)) > 0:
            self._do_holy_avatar_turn(u, main=main)
            return
        # 实测服务端战报（灵初正理）：[轮回] 标记只用于记录“已获得过”，
        # 被标记的己阵非通灵师仍会正常出手，不能在这里跳过行动。
        if force_kind in ("normal", "super"):
            kind = force_kind
        elif self.turn_mode == "cycle":
            if u.used.get("_main_turns", 1) <= 1:
                kind = self._opening_turn_kind(u)
            else:
                kind = "super"
        else:
            kind = "super" if self.round >= 2 else "normal"
            if kind == "normal" and self.round <= 1:
                kind = self._opening_turn_kind(u)
        if kind == "super" and u.flags.get("超杀封印", 0) > 0:
            u.flags["超杀封印"] -= 1   # [超杀封印]：本次出手只能释放普攻
            self._log(f"R{self.round} {u.name}[{u.side}] [超杀封印] 改为释放普攻")
            kind = "normal"
        if main:
            self.action_trace.append({
                "round": self.round, "side": u.side, "cell": u.cell,
                "sid": u.sid, "name": u.name, "kind": kind,
            })
        reserved = False
        if u.flags.get("连携储备", 0) > 0:   # [连携储备]：下 1 次出手后，获得[连携]
            u.flags["连携储备"] -= 1
            reserved = True
        skill = self._skill_for(u, kind)
        assumptions = u.spec.get("model_assumptions") or []
        if assumptions and not skill.get("no_damage"):
            self.assumption_uses.append({
                "round": self.round, "side": u.side, "cell": u.cell,
                "modelSid": str(u.spec.get("_model_sid") or u.sid),
                "name": u.name, "kind": kind, "mainTurn": bool(main),
                "alreadyActedThisRound": u.acted_round == self.round,
                "assumptions": [str(x) for x in assumptions],
            })
        elite_strike = bool(self.wanhua and "精英狩猎" in (self.stage.get("modes") or [])
                            and u is self.elite)
        if elite_strike:
            skill = dict(skill)
            skill.update({"label": "精英狩猎·横排首位", "use": "pa", "targets": 3,
                          "split_total": 18.0})
        if u.flags.get("纵列强击", 0) > 0:
            # [纵列强击]：下 1 次出手改为攻击 1 纵列，合计造成 300% 伤害
            u.flags["纵列强击"] -= 1
            skill = dict(skill)
            skill.update({"targets": 3, "mode": "col", "split_total": 3.0})
        insp = float(u.used.pop("_inspire_add", 0.0) or 0.0)
        if insp:
            skill = dict(skill)
            skill["mult"] = float(skill.get("mult", 1.0)) + insp
            self._log(f"R{self.round} {u.name}[{u.side}] [战意激增] 本次攻击倍率 +{insp:g} → {skill['mult']:g}")
        u.used["_counter_acc"] = 0.0
        if u.confuse > 0:
            # [灵力迷惑]：本次出手的全部目标改为自身
            u.confuse -= 1
            self._log(f"R{self.round} {u.name}[{u.side}] [灵力迷惑] 改为攻击自身")
            targets = [u]
        elif elite_strike:
            # 万化唯心规则3：敌阵精英每次出手固定攻击己阵各横排首位
            targets = self._row_fronts("A")
            self._log(f"R{self.round} {u.name}[{u.side}{u.cell}] 精英狩猎：攻击己阵各横排首位（合计1800%）")
            self._fire("before_act", u, {"skill": skill, "kind": kind,
                                         "target": targets[0] if targets else None,
                                         "targets": list(targets)})
        else:
            targets = self._pick_targets(u, skill)
            self._fire("before_act", u, {"skill": skill, "kind": kind,
                                         "target": targets[0] if targets else None,
                                         "targets": list(targets)})
            targets = self._pick_targets(u, skill)  # before_act 可能改了状态（如[嘲讽]），重取
        for a in self.by_side[u.side]:
            if a.alive:
                self._fire("ally_before_act", a, {"actor": u, "targets": list(targets),
                                                  "skill": skill, "kind": kind})
        # 本次完整出手的显式必暴/暴伤提升快照（同类[暴击蓄力]只取数值最高 1 个）。
        # chance.crit_rate 的随机暴击在每次命中时按固定种子单独掷骰，并受目标防暴率抵扣。
        crit_guaranteed = any(float(v) >= 1.0 - 1e-9 for v in u.crit_charge)
        u.used["_crit_guaranteed_this_action"] = 1 if crit_guaranteed else 0
        u.used["_crit_bonus_this_action"] = sum(float(v) for v in u.crit_dmg_bonus)
        u.crit_charge.clear()
        u.crit_dmg_bonus.clear()
        pre_hp = {t.uid: t.hp for t in targets}
        n_targets = len(targets)
        all_targets = n_targets > 0 and n_targets >= len(self.foes(u))
        sk = skill
        if skill.get("split_total") and targets:
            sk = dict(skill)
            sk["mult"] = float(skill["split_total"]) / len(targets)
        fjmf_x = None
        tdfm_x = None
        orig_mult = float(sk["mult"])
        if u.flags.get("焚烬封魔", 0) > 0:
            # [焚烬封魔]：本次攻击倍率降低至 100%，攻击后令目标受 原倍率×100% 双攻最大值毁灭伤害
            u.flags["焚烬封魔"] -= 1
            if sk is skill:
                sk = dict(sk)
            fjmf_x = orig_mult
            sk["mult"] = 1.0
        if u.flags.get("天道封魔", 0) > 0:
            # [天道封魔]：攻击前倍率降至 100%，攻击后按自身属性结算（神光/火/幻毁灭伤害；
            # 神草/灵/水生命补给；神无极/暗降敌阵通灵之魂）
            u.flags["天道封魔"] -= 1
            if sk is skill:
                sk = dict(sk)
            tdfm_x = orig_mult
            sk["mult"] = 1.0
        n_hits = max(1, int(sk.get("hits", 1)))
        attacked: list[Unit] = []
        attacked_uids: set[int] = set()
        hit_uids: set[int] = set()
        for hit_idx in range(n_hits):
            if self._deadline_hit():
                return
            if hit_idx > 0:
                # 连续出手：每次命中前重新选目标（前一击击杀后转火）
                targets = self._pick_targets(u, sk)
                if not targets:
                    break
            for t in targets:
                if self._deadline_hit() or not u.alive:
                    break
                landed = self._hit(u, t, sk, kind)
                if landed:
                    hit_uids.add(t.uid)
                if landed and t.alive and t.uid not in attacked_uids:
                    attacked_uids.add(t.uid)
                    attacked.append(t)
                if self.deadline_exceeded:
                    return
        if self._deadline_hit():
            return
        for t in attacked:
            if t.alive:
                self._fire("after_attacked", t, {"attacker": u, "kind": kind, "skill": sk})
        if elite_strike:
            # 规则3：出手后若任一受击精灵血量不足受击前的75% → +2[心象]，否则 +1
            low = any(t.hp < 0.75 * pre_hp.get(t.uid, t.hp) - 1e-6 for t in targets)
            self._wanhua_add_heart(2 if low else 1)
        if fjmf_x is not None:
            for t in targets:
                if not t.alive:
                    continue
                orig_t = t
                t = self._taboo_true_damage_target(t, u)
                if t is None or not t.alive:
                    continue
                dmg = u.top_atk() * fjmf_x
                if t is not orig_t:
                    self._taboo_accum_add(orig_t.side, "value", dmg)
                self._record_damage(u.side, dmg)
                absorbed = min(t.shield, dmg)
                t.shield -= absorbed
                t.hp -= (dmg - absorbed)
                self._log(f"R{self.round} {u.name} [焚烬封魔]毁灭伤害→{t.name} {dmg:,.0f} hp={max(0, t.hp):,.0f}")
                if t.hp <= 0:
                    self._kill(t, u)
        if tdfm_x is not None and u.alive:
            delta_pct = round((tdfm_x - 1.0) * 100.0)
            if delta_pct > 0:
                if u.attr in ("神光", "神火", "神幻"):
                    dmg = u.top_atk() * delta_pct / 100.0
                    for t in targets:
                        if not t.alive:
                            continue
                        orig_t = t
                        t = self._taboo_true_damage_target(t, u)
                        if t is None or not t.alive:
                            continue
                        if t is not orig_t:
                            self._taboo_accum_add(orig_t.side, "value", dmg)
                        self._record_damage(u.side, dmg)
                        absorbed = min(t.shield, dmg)
                        t.shield -= absorbed
                        t.hp -= (dmg - absorbed)
                        self._log(f"R{self.round} {u.name} [天道封魔]毁灭伤害→{t.name} {dmg:,.0f} hp={max(0, t.hp):,.0f}")
                        if t.hp <= 0:
                            self._kill(t, u)
                elif u.attr in ("神草", "神灵", "神水"):
                    self.pending_heals_flat.append(
                        [u.uid, u.uid, delta_pct * 20000.0, self.round + 1])
                elif u.attr in ("神无极", "神暗"):
                    xs = int(delta_pct * 0.02)
                    if xs > 0:
                        self._gain_soul("B" if u.side == "A" else "A", -xs, u)
        if u.flags.get("wide_strike", 0) > 0:
            # [广域打击·N] 持续 1 次出手：无论数值多少，本次出手后整体消耗
            u.flags["wide_strike"] = 0
        u.acted_round = self.round
        self.act_count[u.side] = self.act_count.get(u.side, 0) + 1
        for a in self.by_side[u.side]:
            if a.alive:
                self._fire("team_act", a, {"actor": u})
        if kind == "super":
            sk = f"_supers:{self.round}"
            u.used[sk] = u.used.get(sk, 0) + 1
        self._fire("after_act", u, {"skill": skill, "kind": kind,
                                    "target": targets[0] if targets else None,
                                    "targets": list(targets), "hitUids": set(hit_uids)})
        sm_act = self._soul_master(u.side)
        if sm_act and sm_act.soul_cfg and n_targets:
            cfg_act = sm_act.soul_cfg.get("on_act_target_soul")
            if cfg_act:
                gain = int(cfg_act.get("per_target", 1)) * n_targets
                if n_targets >= int(cfg_act.get("multi_at", 99)):
                    gain += int(cfg_act.get("multi_gain", 0))
                if all_targets:
                    gain += int(cfg_act.get("all_gain", 0))
                if gain:
                    self._gain_soul(u.side, gain, u)
        act_key = f"_acts:{self.round}"
        u.used[act_key] = u.used.get(act_key, 0) + 1
        if (u.soul_master and u.alive and u.soul_cfg
                and "own_after_act" in (u.soul_cfg.get("check_on") or [])
                and not u.in_trans_turn and not u.used.get("_first_act_done")):
            u.used["_first_act_done"] = 1
            self._check_transmigrate(u)
        self._expire_transform(u)
        # [连携储备]：本次出手结束时才转化为[连携]；必须等下一次己阵精灵出手后触发，
        # 不能在本次出手的 _run_links(u) 里立刻自我触发（本阵每大回合合计上限 4 次）。
        # 连击 / 二段连击（额外出手）：每大回合至多 spec.extra_action_cap 次（默认 1）
        cap = int(u.spec.get("extra_action_cap", 1))  # type: ignore[attr-defined]
        key = f"_extra_used:{self.round}"
        while (u.alive and u.flags.get("extra_actions", 0) > 0
               and u.used.get(key, 0) < cap):
            if self._deadline_hit():
                return
            u.used[key] = u.used.get(key, 0) + 1
            u.flags["extra_actions"] -= 1
            self._take_turn(u)
            if self.deadline_exceeded:
                return
        if (self.wanhua and u.side == "B" and u.alive and u is not self.elite
                and u.flags.get("标记", 0) > 0 and self.elite and self.elite.alive
                and self._wanhua_link_round != self.round):
            # 规则4：敌阵标记精灵出手后令精英获得1次[连携]（每个完整回合触发1次）
            self._wanhua_link_round = self.round
            if self.link_gained["B"] < 4:
                self.link_gained["B"] += 1
                self.elite.used["_links"] = self.elite.used.get("_links", 0) + 1
                self._log(f"R{self.round} 标记精灵 {u.name} 出手 → 精英 {self.elite.name} 获得[连携]")
        self._run_links(u)
        if self.deadline_exceeded:
            return
        if reserved and u.alive and self.link_gained[u.side] < 4:
            self.link_gained[u.side] += 1
            u.used["_links"] = u.used.get("_links", 0) + 1
            self._log(f"R{self.round} {u.name}[{u.side}] [连携储备]获得[连携]（下一次己阵精灵出手后触发）")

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

    def run(self) -> dict:
        self.deadline_exceeded = False
        # 进入战斗；若进入前已到墙钟时限，直接按中止返回，不再执行开场触发。
        if not self._deadline_hit():
            self._assign_dragon_lord_authority()
            self._fire_battle_start()
            # 服务端战斗日志观测到的进场灵盾（shp）：按战斗开始后的实际护盾值写入关卡，
            # 覆盖模型推算的同类开局护盾，避免与模型触发重复叠加。
            self._apply_initial_shields()
            self._apply_stage_rule()

        winner = None
        rounds_played = 0
        hard_cap = min(self.max_rounds, 3) if self.wanhua else self.max_rounds
        rule_max = (self.stage.get("rule") or {}).get("max_rounds")
        if rule_max is not None:
            hard_cap = min(hard_cap, int(rule_max))
        # 关卡规则可以在某个大回合「开始时」直接判定胜负（如 70062：第3大回合开始时
        # buffhost 阵型立即胜利）。这是一条阶段规则，不绑定任何具体精灵/阵容。
        round_start_winner = ((self.stage.get("rule") or {}).get("round_start_winner")
                              or self.stage.get("round_start_winner"))
        for r in (range(1, hard_cap + 1) if not self.deadline_exceeded else ()):
            if self._deadline_hit():
                break
            self.round = r
            rounds_played = r
            if round_start_winner:
                side = str(round_start_winner.get("side", "")).upper()
                at_round = int(round_start_winner.get("round", 1) or 1)
                if side in ("A", "B") and r >= at_round:
                    winner = side
                    self._log(f"第{r}大回合开始：关卡规则判定 {side} 方胜利")
                    break
            self._round_start()
            if self.turn_mode == "cycle":
                # 显式 turn_mode=cycle 时：每个大回合双方各 1 个主行动单位，按站位顺序轮转；
                # 额外出手/连携/通灵在该主行动内立即结算；先后手由 cycle_first_side 指定。
                sides = ("A", "B") if self.cycle_first_side == "A" else ("B", "A")
                for sd in sides:
                    u = self._next_cycle_unit(sd)
                    if u is None:
                        continue
                    u.used["_main_turns"] = u.used.get("_main_turns", 0) + 1
                    self._take_turn(u, main=True)
                    if self._over():
                        break
                    if self._deadline_hit():
                        break
                    if self.stop_on_assumption and self.assumption_uses:
                        self._stopped_on_assumption = True
                        break
            else:
                first_side = str((self.stage.get("rule") or {}).get("first_side")
                                 or (self.stage.get("rule") or {}).get("cycle_first_side")
                                 or self.stage.get("first_side") or "A").upper()
                if first_side not in ("A", "B"):
                    first_side = "A"
                sides_all = ("A", "B") if first_side == "A" else ("B", "A")
                queues = {sd: sorted([u for u in self.by_side[sd]
                                      if u.alive and not u.untargetable],
                                     key=lambda u: u.cell) for sd in ("A", "B")}
                n_turn = max(len(queues["A"]), len(queues["B"]))
                for _idx in range(n_turn):
                    for sd in sides_all:
                        # 跳过本轮已死亡/不可选中的待行动单位，由该侧下一位存活单位接替本次主行动。
                        while queues[sd] and (not queues[sd][0].alive or queues[sd][0].untargetable):
                            queues[sd].pop(0)
                        if not queues[sd]:
                            continue
                        u = queues[sd].pop(0)
                        self._take_turn(u, main=True)
                        if self._over():
                            break
                        if self._deadline_hit():
                            break
                        if self.stop_on_assumption and self.assumption_uses:
                            self._stopped_on_assumption = True
                            break
                    if self._over() or self._stopped_on_assumption or self.deadline_exceeded:
                        break
            if self._over() or self._stopped_on_assumption or self.deadline_exceeded:
                break
            if self._deadline_hit():
                break
            self._round_end()
            if self._over() or self._deadline_hit():
                break
        if self.deadline_exceeded:
            winner = None
        elif winner is None:
            winner = self._over() or ("B" if self._stopped_on_assumption else "draw")
        if winner == "draw" and not self.deadline_exceeded:
            timeout_winner = (self.stage.get("rule") or {}).get("timeout_winner")
            if timeout_winner in ("A", "B"):
                winner = timeout_winner
        if self.wanhua and winner == "draw" and not self.deadline_exceeded:
            # 万化唯心/精英狩猎：第4大回合开始前结束，存活满3个大回合也视为挑战成功（[龙之力]按存活数结算）。
            winner = "A"
        a_hp = sum(u.eff() for u in self.by_side["A"])
        a_max = sum(u.max_hp for u in self.by_side["A"])
        b_hp = sum(u.eff() for u in self.by_side["B"])
        b_max = sum(u.max_hp for u in self.by_side["B"])
        alive_a = sum(1 for u in self.by_side["A"] if u.alive)
        alive_b = sum(1 for u in self.by_side["B"] if u.alive)
        res = {
            "winner": winner,
            "rounds": rounds_played,
            "seed": self.seed,
            "chance_rolls": {
                k: {"rolls": v[0], "triggered": v[1]} for k, v in self.chance_rolls.items()
            },
            "a_hp_frac": round(min(1.0, a_hp / max(1.0, a_max)), 4),
            "b_hp_frac": round(min(1.0, b_hp / max(1.0, b_max)), 4),
            "rule_applied": self._stage_rule_applied,
            "alive_a": alive_a,
            "alive_b": alive_b,
        }
        if self.wanhua:
            res["survive_a"] = alive_a   # 破阵成功时每存活1只己方获得1点[龙之力]
            res["heart"] = self.heart
        res["damage_dealt_a"] = round(self.damage_dealt["A"], 1)
        if self.assumption_uses:
            res["model_assumption_uses"] = list(self.assumption_uses)
        if self._stopped_on_assumption:
            res["stopped_on_assumption"] = True
        if self.own_affix:
            res["own_affix"] = self.own_affix
        if self.deadline_exceeded:
            res["deadline_exceeded"] = True
            res["aborted"] = True
        return res

