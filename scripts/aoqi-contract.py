"""精灵契约兽（召唤师/契约兽）绑定与解绑接口包装（PJXExtension）。

协议来源：
- `PJXExtension` `2_1_19` makeContract：`{serid: 召唤师实例id, sedid: 契约兽实例id, ud: false, p: "-1#-1"}`
- `PJXExtension` `2_1_28` 金币放入契约材料：`{si: 召唤师实例id, ti: 契约兽实例id, mi: 1|2}`（仅 `ud=false` 金币路线；绝不调用钻石放入材料 `2_1_22`）
- `PJXExtension` `2_1_20` cancelContract：`{serid: 召唤师实例id, sedid: 契约兽实例id, ud: false}`
- `PJXExtension` `2_1_24` cancelUnavailableContract：`{serid: 召唤师实例id, sedid: 契约兽实例id}`（契约效果失效或等级不足时客户端走此命令）
- `PJXExtension` `2_1_23` getSummonInfo：读取历史上是否契约过（hasMakeOnce）及已放入材料标志；
  客户端错误码 33/51..60 覆盖助阵不可修改、不能订立、材料/等级不足、解除失败等。
- 绑定只走金币路线：按 `BattleConfig.getSummonDefine.price` 扣除已放入材料的金币价后校验金币余额；
  金币不足直接阻断，不自动用钻石补齐（`ud` 恒为 false）。

功能：
- `--op info`：读取背包+仓库精灵的契约关系（summonerId/summonedId），输出当前配对清单；
- `--op bind`：只读预览绑定计划；显式 `--apply --user-said <用户原话>` 才按客户端顺序先发送缺失材料的
  `2_1_28` 金币材料命令，再发送 `2_1_19`；任一请求失败立即停，不重试；
- `--op unbind`：只读预览解绑计划；显式 `--apply --user-said <用户原话>` 才发送 `2_1_20` 或失效契约专用 `2_1_24`；
- 只读预检官方 `BattleConfig.getSummonDefine(召唤师raceId, 契约兽raceId)` 组合与方向、
  等级 >= 50、双方未被其他精灵占用、已绑定/未绑定状态；
- 写前重读状态，写后重读背包/仓库核对双方 `summonedId/summonerId` 是否互相指向，失败立即停不重试；
- 结果只写仓库外 JSON，不写入仓库。`--offline` 可只用拥有缓存做本地预检（不验证官方组合）。

用法：
  python3 scripts/aoqi-contract.py --op info --cdp http://127.0.0.1:9333
  python3 scripts/aoqi-contract.py --op bind --summoner-id 1001 --summoned-id 1002 --cdp http://127.0.0.1:9333
  python3 scripts/aoqi-contract.py --op bind --summoner-id 1001 --summoned-id 1002 --apply --user-said "绑定契约"
"""

from __future__ import annotations

import datetime as dt
import os
import sys
import time
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)


_repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)

from aoqi import api_client  # noqa: E402
from aoqi import write_utils as WRITE_UTILS  # noqa: E402
from aoqi.contract import (  # noqa: E402,F401
    CMD_BIND,
    CMD_GET_INFO,
    CMD_PUT_MATERIAL_GOLD,
    CMD_UNBIND,
    CMD_UNBIND_UNAVAILABLE,
    COMMANDS,
    DEFAULT_OUT,
    DEFAULT_OWNED,
    EXT_NAME,
    MIN_CONTRACT_LEVEL,
    SUMMON_ERRORS,
    _as_int_or_none,
    build_pair_js,
    build_parser,
    build_state_js,
    build_write_js,
    classify_write_response,
    contract_terms,
    extract_contracts,
    load_owned_state,
    make_plan,
    normalize_state,
    pair_status,
    pet_by_id,
    summarize_state,
    validate_pets,
    write_response_ok,
)


def load_api_module():
    return api_client


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.wait_ms < 1:
        print("错误：--wait-ms 必须为正整数", file=sys.stderr)
        return 2
    if args.apply and args.op == "info":
        print("提示：--op info 是只读查询，不需要 --apply。", file=sys.stderr)
        args.apply = False
    if args.apply and not str(args.user_said or "").strip():
        print("错误：--apply 必须提供用户明确指令原话 --user-said", file=sys.stderr)
        return 2
    if args.apply and args.offline:
        print("错误：--apply 不能与 --offline 同用（写操作必须连接游戏实时确认）", file=sys.stderr)
        return 2
    if args.op in ("bind", "unbind") and (args.summoner_id is None or args.summoned_id is None):
        print(f"错误：--op {args.op} 必须提供 --summoner-id 与 --summoned-id", file=sys.stderr)
        return 2

    try:
        out_path = WRITE_UTILS.assert_outside_repo(args.out, label="结果 JSON", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    started = dt.datetime.now(dt.timezone.utc)
    timings: dict[str, float] = {}
    result: dict[str, Any] = {
        "schema": "aoqi-contract/1",
        "generatedAt": started.isoformat(),
        "op": args.op,
        "command": COMMANDS[args.op],
        "readOnly": not args.apply,
        "mode": "offline" if args.offline else "live",
        "applied": False,
        "payload": None,
        "plan": None,
        "stateBefore": None,
        "preWriteResponses": [],
        "writeResponse": None,
        "stateAfter": None,
        "verified": None,
        "writeAttempted": 0,
        "writeOk": 0,
        "ambiguousWrite": 0,
        "ambiguousConfirmedWrite": 0,
        "verifiedByReadback": False,
        "errors": [],
    }

    client = None
    try:
        if args.offline:
            state = load_owned_state(args.owned)
            raw_state = None
        else:
            api = load_api_module()
            client = api.AQLibClient(
                cdp=args.cdp, headless=bool(args.headless),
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
            state = normalize_state(raw_state)

        before_summary = summarize_state(state)
        result["stateBefore"] = before_summary

        pair = None
        if args.op in ("bind", "unbind") and not args.offline:
            s = pet_by_id(state, int(args.summoner_id or 0))
            t = pet_by_id(state, int(args.summoned_id or 0))
            if s and t:
                t0 = time.time()
                pair = client.eval(build_pair_js(int(s["raceId"]), int(t["raceId"])))
                timings["pairSec"] = round(time.time() - t0, 2)
            else:
                pair = {"ok": False, "error": "实例不在当前背包/仓库，无法读取 raceId"}
        plan = make_plan(args.op, state, args.summoner_id, args.summoned_id, pair)
        result["plan"] = plan
        result["command"] = plan.get("command") or COMMANDS[args.op]

        if args.op == "info":
            result["ok"] = True
            result["summary"] = before_summary
        elif not plan["allowed"]:
            result["ok"] = True
            result["blocked"] = True
            result["summary"] = {"blockedReasons": plan["blockedReasons"]}
        elif not args.apply:
            result["ok"] = True
            result["summary"] = {"wouldWrite": True, "request": plan["request"]}
        else:
            pre_failed = False
            for pre in plan.get("preRequests") or []:
                t0 = time.time()
                pre_resp = client.eval(build_write_js(pre["cmd"], pre["payload"], args.wait_ms))
                timings.setdefault("preWriteSec", 0.0)
                timings["preWriteSec"] = round(timings["preWriteSec"] + time.time() - t0, 2)
                result["preWriteResponses"].append(pre_resp)
                result["writeAttempted"] += 1
                pre_status = classify_write_response(pre_resp)
                if pre_status["ok"]:
                    result["writeOk"] += 1
                elif pre_status["ambiguous"]:
                    result["ambiguousWrite"] += 1
                ok_pre, err_pre = write_response_ok(pre_resp)
                if not ok_pre:
                    result["errors"].append(f"材料准备命令 {pre['cmd']} 失败：{err_pre or '未知错误'}")
                    pre_failed = True
                    break
            if pre_failed:
                result["ok"] = False
            else:
                t0 = time.time()
                resp = client.eval(build_write_js(plan["request"]["cmd"], plan["request"]["payload"], args.wait_ms))
                timings["writeSec"] = round(time.time() - t0, 2)
                result["writeResponse"] = resp
                result["writeAttempted"] += 1
                write_status = classify_write_response(resp)
                if write_status["ok"]:
                    result["writeOk"] += 1
                elif write_status["ambiguous"]:
                    result["ambiguousWrite"] += 1
                ok_write, err = write_response_ok(resp)
                if not ok_write and not write_status["ambiguous"]:
                    result["errors"].append(err or "写请求失败")
                    result["ok"] = False
                else:
                    result["applied"] = True
                    result["payload"] = plan["request"]["payload"]
                    t0 = time.time()
                    state_after_raw = client.eval(build_state_js(args.wait_ms))
                    timings["stateAfterSec"] = round(time.time() - t0, 2)
                    state_after = normalize_state(state_after_raw)
                    result["stateAfter"] = summarize_state(state_after)
                    rel = pair_status(state_after, int(args.summoner_id), int(args.summoned_id))
                    want_bound = args.op == "bind"
                    result["verified"] = bool(rel.get("bound") == want_bound)
                    if not result["verified"]:
                        prefix = "写响应不确定且写后回读未确认" if write_status["ambiguous"] else "写后回读未确认"
                        result["errors"].append(
                            f"{prefix}：期望 bound={want_bound}，实际 {rel}"
                        )
                        result["ok"] = False
                    else:
                        result["ok"] = True
                        if write_status["ambiguous"]:
                            result["verifiedByReadback"] = True
                            result["ambiguousConfirmedWrite"] += 1
                        elif not write_status["ok"]:
                            result["verifiedByReadback"] = True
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
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    WRITE_UTILS.finalize_write_result(result, action="请先只读复核单写结果")
    WRITE_UTILS.atomic_write_json(out_path, result, indent=2)

    if args.op == "info":
        summary = result.get("summary") or {}
        print(f"契约信息：精灵 {summary.get('petCount', 0)} 只，当前契约 {summary.get('contractCount', 0)} 对")
        for c in summary.get("contracts") or []:
            print(f"  - 召唤师 {c.get('summonerName')}({c.get('summonerId')}) -> "
                  f"契约兽 {c.get('summonedName')}({c.get('summonedId')}) mutual={c.get('mutual')}")
    elif result.get("blocked"):
        print(f"契约{args.op}预览：阻断")
        for reason in result["plan"].get("blockedReasons") or []:
            print(f"  - {reason}")
    elif args.apply:
        print(f"契约{args.op}：{'成功' if result.get('ok') else '失败'} verified={result.get('verified')}")
        for err in result.get("errors") or []:
            print(f"  - {err}")
    else:
        print(f"契约{args.op}预览：允许写入（需 --apply --user-said）")
        terms = result["plan"].get("contractTerms")
        if isinstance(terms, dict):
            print(f"  金币：当前 {result['plan'].get('gold')}，本次契约金币 {terms.get('goldPrice')}，"
                  f"已契约过={terms.get('hasMakeOnce')}，缺失材料={terms.get('missingMaterials')}")
        for pre in result["plan"].get("preRequests") or []:
            print(f"  前置请求：{pre}")
        print(f"  请求：{result['plan']['request']}")
    if result.get("errors"):
        for err in result["errors"]:
            print(f"错误：{err}", file=sys.stderr)
    print(f"结果：{out_path}")
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
