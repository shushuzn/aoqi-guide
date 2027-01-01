#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-password-exchange.py 秘密口令（PV 福利口令）领取接口包装。

官方活动 `passwordexchange`（社区中心「口令&兑换码」左侧）对应的客户端协议：
- `PEClient.exchange` 发送 XT 命令 `1008_20230113_spw_1`，请求体 `{pw: 口令, ci: 新 changeSetId}`；
- 成功回包 `r` 为空或 `1`，服务端通过该 `ci` 推送材料变化；
- 错误码：`-1` 口令错误、`-2` 口令无效、`-4` 已经领取过该礼包。

默认只读预览（只读取当前材料库存，不发送任何写请求）；任何领取都必须显式传
`--apply --user-said <用户原话>`，写前记录库存、写后按 `--expect` 回读库存校验，
失败或超时立即停止且不重试；结果只写仓库外 JSON，不写入仓库。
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
REPO = os.path.dirname(HERE)


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_aoqi_password_exchange", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
DEFAULT_OUT = os.path.join(os.path.dirname(HERE), "..", "aoqi-password-exchange.json")

CMD_EXCHANGE = "1008_20230113_spw_1"
ERROR_MESSAGES = {
    -1: "口令错误",
    -2: "口令无效",
    -4: "已经领取过该礼包",
}
MATERIAL_NAME_FALLBACK = {
    "8:1": "金币",
    "138:90": "微灵星元",
    "4:1359": "源兽碎片",
    "4:3091": "神觉源灵",
}


class PasswordExchangeError(Exception):
    pass


def load_api_module():
    path = os.path.join(HERE, "aoqi-api.py")
    spec = importlib.util.spec_from_file_location("aoqi_api_for_password_exchange", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def normalize_code(code: str) -> str:
    value = str(code or "").strip()
    if not value:
        raise PasswordExchangeError("口令不能为空")
    if len(value) > 200:
        raise PasswordExchangeError("口令过长（最多 200 字符）")
    return value


def parse_expect(text: str | None) -> list[dict[str, int]]:
    """解析 `type:id:num[,type:id:num...]` 期望奖励明细。"""
    if not text or not str(text).strip():
        return []
    out: list[dict[str, int]] = []
    seen: set[tuple[int, int]] = set()
    for raw in str(text).replace("，", ",").split(","):
        part = raw.strip()
        if not part:
            continue
        pieces = part.split(":")
        if len(pieces) != 3:
            raise PasswordExchangeError(f"期望奖励格式应为 type:id:num，收到：{part}")
        try:
            typ, mid, num = (int(x) for x in pieces)
        except ValueError as e:
            raise PasswordExchangeError(f"期望奖励必须是整数 type:id:num，收到：{part}") from e
        if typ <= 0 or mid <= 0 or num <= 0:
            raise PasswordExchangeError(f"期望奖励 type/id/num 必须为正整数，收到：{part}")
        key = (typ, mid)
        if key in seen:
            raise PasswordExchangeError(f"期望奖励重复：{typ}:{mid}")
        seen.add(key)
        out.append({"type": typ, "id": mid, "num": num})
    return out


def format_expect(expect: list[dict[str, int]]) -> str:
    return ",".join(f"{x['type']}:{x['id']}:{x['num']}" for x in expect)


def _classify_response(resp: Any) -> dict[str, Any]:
    # 口令兑换历史把缺失 r 视为成功，r=0 视为失败。
    return WRITE_UTILS.classify_write_resp(resp, require_r=False, allow_r_zero=False)


def response_code(resp: Any) -> int | None:
    if not isinstance(resp, dict):
        return None
    status = _classify_response(resp)
    if status["ok"]:
        r = resp.get("r")
        if r is None:
            return 1
        try:
            return int(r)
        except (TypeError, ValueError):
            return None
    if status.get("kind") == "r":
        try:
            return int(resp.get("r"))
        except (TypeError, ValueError):
            return None
    return None


def response_ok(resp: Any) -> bool:
    return bool(_classify_response(resp)["ok"])


def classify_response(resp: Any) -> dict[str, Any]:
    if not isinstance(resp, dict):
        return {"ok": False, "status": "bad-response", "errorCode": None, "message": "回包为空或格式错误"}
    status = _classify_response(resp)
    if status["ok"]:
        return {"ok": True, "status": "success", "errorCode": 1, "message": "口令正确！成功领取大礼包"}
    kind = status.get("kind")
    if kind == "r":
        code = response_code(resp)
        if code in ERROR_MESSAGES:
            mapped = {-1: "wrong-code", -2: "invalid-code", -4: "already-claimed"}[code]
            return {"ok": False, "status": mapped, "errorCode": code, "message": ERROR_MESSAGES[code]}
        return {
            "ok": False,
            "status": "server-error",
            "errorCode": code,
            "message": f"服务端返回失败 r={resp.get('r') if code is None else code}",
        }
    message = WRITE_UTILS.write_resp_error_text(
        resp, status, empty_text="回包为空或格式错误", timeout_text="等待口令回包超时",
        dollar_prefix="服务端异常", missing_r_text="回包缺少 r",
    )
    return {"ok": False, "status": "server-error", "errorCode": None, "message": message,
            "ambiguous": bool(status["ambiguous"]), "kind": kind}


def fill_item_names(items: Any) -> Any:
    if not isinstance(items, list):
        return items
    for item in items:
        if not isinstance(item, dict):
            continue
        if not str(item.get("name") or "").strip():
            key = f"{int(item.get('type') or 0)}:{int(item.get('id') or 0)}"
            item["name"] = MATERIAL_NAME_FALLBACK.get(key, "")
    return items


def material_label(item: dict[str, Any]) -> str:
    name = str(item.get("name") or "").strip()
    key = f"{int(item.get('type') or 0)}:{int(item.get('id') or 0)}"
    return f"{name}（{key}）" if name else key


def _verify_items_delta(items: list[Any], expect: list[dict[str, int]]) -> dict[str, Any]:
    errors: list[str] = []
    if expect:
        by_key = {(int(x.get("type") or 0), int(x.get("id") or 0)): x for x in items if isinstance(x, dict)}
        for exp in expect:
            key = (int(exp["type"]), int(exp["id"]))
            item = by_key.get(key)
            if not item:
                errors.append(f"回读缺少材料条目 {key[0]}:{key[1]}")
                continue
            before = int(item.get("before") or 0)
            after = int(item.get("after") or 0)
            delta = int(item.get("delta") or 0)
            expected = int(exp["num"])
            if delta != expected:
                errors.append(
                    f"库存回读不一致：{material_label(item)} 期望 +{expected}，"
                    f"实际 {delta:+d}（{before}→{after}）"
                )
    return {"checked": bool(expect), "ok": not errors, "errors": errors}


def verify_exchange_result(raw: dict[str, Any], expect: list[dict[str, int]]) -> dict[str, Any]:
    """按写前/写后库存回读和可选期望明细校验。"""
    errors: list[str] = []
    if not isinstance(raw, dict) or not raw.get("ok"):
        errors.append("口令请求未正常返回" + (f"：{raw.get('error')}" if isinstance(raw, dict) and raw.get("error") else ""))
        return {"checked": bool(expect), "ok": False, "errors": errors}
    verdict = classify_response(raw.get("response"))
    if not verdict["ok"]:
        errors.append(f"{verdict['message']}（r={verdict['errorCode']}）")
        return {"checked": bool(expect), "ok": False, "errors": errors}
    return _verify_items_delta(raw.get("items") or [], expect)


def build_materials_js(expect: list[dict[str, int]], timeout_ms: int = 10000) -> str:
    """只读读取期望材料的当前库存；不存在期望项时只校验服务可用。"""
    expect_json = json.dumps(expect, ensure_ascii=False)
    return f"""(() => {{
  const timeoutMs = {max(1, int(timeout_ms))};
  const expect = {expect_json};
  const A = window.AQLib;
  if (!A) return Promise.resolve({{ ok: false, stage: 'bootstrap', error: 'AQLib 未就绪' }});
  const sock = A.SocketClient && A.SocketClient.instance;
  const SC = A.ServiceContainer || A.ServiceCenter || window.ServiceContainer || window.ServiceCenter;
  if (!SC || !sock) return Promise.resolve({{ ok: false, stage: 'bootstrap', error: 'SocketClient/ServiceContainer 未就绪' }});
  return (async () => {{
    const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
    const deadline = Date.now() + timeoutMs;
    while (Date.now() < deadline) {{
      if (A.ActUtil && typeof A.ActUtil.getMyMaterilaById === 'function') break;
      await sleep(50);
    }}
    if (!A.ActUtil || typeof A.ActUtil.getMyMaterilaById !== 'function') {{
      return {{ ok: false, stage: 'materials', error: 'AQLib.ActUtil.getMyMaterilaById 不可用' }};
    }}
    let items = [];
    try {{
      items = expect.map((x) => {{
        const type = Number(x.type), id = Number(x.id), expected = Number(x.num);
        let qty = Number(A.ActUtil.getMyMaterilaById(type, id)) || 0;
        let name = '';
        try {{
          if (typeof A.ActUtil.getMaterialNameById === 'function') name = String(A.ActUtil.getMaterialNameById(type, id) || '');
        }} catch (e) {{}}
        return {{ type, id, expected, before: qty, after: null, delta: null, matched: null, name }};
      }});
    }} catch (e) {{
      return {{ ok: false, stage: 'materials', error: '读取材料库存失败: ' + String(e && e.message || e) }};
    }}
    return {{ ok: true, readOnly: true, items }};
  }})().catch((e) => ({{ ok: false, stage: 'materials', error: String(e && e.message || e) }}));
}})()"""


def build_exchange_js(code: str, expect: list[dict[str, int]], timeout_ms: int = 10000) -> str:
    """发送一次口令请求，并在同一次页面求值内完成写前/写后库存回读。"""
    code_js = json.dumps(normalize_code(code), ensure_ascii=False)
    expect_json = json.dumps(expect, ensure_ascii=False)
    return f"""(() => {{
  const timeoutMs = {max(1, int(timeout_ms))};
  const cmd = '{CMD_EXCHANGE}';
  const pw = {code_js};
  const expect = {expect_json};
  const A = window.AQLib;
  if (!A) return Promise.resolve({{ ok: false, sent: false, error: 'AQLib 未就绪' }});
  const sock = A.SocketClient && A.SocketClient.instance;
  const SC = A.ServiceContainer || A.ServiceCenter || window.ServiceContainer || window.ServiceCenter;
  if (!SC || !sock) return Promise.resolve({{ ok: false, sent: false, error: 'SocketClient/ServiceContainer 未就绪' }});
  return (async () => {{
    const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
    const deadline = Date.now() + timeoutMs;
    while (Date.now() < deadline) {{
      if (A.ActUtil && typeof A.ActUtil.getMyMaterilaById === 'function' && A.ExtMap) break;
      await sleep(50);
    }}
    if (!A.ActUtil || typeof A.ActUtil.getMyMaterilaById !== 'function' || !A.ExtMap) {{
      return {{ ok: false, sent: false, error: 'AQLib.ActUtil/ExtMap 未就绪' }};
    }}
    const readQty = (type, id) => Number(A.ActUtil.getMyMaterilaById(Number(type), Number(id))) || 0;
    const readName = (type, id) => {{
      try {{
        if (typeof A.ActUtil.getMaterialNameById === 'function') return String(A.ActUtil.getMaterialNameById(Number(type), Number(id)) || '');
      }} catch (e) {{}}
      return '';
    }};
    let items;
    try {{
      items = expect.map((x) => ({{
        type: Number(x.type), id: Number(x.id), expected: Number(x.num),
        before: readQty(x.type, x.id), after: null, delta: null, matched: null, name: readName(x.type, x.id),
      }}));
    }} catch (e) {{
      return {{ ok: false, sent: false, error: '读取写前库存失败: ' + String(e && e.message || e) }};
    }}
    let ci = 0;
    try {{
      ci = Number(A.ActUtil.getNewChangeSetId()) || 0;
    }} catch (e) {{ ci = 0; }}
    const payload = {{ pw: pw, ci: ci }};
    const result = await new Promise((resolve) => {{
      let done = false, sent = false;
      const finish = (v) => {{
        if (done) return;
        done = true;
        try {{ sock.removeEventListener(cmd, on); }} catch (e) {{}}
        clearTimeout(timer);
        resolve(v);
      }};
      const on = (e) => finish({{ ok: true, sent: sent, response: (e && e.params) ? e.params : e }});
      const timer = setTimeout(() => finish({{ ok: false, sent: sent, timeout: true, error: '等待口令回包超时' }}), timeoutMs);
      try {{
        sock.addEventListener(cmd, on);
        sent = true;
        sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, payload);
      }} catch (err) {{
        finish({{ ok: false, sent: sent, error: String(err && err.message || err) }});
      }}
    }});
    if (!result.ok && !(result.sent && result.timeout)) return result;
    // 服务端材料变化包与口令回包可能相邻到达：轮询库存至期望增量出现或 3 秒超时；超时也回读一次。
    const waitStart = Date.now();
    try {{
      do {{
        await sleep(150);
        for (const it of items) {{
          it.after = readQty(it.type, it.id);
          it.delta = it.after - it.before;
          it.matched = it.delta === it.expected;
        }}
      }} while (expect.length && !items.every((it) => it.matched) && Date.now() - waitStart < 3000);
      if (!expect.length) await sleep(650);
    }} catch (e) {{
      return {{ ok: false, sent: true, ci: ci, payload: payload, response: result.response, items: items,
               error: '读取写后库存失败: ' + String(e && e.message || e) }};
    }}
    let bonus = null;
    try {{
      const amt = SC.getService('AmountUpdateService');
      if (amt && typeof amt.getServerMaterialValue === 'function') {{
        const raw = amt.getServerMaterialValue(ci);
        if (raw && raw.length) bonus = raw.map((x) => String(x));
      }}
    }} catch (e) {{}}
    return {{ ok: true, sent: true, ci: ci, payload: payload, response: result.response, bonus: bonus, items: items }};
  }})().catch((e) => ({{ ok: false, sent: false, error: String(e && e.message || e) }}));
}})()"""


def summarize_preview(items: list[dict[str, Any]], code: str) -> str:
    lines = [f"秘密口令「{code}」只读预览（未发送领取请求）："]
    if not items:
        lines.append("未提供 --expect，仅确认口令接口所需 AQLib.ActUtil 可用；未校验口令有效性。")
        return "\n".join(lines)
    for it in items:
        label = material_label(it)
        cur = int(it.get("before") or 0)
        exp = int(it.get("expected") or 0)
        lines.append(f"  {label}：当前 {cur}，预期 +{exp} → {cur + exp}")
    lines.append("尚未校验口令是否有效或已领取；领取需显式 --apply --user-said <用户原话>。")
    return "\n".join(lines)


def summarize_success(raw: dict[str, Any]) -> str:
    lines = ["秘密口令领取成功（1008_20230113_spw_1，已收到服务端成功回包）："]
    items = raw.get("items") or []
    if items:
        for it in items:
            label = material_label(it)
            lines.append(
                f"  {label}：{int(it.get('before') or 0)} → {int(it.get('after') or 0)}"
                f"（实际 {int(it.get('delta') or 0):+d}，预期 +{int(it.get('expected') or 0)}）"
            )
    else:
        lines.append("未提供 --expect，未做库存增量校验。")
    bonus = raw.get("bonus")
    if bonus:
        lines.append("服务端变更集中材料：" + "；".join(str(x) for x in bonus))
    return "\n".join(lines)


def write_json(path: str, data: dict[str, Any]) -> None:
    WRITE_UTILS.atomic_write_json(path, data, indent=1)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="奥奇传说秘密口令（PV 福利口令）领取包装（默认只读）")
    ap.add_argument("--code", required=True, help="游戏内输入的秘密口令原文")
    ap.add_argument("--expect", help="期望奖励明细 type:id:num[,type:id:num...]；提供后写后回读库存增量校验")
    ap.add_argument("--apply", action="store_true", help="发送领取请求（必须同时提供 --user-said；默认不发）")
    ap.add_argument("--user-said", help="用户明确要求执行本次领取的原话")
    ap.add_argument("--cdp", help="已打开游戏的 Chrome CDP 地址，例如 http://127.0.0.1:9333")
    ap.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", help="Chromium 可执行文件路径")
    ap.add_argument("--wait-ms", type=int, default=10000, help="等待接口回包毫秒数（默认 10000）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}，必须放仓库外）")
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.wait_ms < 1:
        print("错误：--wait-ms 必须为正整数", file=sys.stderr)
        return 2
    try:
        out_path = WRITE_UTILS.assert_outside_repo(args.out, label="--out", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    try:
        code = normalize_code(args.code)
        expect = parse_expect(args.expect)
    except PasswordExchangeError as e:
        raise SystemExit(str(e))
    if args.apply and not str(args.user_said or "").strip():
        raise SystemExit("--apply 必须提供用户明确指令原话 --user-said")

    api = load_api_module()
    client = api.AQLibClient(
        cdp=args.cdp,
        headless=bool(args.headless),
        chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"),
        startup_timeout=60,
    )
    started = dt.datetime.now(dt.timezone.utc)
    timings: dict[str, float] = {}
    result: dict[str, Any] = {
        "ok": False,
        "readOnly": not args.apply,
        "command": CMD_EXCHANGE,
        "code": code,
        "expect": expect,
        "applied": False,
        "requestSent": False,
        "preview": None,
        "exchange": None,
        "verdict": None,
        "verify": None,
        "writeAttempted": 0,
        "writeOk": 0,
        "ambiguousWrite": 0,
        "ambiguousConfirmedWrite": 0,
        "verifiedByReadback": False,
        "errors": [],
    }
    try:
        t0 = time.time()
        client.connect()
        timings["connectSec"] = round(time.time() - t0, 2)
        with client:
            if not args.apply:
                t0 = time.time()
                raw = client.eval(build_materials_js(expect, args.wait_ms))
                timings["previewSec"] = round(time.time() - t0, 2)
                if not isinstance(raw, dict) or not raw.get("ok"):
                    raise PasswordExchangeError(
                        "只读预览失败："
                        + str(raw.get("error") if isinstance(raw, dict) else raw)
                    )
                result["preview"] = fill_item_names(raw.get("items") or [])
                result["ok"] = True
                result["summary"] = summarize_preview(result["preview"], code)
            else:
                t0 = time.time()
                raw = client.eval(build_exchange_js(code, expect, args.wait_ms))
                timings["exchangeSec"] = round(time.time() - t0, 2)
                result["exchange"] = raw
                if not isinstance(raw, dict):
                    raise PasswordExchangeError(f"{CMD_EXCHANGE} 返回格式错误")
                result["requestSent"] = bool(raw.get("sent"))
                if raw.get("sent"):
                    result["writeAttempted"] = 1
                if not raw.get("ok"):
                    if raw.get("sent"):
                        status = _classify_response(raw.get("response") if isinstance(raw.get("response"), dict) else {"__timeout": True})
                        if not status["ambiguous"]:
                            status = {"ok": False, "ambiguous": True, "kind": raw.get("kind") or "sent-unconfirmed"}
                        result["ambiguousWrite"] = 1 if status["ambiguous"] else 0
                        fill_item_names(raw.get("items") or [])
                        delta_check = _verify_items_delta(raw.get("items") or [], expect) if expect else {
                            "checked": False, "ok": False, "errors": ["未提供期望奖励，无法用库存回读确认"]}
                        if status["ambiguous"] and delta_check["ok"]:
                            result["applied"] = True
                            result["ok"] = True
                            result["verifiedByReadback"] = True
                            result["ambiguousConfirmedWrite"] = 1
                            result["verdict"] = {"ok": True, "status": "confirmed-by-readback", "errorCode": 1,
                                                 "message": "写回包不确定，但库存回读确认已到账"}
                            result["verify"] = delta_check
                            result["summary"] = summarize_success(raw)
                        else:
                            raise PasswordExchangeError(
                                "请求已发送但结果未确认，可能已领取；禁止自动重试，"
                                f"请先只读预览库存确认（{raw.get('error')}）"
                            )
                    raise PasswordExchangeError(f"{CMD_EXCHANGE} 写入失败：{raw.get('error')}")
                fill_item_names(raw.get("items") or [])
                verdict = classify_response(raw.get("response"))
                result["verdict"] = verdict
                result["writeOk"] = 1 if verdict.get("ok") else 0
                if verdict.get("ambiguous") or verdict.get("kind") in ("timeout", "dollar"):
                    result["ambiguousWrite"] = 1
                verify = verify_exchange_result(raw, expect)
                result["verify"] = verify
                if not verdict["ok"]:
                    result["errors"] = [f"{verdict['message']}（r={verdict['errorCode']}）"]
                    raise PasswordExchangeError(result["errors"][0])
                result["applied"] = True
                if not verify["ok"]:
                    result["errors"] = verify["errors"]
                    raise PasswordExchangeError("写后回读校验失败：" + "；".join(verify["errors"]))
                result["ok"] = True
                result["summary"] = summarize_success(raw)
    except PasswordExchangeError as e:
        result["errors"] = [str(e)]
    except Exception as e:
        result["errors"] = [f"unexpected: {e}"]
    result["userSaid"] = args.user_said
    result["schema"] = "aoqi-password-exchange/1"
    result["startedAt"] = started.strftime("%Y-%m-%dT%H:%M:%SZ")
    result["elapsedSec"] = round((dt.datetime.now(dt.timezone.utc) - started).total_seconds(), 1)
    timings["totalSec"] = result["elapsedSec"]
    result["timings"] = timings
    WRITE_UTILS.finalize_write_result(result, action="请先只读复核口令兑换结果")
    write_json(out_path, result)
    if result.get("ok"):
        print(result.get("summary") or "")
    else:
        print("失败：" + "；".join(result.get("errors") or []), file=sys.stderr)
    timing_text = " ".join(f"{k}={v}s" for k, v in timings.items())
    print(f"已写入 {out_path}（{result['elapsedSec']}s；{timing_text}）", file=sys.stderr)
    return 0 if result.get("ok") else 2


if __name__ == "__main__":
    raise SystemExit(main())