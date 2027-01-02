# -*- coding: utf-8 -*-
"""邮件/离线附件 CLI 编排（从 scripts/aoqi-mail.py 拆出）。"""
from __future__ import annotations

import datetime as dt
import os
import sys
import time
from typing import Any

from aoqi.core import api_client
from aoqi.core import write_utils as WRITE_UTILS
from aoqi.tools.mail import (
    CMD_CLAIM_MULTI,
    CMD_DELETE,
    MAIL_EXT,
    _classify_response,
    _mail_by_id,
    _parse_id_list,
    _response_error,
    build_parser,
    build_read_js,
    build_xt_js,
    make_claim_plan,
    make_delete_plan,
    make_plan,
    normalize_state,
    parse_mail_ids,
    summarize_state,
)

REPO = os.path.realpath(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


def load_api_module():
    return api_client


def main(argv: list[str] | None = None, *, load_api=None) -> int:
    args = build_parser().parse_args(argv)
    if args.apply and args.op == "info":
        print("提示：--op info 是只读查询，不需要 --apply。", file=sys.stderr)
        args.apply = False
    if args.apply and not str(args.user_said or "").strip():
        print("错误：--apply 必须提供用户明确指令原话 --user-said", file=sys.stderr)
        return 2

    mail_ids: list[int] | None = None
    if args.mail_ids is not None:
        mail_ids, id_err = parse_mail_ids(args.mail_ids)
        if id_err:
            print(f"错误：{id_err}", file=sys.stderr)
            return 2
    if args.op == "info" and mail_ids is not None:
        print("提示：--op info 忽略 --mail-ids。", file=sys.stderr)
        mail_ids = None

    try:
        out_path = WRITE_UTILS.assert_outside_repo(args.out, label="结果 JSON", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    started = dt.datetime.now(dt.timezone.utc)
    timings: dict[str, float] = {}
    result: dict[str, Any] = {
        "schema": "aoqi-mail/1",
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
        "errors": [],
    }

    client = None
    try:
        api = (load_api or load_api_module)()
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
            raw = client.eval(build_read_js(args.wait_ms))
            timings["readSec"] = round(timings.get("readSec", 0.0) + time.time() - t1, 2)
            return normalize_state(raw)

        def send_xt(req: dict[str, Any]) -> Any:
            t1 = time.time()
            resp = client.eval(build_xt_js(
                req["ext"], req["cmd"], req.get("payload") or {}, args.wait_ms,
                bool(req.get("withCi")),
            ))
            timings["writeSec"] = round(timings.get("writeSec", 0.0) + time.time() - t1, 2)
            return resp

        state = read_state()
        result["stateBefore"] = summarize_state(state)
        plan = make_plan(args.op, state, mail_ids)
        result["plan"] = plan

        if args.op == "info":
            result["ok"] = True
            result["summary"] = result["stateBefore"]
        elif not args.apply:
            result["ok"] = True
            if plan.get("blockedReasons"):
                result["blocked"] = True
            result["summary"] = {
                "wouldWrite": bool(plan.get("needsWrite")),
                "blockedReasons": plan.get("blockedReasons") or [],
                "targets": len(plan.get("targets") or plan.get("items") or []),
                "chunks": len(plan.get("chunks") or []),
            }
        elif not plan.get("allowed"):
            result["ok"] = True
            result["blocked"] = True
            result["summary"] = {"blockedReasons": plan.get("blockedReasons") or []}
        elif args.op == "claim":
            current = state
            verified_ids: list[int] = []
            requested_ids: list[int] = []
            partial = False
            for chunk in plan.get("chunks") or []:
                ids = [int(x) for x in chunk["mailIds"]]
                requested_ids.extend(ids)
                current = read_state()
                check = make_claim_plan(current, ids)
                if not check.get("allowed"):
                    result["errors"].append(
                        "写前重读阻断：" + "；".join(check.get("blockedReasons") or ["目标邮件不可领取"])
                    )
                    result["ok"] = False
                    break
                req = {
                    "type": "xt", "ext": MAIL_EXT, "cmd": CMD_CLAIM_MULTI,
                    "payload": chunk["payload"], "withCi": True,
                }
                resp = send_xt(req)
                write_entry = {"mailIds": ids, "request": req, "response": resp}
                result["writes"].append(write_entry)
                result["writeAttempted"] += 1
                status = _classify_response(resp, "claim")
                if status["ok"]:
                    result["writeOk"] += 1
                elif status["ambiguous"]:
                    result["ambiguousWrite"] += 1
                    write_entry["ambiguous"] = True
                err = _response_error(resp, "claim")
                if err and not status["ambiguous"]:
                    result["errors"].append(f"领取邮件失败：{err}")
                    result["ok"] = False
                    break
                returned = _parse_id_list(resp.get("lis")) if isinstance(resp, dict) else None
                if status["ambiguous"] and not returned:
                    # 回包不确定且缺少 lis：以请求的全部邮件编号做写后回读确认。
                    returned = list(ids)
                if not returned:
                    result["errors"].append("领取回包缺少实际领取的邮件编号 lis，无法回读确认")
                    result["ok"] = False
                    break
                extra = [x for x in returned if x not in ids]
                if extra:
                    result["errors"].append(
                        "领取回包包含未请求的邮件编号：" + ",".join(str(x) for x in extra)
                    )
                    result["ok"] = False
                    break
                time.sleep(max(0, args.throttle_ms) / 1000.0)
                current = read_state()
                bad = []
                for letter_id in returned:
                    mail = _mail_by_id(current, letter_id)
                    if mail is None:
                        bad.append(f"li={letter_id} 邮件消失")
                    elif mail["gotten"] is not True:
                        bad.append(f"li={letter_id} 回读 gt 仍为 {mail['gotten']!r}")
                if bad:
                    prefix = "写响应不确定且" if status["ambiguous"] else ""
                    result["errors"].append(f"{prefix}邮件附件回读校验失败：" + "；".join(bad))
                    result["verified"] = False
                    result["ok"] = False
                    break
                verified_ids.extend(returned)
                if status["ambiguous"] and set(returned) == set(ids):
                    result["ambiguousConfirmedWrite"] += 1
                    result["verifiedByReadback"] = True
                    write_entry["verifiedByReadback"] = True
                if set(returned) != set(ids):
                    missing = [x for x in ids if x not in set(returned)]
                    partial = True
                    result["errors"].append(
                        "本次仅领取部分邮件（已领取 "
                        + ",".join(str(x) for x in returned)
                        + "；未领取 "
                        + ",".join(str(x) for x in missing)
                        + "，可能物品达到上限）；已停止不重试"
                    )
                    result["ok"] = False
                    break
            result["stateAfter"] = summarize_state(current)
            result["verifiedClaimedIds"] = verified_ids
            result["requestedIds"] = requested_ids
            result["partial"] = partial
            if result["errors"]:
                result["verified"] = False if result["verified"] is False else (
                    False if partial or verified_ids != requested_ids else None
                )
            else:
                result["verified"] = True
                result["applied"] = True
                result["summary"] = result["stateAfter"] | {"appliedCount": len(verified_ids)}
                result["ok"] = True
        elif args.op == "read":
            current = state
            read_ids: list[int] = []
            for item in plan.get("items") or []:
                letter_id = int(item["letterId"])
                current = read_state()
                mail = _mail_by_id(current, letter_id)
                if mail is None or mail["read"] is not False:
                    result["errors"].append(f"写前重读阻断：邮件 li={letter_id} 不存在或已读")
                    result["ok"] = False
                    break
                req = item["request"]
                resp = send_xt(req)
                write_entry = {"letterId": letter_id, "request": req, "response": resp}
                result["writes"].append(write_entry)
                result["writeAttempted"] += 1
                status = _classify_response(resp, "read")
                if status["ok"]:
                    result["writeOk"] += 1
                elif status["ambiguous"]:
                    result["ambiguousWrite"] += 1
                    write_entry["ambiguous"] = True
                err = _response_error(resp, "read")
                if err and not status["ambiguous"]:
                    result["errors"].append(f"标记已读失败 li={letter_id}：{err}")
                    result["ok"] = False
                    break
                time.sleep(max(0, args.throttle_ms) / 1000.0)
                current = read_state()
                mail_after = _mail_by_id(current, letter_id)
                if mail_after is None or mail_after["read"] is not True:
                    prefix = "写响应不确定且" if status["ambiguous"] else ""
                    result["errors"].append(f"{prefix}标记已读回读校验失败：li={letter_id} rd 未变为 true")
                    result["verified"] = False
                    result["ok"] = False
                    break
                read_ids.append(letter_id)
                if status["ambiguous"]:
                    result["ambiguousConfirmedWrite"] += 1
                    result["verifiedByReadback"] = True
                    write_entry["verifiedByReadback"] = True
            result["stateAfter"] = summarize_state(current)
            result["verifiedReadIds"] = read_ids
            if not result["errors"]:
                result["verified"] = True
                result["applied"] = True
                result["summary"] = result["stateAfter"] | {"appliedCount": len(read_ids)}
                result["ok"] = True
        else:  # delete
            current = state
            deleted_ids: list[int] = []
            partial = False
            for chunk in plan.get("chunks") or []:
                ids = [int(x) for x in chunk["mailIds"]]
                current = read_state()
                check = make_delete_plan(current, ids)
                if not check.get("allowed"):
                    result["errors"].append(
                        "写前重读阻断：" + "；".join(check.get("blockedReasons") or ["目标邮件不可删除"])
                    )
                    result["ok"] = False
                    break
                req = {
                    "type": "xt", "ext": MAIL_EXT, "cmd": CMD_DELETE,
                    "payload": chunk["payload"], "withCi": False,
                }
                resp = send_xt(req)
                write_entry = {"mailIds": ids, "request": req, "response": resp}
                result["writes"].append(write_entry)
                result["writeAttempted"] += 1
                status = _classify_response(resp, "delete")
                if status["ok"]:
                    result["writeOk"] += 1
                elif status["ambiguous"]:
                    result["ambiguousWrite"] += 1
                    write_entry["ambiguous"] = True
                err = _response_error(resp, "delete")
                if err and not status["ambiguous"]:
                    result["errors"].append(f"删除邮件失败：{err}")
                    result["ok"] = False
                    break
                returned = _parse_id_list(resp.get("lis")) if isinstance(resp, dict) else None
                if status["ambiguous"] and not returned:
                    returned = list(ids)
                if not returned:
                    result["errors"].append("删除回包缺少实际删除的邮件编号 lis，无法回读确认")
                    result["ok"] = False
                    break
                if any(x not in ids for x in returned):
                    result["errors"].append("删除回包包含未请求的邮件编号；已停止")
                    result["ok"] = False
                    break
                time.sleep(max(0, args.throttle_ms) / 1000.0)
                current = read_state()
                bad = [x for x in returned if _mail_by_id(current, x) is not None]
                if bad:
                    prefix = "写响应不确定且" if status["ambiguous"] else ""
                    result["errors"].append(
                        f"{prefix}删除邮件回读校验失败：仍存在 li=" + ",".join(str(x) for x in bad)
                    )
                    result["verified"] = False
                    result["ok"] = False
                    break
                deleted_ids.extend(returned)
                if status["ambiguous"] and set(returned) == set(ids):
                    result["ambiguousConfirmedWrite"] += 1
                    result["verifiedByReadback"] = True
                    write_entry["verifiedByReadback"] = True
                if set(returned) != set(ids):
                    missing = [x for x in ids if x not in set(returned)]
                    partial = True
                    result["errors"].append(
                        "本次仅删除部分邮件（已删除 "
                        + ",".join(str(x) for x in returned)
                        + "；未删除 "
                        + ",".join(str(x) for x in missing)
                        + "）；已停止不重试"
                    )
                    result["ok"] = False
                    break
            result["stateAfter"] = summarize_state(current)
            result["verifiedDeletedIds"] = deleted_ids
            result["partial"] = partial
            if result["errors"]:
                result["verified"] = False if result["verified"] is False else (
                    False if partial or not deleted_ids else None
                )
            else:
                result["verified"] = True
                result["applied"] = True
                result["summary"] = result["stateAfter"] | {"appliedCount": len(deleted_ids)}
                result["ok"] = True

    except Exception as exc:
        result["ok"] = False
        result["errors"].append(str(exc))
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass

    result["timings"] = timings
    result["finishedAt"] = dt.datetime.now(dt.timezone.utc).isoformat()
    result.setdefault("ok", False)
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    WRITE_UTILS.finalize_write_result(result, action="请先只读复核单写结果")
    WRITE_UTILS.atomic_write_json(out_path, result, indent=2)
    status = "OK" if result.get("ok") else "FAILED"
    print(f"{status} op={args.op} out={out_path}")
    if result.get("summary") and isinstance(result["summary"], dict):
        for key in ("count", "unreadCount", "claimableCount", "appliedCount", "blockedReasons"):
            if key in result["summary"]:
                print(f"  {key}: {result['summary'][key]}")
    for err in result.get("errors") or []:
        print(f"  error: {err}", file=sys.stderr)
    return 0 if result.get("ok") else 1

