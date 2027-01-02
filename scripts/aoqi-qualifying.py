"""排位赛（QualifyingCompetitionService，协议 16_6_*）只读预览与单局出战包装。

协议来源：H5 客户端 `js/activities/20261203/qualifyingcompetitionservice.js`
中的 `QCClient` / `QCController` / `QCFightPanel`：

- 只读状态 `16_6_0`：返回赛季信息（`wp/lt/lmt/tc/st/ws/wc/sc/ur/isk/ebs/lst/islsk/ifo`）
  与当前守阵 `dinfo`（`p.cf.ps`、`p.cf.zdl`、`p.sp`、`bi`）。客户端把它包装为
  `AQLib.Dictionary` 的 `info` 与 `defend`，其中 `info` 是整包，`defend` 是 `dinfo`。
- 匹配 `16_6_5`：无 payload；服务端成功推送 `16_6_11`（对手信息，含 `rn/rs/score/isk/p/lmt`）；
  匹配超时推送 `16_6_13`；取消匹配 `16_6_6`（无 payload）。
- 准备出战 `16_6_7`：payload `{ci, to}`；客户端 `QCFightPanel.sendReadyMsg` 传 `to=null`，
  `ci` 来自 `InteractHelper.getNewChangeSetId()`（`ActUtil.getNewChangeSetId()`）；
  服务端战斗结束推送 `16_6_12`（`rec/as/ds/nr/newStar/newScore/isk/gc/br` 等；
  `r=-104` 表示对方离开，不计胜负）；准备超时/取消推送 `16_6_13`。
- 认输/退出 `16_6_14`：匹配成功但未完成时清理对局。

安全约束：
1. 默认只读预览，不发送任何写命令；
2. `--apply` 才执行一局（匹配→准备→等待结果→回读 `16_6_0`），且必须提供 `--user-said`；
3. 写前校验守阵已设置、排位开放时间与匹配冷却，脚本不会自动改守阵或改阵；
4. 匹配超时按官方 120 秒逻辑自动发送 `16_6_6` 取消，准备/结果超时发送 `16_6_14`；
5. 结果只写仓库外 JSON，不提交账号数据。
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sys
import time
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))


_repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)

from aoqi import api_client  # noqa: E402
from aoqi import write_utils as WRITE_UTILS  # noqa: E402
from aoqi.qualifying import (  # noqa: E402,F401
    CMD_CANCEL_MATCH,
    CMD_GET_INFO,
    CMD_GIVE_UP,
    CMD_MAP,
    CMD_MATCH,
    CMD_READY,
    DEFAULT_OUT,
    ERR_MESSAGES,
    EVENT_FINISH,
    EVENT_MATCHED,
    EVENT_TIMEOUT,
    EXT_NAME,
    JS_RUNTIME,
    MATCH_CD_MS,
    MATCH_TIMEOUT_SEC,
    RANK_RANGES,
    READY_TIMEOUT_SEC,
    REPO,
    _as_bool,
    _as_int,
    ack_error_text,
    attempt_cancel_match,
    attempt_give_up,
    build_actual_battle_comparison,
    build_battle_summary,
    build_cancel_match_js,
    build_cleanup_js,
    build_finish_poll_js,
    build_give_up_js,
    build_match_poll_js,
    build_match_start_js,
    build_parser,
    build_plan,
    build_read_js,
    build_readback,
    build_ready_start_js,
    build_strength_comparison,
    classify_ack,
    cleanup_status,
    confirm_ambiguous,
    error_text_from_r,
    format_actual_battle_comparison,
    format_battle_summary,
    js_config,
    load_challenge_module,
    normalize_finish_event,
    normalize_match_event,
    normalize_read_envelope,
    rank_info,
    read_state,
    record_ack,
    run_flow,
    summarize_state,
    wait_finish_result,
    wait_match_result,
)


def load_api_module():
    return api_client


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.apply and not str(args.user_said or "").strip():
        print("错误：--apply 必须提供用户明确指令原话 --user-said", file=sys.stderr)
        return 2
    if args.match_timeout < 1 or args.ready_timeout < 1:
        print("错误：--match-timeout 与 --ready-timeout 必须为正整数秒", file=sys.stderr)
        return 2
    try:
        out_path = WRITE_UTILS.assert_outside_repo(args.out, label="结果 JSON", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    battle_log_out = None
    if args.battle_log_out:
        try:
            battle_log_out = WRITE_UTILS.assert_outside_repo(
                args.battle_log_out, label="战斗日志 JSON", repo_root=REPO
            )
        except ValueError as exc:
            print(f"错误：{exc}", file=sys.stderr)
            return 2
        if battle_log_out == out_path:
            print("错误：--battle-log-out 不能与 --out 指向同一文件", file=sys.stderr)
            return 2
        if os.path.exists(battle_log_out):
            print(f"错误：战斗日志文件已存在，拒绝覆盖：{args.battle_log_out}", file=sys.stderr)
            return 2

    started = dt.datetime.now(dt.timezone.utc)
    timings: dict[str, float] = {}
    result: dict[str, Any] = {
        "schema": "aoqi-qualifying/1",
        "generatedAt": started.isoformat(),
        "readOnly": not args.apply,
        "applied": False,
        "blocked": False,
        "blockedReasons": [],
        "commands": CMD_MAP,
        "stateBefore": None,
        "stateAfter": None,
        "plan": None,
        "matchAck": None,
        "match": None,
        "matched": False,
        "strengthComparison": None,
        "actualBattleComparison": None,
        "ready": None,
        "finish": None,
        "finishWait": None,
        "battleSummary": None,
        "battleLogPath": None,
        "outcome": None,
        "matchCompleted": False,
        "verified": None,
        "readback": None,
        "canceled": False,
        "cancelMatch": None,
        "giveUpSent": False,
        "giveUp": None,
        "cleanupStatus": "not_needed",
        "writeAttempted": 0,
        "writeOk": 0,
        "ambiguousWrite": 0,
        "ambiguousConfirmedWrite": 0,
        "errors": [],
        "warnings": [],
    }
    client = None
    try:
        api = load_api_module()
        client = api.AQLibClient(
            cdp=args.cdp,
            headless=bool(args.headless),
            chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"),
            startup_timeout=60,
            settle_sec=0,
        )
        t0 = time.time()
        client.connect()
        timings["connectSec"] = round(time.time() - t0, 2)
        client.__enter__()
        run_flow(client, args, result, timings)
    except Exception as exc:
        result["errors"].append(f"{type(exc).__name__}: {exc}")
        result["ok"] = False
    finally:
        if client is not None:
            try:
                client.eval(build_cleanup_js())
            except Exception:
                pass
            try:
                client.close()
            except Exception:
                pass

    raw_battle = result.pop("_rawBattleLog", None)
    if battle_log_out:
        if isinstance(raw_battle, dict):
            battle_payload = {
                "schema": "aoqi-qualifying-battle-log/1",
                "generatedAt": started.isoformat(),
                "battleId": (result.get("finish") or {}).get("battleId")
                or raw_battle.get("bi"),
                "br": raw_battle,
            }
            try:
                os.makedirs(os.path.dirname(battle_log_out), exist_ok=True)
                WRITE_UTILS.atomic_write_json(battle_log_out, battle_payload, indent=2)
            except Exception as exc:
                result["warnings"].append(
                    f"写入 --battle-log-out 失败：{type(exc).__name__}: {exc}"
                )
            else:
                result["battleLogPath"] = battle_log_out
        elif args.apply and result.get("applied") and (result.get("finishWait") or {}).get("state") == "finished":
            result["warnings"].append("未收到可保存的完整战斗日志 br，未写入 --battle-log-out")
    result["cleanupStatus"] = cleanup_status(result)

    ended = dt.datetime.now(dt.timezone.utc)
    result["timings"] = dict(timings, totalSec=round((ended - started).total_seconds(), 2))
    if not result.get("blockedReasons"):
        result["blockedReasons"] = (result.get("plan") or {}).get("blockedReasons") or []
    WRITE_UTILS.finalize_write_result(result, action="请只读复核排位赛状态")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    WRITE_UTILS.atomic_write_json(out_path, result, indent=2)

    if not args.apply:
        st = result.get("stateBefore")
        if result.get("ok") and isinstance(st, dict):
            rank = (st.get("rank") or {})
            formation = st.get("defendFormation") or {}
            if formation.get("hasFormation"):
                empty_indexes = formation.get("emptySlotIndexes") or []
                empty_text = f"，空位 {','.join(str(i) for i in empty_indexes)}" if empty_indexes else ""
                formation_text = (
                    f"已设置（{formation.get('filledSlots', 0)}/{formation.get('slotCount', 0)} 格，"
                    f"战力 {formation.get('power', 0)}，速度 {formation.get('speed', 0)}{empty_text}）"
                )
            else:
                formation_text = "未设置"
            print(
                f"排位状态：{rank.get('name')} 星数={st.get('stars')} 战绩={st.get('wins')}/{st.get('totalFights')} "
                f"周进度={st.get('weekProgress')} 守阵={formation_text}"
            )
            if result.get("blockedReasons"):
                print("当前暂不可开赛：")
                for reason in result["blockedReasons"]:
                    print(f"  - {reason}")
            else:
                print("当前可开赛；执行一局请使用 --apply --user-said \"用户原话\"")
    elif result.get("blocked"):
        print("已阻断，未发送任何写请求：")
        for reason in result.get("blockedReasons") or []:
            print(f"  - {reason}")
    else:
        print(f"排位单局：ok={result.get('ok')} outcome={result.get('outcome')} verified={result.get('verified')}")
        if result.get("cleanupStatus") not in (None, "not_needed"):
            print(f"清理状态：{result['cleanupStatus']}")
        rb = result.get("readback") or {}
        if rb.get("deltas"):
            print(f"回读变化：{json.dumps(rb['deltas'], ensure_ascii=False)}")
    for warn in result.get("warnings") or []:
        print(f"警告：{warn}", file=sys.stderr)
    for err in result.get("errors") or []:
        print(f"错误：{err}", file=sys.stderr)
    print(f"结果：{out_path}")
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
