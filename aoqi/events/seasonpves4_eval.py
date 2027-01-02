# -*- coding: utf-8 -*-
"""S4 赛季塔挑战结果判定与写响应分类（从 seasonpves4.py 拆出）。"""
from __future__ import annotations

from typing import Any

from aoqi.core import write_utils as WRITE_UTILS
from aoqi.core.parsing import to_int_reject_bool as _as_int

TOWER_NAMES = ("秩序之塔", "命运之塔", "次元之塔", "终湮之塔", "希望之塔")


TOWER_COUNT = len(TOWER_NAMES)


FLOORS_PER_TOWER = 80


ERROR_MESSAGES: dict[int, str] = {
    -1: "当前没有可领取的挂机收益",
    -2: "奖励发放失败，请核对奖励记录",
    -3: "请求参数有误，请重新打开活动",
    -4: "当前关卡尚未开放",
    -5: "战斗服务失败，请稍后重试",
    -6: "当前关卡不可跳过录像",
    -7: "出战阵容中有非灵初精灵",
    -8: "当前关卡或求助已变化，请刷新后重试",
    -9: "双方联盟不一致，无法协助",
    -10: "本周次数不足",
    -11: "尚未满足该关卡的协助或领奖条件",
    -12: "活动当前未开放",
    -13: "你已经发布过这个请求",
    -14: "协助正在处理中，请稍后查看结果",
    -15: "不在联盟",
}


def _classify_action(action_resp: Any) -> dict[str, Any]:
    wu = WRITE_UTILS
    if not isinstance(action_resp, dict):
        return {
            "ok": False, "error": "写响应不是对象", "ambiguous": True,
            "definiteFail": False, "kind": "empty_response",
            "serverCode": None, "serverDollar": None,
        }
    if action_resp.get("__error"):
        msg = str(action_resp["__error"])
        if action_resp.get("__evalException"):
            msg = f"执行异常：{msg}"
        return {
            "ok": False, "error": msg, "ambiguous": True,
            "definiteFail": False, "kind": "error",
            "serverCode": None, "serverDollar": None,
        }
    if action_resp.get("__timeout"):
        return {
            "ok": False, "error": "timeout", "ambiguous": True,
            "definiteFail": False, "kind": "timeout",
            "serverCode": None, "serverDollar": None,
        }
    status = dict(wu.classify_write_resp(action_resp, require_r=True, allow_r_zero=False))
    raw_r = action_resp.get("r")
    code = _as_int(raw_r)
    dollar = action_resp.get("$")
    status["serverCode"] = code
    status["serverDollar"] = dollar if isinstance(dollar, str) else None
    if not status.get("ok") and code is not None and code in ERROR_MESSAGES:
        parts = []
        if raw_r is not None:
            parts.append(f"r={raw_r}")
        if isinstance(dollar, str):
            parts.append(f"$={dollar}")
        status["error"] = f"server {' '.join(parts)}（{ERROR_MESSAGES[code]}）"
    return status


def _challenge_win(resp: dict[str, Any]) -> bool | None:
    if "win" in resp:
        value = resp.get("win")
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return value != 0
    br = resp.get("br")
    if isinstance(br, dict) and "win" in br:
        value = br.get("win")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return int(value) == 0
        if isinstance(value, bool):
            return value
    return None


def _require_int_value(value: Any, label: str, prefix: str, *,
                       minimum: int = 0, maximum: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise RuntimeError(f"{prefix}：{label} 必须为整数")
    if value < minimum or (maximum is not None and value > maximum):
        raise RuntimeError(f"{prefix}：{label} 超出范围（{value}）")
    return value


def _readback_error_text(readback_error: str | None) -> str:
    if readback_error:
        return f"写后回读异常：{readback_error}；无法确认写请求结果，已停止，禁止自动重试"
    return "写后回读失败，无法确认写请求结果；禁止自动重试"


def evaluate_outcome(op: str, plan: dict[str, Any], before: dict[str, Any],
                     after: dict[str, Any] | None, action_resp: Any, *,
                     readback_error: str | None = None) -> dict[str, Any]:
    """根据写响应与写后回读状态判断结果（纯函数）。

    resolution 取值：confirmed_effect / confirmed_no_effect / uncertain / conflict。
    """
    status = _classify_action(action_resp)
    resp = action_resp if isinstance(action_resp, dict) else {}
    out: dict[str, Any] = {
        "writeResponseOk": bool(status.get("ok")),
        "writeError": status.get("error") or None,
        "serverCode": status.get("serverCode"),
        "serverDollar": status.get("serverDollar"),
        "verified": False,
        "verifiedByReadback": False,
        "resolution": "uncertain",
        "errors": [],
    }
    after_ok = isinstance(after, dict)

    def resolved_by_readback() -> None:
        out.update({
            "verified": True,
            "verifiedByReadback": True,
            "resolution": "confirmed_effect",
            "writeError": None,
            "resolvedByReadback": True,
        })

    def strict_response_int(key: str, *, minimum: int,
                            maximum: int | None = None) -> tuple[int | None, str | None]:
        raw = resp.get(key)
        try:
            value = _require_int_value(
                raw, key, "回包字段", minimum=minimum, maximum=maximum)
        except RuntimeError as exc:
            return None, str(exc)
        return value, None

    def help_target_mismatch() -> str | None:
        tower_id = int(plan["towerId"])
        expected_ti = tower_id + 1
        if "ti" not in resp:
            return None
        ti, err = strict_response_int("ti", minimum=1, maximum=TOWER_COUNT)
        if err:
            out["ti"] = None
            return f"回包 ti={resp.get('ti')!r} 非法（{err}）"
        out["ti"] = ti
        if ti != expected_ti:
            return f"回包 ti={resp.get('ti')!r} 与目标塔 {expected_ti} 不一致"
        return None

    def response_uid_mismatch(expected: int | None) -> str | None:
        if "uid" not in resp:
            return None
        uid, err = strict_response_int("uid", minimum=1)
        if err:
            out["uid"] = None
            return f"回包 uid={resp.get('uid')!r} 非法（{err}）"
        out["uid"] = uid
        if expected is not None and uid != expected:
            return f"回包 uid={resp.get('uid')!r} 与目标盟友 {expected} 不一致"
        return None

    def help_floor_mismatch() -> str | None:
        if "f" not in resp:
            return None
        floor, err = strict_response_int("f", minimum=1, maximum=FLOORS_PER_TOWER)
        if err:
            out["floor"] = None
            return f"回包 f={resp.get('f')!r} 非法（{err}）"
        out["floor"] = floor
        expected: int | None = None
        if op == "request-help" and plan.get("targetFloor") is not None:
            expected = int(plan["targetFloor"])
        elif op == "help-member" and plan.get("expectedFloor") is not None:
            expected = int(plan["expectedFloor"])
        if expected is not None and floor != expected:
            label = "目标层" if op == "request-help" else "期望层"
            return f"回包 f={floor} 与{label} {expected} 不一致"
        return None

    # 官方战斗服务失败（r=-5）：回读层数未推进则按一次失败尝试继续，不靠 $ 字段直接停。
    if op == "challenge" and status.get("serverCode") == -5:
        tower_id = int(plan.get("towerId"))
        floor_before = int(before["floors"][tower_id])
        repeat_challenge = bool(plan.get("repeatChallenge"))
        expected_floor = floor_before if repeat_challenge else floor_before + 1
        out.update({
            "towerId": tower_id,
            "towerName": str(plan.get("towerName") or TOWER_NAMES[tower_id]),
            "floorBefore": floor_before,
            "targetFloor": int(plan.get("targetFloor") or expected_floor),
            "advanced": False,
            "win": None,
            "repeatChallenge": repeat_challenge,
        })
        if not after_ok:
            out["errors"].append(_readback_error_text(readback_error))
            return out
        floor_after = int(after["floors"][tower_id])
        out["floorAfter"] = floor_after
        out["advanced"] = floor_after > floor_before
        if not repeat_challenge and floor_after == floor_before + 1:
            out.update({
                "win": True, "verified": True, "verifiedByReadback": True,
                "resolution": "confirmed_effect", "writeError": None,
            })
            return out
        if floor_after == floor_before:
            out.update({
                "win": False, "verified": True, "serviceFailure": True,
                "retryableFailure": True, "resolution": "confirmed_no_effect",
                "note": "战斗服务失败且回读层数未推进，按一次失败尝试继续",
            })
            return out
        out.update({"resolution": "conflict"})
        if repeat_challenge:
            out["errors"].append(
                f"战斗服务失败但重复挑战回读层数变化（应保持 {floor_before}）："
                f"{floor_before}->{floor_after}")
        else:
            out["errors"].append(
                f"战斗服务失败但回读层数异常：{floor_before}->{floor_after}"
                f"（期望 {floor_before} 或 {floor_before + 1}）")
        return out

    if status.get("ok"):
        if not after_ok:
            out["errors"].append(_readback_error_text(readback_error))
            return out
        if op == "claim-hangup":
            before_coins = int(before.get("coins") or 0)
            after_coins = int(after.get("coins") or 0)
            out["coinsBefore"] = before_coins
            out["coinsAfter"] = after_coins
            if after_coins != 0:
                out["errors"].append(f"写后回读挂机币未清零：{before_coins}->{after_coins}")
                out["resolution"] = "conflict"
                return out
            if int(after.get("hangupMinutes") or 0) > int(before.get("hangupMinutes") or 0):
                out["errors"].append("写后回读有效挂机分钟数增加")
                out["resolution"] = "conflict"
                return out
            resolved_by_readback()
            return out

        if op == "quick-gain":
            before_q = int(before.get("quickWeeklyRemaining") or 0)
            after_q = int(after.get("quickWeeklyRemaining") or 0)
            out["quickWeeklyRemainingBefore"] = before_q
            out["quickWeeklyRemainingAfter"] = after_q
            if after_q != before_q - 1:
                out["errors"].append(f"写后回读本周快速领取次数未减 1：{before_q}->{after_q}")
                out["resolution"] = "conflict"
                return out
            if int(after.get("coins") or 0) != 0:
                out["errors"].append(f"写后回读挂机币未清零：{after.get('coins')}")
                out["resolution"] = "conflict"
                return out
            resolved_by_readback()
            return out

        if op == "challenge":
            tower_id = int(plan.get("towerId"))
            tile_name = str(plan.get("towerName") or TOWER_NAMES[tower_id])
            floor_before = int(before["floors"][tower_id])
            floor_after = int(after["floors"][tower_id])
            target_floor = int(plan.get("targetFloor") or (floor_before + 1))
            win = _challenge_win(resp)
            repeat_challenge = bool(plan.get("repeatChallenge"))
            out.update({
                "towerId": tower_id,
                "towerName": tile_name,
                "floorBefore": floor_before,
                "floorAfter": floor_after,
                "targetFloor": target_floor,
                "repeatChallenge": repeat_challenge,
                "win": win,
                "advanced": floor_after > floor_before,
            })
            if win is None:
                out["errors"].append("战斗回包缺少 win/br 胜负标记")
                out["resolution"] = "conflict"
                return out
            if repeat_challenge:
                if floor_after != floor_before:
                    out["errors"].append(
                        f"重复挑战回读层数与写前不一致：{floor_before}->{floor_after}")
                    out["resolution"] = "conflict"
                    return out
                # 重复挑战胜利时层数预期不变，回读只能确认层数一致，不能单独证明胜利。
                out.update({
                    "verified": True,
                    "verifiedByReadback": False,
                    "resolution": "confirmed_effect" if win else "confirmed_no_effect",
                    "writeError": None,
                    "responseConfirmed": True,
                    "readbackConsistent": True,
                    "readbackLimited": True,
                })
                if win:
                    out["note"] = "重复挑战层数本应保持不变；效果以战斗回包为准，回读仅确认层数一致"
                return out
            if win and floor_after == floor_before:
                out["errors"].append(f"战斗标记胜利但回读层数未推进：{floor_before}->{floor_after}")
                out["resolution"] = "conflict"
                return out
            if floor_after < floor_before:
                out["errors"].append(f"战斗回读层数回退：{floor_before}->{floor_after}")
                out["resolution"] = "conflict"
                return out
            if floor_after not in (floor_before, target_floor):
                out["errors"].append(
                    f"战斗回读层数异常：{floor_before}->{floor_after}"
                    f"（期望 {floor_before} 或 {target_floor}）")
                out["resolution"] = "conflict"
                return out
            if floor_after == target_floor:
                if not win:
                    out["win"] = True
                resolved_by_readback()
                return out
            out["verified"] = True
            out["resolution"] = "confirmed_no_effect"
            return out

        if op == "request-help":
            tower_id = int(plan["towerId"])
            before_rl = int(before.get("requestRemaining") or 0)
            after_rl = int(after.get("requestRemaining") or 0)
            out["requestRemainingBefore"] = before_rl
            out["requestRemainingAfter"] = after_rl
            mismatch = help_target_mismatch()
            if mismatch:
                out["errors"].append(mismatch)
                out["resolution"] = "conflict"
                return out
            mismatch = response_uid_mismatch(None)
            if mismatch:
                out["errors"].append(mismatch)
                out["resolution"] = "conflict"
                return out
            mismatch = help_floor_mismatch()
            if mismatch:
                out["errors"].append(mismatch)
                out["resolution"] = "conflict"
                return out
            if after_rl != before_rl - 1:
                out["errors"].append(f"写后回读本周求助次数未减 1：{before_rl}->{after_rl}")
                out["resolution"] = "conflict"
                return out
            resolved_by_readback()
            return out

        if op == "help-member":
            tower_id = int(plan["towerId"])
            before_hl = int(before.get("helpRemaining") or 0)
            after_hl = int(after.get("helpRemaining") or 0)
            out["helpRemainingBefore"] = before_hl
            out["helpRemainingAfter"] = after_hl
            mismatch = response_uid_mismatch(int(plan.get("uid")))
            if mismatch:
                out["errors"].append(mismatch)
                out["resolution"] = "conflict"
                return out
            mismatch = help_target_mismatch()
            if mismatch:
                out["errors"].append(mismatch)
                out["resolution"] = "conflict"
                return out
            mismatch = help_floor_mismatch()
            if mismatch:
                out["errors"].append(mismatch)
                out["resolution"] = "conflict"
                return out
            if after_hl != before_hl - 1:
                out["errors"].append(f"写后回读本周协助次数未减 1：{before_hl}->{after_hl}")
                out["resolution"] = "conflict"
                return out
            resolved_by_readback()
            return out

        if op == "claim-assist":
            before_has = bool(before.get("hasAssistReward"))
            after_has = bool(after.get("hasAssistReward"))
            out["hasAssistRewardBefore"] = before_has
            out["hasAssistRewardAfter"] = after_has
            if after_has:
                out["errors"].append("写后回读协助奖励仍为可领取")
                out["resolution"] = "conflict"
                return out
            resolved_by_readback()
            return out

        out["errors"].append(f"不支持评估的操作：{op}")
        out["resolution"] = "conflict"
        return out

    if status.get("ambiguous"):
        if not after_ok:
            out["errors"].append(_readback_error_text(readback_error))
            return out
        resolved = False
        if op == "claim-hangup":
            before_coins = int(before.get("coins") or 0)
            after_coins = int(after.get("coins") or 0)
            out["coinsBefore"] = before_coins
            out["coinsAfter"] = after_coins
            out["postStateUnchanged"] = (after_coins == before_coins)
            resolved = (before_coins > 0 and after_coins == 0
                        and int(after.get("hangupMinutes") or 0) <= int(before.get("hangupMinutes") or 0))
        elif op == "quick-gain":
            before_q = int(before.get("quickWeeklyRemaining") or 0)
            after_q = int(after.get("quickWeeklyRemaining") or 0)
            out["quickWeeklyRemainingBefore"] = before_q
            out["quickWeeklyRemainingAfter"] = after_q
            out["postStateUnchanged"] = (after_q == before_q)
            resolved = (after_q == before_q - 1 and int(after.get("coins") or 0) == 0)
        elif op == "challenge":
            tower_id = int(plan.get("towerId"))
            floor_before = int(before["floors"][tower_id])
            floor_after = int(after["floors"][tower_id])
            repeat_challenge = bool(plan.get("repeatChallenge"))
            target_floor = floor_before if repeat_challenge else floor_before + 1
            out.update({
                "towerId": tower_id,
                "towerName": str(plan.get("towerName") or TOWER_NAMES[tower_id]),
                "floorBefore": floor_before,
                "floorAfter": floor_after,
                "targetFloor": int(plan.get("targetFloor") or target_floor),
                "advanced": floor_after > floor_before,
                "win": None,
                "repeatChallenge": repeat_challenge,
                "postStateUnchanged": floor_after == floor_before,
            })
            if repeat_challenge:
                if floor_after != floor_before:
                    out["errors"].append(
                        f"重复挑战回包不确定且回读层数变化（应保持 {floor_before}）："
                        f"{floor_before}->{floor_after}")
                    out["resolution"] = "conflict"
                    return out
            elif floor_after == floor_before + 1:
                out["win"] = True
                resolved = True
            elif floor_after != floor_before:
                out["errors"].append(
                    f"回包不确定且回读层数异常：{floor_before}->{floor_after}"
                    f"（期望 {floor_before} 或 {floor_before + 1}）")
                out["resolution"] = "conflict"
                return out
        elif op == "request-help":
            before_rl = int(before.get("requestRemaining") or 0)
            after_rl = int(after.get("requestRemaining") or 0)
            out["requestRemainingBefore"] = before_rl
            out["requestRemainingAfter"] = after_rl
            out["postStateUnchanged"] = (after_rl == before_rl)
            for mismatch in (
                help_target_mismatch(),
                response_uid_mismatch(None),
                help_floor_mismatch(),
            ):
                if mismatch:
                    out["errors"].append(mismatch)
                    out["resolution"] = "conflict"
                    return out
            resolved = (after_rl == before_rl - 1)
        elif op == "help-member":
            before_hl = int(before.get("helpRemaining") or 0)
            after_hl = int(after.get("helpRemaining") or 0)
            out["helpRemainingBefore"] = before_hl
            out["helpRemainingAfter"] = after_hl
            out["postStateUnchanged"] = (after_hl == before_hl)
            for mismatch in (
                response_uid_mismatch(int(plan.get("uid"))),
                help_target_mismatch(),
                help_floor_mismatch(),
            ):
                if mismatch:
                    out["errors"].append(mismatch)
                    out["resolution"] = "conflict"
                    return out
            resolved = (after_hl == before_hl - 1)
        elif op == "claim-assist":
            before_has = bool(before.get("hasAssistReward"))
            after_has = bool(after.get("hasAssistReward"))
            out["hasAssistRewardBefore"] = before_has
            out["hasAssistRewardAfter"] = after_has
            out["postStateUnchanged"] = (after_has == before_has)
            resolved = (before_has and not after_has)
        if resolved:
            resolved_by_readback()
            return out
        out["errors"].append(
            f"写请求响应不确定（{status.get('error')}）；写后回读未确认预期变化，仍不确定，禁止自动重试"
        )
        return out

    # 明确失败回包同样对比写前/写后状态，避免“回包失败但状态已生效”被误报为未生效。
    if not after_ok:
        out["errors"].append(f"写请求失败：{status.get('error')}")
        out["errors"].append(_readback_error_text(readback_error))
        out["resolution"] = "uncertain"
        return out

    effect = False
    unchanged = False
    conflict = None
    if op == "claim-hangup":
        before_coins = int(before.get("coins") or 0)
        after_coins = int(after.get("coins") or 0)
        before_mt = int(before.get("hangupMinutes") or 0)
        after_mt = int(after.get("hangupMinutes") or 0)
        out.update({"coinsBefore": before_coins, "coinsAfter": after_coins})
        effect = before_coins > 0 and after_coins == 0 and after_mt <= before_mt
        unchanged = after_coins == before_coins and after_mt == before_mt
        if not effect and not unchanged:
            conflict = f"挂机状态发生非预期变化：挂机币 {before_coins}->{after_coins}，分钟 {before_mt}->{after_mt}"
    elif op == "quick-gain":
        before_q = int(before.get("quickWeeklyRemaining") or 0)
        after_q = int(after.get("quickWeeklyRemaining") or 0)
        before_coins = int(before.get("coins") or 0)
        after_coins = int(after.get("coins") or 0)
        out.update({
            "quickWeeklyRemainingBefore": before_q,
            "quickWeeklyRemainingAfter": after_q,
            "coinsBefore": before_coins,
            "coinsAfter": after_coins,
        })
        effect = after_q == before_q - 1 and after_coins == 0
        unchanged = after_q == before_q and after_coins == before_coins
        if not effect and not unchanged:
            conflict = (f"快速领取状态发生非预期变化：次数 {before_q}->{after_q}，"
                        f"挂机币 {before_coins}->{after_coins}")
    elif op == "challenge":
        tower_id = int(plan.get("towerId"))
        floor_before = int(before["floors"][tower_id])
        floor_after = int(after["floors"][tower_id])
        repeat_challenge = bool(plan.get("repeatChallenge"))
        target_floor = floor_before if repeat_challenge else floor_before + 1
        out.update({
            "towerId": tower_id,
            "towerName": str(plan.get("towerName") or TOWER_NAMES[tower_id]),
            "floorBefore": floor_before,
            "floorAfter": floor_after,
            "targetFloor": int(plan.get("targetFloor") or target_floor),
            "win": None,
            "repeatChallenge": repeat_challenge,
            "advanced": floor_after > floor_before,
        })
        if repeat_challenge:
            if floor_after == floor_before:
                unchanged = True
            else:
                conflict = (
                    f"写请求失败但重复挑战回读层数变化（应保持 {floor_before}）："
                    f"{floor_before}->{floor_after}")
        elif floor_after == floor_before + 1:
            effect = True
            out["win"] = True
        elif floor_after == floor_before:
            unchanged = True
        elif floor_after < floor_before:
            conflict = f"回读层数回退：{floor_before}->{floor_after}"
        else:
            conflict = (
                f"回读层数异常推进：{floor_before}->{floor_after}"
                f"（期望 {floor_before + 1}）")
    elif op == "request-help":
        tower_id = int(plan["towerId"])
        before_rl = int(before.get("requestRemaining") or 0)
        after_rl = int(after.get("requestRemaining") or 0)
        out["requestRemainingBefore"] = before_rl
        out["requestRemainingAfter"] = after_rl
        mismatch = help_target_mismatch() or response_uid_mismatch(None) or help_floor_mismatch()
        if mismatch:
            conflict = mismatch
        elif after_rl == before_rl - 1:
            effect = True
        elif after_rl == before_rl:
            unchanged = True
        else:
            conflict = f"求助次数发生非预期变化：{before_rl}->{after_rl}"
    elif op == "help-member":
        tower_id = int(plan["towerId"])
        before_hl = int(before.get("helpRemaining") or 0)
        after_hl = int(after.get("helpRemaining") or 0)
        out["helpRemainingBefore"] = before_hl
        out["helpRemainingAfter"] = after_hl
        mismatch = (
            response_uid_mismatch(int(plan.get("uid")))
            or help_target_mismatch()
            or help_floor_mismatch()
        )
        if mismatch:
            conflict = mismatch
        elif after_hl == before_hl - 1:
            effect = True
        elif after_hl == before_hl:
            unchanged = True
        else:
            conflict = f"协助次数发生非预期变化：{before_hl}->{after_hl}"
    elif op == "claim-assist":
        before_has = bool(before.get("hasAssistReward"))
        after_has = bool(after.get("hasAssistReward"))
        out["hasAssistRewardBefore"] = before_has
        out["hasAssistRewardAfter"] = after_has
        effect = before_has and not after_has
        unchanged = after_has == before_has
        if not effect and not unchanged:
            conflict = f"协助奖励状态发生非预期变化：{before_has}->{after_has}"

    if effect:
        out["originalWriteError"] = status.get("error")
        resolved_by_readback()
        return out
    out["errors"].append(f"写请求失败：{status.get('error')}")
    if conflict:
        out["errors"].append(conflict)
        out["resolution"] = "conflict"
    else:
        out["resolution"] = "confirmed_no_effect"
    return out


