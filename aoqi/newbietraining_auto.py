"""逐梦之途自动挑战循环（快速通过优先 / 实战回退还 / 阵容轮换 / 同阵刷关）。

从 `aoqi/newbietraining.py` 的 `run_auto_challenge` 迁出；依赖函数通过动态代理读取
`aoqi.newbietraining` 当前属性，保留既有 monkeypatch 与注入行为。
"""
from __future__ import annotations

import time
from typing import Any

from aoqi import challenge_policy as CHALLENGE_POLICY


def _nb():
    from aoqi import newbietraining
    return newbietraining


def build_action(*args, **kwargs):
    return _nb().build_action(*args, **kwargs)


def build_formation_js(*args, **kwargs):
    return _nb().build_formation_js(*args, **kwargs)


def build_js(*args, **kwargs):
    return _nb().build_js(*args, **kwargs)


def build_auto_plan(*args, **kwargs):
    return _nb().build_auto_plan(*args, **kwargs)


def classify_response(*args, **kwargs):
    return _nb().classify_response(*args, **kwargs)


def describe_reward_code(*args, **kwargs):
    return _nb().describe_reward_code(*args, **kwargs)


def evaluate_formation_write(*args, **kwargs):
    return _nb().evaluate_formation_write(*args, **kwargs)


def map_node_list(*args, **kwargs):
    return _nb().map_node_list(*args, **kwargs)


def map_progress(*args, **kwargs):
    return _nb().map_progress(*args, **kwargs)


def response_error(*args, **kwargs):
    return _nb().response_error(*args, **kwargs)


def response_ok(*args, **kwargs):
    return _nb().response_ok(*args, **kwargs)


def save_server_battle_log(*args, **kwargs):
    return _nb().save_server_battle_log(*args, **kwargs)


def time_budget_exhausted(*args, **kwargs):
    return _nb().time_budget_exhausted(*args, **kwargs)


def verify_op_effect_by_state(*args, **kwargs):
    return _nb().verify_op_effect_by_state(*args, **kwargs)


def run_auto_challenge(
    client: Any,
    stages: dict[int, list[dict[str, Any]]],
    maps: list[int],
    *,
    apply: bool,
    wait_ms: int,
    lineup_candidates: list[str] | None = None,
    max_lineup_tries: int | None = None,
    battle_interval_ms: int = 0,
    battle_retry_limit: int = 3,
    same_lineup_tries: int = CHALLENGE_POLICY.SAME_LINEUP_DEFAULT_TRIES,
    progress_cb: Any = None,
    max_nodes: int = 0,
    hero_skill: int | None = None,
    psychics_skill: int | None = None,
    affix_attribute_id: int | None = None,
    transform_target: int | None = None,
    max_duration_sec: float = 120.0,
    battle_log_dir: str | None = None,
) -> dict[str, Any]:
    """按地图/节点顺序推进逐梦之途：优先快速通过，失败则实战，完成后领节点奖励。

    可选传入 lineup_candidates（9 槽阵型串列表）：首次进入战斗前写入候选 0，
    战斗失败时依次切换到下一候选重试同一小关；无候选时保持原阵型并交回本地模拟回退，流程不得停止。
    """
    started_at = time.time()
    max_same_lineup_tries = CHALLENGE_POLICY.require_same_lineup_tries(
        same_lineup_tries, flag="same_lineup_tries",
    )
    initial = client.eval(build_js(None, False, wait_ms))
    raw = initial.get("before") if isinstance(initial, dict) else None
    before_raw = raw
    candidates = [str(x).strip() for x in (lineup_candidates or []) if str(x).strip()]
    max_tries = len(candidates) if max_lineup_tries is None else max(1, min(int(max_lineup_tries), len(candidates)))
    out: dict[str, Any] = {
        "ok": False,
        "applied": bool(apply),
        "before": before_raw,
        "after": before_raw,
        "maps": maps,
        "lineupCandidatesCount": len(candidates),
        "maxLineupTries": max_tries if candidates else 0,
        "sameLineupTries": max_same_lineup_tries,
        "plan": build_auto_plan(raw, stages, maps),
        "steps": [],
        "progress": [],
        "stopReason": None,
        "writeAttempted": 0,
        "writeOk": 0,
        "ambiguousWrite": 0,
        "ambiguousConfirmedWrite": 0,
        "ambiguousPendingWrite": 0,
        "verifiedByReadback": False,
        "warnings": [],
        "errors": [],
        "batchLimitReached": False,
        "timeBudgetReached": False,
        "maxDurationSec": max(0.0, float(max_duration_sec or 0)),
    }
    if not isinstance(raw, dict) or not response_ok(raw):
        out["errors"].append("逐梦之途状态读取失败：" + response_error(raw))
        out["stopReason"] = "initial-state-failed"
        return out
    if not apply:
        out["ok"] = True
        out["stopReason"] = "preview"
        return out

    def emit(message: str, **fields: Any) -> None:
        rec = {
            "elapsedSec": round(time.time() - started_at, 1),
            "message": message,
            **fields,
        }
        out["progress"].append(rec)
        if callable(progress_cb):
            try:
                progress_cb(rec)
            except Exception:
                pass

    def current_lineup_ps() -> str | None:
        if current_lineup_idx is None or current_lineup_idx < 0 or current_lineup_idx >= len(candidates):
            return None
        return candidates[current_lineup_idx]

    def emit_level_cleared(map_id: int, node: dict[str, Any], node_id: int, prog_after: int, total: int, method: str, **fields: Any) -> None:
        emit(
            f"完成 地图{map_id} 节点{node_id}「{node.get('name') or ''}」第 {prog_after}/{total} 关（{method}），阵容={current_lineup_ps() or '当前阵型'}",
            event="level-cleared", mapId=map_id, nodeId=node_id, level=prog_after, totalLevels=total,
            method=method, lineup=current_lineup_ps(), **fields,
        )

    def cell(value: Any) -> int | None:
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    def record_step(entry: dict[str, Any]) -> dict[str, Any]:
        entry = {"seq": len(out["steps"]) + 1, **entry}
        out["steps"].append(entry)
        return entry

    def exec_op(op: str, **kw: Any) -> tuple[dict[str, Any], Any]:
        action = build_action(op, **kw)
        val = client.eval(build_js(action, True, wait_ms))
        resp = val.get("response") if isinstance(val, dict) else None
        resp_dict = resp if isinstance(resp, dict) else {}
        br = resp_dict.get("br") if isinstance(resp_dict.get("br"), dict) else {}
        new_raw = val.get("after") if isinstance(val, dict) else None
        write_status = classify_response(resp) if resp is not None else None
        readback_ok = bool(isinstance(new_raw, dict) and response_ok(new_raw))
        confirmed_ambiguous = False
        if write_status is not None:
            out["writeAttempted"] = int(out.get("writeAttempted") or 0) + 1
            if write_status["ok"]:
                out["writeOk"] = int(out.get("writeOk") or 0) + 1
            elif write_status["ambiguous"]:
                out["ambiguousWrite"] = int(out.get("ambiguousWrite") or 0) + 1
                out["ambiguousPendingWrite"] = int(out.get("ambiguousPendingWrite") or 0) + 1
                payload = val.get("payload") if isinstance(val, dict) and isinstance(val.get("payload"), dict) else action.get("payload")
                before_raw = val.get("before") if isinstance(val, dict) else None
                if readback_ok and verify_op_effect_by_state(op, payload, before_raw, new_raw):
                    confirmed_ambiguous = True
                    out["ambiguousConfirmedWrite"] = int(out.get("ambiguousConfirmedWrite") or 0) + 1
                    out["ambiguousPendingWrite"] = max(0, int(out.get("ambiguousPendingWrite") or 0) - 1)
                    out["verifiedByReadback"] = True
                    msg = f"写响应不确定（{response_error(resp)}），但写后回读已确认成功"
                    warnings = out.setdefault("warnings", [])
                    if msg not in warnings:
                        warnings.append(msg)
                    if isinstance(val, dict):
                        val["ok"] = True
                        errs = [e for e in (val.get("errors") or []) if not str(e).startswith("写命令失败：")]
                        val["errors"] = errs
        entry = {
            "op": op,
            "payload": val.get("payload") if isinstance(val, dict) else action.get("payload"),
            "ok": bool(val.get("ok")) if isinstance(val, dict) else False,
            "r": resp_dict.get("r") if resp else None,
            "ambiguousWrite": bool(write_status and write_status.get("ambiguous") and not write_status.get("ok")),
            "ambiguousConfirmedWrite": confirmed_ambiguous,
            "verifiedByReadback": confirmed_ambiguous,
            "readbackAvailable": readback_ok,
            "error": (None if confirmed_ambiguous else (response_error(resp) if resp is not None and not response_ok(resp) else None)),
            "battleWin": br.get("win") if br else None,
            "battleId": br.get("bi") if br else None,
            "battleLogPath": None,
            "battleLogSummary": None,
            "battleLogError": None,
            "progressAfter": None,
            "nodePassedAfter": None,
        }
        if br and battle_log_dir:
            try:
                log_path, log_summary = save_server_battle_log(br, battle_log_dir, len(out["steps"]) + 1)
                entry["battleLogPath"] = log_path
                entry["battleLogSummary"] = log_summary
            except Exception as exc:  # 保存日志失败不能改写挑战请求结果
                entry["battleLogError"] = f"{type(exc).__name__}: {exc}"
        if isinstance(new_raw, dict) and response_ok(new_raw):
            entry["progressAfter"] = (new_raw.get("ps") or [])
        if resp is None and isinstance(val, dict) and val.get("errors"):
            entry["error"] = "; ".join(str(x) for x in val.get("errors") or [])
        record_step(entry)
        return (val if isinstance(val, dict) else {}), (new_raw if isinstance(new_raw, dict) and response_ok(new_raw) else None)

    def stop(reason: str, message: str = "") -> None:
        if reason:
            out["stopReason"] = reason
        if message:
            out["errors"].append(message)

    def set_stop_context(map_id: int, node: dict[str, Any], node_id: int, prog: int, lvl: dict[str, Any]) -> None:
        level_type = int(lvl.get("levelType") or 0)
        params = str(lvl.get("typeParams") or "").strip()
        enemy_team_id = int(params) if level_type in (1, 5) and params.isdigit() and int(params) > 0 else None
        out["stopContext"] = {
            "mapId": map_id,
            "nodeId": node_id,
            "nodeName": node.get("name") or "",
            "levelIndex": prog + 1,
            "levelId": lvl.get("levelId"),
            "levelType": level_type,
            "typeParams": params,
            "enemyTeamId": enemy_team_id,
            "stageId": f"newbietraining-m{map_id}n{node_id}l{prog + 1}",
        }

    def enforce_time_budget() -> bool:
        """达到批次时间上限时在关卡/战斗边界停止，避免长时间静默尝试。"""
        if time_budget_exhausted(started_at, max_duration_sec):
            out["timeBudgetReached"] = True
            stop("time-budget", f"达到批次时间上限 {out['maxDurationSec']:g}s，已提前停止；可重跑继续")
            return True
        return False

    current_lineup_idx: int | None = None
    lineup_attempts = 0
    last_battle_ts = 0.0
    battle_interval_sec = max(0.0, float(battle_interval_ms) / 1000.0)

    def wait_battle_slot() -> None:
        nonlocal last_battle_ts
        if battle_interval_sec > 0 and last_battle_ts > 0:
            remain = battle_interval_sec - (time.time() - last_battle_ts)
            if remain > 0:
                time.sleep(remain)
        last_battle_ts = time.time()

    formation_opts: dict[str, Any] = {}
    if hero_skill is not None:
        formation_opts["hero_skill"] = int(hero_skill)
    if psychics_skill is not None:
        formation_opts["psychics_skill"] = int(psychics_skill)
    if affix_attribute_id is not None:
        formation_opts["affix_attribute_id"] = int(affix_attribute_id)
    if transform_target is not None:
        formation_opts["transform_target"] = int(transform_target)

    def apply_lineup(idx: int) -> bool:
        nonlocal current_lineup_idx
        ps = candidates[idx]
        res = client.eval(build_formation_js(ps, wait_ms, **formation_opts))
        ev = evaluate_formation_write(ps, res)
        ok = bool(ev["ok"])
        out["writeAttempted"] = int(out.get("writeAttempted") or 0) + int(ev["writeAttempted"])
        out["writeOk"] = int(out.get("writeOk") or 0) + int(ev["writeOk"])
        out["ambiguousWrite"] = int(out.get("ambiguousWrite") or 0) + int(ev["ambiguousWrite"])
        out["ambiguousConfirmedWrite"] = int(out.get("ambiguousConfirmedWrite") or 0) + int(ev["ambiguousConfirmedWrite"])
        out["ambiguousPendingWrite"] = int(out.get("ambiguousPendingWrite") or 0) + int(ev.get("ambiguousPendingWrite") or 0)
        if ev["verifiedByReadback"]:
            out["verifiedByReadback"] = True
        for msg in ev.get("warnings") or []:
            if msg not in out.setdefault("warnings", []):
                out["warnings"].append(msg)
        entry = {
            "op": "set-formation",
            "payload": {"lineupIndex": idx, "ps": ps, **formation_opts},
            "ok": ok,
            "r": None,
            "error": None if ok else ((res or {}).get("error") if isinstance(res, dict) else "formation response missing"),
            "writeAttempted": ev["writeAttempted"],
            "writeOk": ev["writeOk"],
            "ambiguousWrite": ev["ambiguousWrite"],
            "ambiguousConfirmedWrite": ev["ambiguousConfirmedWrite"],
            "ambiguousPendingWrite": ev.get("ambiguousPendingWrite", 0),
            "verifiedByReadback": ev["verifiedByReadback"],
            "warnings": ev["warnings"],
            "battleWin": None,
            "battleId": None,
            "progressAfter": None,
            "nodePassedAfter": None,
            "lineupIndex": idx,
            "ps": ps,
            "svc_ps": res.get("svc_ps") if isinstance(res, dict) else None,
            "svc_power": res.get("svc_power") if isinstance(res, dict) else None,
            "svc_hero_skill": res.get("svc_hero_skill") if isinstance(res, dict) else None,
            "svc_psychics_skill": res.get("svc_psychics_skill") if isinstance(res, dict) else None,
            "svc_affix": res.get("svc_affix") if isinstance(res, dict) else None,
        }
        record_step(entry)
        if ok:
            current_lineup_idx = idx
        return ok

    baseline_lczdl = before_raw.get("lczdl") if isinstance(before_raw, dict) else None
    changed = False
    processed_nodes = 0
    for map_id in maps:
        nodes = stages.get(map_id) or []
        if not nodes:
            continue
        flags = map_node_list(raw, map_id)
        if len(flags) >= len(nodes) and all(bool(x) for x in flags[:len(nodes)]):
            continue
        if raw.get("curm") != map_id:
            val, new_raw = exec_op("change-map", map_id=map_id)
            if new_raw is not None:
                raw = new_raw
            elif val.get("after") is not None:
                raw = val.get("after")
            if not val.get("ok"):
                stop("change-map-failed", f"切换到地图 {map_id} 失败：{response_error(val.get('response'))}")
                break
            changed = True
        ps_now = raw.get("ps")
        if not isinstance(ps_now, list) or len(ps_now) != len(nodes):
            stop("map-progress-mismatch", f"地图 {map_id} 切换后节点进度数组长度异常：ps={ps_now}，期望 {len(nodes)} 项")
            break
        for node in nodes:
            if out.get("stopReason"):
                break
            if enforce_time_budget():
                break
            node_id = int(node.get("nodeId") or 0)
            idx = int(node.get("nodeIndex") or 0) - 1
            flags = map_node_list(raw, map_id)
            if 0 <= idx < len(flags) and bool(flags[idx]):
                continue
            processed_nodes += 1
            levels = list(node.get("levels") or [])
            if raw.get("curm") != map_id or raw.get("curn") != node_id:
                val, new_raw = exec_op("move", map_id=map_id, node=node_id)
                if new_raw is not None:
                    raw = new_raw
                elif val.get("after") is not None:
                    raw = val.get("after")
                if not val.get("ok"):
                    stop("move-failed", f"移动到地图 {map_id} 节点 {node_id} 失败：{response_error(val.get('response'))}")
                    break
                changed = True
            prog = map_progress(raw, map_id, idx)
            if prog < 0 or prog > len(levels):
                stop("bad-progress", f"地图 {map_id} 节点 {node_id} 进度异常：{prog}/{len(levels)}")
                break
            while prog < len(levels):
                if enforce_time_budget():
                    break
                lvl = levels[prog]
                level_type = int(lvl.get("levelType") or 0)
                if level_type == 2:
                    val, new_raw = exec_op("open-box")
                    if new_raw is not None:
                        raw = new_raw
                    elif val.get("after") is not None:
                        raw = val.get("after")
                    new_prog = map_progress(raw, map_id, idx)
                    changed = True
                    if val.get("ok") and new_prog > prog:
                        prog = new_prog
                        emit_level_cleared(map_id, node, node_id, prog, len(levels), "open-box")
                        continue
                    stop("open-box-failed", f"地图 {map_id} 节点 {node_id} 宝箱开启失败：{response_error(val.get('response'))}")
                    break
                if level_type in (1, 4, 5):
                    val, new_raw = exec_op("quick-pass")
                    if new_raw is not None:
                        raw = new_raw
                    elif val.get("after") is not None:
                        raw = val.get("after")
                    changed = True
                    new_prog = map_progress(raw, map_id, idx)
                    if val.get("ok") and new_prog > prog:
                        prog = new_prog
                        emit_level_cleared(map_id, node, node_id, prog, len(levels), "quick-pass")
                        continue
                    resp = val.get("response") if isinstance(val.get("response"), dict) else {}
                    code = cell(resp.get("r"))
                    # 快速通过不满足条件（战力/不支持）时，改用真实战斗；失败可按候选阵轮换重试。
                    if not val.get("ok") and code in (-4, -8, -9):
                        battle_op = "challenge-boss" if level_type == 5 else "challenge"
                        lineup_attempts = 0
                        not_settled_attempts = 0
                        same_lineup_losses = 0
                        while True:
                            if candidates and current_lineup_idx is None:
                                if not apply_lineup(0):
                                    stop("formation-failed", f"地图 {map_id} 节点 {node_id} 第 {prog + 1} 小关写入阵容候选 0 失败")
                                    break
                            if enforce_time_budget():
                                break
                            wait_battle_slot()
                            val2, new_raw2 = exec_op(battle_op)
                            if new_raw2 is not None:
                                raw = new_raw2
                            elif val2.get("after") is not None:
                                raw = val2.get("after")
                            resp2 = val2.get("response") if isinstance(val2.get("response"), dict) else {}
                            br = resp2.get("br") if isinstance(resp2.get("br"), dict) else {}
                            new_prog2 = map_progress(raw, map_id, idx)
                            win_code = cell(br.get("win"))
                            if val2.get("ok") and win_code == 0 and new_prog2 > prog:
                                prog = new_prog2
                                lineup_attempts = 0
                                emit_level_cleared(map_id, node, node_id, prog, len(levels), battle_op, battleWin=0, battleId=br.get("bi"))
                                break
                            if not br:
                                # 没有 br 说明不是已结算的战斗（例如挑战太频繁/回包异常），不轮换阵容，退避后同阵重试。
                                not_settled_attempts += 1
                                reason = f"地图 {map_id} 节点 {node_id} 第 {prog + 1} 小关挑战未结算：{response_error(val2.get('response'))}"
                                if not_settled_attempts < max(1, int(battle_retry_limit)):
                                    continue
                                stop("challenge-failed", reason + f"；同阵重试 {not_settled_attempts} 次仍未结算")
                                break
                            not_settled_attempts = 0
                            reason = f"地图 {map_id} 节点 {node_id} 第 {prog + 1} 小关战斗失败（br.win={br.get('win')}）"
                            same_lineup_losses += 1
                            if same_lineup_losses < max_same_lineup_tries:
                                emit(f"{reason}，同阵刷关 {same_lineup_losses}/{max_same_lineup_tries}（继续原阵第 {same_lineup_losses + 1} 次）",
                                     event="battle-retry", mapId=map_id, nodeId=node_id, level=prog + 1,
                                     lineup=current_lineup_ps(), sameLineupTry=same_lineup_losses,
                                     maxTries=max_same_lineup_tries)
                                continue
                            same_lineup_losses = 0
                            lineup_attempts += 1
                            if candidates:
                                next_idx = (current_lineup_idx if current_lineup_idx is not None else 0) + 1
                                if next_idx < len(candidates) and lineup_attempts < max_tries:
                                    emit(f"{reason}，同阵已刷 {max_same_lineup_tries} 次，切换阵容候选 {next_idx + 1}/{len(candidates)}", event="battle-lost", mapId=map_id, nodeId=node_id, level=prog + 1, lineup=current_lineup_ps())
                                    if apply_lineup(next_idx):
                                        continue
                                    stop("formation-failed", reason + f"；写入阵容候选 {next_idx} 失败")
                                    break
                                set_stop_context(map_id, node, node_id, prog, lvl)
                                stop("battle-lost", reason + f"；每套阵容同阵刷关 {max_same_lineup_tries} 次，已尝试 {lineup_attempts} 个阵容候选")
                            else:
                                set_stop_context(map_id, node, node_id, prog, lvl)
                                stop("battle-lost", reason + f"；同阵已刷关 {max_same_lineup_tries} 次")
                            break
                        if out.get("stopReason"):
                            break
                        continue
                    stop("quick-pass-failed", f"地图 {map_id} 节点 {node_id} 第 {prog + 1} 小关快速通过失败：{response_error(resp)}")
                    break
                if level_type == 3:
                    val, new_raw = exec_op("quick-pass")
                    if new_raw is not None:
                        raw = new_raw
                    elif val.get("after") is not None:
                        raw = val.get("after")
                    changed = True
                    new_prog = map_progress(raw, map_id, idx)
                    if val.get("ok") and new_prog > prog:
                        prog = new_prog
                        emit_level_cleared(map_id, node, node_id, prog, len(levels), "quick-pass")
                        continue
                    # 快速通过失败：走 1034_2_7 通行证/助力挑战，payload 需合并当前阵型 toServerObj()。
                    lineup_attempts = 0
                    not_settled_attempts = 0
                    same_lineup_losses = 0
                    while True:
                        if candidates and current_lineup_idx is None:
                            if not apply_lineup(0):
                                stop("formation-failed", f"地图 {map_id} 节点 {node_id} 第 {prog + 1} 小关写入阵容候选 0 失败")
                                break
                        if enforce_time_budget():
                            break
                        wait_battle_slot()
                        val2, new_raw2 = exec_op("try-use-pass")
                        if new_raw2 is not None:
                            raw = new_raw2
                        elif val2.get("after") is not None:
                            raw = val2.get("after")
                        resp2 = val2.get("response") if isinstance(val2.get("response"), dict) else {}
                        br = resp2.get("br") if isinstance(resp2.get("br"), dict) else {}
                        new_prog2 = map_progress(raw, map_id, idx)
                        win_code = cell(br.get("win"))
                        if val2.get("ok") and win_code == 0 and new_prog2 > prog:
                            prog = new_prog2
                            lineup_attempts = 0
                            emit_level_cleared(map_id, node, node_id, prog, len(levels), "try-use-pass", battleWin=0, battleId=br.get("bi"))
                            break
                        if not br:
                            not_settled_attempts += 1
                            reason = f"地图 {map_id} 节点 {node_id} 第 {prog + 1} 小关助力挑战未结算：{response_error(val2.get('response'))}"
                            if not_settled_attempts < max(1, int(battle_retry_limit)):
                                continue
                            stop("challenge-failed", reason + f"；同阵重试 {not_settled_attempts} 次仍未结算")
                            break
                        not_settled_attempts = 0
                        reason = f"地图 {map_id} 节点 {node_id} 第 {prog + 1} 小关助力挑战失败（br.win={br.get('win')}）"
                        same_lineup_losses += 1
                        if same_lineup_losses < max_same_lineup_tries:
                            emit(f"{reason}，同阵刷关 {same_lineup_losses}/{max_same_lineup_tries}（继续原阵第 {same_lineup_losses + 1} 次）",
                                 event="battle-retry", mapId=map_id, nodeId=node_id, level=prog + 1,
                                 lineup=current_lineup_ps(), sameLineupTry=same_lineup_losses,
                                 maxTries=max_same_lineup_tries)
                            continue
                        same_lineup_losses = 0
                        lineup_attempts += 1
                        if candidates:
                            next_idx = (current_lineup_idx if current_lineup_idx is not None else 0) + 1
                            if next_idx < len(candidates) and lineup_attempts < max_tries:
                                emit(f"{reason}，同阵已刷 {max_same_lineup_tries} 次，切换阵容候选 {next_idx + 1}/{len(candidates)}", event="battle-lost", mapId=map_id, nodeId=node_id, level=prog + 1, lineup=current_lineup_ps())
                                if apply_lineup(next_idx):
                                    continue
                                stop("formation-failed", reason + f"；写入阵容候选 {next_idx} 失败")
                                break
                            set_stop_context(map_id, node, node_id, prog, lvl)
                            stop("battle-lost", reason + f"；每套阵容同阵刷关 {max_same_lineup_tries} 次，已尝试 {lineup_attempts} 个阵容候选")
                        else:
                            set_stop_context(map_id, node, node_id, prog, lvl)
                            stop("battle-lost", reason + f"；同阵已刷关 {max_same_lineup_tries} 次")
                        break
                    if out.get("stopReason"):
                        break
                    continue
                stop("unsupported-level-type", f"地图 {map_id} 节点 {node_id} 第 {prog + 1} 小关类型 {level_type} 暂不支持自动挑战")
                break
            if out.get("stopReason"):
                break
            flags = map_node_list(raw, map_id)
            passed = bool(flags[idx]) if 0 <= idx < len(flags) else False
            if not passed:
                if str(node.get("finishBonus") or "").strip():
                    val, new_raw = exec_op("pass-reward", map_id=map_id, node=node_id)
                    if new_raw is not None:
                        raw = new_raw
                    elif val.get("after") is not None:
                        raw = val.get("after")
                    changed = True
                    flags = map_node_list(raw, map_id)
                    passed = bool(flags[idx]) if 0 <= idx < len(flags) else False
                    if not passed:
                        stop("pass-reward-failed", f"地图 {map_id} 节点 {node_id} 通关奖励领取失败：{response_error(val.get('response'))}")
                        break
                    reward = describe_reward_code(node.get("finishBonus"))
                    if out.get("steps") and out["steps"][-1].get("op") == "pass-reward":
                        out["steps"][-1]["rewardLabel"] = reward["label"]
                        out["steps"][-1]["rewardNames"] = reward["names"]
                    reward_text = f"：{reward['label']}" if reward.get("label") else ""
                    emit(
                        f"完成 地图{map_id} 节点{node_id}「{node.get('name') or ''}」并领取通关奖励{reward_text}",
                        event="node-reward", mapId=map_id, nodeId=node_id,
                        finishBonus=node.get("finishBonus"), finishBonusLabel=reward["label"],
                        finishBonusNames=reward["names"],
                    )
                else:
                    stop("node-not-passed", f"地图 {map_id} 节点 {node_id} 小关已打完但节点未标记通关")
                    break
            if max_nodes and processed_nodes >= int(max_nodes):
                out["batchLimitReached"] = True
                break
        if out.get("stopReason"):
            break
        if max_nodes and processed_nodes >= int(max_nodes):
            break
    out["after"] = raw
    out["ok"] = not out.get("stopReason")
    if out.get("stopReason") and out["stopReason"] not in ("preview",) and not out["errors"]:
        out["errors"].append(out["stopReason"])
    out["changed"] = changed
    out["lczdlBefore"] = baseline_lczdl
    out["lczdlAfter"] = raw.get("lczdl") if isinstance(raw, dict) else None
    out["stepCounts"] = {}
    for st in out["steps"]:
        key = str(st.get("op"))
        out["stepCounts"][key] = out["stepCounts"].get(key, 0) + 1
    if out.get("stopReason"):
        emit(f"已停止：{out.get('stopReason')} {('；'.join(str(x) for x in (out.get('errors') or [])))[:300]}", event="stopped", stopReason=out.get("stopReason"))
    out["failedStepCount"] = sum(1 for st in out["steps"] if not st.get("ok"))
    battle_ops = ("challenge", "challenge-boss", "try-use-pass")
    out["battleCount"] = sum(1 for st in out["steps"] if st.get("op") in battle_ops)
    out["battleWinCount"] = sum(1 for st in out["steps"] if st.get("op") in battle_ops and st.get("ok") and st.get("battleWin") == 0)
    out["battleLossCount"] = sum(1 for st in out["steps"] if st.get("op") in battle_ops and st.get("ok") and st.get("battleWin") == 1)
    return out
