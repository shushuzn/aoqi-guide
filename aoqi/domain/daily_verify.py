#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""每日签到/活跃写后回读校验纯规则（无 I/O）。"""
from __future__ import annotations

from typing import Any


def verify_sign_write(state: dict[str, Any], op: str, before: dict[str, Any]) -> tuple[bool, str | None]:
    if op == "sign":
        if not state["sign"].get("todaySigned"):
            return False, "回读 hs 仍为 false，未确认今日签到成功"
        if int(state["sign"].get("signDays") or 0) <= int(before["sign"].get("signDays") or 0):
            return False, "回读签到天数 t 未增加，未确认签到成功"
        return True, None
    return True, None


def verify_select_claim_opened(state: dict[str, Any], item: dict[str, Any]) -> tuple[bool, str | None]:
    """检查 1019_1 后签到奖励已领取且 PetOpen/PetGain 选项状态已开启或获得。"""
    idx = int(item["index"])
    prize = next((p for p in state["sign"]["prizes"]
                  if int(p["serverIndex"]) == idx), None)
    if prize is None:
        return False, f"回读缺少签到奖励 serverIndex={idx}"
    if prize.get("claimed") is not True:
        return False, "回读签到奖励领取状态仍为未领"
    if item.get("selectKind") in ("PetOpen", "PetGain"):
        pi = item.get("petIndex")
        if pi is not None and int(pi) >= 0:
            pi = int(pi)
            po = state["sign"].get("petOpen") or []
            pg = state["sign"].get("petGet") or []
            open_ok = pi < len(po) and bool(po[pi])
            get_ok = pi < len(pg) and bool(pg[pi])
            if not (open_ok or get_ok):
                return False, f"回读签到奖励已领但 po/pg 未显示目标精灵状态（petIndex={pi}）"
    return True, None


def verify_claim_item(state: dict[str, Any], item: dict[str, Any]) -> tuple[bool, str | None]:
    kind = item["kind"]
    idx = int(item["index"])
    if kind == "dailyDay":
        for prize in state["daily"]["dayPrizes"]:
            if int(prize["index"]) == idx:
                return bool(prize["claimed"]), (None if prize["claimed"] else "回读今日活跃领取状态仍为未领")
        return False, f"回读缺少今日活跃档位 index={idx}"
    if kind == "dailyWeek":
        for prize in state["daily"]["weekPrizes"]:
            if int(prize["index"]) == idx:
                return bool(prize["claimed"]), (None if prize["claimed"] else "回读本周活跃领取状态仍为未领")
        return False, f"回读缺少本周活跃档位 index={idx}"
    if kind == "signFixed":
        for prize in state["sign"]["prizes"]:
            if int(prize["serverIndex"]) == idx:
                return bool(prize["claimed"]), (None if prize["claimed"] is True else "回读签到奖励领取状态仍为未领")
        return False, f"回读缺少签到奖励 serverIndex={idx}"
    if kind == "signSelect":
        opened_ok, opened_err = verify_select_claim_opened(state, item)
        if not opened_ok:
            return False, opened_err
        select_kind = item.get("selectKind")
        pet_index = item.get("petIndex")
        if select_kind in ("PetOpen", "PetGain") and pet_index is not None and int(pet_index) >= 0:
            pi = int(pet_index)
            po = state["sign"].get("petOpen") or []
            pg = state["sign"].get("petGet") or []
            open_ok = pi < len(po) and bool(po[pi])
            get_ok = pi < len(pg) and bool(pg[pi])
            if not get_ok:
                return False, (
                    f"回读签到奖励已领但 pg[{pi}] 仍为 {get_ok}（po={open_ok}），"
                    "目标精灵尚未实际获得"
                )
        if select_kind == "CommonEnhancePrize" and item.get("petId") is not None:
            pid = int(item["petId"])
            pet = next((p for p in (state["sign"].get("bagPets") or [])
                        if int(p.get("id") or 0) == pid), None)
            if pet is None:
                return False, f"回读背包未找到神运极品目标精灵 id={pid}"
            reach = pet.get("reachCombo")
            if reach is not True:
                detail = pet.get("reachComboError")
                return False, (
                    f"回读神运极品目标精灵 id={pid} 的 checkPetIsReachCombo"
                    f" 未确认为 true（值={reach!r}{'；' + str(detail) if detail else ''}）"
                )
        return True, None
    return False, f"未知领取项类型：{kind}"


def verify_live_pet_owned(pets: list[dict[str, Any]], target: dict[str, Any]) -> tuple[bool, str | None]:
    race_id = int(target.get("raceId") or 0)
    if race_id <= 0:
        return True, None
    hits = [p for p in pets if int(p.get("raceId") or 0) == race_id]
    if not hits:
        return False, f"实时背包/仓库未找到目标精灵 raceId={race_id}"
    return True, None

def item_still_claimable(state: dict[str, Any], item: dict[str, Any]) -> bool:
    kind = item["kind"]
    idx = int(item["index"])
    if kind == "dailyDay":
        return any(int(p["index"]) == idx and p["claimable"] for p in state["daily"]["dayPrizes"])
    if kind == "dailyWeek":
        return any(int(p["index"]) == idx and p["claimable"] for p in state["daily"]["weekPrizes"])
    if kind == "signFixed":
        return any(int(p["serverIndex"]) == idx and p["claimableFixed"] for p in state["sign"]["prizes"])
    if kind == "signSelect":
        return any(int(p["serverIndex"]) == idx and p["needsSelect"] for p in state["sign"]["prizes"])
    return False


def validate_live_strengthen_target(state: dict[str, Any], target: dict[str, Any]) -> str | None:
    if target.get("selectKind") != "CommonEnhancePrize":
        return None
    pid = int(target.get("petId") or 0)
    pet = next((p for p in (state["sign"].get("bagPets") or [])
                if int(p.get("id") or 0) == pid), None)
    if pet is None:
        return f"写前重读：神运极品目标精灵 id={pid} 不在背包候选列表"
    reach = pet.get("reachCombo")
    if reach is True:
        return f"写前重读：神运极品目标精灵 id={pid} 已达到神运极品养成"
    if reach is not False:
        detail = pet.get("reachComboError")
        return (
            f"写前重读：神运极品目标精灵 id={pid} 的 checkPetIsReachCombo"
            f" 无法确认为 false（值={reach!r}{'；' + str(detail) if detail else ''}），禁止写入"
        )
    if target.get("raceId") and int(pet.get("raceId") or 0) != int(target["raceId"]):
        return f"写前重读：目标精灵 id={pid} 的 raceId 与计划不一致"
    return None
