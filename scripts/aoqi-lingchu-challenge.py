"""aoqi-lingchu-challenge.py 灵初黑金但丁 / SSS星绛 免费挑战闭环。

覆盖两个 ClientSA 挑战活动（`1019_0` 只读、`1019_1_0` 挑战、`1019_1_2` 重置）：
- `lingchublackdante`（ai=5963，永夜帝狱·但丁）：3 个节点顺序解锁，每节点需 2 个
  阵型（每阵 6 只灵初精灵），挑战 payload 必须携带 `fms` 两个阵型的 `toServerObj`；
- `sssxingjiangchallenge`（ai=5945，SSS级星绛挑战）：6 阵（星轨凝冠 1-3、星海引航 4-6），
  使用当前全局阵型（`FormationService`），要求阵型精灵全部为灵初时代；挑战 payload
  仅需 `role`（一层/两层 MAP 角色序列如 `0-0`、`1-2`）。

硬约束：
- 默认只读：`status` / `plan` 不发送写请求；`fight` / `restart` 必须显式 `--apply`
  并同时提供 `--user-said "<用户确认原话>"`；
- 写前读取 `1019_0`，写后再次读取校验（`p1..p3` 或 `p1..p6` 是否由 0 变 ≥1）；
  写回包不确定时只用回读确认，不自动重试；
- 黑金但丁需要 `--formation-file` 提供每节点 2 个 9 槽阵型串，所有精灵实例必须来自
  `--owned-file` 且名称带 `[灵初]`；星绛需要当前阵型全部为灵初时代；
- 结果只写仓库外 JSON。
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sys
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)


_repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)

from aoqi import write_utils as WRITE_UTILS  # noqa: E402
from aoqi.lingchu_challenge import (  # noqa: E402,F401
    ACTIVITIES,
    CMD_FIGHT,
    CMD_INFO,
    CMD_RESTART,
    COMMANDS,
    DEFAULT_OUT,
    RESET_COST,
    SCHEMA,
    ChallengeError,
    _formation_server_obj,
    _repo_root,
    build_action_js,
    build_next_steps,
    build_parser,
    build_state_js,
    ensure_outside_repo,
    eval_js,
    evaluate_outcome,
    format_role,
    load_json,
    load_owned_pets,
    parse_formation,
    parse_ps_slots,
    parse_state,
    plan_action,
    validate_black_dante_formations,
    validate_xingjiang_formation,
)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        out_path = ensure_outside_repo(args.out)
        if args.raw_state_file:
            raw_state = load_json(args.raw_state_file, "离线活动状态")
        else:
            res = eval_js(build_state_js(args.activity), cdp=args.cdp, headless=args.headless,
                          chromium=args.chromium)
            if not isinstance(res, dict) or (res.get("__error") and not res.get("response")):
                raise ChallengeError(f"读取活动状态失败：{(res or {}).get('__error') if isinstance(res, dict) else res}")
            raw_state = res
        before = parse_state(args.activity, raw_state)
        owned = load_owned_pets(args.owned_file) if args.owned_file else {}
        plan = plan_action(args.activity, before, op=args.op, stage=args.stage,
                           formation_file=args.formation_file, owned=owned)
        plan["nextSteps"] = build_next_steps(args.activity, before)
        result: dict[str, Any] = {
            "schema": SCHEMA,
            "generatedAt": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
            "activity": args.activity,
            "op": args.op,
            "applied": False,
            "stateBefore": before,
            "plan": plan,
            "errors": [],
        }
        if args.op in ("fight", "restart") and not args.apply:
            result["previewOnly"] = True
            result["hint"] = "加上 --apply 且提供 --user-said 才会发送写请求"
        if args.op in ("fight", "restart") and args.apply:
            if args.raw_state_file:
                raise ChallengeError("--apply 需要实时活动状态，不能与 --raw-state-file 同用")
            said = str(args.user_said or "").strip()
            if not said:
                raise ChallengeError("--apply 必须同时提供 --user-said \"<用户确认原话>\"")
            if not plan.get("allowed"):
                result["errors"].append("计划被阻断，未发送写请求")
                result["blockedReasons"] = plan.get("blockedReasons") or []
            else:
                payload = plan["request"]["payload"]
                resp = eval_js(build_action_js(plan["request"]["cmd"], payload, wait_ms=args.wait_ms),
                               cdp=args.cdp, headless=args.headless, chromium=args.chromium,
                               timeout=max(10, int(args.wait_ms / 1000) + 25))
                result["writeResponse"] = resp
                result["applied"] = True
                if isinstance(resp, dict) and (resp.get("__error") or resp.get("__timeout")):
                    # 回包异常/超时：只回读确认，绝不自动重试写请求
                    status = WRITE_UTILS.classify_write_resp(resp, require_r=False, allow_r_zero=False)
                    result["writeStatus"] = status
                after_raw = eval_js(build_state_js(args.activity), cdp=args.cdp, headless=args.headless,
                                    chromium=args.chromium)
                try:
                    after = parse_state(args.activity, after_raw)
                    result["stateAfter"] = after
                except ChallengeError as exc:
                    after = None
                    result["afterReadError"] = str(exc)
                outcome = evaluate_outcome(args.activity, args.op, int(plan.get("stage") or args.stage or 1),
                                           before, after, resp)
                result["outcome"] = outcome
                if after:
                    result["nextSteps"] = build_next_steps(args.activity, after)
                if not outcome.get("verified"):
                    result["errors"].extend(outcome.get("errors") or ["写后校验未通过"])
        WRITE_UTILS.atomic_write_json(out_path, result, indent=2)
    except ChallengeError as exc:
        raise SystemExit(str(exc)) from exc
    summary = {
        "ok": not result["errors"],
        "out": out_path,
        "activity": result["activity"],
        "op": result["op"],
        "applied": result["applied"],
        "allowed": plan.get("allowed"),
        "blockedReasons": plan.get("blockedReasons") or [],
        "stateBefore": {k: result["stateBefore"].get(k) for k in
                        ("passedCount", "firstUnpassed", "allPassed", "petOpened", "petOwned")},
        "outcome": result.get("outcome"),
        "errors": result["errors"],
        "nextSteps": result.get("nextSteps") or [],
    }
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if not result["errors"] and plan.get("allowed", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
