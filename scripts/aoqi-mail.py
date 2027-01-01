#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""邮件/离线附件接口包装（MailBoxExtension）。

协议来源（H5 客户端 mailbox/MailBoxClient、MailBoxDataInstance、MailBoxPanel、ReadLetterPanel）：
- `62_2 {}`：读取全部邮件，回包 `al` 数组，条目字段：
  `li` 邮件 id、`sn` 发件人、`tt` 标题、`ct` 正文、`st` 时间、`rd` 是否已读、
  `gt` 是否已领取附件、`gf` 附件奖励串（`type:id:num#...`，`?` 后为已拥有奖励补偿，`_` 分隔补偿组）。
- `62_4 {li}`：标记单封邮件已读。
- `62_5 {li, ci}`：领取单封邮件附件；`ci` 为 AmountUpdateService 变更集 key。
- `62_6 {lis:"id1,id2", ci}`：批量领取附件，客户端单次最多 100 封；回包 `lis` 为实际领取的邮件 id 列表，
  `ra=false` 表示仅领取了未达物品上限的邮件；错误码 10 无可领奖励、11 不可再次一键领取、13/14/15 物品超上限、17 昵称卡超限；
  `$="1-1000"` 表示当天受限不可领取。
- `62_3 {lis:"id1,id2"}`：批量删除邮件，客户端单次最多 40 封；只允许已读且无未领取附件的邮件。

行为：
- 默认只读；任何写操作必须显式 `--apply --user-said <用户原话>`；
- `--op info`：只读列出邮件、附件明细与可领取/可删除统计；
- `--op claim`：只读预览或领取附件（默认全部可领取邮件，可用 `--mail-ids` 限定），
  写前重读并重新规划，分批 `62_6`，写后回读 `gt=true`；任选/未知状态/解析不出的附件直接阻断；失败即停不重试；
- `--op read`：标记已读（默认全部未读，可用 `--mail-ids` 限定），写后回读 `rd=true`；
- `--op delete`：删除已读且无未领取附件的邮件（默认全部可删，可用 `--mail-ids` 限定），写后回读邮件消失；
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
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_aoqi_mail", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
REPO = os.path.realpath(os.path.join(HERE, ".."))
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-mail.json")

MAIL_EXT = "MailBoxExtension"
CMD_LIST = "62_2"
CMD_DELETE = "62_3"
CMD_READ = "62_4"
CMD_CLAIM = "62_5"
CMD_CLAIM_MULTI = "62_6"
CLAIM_BATCH_MAX = 100
DELETE_BATCH_MAX = 40
MAIL_ERRORS = {
    10: "没有奖励可以领取",
    11: "不可再次一键领取邮件",
    13: "领取失败：物品超过最大拥有量",
    14: "领取失败：物品超过最大拥有量",
    15: "领取失败：物品超过最大拥有量",
    17: "领取失败：昵称卡数量超限，无法自动领取",
    -4: "已经获得了这个奖励",
    -2: "参数有误",
}


def load_api_module() -> Any:
    path = os.path.join(HERE, "aoqi-api.py")
    spec = importlib.util.spec_from_file_location("aoqi_api_for_mail", path)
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
          ? A.ExtMap.getExtNameFromCmd(cmd) : '{MAIL_EXT}';
        sock.sendXtMessage(ext, cmd, payload || {{}});
      }} catch (err) {{ finish({{ __error: String((err && err.message) || err) }}); }}
    }});
  }}
  xt('{CMD_LIST}', {{}}).then((mail) => resolve({{ ok: true, mail: mail }}));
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


def _parse_token(token: str) -> dict[str, Any] | None:
    parts = str(token).strip().split(":")
    if len(parts) < 3:
        return None
    nums = []
    for raw in parts[:3]:
        try:
            nums.append(int(raw))
        except Exception:
            return None
    return {"type": nums[0], "id": nums[1], "num": nums[2], "raw": str(token).strip()}


def parse_gift(raw: Any) -> dict[str, Any]:
    """解析 `gf` 奖励串；`?` 后为主奖励已拥有时的补偿组，`_` 分隔补偿项。"""
    text = "" if raw is None else str(raw).strip()
    items: list[dict[str, Any]] = []
    unparsed: list[str] = []
    if not text:
        return {"raw": "", "items": [], "unparsed": []}
    for seg in text.split("#"):
        seg = seg.strip()
        if not seg:
            continue
        if "?" in seg:
            main, comp = seg.split("?", 1)
        else:
            main, comp = seg, ""
        parsed_main = _parse_token(main)
        if parsed_main is None:
            unparsed.append(main)
        else:
            items.append(parsed_main)
        if comp:
            for sub in comp.split("_"):
                parsed_comp = _parse_token(sub)
                if parsed_comp is None:
                    unparsed.append(sub)
                else:
                    parsed_comp = dict(parsed_comp)
                    parsed_comp["compensation"] = True
                    items.append(parsed_comp)
    return {"raw": text, "items": items, "unparsed": unparsed}


def normalize_mail(item: Any) -> dict[str, Any]:
    if not isinstance(item, dict):
        raise RuntimeError(f"邮件条目不是对象：{item!r}")
    letter_id = _as_int(item.get("li"))
    if letter_id is None:
        raise RuntimeError(f"邮件缺少 li：{item!r}")
    gift = parse_gift(item.get("gf"))
    read = _as_bool(item.get("rd"))
    gotten = _as_bool(item.get("gt"))
    has_gift = bool(gift["raw"])
    unclaimed = bool(has_gift and gotten is not True)
    return {
        "letterId": letter_id,
        "sender": str(item.get("sn") or ""),
        "title": str(item.get("tt") or ""),
        "content": str(item.get("ct") or ""),
        "sendTime": item.get("st"),
        "read": read,
        "gotten": gotten,
        "hasGift": has_gift,
        "gift": gift["raw"],
        "giftItems": gift["items"],
        "giftUnparsed": gift["unparsed"],
        "hasUnclaimedGift": unclaimed,
        "claimable": bool(has_gift and gotten is False and not gift["unparsed"]),
        "deletable": bool(read is True and not unclaimed),
        "statusUnknown": bool(read is None or (has_gift and gotten is None)),
    }


def normalize_mail_state(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise RuntimeError(f"邮件查询回包不是对象：{raw!r}")
    if raw.get("__timeout"):
        raise RuntimeError("邮件查询 62_2 超时")
    if raw.get("__error"):
        raise RuntimeError(f"邮件查询 62_2 失败：{raw['__error']}")
    if raw.get("$") is not None and not WRITE_UTILS.is_nonfatal_dollar(raw.get("$")):
        raise RuntimeError(f"邮件查询 62_2 服务端异常：$={raw['$']}")
    if raw.get("r") not in (None, 0, 1, "0", "1", ""):
        raise RuntimeError(f"邮件查询 62_2 返回失败：r={raw.get('r')}")
    al = raw.get("al")
    if al is None:
        al = []
    if not isinstance(al, list):
        raise RuntimeError(f"邮件列表 al 不是数组：{type(al).__name__}")
    mails = [normalize_mail(x) for x in al]
    return {
        "mails": mails,
        "count": len(mails),
        "unreadCount": sum(1 for m in mails if m["read"] is False),
        "readUnknownCount": sum(1 for m in mails if m["read"] is None),
        "claimableCount": sum(1 for m in mails if m["claimable"]),
        "unclaimedGiftCount": sum(1 for m in mails if m["hasUnclaimedGift"]),
        "unknownStateCount": sum(1 for m in mails if m["statusUnknown"]),
        "deletableCount": sum(1 for m in mails if m["deletable"]),
    }


def normalize_state(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict) or not raw.get("ok"):
        error = raw.get("error") if isinstance(raw, dict) else None
        raise RuntimeError(f"读取邮件状态失败：{error or raw!r}")
    return normalize_mail_state(raw.get("mail"))


def summarize_state(state: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in state.items() if k != "mails"} | {"mails": state["mails"]}


def parse_mail_ids(text: str | None) -> tuple[list[int] | None, str | None]:
    if text is None or str(text).strip() == "":
        return None, None
    ids: list[int] = []
    seen: set[int] = set()
    for part in str(text).split(","):
        part = part.strip()
        if not part:
            continue
        try:
            value = int(part)
        except Exception:
            return None, f"--mail-ids 含非法编号：{part}"
        if value <= 0:
            return None, f"--mail-ids 编号必须为正整数：{value}"
        if value not in seen:
            seen.add(value)
            ids.append(value)
    if not ids:
        return None, "--mail-ids 为空"
    return ids, None


def _mail_by_id(state: dict[str, Any], letter_id: int) -> dict[str, Any] | None:
    for mail in state.get("mails") or []:
        if int(mail["letterId"]) == int(letter_id):
            return mail
    return None


def _chunks(items: list[Any], size: int) -> list[list[Any]]:
    return [items[i:i + size] for i in range(0, len(items), size)]


def make_claim_plan(state: dict[str, Any], mail_ids: list[int] | None = None) -> dict[str, Any]:
    blocked: list[str] = []
    targets: list[dict[str, Any]] = []
    mails = state.get("mails") or []
    if mail_ids is not None:
        for letter_id in mail_ids:
            mail = _mail_by_id(state, letter_id)
            if mail is None:
                blocked.append(f"找不到邮件 li={letter_id}")
                continue
            if not mail["hasGift"]:
                blocked.append(f"邮件 li={letter_id} 没有附件")
                continue
            if mail["gotten"] is None:
                blocked.append(f"邮件 li={letter_id} 附件领取状态未知")
                continue
            if mail["gotten"] is True:
                blocked.append(f"邮件 li={letter_id} 附件已领取")
                continue
            if mail["giftUnparsed"]:
                blocked.append(
                    f"邮件 li={letter_id} 附件格式无法解析：" + ",".join(mail["giftUnparsed"])
                )
                continue
            targets.append(mail)
    else:
        unknown = [m["letterId"] for m in mails
                   if m["hasGift"] and m["gotten"] is None]
        if unknown:
            blocked.append("以下邮件附件领取状态未知，无法确认：" + ",".join(str(x) for x in unknown))
        unparsed = [m["letterId"] for m in mails
                    if m["hasGift"] and m["gotten"] is False and m["giftUnparsed"]]
        if unparsed:
            blocked.append("以下邮件附件格式无法解析：" + ",".join(str(x) for x in unparsed))
        targets = [m for m in mails if m["claimable"]]
    if not targets and not blocked:
        blocked.append("没有可领取附件的邮件")
    chunks = [
        {
            "mailIds": [int(m["letterId"]) for m in chunk],
            "titles": [m["title"] for m in chunk],
            "payload": {"lis": ",".join(str(m["letterId"]) for m in chunk)},
            "withCi": True,
        }
        for chunk in _chunks(targets, CLAIM_BATCH_MAX)
    ]
    return {
        "op": "claim",
        "allowed": not blocked,
        "blockedReasons": blocked,
        "needsWrite": bool(chunks) and not blocked,
        "targets": [
            {
                "letterId": m["letterId"], "title": m["title"], "sender": m["sender"],
                "gift": m["gift"], "giftItems": m["giftItems"],
            }
            for m in targets
        ],
        "chunks": chunks,
    }


def make_read_plan(state: dict[str, Any], mail_ids: list[int] | None = None) -> dict[str, Any]:
    blocked: list[str] = []
    targets: list[dict[str, Any]] = []
    mails = state.get("mails") or []
    if mail_ids is not None:
        for letter_id in mail_ids:
            mail = _mail_by_id(state, letter_id)
            if mail is None:
                blocked.append(f"找不到邮件 li={letter_id}")
                continue
            if mail["read"] is None:
                blocked.append(f"邮件 li={letter_id} 已读状态未知")
                continue
            if mail["read"] is True:
                blocked.append(f"邮件 li={letter_id} 已读")
                continue
            targets.append(mail)
    else:
        unknown = [m["letterId"] for m in mails if m["read"] is None]
        if unknown:
            blocked.append("以下邮件已读状态未知，无法确认：" + ",".join(str(x) for x in unknown))
        targets = [m for m in mails if m["read"] is False]
    if not targets and not blocked:
        blocked.append("没有未读邮件")
    items = [
        {
            "letterId": m["letterId"],
            "title": m["title"],
            "request": {
                "type": "xt", "ext": MAIL_EXT, "cmd": CMD_READ,
                "payload": {"li": int(m["letterId"])}, "withCi": False,
            },
        }
        for m in targets
    ]
    return {
        "op": "read",
        "allowed": not blocked,
        "blockedReasons": blocked,
        "needsWrite": bool(items) and not blocked,
        "items": items,
    }


def make_delete_plan(state: dict[str, Any], mail_ids: list[int] | None = None) -> dict[str, Any]:
    blocked: list[str] = []
    targets: list[dict[str, Any]] = []
    mails = state.get("mails") or []
    if mail_ids is not None:
        for letter_id in mail_ids:
            mail = _mail_by_id(state, letter_id)
            if mail is None:
                blocked.append(f"找不到邮件 li={letter_id}")
                continue
            if mail["read"] is None or mail["read"] is False:
                blocked.append(f"邮件 li={letter_id} 未读，禁止删除")
                continue
            if mail["hasUnclaimedGift"] or (mail["hasGift"] and mail["gotten"] is None):
                blocked.append(f"邮件 li={letter_id} 含未领取附件，禁止删除")
                continue
            targets.append(mail)
    else:
        targets = [m for m in mails if m["deletable"]]
    if not targets and not blocked:
        blocked.append("没有可删除的邮件（仅可删除已读且附件已领或无附件的邮件）")
    chunks = [
        {
            "mailIds": [int(m["letterId"]) for m in chunk],
            "payload": {"lis": ",".join(str(m["letterId"]) for m in chunk)},
        }
        for chunk in _chunks(targets, DELETE_BATCH_MAX)
    ]
    return {
        "op": "delete",
        "allowed": not blocked,
        "blockedReasons": blocked,
        "needsWrite": bool(chunks) and not blocked,
        "targets": [{"letterId": m["letterId"], "title": m["title"]} for m in targets],
        "chunks": chunks,
    }


def make_plan(op: str, state: dict[str, Any], mail_ids: list[int] | None = None) -> dict[str, Any]:
    if op == "info":
        return {"op": "info", "allowed": True, "blockedReasons": [], "needsWrite": False}
    if op == "claim":
        return make_claim_plan(state, mail_ids)
    if op == "read":
        return make_read_plan(state, mail_ids)
    if op == "delete":
        return make_delete_plan(state, mail_ids)
    raise ValueError(f"未知 op：{op}")


def _classify_response(resp: Any, mode: str) -> dict[str, Any]:
    # delete 仅认可 r=1；read 历史兼容 r=0/空串/缺失 r；claim 兼容缺失 r 但 r=0 视为失败。
    if mode == "delete":
        return WRITE_UTILS.classify_write_resp(resp, require_r=True, allow_r_zero=False)
    if mode == "read":
        return WRITE_UTILS.classify_write_resp(resp, require_r=False, allow_r_zero=True)
    return WRITE_UTILS.classify_write_resp(resp, require_r=False, allow_r_zero=False)


def _response_error(resp: Any, mode: str) -> str | None:
    status = _classify_response(resp, mode)
    if status["ok"]:
        return None
    if status.get("kind") == "dollar" and str((resp or {}).get("$")) == "1-1000":
        return "由于黑暗力量的影响，请明天再来领取邮件"
    prefix = {"delete": "删除邮件失败：", "read": "标记已读失败："}.get(mode, "领取邮件失败：")

    def _r_text(r: Any) -> str:
        try:
            code = int(r)
        except Exception:
            return f"{prefix}r={r!r}"
        return MAIL_ERRORS.get(code, f"{prefix}r={code}")

    return WRITE_UTILS.write_resp_error_text(
        resp, status, empty_text="回包不是对象", timeout_text="等待服务器回包超时",
        dollar_prefix="服务端异常", missing_r_text=f"{prefix}r=None", r_formatter=_r_text,
    )


def _parse_id_list(value: Any) -> list[int] | None:
    if value is None:
        return None
    if isinstance(value, list):
        out = []
        for item in value:
            v = _as_int(item)
            if v is None:
                return None
            out.append(v)
        return out
    text = str(value).strip()
    if text == "":
        return []
    out = []
    for part in text.split(","):
        v = _as_int(part.strip())
        if v is None:
            return None
        out.append(v)
    return out


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="邮件/离线附件接口包装（只读预览；写操作须 --apply --user-said）")
    ap.add_argument("--op", choices=["info", "claim", "read", "delete"], default="info",
                    help="info / claim / read / delete")
    ap.add_argument("--mail-ids", help="指定邮件 li，逗号分隔；不传则按 op 默认范围")
    ap.add_argument("--apply", action="store_true", help="发送写命令（必须同时提供 --user-said）")
    ap.add_argument("--user-said", help="用户明确要求执行该写操作的原话")
    ap.add_argument("--cdp", help="已打开游戏的 Chrome CDP 地址，例如 http://127.0.0.1:9333")
    ap.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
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


if __name__ == "__main__":
    raise SystemExit(main())