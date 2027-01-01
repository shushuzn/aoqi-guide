#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""VIP 每周/每月礼包接口包装（GiftBagExtension `33_3` / `33_2`）。

协议来源（H5 客户端 `VipGiftService` / `VipGiftClient` / `VipGiftConfig`）：
- `GiftBagExtension` `33_3 {ids:[...]}` 批量检查礼包状态，回包 `ids` 与 `r` 为等长数组；
  `r[i] == 1` 表示可领取（客户端 `onGetCheckInfo` 对 weekly/monthly 仅把 `1` 计入可领次数）。
- `33_2 {id, ci}` 领取礼包；`ci` 通过页面 `AQLib.ActUtil.getNewChangeSetId()` 生成。
- 周礼包 id 按 `VipService.myVipLevel`（0..6）查表 `[79, 53, 54, 55, 56, 57, 98]`；
  月礼包 id 查表 `[58, 58, 58, 58, 58, 58, 99]`；月礼包要求 `myVipLevel > 0`。

行为：
- `--op info` 只读查询当前 VIP 等级、周/月礼包 id 与 `33_3` 检查状态；
- `--op claim --gift weekly|monthly|both` 默认只读预览；写操作必须显式
  `--apply --user-said <用户原话>`，写前重读状态并重新生成计划，仅对 `checkResult == 1`
  且满足 VIP 月礼包条件的项目发送 `33_2`；每项写后重新 `33_3` 回读 `r` 不再为 1，
  失败、回读不一致或部分成功均立即停止不重试；
- 结果只写仓库外 JSON。
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
import sys
import time
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_aoqi_vipgift", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
REPO = os.path.realpath(os.path.join(HERE, ".."))
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-vipgift.json")

GIFT_EXT = "GiftBagExtension"
CMD_CHECK_BATCH = "33_3"
CMD_CLAIM_GIFT = "33_2"
WEEKLY_IDS = [79, 53, 54, 55, 56, 57, 98]
MONTHLY_IDS = [58, 58, 58, 58, 58, 58, 99]
GIFT_NAMES = {"weekly": "VIP每周礼包", "monthly": "VIP每月礼包"}


def load_api_module() -> Any:
    path = os.path.join(HERE, "aoqi-api.py")
    spec = importlib.util.spec_from_file_location("aoqi_api_for_vipgift", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def gift_ids_for_level(level: int) -> tuple[int, int]:
    if level < 0 or level >= len(WEEKLY_IDS) or level >= len(MONTHLY_IDS):
        raise ValueError(f"VIP 等级超出礼包配置范围：{level}")
    return WEEKLY_IDS[level], MONTHLY_IDS[level]


def build_read_js(wait_ms: int = 8000) -> str:
    cfg = {
        "waitMs": max(1000, int(wait_ms)),
        "weeklyIds": WEEKLY_IDS,
        "monthlyIds": MONTHLY_IDS,
    }
    return r"""(() => new Promise((resolve) => {
  const A = window.AQLib;
  const SC = A && A.ServiceContainer;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !SC || !sock) { resolve({ __error: 'AQLib/SocketClient 未就绪' }); return; }
  const cfg = __CONFIG__;
  const deadline = Date.now() + cfg.waitMs;
  let level = null, isVip = null, done = false, timer = null, on = null;
  const finish = (v) => {
    if (done) return;
    done = true;
    if (timer) clearTimeout(timer);
    if (on) { try { sock.removeEventListener('33_3', on); } catch (e) {} }
    resolve(v);
  };
  const readVip = () => {
    let vs = null;
    try { vs = SC.getService('VipService'); } catch (e) { return false; }
    if (!vs) return false;
    let v = NaN;
    try { v = Number(vs.myVipLevel); } catch (e) {}
    if (!Number.isFinite(v)) {
      try { if (typeof vs.init === 'function') vs.init(); } catch (e) {}
      try { v = Number(vs.myVipLevel); } catch (e) { return false; }
    }
    if (!Number.isFinite(v)) return false;
    level = v;
    try { if (typeof vs.isVip === 'function') isVip = !!vs.isVip(); } catch (e) {}
    return true;
  };
  const proceed = () => {
    if (level < 0 || level >= cfg.weeklyIds.length || level >= cfg.monthlyIds.length) {
      finish({ __error: 'VIP 等级超出礼包配置范围：' + level });
      return;
    }
    const ids = [cfg.weeklyIds[level], cfg.monthlyIds[level]];
    on = (e) => {
      const p = (e && e.params) ? e.params : {};
      if (p.__timeout || p.__error) { finish(p); return; }
      finish({
        ok: true,
        vipLevel: level,
        isVip: isVip,
        ids: Array.isArray(p.ids) ? p.ids : null,
        r: Array.isArray(p.r) ? p.r : null,
        raw: p,
      });
    };
    timer = setTimeout(() => finish({ __timeout: true }), cfg.waitMs);
    try {
      sock.addEventListener('33_3', on);
      sock.sendXtMessage('GiftBagExtension', '33_3', { ids: ids });
    } catch (err) {
      finish({ __error: String((err && err.message) || err) });
    }
  };
  const waitVip = () => {
    if (readVip()) { proceed(); return; }
    if (Date.now() >= deadline) { finish({ __error: 'VipService 未就绪或 myVipLevel 未知' }); return; }
    setTimeout(waitVip, 200);
  };
  waitVip();
}))()""".replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False))


def build_xt_js(ext: str, cmd: str, payload: dict[str, Any], wait_ms: int = 8000,
                with_change_set: bool = False) -> str:
    cfg = {
        "ext": ext, "cmd": cmd, "payload": payload,
        "waitMs": max(1000, int(wait_ms)), "withCi": bool(with_change_set),
    }
    return r"""(() => new Promise((resolve) => {
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) { resolve({ __error: 'SocketClient 未就绪' }); return; }
  const cfg = __CONFIG__;
  const payload = Object.assign({}, cfg.payload);
  if (cfg.withCi) {
    try {
      if (!A.ActUtil || typeof A.ActUtil.getNewChangeSetId !== 'function') {
        throw new Error('AQLib.ActUtil.getNewChangeSetId 不可用');
      }
      payload.ci = A.ActUtil.getNewChangeSetId();
    } catch (e) {
      resolve({ __error: String((e && e.message) || e) });
      return;
    }
  }
  let done = false;
  const finish = (v) => {
    if (done) return;
    done = true;
    try { sock.removeEventListener(cfg.cmd, on); } catch (e) {}
    clearTimeout(timer);
    resolve(v);
  };
  const on = (e) => finish((e && e.params) ? e.params : (e || {}));
  const timer = setTimeout(() => finish({ __timeout: true }), cfg.waitMs);
  try {
    sock.addEventListener(cfg.cmd, on);
    sock.sendXtMessage(cfg.ext, cfg.cmd, payload);
  } catch (err) {
    finish({ __error: String((err && err.message) || err) });
  }
}))()""".replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False))


def _as_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except Exception:
        return None


def _as_bool(value: Any) -> bool | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in ("true", "1", "yes"):
        return True
    if text in ("false", "0", "no", ""):
        return False
    return None


def normalize_state(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict) or not raw.get("ok"):
        error = raw.get("error") if isinstance(raw, dict) else None
        if isinstance(raw, dict) and raw.get("__timeout"):
            error = "等待 33_3 回包超时"
        raise RuntimeError(f"读取 VIP 礼包状态失败：{error or raw!r}")
    raw_meta = raw.get("raw") if isinstance(raw.get("raw"), dict) else {}
    if (raw_meta.get("$") is not None and str(raw_meta.get("$")) != ""
            and not WRITE_UTILS.is_nonfatal_dollar(raw_meta.get("$"))):
        raise RuntimeError(f"读取 VIP 礼包状态服务端异常：$={raw_meta['$']}")
    level = _as_int(raw.get("vipLevel"))
    if level is None or level < 0 or level >= len(WEEKLY_IDS):
        raise RuntimeError(f"VIP 等级无效：{raw.get('vipLevel')!r}")
    weekly_id, monthly_id = gift_ids_for_level(level)
    ids_raw = raw.get("ids")
    r_raw = raw.get("r")
    if not isinstance(ids_raw, list) or not isinstance(r_raw, list):
        raise RuntimeError(f"33_3 回包缺少 ids/r 数组：{raw!r}")
    if len(ids_raw) != len(r_raw):
        raise RuntimeError(f"33_3 回包 ids/r 长度不一致：{raw!r}")
    checks: dict[int, int] = {}
    for raw_id, raw_r in zip(ids_raw, r_raw):
        gid = _as_int(raw_id)
        val = _as_int(raw_r)
        if gid is None or val is None:
            raise RuntimeError(f"33_3 回包条目无法解析：id={raw_id!r}, r={raw_r!r}")
        checks[gid] = val
    if weekly_id not in checks or monthly_id not in checks:
        raise RuntimeError(
            f"33_3 回包未包含当前 VIP 等级礼包 id（weekly={weekly_id}, monthly={monthly_id}）：{raw!r}"
        )
    is_vip = _as_bool(raw.get("isVip"))
    weekly = {
        "gift": "weekly",
        "name": GIFT_NAMES["weekly"],
        "id": weekly_id,
        "checkResult": checks[weekly_id],
        "canClaim": checks[weekly_id] == 1,
        "eligible": True,
        "blockReason": None,
    }
    monthly_block = "未开通 VIP，不能领取 VIP 每月礼包" if level <= 0 else None
    monthly = {
        "gift": "monthly",
        "name": GIFT_NAMES["monthly"],
        "id": monthly_id,
        "checkResult": checks[monthly_id],
        "canClaim": checks[monthly_id] == 1,
        "eligible": monthly_block is None,
        "blockReason": monthly_block,
    }
    return {
        "vipLevel": level,
        "isVip": is_vip,
        "weekly": weekly,
        "monthly": monthly,
        "ids": ids_raw,
        "r": r_raw,
    }


def summarize_state(state: dict[str, Any]) -> dict[str, Any]:
    return {
        "vipLevel": state["vipLevel"],
        "isVip": state["isVip"],
        "weekly": state["weekly"],
        "monthly": state["monthly"],
        "claimableGifts": [
            name for name in ("weekly", "monthly") if state[name]["canClaim"] and state[name]["eligible"]
        ],
    }


def _chosen_gifts(gift: str | None) -> list[str]:
    if gift == "both":
        return ["weekly", "monthly"]
    if gift in ("weekly", "monthly"):
        return [gift]
    return []


def make_claim_plan(state: dict[str, Any], gift: str | None) -> dict[str, Any]:
    blocked: list[str] = []
    skipped: list[str] = []
    targets: list[dict[str, Any]] = []
    if gift is None:
        blocked.append("缺少 --gift（weekly/monthly/both）")
    elif gift not in ("weekly", "monthly", "both"):
        blocked.append(f"无效 --gift：{gift!r}（可选 weekly/monthly/both）")
    if blocked:
        return {
            "op": "claim", "allowed": False, "blockedReasons": blocked,
            "needsWrite": False, "gift": gift, "targets": [], "skipped": skipped, "request": None,
        }
    for name in _chosen_gifts(gift):
        item = state[name]
        if item.get("blockReason"):
            skipped.append(item["blockReason"])
            continue
        if not item.get("canClaim"):
            skipped.append(
                f"{item['name']}（id={item['id']}）当前不可领取：checkResult={item.get('checkResult')!r}"
            )
            continue
        targets.append({
            "gift": name,
            "name": item["name"],
            "giftId": int(item["id"]),
            "checkResult": item["checkResult"],
            "request": {
                "type": "xt", "ext": GIFT_EXT, "cmd": CMD_CLAIM_GIFT,
                "payload": {"id": int(item["id"])}, "withCi": True,
            },
        })
    if not targets:
        blocked.extend(skipped or ["没有可领取的 VIP 礼包"])
    return {
        "op": "claim",
        "allowed": bool(targets),
        "blockedReasons": blocked,
        "needsWrite": bool(targets),
        "gift": gift,
        "targets": targets,
        "skipped": skipped,
        "request": targets[0]["request"] if len(targets) == 1 else None,
    }


def make_plan(op: str, state: dict[str, Any], gift: str | None = None) -> dict[str, Any]:
    if op == "info":
        return {"op": "info", "allowed": True, "blockedReasons": [], "needsWrite": False}
    if op == "claim":
        return make_claim_plan(state, gift)
    raise ValueError(f"未知 op：{op}")


def _classify_response(resp: Any) -> dict[str, Any]:
    # VIP 礼包历史接受缺失 r/空串/0/1，但 res 非空且非 1 时仍视为明确失败。
    status = WRITE_UTILS.classify_write_resp(resp, require_r=False, allow_r_zero=True)
    if status["ok"] and isinstance(resp, dict):
        res = resp.get("res")
        if res is not None and str(res) not in ("", "1"):
            return {"ok": False, "definiteFail": True, "ambiguous": False, "kind": "res",
                    "error": f"领取失败：res={res!r}"}
    return status


def _response_error(resp: Any) -> str | None:
    status = _classify_response(resp)
    if status["ok"]:
        return None
    if status.get("kind") == "res":
        return status["error"]
    return WRITE_UTILS.write_resp_error_text(
        resp, status, empty_text="回包不是对象", timeout_text="等待服务器回包超时",
        dollar_prefix="服务端异常", missing_r_text="回包缺少 r",
        r_formatter=lambda r: f"领取失败：r={r!r}",
    )


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="VIP 每周/每月礼包接口包装（33_3/33_2；默认只读预览，写操作须 --apply --user-said）"
    )
    ap.add_argument("--op", choices=["info", "claim"], default="info", help="info / claim")
    ap.add_argument("--gift", choices=["weekly", "monthly", "both"], help="claim 目标：weekly / monthly / both")
    ap.add_argument("--apply", action="store_true", help="发送写命令（必须同时提供 --user-said）")
    ap.add_argument("--user-said", help="用户明确要求执行该写操作的原话")
    ap.add_argument("--cdp", help="已打开游戏的 Chrome CDP 地址，例如 http://127.0.0.1:9333")
    ap.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", help="Chromium 可执行文件路径")
    ap.add_argument("--wait-ms", type=int, default=8000, help="等待接口回包毫秒数（默认 8000）")
    ap.add_argument("--throttle-ms", type=int, default=1000, help="写请求后等待回读毫秒数（默认 1000）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}，必须放仓库外）")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.apply and args.op == "info":
        print("提示：--op info 是只读查询，不需要 --apply。", file=sys.stderr)
        args.apply = False
    if args.apply and not str(args.user_said or "").strip():
        print("错误：--apply 必须提供用户明确指令原话 --user-said", file=sys.stderr)
        return 2

    try:
        out_path = WRITE_UTILS.assert_outside_repo(args.out, label="结果 JSON", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    started = dt.datetime.now(dt.timezone.utc)
    timings: dict[str, float] = {}
    result: dict[str, Any] = {
        "schema": "aoqi-vipgift/1",
        "generatedAt": started.isoformat(),
        "op": args.op,
        "readOnly": not args.apply,
        "applied": False,
        "plan": None,
        "stateBefore": None,
        "writes": [],
        "verification": {},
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
        plan = make_plan(args.op, state, args.gift)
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
                "skipped": plan.get("skipped") or [],
                "targets": len(plan.get("targets") or []),
                "targetGifts": [t["gift"] for t in plan.get("targets") or []],
            }
        elif not plan.get("allowed"):
            result["ok"] = True
            result["blocked"] = True
            result["summary"] = {
                "blockedReasons": plan.get("blockedReasons") or [],
                "skipped": plan.get("skipped") or [],
            }
        else:
            claimed: list[dict[str, Any]] = []
            verified: list[dict[str, Any]] = []
            current = state
            for target in plan["targets"]:
                gift_name = target["gift"]
                current = read_state()
                replan = make_claim_plan(current, gift_name)
                if not replan.get("allowed"):
                    result["errors"].append(
                        "写前重读阻断：" + "；".join(replan.get("blockedReasons") or ["目标礼包不可领取"])
                    )
                    result["ok"] = False
                    break
                target_now = replan["targets"][0]
                req = target_now["request"]
                resp = send_xt(req)
                write_entry = {
                    "gift": gift_name,
                    "giftId": target_now["giftId"],
                    "request": req,
                    "response": resp,
                }
                result["writes"].append(write_entry)
                result["writeAttempted"] += 1
                status = _classify_response(resp)
                if status["ok"]:
                    result["writeOk"] += 1
                elif status["ambiguous"]:
                    result["ambiguousWrite"] += 1
                    write_entry["ambiguous"] = True
                err = _response_error(resp)
                if err and not status["ambiguous"]:
                    result["errors"].append(f"领取{target_now['name']}失败：{err}")
                    result["ok"] = False
                    break
                time.sleep(max(0, args.throttle_ms) / 1000.0)
                after = read_state()
                after_item = after[gift_name]
                if after_item.get("canClaim") is not False:
                    prefix = "写响应不确定且" if status["ambiguous"] else ""
                    result["errors"].append(
                        f"{prefix}{target_now['name']}回读校验失败：checkResult 仍为 {after_item.get('checkResult')!r}"
                    )
                    result["verified"] = False
                    result["ok"] = False
                    result["stateAfter"] = summarize_state(after)
                    break
                if status["ambiguous"]:
                    result["verifiedByReadback"] = True
                    result["ambiguousConfirmedWrite"] += 1
                    write_entry["verifiedByReadback"] = True
                verified.append({
                    "gift": gift_name,
                    "name": target_now["name"],
                    "giftId": target_now["giftId"],
                    "checkBefore": target_now["checkResult"],
                    "checkAfter": after_item["checkResult"],
                })
                claimed.append({"gift": gift_name, "giftId": target_now["giftId"]})
                current = after
            if result.get("ok") is False and verified:
                result["verification"] = {"items": verified, "partial": True}
                result["partial"] = True
                result["stateAfter"] = summarize_state(current)
            if result.get("ok") is not False and verified:
                result["stateAfter"] = summarize_state(current)
                result["verification"] = {"items": verified}
                result["verified"] = True
                result["applied"] = True
                result["summary"] = {
                    "claimed": claimed,
                    "claimedCount": len(claimed),
                    "vipLevel": current["vipLevel"],
                    "weekly": current["weekly"],
                    "monthly": current["monthly"],
                }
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
        for key in ("vipLevel", "wouldWrite", "targets", "targetGifts", "claimedCount",
                    "blockedReasons", "skipped"):
            if key in result["summary"]:
                print(f"  {key}: {result['summary'][key]}")
    for err in result.get("errors") or []:
        print(f"  error: {err}", file=sys.stderr)
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())