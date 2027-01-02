"""邮件/离线附件（MailBoxExtension `62_*`）状态归一、计划与读写 JS 构造核心。

从 `scripts/aoqi-mail.py` 迁入；脚本保留原始协议说明、可注入 `load_api_module`、
CLI `main` 与静态兼容导出。
"""
from __future__ import annotations

import argparse
import json
import os
from typing import Any

from aoqi import write_utils as WRITE_UTILS

REPO = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
HERE = os.path.join(REPO, "scripts")
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-mail.json")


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

