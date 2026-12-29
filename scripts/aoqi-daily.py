#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""每日签到与每日活跃奖励接口包装（SignGetPrize / TimelinessActExtension）。

协议来源：
- 常驻签到活动 SignGetPrize（ACT_ID=5784，CONFIGURE_KEY="signgetprize"）：
  ClientSA `1019_0 {ai:5784}` 读取签到天数 t、今日是否签到 hs、奖励领取状态 `b<serverIndex>.oo`；
  `1019_4 {ai:5784, name:"sign"}` 今日签到；
  `1019_1 {ai:5784, bi:<serverIndex>}` 领取固定奖励（当前仅第 11 天「万变红星*1」为固定奖励）；
  `1019_1 {ai:5784, bi:<serverIndex>, ch:<choice>}` 领取任选奖励（任选默认只标记 needsSelect，不自动领取）。
- 每日活跃/周活跃奖励（TimelinessActExtension，`DiamondTaskClient`）：
  `1008_20170623_dt_0` 读取 `av` 今日活跃、`wav` 本周活跃、`bi` 今日奖励领取状态、`wbi` 本周奖励领取状态；
  `1008_20170623_dt_1 {ci, bi}` 领取今日活跃档位奖励；
  `1008_20170623_dt_2 {ci, bi}` 领取本周活跃档位奖励；
  `ci` 使用 `AQLib.ActUtil.getNewChangeSetId()`。
  今日活跃阈值为 [10, 20, 30, 60, 100]，本周活跃阈值为 [150, 300, 600, 900, 1200]。

行为：
- 默认只读预览；任何写操作必须显式 `--apply --user-said <用户原话>`；
- `--op info`：只读汇总签到状态、每日/周活跃奖励可领与已领状态；
- `--op sign`：今日签到（已签或已满 11 天时阻断；写后回读 hs/t 校验）；
- `--op claim`：只领取固定奖励（当前签到第 11 天固定奖励 + 今日/本周活跃奖励）；
  任选签到奖励只列出 needsSelect，不发送 `ch`；写前校验、逐笔回读状态，任一失败立即停止且不重试；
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
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_aoqi_daily", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
REPO = os.path.realpath(os.path.join(HERE, ".."))
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-daily.json")

SIGN_EXT = "SignGetPrize"
SIGN_ACT_ID = 5784
SIGN_ALL_DAYS = 11
SIGN_CMD_INFO = "1019_0"
SIGN_CMD_BONUS = "1019_1"
SIGN_CMD_SIGN = "1019_4"
SIGN_REWARD_TYPES = {0: "fixed", 1: "fixed", 2: "select", 3: "select"}
# 官方 SignGetPrize PRIZE_CONFIG 的奖励档位与说明（与活动 JS 保持一致）。
SIGN_REWARDS = [
    {"day": 1, "serverIndex": 1, "type": 2, "desc": "指定A/S/SS精灵任选1只"},
    {"day": 2, "serverIndex": 2, "type": 2, "desc": "指定A/S/SS精灵神运极品"},
    {"day": 3, "serverIndex": 3, "type": 2, "desc": "指定A/S/SS精灵任选1只"},
    {"day": 4, "serverIndex": 4, "type": 2, "desc": "指定A/S/SS精灵神运极品"},
    {"day": 5, "serverIndex": 5, "type": 2, "desc": "指定A/S/SS精灵任选1只"},
    {"day": 6, "serverIndex": 6, "type": 2, "desc": "指定A/S/SS精灵神运极品"},
    {"day": 7, "serverIndex": 7, "type": 2, "desc": "指定A/S/SS精灵任选1只"},
    {"day": 8, "serverIndex": 8, "type": 2, "desc": "指定A/S/SS精灵神运极品"},
    {"day": 9, "serverIndex": 9, "type": 2, "desc": "指定A/S/SS精灵任选1只"},
    {"day": 10, "serverIndex": 10, "type": 2, "desc": "指定A/S/SS精灵神运极品"},
    {"day": 11, "serverIndex": 11, "type": 1, "desc": "万变红星*1"},
]

DAILY_EXT = "TimelinessActExtension"
DAILY_CMD_INFO = "1008_20170623_dt_0"
DAILY_CMD_DAY = "1008_20170623_dt_1"
DAILY_CMD_WEEK = "1008_20170623_dt_2"
DAILY_DAY_THRESHOLDS = [10, 20, 30, 60, 100]
DAILY_WEEK_THRESHOLDS = [150, 300, 600, 900, 1200]
DAILY_ERRORS = {
    -4: "已经获得了这个奖励",
    -2: "参数有误",
    -3: "活跃值不够",
    -12345: "今天有点疲劳，明天再来领取",
}


def load_api_module() -> Any:
    path = os.path.join(HERE, "aoqi-api.py")
    spec = importlib.util.spec_from_file_location("aoqi_api_for_daily", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def build_read_js(wait_ms: int = 8000) -> str:
    return f"""(() => new Promise((resolve) => {{
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) {{ resolve({{ __error: 'SocketClient 未就绪' }}); return; }}
  const waitMs = {max(1000, int(wait_ms))};
  function xt(cmd, payload) {{
    return new Promise((res) => {{
      let done = false;
      const finish = (v) => {{
        if (done) return;
        done = true;
        try {{ sock.removeEventListener(cmd, on); }} catch (e) {{}}
        clearTimeout(timer);
        res(v);
      }};
      const on = (e) => finish((e && e.params) ? e.params : (e || {{}}));
      const timer = setTimeout(() => finish({{ __timeout: true }}), waitMs);
      try {{
        sock.addEventListener(cmd, on);
        const ext = A.ExtMap && typeof A.ExtMap.getExtNameFromCmd === 'function'
          ? A.ExtMap.getExtNameFromCmd(cmd) : '';
        if (!ext) {{ finish({{ __error: '无法解析扩展名: ' + cmd }}); return; }}
        sock.sendXtMessage(ext, cmd, payload || {{}});
      }} catch (err) {{ finish({{ __error: String((err && err.message) || err) }}); }}
    }});
  }}
  (async () => {{
    const sign = await xt('{SIGN_CMD_INFO}', {{ ai: {SIGN_ACT_ID} }});
    const daily = await xt('{DAILY_CMD_INFO}', {{}});
    resolve({{ ok: true, sign: sign, daily: daily }});
  }})();
}}))()"""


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


def _as_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except Exception:
        return None


def normalize_sign_state(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise RuntimeError(f"签到查询回包不是对象：{raw!r}")
    if raw.get("__timeout"):
        raise RuntimeError("签到查询 1019_0 超时")
    if raw.get("__error"):
        raise RuntimeError(f"签到查询 1019_0 失败：{raw['__error']}")
    if raw.get("$") is not None:
        raise RuntimeError(f"签到查询 1019_0 服务端异常：$={raw['$']}")
    if raw.get("r") not in (None, 0, 1, "0", "1", ""):
        raise RuntimeError(f"签到查询 1019_0 返回失败：r={raw.get('r')}")
    sign_days = _as_int(raw.get("t"))
    today_signed = _as_bool(raw.get("hs"))
    if sign_days is None or today_signed is None:
        raise RuntimeError(f"签到状态缺少 t/hs：{raw!r}")
    prizes = []
    for rule in SIGN_REWARDS:
        si = int(rule["serverIndex"])
        slot = raw.get(f"b{si}")
        claimed = None
        if isinstance(slot, dict):
            claimed = _as_bool(slot.get("oo"))
        kind = SIGN_REWARD_TYPES.get(int(rule["type"]), "fixed")
        prize = {
            "day": int(rule["day"]),
            "serverIndex": si,
            "type": int(rule["type"]),
            "kind": kind,
            "desc": rule["desc"],
            "claimed": claimed,
            "eligible": sign_days >= int(rule["day"]),
        }
        prize["claimableFixed"] = bool(prize["eligible"] and kind == "fixed" and claimed is False)
        prize["needsSelect"] = bool(prize["eligible"] and kind == "select" and claimed is False)
        prizes.append(prize)
    return {
        "signDays": sign_days,
        "allSignDays": SIGN_ALL_DAYS,
        "todaySigned": bool(today_signed),
        "prizes": prizes,
        "claimableFixed": [p for p in prizes if p["claimableFixed"]],
        "needsSelect": [p for p in prizes if p["needsSelect"]],
        "unknownFixed": [p["serverIndex"] for p in prizes
                         if p["eligible"] and p["kind"] == "fixed" and p["claimed"] is None],
    }


def normalize_daily_state(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise RuntimeError(f"每日活跃查询回包不是对象：{raw!r}")
    if raw.get("__timeout"):
        raise RuntimeError("每日活跃查询 1008_20170623_dt_0 超时")
    if raw.get("__error"):
        raise RuntimeError(f"每日活跃查询失败：{raw['__error']}")
    if raw.get("$") is not None:
        raise RuntimeError(f"每日活跃查询服务端异常：$={raw['$']}")
    if raw.get("r") not in (None, 0, 1, "0", "1", ""):
        raise RuntimeError(f"每日活跃查询返回失败：r={raw.get('r')}")
    day_active = _as_int(raw.get("av"))
    week_active = _as_int(raw.get("wav"))
    if day_active is None or week_active is None:
        raise RuntimeError(f"每日活跃状态缺少 av/wav：{raw!r}")
    bi = raw.get("bi")
    wbi = raw.get("wbi")
    if not isinstance(bi, list) or not isinstance(wbi, list):
        raise RuntimeError("每日活跃状态缺少 bi/wbi 数组")

    def parse_prizes(states: list[Any], thresholds: list[int], prefix: str) -> list[dict[str, Any]]:
        out = []
        for idx, threshold in enumerate(thresholds):
            claimed = bool(states[idx]) if idx < len(states) else False
            out.append({
                "index": idx,
                "threshold": int(threshold),
                "claimed": claimed,
                "eligible": (day_active if prefix == "day" else week_active) >= int(threshold),
                "claimable": bool(
                    not claimed and (day_active if prefix == "day" else week_active) >= int(threshold)
                ),
            })
        return out

    day_prizes = parse_prizes(bi, DAILY_DAY_THRESHOLDS, "day")
    week_prizes = parse_prizes(wbi, DAILY_WEEK_THRESHOLDS, "week")
    return {
        "dayActiveValue": day_active,
        "weekActiveValue": week_active,
        "dayPrizes": day_prizes,
        "weekPrizes": week_prizes,
        "claimableDay": [p for p in day_prizes if p["claimable"]],
        "claimableWeek": [p for p in week_prizes if p["claimable"]],
    }


def normalize_state(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict) or not raw.get("ok"):
        error = raw.get("error") if isinstance(raw, dict) else None
        raise RuntimeError(f"读取每日/签到状态失败：{error or raw!r}")
    return {
        "sign": normalize_sign_state(raw.get("sign")),
        "daily": normalize_daily_state(raw.get("daily")),
    }


def summarize_state(state: dict[str, Any]) -> dict[str, Any]:
    sign = state["sign"]
    daily = state["daily"]
    return {
        "sign": {
            "signDays": sign["signDays"],
            "allSignDays": sign["allSignDays"],
            "todaySigned": sign["todaySigned"],
            "claimableFixed": sign["claimableFixed"],
            "needsSelect": sign["needsSelect"],
            "unknownFixed": sign["unknownFixed"],
            "prizes": sign["prizes"],
        },
        "daily": {
            "dayActiveValue": daily["dayActiveValue"],
            "weekActiveValue": daily["weekActiveValue"],
            "claimableDay": daily["claimableDay"],
            "claimableWeek": daily["claimableWeek"],
            "dayPrizes": daily["dayPrizes"],
            "weekPrizes": daily["weekPrizes"],
        },
    }


def make_sign_plan(sign_state: dict[str, Any]) -> dict[str, Any]:
    plan: dict[str, Any] = {
        "op": "sign",
        "allowed": False,
        "blockedReasons": [],
        "request": None,
        "needsWrite": False,
        "signDaysBefore": sign_state.get("signDays"),
        "todaySignedBefore": sign_state.get("todaySigned"),
    }
    if sign_state.get("todaySigned") is True:
        plan["blockedReasons"].append("今日已签到，无需重复签到")
    elif int(sign_state.get("signDays") or 0) >= SIGN_ALL_DAYS:
        plan["blockedReasons"].append(f"签到天数已达 {SIGN_ALL_DAYS} 天，无需继续签到")
    else:
        plan["request"] = {
            "type": "xt", "ext": SIGN_EXT, "cmd": SIGN_CMD_SIGN,
            "payload": {"ai": SIGN_ACT_ID, "name": "sign"}, "withCi": False,
        }
        plan["needsWrite"] = True
        plan["allowed"] = True
    return plan


def make_claim_plan(sign_state: dict[str, Any], daily_state: dict[str, Any]) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    blocked: list[str] = []
    if sign_state.get("unknownFixed"):
        blocked.append(
            "签到固定奖励领取状态无法确认（缺少 bX.oo）：serverIndex="
            + ",".join(str(x) for x in sign_state["unknownFixed"])
        )
    for prize in daily_state.get("claimableDay") or []:
        items.append({
            "kind": "dailyDay",
            "label": f"今日活跃 {prize['threshold']} 档（index {prize['index']}）",
            "index": int(prize["index"]),
            "threshold": int(prize["threshold"]),
            "request": {
                "type": "xt", "ext": DAILY_EXT, "cmd": DAILY_CMD_DAY,
                "payload": {"bi": int(prize["index"])}, "withCi": True,
            },
        })
    for prize in daily_state.get("claimableWeek") or []:
        items.append({
            "kind": "dailyWeek",
            "label": f"本周活跃 {prize['threshold']} 档（index {prize['index']}）",
            "index": int(prize["index"]),
            "threshold": int(prize["threshold"]),
            "request": {
                "type": "xt", "ext": DAILY_EXT, "cmd": DAILY_CMD_WEEK,
                "payload": {"bi": int(prize["index"])}, "withCi": True,
            },
        })
    for prize in sign_state.get("claimableFixed") or []:
        items.append({
            "kind": "signFixed",
            "label": f"签到第 {prize['day']} 天 {prize['desc']}（bi {prize['serverIndex']}）",
            "index": int(prize["serverIndex"]),
            "day": int(prize["day"]),
            "request": {
                "type": "xt", "ext": SIGN_EXT, "cmd": SIGN_CMD_BONUS,
                "payload": {"ai": SIGN_ACT_ID, "bi": int(prize["serverIndex"])}, "withCi": False,
            },
        })
    pending_select = list(sign_state.get("needsSelect") or [])
    return {
        "op": "claim",
        "allowed": not blocked,
        "blockedReasons": blocked,
        "items": items,
        "needsWrite": bool(items) and not blocked,
        "pendingSelect": [
            {"day": p["day"], "serverIndex": p["serverIndex"], "desc": p["desc"], "kind": "select"}
            for p in pending_select
        ],
        "needsSignToday": not bool(sign_state.get("todaySigned")),
    }


def make_plan(op: str, state: dict[str, Any]) -> dict[str, Any]:
    if op == "info":
        return {"op": "info", "allowed": True, "blockedReasons": [], "needsWrite": False}
    if op == "sign":
        return make_sign_plan(state["sign"])
    if op == "claim":
        return make_claim_plan(state["sign"], state["daily"])
    raise ValueError(f"未知 op：{op}")


def _classify_response(resp: Any, strict_one: bool = False) -> dict[str, Any]:
    # 非 strict 写命令历史兼容 r=0/空串/缺失 r；strict 仅认可 r=1。
    return WRITE_UTILS.classify_write_resp(
        resp, require_r=strict_one, allow_r_zero=not strict_one,
    )


def _response_error(resp: Any, strict_one: bool = False) -> str | None:
    status = _classify_response(resp, strict_one=strict_one)
    if status["ok"]:
        return None

    def _r_text(r: Any) -> str:
        try:
            code = int(r)
        except Exception:
            return f"服务器返回失败 r={r!r}"
        return DAILY_ERRORS.get(code, f"服务器返回失败 r={code}")

    return WRITE_UTILS.write_resp_error_text(
        resp, status, empty_text="回包不是对象", timeout_text="等待服务器回包超时",
        dollar_prefix="服务端异常", missing_r_text="服务器返回失败 r=None", r_formatter=_r_text,
    )


def verify_sign_write(state: dict[str, Any], op: str, before: dict[str, Any]) -> tuple[bool, str | None]:
    if op == "sign":
        if not state["sign"].get("todaySigned"):
            return False, "回读 hs 仍为 false，未确认今日签到成功"
        if int(state["sign"].get("signDays") or 0) <= int(before["sign"].get("signDays") or 0):
            return False, "回读签到天数 t 未增加，未确认签到成功"
        return True, None
    return True, None


def verify_claim_item(state: dict[str, Any], item: dict[str, Any]) -> tuple[bool, str | None]:
    kind = item["kind"]
    idx = int(item["index"])
    if kind == "dailyDay":
        for prize in state["daily"]["dayPrizes"]:
            if int(prize["index"]) == idx:
                return bool(prize["claimed"]), (None if prize["claimed"] else "回读今日活跃领取状态仍为未领")
        return False, f"回读缺少今日活跃档位 index={idx}"
    if kind == "dailyWeek":
        for prize in state["daily"]["weekPrizes"]:
            if int(prize["index"]) == idx:
                return bool(prize["claimed"]), (None if prize["claimed"] else "回读本周活跃领取状态仍为未领")
        return False, f"回读缺少本周活跃档位 index={idx}"
    if kind == "signFixed":
        for prize in state["sign"]["prizes"]:
            if int(prize["serverIndex"]) == idx:
                return bool(prize["claimed"]), (None if prize["claimed"] is True else "回读签到奖励领取状态仍为未领")
        return False, f"回读缺少签到奖励 serverIndex={idx}"
    return False, f"未知领取项类型：{kind}"


def item_still_claimable(state: dict[str, Any], item: dict[str, Any]) -> bool:
    kind = item["kind"]
    idx = int(item["index"])
    if kind == "dailyDay":
        return any(int(p["index"]) == idx and p["claimable"] for p in state["daily"]["dayPrizes"])
    if kind == "dailyWeek":
        return any(int(p["index"]) == idx and p["claimable"] for p in state["daily"]["weekPrizes"])
    if kind == "signFixed":
        return any(int(p["serverIndex"]) == idx and p["claimableFixed"] for p in state["sign"]["prizes"])
    return False


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="每日签到与每日活跃奖励接口包装（只读预览；写操作须 --apply --user-said）")
    ap.add_argument("--op", choices=["info", "sign", "claim"], default="info", help="info / sign / claim")
    ap.add_argument("--apply", action="store_true", help="发送写命令（必须同时提供 --user-said）")
    ap.add_argument("--user-said", help="用户明确要求执行该写操作的原话")
    ap.add_argument("--cdp", help="已打开游戏的 Chrome CDP 地址，例如 http://127.0.0.1:9333")
    ap.add_argument("--headless", action="store_true", help="使用无头 Chromium 新开会话")
    ap.add_argument("--chromium", help="Chromium 可执行文件路径")
    ap.add_argument("--wait-ms", type=int, default=8000, help="等待接口回包毫秒数（默认 8000）")
    ap.add_argument("--throttle-ms", type=int, default=1000, help="相邻写请求间隔毫秒数（默认 1000）")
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
        "schema": "aoqi-daily/1",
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
                req["ext"], req["cmd"], req.get("payload") or {},
                args.wait_ms, bool(req.get("withCi")),
            ))
            timings["writeSec"] = round(timings.get("writeSec", 0.0) + time.time() - t1, 2)
            return resp

        state = read_state()
        result["stateBefore"] = summarize_state(state)
        plan = make_plan(args.op, state)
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
                "items": len(plan.get("items") or []),
                "pendingSelect": plan.get("pendingSelect") or [],
            }
        elif not plan.get("allowed"):
            result["ok"] = True
            result["blocked"] = True
            result["summary"] = {"blockedReasons": plan.get("blockedReasons") or []}
        elif args.op == "sign":
            req = plan["request"]
            resp = send_xt(req)
            result["writes"].append({"request": req, "response": resp})
            result["writeAttempted"] += 1
            status = _classify_response(resp)
            if status["ok"]:
                result["writeOk"] += 1
            elif status["ambiguous"]:
                result["ambiguousWrite"] += 1
            err = _response_error(resp)
            if err and not status["ambiguous"]:
                result["errors"].append(f"签到失败：{err}")
                result["ok"] = False
            else:
                time.sleep(max(0, args.throttle_ms) / 1000.0)
                state_after = read_state()
                result["stateAfter"] = summarize_state(state_after)
                verified, verr = verify_sign_write(state_after, "sign", state)
                result["verified"] = verified
                if not verified:
                    msg = verr or "签到回读校验失败"
                    if status["ambiguous"]:
                        msg = f"写响应不确定且{msg}"
                    result["errors"].append(msg)
                    result["ok"] = False
                else:
                    result["applied"] = True
                    result["summary"] = result["stateAfter"]
                    result["ok"] = True
                    if status["ambiguous"]:
                        result["verifiedByReadback"] = True
                        result["ambiguousConfirmedWrite"] += 1
        else:  # claim --apply
            items = list(plan.get("items") or [])
            if not items:
                result["ok"] = True
                result["summary"] = {
                    "appliedCount": 0,
                    "pendingSelect": plan.get("pendingSelect") or [],
                    "needsSignToday": plan.get("needsSignToday"),
                    "message": "当前没有可自动领取的固定奖励",
                }
            else:
                current = state
                all_verified = True
                applied_count = 0
                for item in items:
                    # 写前重新读取并校验；若前一笔已顺带领取则跳过，避免重复写。
                    current = read_state()
                    if not item_still_claimable(current, item):
                        result["writes"].append({
                            "kind": item["kind"], "index": item["index"], "label": item["label"],
                            "skipped": True, "reason": "写前重读已不可领取或已领取",
                        })
                        continue
                    req = item["request"]
                    resp = send_xt(req)
                    result["writes"].append({
                        "kind": item["kind"], "index": item["index"], "label": item["label"],
                        "request": req, "response": resp,
                    })
                    strict_one = item["kind"] in ("dailyDay", "dailyWeek")
                    result["writeAttempted"] += 1
                    status = _classify_response(resp, strict_one=strict_one)
                    if status["ok"]:
                        result["writeOk"] += 1
                    elif status["ambiguous"]:
                        result["ambiguousWrite"] += 1
                    err = _response_error(resp, strict_one=strict_one)
                    if err and not status["ambiguous"]:
                        result["errors"].append(f"{item['label']} 领取失败：{err}")
                        all_verified = False
                        break
                    time.sleep(max(0, args.throttle_ms) / 1000.0)
                    current = read_state()
                    verified, verr = verify_claim_item(current, item)
                    if not verified:
                        prefix = "写响应不确定且" if status["ambiguous"] else ""
                        result["errors"].append(
                            f"{item['label']} {prefix}回读校验失败：{verr or '未知原因'}"
                        )
                        all_verified = False
                        break
                    applied_count += 1
                    if status["ambiguous"]:
                        result["verifiedByReadback"] = True
                        result["ambiguousConfirmedWrite"] += 1
                        result["writes"][-1]["verifiedByReadback"] = True
                result["stateAfter"] = summarize_state(current)
                result["verified"] = all_verified
                result["applied"] = applied_count > 0
                result["summary"] = {
                    "appliedCount": applied_count,
                    "pendingSelect": plan.get("pendingSelect") or [],
                    "needsSignToday": plan.get("needsSignToday"),
                }
                result["ok"] = all_verified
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
        s = result["summary"]
        sign, daily = s["sign"], s["daily"]
        print(f"签到：{sign['signDays']}/{sign['allSignDays']} 天，今日已签={sign['todaySigned']}，"
              f"固定可领={len(sign['claimableFixed'])}，任选待选={len(sign['needsSelect'])}")
        print(f"每日活跃：今日 {daily['dayActiveValue']}（可领 {len(daily['claimableDay'])} 档），"
              f"本周 {daily['weekActiveValue']}（可领 {len(daily['claimableWeek'])} 档）")
    elif result.get("blocked"):
        print(f"{args.op} 预览：阻断")
        for reason in (result["plan"].get("blockedReasons") or []):
            print(f"  - {reason}")
    elif args.op == "sign" and not args.apply:
        print("签到预览：允许签到（需 --apply --user-said）" if result["plan"].get("allowed") else "签到预览：阻断")
    elif args.op == "claim" and not args.apply:
        plan = result["plan"]
        print(f"领取预览：固定可领 {len(plan.get('items') or [])} 项，任选待选 {len(plan.get('pendingSelect') or [])} 项"
              + ("" if plan.get("allowed") else "（阻断）"))
        for item in plan.get("items") or []:
            print(f"  - {item['label']}")
        for reason in plan.get("blockedReasons") or []:
            print(f"  - 阻断：{reason}")
    elif args.apply:
        print(f"{args.op}：{'成功' if result.get('ok') else '失败'} verified={result.get('verified')} "
              f"applied={result.get('applied')}")
        summary = result.get("summary") or {}
        if summary.get("appliedCount") is not None:
            print(f"  已领取 {summary.get('appliedCount')} 项，任选待处理 {len(summary.get('pendingSelect') or [])} 项")
        for err in result.get("errors") or []:
            print(f"  - {err}")
    for err in result.get("errors") or []:
        print(f"错误：{err}", file=sys.stderr)
    print(f"结果：{out_path}")
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())