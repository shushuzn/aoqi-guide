#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""全民挑战·温（lingchuwen，活动 5955）标准接口包装。

只读默认：`--op info` 查询活动状态；`--op fight/restart` 只生成预览计划，不发送写请求。
写操作必须显式 `--apply --user-said "<用户原话>"`，写后自动重新读取 `1019_0` 做回读校验。
结果 JSON 默认写到仓库外持久目录（`../aoqi-lingchuwen-artifacts/aoqi-lingchuwen.json`）。
"""
from __future__ import annotations

import datetime as dt
import json
import os
import shlex
import sys
import time
from typing import Any

_repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)

from aoqi import affix as AFFIX  # noqa: E402,F401
from aoqi import api_client  # noqa: E402
from aoqi import newbietraining_fallback as NEWBIE_FALLBACK  # noqa: E402
from aoqi import owned_contracts as OWNED_CONTRACTS  # noqa: E402,F401
from aoqi import write_utils as WRITE_UTILS  # noqa: E402
from aoqi.lingchuwen import (  # noqa: E402,F401
    _STREAM_STDERR_LOCK,
    ACTIVITY_ID,
    ACTIVITY_POLICY,
    CMD_FIGHT,
    CMD_INFO,
    CMD_RESTART,
    COMMANDS,
    DAILY_WINS,
    DATA_DIR,
    DEFAULT_ARTIFACT_DIR,
    DEFAULT_OUT,
    DEFAULT_OWN_FILE,
    DEFAULT_OWNED_FILE,
    DEFAULT_PANEL_FILE,
    HERE,
    NORMAL_RULE_SIDS,
    NORMAL_RULES,
    NORMAL_STAGE_TEAMS,
    NORMAL_TOTAL,
    PANEL_KEYS,
    PET_NAME,
    PET_RACE_ID,
    REPO,
    RESET_GOLD,
    _active_own_contracts_from_br,
    _kill_process_group,
    _model_playable,
    _read_command_payload,
    _read_json_strict,
    _run_json_command,
    _run_json_command_streaming,
    _sha256_file,
    _sim_profile_flags_cli,
    _sim_solver_digest,
    _stage_contract_pairs,
    affix_info,
    build_action_js,
    build_confirm_command,
    build_parser,
    build_plan,
    build_prepare_confirm_summary,
    build_prepare_guard,
    build_solve_command,
    build_state_js,
    choose_best_solve_candidate,
    classify_prepare_failure,
    describe_plan,
    enemy_slots_from_team_config,
    evaluate_outcome,
    grid_to_ps_index,
    lineup_to_ps,
    load_owned_contracts_module,
    load_pool_sids,
    load_prepare_state,
    missing_panel_sids,
    normalize_stage,
    panel_refresh_command,
    parse_info_response,
    parse_prepare_battle_seeds,
    prepare_solve_cache_key,
    prepare_solve_tasks,
    resolve_sim_profile,
    run_prepare,
    solve_command_timeout,
    solve_payload_cacheable,
    solve_rank_key,
    valid_summon_pairs,
)


def load_api_module():
    return api_client


def load_fallback_module():
    return NEWBIE_FALLBACK

def enemy_units_for_calibration(stage: dict[str, Any], log_obs: dict[str, Any], models_dir: str) -> tuple[list[dict[str, Any]], list[str]]:
    """把日志敌方观测映射到关卡已有条目（按 raceId/cell），避免同名模型产生重复格位。"""
    fb = load_fallback_module()
    try:
        resolved, _ = fb.enemy_units_from_log_observations(log_obs)
    except Exception as exc:
        raise RuntimeError(f"解析战报敌方观测失败：{type(exc).__name__}: {exc}") from exc
    resolved_by_obs: dict[tuple[Any, Any], dict[str, Any]] = {}
    for u in resolved or []:
        if not isinstance(u, dict):
            continue
        key = (u.get("cell"), str(u.get("raceId")) if u.get("raceId") is not None else None)
        resolved_by_obs.setdefault(key, u)
    entries = [e for e in (stage.get("enemy") or []) if isinstance(e, dict)]
    out: list[dict[str, Any]] = []
    missing: list[str] = []
    seen: set[tuple[int, str]] = set()
    for obs in log_obs.get("units") or []:
        if not isinstance(obs, dict) or obs.get("cell") is None:
            continue
        cell = int(obs["cell"])
        race = str(obs.get("raceId")) if obs.get("raceId") is not None else ""
        match = [e for e in entries if str(e.get("raceId") or "") == race and race]
        exact = [e for e in match if int(e.get("cell", -1)) == cell]
        entry = (exact or match or [e for e in entries if int(e.get("cell", -1)) == cell])[0] if entries else None
        sid = str(entry.get("sid")) if entry and entry.get("sid") else None
        if not sid or not os.path.isfile(os.path.join(models_dir, f"{sid}.json")):
            fallback = resolved_by_obs.get((cell, race)) or resolved_by_obs.get((cell, None))
            if fallback and fallback.get("sid") and os.path.isfile(os.path.join(models_dir, f"{fallback['sid']}.json")):
                sid = str(fallback["sid"])
        if not sid:
            missing.append(f"cell={cell} raceId={race} name={obs.get('name')!r}")
            continue
        key = (cell, sid)
        if key in seen:
            continue
        seen.add(key)
        out.append({
            "slot": cell + 1, "cell": cell,
            "raceId": obs.get("raceId") if obs.get("raceId") is not None else (entry or {}).get("raceId"),
            "sid": sid, "name": str(obs.get("name") or ""), "attr": "",
            "job": None, "pos": None, "modelExists": True, "source": "server_br+stage",
        })
    return out, missing

def run_calibrate(args, result: dict[str, Any], timings: dict[str, float]) -> None:
    """本地只读校准：从 fight 输出的 writeResponse.br 反推敌方面板/初始气势并生成本地关卡副本。"""
    t0 = time.time()
    stage = normalize_stage(args.stage)
    if stage is None:
        raise RuntimeError("--op calibrate 需要 --stage 1..15")
    if not args.fight_file:
        raise RuntimeError("--op calibrate 需要 --fight-file（--op fight 的输出 JSON）")
    if not os.path.isfile(args.fight_file):
        raise RuntimeError(f"找不到战斗输出：{args.fight_file}")
    stage_name = f"wen{stage}"
    stage_file = args.stage_file or os.path.join(REPO, "sim", "stages", f"{stage_name}.json")
    if not os.path.isfile(stage_file):
        raise RuntimeError(f"找不到关卡文件：{stage_file}")
    base = _read_json_strict(stage_file, "关卡文件")
    if not isinstance(base, dict):
        raise RuntimeError(f"关卡文件必须是 JSON 对象：{stage_file}")
    fight_doc = _read_json_strict(args.fight_file, "战斗输出文件")
    fb = load_fallback_module()
    br = fb.extract_raw_br(fight_doc)
    if not isinstance(br, dict):
        raise RuntimeError("战斗输出缺少 writeResponse.br，无法校准")
    enemy_obs = fb.extract_enemy_observations(br)
    own_obs = fb.extract_own_observations(br)
    if not enemy_obs.get("found"):
        raise RuntimeError("服务端战报中没有敌方观测数据")
    models_dir = os.path.join(REPO, "sim", "models")
    cal_contracts: list[dict[str, str]] = []
    cal_contract_issues: list[dict[str, Any]] = []
    owned_path = args.owned_file if args.owned_file and os.path.isfile(args.owned_file) else None
    if owned_path:
        oc = load_owned_contracts_module()
        try:
            owned_info = oc.load_owned_contracts(owned_path)
        except Exception as exc:
            raise RuntimeError(f"读取拥有清单契约失败：{owned_path}：{type(exc).__name__}: {exc}") from exc
        if not owned_info.get("available"):
            raise RuntimeError(f"无法解析拥有清单契约：{owned_path}")
        cal_contracts, cal_contract_issues = _active_own_contracts_from_br(br, own_obs, owned_info)
    units, missing = enemy_units_for_calibration(base, enemy_obs, models_dir)

    base_for_fallback = json.loads(json.dumps(base, ensure_ascii=False))
    fb_rule = base_for_fallback.setdefault("rule", {})
    fb_rule.pop("cycle_first_side", None)
    fb_rule["turn_mode"] = "all"
    calibrated, d1 = fb.calibrate_existing_stage(
        base_for_fallback, units, enemy_obs, own_obs=own_obs, log_br=br)
    rule = calibrated.setdefault("rule", {})
    rule.pop("cycle_first_side", None)
    rule["turn_mode"] = "all"
    rule["first_side"] = "B"
    d1 = list(d1 or []) + [
        {"sid": None, "field": "rule.turn_mode", "before": None, "after": "all",
         "source": "服务端 csn 为大回合号，每个大回合全部存活单位按站位各行动一次"},
        {"sid": None, "field": "rule.first_side", "before": None, "after": "B",
         "source": "服务端每个站位槽主行动由敌方 B 方先手"},
    ]
    calibrated, d2 = fb.align_enemy_panel_life_with_battle_start(
        calibrated, enemy_obs, units)
    panel_file = args.panel_file if args.panel_file and os.path.isfile(args.panel_file) else None
    if panel_file:
        profile_dir = args.sim_profile_dir or os.path.join(os.path.dirname(panel_file), "aoqi-sim-profile")
        profile_data: dict[str, Any] = {}
        for name, fname in (("effects", "effects.json"), ("stargods", "stargods.json")):
            path = os.path.join(profile_dir, fname)
            if os.path.isfile(path):
                profile_data[name] = _read_json_strict(path, f"养成档案 {fname}")
        own_chance = fb.build_own_chance_map(profile_data.get("effects"), profile_data.get("stargods"),
                                             affix_id=args.affix)
        if args.affix is not None:
            calibrated["own_affix"] = int(args.affix)
        calibrated, d3 = fb.infer_enemy_build_from_battle_log(
            calibrated, enemy_obs, own_obs, br, own_panel_file=panel_file,
            allow_single_sample=True, own_chance=own_chance)
    else:
        d3 = []
    if cal_contracts:
        calibrated["own_contracts"] = cal_contracts
        calibrated["ownContractsSource"] = "battleLog+owned"
    calibrated["calibratedFrom"] = {
        "fightFile": os.path.abspath(args.fight_file),
        "fightFileSha256": _sha256_file(args.fight_file),
        "stageFile": os.path.abspath(stage_file),
        "battleId": enemy_obs.get("battleId"),
        "serverWin": br.get("win"),
        "note": "账号私有校准副本，禁止提交到公开仓库",
    }
    calibrated_out = args.calibrated_out or os.path.join(
        DEFAULT_ARTIFACT_DIR, f"aoqi-lingchuwen-stage{stage}-calibrated.json")
    wu = WRITE_UTILS
    calibrated_out = wu.assert_outside_repo(calibrated_out, label="校准关卡", repo_root=REPO)
    wu.atomic_write_json(calibrated_out, calibrated, indent=2)

    state_file_out = ""
    raw_state = fight_doc.get("stateAfter") or fight_doc.get("stateBefore") if isinstance(fight_doc, dict) else None
    if isinstance(raw_state, dict) and "passed" in raw_state:
        state_file_out = wu.assert_outside_repo(
            os.path.splitext(calibrated_out)[0] + ".state.json", label="状态文件", repo_root=REPO)
        wu.atomic_write_json(state_file_out, raw_state, indent=2)

    inference = calibrated.get("enemy_inference") or {}
    inference_summary = {}
    for sid, info in (inference.get("units") or {}).items():
        fields = info.get("fields") or {}
        inference_summary[sid] = {
            "status": info.get("status"),
            "fields": {k: {"value": v.get("value"), "samples": v.get("samples"),
                           "method": v.get("method"), "adopted": v.get("adopted")}
                       for k, v in fields.items() if isinstance(v, dict)},
        }
    enemy_summary = [{"cell": int(e["cell"]), "sid": str(e["sid"]),
                      "raceId": e.get("raceId"), "panelLife": (calibrated.get("enemy_panel") or {}).get(str(e["sid"]), {}).get("life")}
                     for e in calibrated.get("enemy") or [] if isinstance(e, dict)]
    diffs = list(d1 or []) + list(d2 or []) + list(d3 or [])
    state_arg = f" --state-file {shlex.quote(state_file_out)}" if state_file_out else ""
    cal_q = shlex.quote(calibrated_out)
    result["stage"] = stage
    result["teamId"] = NORMAL_STAGE_TEAMS[stage - 1]
    result["calibrate"] = {
        "stageFile": os.path.abspath(stage_file),
        "fightFile": os.path.abspath(args.fight_file),
        "calibratedStageFile": calibrated_out,
        "stateFile": state_file_out or None,
        "battleId": enemy_obs.get("battleId"),
        "serverWin": br.get("win"),
        "enemyCount": len(enemy_summary),
        "enemy": enemy_summary,
        "missingEnemyUnits": missing,
        "enemyInference": inference_summary,
        "ownContracts": cal_contracts,
        "ownContractIssues": cal_contract_issues,
        "opening": calibrated.get("opening"),
        "modelGaps": calibrated.get("model_gaps"),
        "diffs": diffs,
    }
    result["ok"] = True
    result["summary"] = {
        "stage": stage,
        "battleId": enemy_obs.get("battleId"),
        "enemyCount": len(enemy_summary),
        "missingEnemyUnits": len(missing),
        "diffCount": len(diffs),
        "calibratedStageFile": calibrated_out,
        "stateFile": state_file_out or None,
    }
    cal_profile = resolve_sim_profile(args)
    cal_profile_flags = _sim_profile_flags_cli(cal_profile)
    cal_profile_suffix = f" {cal_profile_flags}" if cal_profile_flags else ""
    result["nextSteps"] = {
        "replayGate": (
            f"python3 sim/replay_gate.py --battle-log {shlex.quote(os.path.abspath(args.fight_file))}"
            f" --stage-file {cal_q} --panel-file {shlex.quote(args.panel_file)}"
            f" --owned-file {shlex.quote(args.owned_file)}{cal_profile_suffix}"
            f" --out {shlex.quote(os.path.join(DEFAULT_ARTIFACT_DIR, 'aoqi-replay-gate.json'))}"
        ),
        "preparePreview": (
            f"python3 scripts/aoqi-lingchuwen.py --op prepare --stage {stage}{state_arg}"
            f" --stage-file {cal_q} --replay-file {shlex.quote(os.path.join(DEFAULT_ARTIFACT_DIR, 'aoqi-replay-gate.json'))}"
            f" --own-file {shlex.quote(args.own_file)}"
            f" --panel-file {shlex.quote(args.panel_file)} --owned-file {shlex.quote(args.owned_file)}"
            f" --out {shlex.quote(os.path.join(DEFAULT_ARTIFACT_DIR, 'aoqi-lingchuwen-prepare.json'))}"
        ),
    }
    timings["calibrateSec"] = round(time.time() - t0, 2)

def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.wait_ms < 1:
        print("错误：--wait-ms 必须为正整数", file=sys.stderr)
        return 2
    for name in ("solve_max_evals", "solve_time_limit", "solve_progress_every", "solve_max_rounds",
                 "confirm_max_evals", "confirm_time_limit", "confirm_progress_every"):
        if int(getattr(args, name, 0) or 0) < 0:
            print(f"错误：--{name.replace('_', '-')} 不能为负数", file=sys.stderr)
            return 2
    wu = WRITE_UTILS
    if args.apply and args.op == "info":
        print("提示：--op info 是只读查询，不需要 --apply。", file=sys.stderr)
        args.apply = False
    if args.apply and args.op in ("prepare", "calibrate"):
        print(f"错误：--op {args.op} 是只读本地流程，不支持 --apply", file=sys.stderr)
        return 2
    if args.apply and not str(args.user_said or "").strip():
        print("错误：--apply 必须提供用户明确指令原话 --user-said", file=sys.stderr)
        return 2
    if args.apply and args.offline:
        print("错误：--apply 不能与 --offline 同用（写操作必须连接游戏实时确认）", file=sys.stderr)
        return 2
    if args.op in ("fight", "restart"):
        stage = normalize_stage(args.stage)
        if stage is None:
            print("错误：--op fight/restart 必须提供有效的 --stage 1..15", file=sys.stderr)
            return 2
    local_confirm_summary: dict[str, Any] = {}
    if args.op == "fight" and args.apply:
        want_stage = f"wen{normalize_stage(args.stage)}"
        ok_confirm, confirm_issues, local_confirm_summary = wu.validate_local_confirm_file(args.confirm_file, [want_stage])
        if not ok_confirm:
            print("错误：本地模拟确认门禁未通过，已阻断挑战且未发送任何写请求：", file=sys.stderr)
            for issue in confirm_issues:
                print(" - " + issue, file=sys.stderr)
            return 2
    try:
        out_path = wu.assert_outside_repo(args.out, label="结果 JSON", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    started = dt.datetime.now(dt.timezone.utc)
    timings: dict[str, float] = {}
    result: dict[str, Any] = {
        "schema": "aoqi-lingchuwen/1",
        "generatedAt": started.isoformat(),
        "activityId": ACTIVITY_ID,
        "petName": PET_NAME,
        "petRaceId": PET_RACE_ID,
        "op": args.op,
        "command": COMMANDS[args.op],
        "readOnly": not args.apply,
        "mode": "offline" if args.offline else "live",
        "applied": False,
        "payload": None,
        "plan": None,
        "localConfirm": local_confirm_summary,
        "stateBefore": None,
        "writeResponse": None,
        "stateAfter": None,
        "verified": None,
        "won": None,
        "writeAttempted": 0,
        "writeOk": 0,
        "ambiguousWrite": 0,
        "ambiguousConfirmedWrite": 0,
        "verifiedByReadback": False,
        "errors": [],
    }

    client = None
    try:
        if args.op == "prepare":
            run_prepare(args, result, timings)
            result["ok"] = bool(result.get("ok"))
        elif args.op == "calibrate":
            run_calibrate(args, result, timings)
            result["ok"] = bool(result.get("ok"))
        elif args.offline:
            if not args.state_file:
                result["errors"].append("--offline 需要 --state-file")
                result["ok"] = False
                raise RuntimeError("offline state file missing")
            raw_state = _read_json_strict(args.state_file, "离线状态文件")
            if isinstance(raw_state, dict) and isinstance(raw_state.get("response"), dict):
                info_resp = raw_state["response"]
                gold = raw_state.get("gold")
            else:
                info_resp = raw_state
                gold = raw_state.get("gold") if isinstance(raw_state, dict) else None
            state = parse_info_response(info_resp, gold)
        else:
            api = load_api_module()
            client = api.AQLibClient(
                cdp=args.cdp or None, headless=bool(args.headless),
                chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"),
                startup_timeout=60, settle_sec=0,
            )
            t0 = time.time()
            client.connect()
            timings["connectSec"] = round(time.time() - t0, 2)
            client.__enter__()
            t0 = time.time()
            raw_state = client.eval(build_state_js(args.wait_ms))
            timings["stateBeforeSec"] = round(time.time() - t0, 2)
            if not isinstance(raw_state, dict) or raw_state.get("__error") or raw_state.get("__timeout"):
                raise RuntimeError(f"读取活动状态失败：{raw_state!r}")
            state = parse_info_response(raw_state.get("response"), raw_state.get("gold"))

        if args.op not in ("prepare", "calibrate"):
            result["stateBefore"] = state
            stage = normalize_stage(args.stage)
            plan = build_plan(args.op, state, stage)
            result["plan"] = plan
            result["command"] = (plan.get("request") or {}).get("cmd") or COMMANDS[args.op]

            if args.op == "info":
                result["ok"] = True
                result["summary"] = state
            elif not plan["allowed"]:
                result["ok"] = True
                result["blocked"] = True
                result["summary"] = {"blockedReasons": plan["blockedReasons"]}
            elif not args.apply:
                result["ok"] = True
                result["summary"] = {"wouldWrite": True, "request": plan["request"]}
            else:
                req = plan["request"]
                result["payload"] = req["payload"]
                t0 = time.time()
                write_eval_error = None
                try:
                    resp = client.eval(build_action_js(req["cmd"], req["payload"], args.wait_ms))
                except Exception as exc:
                    write_eval_error = f"{type(exc).__name__}: {exc}"
                    resp = {"__error": write_eval_error}
                timings["writeSec"] = round(time.time() - t0, 2)
                result["writeResponse"] = resp
                result["writeAttempted"] = 1
                if write_eval_error:
                    result["writeEvalError"] = write_eval_error
                    result["errors"].append(
                        f"写请求执行异常：{write_eval_error}；结果不确定，已停止，禁止自动重试"
                    )
                wu_status = wu.classify_write_resp(resp, require_r=False, allow_r_zero=False)
                if wu_status["ok"]:
                    result["writeOk"] = 1
                elif wu_status["ambiguous"]:
                    result["ambiguousWrite"] = 1
                # 写请求已可能到达服务端即记为已发，避免回读异常时误判为未写。
                result["applied"] = bool(wu_status["ok"] or wu_status["ambiguous"])

                # 无论回包是否明确，只要发出过写请求就尝试回读一次（不重复发送写请求）。
                after_state = None
                if client is not None:
                    try:
                        t0 = time.time()
                        after_wrap = client.eval(build_state_js(args.wait_ms))
                        timings["stateAfterSec"] = round(time.time() - t0, 2)
                    except Exception as exc:
                        result["readbackError"] = f"{type(exc).__name__}: {exc}"
                        result["errors"].append(
                            f"写后回读异常：{result['readbackError']}；已停止，禁止自动重试"
                        )
                    else:
                        if isinstance(after_wrap, dict) and not after_wrap.get("__timeout"):
                            try:
                                after_state = parse_info_response(after_wrap.get("response"), after_wrap.get("gold"))
                            except Exception as exc:
                                after_state = None
                                result["errors"].append(f"写后回读解析失败：{exc}")
                        else:
                            after_state = None
                            result["errors"].append(f"写后回读失败：{after_wrap!r}")
                else:
                    result["errors"].append("写后回读失败：客户端不可用")
                result["stateAfter"] = after_state

                if isinstance(after_state, dict):
                    outcome = evaluate_outcome(args.op, int(plan["stage"]), state, after_state, resp)
                    result["won"] = outcome["won"]
                    result["verified"] = outcome["verified"]
                    result["verifiedByReadback"] = outcome["verifiedByReadback"]
                    for err in outcome["errors"]:
                        result["errors"].append(err)
                    result["applied"] = bool(
                        result.get("applied") or outcome["writeResponseOk"] or outcome["verifiedByReadback"]
                    )
                    if outcome["verifiedByReadback"]:
                        result["ambiguousConfirmedWrite"] = 1
                    result["ok"] = bool(outcome["verified"] and not outcome["errors"])
                else:
                    result["verified"] = False
                    result["ok"] = False
    except Exception as exc:
        result["errors"].append(f"{type(exc).__name__}: {exc}")
        result["ok"] = False
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass

    ended = dt.datetime.now(dt.timezone.utc)
    result["timings"] = dict(timings, totalSec=round((ended - started).total_seconds(), 2))
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    wu.finalize_write_result(result, action="请先只读复核单写结果")
    wu.atomic_write_json(out_path, result, indent=2)

    if args.op == "info":
        s = result.get("summary") or {}
        print(f"全民挑战·温：普通 {s.get('passed')}/{s.get('total')} 阵，今日已用胜场 "
              f"{s.get('usedWins')}/{DAILY_WINS}，剩余 {s.get('remainingWins')} 次"
              f"{'，下一阵 ' + str(s.get('nextStage')) if s.get('nextStage') else '，已全部通过'}")
        if s.get("gold") is not None:
            print(f"金币：{s.get('gold')}")
    elif args.op == "prepare":
        if result.get("blocked"):
            print("阻断：" + "；".join((result.get("summary") or {}).get("blockedReasons") or []))
        elif result.get("ok"):
            prep = result.get("prepare") or {}
            summary = result.get("summary") or {}
            affix = summary.get("ownAffix") or {}
            print(f"全民挑战·温 第 {summary.get('stage')} 阵本地预检：确认 confirmed，"
                  f"方案 {summary.get('mode')}，阵型串 {summary.get('ps')}，"
                  f"百变阵加成 {affix.get('id', 0)}({affix.get('desc', '')})")
            if prep.get("comparisonSummary"):
                cs = prep["comparisonSummary"]
                print(f"配对比较：普通阵 {'可行' if cs.get('baselineFound') else '未找到'}，"
                      f"契约配对 {cs.get('pairFound')}/{cs.get('pairCandidates')} 可行，"
                      f"选中 {cs.get('chosenMode')}")
        for err in result.get("errors") or []:
            print(f"错误：{err}", file=sys.stderr)
    elif args.op == "calibrate":
        if result.get("ok"):
            s = result.get("summary") or {}
            print(f"全民挑战·温 第 {s.get('stage')} 阵战报校准：敌方 {s.get('enemyCount')} 只，"
                  f"缺失 {s.get('missingEnemyUnits')} 只，差异 {s.get('diffCount')} 项")
            print(f"校准关卡：{s.get('calibratedStageFile')}")
        for err in result.get("errors") or []:
            print(f"错误：{err}", file=sys.stderr)
    elif result.get("blocked"):
        print(describe_plan(result["plan"], args.op))
    elif args.apply:
        print(f"全民挑战·温 {args.op}：{'成功' if result.get('ok') else '失败'} "
              f"verified={result.get('verified')} won={result.get('won')}")
        for err in result.get("errors") or []:
            print(f"  - {err}")
    else:
        print("预览：" + describe_plan(result["plan"], args.op))
        print("需 --apply --user-said 才会发送写请求")
    if args.op not in ("prepare", "calibrate") and result.get("errors") and not (args.apply and result.get("ok")):
        for err in result.get("errors") or []:
            print(f"错误：{err}", file=sys.stderr)
    print(f"结果：{out_path}")
    if result.get("ok") and not result.get("blocked"):
        return 0
    if args.op == "info":
        return 0 if result.get("ok") else 2
    if result.get("blocked") and not args.apply:
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
