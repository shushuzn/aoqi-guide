"""活跃福利（universalrewardscenter）TAB1 签到送福利标准接口包装。

协议：`1019_0 {ai:5606}` 读取签到状态、`1019_1 {ai:5606, bi, ch, ci}` 领取/自选；
自选 PetOpen/PetGain 时按官方 `pet-evo-config.json` 串接 `1022_1` 完成实际获得。
默认只读：`info` 查询状态，`select` 只生成预览计划；写操作必须显式
`--apply --user-said "<用户原话>"` 且提供 `kind:select` 任务契约 `--select-task`。
结果 JSON 只写仓库外。
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import time
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-urc.json")
DEFAULT_OWNED_PATH = os.path.join(os.path.dirname(REPO), "aoqi-owned.json")

_repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)

from aoqi import (  # noqa: E402
    api_client,
    preclaim,
)
from aoqi import write_utils as WRITE_UTILS  # noqa: E402
from aoqi.urc import (  # noqa: E402,F401
    CHOICE_PET_OPTIONS,
    CMD_GAIN_BONUS,
    CMD_INFO,
    TAB1_REWARDS,
    URC_ACT_ID,
    _as_int,
    build_info_js,
    build_xt_js,
    load_owned_cache,
    make_select_plan,
    normalize_state,
    option_aliases,
    select_options,
    split_owned,
    summarize_state,
    verify_claim_state,
)


def load_api_module():
    return api_client

def load_preclaim_module() -> Any:
    return preclaim

def load_pet_acquire_module() -> Any:
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if repo not in sys.path:
        sys.path.insert(0, repo)
    from aoqi import pet_acquire
    return pet_acquire

def guard_select_step(task_path: str, choice: str) -> str:
    if not os.path.isfile(task_path):
        raise RuntimeError(f"任务契约文件不存在：{task_path}")
    guard = os.path.join(HERE, "aoqi-op-guard.py")
    surface = str(choice).strip()
    if not surface.startswith("选TA："):
        surface = f"选TA：{surface}"
    proc = subprocess.run(
        [sys.executable, guard, "step", "--task", task_path, "--surface", surface],
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip() or f"rc={proc.returncode}"
        raise RuntimeError(f"任务契约 step 校验失败：{detail}")
    return (proc.stdout or "").strip()

def read_live_owned_snapshot(client: Any, preclaim: Any, wait_ms: int,
                              owned_cache: str, *, source: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    snapshot = client.eval(preclaim.build_owned_read_js(wait_ms))
    if not isinstance(snapshot, dict):
        raise RuntimeError("实时拥有精灵快照不是对象")
    errors = [str(x) for x in (snapshot.get("errors") or []) if str(x)]
    if not snapshot.get("ok") or errors:
        raise RuntimeError("；".join(errors) or "实时拥有精灵快照 ok=false")
    pets = preclaim.snapshot_pets(snapshot)
    if not pets:
        raise RuntimeError("实时背包+仓库快照为空")
    refresh = preclaim.refresh_owned_from_snapshot(snapshot, out_path=owned_cache, source=source)
    return pets, refresh

def _classify(resp: Any) -> dict[str, Any]:
    return WRITE_UTILS.classify_write_resp(resp, require_r=True)

def _response_error(resp: Any, status: dict[str, Any]) -> str:
    return WRITE_UTILS.write_resp_error_text(
        resp, status, empty_text="回包不是对象", timeout_text="等待服务器回包超时",
        dollar_prefix="服务端异常", missing_r_text="服务器返回失败 r=None",
        r_formatter=lambda r: f"服务器返回失败 r={r}",
    )

def apply_select(result: dict[str, Any], args: argparse.Namespace, client: Any,
                 read_state: Any) -> None:
    preclaim = load_preclaim_module()
    pet_acquire = load_pet_acquire_module()
    try:
        live_pets, refresh = read_live_owned_snapshot(
            client, preclaim, args.wait_ms, args.owned_cache, source="aoqi-urc select preclaim",
        )
        result["ownedRefresh"] = refresh
    except Exception as exc:
        result["errors"].append(f"写前拥有精灵实时刷新/校验失败，已中止写入：{exc}")
        result["ok"] = False
        return

    current = read_state()
    plan = make_select_plan(
        current, day=args.select_day, option=args.select_option, race=args.select_race,
        choice=args.select_choice, pets=live_pets, owned_available=True,
    )
    result["plan"] = plan
    if not plan.get("allowed"):
        result["blocked"] = True
        result["blockedReasons"] = plan.get("blockedReasons") or []
        result["ok"] = True
        return
    target = plan["target"]
    try:
        guard_select_step(args.select_task, target["guardChoice"])
    except Exception as exc:
        result["errors"].append(str(exc))
        result["ok"] = False
        return

    req = target["request"]
    resp = client.eval(build_xt_js(req["cmd"], req["payload"], args.wait_ms, bool(req.get("withCi"))))
    status = _classify(resp)
    result["writes"].append({
        "kind": "selectClaim", "day": target["day"], "option": target["option"],
        "choice": target["choice"], "request": req, "response": resp, "class": status,
    })
    result["writeAttempted"] += 1
    if status["ok"]:
        result["writeOk"] += 1
    elif status["ambiguous"]:
        result["ambiguousWrite"] += 1
    if status.get("definiteFail"):
        result["errors"].append(f"{target['label']} 写请求失败：{_response_error(resp, status)}")
        result["ok"] = False
        return

    time.sleep(max(0, args.throttle_ms) / 1000.0)
    state_after = read_state()
    result["stateAfter"] = summarize_state(state_after)
    claim_ok, claim_err = verify_claim_state(state_after, target)
    if not claim_ok:
        prefix = "写响应不确定且" if status["ambiguous"] else ""
        result["errors"].append(f"{target['label']} {prefix}回读校验失败：{claim_err}")
        result["ok"] = False
        return
    if status["ambiguous"]:
        result["ambiguousConfirmedWrite"] += 1

    kind = target["selectKind"]
    evo_ok = True
    if kind == "PetOpen":
        try:
            acc = pet_acquire.apply_pet_acquisition(
                {"petChoice": target.get("petChoice")}, client, args.wait_ms, args.throttle_ms,
            )
        except Exception as exc:
            acc = {"ok": False, "errors": [f"1022_1 调用异常：{exc}"], "writeAttempted": 0,
                   "writeOk": 0, "ambiguousWrite": 0, "ambiguousConfirmedWrite": 0, "evolution": None}
        evo = acc.get("evolution") if isinstance(acc, dict) else None
        result["writes"].append({
            "kind": "petOpen", "raceId": target["raceId"], "plan": target.get("petChoice"),
            "response": (evo or {}).get("resp") if isinstance(evo, dict) else None,
            "errors": list(acc.get("errors") or []),
            "writeAttempted": int(acc.get("writeAttempted") or 0),
            "writeOk": int(acc.get("writeOk") or 0),
            "ambiguousWrite": int(acc.get("ambiguousWrite") or 0),
            "ambiguousConfirmedWrite": int(acc.get("ambiguousConfirmedWrite") or 0),
            "verified": bool(acc.get("ok")),
        })
        result["writeAttempted"] += int(acc.get("writeAttempted") or 0)
        result["writeOk"] += int(acc.get("writeOk") or 0)
        result["ambiguousWrite"] += int(acc.get("ambiguousWrite") or 0)
        result["ambiguousConfirmedWrite"] += int(acc.get("ambiguousConfirmedWrite") or 0)
        if not acc.get("ok"):
            evo_ok = False
            result["errors"].append(
                "目标精灵 1022_1 后续校验失败：" + "；".join(acc.get("errors") or ["未知原因"])
            )
        else:
            after_pets = (evo or {}).get("afterPets") if isinstance(evo, dict) else None
            if not isinstance(after_pets, list) or not any(
                _as_int(p.get("raceId")) == int(target["raceId"]) for p in after_pets if isinstance(p, dict)
            ):
                evo_ok = False
                result["errors"].append(f"写后背包/仓库未找到目标精灵 raceId={target['raceId']}")
            else:
                try:
                    after_refresh = preclaim.refresh_owned_from_snapshot(
                        {"ok": True, "errors": [], "pets": after_pets},
                        out_path=args.owned_cache, source="aoqi-urc select after",
                    )
                    result["ownedRefreshAfter"] = after_refresh
                except Exception as exc:
                    result["warnings"].append(f"写后拥有缓存刷新失败：{exc}")
                    result["cacheStale"] = True
    elif kind == "PetGain":
        try:
            after_pets, after_refresh = read_live_owned_snapshot(
                client, preclaim, args.wait_ms, args.owned_cache, source="aoqi-urc select after",
            )
            result["ownedRefreshAfter"] = after_refresh
            if not any(_as_int(p.get("raceId")) == int(target["raceId"]) for p in after_pets):
                evo_ok = False
                result["errors"].append(f"写后实时背包/仓库未找到目标精灵 raceId={target['raceId']}")
        except Exception as exc:
            evo_ok = False
            result["errors"].append(f"写后拥有精灵实时快照失败：{exc}")
    elif kind == "Material":
        try:
            after_pets, after_refresh = read_live_owned_snapshot(
                client, preclaim, args.wait_ms, args.owned_cache, source="aoqi-urc select after",
            )
            result["ownedRefreshAfter"] = after_refresh
        except Exception as exc:
            result["warnings"].append(f"写后拥有缓存刷新失败：{exc}")
            result["cacheStale"] = True

    if evo_ok:
        result["verified"] = True
        result["applied"] = True
        result["ok"] = True
        result["summary"] = {
            "applied": {"day": target["day"], "label": target["label"],
                        "raceId": target["raceId"], "selectKind": kind,
                        "option": target["option"]},
            "choice": target["choice"],
        }

def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="活跃福利 TAB1 签到送福利接口包装（默认只读预览；写操作须 --apply --user-said）")
    ap.add_argument("--op", choices=["info", "select"], default="info", help="info / select")
    ap.add_argument("--apply", action="store_true", help="发送写命令（必须同时提供 --user-said）")
    ap.add_argument("--user-said", help="用户明确要求执行该写操作的原话")
    ap.add_argument("--select-day", type=int, help="签到自选奖励的天数（SSS 精灵任选为第 2/7 天）")
    ap.add_argument("--select-choice", help="界面选项名称（如「选TA：...」中的文字）")
    ap.add_argument("--select-race", type=int, help="目标精灵 raceId")
    ap.add_argument("--select-option", type=int, help="官方选项下标 ch（0..15，15 为材料补偿）")
    ap.add_argument("--select-task", help="自选任务契约 JSON（aoqi-op-guard.py 任务文件，放在仓库外）")
    ap.add_argument("--owned-cache", default=DEFAULT_OWNED_PATH,
                    help=f"拥有精灵缓存路径（默认 {DEFAULT_OWNED_PATH}）")
    ap.add_argument("--offline", action="store_true", help="离线读取 --state-file 仅做只读预览")
    ap.add_argument("--state-file", help="离线状态 JSON（1019_0 原始回包）")
    ap.add_argument("--cdp", help="已打开游戏的 Chrome CDP 地址，例如 http://127.0.0.1:9333")
    ap.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", help="Chromium 可执行文件路径")
    ap.add_argument("--wait-ms", type=int, default=8000, help="等待接口回包毫秒数（默认 8000）")
    ap.add_argument("--throttle-ms", type=int, default=1000, help="相邻写请求间隔毫秒数（默认 1000）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}，必须放仓库外）")
    return ap.parse_args(argv)

def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.apply and args.op == "info":
        print("提示：--op info 是只读查询，不需要 --apply。", file=sys.stderr)
        args.apply = False
    if args.apply and not str(args.user_said or "").strip():
        print("错误：--apply 必须提供用户明确指令原话 --user-said", file=sys.stderr)
        return 2
    if args.op == "select":
        if args.select_day is None:
            print("错误：--op select 必须提供 --select-day", file=sys.stderr)
            return 2
        if args.apply:
            if not str(args.select_choice or "").strip():
                print("错误：--op select --apply 必须提供 --select-choice（界面选项名）", file=sys.stderr)
                return 2
            if not str(args.select_task or "").strip() or not os.path.isfile(args.select_task):
                print("错误：--op select --apply 必须提供存在的 --select-task 任务契约文件", file=sys.stderr)
                return 2
    if args.offline and args.apply:
        print("错误：--offline 离线模式仅支持只读预览，不能 --apply", file=sys.stderr)
        return 2
    if args.offline and not args.state_file:
        print("错误：--offline 必须提供 --state-file", file=sys.stderr)
        return 2

    try:
        out_path = WRITE_UTILS.assert_outside_repo(args.out, label="结果 JSON", repo_root=REPO)
        owned_path = WRITE_UTILS.assert_outside_repo(args.owned_cache, label="拥有缓存路径", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    started = dt.datetime.now(dt.timezone.utc)
    timings: dict[str, float] = {}
    result: dict[str, Any] = {
        "schema": "aoqi-urc/1",
        "generatedAt": started.isoformat(),
        "op": args.op,
        "readOnly": not args.apply,
        "applied": False,
        "plan": None,
        "stateBefore": None,
        "writes": [],
        "stateAfter": None,
        "verified": None,
        "writeAttempted": 0,
        "writeOk": 0,
        "ambiguousWrite": 0,
        "ambiguousConfirmedWrite": 0,
        "verifiedByReadback": False,
        "warnings": [],
        "summary": {},
        "errors": [],
    }

    client = None
    try:
        if args.offline:
            with open(args.state_file, encoding="utf-8") as f:
                raw = json.load(f)
            state = normalize_state(raw)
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

            def read_state() -> dict[str, Any]:
                t1 = time.time()
                raw = client.eval(build_info_js(args.wait_ms))
                timings["readSec"] = round(timings.get("readSec", 0.0) + time.time() - t1, 2)
                return normalize_state(raw)

            state = read_state()

        result["stateBefore"] = summarize_state(state)
        if args.op == "info":
            result["ok"] = True
            result["summary"] = result["stateBefore"]
            result["plan"] = {"op": "info", "allowed": True, "blockedReasons": [], "needsWrite": False}
        else:
            owned = load_owned_cache(owned_path)
            pets = owned["pets"] if owned.get("available") else None
            plan = make_select_plan(
                state, day=args.select_day, option=args.select_option, race=args.select_race,
                choice=args.select_choice, pets=pets, owned_available=bool(owned.get("available")),
            )
            result["plan"] = plan
            result["ownedCache"] = {
                "available": bool(owned.get("available")), "error": owned.get("error"),
                "petCount": len(pets or []),
            }
            if not args.apply:
                result["ok"] = True
                if plan.get("blockedReasons"):
                    result["blocked"] = True
                result["summary"] = {
                    "wouldWrite": bool(plan.get("needsWrite")),
                    "blockedReasons": plan.get("blockedReasons") or [],
                    "target": plan.get("target"),
                    "options": plan.get("options") or [],
                }
            elif not plan.get("allowed"):
                result["ok"] = True
                result["blocked"] = True
                result["blockedReasons"] = plan.get("blockedReasons") or []
                result["summary"] = {"blockedReasons": result["blockedReasons"]}
            else:
                apply_select(result, args, client, read_state)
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
        s = result.get("summary") if isinstance(result.get("summary"), dict) else {}
        if "loginDay" not in s:
            print(f"info：失败（{'; '.join(result.get('errors') or ['未取得状态'])}）")
        else:
            print(f"活跃福利签到：登录第 {s['loginDay']} 天，已领 {s['claimedCount']} 项，"
                  f"可领 {len(s.get('claimableDays') or [])} 项")
            for d in s.get("claimableDays") or []:
                print(f"  - 第 {d['day']} 天（bi={d['index']}）：{d['desc']}")
    elif args.op == "select" and not args.apply:
        plan = result.get("plan") or {}
        target = plan.get("target")
        if target:
            print(f"活跃福利自选预览：第 {target['day']} 天 {target['label']}，ch={target['option']}")
        else:
            print("活跃福利自选预览：阻断")
        for opt in plan.get("options") or []:
            suffix = ""
            if opt.get("owned") is True:
                suffix = " [已拥有]"
            print(f"  ch={opt['ch']} {opt['kind']} {opt['raceId']} {opt['name']}{suffix}")
        for reason in plan.get("blockedReasons") or []:
            print(f"  - 阻断：{reason}")
    elif args.apply:
        print(f"活跃福利领取：{'成功' if result.get('ok') else '失败'} verified={result.get('verified')} "
              f"applied={result.get('applied')}")
        if (result.get("summary") or {}).get("applied"):
            print(f"  已选：{result['summary']['applied'].get('label')} "
                  f"(raceId={result['summary']['applied'].get('raceId')})")
        for err in result.get("errors") or []:
            print(f"  - {err}")
    elif result.get("errors"):
        print(f"{args.op}：失败（{'; '.join(result.get('errors') or [])}）")
    for msg in result.get("warnings") or []:
        print(f"警告：{msg}", file=sys.stderr)
    return WRITE_UTILS.result_exit_code(bool(result.get("ok")), bool(result.get("cacheStale")), False)


if __name__ == "__main__":
    raise SystemExit(main())
