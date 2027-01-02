# -*- coding: utf-8 -*-
"""活动领取结果汇总与五日目标奖励明细（从 activity_core.py 拆出）。"""
from __future__ import annotations

import os

from aoqi.activity.activity_data import FDG_TASK_META, FDG_TASKS
from aoqi.core import write_utils as WRITE_UTILS
from aoqi.exchange.reback_exchange import summarize_exchange_pets

HERE = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "scripts")


def _load_experience_fruit_prize_names(path: str | None = None) -> dict[str, str]:
    path = path or os.path.join(HERE, "data", "experience-fruits.json")
    try:
        data = WRITE_UTILS.load_json_object(path, label="经验果配置")
    except ValueError as exc:
        raise RuntimeError(str(exc)) from exc
    raw_items = data.get("items")
    if not isinstance(raw_items, list):
        raise RuntimeError("经验果配置 items 必须是数组")
    names: dict[str, str] = {}
    for pos, x in enumerate(raw_items):
        if not isinstance(x, dict):
            raise RuntimeError(f"经验果配置 items[{pos}] 必须是对象")
        try:
            typ = int(x.get("type") if x.get("type") is not None else 4)
            iid = int(x.get("id") or 0)
        except (TypeError, ValueError) as exc:
            raise RuntimeError(f"经验果配置 items[{pos}] 条目非法：{exc}") from exc
        name = str(x.get("name") or "").strip()
        if typ <= 0 or iid <= 0 or not name:
            raise RuntimeError(f"经验果配置 items[{pos}] 的 type/id/name 非法：{x!r}")
        names[f"{typ}:{iid}"] = name
    if not names:
        raise RuntimeError("经验果配置为空")
    return names


FDG_PRIZE_NAMES = {
    **_load_experience_fruit_prize_names(),
    "4:731": "100万经验果", "4:974": "10万经验果",
    "4:1384": "经验元魂", "4:1098": "潜能果",
    "8:1": "金币", "8:33": "金豆",
    "120:200048": "随机1级传说石",
}


def build_fdg_task_detail(task_id: int) -> dict:
    rule = next((r for r in FDG_TASKS if int(r.get("id") or 0) == int(task_id)), None)
    meta = FDG_TASK_META.get(int(task_id)) or {}
    rewards = []
    for seg in str(meta.get("prizes") or "").split("#"):
        parts = seg.split(":")
        if len(parts) != 3:
            continue
        typ, iid, count = parts
        name = FDG_PRIZE_NAMES.get(f"{typ}:{iid}") or f"类型{typ}#{iid}"
        try:
            triples = {"type": int(typ), "id": int(iid), "count": int(count), "name": name}
        except ValueError:
            continue
        rewards.append(triples)
    return {
        "id": int(task_id),
        "tab": meta.get("tab") or (rule or {}).get("tab"),
        "need": (rule or {}).get("need"),
        "desc": meta.get("desc") or "",
        "prizes": meta.get("prizes") or "",
        "rewards": rewards,
    }


def _nonneg_int(value: object) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def summarize(val: dict, active_only: bool = False) -> dict:
    acts = val.get("activities") or {}
    counts = WRITE_UTILS.summarize_write_counts(
        _nonneg_int(val.get("writeAttempted")), _nonneg_int(val.get("writeOk")),
        _nonneg_int(val.get("ambiguousWrite")), _nonneg_int(val.get("ambiguousConfirmedWrite")),
    )
    summary: dict = {
        "ok": bool(val.get("ok")),
        "applied": bool(val.get("applied")),
        "activities": {},
        "errors": val.get("errors") or [],
        "writeAttempted": counts["writeAttempted"],
        "writeOk": counts["writeOk"],
        "ambiguousWrite": counts["ambiguousWrite"],
        "ambiguousConfirmedWrite": counts["ambiguousConfirmedWrite"],
        "ambiguousPendingWrite": counts["ambiguousPendingWrite"],
    }
    filtered_unavailable = []
    for name, act in acts.items():
        item: dict = {"ok": act.get("ok"), "failed": act.get("failed")}
        if act.get("unavailable"):
            item["available"] = False
            item["unavailable"] = act.get("unavailable")
        if active_only and item.get("available") is False:
            filtered_unavailable.append(name)
            continue
        if name == "fiveday":
            item["claimable"] = len(act.get("claimable") or [])
            item["claimed"] = len(act.get("claimed") or [])
            item["remaining"] = (act.get("final") or {}).get("claimableCount", item["claimable"])
            item["claimableDetails"] = act.get("claimableDetails") or [build_fdg_task_detail(i) for i in (act.get("claimable") or [])]
            item["claimedDetails"] = act.get("claimedDetails") or [build_fdg_task_detail(i) for i in (act.get("claimed") or [])]
        elif name == "bilibili":
            item["fans"] = (act.get("initial") or {}).get("fans")
            item["claimable"] = len(act.get("claimable") or [])
            item["claimed"] = len(act.get("claimed") or [])
            item["remaining"] = (act.get("final") or {}).get("claimableCount", item["claimable"])
        elif name == "reback-login":
            item["claimableFixed"] = len(act.get("claimable") or [])
            item["claimableDetails"] = act.get("claimableDetails") or []
            item["needsSelect"] = act.get("needsSelect") or []
            item["claimed"] = len(act.get("claimed") or [])
            item["claimedDetails"] = (act.get("claimedDetails")
                                      or (act.get("initial") or {}).get("claimedDetails") or [])
            item["remainingFixed"] = ((act.get("final") or {}).get("claimableCount", item["claimableFixed"])
                                      if act.get("final") else item["claimableFixed"])
            if act.get("select"):
                sel = act["select"]
                item["select"] = {
                    "ok": sel.get("ok"), "choice": sel.get("choice"),
                    "petId": sel.get("petId"), "verified": sel.get("verified"),
                    "error": sel.get("error"), "before": sel.get("before"), "after": sel.get("after"),
                }
        elif name == "reback-collect":
            item["totalScore"] = (act.get("initial") or {}).get("totalScore")
            item["claimable"] = len(act.get("claimable") or [])
            item["claimed"] = len(act.get("claimed") or [])
            item["items"] = [x.get("desc") for x in (act.get("items") or [])]
            item["remaining"] = (act.get("final") or {}).get("claimableCount", item["claimable"])
        elif name == "reback-memory":
            ini = act.get("initial") or {}
            item["lv"] = ini.get("lv")
            item["claimable"] = len(act.get("claimable") or [])
            item["claimableDetails"] = act.get("items") or []
            item["items"] = [x.get("rewardDesc") for x in (act.get("items") or []) if isinstance(x, dict)]
            item["claimed"] = len(act.get("claimed") or [])
            item["claimedDetails"] = act.get("claimedDetails") or ini.get("claimedDetails") or []
            item["remaining"] = ((act.get("final") or {}).get("claimableCount", item["claimable"])
                                 if act.get("final") else item["claimable"])
        elif name == "reback-skin":
            ini = act.get("initial") or {}
            item["lv"] = ini.get("lv")
            item["daibiBalance"] = ini.get("daibiBalance")
            item["totalDaibi"] = ini.get("totalDaibi")
            item["progressValue"] = ini.get("progressValue")
            item["bigPrizePending"] = ini.get("pendingSelect")
            item["bigPrizeProgress"] = ini.get("bigPrizeProgress")
            item["bigPrizePityDrawsRemaining"] = ini.get("bigPrizePityDrawsRemaining")
            item["bigPrizeOptions"] = act.get("options") or act.get("initialOptions") or []
            item["progress"] = act.get("progress") or ini.get("progress") or []
            item["eligiblePets"] = act.get("eligiblePets") or []
            if act.get("finalEligiblePets") is not None:
                item["finalEligiblePets"] = act.get("finalEligiblePets")
            item["claimable"] = len(act.get("claimable") or [])
            item["needsSelect"] = act.get("needsSelect") or []
            item["claimed"] = len(act.get("claimed") or [])
            item["remaining"] = len((act.get("final") or {}).get("fixedClaimable") or []) if act.get("final") else item["claimable"]
            if act.get("draws"):
                item["draws"] = [{"ok": d.get("ok"), "dl": d.get("dl")} for d in (act.get("draws") or [])]
            if act.get("select"):
                sel = act["select"]
                item["select"] = {
                    "ok": sel.get("ok"), "choice": sel.get("choice"),
                    "option": (sel.get("option") or {}).get("index"),
                    "verified": sel.get("verified"), "error": sel.get("error"),
                }
            if act.get("progressSelect"):
                ps = act["progressSelect"]
                item["progressSelect"] = {
                    "ok": ps.get("ok"), "index": ps.get("index"), "choice": ps.get("choice"),
                    "optionIndex": (ps.get("option") or {}).get("option"), "kind": ps.get("kind"),
                    "payload": ps.get("payload"), "verified": ps.get("verified"),
                    "petBefore": ps.get("petBefore"), "petAfter": ps.get("petAfter"),
                }
        elif name == "reback-task":
            ini = act.get("initial") or {}
            tasks = act.get("claimableTasks") or act.get("claimable") or []
            pets = act.get("exchangeablePets") or []
            item["lv"] = ini.get("lv")
            item["claimable"] = len(tasks)
            item["claimableTasks"] = tasks
            item["claimed"] = len(act.get("claimed") or [])
            item["claimedTasks"] = act.get("claimed") or []
            item["remaining"] = (act.get("final") or {}).get("dailyClaimableCount", item["claimable"]) if act.get("final") else item["claimable"]
            item["dailyDoneCount"] = (act.get("final") or {}).get("dailyDoneCount", ini.get("dailyDoneCount"))
            item["taskProgress"] = (act.get("final") or {}).get("taskProgress", ini.get("taskProgress"))
            item["exchangeCurrencies"] = (act.get("final") or {}).get("exchangeCurrencies", ini.get("exchangeCurrencies") or {})
            item["exchangeablePets"] = pets
            item["exchangeablePetCount"] = len(pets)
            goods = act.get("exchangeableGoods") or []
            item["exchangeableGoods"] = goods
            item["exchangeableGoodCount"] = len(goods)
            item["exchangeRewardSummary"] = act.get("exchangeRewardSummary") or summarize_exchange_pets(pets)
            item["exchangeOwnedCache"] = act.get("exchangeOwnedCache")
            item["note"] = act.get("note")
        elif name == "yp-draw":
            ini = act.get("initial") or {}
            item["readOnly"] = True
            item["tokens"] = ini.get("tokens")
            item["totalDraws"] = ini.get("totalDraws")
            item["weeklyCount"] = ini.get("weeklyCount")
            item["koiObtained"] = ini.get("koiObtained")
            item["koiWeeklyRemaining"] = ini.get("koiWeeklyRemaining")
            item["bigRewards"] = ini.get("bigRewards") or []
            item["pendingClaim"] = ini.get("pendingClaim")
            item["claimable"] = len(act.get("claimable") or [])
            item["needsSelect"] = act.get("needsSelect") or []
            item["claimed"] = act.get("claimed") or []
            item["remaining"] = item["claimable"]
        elif name == "yp-forge":
            ini = act.get("initial") or {}
            item["readOnly"] = True
            item["lowPassed"] = ini.get("lowPassed")
            item["lowTotal"] = ini.get("lowTotal")
            item["highPassed"] = ini.get("highPassed")
            item["highTotal"] = ini.get("highTotal")
            item["highProgressRaw"] = ini.get("highProgressRaw")
            item["myRank"] = ini.get("myRank")
            item["claimed"] = act.get("claimed") or []
            item["claimable"] = len(act.get("claimable") or [])
            item["needsSelect"] = act.get("needsSelect") or []
            item["remaining"] = item["claimable"]
            if act.get("note"):
                item["note"] = act["note"]
        elif name == "yp-preorder":
            ini = act.get("initial") or {}
            item["readOnly"] = True
            item["hadOrder"] = ini.get("hadOrder")
            item["totalOrders"] = ini.get("totalOrders")
            item["hadVote"] = ini.get("hadVote")
            item["voteRound"] = ini.get("voteRound")
            item["voteOptions"] = ini.get("voteOptions") or []
            item["claimable"] = len(act.get("claimable") or [])
            item["needsSelect"] = act.get("needsSelect") or []
            item["claimed"] = act.get("claimed") or []
            item["remaining"] = item["claimable"]
            if act.get("note"):
                item["note"] = act["note"]
        elif name == "yp-preview":
            ini = act.get("initial") or {}
            item["readOnly"] = bool(act.get("readOnly"))
            item["coins"] = act.get("coins") or ini.get("coins")
            item["weeks"] = act.get("weeks") or ini.get("weeks") or []
            all_goods = act.get("goods") or ini.get("goods") or []
            item["exchangeableGoods"] = act.get("exchangeableGoods") or []
            item["exchangeableGoodCount"] = len(item["exchangeableGoods"])
            item["soldOutGoodCount"] = sum(
                1 for g in all_goods
                if isinstance(g, dict) and g.get("remainingTimes") == 0
            )
            item["forbiddenGoodCount"] = sum(
                1 for g in all_goods
                if isinstance(g, dict) and g.get("forbiddenReason")
            )
            item["claimable"] = len(act.get("claimable") or [])
            item["needsSelect"] = act.get("needsSelect") or []
            item["claimed"] = act.get("claimed") or []
            item["remaining"] = 0
            if act.get("plan") is not None:
                item["plan"] = act.get("plan")
            if act.get("writes") is not None:
                item["writes"] = [
                    {"seq": w.get("seq"), "index": w.get("index"), "name": w.get("name"), "qty": w.get("qty"),
                     "ok": w.get("ok"), "resp": w.get("resp"),
                     "petId": w.get("petId", 0), "petRaceId": w.get("petRaceId", 0),
                     "petName": w.get("petName", ""), "slot": w.get("slot"),
                     "defineId": w.get("defineId", 0), "starName": w.get("starName", "")}
                    for w in (act.get("writes") or [])
                ]
            if act.get("verify") is not None:
                item["verify"] = act.get("verify")
            if act.get("verified") is not None:
                item["verified"] = act.get("verified")
            if act.get("note"):
                item["note"] = act["note"]
        elif name == "star-rank":
            ini = act.get("initial") or {}
            final = act.get("final") if isinstance(act.get("final"), dict) else {}
            state = final or ini
            item["readOnly"] = not bool(val.get("applied"))
            item["entries"] = state.get("entries") or ini.get("entries") or []
            item["claimable"] = act.get("claimable") or []
            item["claimableCount"] = len(item["claimable"])
            item["treasure"] = act.get("treasure") or []
            item["treasureActivityCount"] = len(item["treasure"])
            item["treasureTimesTotal"] = sum(int(x.get("treasureTimes") or 0) for x in item["treasure"])
            item["claimed"] = act.get("claimed") or []
            item["claimedCount"] = len(item["claimed"])
            item["treasureClaimed"] = act.get("treasureClaimed") or []
            item["remaining"] = state.get("claimableCount", item["claimableCount"]) if final else item["claimableCount"]
            item["remainingTreasureActivityCount"] = (state.get("treasureActivityCount", item["treasureActivityCount"])
                                                       if final else item["treasureActivityCount"])
            item["remainingTreasureTimes"] = (state.get("treasureTimesTotal", item["treasureTimesTotal"])
                                              if final else item["treasureTimesTotal"])
        elif name == "xnb-pass":
            ini = act.get("initial") or {}
            final = act.get("final") if isinstance(act.get("final"), dict) else {}
            state = final or ini
            item["readOnly"] = not bool(val.get("applied"))
            item["progress"] = state.get("progress", ini.get("progress"))
            item["rawProgress"] = state.get("rawProgress", ini.get("rawProgress"))
            item["spp"] = state.get("spp", ini.get("spp"))
            item["paidPassAvailable"] = state.get("paidAvailable", ini.get("paidAvailable"))
            item["tasks"] = state.get("tasks") or ini.get("tasks") or []
            item["claimable"] = len(act.get("claimable") or [])
            item["needsSelect"] = act.get("needsSelect") or []
            item["paidFixedClaimable"] = act.get("paidFixedClaimable") or []
            item["claimed"] = act.get("claimed") or []
            item["claimedCount"] = len(item["claimed"])
            item["remaining"] = len(final.get("claimable") or []) if final else item["claimable"]
            item["remainingPaidFixed"] = (len(final.get("paidFixedClaimable") or [])
                                          if final else len(item["paidFixedClaimable"]))
            if act.get("select"):
                sel = act["select"]
                item["select"] = {
                    "ok": sel.get("ok"), "level": sel.get("level"), "tier": sel.get("tier"),
                    "option": sel.get("option"), "choice": sel.get("choice"),
                    "verified": sel.get("verified"), "error": sel.get("error"),
                    "petId": sel.get("petId"), "before": sel.get("before"), "after": sel.get("after"),
                }
        elif name == "qjfk":
            final = act.get("final") if isinstance(act.get("final"), dict) else None
            state = final or act.get("initial") or {}
            item["coins"] = state.get("coins")
            item["dailyGames"] = state.get("dailyGames")
            item["opened"] = state.get("openedIndices") or []
            item["gained"] = state.get("gainedIndices") or []
            item["claimable"] = len(act.get("claimable") or [])
            item["needsSelect"] = (final.get("needsSelect") if final is not None else act.get("needsSelect")) or []
            item["claimed"] = act.get("claimed") or []
            item["remaining"] = state.get("claimableCount", item["claimable"])
            if act.get("select"):
                sel = act["select"]
                item["select"] = {
                    "ok": sel.get("ok"), "claimOk": sel.get("claimOk"), "claimVerified": sel.get("claimVerified"),
                    "choice": sel.get("choice"), "petId": sel.get("petId"),
                    "verified": sel.get("verified"), "error": sel.get("error"),
                    "evolutionRequired": sel.get("evolutionRequired"),
                    "evolutionPending": sel.get("evolutionPending"),
                    "verifiedByReadback": bool(sel.get("verifiedByReadback")),
                    "warnings": sel.get("warnings") or [],
                    "nextAction": sel.get("nextAction"),
                    "evolution": sel.get("evolution"),
                    "before": sel.get("before"), "after": sel.get("after"),
                }
                item["needsEvolution"] = bool(sel.get("evolutionPending"))
                item["nextAction"] = sel.get("nextAction")
        summary["activities"][name] = item
    needs_action = []
    for name, item in summary["activities"].items():
        if item.get("failed"):
            needs_action.append({"activity": name, "type": "failed", "detail": item["failed"]})
            if name == "qjfk" and item.get("needsEvolution"):
                needs_action.append({
                    "activity": name, "type": "needsEvolution", "count": 1,
                    "detail": item.get("nextAction") or {},
                })
            continue
        if name == "star-rank":
            if isinstance(item.get("remaining"), int) and item["remaining"] > 0:
                claim_items = [
                    f"{c.get('starName')}: {c.get('reward')}（需{c.get('needScore')}）"
                    for c in (item.get("claimable") or []) if isinstance(c, dict)
                ]
                needs_action.append({"activity": name, "type": "claimable", "kind": "progress",
                                     "count": item["remaining"], "items": claim_items})
            if isinstance(item.get("remainingTreasureTimes"), int) and item["remainingTreasureTimes"] > 0:
                treasure_items = [
                    f"{t.get('starName')}: 宝箱×{t.get('treasureTimes')}"
                    for t in (item.get("treasure") or []) if isinstance(t, dict)
                ]
                needs_action.append({"activity": name, "type": "claimable", "kind": "treasure",
                                     "count": item["remainingTreasureTimes"], "items": treasure_items})
            continue
        if name == "xnb-pass":
            if isinstance(item.get("remaining"), int) and item["remaining"] > 0:
                needs_action.append({"activity": name, "type": "claimable", "count": item["remaining"]})
            if item.get("needsSelect"):
                items = []
                for x in item["needsSelect"]:
                    if isinstance(x, dict):
                        items.append(f"{x.get('tier')} Lv.{x.get('level')} {x.get('label')}")
                needs_action.append({
                    "activity": name, "type": "needsSelect", "kind": "birthdayPass",
                    "count": len(item["needsSelect"]), "items": items,
                })
            if isinstance(item.get("remainingPaidFixed"), int) and item["remainingPaidFixed"] > 0:
                needs_action.append({
                    "activity": name, "type": "needsSelect", "kind": "paidTier",
                    "count": item["remainingPaidFixed"],
                    "items": ["已购同心臻礼付费档固定奖励需 --xnb-pass-include-paid 显式领取"],
                })
            continue
        if name == "yp-preview":
            goods = item.get("exchangeableGoods") or []
            if goods:
                good_names = [
                    f"{g.get('name')}[{g.get('kind')}]({g.get('cost')} {g.get('tokenName')})"
                    for g in goods if isinstance(g, dict)
                ]
                needs_action.append({
                    "activity": name, "type": "needsSelect", "kind": "exchangeGood",
                    "count": len(goods), "items": good_names,
                })
            continue
        if name == "reback-memory":
            if isinstance(item.get("remaining"), int) and item["remaining"] > 0:
                names = [x.get("rewardDesc") for x in (item.get("claimableDetails") or [])
                         if isinstance(x, dict) and x.get("rewardDesc")]
                needs_action.append({"activity": name, "type": "claimable",
                                     "count": item["remaining"], "items": names})
            continue
        if name == "reback-task":
            pets = item.get("exchangeablePets") or []
            if pets:
                pet_names = []
                for p in pets:
                    if not isinstance(p, dict) or p.get("targetOwned") is True:
                        continue
                    label = p.get("exchangeTypeLabel") or "未知"
                    state = ""
                    if p.get("obtainableNow") is True:
                        state = "·可获取"
                    elif p.get("obtainableNow") is False:
                        state = "·不可获取"
                    pet_names.append(f"{p.get('name')}[{label}{state}]({p.get('costText')})")
                needs_action.append({
                    "activity": name, "type": "needsSelect", "kind": "exchangePet",
                    "count": len(pets), "items": pet_names,
                    "summary": item.get("exchangeRewardSummary"),
                })
            goods = item.get("exchangeableGoods") or []
            if goods:
                good_names = [
                    f"{g.get('name')}[{g.get('kindLabel') or g.get('kind')}]({g.get('costText')})"
                    for g in goods if isinstance(g, dict)
                ]
                needs_action.append({
                    "activity": name, "type": "needsSelect", "kind": "exchangeGood",
                    "count": len(goods), "items": good_names,
                })
            if isinstance(item.get("claimable"), int) and item["claimable"] > 0:
                needs_action.append({"activity": name, "type": "claimable", "count": item["claimable"]})
            continue
        needs_select = item.get("needsSelect") or []
        if needs_select:
            names = []
            for x in needs_select:
                if isinstance(x, dict):
                    names.append(x.get("name") or x.get("desc") or str(x.get("index")))
                else:
                    names.append(str(x))
            needs_action.append({"activity": name, "type": "needsSelect", "count": len(needs_select), "items": names})
            continue
        if item.get("needsEvolution"):
            needs_action.append({
                "activity": name, "type": "needsEvolution", "count": 1,
                "detail": item.get("nextAction") or {},
            })
            continue
        claimable = item.get("remaining") if isinstance(item.get("remaining"), int) else item.get("claimable")
        if isinstance(claimable, int) and claimable > 0:
            needs_action.append({"activity": name, "type": "claimable", "count": claimable})
    warnings = list(val.get("warnings") or [])
    for refresh_info in (val.get("ownedRefresh"), val.get("ownedRefreshAfter")):
        for msg in WRITE_UTILS.refresh_warning_messages(refresh_info):
            if msg not in warnings:
                warnings.append(msg)
    refresh_after = val.get("ownedRefreshAfter")
    cache_stale = bool(val.get("cacheStale")) or (
        isinstance(refresh_after, dict) and refresh_after.get("ok") is not True
    )
    if cache_stale:
        detail = refresh_after.get("error") if isinstance(refresh_after, dict) else None
        msg = "写后拥有缓存刷新失败：" + str(detail or "未知错误")
        if msg not in warnings:
            warnings.append(msg)
        needs_action.append({"activity": "owned-refresh", "type": "refreshFailed", "detail": msg})
    pending_ambiguous = counts["ambiguousPendingWrite"]
    verify_action = "请先只读复核领取/进化结果"
    for msg in WRITE_UTILS.write_uncertainty_warnings(counts, action=verify_action):
        if msg not in warnings:
            warnings.append(msg)
    if pending_ambiguous > 0:
        msg = f"写响应不确定：{pending_ambiguous} 个写请求未确认回包，{verify_action}"
        needs_action.append({
            "activity": "activity-write", "type": "verify",
            "count": pending_ambiguous, "detail": msg,
        })
    summary["cacheStale"] = cache_stale
    summary["warnings"] = warnings
    summary["needsAction"] = needs_action
    summary["hasPendingAction"] = bool(needs_action)
    if active_only:
        summary["activeOnly"] = True
        summary["filteredUnavailable"] = filtered_unavailable
    return summary


