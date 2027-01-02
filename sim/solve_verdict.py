# -*- coding: utf-8 -*-
"""求解结果判定：存活门槛、seed 复评、占位模型与敏感性门禁汇总。"""
from __future__ import annotations


def _assumption_count(res: dict | None) -> int:
    return len((res or {}).get("model_assumption_uses") or [])


def _sensitivity_state(res: dict | None) -> str:
    """返回 confirm 敏感性门禁对齐状态：none/safe/risk/incomplete。"""
    rows = (res or {}).get("enemy_attack_sensitivity")
    if not isinstance(rows, list) or not rows:
        return "none"
    if any(r.get("skipped") for r in rows):
        return "incomplete"
    if (res or {}).get("winner") == "A" and all(r.get("cleared") for r in rows):
        return "safe"
    return "risk"


def _result_qualifies(res: dict, threshold: int) -> bool:
    if (res or {}).get("winner") != "A":
        return False
    if threshold <= 0:
        return True
    try:
        return int(res.get("survive_a") or 0) >= threshold
    except (TypeError, ValueError):
        return False


def _seed_sweep_qualified(sw: dict, threshold: int) -> tuple[int, int, int]:
    """返回 (满足胜负+门槛的 seed 数, winner==A 的 seed 数, 总 seed 数)。"""
    seeds = sw.get("seeds") or []
    total = len(seeds)
    per_seed = sw.get("perSeed") or []
    wins = sum(1 for p in per_seed if p.get("winner") == "A")
    if threshold <= 0:
        agg = sw.get("aggregate") or {}
        wins_agg = int(agg.get("winCount") or wins)
        return wins_agg, wins_agg, total
    qualified = sum(1 for p in per_seed
                    if p.get("winner") == "A"
                    and int(p.get("survive_a") or 0) >= threshold)
    return qualified, wins, total


def _sweep_assumptions(sw: dict) -> int:
    agg = sw.get("aggregate") or {}
    if "assumptionCount" in agg:
        return int(agg.get("assumptionCount") or 0)
    per_seed = sw.get("perSeed") or []
    return sum(int(p.get("assumptionCount", _assumption_count(p))) for p in per_seed)


def unmodeled_rule_verdict(stage: dict) -> dict | None:
    """关卡存在尚未建模的官方规则条款时，求解结论标记为不完整规则模型而不是无解。"""
    gaps = (stage.get("rule") or {}).get("unmodeled_effects") or []
    if not gaps:
        return None
    texts = []
    for g in gaps:
        if isinstance(g, dict):
            texts.append(str(g.get("text") or g.get("kind") or g))
        else:
            texts.append(str(g))
    return {
        "solution_found": False,
        "verdict": "incomplete_rule_model",
        "note": ("官方关卡规则存在尚未建模的条款：" + "；".join(texts)
                 + "。本轮求解结果不能当作无解，也不能据此确认或发起挑战；先补齐规则参数/引擎建模。"),
        "blockReasons": [{
            "code": "incomplete_rule_model",
            "message": "关卡规则存在尚未建模条款，不能据此判定无解或发起挑战",
            "ruleGaps": texts,
        }],
    }




def solution_verdict(results: list[dict], threshold: int = 0) -> dict:
    """汇总搜索是否找到满足关卡胜利条件（及可选存活门槛）的布阵。

    注意：求解器是启发式搜索，``no_solution_found`` 只表示在本轮候选池、
    模型、敌方配置、种子与重启次数下没有找到合格布阵，不等同于数学证明
    该关无解；有 ``seed_sweep`` 复评结果时，只有复评的全部 seed 都同时满足
    胜负与存活门槛才记为 solved，部分达标会明确标注为未稳健达标。
    threshold>0 时（如累计[龙之力]类关卡的 pass_survive_num），要求
    ``winner == "A"`` 且 ``survive_a >= threshold``，与 confirm 口径对齐。
    任何复评或候选实际触发了 ``model_assumptions``（占位倍率等），都不能
    判 solved，而返回 ``incomplete_model``，与 confirm 的 model_gaps 门禁对齐。
    ``blockReasons`` 给出结构化阻断原因，便于 prepare/上层门禁直接消费。
    """
    threshold = max(0, int(threshold or 0))
    threshold_note = f"且存活达到门槛 {threshold}" if threshold > 0 else ""

    def reason(code: str, message: str, **detail) -> dict:
        out = {"code": code, "message": message}
        out.update(detail)
        return out

    swept = [r for r in results if isinstance(r.get("seed_sweep"), dict)]
    if swept:
        robust = []
        robust_sens_incomplete = []
        robust_sens_risk = []
        assumption_bound = []
        partial = []
        partial_details = []
        any_win_below_threshold = False
        for r in swept:
            sw = r["seed_sweep"]
            qualified, wins, total = _seed_sweep_qualified(sw, threshold)
            if total > 0 and qualified == total:
                if _sweep_assumptions(sw) == 0:
                    sens_state = _sensitivity_state(r.get("res"))
                    if sens_state == "incomplete":
                        robust_sens_incomplete.append(r)
                    elif sens_state == "risk":
                        robust_sens_risk.append(r)
                    else:
                        robust.append(r)
                else:
                    assumption_bound.append(r)
            elif qualified > 0:
                partial.append(r)
                partial_details.append({
                    "tag": r.get("tag"), "qualifiedSeeds": qualified,
                    "totalSeeds": total, "threshold": threshold,
                })
            elif wins > 0 and threshold > 0:
                any_win_below_threshold = True
        if robust:
            return {
                "solution_found": True,
                "verdict": "solved",
                "note": f"至少一个候选方案在复评的全部 battle seed 下满足胜利条件{threshold_note}，且全程未触发占位模型。",
                "blockReasons": [],
            }
        if robust_sens_incomplete:
            tags = [r.get("tag") for r in robust_sens_incomplete]
            return {
                "solution_found": False,
                "verdict": "incomplete_sensitivity",
                "note": ("存在复评全部 seed 过关的布阵，但敌方攻击敏感性复测未完成"
                         "（预算/时限不足），不能当作已确认方案。"),
                "blockReasons": [reason(
                    "sensitivity_incomplete",
                    "敌方攻击敏感性复测未完成，不能确认",
                    candidateTags=tags, threshold=threshold)],
            }
        if robust_sens_risk:
            tags = [r.get("tag") for r in robust_sens_risk]
            rows = [(r.get("res") or {}).get("enemy_attack_sensitivity") or []
                    for r in robust_sens_risk]
            return {
                "solution_found": False,
                "verdict": "sensitivity_risk",
                "note": ("存在复评全部 seed 过关的布阵，但敌方双攻 1.5x/2.0x 敏感性复测"
                         "未全部通过，按 confirm 门禁不能当作已确认方案。"),
                "blockReasons": [reason(
                    "sensitivity_risk",
                    "敌方攻击敏感性复测未全部通过，按 confirm 门禁不能确认",
                    candidateTags=tags, sensitivity=rows, threshold=threshold)],
            }
        incomplete_sweeps = [r for r in swept if (r.get("seed_sweep") or {}).get("incomplete")]
        if incomplete_sweeps:
            details = [{"tag": r.get("tag"),
                        "skippedSeeds": (r.get("seed_sweep") or {}).get("skippedSeeds") or []}
                       for r in incomplete_sweeps]
            return {
                "solution_found": False,
                "verdict": "incomplete_seed_sweep",
                "note": ("多 seed 复评因模拟预算或墙钟时限未完成，被跳过的 seed 不等于通过；"
                         "本轮不能当作已找到稳健布阵，也不能据此判定无解。"),
                "blockReasons": [reason(
                    "seed_sweep_incomplete",
                    "多 seed 复评未在预算/时限内完成，不能确认稳健过关",
                    candidates=details)],
            }
        if assumption_bound:
            tags = [r.get("tag") for r in assumption_bound]
            return {
                "solution_found": False,
                "verdict": "incomplete_model",
                "note": ("存在在复评的全部 seed 下过关的布阵，但实际触发了模型占位假设"
                         "（model_assumption_uses），按 confirm 门禁不能当作已确认；"
                         "需补齐该模型或换用不触发假设的布阵。"),
                "blockReasons": [reason(
                    "model_assumption_exercised",
                    "复评过关的布阵触发了模型占位假设，不能作为已确认方案",
                    candidateTags=tags, threshold=threshold)],
            }
        if partial:
            return {
                "solution_found": False,
                "verdict": "no_solution_found",
                "note": (f"部分复评 seed 满足胜利条件{threshold_note}，但未在全部复评 seed 下复现，"
                         "不能当作稳健过关；也可能是其他布阵未进入复评范围或启发式搜索未覆盖，仍需复核。"),
                "blockReasons": [reason(
                    "seed_partial",
                    "部分复评 seed 满足胜利条件，但未在全部 seed 下复现",
                    threshold=threshold, candidates=partial_details)],
            }
        if any_win_below_threshold:
            return {
                "solution_found": False,
                "verdict": "no_solution_found",
                "note": (f"复评 seed 中有获胜记录但存活未达到门槛 {threshold}，"
                         "按 confirm 的累计存活门槛口径不算过关。"),
                "blockReasons": [reason(
                    "threshold_not_met",
                    f"复评 seed 中有获胜记录但存活未达到门槛 {threshold}",
                    threshold=threshold)],
            }
        return {
            "solution_found": False,
            "verdict": "no_solution_found",
            "note": (f"本轮搜索在复评的全部 seed 下均未找到满足胜利条件{threshold_note}的布阵；"
                     "可能是模型/候选池/敌方日志推断口径下本身无解，也可能是启发式搜索未覆盖，"
                     "不能直接当作已证明无解，也不能发挑战。"),
            "blockReasons": [reason(
                "no_qualifying_lineup",
                f"复评的全部 seed 下没有满足胜利条件{threshold_note}的布阵",
                threshold=threshold, candidates=len(swept))],
        }
    qualified_all = [r for r in results
                     if _result_qualifies(r.get("res") or {}, threshold)]
    qualified_clean = [r for r in qualified_all
                       if _assumption_count(r.get("res")) == 0]
    qualified_safe = [r for r in qualified_clean
                      if _sensitivity_state(r.get("res")) in ("none", "safe")]
    if qualified_safe:
        return {
            "solution_found": True,
            "verdict": "solved",
            "note": f"至少找到一个在本轮模拟中满足胜利条件{threshold_note}、且未触发占位模型的布阵。",
            "blockReasons": [],
        }
    sens_incomplete = [r for r in qualified_clean
                       if _sensitivity_state(r.get("res")) == "incomplete"]
    if sens_incomplete:
        tags = [r.get("tag") for r in sens_incomplete]
        return {
            "solution_found": False,
            "verdict": "incomplete_sensitivity",
            "note": ("存在满足胜利条件的布阵，但敌方攻击敏感性复测未完成"
                     "（预算/时限不足），不能当作已确认方案。"),
            "blockReasons": [reason(
                "sensitivity_incomplete",
                "敌方攻击敏感性复测未完成，不能确认",
                candidateTags=tags, threshold=threshold)],
        }
    sens_risk = [r for r in qualified_clean
                 if _sensitivity_state(r.get("res")) == "risk"]
    if sens_risk:
        tags = [r.get("tag") for r in sens_risk]
        rows = [(r.get("res") or {}).get("enemy_attack_sensitivity") or []
                for r in sens_risk]
        return {
            "solution_found": False,
            "verdict": "sensitivity_risk",
            "note": ("存在满足胜利条件的布阵，但敌方双攻 1.5x/2.0x 敏感性复测"
                     "未全部通过，按 confirm 门禁不能当作已确认方案。"),
            "blockReasons": [reason(
                "sensitivity_risk",
                "敌方攻击敏感性复测未全部通过，按 confirm 门禁不能确认",
                candidateTags=tags, sensitivity=rows, threshold=threshold)],
        }
    if qualified_all:
        tags = [r.get("tag") for r in qualified_all]
        return {
            "solution_found": False,
            "verdict": "incomplete_model",
            "note": ("存在满足胜利条件的布阵，但实际触发了模型占位假设"
                     "（model_assumption_uses），按 confirm 门禁不能当作已确认；"
                     "需补齐该模型或换用不触发假设的布阵。"),
            "blockReasons": [reason(
                "model_assumption_exercised",
                "满足胜利条件的布阵触发了模型占位假设，不能作为已确认方案",
                candidateTags=tags, threshold=threshold)],
        }
    any_winner = any((r.get("res") or {}).get("winner") == "A" for r in results)
    if any_winner and threshold > 0:
        return {
            "solution_found": False,
            "verdict": "no_solution_found",
            "note": (f"本轮有布阵获胜但存活未达到门槛 {threshold}，"
                     "按 confirm 的累计存活门槛口径不算过关。"),
            "blockReasons": [reason(
                "threshold_not_met",
                f"本轮有布阵获胜但存活未达到门槛 {threshold}",
                threshold=threshold)],
        }
    return {
        "solution_found": False,
        "verdict": "no_solution_found",
        "note": ("本轮搜索未找到满足胜利条件的布阵；可能是当前模型/候选池/敌方日志推断口径下"
                 "本身无解，也可能是启发式搜索未覆盖，不能直接当作已证明无解，也不能发挑战。"),
        "blockReasons": [reason(
            "no_qualifying_lineup",
            f"本轮搜索未找到满足胜利条件{threshold_note}的布阵",
            threshold=threshold, candidates=len(results))],
    }


