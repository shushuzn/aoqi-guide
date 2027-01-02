"""逐梦之途挑战失败自动闭环主循环（`run_loop`）。

从 `scripts/aoqi-newbietraining-loop.py` 迁入；shell/模块加载、官方攻略查询、面板刷新与
回放门禁由脚本注入，保留现有测试 patch 点与门禁行为。
"""
from __future__ import annotations

import argparse
import os
import sys
import time

from aoqi.challenges import challenge_policy as CHALLENGE_POLICY
from aoqi.events import local_confirm_gate as LOCAL_CONFIRM_GATE
from aoqi.newbie.newbietraining_loop import (
    assert_outside_repo,
    battle_report_from_br,
    choose_solve_candidate,
    effective_slots,
    extract_lineup_sids_from_file,
    lineup_to_spec,
    map_sids_to_pet_ids,
    ps_from_pet_lineup,
    read_json,
    resolve_summon_pair,
    solve_cache_key,
    sync_profile_args,
    write_cultivation_plan,
    write_json,
)

HERE = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "scripts")
REPO = os.path.dirname(HERE)
SIM_DIR = os.path.join(REPO, "sim")


def run_loop(args: argparse.Namespace, *, run_cmd, load_bt_module, load_pet_move_module,
             query_official_strategy, refresh_panels, run_replay_gate) -> tuple[int, dict]:
    max_same_lineup_tries = CHALLENGE_POLICY.require_same_lineup_tries(
        getattr(args, "same_lineup_tries", CHALLENGE_POLICY.SAME_LINEUP_DEFAULT_TRIES),
        flag="--same-lineup-tries",
    )
    started = time.time()
    out_dir = assert_outside_repo(args.out_dir, "--out-dir")
    os.makedirs(out_dir, exist_ok=True)
    state_path = os.path.join(out_dir, "loop-state.json")
    state: dict = {
        "schema": "aoqi-challenge-loop/1",
        "ok": False,
        "stopReason": None,
        "attempt": 0,
        "steps": [],
        "sameLineupTries": max_same_lineup_tries,
        "startedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }

    def step(event: str, message: str, **fields) -> None:
        rec = {"elapsedSec": round(time.time() - started, 1), "event": event,
               "message": message, **fields}
        state["steps"].append(rec)
        state["elapsedSec"] = rec["elapsedSec"]
        write_json(state_path, state)
        print(f"[progress +{rec['elapsedSec']}s] {message}", file=sys.stderr, flush=True)

    def finish(code: int, reason: str | None, message: str, **fields) -> tuple[int, dict]:
        state["ok"] = (code == 0)
        state["stopReason"] = reason
        state["message"] = message
        state["updatedAt"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        state["elapsedSec"] = round(time.time() - started, 1)
        state.update(fields)
        write_json(state_path, state)
        step("finish", message, stopReason=reason)
        return code, state

    stage_path = os.path.abspath(args.stage_file) if args.stage_file else None
    lineup_path = os.path.abspath(args.lineup_file) if args.lineup_file else None
    if args.hero_skill is None or args.psychics_skill is None or args.affix is None:
        return finish(1, "missing-formation-config",
                      "闭环写阵需要 --hero-skill、--psychics-skill、--affix，避免换阵清空配置")
    if not os.path.exists(args.pool_file):
        return finish(1, "missing-pool", f"找不到候选池 {args.pool_file}")
    if not os.path.exists(args.panel_file):
        plan_sids = extract_lineup_sids_from_file(lineup_path)
        plan_path, plan = write_cultivation_plan(
            out_dir, args, reason="missing-panel", stage_path=stage_path,
            lineup_sids=plan_sids)
        step("cultivation-plan", f"已生成只读培养计划（缺面板）：{plan_path}")
        return finish(1, "missing-panel", f"找不到面板文件 {args.panel_file}",
                      cultivationPlanPath=plan_path,
                      cultivationPlanStatus=plan.get("confirmStatus") if plan.get("ok") else "error")
    if not os.path.exists(args.owned_file):
        return finish(1, "missing-owned", f"找不到拥有快照 {args.owned_file}")

    models_dir = os.path.join(SIM_DIR, "models")
    resolved_pair = None
    pair_audit = None
    if getattr(args, "summon_pair", None):
        try:
            resolved_pair, pair_audit = resolve_summon_pair(
                args.summon_pair, args.owned_file, models_dir)
        except ValueError as exc:
            return finish(2, "invalid-summon-pair", str(exc))
        args._summon_pair_sids = [resolved_pair[0], resolved_pair[1]]
        state["summonPair"] = pair_audit
    else:
        args._summon_pair_sids = None
    slots = effective_slots(args)
    bt = load_bt_module()
    api = bt.load_api_module()
    client = api.AQLibClient(
        cdp=args.cdp, headless=bool(args.headless),
        chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"), startup_timeout=60,
    )
    stages = bt.load_stage_config()
    challenge_seq = 0
    need_write_formation = False
    same_lineup_losses = 0
    same_lineup_key = None
    strategy_checked_stage = None
    last_battle_report = None
    current_confirm_file = str(args.confirm_file or "")
    current_confirm_stage = str(args.confirm_stage or "")

    try:
        with client:
            step("session", "已连接游戏会话，浏览器会话将在整个闭环中复用")
            while True:
                state["attempt"] += 1
                attempt = int(state["attempt"])
                if args.max_attempts and attempt > args.max_attempts:
                    return finish(2, "max-attempts", f"达到最大尝试次数 {args.max_attempts}")
                if args.max_duration_sec and time.time() - started > args.max_duration_sec:
                    return finish(2, "duration-limit", f"达到单批时长上限 {args.max_duration_sec}s")

                if need_write_formation:
                    if not args._pending_ps:
                        return finish(2, "missing-formation", "缺少待写入阵型")
                    if hasattr(bt, "validate_formation_contracts"):
                        pets = read_json(args.owned_file).get("pets")
                        try:
                            bt.validate_formation_contracts(args._pending_ps, pets if isinstance(pets, list) else [])
                        except Exception as exc:
                            return finish(2, "formation-contract-invalid",
                                          f"阵型校验失败：{exc}",
                                          ps=args._pending_ps)
                    res = client.eval(bt.build_formation_js(
                        args._pending_ps, args.wait_ms,
                        hero_skill=args.hero_skill, psychics_skill=args.psychics_skill,
                        affix_attribute_id=args.affix,
                    ))
                    form = bt.build_set_formation_result(
                        args._pending_ps, res, hero_skill=args.hero_skill,
                        psychics_skill=args.psychics_skill, affix_attribute_id=args.affix,
                    )
                    write_json(os.path.join(out_dir, f"formation-attempt{attempt}.json"), form)
                    if not form.get("ok"):
                        return finish(2, "formation-write-failed", "写阵/回读失败",
                                      formation=form)
                    step("formation", f"已写入新阵并回读校验（战力 {res.get('svc_power')}）")
                    need_write_formation = False
                    same_lineup_losses = 0
                    same_lineup_key = None

                # --- 发起一次实战挑战：所有挑战前强制本地确认门禁 ---
                if not current_confirm_file:
                    return finish(2, "local-confirm-required",
                                  "缺少本地确认文件 --confirm-file，已阻断挑战（禁止直接实战试探）")
                want_stages = [current_confirm_stage] if current_confirm_stage else None
                ok_conf, conf_issues, _conf_sum = LOCAL_CONFIRM_GATE.validate_file(
                    current_confirm_file, want_stages)
                if not ok_conf:
                    return finish(2, "local-confirm-gate-failed",
                                  "本地模拟确认门禁未通过，已阻断挑战：" + "；".join(conf_issues),
                                  confirmFile=current_confirm_file)
                challenge_seq += 1
                action = bt.build_action("challenge")
                val = client.eval(bt.build_js(action, True, args.wait_ms))
                result_path = os.path.join(out_dir, f"challenge-attempt{attempt}.json")
                resp = val.get("response") if isinstance(val, dict) else None
                br = bt.battle_result(resp)
                result_doc = {
                    "ok": val.get("ok") if isinstance(val, dict) else False,
                    "applied": val.get("applied") if isinstance(val, dict) else False,
                    "op": "challenge", "attempt": attempt,
                    "response": resp, "before": val.get("before") if isinstance(val, dict) else None,
                    "after": val.get("after") if isinstance(val, dict) else None,
                    "errors": (val.get("errors") if isinstance(val, dict) else []) or [],
                    "payload": val.get("payload") if isinstance(val, dict) else None,
                    "elapsedSec": val.get("elapsedSec") if isinstance(val, dict) else None,
                }
                if br is None:
                    write_json(result_path, result_doc)
                    return finish(2, "challenge-no-result", "挑战回包没有 br 战斗结果",
                                  resultPath=result_path)
                try:
                    win = int(br.get("win"))
                except (TypeError, ValueError):
                    win = None
                result_doc["battleWin"] = win
                write_json(result_path, result_doc)
                if win == 0:
                    step("cleared", f"第 {attempt} 次挑战获胜（battleId={br.get('bi')}）",
                         battleId=br.get("bi"), resultPath=result_path)
                    return finish(0, None, "挑战获胜", resultPath=result_path,
                                  battleId=br.get("bi"))
                if win is None:
                    return finish(2, "challenge-bad-win", f"无法识别挑战结果 win={br.get('win')}",
                                  resultPath=result_path)

                # --- 战败：同一关同一阵容先刷关，刷满次数后才进入本地校准换阵 ---
                try:
                    ctx = bt.derive_direct_failure_context(val.get("before"), stages)
                except Exception as exc:
                    return finish(2, "context-error", f"无法从挑战前状态定位失败关卡：{exc}",
                                  resultPath=result_path)
                stage_key = (
                    str(ctx.get("stageId") or ""), int(ctx.get("mapId") or 0),
                    int(ctx.get("nodeId") or 0), int(ctx.get("levelIndex") or 0),
                )
                if same_lineup_key == stage_key:
                    same_lineup_losses += 1
                else:
                    same_lineup_key = stage_key
                    same_lineup_losses = 1
                if same_lineup_losses < max_same_lineup_tries:
                    result_doc["sameLineupAttempt"] = same_lineup_losses
                    result_doc["sameLineupTries"] = max_same_lineup_tries
                    write_json(result_path, result_doc)
                    step("battle-retry",
                         f"第 {attempt} 次挑战失败（battleId={br.get('bi')}），同阵刷关 "
                         f"{same_lineup_losses}/{max_same_lineup_tries}，继续原阵挑战",
                         battleId=br.get("bi"), sameLineupTry=same_lineup_losses,
                         maxTries=max_same_lineup_tries, resultPath=result_path)
                    continue
                log_dir = os.path.join(out_dir, "battlelogs")
                log_path, log_summary = bt.save_server_battle_log(br, log_dir, challenge_seq)
                result_doc.update({
                    "stopReason": "battle-lost", "battleLost": True,
                    "stopContext": ctx, "battleLogPath": log_path,
                    "battleLogSummary": log_summary,
                })
                enemy_path = os.path.join(out_dir, f"challenge-attempt{attempt}-enemy.json")
                team_id = ctx.get("enemyTeamId")
                if team_id:
                    eres = client.eval(bt.build_enemy_team_js(int(team_id)))
                    if isinstance(eres, dict) and eres.get("ok"):
                        write_json(enemy_path, eres)
                    else:
                        result_doc["enemyTeamError"] = "敌方队伍查询失败"
                write_json(result_path, result_doc)
                last_battle_report = battle_report_from_br(br)
                step("battle-lost", f"第 {attempt} 次挑战失败（battleId={br.get('bi')}，耗时 {val.get('elapsedSec')}s），"
                                    f"同阵已刷 {same_lineup_losses}/{max_same_lineup_tries} 次，优先读取官方攻略")

                # --- 优先读取官方通用挑战攻略（1036_1，只读）：有完整可用阵容则直接写阵挑战；
                # 缺失精灵若可直接新获得/领取则停下提示用户确认，不当作“缺精灵阻塞”直接进回退求解。
                if team_id and strategy_checked_stage != stage_key:
                    strategy_checked_stage = stage_key
                    sdoc = query_official_strategy(client, int(team_id), args, stages, val.get("before"))
                    strategy_path = os.path.join(out_dir, f"strategy-attempt{attempt}.json")
                    write_json(strategy_path, sdoc)
                    analysis = sdoc.get("analysis") if isinstance(sdoc.get("analysis"), dict) else {}
                    state["officialStrategy"] = {
                        "ok": sdoc.get("ok"),
                        "path": strategy_path,
                        "teamId": int(team_id),
                        "summary": analysis.get("summary"),
                    }
                    if sdoc.get("ok") and analysis.get("officialAvailable"):
                        missing = analysis.get("missingPets") or []
                        direct_missing = [mp for mp in missing if mp.get("directClaimAvailable")]
                        if direct_missing:
                            names = "、".join(
                                f"{mp.get('name') or mp.get('raceId')}（raceId={mp.get('raceId')}）"
                                for mp in direct_missing
                            )
                            hints = []
                            for mp in direct_missing:
                                for src in mp.get("directClaimSources") or []:
                                    hint = src.get("applyHint") or src.get("note")
                                    if hint:
                                        hints.append(f"raceId={mp.get('raceId')}：{hint}")
                            return finish(
                                2, "strategy-missing-pet-direct-claimable",
                                f"官方攻略缺少精灵 {names}，但可直接新获得/领取；请用户确认后领取"
                                f"（{'; '.join(hints)}），本闭环不代发领取",
                                strategyPath=strategy_path, missingPets=direct_missing,
                            )
                        form = analysis.get("accountFormation") if isinstance(analysis.get("accountFormation"), dict) else {}
                        if form.get("valid") and form.get("ps"):
                            move_to_pack = form.get("moveToPack") or []
                            if move_to_pack:
                                pm = load_pet_move_module()
                                for mv in move_to_pack:
                                    pid = int(mv.get("petId") or 0)
                                    mres = client.eval(pm.build_move_js(pid, args.wait_ms))
                                    move_path = os.path.join(out_dir, f"strategy-move-attempt{attempt}-{pid}.json")
                                    write_json(move_path, mres)
                                    if not (isinstance(mres, dict) and mres.get("ok")):
                                        errs = (mres or {}).get("errors") if isinstance(mres, dict) else None
                                        return finish(
                                            2, "official-strategy-move-failed",
                                            f"官方攻略所需精灵 {mv.get('name')}（实例 {pid}）从仓库取回背包失败："
                                            f"{errs or (mres or {}).get('response') if isinstance(mres, dict) else mres}",
                                            strategyPath=strategy_path, movePath=move_path,
                                        )
                                step("move-to-pack",
                                     f"官方攻略所需仓库精灵已取回背包：{len(move_to_pack)} 只",
                                     petIds=[int(mv.get("petId") or 0) for mv in move_to_pack])
                            args._pending_ps = form["ps"]
                            need_write_formation = True
                            same_lineup_losses = 0
                            same_lineup_key = None
                            step("official-strategy",
                                 f"官方攻略 1036_1 可用：映射背包实例并写阵继续挑战（{strategy_path}）",
                                 strategyPath=strategy_path, ps=form["ps"])
                            continue
                        step("official-strategy",
                             f"官方攻略存在但账号无法直接组成完整阵型（缺 {len(analysis.get('missingPets') or [])} 只，{strategy_path}），继续本地模拟回退")
                    else:
                        step("official-strategy",
                             f"官方攻略 1036_1 查询无可用阵容（{sdoc.get('error') or 'empty'}，{strategy_path}），继续本地模拟回退")

                fb_out = os.path.join(out_dir, f"fallback-attempt{attempt}.json")
                fb_stage = os.path.join(out_dir, f"stage-attempt{attempt}.json")
                fb_cmd = [
                    sys.executable, os.path.join(HERE, "aoqi-newbietraining-fallback.py"),
                    "--result", result_path, "--out", fb_out, "--stage-out", fb_stage,
                    "--battle-log", log_path, "--own-file", args.pool_file,
                    "--panel-file", args.panel_file, "--no-solve",
                    "--timeout", str(args.solve_timeout),
                ]
                if os.path.exists(enemy_path):
                    fb_cmd += ["--enemy-team", enemy_path]
                if stage_path and os.path.exists(stage_path):
                    fb_cmd += ["--stage-file", stage_path]
                fb_cmd += sync_profile_args(args)
                fb_res = run_cmd(fb_cmd, timeout=args.fallback_timeout, cwd=REPO)
                fb_doc = read_json(fb_out) if os.path.exists(fb_out) else {}
                if fb_res["returncode"] != 0 or fb_doc.get("ok") is False:
                    return finish(2, "fallback-blocked",
                                  f"本地回退未完成（rc={fb_res['returncode']}）",
                                  fallback=fb_doc, fallbackStderr=fb_res.get("stderr", "")[-2000:])
                stage_path = str(fb_doc.get("stagePath") or fb_stage)
                step("calibrated", f"关卡已按战报校准：{stage_path}",
                     calibrationDiffs=len(fb_doc.get("calibrationDiffs") or []))

                # --- 战报回放门禁 ---
                replay_out = os.path.join(out_dir, f"replay-attempt{attempt}.json")
                gate_rc, gate_doc = run_replay_gate(
                    args, stage_path, log_path, lineup_path, replay_out, args.confirm_seeds)
                if gate_rc != 0:
                    checks = (gate_doc.get("checks") or {})
                    hp_mismatch = (checks.get("maxHp") or {}).get("mismatches") or []
                    own_hp_bad = [x for x in hp_mismatch if x.get("side") == "A"]
                    if own_hp_bad:
                        sids = [str(x.get("sid")) for x in own_hp_bad if x.get("sid")]
                        step("refresh-panels", f"回放门禁发现己方面板偏差，刷新面板：{','.join(sids)}")
                        ref = refresh_panels(args, sids, timeout=args.refresh_timeout, force=True)
                        if ref["returncode"] != 0:
                            return finish(2, "panel-refresh-failed", "刷新面板失败",
                                          refresh=ref)
                        gate_rc, gate_doc = run_replay_gate(
                            args, stage_path, log_path, lineup_path, replay_out, args.confirm_seeds)
                if gate_rc != 0:
                    return finish(2, "replay-gate-failed",
                                  "回放门禁不一致，停止盲打", replayGate=gate_doc)
                step("replay-gate", "战报回放门禁通过（初始气势/契约复生/进场生命/行动序列一致）",
                     matchedSeeds=((gate_doc.get("checks") or {}).get("outcomeReplay") or {}).get("matchedSeeds"))

                # --- 求解（相同输入命中缓存则复用） ---
                work_dir = os.path.join(out_dir, f"solve-attempt{attempt}")
                os.makedirs(work_dir, exist_ok=True)
                cache_meta_path = os.path.join(out_dir, "solve-cache.json")
                cache_meta = read_json(cache_meta_path) if os.path.exists(cache_meta_path) else {}
                key = solve_cache_key(args, stage_path)
                solve_path = os.path.join(work_dir, "solve.json")
                if cache_meta.get("key") == key and cache_meta.get("out") and os.path.exists(cache_meta["out"]):
                    solve_path = cache_meta["out"]
                    solve_doc = read_json(solve_path)
                    step("solve-cache", f"命中求解缓存：{solve_path}")
                else:
                    step("solve", "开始本地求解（多 seed 复评并行）")
                    solve_cmd = [
                        sys.executable, os.path.join(SIM_DIR, "solve.py"),
                        "--stage-file", stage_path, "--own-file", args.pool_file,
                        "--panel-file", args.panel_file, "--slots", str(slots),
                        "--restarts", str(args.restarts), "--max-rounds", str(args.max_rounds),
                        "--battle-seed", str(args.battle_seed), "--policy", "column",
                        "--battle-seeds", args.confirm_seeds, "--seed-top-k", str(args.top_k),
                        "--out", solve_path,
                    ] + sync_profile_args(args)
                    if resolved_pair:
                        solve_cmd += ["--summon-pair", f"{resolved_pair[0]}:{resolved_pair[1]}"]
                    res = run_cmd(solve_cmd, timeout=args.solve_timeout, cwd=SIM_DIR)
                    if res["returncode"] != 0 or not os.path.exists(solve_path):
                        return finish(2, "solve-failed", f"本地求解失败（rc={res['returncode']}）",
                                      solveResult=res)
                    solve_doc = read_json(solve_path)
                    if not solve_doc.get("solution_found"):
                        plan_sids = extract_lineup_sids_from_file(lineup_path) or choose_solve_candidate(solve_doc)
                        plan_path, plan = write_cultivation_plan(
                            out_dir, args, reason="no-solution-found", stage_path=stage_path,
                            solve_doc=solve_doc, lineup_sids=plan_sids,
                            battle_report=last_battle_report, resolved_pair=resolved_pair)
                        step("cultivation-plan", f"已生成只读培养计划：{plan_path}"
                             f"（confirmStatus={plan.get('confirmStatus') if plan.get('ok') else 'error'}，"
                             f"actions={plan.get('recommendedActionCount', 0) if plan.get('ok') else 0}）")
                        return finish(2, "no-solution-found",
                                      f"未找到可行解：{solve_doc.get('verdict_note') or solve_doc.get('verdict')}",
                                      solvePath=solve_path, cultivationPlanPath=plan_path,
                                      cultivationPlanStatus=plan.get("confirmStatus") if plan.get("ok") else "error")
                    write_json(cache_meta_path, {"key": key, "out": solve_path})
                    step("solve", f"求解完成：{solve_doc.get('verdict')}（{res['elapsedSec']}s，结果 {solve_path}）")
                if not solve_doc.get("solution_found"):
                    plan_sids = extract_lineup_sids_from_file(lineup_path) or choose_solve_candidate(solve_doc)
                    plan_path, plan = write_cultivation_plan(
                        out_dir, args, reason="no-solution-found", stage_path=stage_path,
                        solve_doc=solve_doc, lineup_sids=plan_sids,
                        battle_report=last_battle_report, resolved_pair=resolved_pair)
                    step("cultivation-plan", f"已生成只读培养计划：{plan_path}"
                         f"（confirmStatus={plan.get('confirmStatus') if plan.get('ok') else 'error'}，"
                         f"actions={plan.get('recommendedActionCount', 0) if plan.get('ok') else 0}）")
                    return finish(2, "no-solution-found",
                                  solve_doc.get("verdict_note") or "未找到可行解", solvePath=solve_path,
                                  cultivationPlanPath=plan_path,
                                  cultivationPlanStatus=plan.get("confirmStatus") if plan.get("ok") else "error")

                # --- 选候选阵容 → 刷新候选面板 → 多 seed 并行确认 ---
                chosen = None
                last_confirm_doc = None
                candidates = solve_doc.get("results") or []
                for idx, cand in enumerate(candidates[:max(1, int(args.top_k))]):
                    raw_lineup = sorted((int(x[0]), str(x[1])) for x in (cand.get("state") or []))
                    if not raw_lineup:
                        continue
                    try:
                        pet_lineup, map_audit = map_sids_to_pet_ids(
                            raw_lineup, args.owned_file, models_dir, summon_pair=resolved_pair)
                    except ValueError as exc:
                        step("confirm", f"候选 {idx + 1} 无法映射背包实例：{exc}")
                        continue
                    sids = [s for _, s in raw_lineup]
                    step("refresh-panels", f"刷新候选 {idx + 1} 上阵精灵面板：{','.join(sids)}")
                    ref = refresh_panels(args, sids, timeout=args.refresh_timeout)
                    if ref["returncode"] != 0:
                        return finish(2, "panel-refresh-failed", "刷新候选面板失败", refresh=ref)
                    confirm_out = os.path.join(work_dir, f"confirm-cand{idx + 1}.json")
                    conf_cmd = [
                        sys.executable, os.path.join(SIM_DIR, "confirm.py"),
                        "--stage-file", stage_path, "--own-file", args.pool_file,
                        "--panel-file", args.panel_file, "--lineup", lineup_to_spec(raw_lineup),
                        "--slots", str(slots),
                        "--battle-seeds", args.confirm_seeds, "--jobs", str(args.confirm_jobs),
                        "--policy", "column", "--threshold", "0",
                        "--max-rounds", str(args.max_rounds), "--out", confirm_out, "--quiet",
                    ] + sync_profile_args(args)
                    if resolved_pair:
                        conf_cmd += ["--summon-pair", f"{resolved_pair[0]}:{resolved_pair[1]}"]
                    cres = run_cmd(conf_cmd, timeout=args.confirm_timeout, cwd=SIM_DIR)
                    cdoc = read_json(confirm_out) if os.path.exists(confirm_out) else {}
                    last_confirm_doc = cdoc
                    step("confirm", f"候选 {idx + 1} 多 seed 确认 rc={cres['returncode']}（{cres['elapsedSec']}s），"
                                    f"verdict={cdoc.get('verdict')}")
                    if cres["returncode"] == 0 and cdoc.get("verdict") == "confirmed":
                        chosen = {
                            "rawLineup": [[c, s] for c, s in raw_lineup],
                            "petLineup": [[c, p] for c, p in pet_lineup],
                            "ps": ps_from_pet_lineup(pet_lineup),
                            "mapAudit": map_audit,
                            "confirmPath": confirm_out,
                        }
                        break
                if not chosen:
                    plan_sids = extract_lineup_sids_from_file(lineup_path) or choose_solve_candidate(solve_doc)
                    plan_path, plan = write_cultivation_plan(
                        out_dir, args, reason="confirm-failed", stage_path=stage_path,
                        solve_doc=solve_doc, confirm_doc=last_confirm_doc,
                        lineup_sids=plan_sids, battle_report=last_battle_report,
                        resolved_pair=resolved_pair)
                    step("cultivation-plan", f"已生成只读培养计划：{plan_path}"
                         f"（confirmStatus={plan.get('confirmStatus') if plan.get('ok') else 'error'}，"
                         f"actions={plan.get('recommendedActionCount', 0) if plan.get('ok') else 0}）")
                    return finish(2, "confirm-failed", "所有候选阵容均未通过多 seed 确认",
                                  cultivationPlanPath=plan_path,
                                  cultivationPlanStatus=plan.get("confirmStatus") if plan.get("ok") else "error")

                lineup_path = os.path.join(work_dir, "chosen-lineup.json")
                write_json(lineup_path, {str(ctx.get("stageId")): chosen["rawLineup"]})
                args._pending_ps = chosen["ps"]
                current_confirm_file = str(chosen.get("confirmPath") or "")
                current_confirm_stage = ""
                need_write_formation = True
                step("next", f"新阵已确认，写阵后直接继续挑战（ps={chosen['ps']}）",
                     ps=chosen["ps"])
    except KeyboardInterrupt:
        return finish(130, "user-interrupt", "用户中断，已停止闭环")
    except Exception as exc:
        return finish(2, "exception", f"{type(exc).__name__}: {exc}")
    return finish(2, "loop-ended", "循环结束")
