#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""经典/传奇竞技场（ArenaV3）标准接口包装。

协议（H5 `js/services/arenaservice.js`）：
- `16_24_A` 读取全局竞技场状态（`zao1` 经典竞技场、`zao2` 传奇竞技场）；
- `16_24_F {n:username, t:fieldIndex+1, p:rank}` 只读查看对手守阵；
- `16_24_E {p:目标排名, t:fieldIndex+1, i:是否系统养成, c:变化集ID, ci:变化集ID}`
  发起一次挑战；`c` 来自 `InteractHelper.getNewChangeSetId()`，`ci` 来自
  `ActUtil.getNewChangeSetId()`，响应携带 `br` 战报与 `z` 更新后的战区状态。

默认只读：`info` / `defend` / `fight` 预览；写操作必须显式
`--apply --user-said "<用户原话>"`，写前重读并检查次数/守阵/冷却，写后回读 `16_24_A`。
本脚本不修改阵型；结果 JSON 只写仓库外。
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
import re
import sys
import time
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_aoqi_arena", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
REPO = os.path.realpath(os.path.join(HERE, ".."))
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-arena.json")

CMD_INFO = "16_24_A"
CMD_DEFEND = "16_24_F"
CMD_CHALLENGE = "16_24_E"
EXT = "ArenaService"
FIELDS = {
    1: {"field": 1, "fieldId": 8, "stateKey": "zao1", "name": "经典竞技场", "freeAttempts": 8},
    2: {"field": 2, "fieldId": 9, "stateKey": "zao2", "name": "传奇竞技场", "freeAttempts": 8},
}
ONCE_PRIZES = [
    {"idx": 0, "serverZoneId": 100, "minRank": 1, "maxRank": 100,
     "desc": "竞技金币*250，竞技纹章*5，金币*10000，微灵星元*5000"},
    {"idx": 1, "serverZoneId": 101, "minRank": 101, "maxRank": 1000,
     "desc": "竞技金币*250，竞技纹章*5，金币*10000，微灵星元*5000"},
    {"idx": 2, "serverZoneId": 102, "minRank": 1001, "maxRank": 2000,
     "desc": "竞技金币*200，竞技纹章*5，金币*10000，微灵星元*5000"},
    {"idx": 3, "serverZoneId": 103, "minRank": 2001, "maxRank": 4000,
     "desc": "竞技金币*200，竞技纹章*5，金币*10000，微灵星元*5000"},
    {"idx": 4, "serverZoneId": 104, "minRank": 4001, "maxRank": 8000,
     "desc": "竞技金币*150，金币*10000，微灵星元*5000"},
    {"idx": 5, "serverZoneId": 105, "minRank": 8001, "maxRank": 15000,
     "desc": "竞技金币*100，金币*10000，微灵星元*5000"},
    {"idx": 6, "serverZoneId": 106, "minRank": 15001, "maxRank": 30000,
     "desc": "竞技金币*75，金币*10000，微灵星元*5000"},
    {"idx": 7, "serverZoneId": 107, "minRank": 30001, "maxRank": 50000,
     "desc": "竞技金币*50，金币*10000，微灵星元*5000"},
]
ERROR_TEXT = {
    1001: "不在竞技场开放时间", 1012: "挑战已经关闭", 1013: "当前战区不允许挑战",
    1020: "达到挑战次数限制", 1021: "还没到挑战时间", 1022: "打不到目标位置",
    1023: "不能挑战自己", 1024: "目标玩家不存在", 1029: "没有设置阵型",
    1036: "当前不在该战区", 1044: "未加入竞技场", 1047: "阵上精灵不在背包中",
    1048: "上阵精灵不符合条件", 1051: "当前阵型类型不符合要求",
}


def load_api_module() -> Any:
    path = os.path.join(HERE, "aoqi-api.py")
    spec = importlib.util.spec_from_file_location("aoqi_api_for_arena", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _as_int(value: Any) -> int | None:
    if value is None or value == "" or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    return str(value).strip().lower() in ("true", "1", "yes")


def build_xt_js(ext: str, cmd: str, payload: dict[str, Any] | None, wait_ms: int = 8000,
                *, arena_change_set: bool = False, with_ci: bool = False) -> str:
    cfg = {
        "ext": ext, "cmd": cmd, "payload": payload or {},
        "waitMs": max(1000, int(wait_ms)), "arenaChangeSet": bool(arena_change_set),
        "withCi": bool(with_ci),
    }
    return r"""(() => new Promise((resolve) => {
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) { resolve({ __error: 'SocketClient 未就绪' }); return; }
  const cfg = __CONFIG__;
  const payload = Object.assign({}, cfg.payload);
  if (cfg.arenaChangeSet || cfg.withCi) {
    try {
      if (!A.ActUtil || typeof A.ActUtil.getNewChangeSetId !== 'function') {
        throw new Error('AQLib.ActUtil.getNewChangeSetId 不可用');
      }
      if (cfg.arenaChangeSet) {
        let cid = null;
        try {
          const SC = A.ServiceContainer;
          const svcCfg = A.ServiceConfig;
          const ih = SC && svcCfg ? SC.getService(svcCfg.InteractHelper) : null;
          if (ih && typeof ih.getNewChangeSetId === 'function') cid = ih.getNewChangeSetId();
        } catch (e) {}
        if (cid === null) cid = A.ActUtil.getNewChangeSetId();
        payload.c = cid;
      }
      payload.ci = A.ActUtil.getNewChangeSetId();
    } catch (e) {
      resolve({ __error: String((e && e.message) || e) });
      return;
    }
  }
  let done = false, timer = null, on = null;
  const finish = (v) => {
    if (done) return;
    done = true;
    if (timer) clearTimeout(timer);
    if (on) { try { sock.removeEventListener(cfg.cmd, on); } catch (e) {} }
    resolve(v);
  };
  on = (e) => finish((e && e.params) ? e.params : (e || {}));
  timer = setTimeout(() => finish({ __timeout: true }), cfg.waitMs);
  try {
    let ext = cfg.ext;
    if (!ext && A.ExtMap && typeof A.ExtMap.getExtNameFromCmd === 'function') {
      ext = A.ExtMap.getExtNameFromCmd(cfg.cmd) || '';
    }
    sock.addEventListener(cfg.cmd, on);
    sock.sendXtMessage(ext, cfg.cmd, payload);
  } catch (err) {
    finish({ __error: String((err && err.message) || err) });
  }
}))()""".replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False))


def _wrap_resp(raw: Any, *, allow_r_optional: bool) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise RuntimeError(f"接口回包不是对象：{raw!r}")
    if raw.get("__error"):
        raise RuntimeError(f"接口请求失败：{raw['__error']}")
    if raw.get("__timeout"):
        raise RuntimeError("等待服务器回包超时")
    if (raw.get("$") is not None and str(raw.get("$")) != "" and raw.get("$") is not False
            and not WRITE_UTILS.is_nonfatal_dollar(raw.get("$"))):
        raise RuntimeError(f"服务端异常：$={raw.get('$')}")
    if "r" in raw:
        rv = _as_int(raw.get("r"))
        if rv != 1:
            code = rv if rv is not None else raw.get("r")
            detail = ERROR_TEXT.get(code, "")
            raise RuntimeError(f"服务端拒绝 r={code}" + (f"（{detail}）" if detail else ""))
    elif not allow_r_optional:
        raise RuntimeError("接口回包缺少 r")
    return raw


def parse_player(token: str) -> dict[str, Any]:
    parts = str(token).split("|")
    if len(parts) < 3 or not parts[1]:
        raise ValueError(f"无法解析竞技场玩家条目：{token!r}")
    return {
        "rank": _as_int(parts[0]) or 0,
        "username": parts[1],
        "nickName": parts[2],
        "vipLevel": _as_int(parts[4]) if len(parts) > 4 else 0,
        "unionId": _as_int(parts[5]) if len(parts) > 5 else 0,
        "unionName": (parts[6] if len(parts) > 6 else "") or "未加入联盟",
        "everMaxZDL": _as_int(parts[9]) if len(parts) > 9 else None,
    }


def parse_players(see: Any) -> list[dict[str, Any]]:
    if not isinstance(see, str) or not see:
        return []
    out = []
    for token in see.split("#"):
        if token.strip():
            out.append(parse_player(token))
    return out


def normalize_once_prizes(tp: int, ppz: Any) -> tuple[int | None, list[dict[str, Any]]]:
    claimed_ids = {int(x) for x in re.findall(r"\d+", str(ppz or ""))}
    tier = next((p for p in ONCE_PRIZES if p["minRank"] <= tp <= p["maxRank"]), None)
    tier_idx = tier["idx"] if tier else None
    out = []
    for p in ONCE_PRIZES:
        claimed = p["serverZoneId"] in claimed_ids
        qualified = tier_idx is not None and p["idx"] >= tier_idx
        out.append({
            "idx": p["idx"],
            "serverZoneId": p["serverZoneId"],
            "rankRange": [p["minRank"], p["maxRank"]],
            "desc": p["desc"],
            "claimed": claimed,
            "qualified": qualified,
            "canClaim": bool(qualified and not claimed),
        })
    return tier_idx, out


def normalize_field(raw_field: Any, field: int) -> dict[str, Any]:
    meta = FIELDS[field]
    if not isinstance(raw_field, dict):
        raise RuntimeError(f"{meta['name']} 状态缺失或格式错误")
    curz = _as_int(raw_field.get("curz")) or 0
    joined = curz > 0
    if not joined:
        return {
            "field": field, "fieldId": meta["fieldId"], "fieldName": meta["name"],
            "joined": False, "zoneId": curz, "hasSetFormation": False,
            "myRank": 0, "seasonTopRank": 0, "weeklyTopRank": 0,
            "challengesUsedToday": 0, "boughtTimes": 0, "remainingAttempts": 0,
            "nextChallengeTime": 0, "players": [], "canFight": False,
            "oncePrizeTierIdx": None, "oncePrizes": [],
        }
    ct = _as_int(raw_field.get("ct")) or 0
    bct = _as_int(raw_field.get("bct")) or 0
    cd = _as_int(raw_field.get("cd")) or 0
    hsf = _as_bool(raw_field.get("hsf"))
    remaining = max(0, meta["freeAttempts"] - ct + bct)
    tp = _as_int(raw_field.get("tp")) or 0
    tier_idx, once_prizes = normalize_once_prizes(tp, raw_field.get("ppz"))
    return {
        "field": field,
        "fieldId": meta["fieldId"],
        "fieldName": meta["name"],
        "joined": True,
        "zoneId": curz,
        "hasSetFormation": hsf,
        "myRank": _as_int(raw_field.get("curp")) or 0,
        "seasonTopRank": tp,
        "weeklyTopRank": _as_int(raw_field.get("wcf")) or 0,
        "challengesUsedToday": ct,
        "boughtTimes": bct,
        "remainingAttempts": remaining,
        "nextChallengeTime": cd,
        "players": parse_players(raw_field.get("see")),
        "canFight": bool(curz > 0 and hsf and remaining > 0),
        "oncePrizeTierIdx": tier_idx,
        "oncePrizes": once_prizes,
    }


def normalize_info(raw: Any, field: int = 1) -> dict[str, Any]:
    resp = _wrap_resp(raw, allow_r_optional=True)
    meta = FIELDS[field]
    state = normalize_field(resp.get(meta["stateKey"]), field)
    state["seasonId"] = _as_int(resp.get("season")) or 0
    state["serverTimeLike"] = {
        "buyChallengePrice": _as_int(resp.get("buyChallengePrice")),
        "refreshPrice": _as_int(resp.get("refreshPrice")),
        "cdClearPrice": _as_int(resp.get("cdClearPrice")),
    }
    return state


def normalize_defend(raw: Any, target_rank: int, field: int = 1) -> dict[str, Any]:
    resp = _wrap_resp(raw, allow_r_optional=False)
    p = resp.get("p")
    if not isinstance(p, dict):
        raise RuntimeError("对手守阵回包缺少 p 对象")
    cf = p.get("cf") if isinstance(p.get("cf"), dict) else {}
    pets = p.get("cl") if isinstance(p.get("cl"), list) else []
    names = [str(x.get("n") or "") for x in pets if isinstance(x, dict) and x.get("n")]
    return {
        "field": field,
        "targetRank": target_rank,
        "nickName": str(p.get("n") or ""),
        "power": _as_int(cf.get("zdl")) or 0,
        "speed": _as_int(p.get("sp")) or 0,
        "formationId": _as_int(cf.get("id")) or 0,
        "formationLevel": _as_int(cf.get("lv")) or 0,
        "ps": str(cf.get("ps") or ""),
        "heroSkill": _as_int(cf.get("hs")) or 0,
        "psychicsSkill": _as_int(cf.get("pcs")) or 0,
        "hasHero": _as_bool(cf.get("hr")),
        "petCount": len(pets),
        "petNames": names,
        "defendSet": _as_bool(p.get("isd")),
    }


def summarize_info(state: dict[str, Any]) -> dict[str, Any]:
    return {
        "field": state["field"],
        "fieldName": state["fieldName"],
        "joined": state["joined"],
        "zoneId": state["zoneId"],
        "hasSetFormation": state["hasSetFormation"],
        "myRank": state["myRank"],
        "seasonTopRank": state["seasonTopRank"],
        "weeklyTopRank": state["weeklyTopRank"],
        "challengesUsedToday": state["challengesUsedToday"],
        "boughtTimes": state["boughtTimes"],
        "remainingAttempts": state["remainingAttempts"],
        "nextChallengeTime": state["nextChallengeTime"],
        "opponentCount": len(state.get("players") or []),
        "opponents": state.get("players") or [],
        "canFight": state["canFight"],
        "oncePrizeTierIdx": state.get("oncePrizeTierIdx"),
        "claimableOncePrizes": [
            {"idx": p["idx"], "serverZoneId": p["serverZoneId"],
             "rankRange": p["rankRange"], "desc": p["desc"]}
            for p in state.get("oncePrizes") or [] if p.get("canClaim")
        ],
    }


def make_plan(op: str, state: dict[str, Any], target_rank: int | None = None,
              field: int = 1) -> dict[str, Any]:
    if op == "info":
        return {"op": "info", "allowed": True, "blockedReasons": [], "needsWrite": False}
    if op == "defend":
        if target_rank is None:
            return {"op": op, "allowed": False, "blockedReasons": ["缺少 --target-rank"],
                    "needsWrite": False, "targetRank": None}
        return {"op": op, "allowed": True, "blockedReasons": [], "needsWrite": False,
                "targetRank": target_rank}
    if op == "claim-once":
        blocked: list[str] = []
        if not state.get("joined"):
            blocked.append("当前未加入该竞技场战区")
        targets = []
        for p in state.get("oncePrizes") or []:
            if not p.get("canClaim"):
                continue
            targets.append({
                "idx": p["idx"],
                "serverZoneId": p["serverZoneId"],
                "desc": p["desc"],
                "request": {
                    "type": "xt", "ext": EXT, "cmd": "16_24_K",
                    "payload": {"t": field, "id": p["serverZoneId"]},
                    "withCi": True,
                },
            })
        if not blocked and not targets:
            blocked.append("当前排名没有可领取的排名达标奖励")
        return {
            "op": "claim-once",
            "allowed": bool(targets) and not blocked,
            "blockedReasons": blocked,
            "needsWrite": bool(targets) and not blocked,
            "field": field,
            "targets": targets,
        }
    if op != "fight":
        raise ValueError(f"未知 op：{op}")
    blocked = []
    if not state.get("joined"):
        blocked.append("当前未加入该竞技场战区")
    if not state.get("hasSetFormation"):
        blocked.append("尚未设置竞技场守阵")
    if (state.get("remainingAttempts") or 0) <= 0:
        blocked.append("今日免费挑战次数已用完")
    if target_rank is None:
        blocked.append("缺少 --target-rank")
    else:
        if target_rank == state.get("myRank"):
            blocked.append("不能挑战自己")
        ranks = {int(p.get("rank") or 0) for p in state.get("players") or []}
        if target_rank not in ranks:
            blocked.append(f"目标排名 {target_rank} 不在当前可见对手列表")
    return {
        "op": "fight",
        "allowed": not blocked,
        "blockedReasons": blocked,
        "needsWrite": not blocked,
        "field": field,
        "targetRank": target_rank,
        "request": {
            "type": "xt", "ext": EXT, "cmd": CMD_CHALLENGE,
            "payload": {"p": target_rank, "t": field, "i": False},
            "arenaChangeSet": True,
        } if target_rank is not None else None,
    }


def _classify_write(resp: Any) -> dict[str, Any]:
    return WRITE_UTILS.classify_write_resp(resp, require_r=True, allow_r_zero=False)


def _response_error(resp: Any, status: dict[str, Any]) -> str | None:
    if status.get("ok"):
        return None
    if status.get("kind") == "r":
        rv = _as_int(resp.get("r")) if isinstance(resp, dict) else None
        detail = ERROR_TEXT.get(rv, "")
        return f"服务器拒绝 r={resp.get('r')!r}" + (f"（{detail}）" if detail else "")
    return WRITE_UTILS.write_resp_error_text(
        resp, status, empty_text="回包不是对象", timeout_text="等待服务器回包超时",
        dollar_prefix="服务端异常", missing_r_text="回包缺少 r",
        r_formatter=lambda r: f"挑战失败：r={r!r}",
    )


def parse_fight_result(resp: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(resp, dict):
        return {"ok": False, "reason": "回包不是对象"}
    direct = _as_int(resp.get("a"))
    br = resp.get("br") if isinstance(resp.get("br"), dict) else None
    if direct == 1:
        return {"ok": True, "win": True, "direct": True, "directReason": "对方是替身木桩，直接胜利"}
    if direct == 2:
        return {"ok": True, "win": True, "direct": True, "directReason": "对方阵上没有宠物，直接胜利"}
    if br is None:
        return {"ok": False, "win": None, "direct": False, "reason": "回包缺少战斗结果 br"}
    win_raw = br.get("win")
    is_win = win_raw == 0 if isinstance(win_raw, int) else None
    return {
        "ok": is_win is not None,
        "win": is_win,
        "direct": False,
        "winnerRaw": win_raw,
        "battleId": br.get("bi"),
    }


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="竞技场接口包装（ArenaV3 16_24_A/F/E；默认只读预览，写操作须 --apply --user-said）"
    )
    ap.add_argument("--op", choices=["info", "defend", "fight", "claim-once"], default="info",
                    help="info 状态 / defend 查看对手守阵 / fight 挑战一次 / claim-once 领取排名达标奖励")
    ap.add_argument("--field", type=int, choices=[1, 2], default=1,
                    help="1=经典竞技场（默认），2=传奇竞技场")
    ap.add_argument("--target-rank", type=int, help="defend/fight 的目标玩家排名")
    ap.add_argument("--apply", action="store_true", help="发送挑战写命令（必须同时提供 --user-said）")
    ap.add_argument("--user-said", help="用户明确要求执行该写操作的原话")
    ap.add_argument("--confirm-file", default="", help="fight --apply 必填：sim/confirm.py 输出 JSON（verdict=confirmed）")
    ap.add_argument("--confirm-stage", default="", help="可选：指定本地确认结果中的目标关卡 ID；省略时要求至少一个 cleared 关卡")
    ap.add_argument("--cdp", help="已打开游戏的 Chrome CDP 地址")
    ap.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", help="Chromium 可执行文件路径")
    ap.add_argument("--wait-ms", type=int, default=12000, help="等待接口回包毫秒数（默认 12000）")
    ap.add_argument("--throttle-ms", type=int, default=1000, help="写请求后等待回读毫秒数（默认 1000）")
    ap.add_argument("--battle-log-out", help="可选：把原始战报 br 单独写到仓库外文件")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}，必须放仓库外）")
    return ap


def _assert_outside(path: str | None, label: str) -> str | None:
    if not path:
        return None
    return WRITE_UTILS.assert_outside_repo(path, label=label, repo_root=REPO)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.apply and args.op in ("info", "defend"):
        print("提示：--op info/defend 是只读查询，不需要 --apply。", file=sys.stderr)
        args.apply = False
    if args.apply and not str(args.user_said or "").strip():
        print("错误：--apply 必须提供用户明确指令原话 --user-said", file=sys.stderr)
        return 2
    if args.apply and args.op == "fight":
        want = [str(args.confirm_stage).strip()] if str(args.confirm_stage or "").strip() else None
        ok_confirm, confirm_issues, _ = WRITE_UTILS.validate_local_confirm_file(args.confirm_file, want)
        if not ok_confirm:
            print("错误：本地模拟确认门禁未通过，已阻断挑战且未发送任何写请求：", file=sys.stderr)
            for issue in confirm_issues:
                print(" - " + issue, file=sys.stderr)
            return 2
    if args.op in ("defend", "fight") and args.target_rank is None:
        print(f"错误：--op {args.op} 必须提供 --target-rank", file=sys.stderr)
        return 2

    try:
        out_path = _assert_outside(args.out, "结果 JSON")
        battle_log_path = _assert_outside(args.battle_log_out, "战报路径")
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    started = dt.datetime.now(dt.timezone.utc)
    timings: dict[str, float] = {}
    result: dict[str, Any] = {
        "schema": "aoqi-arena/1",
        "generatedAt": started.isoformat(),
        "op": args.op,
        "field": args.field,
        "readOnly": not args.apply,
        "applied": False,
        "plan": None,
        "stateBefore": None,
        "defend": None,
        "writes": [],
        "battleResult": None,
        "battleLogReport": None,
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

        def read_info() -> dict[str, Any]:
            t1 = time.time()
            raw = client.eval(build_xt_js(EXT, CMD_INFO, None, args.wait_ms))
            timings["readSec"] = round(timings.get("readSec", 0.0) + time.time() - t1, 2)
            return normalize_info(raw, args.field)

        def read_defend(rank: int, username: str) -> dict[str, Any]:
            t1 = time.time()
            raw = client.eval(build_xt_js(EXT, CMD_DEFEND, {
                "n": username, "t": args.field, "p": rank,
            }, args.wait_ms))
            timings["defendSec"] = round(timings.get("defendSec", 0.0) + time.time() - t1, 2)
            return normalize_defend(raw, rank, args.field)

        state = read_info()
        result["stateBefore"] = summarize_info(state)
        plan = make_plan(args.op, state, args.target_rank, args.field)
        result["plan"] = plan

        if args.op == "info":
            result["ok"] = True
            result["summary"] = result["stateBefore"]
        elif args.op == "claim-once" and not args.apply:
            result["ok"] = True
            if plan.get("blockedReasons"):
                result["blocked"] = True
            result["summary"] = {
                "wouldWrite": bool(plan.get("needsWrite")),
                "blockedReasons": plan.get("blockedReasons") or [],
                "fieldName": state["fieldName"],
                "seasonTopRank": state["seasonTopRank"],
                "targets": [
                    {"idx": t["idx"], "serverZoneId": t["serverZoneId"], "desc": t["desc"]}
                    for t in plan.get("targets") or []
                ],
            }
        elif args.op == "claim-once":
            if not plan.get("allowed"):
                result["ok"] = True
                result["blocked"] = True
                result["summary"] = {"blockedReasons": plan.get("blockedReasons") or []}
            else:
                claimed: list[dict[str, Any]] = []
                current = read_info()
                result["stateBefore"] = summarize_info(current)
                replan = make_plan("claim-once", current, None, args.field)
                result["plan"] = replan
                if not replan.get("allowed"):
                    result["ok"] = True
                    result["blocked"] = True
                    result["summary"] = {"blockedReasons": replan.get("blockedReasons") or []}
                else:
                    all_ok = True
                    for target in replan["targets"]:
                        current = read_info()
                        target_now = next((p for p in current.get("oncePrizes") or []
                                           if p["idx"] == target["idx"] and p.get("canClaim")), None)
                        if target_now is None:
                            result["errors"].append(f"写前重读阻断：排名奖励 idx={target['idx']} 已不可领")
                            all_ok = False
                            break
                        req = target["request"]
                        resp = client.eval(build_xt_js(
                            req.get("ext") or EXT, req["cmd"], req.get("payload") or {},
                            args.wait_ms, with_ci=bool(req.get("withCi")),
                        ))
                        result["writes"].append({"request": req, "response": resp})
                        result["writeAttempted"] += 1
                        status = _classify_write(resp)
                        if status["ok"]:
                            result["writeOk"] += 1
                        elif status.get("ambiguous"):
                            result["ambiguousWrite"] += 1
                        err = _response_error(resp, status)
                        if err and not status.get("ambiguous"):
                            result["errors"].append(f"领取排名奖励 idx={target['idx']}失败：{err}")
                            all_ok = False
                            break
                        time.sleep(max(0, args.throttle_ms) / 1000.0)
                        after = read_info()
                        after_target = next((p for p in after.get("oncePrizes") or []
                                             if p["idx"] == target["idx"]), None)
                        if after_target is None or not after_target.get("claimed"):
                            prefix = "写响应不确定且" if status.get("ambiguous") else ""
                            result["errors"].append(f"{prefix}回读校验失败：排名奖励 idx={target['idx']} 未标记已领")
                            result["verified"] = False
                            result["ok"] = False
                            all_ok = False
                            result["stateAfter"] = summarize_info(after)
                            break
                        if status.get("ambiguous"):
                            result["ambiguousConfirmedWrite"] += 1
                        claimed.append({
                            "idx": target["idx"], "serverZoneId": target["serverZoneId"],
                            "desc": target["desc"], "response": resp,
                        })
                        result["stateAfter"] = summarize_info(after)
                    if all_ok:
                        after = read_info()
                        result["stateAfter"] = summarize_info(after)
                        result["verified"] = True
                        result["verifiedByReadback"] = True
                        result["ok"] = True
                    result["claimedOncePrizes"] = claimed
                    result["verification"] = {
                        "claimedCount": len(claimed),
                        "stateAfter": result.get("stateAfter"),
                    }
                    result["summary"] = {
                        "claimedCount": len(claimed),
                        "claimedOncePrizes": [
                            {"idx": c["idx"], "serverZoneId": c["serverZoneId"], "desc": c["desc"]}
                            for c in claimed
                        ],
                        "remainingClaimable": (result.get("stateAfter") or {}).get("claimableOncePrizes") or [],
                        "verified": bool(result.get("verified")),
                    }
        elif args.op == "defend":
            target = next((p for p in state.get("players") or []
                           if int(p.get("rank") or 0) == args.target_rank), None)
            if not plan.get("allowed") or target is None:
                result["ok"] = True
                result["blocked"] = True
                result["summary"] = {"blockedReasons": plan.get("blockedReasons") or ["目标排名不在对手列表"]}
            else:
                defend = read_defend(args.target_rank, target["username"])
                result["defend"] = defend
                result["ok"] = True
                result["summary"] = {
                    "fieldName": state["fieldName"], "targetRank": args.target_rank,
                    "nickName": defend["nickName"], "power": defend["power"],
                    "speed": defend["speed"], "petCount": defend["petCount"],
                    "hasHero": defend["hasHero"], "formationName": defend["formationId"],
                }
        elif not args.apply:
            result["ok"] = True
            if plan.get("blockedReasons"):
                result["blocked"] = True
            result["summary"] = {
                "wouldWrite": bool(plan.get("needsWrite")),
                "blockedReasons": plan.get("blockedReasons") or [],
                "targetRank": args.target_rank,
                "fieldName": state["fieldName"],
                "myRank": state["myRank"],
                "remainingAttempts": state["remainingAttempts"],
            }
        elif not plan.get("allowed"):
            result["ok"] = True
            result["blocked"] = True
            result["summary"] = {"blockedReasons": plan.get("blockedReasons") or []}
        else:
            current = read_info()
            result["stateBefore"] = summarize_info(current)
            replan = make_plan("fight", current, args.target_rank, args.field)
            result["plan"] = replan
            if not replan.get("allowed"):
                result["ok"] = True
                result["blocked"] = True
                result["summary"] = {"blockedReasons": replan.get("blockedReasons") or []}
            else:
                req = replan["request"]
                payload = dict(req.get("payload") or {})
                t1 = time.time()
                resp = client.eval(build_xt_js(
                    req.get("ext") or EXT, req["cmd"], payload, args.wait_ms,
                    arena_change_set=bool(req.get("arenaChangeSet")),
                ))
                timings["writeSec"] = round(time.time() - t1, 2)
                result["writes"].append({"request": req, "response": resp})
                result["writeAttempted"] += 1
                if isinstance(resp, dict) and isinstance(resp.get("br"), dict):
                    br = resp["br"]
                    result["battleLogReport"] = {
                        "battleId": br.get("bi"), "winnerRaw": br.get("win"),
                        "hasRounds": isinstance(br.get("fr"), (list, dict)) or isinstance(br.get("rl"), list),
                    }
                    if battle_log_path:
                        WRITE_UTILS.atomic_write_json(battle_log_path, br, indent=1)
                        result["battleLogPath"] = battle_log_path
                status = _classify_write(resp)
                if status["ok"]:
                    result["writeOk"] += 1
                elif status.get("ambiguous"):
                    result["ambiguousWrite"] += 1
                err = _response_error(resp, status)
                if err and not status.get("ambiguous"):
                    result["errors"].append(f"竞技场挑战失败：{err}")
                    result["ok"] = False
                if isinstance(resp, dict) and status["ok"]:
                    fr = parse_fight_result(resp)
                    result["battleResult"] = fr
                    if fr.get("ok") is False and fr.get("reason"):
                        result["errors"].append(f"挑战结果解析失败：{fr['reason']}")
                time.sleep(max(0, args.throttle_ms) / 1000.0)
                after = read_info()
                result["stateAfter"] = summarize_info(after)
                used_delta = after["challengesUsedToday"] - current["challengesUsedToday"]
                rank_after = after["myRank"]
                if status.get("ambiguous"):
                    if used_delta == 1:
                        result["ambiguousConfirmedWrite"] = 1
                    verified = used_delta == 1
                else:
                    verified = status["ok"] and used_delta == 1
                result["verification"] = {
                    "challengesUsedDelta": used_delta,
                    "rankBefore": current["myRank"],
                    "rankAfter": rank_after,
                    "remainingAttemptsAfter": after["remainingAttempts"],
                }
                result["verified"] = bool(verified)
                result["verifiedByReadback"] = bool(verified)
                if not verified:
                    if status.get("ambiguous"):
                        result["errors"].append("写响应不确定且回读未确认挑战次数增加，禁止自动重试")
                    else:
                        result["errors"].append("挑战后回读校验失败：今日挑战次数未按预期 +1")
                write_reported_ok = bool(status["ok"] or (status.get("ambiguous") and used_delta == 1))
                result["ok"] = bool(write_reported_ok and verified and
                                    not (result["battleResult"] and result["battleResult"].get("ok") is False))
                result["summary"] = {
                    "win": (result.get("battleResult") or {}).get("win"),
                    "direct": (result.get("battleResult") or {}).get("direct"),
                    "rankBefore": current["myRank"],
                    "rankAfter": rank_after,
                    "challengesUsedDelta": used_delta,
                    "remainingAttemptsAfter": after["remainingAttempts"],
                    "verified": result["verified"],
                    "ambiguousConfirmedWrite": result["ambiguousConfirmedWrite"],
                }
                if result["ambiguousWrite"] and result["ambiguousConfirmedWrite"]:
                    result.setdefault("warnings", []).append("写响应不确定，已通过回读确认成功")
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
    verified_value = result.get("verified")
    result = WRITE_UTILS.finalize_write_result(result)
    if verified_value is not None:
        result["verifiedByReadback"] = bool(verified_value)
    if "ok" not in result:
        result["ok"] = False
    try:
        WRITE_UTILS.atomic_write_json(out_path, result, indent=1)
    except Exception as exc:
        print(f"错误：写入结果失败：{exc}", file=sys.stderr)
        return 2
    print(out_path)
    if not result.get("ok"):
        for err in result.get("errors") or []:
            print(f"错误：{err}", file=sys.stderr)
        return 2
    if result.get("blocked"):
        for reason in (result.get("summary") or {}).get("blockedReasons") or []:
            print(f"阻断：{reason}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
