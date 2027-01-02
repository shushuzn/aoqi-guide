# -*- coding: utf-8 -*-
"""战斗单位构建与单位级状态辅助 mixin（从 engine_turns.py 拆出）。"""
from __future__ import annotations

from typing import Optional

from engine_types import STAT_KEYS, Unit, era_at_least_lingchu


class BattleUnitSetupMixin:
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
