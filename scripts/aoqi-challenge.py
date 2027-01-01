#!/usr/bin/env python3
"""自动挑战最小闭环：只读预览一场挑战请求，用户确认后只发送一次。

设计约束：
- ``preview`` 只在本地校验计划、输出摘要与计划指纹，不连接游戏、不发送请求；
- ``apply`` 必须同时提供正确的 ``--confirm-hash`` 与用户确认原话 ``--user-said``；
- 同一份计划只允许执行一次，结果写在仓库外，已存在执行记录时直接拒绝，不自动重试；
- 不支持循环刷关、不自动改布阵、不猜测活动入口；入口必须是用户点名的具体页面；
- 不自动重新登录，默认复用已登录 CDP 页面；只有用户明确允许时才使用 ``--headless``。
- ``apply`` 可选 ``--battle-log-out``：保存服务端原始战斗结果 ``br`` 及逐回合解析摘要到仓库外 JSON。

计划文件示例（写到仓库外）::

    {
      "stage": "wanhua1",
      "title": "万化唯心第1关",
      "entry": ["灵初奈非利塔", "万化唯心", "第1关"],
      "user_named_pages": ["万化唯心第1关"],
      "lineup": [
        {"cell": 0, "sid": "318831", "name": "热血"}
      ],
      "request": {
        "type": "xt",
        "ext": "ActivityExt",
        "cmd": "x_x_x",
        "payload": {}
      }
    }

也支持直接调用 ``BattleService`` 的 ``playBattleFlow`` / ``playFlashBattle``::

    "request": {
      "type": "service",
      "service": "BattleService",
      "method": "playBattleFlow",
      "args": [],
      "callback": true
    }

用法::

    python3 scripts/aoqi-challenge.py preview --plan /tmp/aoqi-battle-plan.json
    python3 scripts/aoqi-challenge.py apply --plan /tmp/aoqi-battle-plan.json \\
        --confirm-hash <preview 输出的指纹> --user-said "用户明确确认的原话"

退出码：0=预览成功或请求已发送且返回成功；2=校验拦截或执行失败；1=参数/连接错误。
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import importlib.util
import json
import os
import sys
from typing import Any, Callable

HERE = os.path.dirname(os.path.abspath(__file__))


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_aoqi_challenge", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
REPO = os.path.dirname(HERE)
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-challenge.json")
DEFAULT_CDP = "http://127.0.0.1:9333"
ALLOWED_BATTLE_METHODS = ("playBattleFlow", "playFlashBattle")
EXIT_OK = 0
EXIT_ERROR = 1
EXIT_BLOCKED = 2

GENERIC_ENTRY_TEXTS = (
    "活动", "活动页", "福利", "福利中心", "主页", "最新活动",
    "全部活动", "所有活动", "游戏主页", "关卡", "挑战",
)
BANNED_SHORTCUTS = (
    "年费福利", "圣冕秘阁", "最新活动", "12月福利", "大神攻略", "禁忌之下",
)


class PlanError(ValueError):
    """计划文件不合法或未满足确认门禁。"""


def compact(text: Any) -> str:
    return "".join(str(text or "").split())


def _nonempty_str(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise PlanError(f"{field} 必须是非空字符串")
    return value.strip()


def _string_list(value: Any, field: str, *, allow_empty: bool = False) -> list[str]:
    if value is None and allow_empty:
        return []
    if not isinstance(value, list):
        raise PlanError(f"{field} 必须是字符串数组")
    out: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise PlanError(f"{field} 必须是非空字符串数组")
        out.append(item.strip())
    if not out and not allow_empty:
        raise PlanError(f"{field} 不能为空")
    return out


def load_plan(path: str) -> dict[str, Any]:
    if not path or not os.path.exists(path):
        raise PlanError(f"找不到计划文件：{path!r}")
    try:
        with open(path, encoding="utf-8") as f:
            plan = json.load(f)
    except json.JSONDecodeError as exc:
        raise PlanError(f"计划文件不是合法 JSON：{exc}") from exc
    if not isinstance(plan, dict):
        raise PlanError("计划文件必须是 JSON 对象")
    return plan


def canonical_plan(plan: dict[str, Any]) -> str:
    return json.dumps(plan, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def plan_hash(plan: dict[str, Any]) -> str:
    return hashlib.sha256(canonical_plan(plan).encode("utf-8")).hexdigest()


def _validate_entry(plan: dict[str, Any]) -> tuple[list[str], list[str]]:
    entry = _string_list(plan.get("entry"), "entry")
    named = _string_list(plan.get("user_named_pages"), "user_named_pages")
    generic_c = {compact(x) for x in GENERIC_ENTRY_TEXTS}
    for group, field in ((entry, "entry"), (named, "user_named_pages")):
        for item in group:
            c = compact(item)
            if c in generic_c:
                raise PlanError(f"{field} 不能使用泛称「{item}」；必须写用户点名的具体页面")
            for banned in BANNED_SHORTCUTS:
                if compact(banned) in c:
                    raise PlanError(f"{field} 包含未授权的活动快捷入口「{item}」")
    named_c = [compact(item) for item in named]
    for item in entry:
        c = compact(item)
        if not any(c in n or n in c for n in named_c):
            raise PlanError(
                f"entry 中的「{item}」与 user_named_pages 不匹配；禁止使用用户未点名的入口"
            )
    return entry, named


def _validate_lineup(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list) or not value:
        raise PlanError("lineup 必须是非空数组，例如 [{\"cell\": 0, \"sid\": \"318831\"}]")
    if len(value) > 9:
        raise PlanError("lineup 最多 9 个格位")
    cells: set[int] = set()
    sids: set[str] = set()
    out: list[dict[str, Any]] = []
    for i, item in enumerate(value):
        if not isinstance(item, dict):
            raise PlanError(f"lineup[{i}] 必须是对象")
        cell = item.get("cell")
        if isinstance(cell, bool) or not isinstance(cell, int) or not (0 <= cell <= 8):
            raise PlanError(f"lineup[{i}].cell 必须是 0-8 的整数")
        if cell in cells:
            raise PlanError(f"lineup 格位重复：{cell}")
        sid = _nonempty_str(item.get("sid"), f"lineup[{i}].sid")
        if sid in sids:
            raise PlanError(f"lineup 精灵重复：{sid}")
        cells.add(cell)
        sids.add(sid)
        row: dict[str, Any] = {"cell": cell, "sid": sid}
        if item.get("name") is not None:
            row["name"] = _nonempty_str(item.get("name"), f"lineup[{i}].name")
        out.append(row)
    return sorted(out, key=lambda x: x["cell"])


def _validate_request(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise PlanError("request 必须是 JSON 对象")
    rtype = _nonempty_str(value.get("type"), "request.type")
    if rtype == "xt":
        ext = _nonempty_str(value.get("ext"), "request.ext")
        cmd = _nonempty_str(value.get("cmd"), "request.cmd")
        payload = value.get("payload") if value.get("payload") is not None else {}
        if not isinstance(payload, dict):
            raise PlanError("request.payload 必须是 JSON 对象")
        return {"type": "xt", "ext": ext, "cmd": cmd, "payload": payload}
    if rtype == "service":
        service = _nonempty_str(value.get("service"), "request.service")
        if service != "BattleService":
            raise PlanError("request.service 只允许 BattleService")
        method = _nonempty_str(value.get("method"), "request.method")
        if method not in ALLOWED_BATTLE_METHODS:
            raise PlanError(f"request.method 只允许 {', '.join(ALLOWED_BATTLE_METHODS)}")
        args = value.get("args") if value.get("args") is not None else []
        if not isinstance(args, list):
            raise PlanError("request.args 必须是 JSON 数组")
        out: dict[str, Any] = {"type": "service", "service": service, "method": method, "args": args}
        if value.get("callback") is not None:
            if not isinstance(value.get("callback"), bool):
                raise PlanError("request.callback 必须是布尔值")
            out["callback"] = value["callback"]
            if value.get("callbackAt") is not None:
                if isinstance(value.get("callbackAt"), bool) or not isinstance(value.get("callbackAt"), int):
                    raise PlanError("request.callbackAt 必须是整数")
                out["callbackAt"] = value["callbackAt"]
        if value.get("event") is not None:
            out["event"] = _nonempty_str(value.get("event"), "request.event")
        if value.get("waitFor") is not None:
            wf = _nonempty_str(value.get("waitFor"), "request.waitFor")
            if wf not in ("return", "callback", "event", "any"):
                raise PlanError("request.waitFor 必须是 return/callback/event/any")
            out["waitFor"] = wf
        return out
    raise PlanError("request.type 必须是 xt 或 service")


def validate_plan(plan: dict[str, Any], guard_task_path: str | None = None) -> dict[str, Any]:
    """校验计划并返回规范化副本；不连接游戏。"""
    stage = _nonempty_str(plan.get("stage"), "stage")
    entry, named = _validate_entry(plan)
    lineup = _validate_lineup(plan.get("lineup"))
    request = _validate_request(plan.get("request"))
    normalized: dict[str, Any] = {
        "stage": stage,
        "entry": entry,
        "user_named_pages": named,
        "lineup": lineup,
        "request": request,
    }
    for key in ("title", "notes"):
        if plan.get(key) is not None:
            normalized[key] = _nonempty_str(plan.get(key), key)
    task_path = guard_task_path or plan.get("guardTask")
    if task_path:
        normalized["guardTask"] = os.path.abspath(_nonempty_str(task_path, "guardTask"))
        validate_guard_task(normalized["guardTask"], stage)
    return normalized


def validate_guard_task(path: str, stage: str) -> None:
    if not os.path.exists(path):
        raise PlanError(f"找不到 guardTask 契约：{path}")
    spec = importlib.util.spec_from_file_location("aoqi_op_guard_for_challenge", os.path.join(HERE, "aoqi-op-guard.py"))
    if spec is None or spec.loader is None:
        raise PlanError("找不到 aoqi-op-guard.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    try:
        task = mod.load_task(path)
        mod.validate_task(task)
    except Exception as exc:
        raise PlanError(f"guardTask 未通过 aoqi-op-guard.py 校验：{exc}") from exc
    request = str(task.get("request") or "")
    if stage not in request and stage not in json.dumps(task, ensure_ascii=False):
        raise PlanError(f"guardTask 未写明目标关卡 {stage}，不能用于本次挑战")


def summarize_plan(plan: dict[str, Any], fp: str) -> str:
    lines = [
        "【自动挑战预览】",
        f"关卡：{plan['stage']}" + (f"（{plan.get('title')}）" if plan.get("title") else ""),
        "入口：" + " → ".join(plan["entry"]),
        "用户点名页面：" + "、".join(plan["user_named_pages"]),
        "阵容：" + "，".join(
            f"{x['cell']}:{x.get('name') or x['sid']}({x['sid']})" for x in plan["lineup"]
        ),
    ]
    req = plan["request"]
    if req["type"] == "xt":
        lines.append(f"请求：XT {req['ext']} cmd={req['cmd']} payload={json.dumps(req['payload'], ensure_ascii=False)}")
    else:
        opts = []
        if req.get("callback"):
            opts.append("callback")
        if req.get("event"):
            opts.append(f"event={req['event']}")
        lines.append(
            f"请求：{req['service']}.{req['method']} args={json.dumps(req['args'], ensure_ascii=False)}"
            + (f"（{', '.join(opts)}）" if opts else "")
        )
    if plan.get("guardTask"):
        lines.append(f"任务契约：{plan['guardTask']}（已通过 aoqi-op-guard.py）")
    lines.extend([
        f"计划指纹：{fp}",
        "说明：预览未连接游戏、未发送任何请求；同一计划 apply 只允许发送一次，不会循环刷关。",
        "确认后在聊天中明确回复确认，再执行：",
        f"python3 scripts/aoqi-challenge.py apply --plan <计划文件> --confirm-hash {fp} --user-said \"用户确认原话\"",
    ])
    return "\n".join(lines)


def load_api_module():
    spec = importlib.util.spec_from_file_location("aoqi_api_for_challenge", os.path.join(HERE, "aoqi-api.py"))
    if spec is None or spec.loader is None:
        raise RuntimeError("找不到 aoqi-api.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def call_xt_once(client, ext: str, cmd: str, payload: dict[str, Any], timeout_ms: int = 20000) -> dict[str, Any]:
    js = f"""() => new Promise((resolve) => {{
      const sc = AQLib.SocketClient.instance;
      const cmd = {json.dumps(cmd)};
      let done = false;
      let t = null;
      const finish = (v) => {{
        if (done) return;
        done = true;
        try {{ sc.removeEventListener(cmd, h); }} catch (e) {{}}
        if (t) clearTimeout(t);
        resolve(v);
      }};
      const h = (e) => finish({{ok: true, params: e && e.params}});
      t = setTimeout(() => finish({{ok: false, error: 'XT timeout'}}), {int(timeout_ms)});
      try {{
        sc.addEventListener(cmd, h);
        sc.sendXtMessage({json.dumps(ext)}, cmd, {json.dumps(payload)});
      }} catch (e) {{
        finish({{ok: false, error: String(e)}});
      }}
    }})"""
    res = client.eval(js)
    if not isinstance(res, dict) or not res.get("ok"):
        detail = res.get("error") if isinstance(res, dict) else str(res)
        raise RuntimeError(f"XT {cmd} 调用失败：{detail}")
    return {"ok": True, "params": res.get("params") or {}}


def send_plan_once(plan: dict[str, Any], *, cdp: str | None = None, headless: bool = False,
                   chromium: str | None = None, timeout_ms: int = 20000) -> dict[str, Any]:
    api = load_api_module()
    req = plan["request"]
    with api.connect(cdp=cdp, headless=headless, chromium=chromium) as client:
        if req["type"] == "xt":
            return call_xt_once(client, req["ext"], req["cmd"], req["payload"], timeout_ms=timeout_ms)
        kwargs: dict[str, Any] = {}
        if req.get("callback"):
            kwargs["callback"] = True
            if req.get("callbackAt") is not None:
                kwargs["callback_at"] = req["callbackAt"]
        if req.get("event"):
            kwargs["event"] = req["event"]
        wait = req.get("waitFor")
        if wait is None:
            if req.get("callback") and req.get("event"):
                wait = "any"
            elif req.get("callback"):
                wait = "callback"
            elif req.get("event"):
                wait = "event"
            else:
                wait = "return"
        res = client.call(req["service"], req["method"], *req["args"], wait_for=wait,
                          timeout_ms=timeout_ms, **kwargs)
        if not isinstance(res, dict) or not res.get("ok"):
            detail = res.get("error") if isinstance(res, dict) else str(res)
            raise RuntimeError(f"{req['service']}.{req['method']} 调用失败：{detail}")
        return res


def _write_json(path: str, data: dict[str, Any]) -> None:
    WRITE_UTILS.atomic_write_json(path, data, indent=2)


def _assert_outside_repo(path: str) -> str:
    try:
        return WRITE_UTILS.assert_outside_repo(path, label="挑战结果", repo_root=REPO)
    except ValueError as exc:
        raise PlanError(f"挑战结果必须写到仓库外：{path}") from exc



def _jsonify(value: Any) -> Any:
    if isinstance(value, str) and value.strip().startswith(("{", "[")):
        try:
            return json.loads(value)
        except (ValueError, TypeError):
            return value
    return value


def _looks_like_battle(obj: Any) -> bool:
    if not isinstance(obj, dict):
        return False
    if "win" in obj and any(k in obj for k in ("or", "fr", "bi", "1di", "1er")):
        return True
    return "or" in obj and "fr" in obj


def extract_battle_payload(obj: Any, max_depth: int = 8) -> dict[str, Any] | None:
    """从 XT/service 响应或请求参数中递归找出服务端战斗结果 br（保留原始结构）。"""
    queue: list[tuple[Any, int]] = [(_jsonify(obj), 0)]
    visited = 0
    while queue:
        cur, depth = queue.pop(0)
        visited += 1
        if visited > 5000:
            break
        if isinstance(cur, dict):
            if "br" in cur:
                br = _jsonify(cur["br"])
                if isinstance(br, dict) and br:
                    return br
            if _looks_like_battle(cur):
                return cur
            if depth < max_depth:
                for value in cur.values():
                    value = _jsonify(value)
                    if isinstance(value, (dict, list)):
                        queue.append((value, depth + 1))
        elif isinstance(cur, list) and depth < max_depth:
            for value in cur:
                value = _jsonify(value)
                if isinstance(value, (dict, list)):
                    queue.append((value, depth + 1))
    return None


def _normalize_target(t: Any) -> dict[str, Any]:
    if not isinstance(t, dict):
        return {"raw": t}
    return {
        "teamId": t.get("tti"),
        "playerName": t.get("tpn"),
        "characterId": t.get("tci"),
        "hit": t.get("ishit"),
        "immune": t.get("isIm"),
        "block": t.get("isbl"),
        "crit": t.get("iscr"),
        "counter": t.get("issb"),
        "effect": t.get("isse"),
        "preDamage": t.get("pred"),
        "inDamage": t.get("ind"),
        "postDamage": t.get("postd"),
        "heal": t.get("heal"),
        "counterDamage": t.get("cntd"),
        "newTargetBuffs": t.get("ntb"),
        "dropTargetBuffs": t.get("dtb"),
        "newSourceBuffs": t.get("nsb"),
        "dropSourceBuffs": t.get("dsb"),
        "numResult": t.get("tn"),
    }


def _normalize_round(r: Any) -> dict[str, Any]:
    if not isinstance(r, dict):
        return {"raw": r}
    targets = r.get("trl") if isinstance(r.get("trl"), list) else []
    representers = r.get("prl") if isinstance(r.get("prl"), list) else []
    return {
        "round": r.get("csn"),
        "playerRound": r.get("pr"),
        "overRoundLimit": r.get("isor"),
        "source": {
            "teamId": r.get("cti"),
            "playerName": r.get("cpn"),
            "characterId": r.get("cci"),
            "skillId": r.get("si"),
            "skillExecute": r.get("ses"),
        },
        "targets": [_normalize_target(t) for t in targets],
        "representerCount": len(representers),
        "rawKeys": sorted(r.keys()),
    }


def normalize_battle_log(br: dict[str, Any]) -> dict[str, Any]:
    """把服务端 br 解析成可读摘要，并完整保留原始 br 供回放/模拟器校准。"""
    raw = _jsonify(br)
    if not isinstance(raw, dict):
        raise PlanError("战斗结果 br 必须是 JSON 对象")
    or_obj = raw.get("or") if isinstance(raw.get("or"), dict) else {}
    fr_obj = raw.get("fr")
    rounds_raw: list[Any] = []
    if isinstance(fr_obj, list):
        # 逐梦之途等活动的 br.fr 是分段列表，每段各自带 rl 回合数组。
        for seg in fr_obj:
            if isinstance(seg, dict) and isinstance(seg.get("rl"), list):
                rounds_raw.extend(seg["rl"])
    elif isinstance(fr_obj, dict) and isinstance(fr_obj.get("rl"), list):
        rounds_raw = list(fr_obj["rl"])
    elif isinstance(raw.get("rl"), list):
        rounds_raw = list(raw["rl"])
    teams = or_obj.get("team") if isinstance(or_obj.get("team"), list) else (
        or_obj.get("teams") if isinstance(or_obj.get("teams"), list) else None)
    win_raw = raw.get("win")
    is_win = win_raw == 0 if isinstance(win_raw, int) else None
    return {
        "schema": "aoqi-battle-log/1",
        "battleId": raw.get("bi"),
        "winnerRaw": win_raw,
        "isWin": is_win,
        "pve": raw.get("pve"),
        "version": raw.get("ver"),
        "orKeys": sorted(or_obj.keys()),
        "teamCount": len(teams) if teams is not None else None,
        "roundCount": len(rounds_raw),
        "rounds": [_normalize_round(r) for r in rounds_raw],
        "dropsRaw": raw.get("1di"),
        "expRaw": raw.get("1er"),
        "extraBonusRaw": raw.get("1xb"),
        "raw": raw,
    }


def summarize_battle_log(log: dict[str, Any]) -> dict[str, Any]:
    return {
        "battleId": log.get("battleId"),
        "winnerRaw": log.get("winnerRaw"),
        "isWin": log.get("isWin"),
        "pve": log.get("pve"),
        "teamCount": log.get("teamCount"),
        "roundCount": log.get("roundCount"),
        "hasDrops": log.get("dropsRaw") is not None,
        "hasExp": log.get("expRaw") is not None,
    }


def _battle_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _battle_raw_actions(raw: dict[str, Any]) -> list[dict[str, Any]]:
    fr = raw.get("fr")
    actions: list[Any] = []
    if isinstance(fr, list):
        for seg in fr:
            if isinstance(seg, dict) and isinstance(seg.get("rl"), list):
                actions.extend(seg["rl"])
    elif isinstance(fr, dict) and isinstance(fr.get("rl"), list):
        actions.extend(fr["rl"])
    elif isinstance(raw.get("rl"), list):
        actions.extend(raw["rl"])
    return [a for a in actions if isinstance(a, dict)]


def _battle_damage(tn: Any) -> int:
    if not isinstance(tn, dict):
        return 0
    value = tn.get("att_hps")
    if isinstance(value, bool) or value is None:
        return 0
    if isinstance(value, str):
        text = value.strip()
        if not text.lstrip("-").isdigit():
            return 0
        value = int(text)
    if isinstance(value, (int, float)) and value < 0:
        return abs(int(value))
    return 0


def build_battle_report(br: dict[str, Any], *, my_name: str | None = None) -> dict[str, Any]:
    """把服务端战斗结果 br 汇总为双方阵容、伤害与死亡/复生存档摘要。"""
    log = normalize_battle_log(br)
    raw = log["raw"] if isinstance(log.get("raw"), dict) else {}
    or_obj = raw.get("or") if isinstance(raw.get("or"), dict) else {}
    teams_raw = or_obj.get("team") if isinstance(or_obj.get("team"), list) else (
        or_obj.get("teams") if isinstance(or_obj.get("teams"), list) else [])
    teams: list[dict[str, Any]] = []
    unit_map: dict[int, dict[str, Any]] = {}
    skill_map: dict[int, dict[str, Any]] = {}
    for ti, team_raw in enumerate(teams_raw):
        if not isinstance(team_raw, dict):
            continue
        players = team_raw.get("players") if isinstance(team_raw.get("players"), list) else []
        player = players[0] if players and isinstance(players[0], dict) else {}
        units: list[dict[str, Any]] = []
        for c in player.get("cts") or []:
            if not isinstance(c, dict):
                continue
            uid = _battle_int(c.get("id"))
            max_hp = _battle_int(c.get("maxHp")) or _battle_int(c.get("hp")) or 0
            nskill = _battle_int(c.get("nskill"))
            unit = {
                "id": uid,
                "raceId": _battle_int(c.get("raceId")),
                "name": str(c.get("name") or ""),
                "maxHp": max_hp,
                "nskill": nskill,
                "damageDealt": 0,
                "damageTaken": 0,
                "deathCount": 0,
                "deathTurns": [],
                "reviveCount": 0,
                "reviveTurns": [],
                "finalHp": max_hp,
                "aliveAtEnd": max_hp > 0,
            }
            units.append(unit)
            if uid is not None:
                entry = {
                    "teamIndex": ti,
                    "name": unit["name"],
                    "maxHp": max_hp,
                    "nskill": nskill,
                    "uid": uid,
                    "unit": unit,
                }
                unit_map[uid] = entry
                if nskill is not None:
                    skill_map[(ti, nskill)] = entry
                    skill_map[(ti, nskill + 100000)] = entry
        teams.append({
            "teamIndex": ti,
            "name": str(player.get("nn") or ""),
            "power": _battle_int(player.get("fp")) or 0,
            "speed": _battle_int(player.get("sp")) or 0,
            "unitCount": len(units),
            "units": units,
        })
    my_index = 0
    if my_name:
        for ti, team in enumerate(teams):
            if team["name"] == my_name:
                my_index = ti
                break
    side_by_index: dict[int, str] = {}
    for ti, team in enumerate(teams):
        side = ("me" if ti == my_index else "rival") if len(teams) == 2 else f"team{ti}"
        side_by_index[ti] = side
        team["side"] = side
    actions = _battle_raw_actions(raw)
    hp_state = {uid: info["maxHp"] for uid, info in unit_map.items()}
    damage_total: dict[str, int] = {side: 0 for side in side_by_index.values()}
    top_hits: list[dict[str, Any]] = []
    deaths: list[dict[str, Any]] = []
    revives: list[dict[str, Any]] = []
    turns: list[int] = []
    for action_index, action in enumerate(actions):
        turn = _battle_int(action.get("pr"))
        if turn is not None:
            turns.append(turn)
        source_team = _battle_int(action.get("cti"))
        source = None
        source_unit_id = _battle_int(action.get("cci"))
        if source_unit_id is not None:
            source = unit_map.get(source_unit_id)
        skill_id = _battle_int(action.get("si"))
        if source is None and source_team is not None and skill_id is not None:
            source = skill_map.get((source_team, skill_id))
        source_side = side_by_index.get(source_team) if source_team is not None else None
        source_name = (source or {}).get("name") or str(action.get("cpn") or "")
        source_uid = (source or {}).get("uid")
        targets = action.get("trl") if isinstance(action.get("trl"), list) else []
        for target in targets:
            if not isinstance(target, dict):
                continue
            tn = target.get("tn") if isinstance(target.get("tn"), dict) else {}
            uid = _battle_int(target.get("tci"))
            if uid is None or uid not in unit_map:
                continue
            target_unit = unit_map[uid]["unit"]
            damage = _battle_damage(tn)
            if damage:
                if source_side is not None:
                    damage_total[source_side] = damage_total.get(source_side, 0) + damage
                if source_uid in unit_map:
                    unit_map[source_uid]["unit"]["damageDealt"] += damage
                target_unit["damageTaken"] += damage
                top_hits.append({
                    "actionIndex": action_index,
                    "turn": turn,
                    "sourceSide": source_side,
                    "sourceName": source_name,
                    "sourceUnitId": source_uid,
                    "skillId": skill_id,
                    "targetSide": side_by_index.get(unit_map[uid]["teamIndex"]),
                    "targetName": unit_map[uid]["name"],
                    "targetUnitId": uid,
                    "damage": damage,
                })
            new_hp = _battle_int(tn.get("ahp"))
            if new_hp is None:
                continue
            prev = hp_state.get(uid, unit_map[uid]["maxHp"])
            event = {
                "actionIndex": action_index,
                "turn": turn,
                "unitId": uid,
                "unitName": unit_map[uid]["name"],
                "teamSide": side_by_index.get(unit_map[uid]["teamIndex"]),
                "sourceName": source_name,
                "sourceSide": source_side,
                "skillId": skill_id,
                "hpBefore": prev,
                "hpAfter": new_hp,
            }
            if prev > 0 and new_hp <= 0:
                deaths.append(event)
                target_unit["deathCount"] += 1
                if turn is not None:
                    target_unit["deathTurns"].append(turn)
            elif prev <= 0 and new_hp > 0:
                revives.append(event)
                target_unit["reviveCount"] += 1
                if turn is not None:
                    target_unit["reviveTurns"].append(turn)
            hp_state[uid] = new_hp
    for team in teams:
        alive = 0
        for unit in team["units"]:
            uid = unit.get("id")
            final_hp = hp_state.get(uid, unit.get("maxHp") or 0) if uid is not None else 0
            unit["finalHp"] = final_hp
            unit["aliveAtEnd"] = final_hp > 0
            if final_hp > 0:
                alive += 1
        team["aliveAtEnd"] = alive
    top_hits.sort(key=lambda item: (-item["damage"], item["actionIndex"]))
    all_units = []
    for team in teams:
        for unit in team["units"]:
            all_units.append({
                "teamIndex": team["teamIndex"],
                "teamSide": team.get("side"),
                "unitId": unit.get("id"),
                "raceId": unit.get("raceId"),
                "name": unit.get("name"),
                "damageDealt": unit.get("damageDealt", 0),
                "damageTaken": unit.get("damageTaken", 0),
                "deathCount": unit.get("deathCount", 0),
                "deathTurns": list(unit.get("deathTurns") or []),
                "reviveCount": unit.get("reviveCount", 0),
                "reviveTurns": list(unit.get("reviveTurns") or []),
                "finalHp": unit.get("finalHp", 0),
                "aliveAtEnd": bool(unit.get("aliveAtEnd")),
            })
    top_damage_units = sorted(
        (u for u in all_units if u["damageDealt"] > 0),
        key=lambda item: (-item["damageDealt"], item["teamIndex"], item["unitId"] or 0),
    )[:8]
    top_damage_taken_units = sorted(
        (u for u in all_units if u["damageTaken"] > 0),
        key=lambda item: (-item["damageTaken"], item["teamIndex"], item["unitId"] or 0),
    )[:8]
    is_win = log.get("isWin")
    winner_side = None
    if len(teams) == 2 and isinstance(is_win, bool):
        winner_side = "me" if is_win else "rival"
    return {
        "schema": "aoqi-battle-report/1",
        "battleId": log.get("battleId"),
        "isWin": is_win,
        "winnerRaw": log.get("winnerRaw"),
        "winnerSide": winner_side,
        "pve": log.get("pve"),
        "teamCount": len(teams),
        "actionCount": len(actions),
        "turnCount": max(turns) if turns else 0,
        "teams": teams,
        "damageTotal": damage_total,
        "topHits": top_hits[:8],
        "topDamageUnits": top_damage_units,
        "topDamageTakenUnits": top_damage_taken_units,
        "deaths": deaths[:40],
        "revives": revives[:40],
        "deathCount": len(deaths),
        "reviveCount": len(revives),
    }


def execute_once(plan_path: str, confirm_hash: str, user_said: str, out_path: str,
                 *, confirm_file: str = "", guard_task_path: str | None = None, sender: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
                 cdp: str | None = None, headless: bool = False, chromium: str | None = None,
                 timeout_ms: int = 20000, battle_log_out: str | None = None) -> dict[str, Any]:
    """执行一次挑战请求；测试可注入 sender。battle_log_out 可选，用于保存原始 br 与解析摘要。"""
    if not str(user_said or "").strip():
        raise PlanError("必须提供 --user-said 记录用户明确确认原话")
    out_abs = _assert_outside_repo(out_path)
    if os.path.exists(out_abs):
        raise PlanError(f"执行记录已存在，拒绝重复发送：{out_path}")
    battle_log_target: str | None = None
    if battle_log_out:
        battle_log_target = _assert_outside_repo(battle_log_out)
        if battle_log_target == out_abs:
            raise PlanError("--battle-log-out 不能与 --out 指向同一文件")
        if os.path.exists(battle_log_target):
            raise PlanError(f"战斗日志文件已存在，拒绝覆盖：{battle_log_out}")
    plan = validate_plan(load_plan(plan_path), guard_task_path=guard_task_path)
    ok_confirm, confirm_issues, _confirm_summary = WRITE_UTILS.validate_local_confirm_file(
        confirm_file, [str(plan.get("stage") or "")])
    if not ok_confirm:
        raise PlanError("本地模拟确认门禁未通过，已阻断挑战且未发送任何写请求：" + "；".join(confirm_issues))
    fp = plan_hash(plan)
    if str(confirm_hash or "").strip() != fp:
        raise PlanError("计划指纹不匹配：先重新执行 preview 并让用户确认最新计划")
    out = out_abs
    os.makedirs(os.path.dirname(out), exist_ok=True)
    # 先占位，避免执行期间或异常后重复发送；任何结果都保留为单次尝试记录。
    _write_json(out, {
        "applied": False,
        "attempted": True,
        "startedAt": dt.datetime.now(dt.timezone.utc).isoformat(),
        "planPath": os.path.abspath(plan_path),
        "planHash": fp,
        "stage": plan["stage"],
        "userSaid": str(user_said).strip(),
        "request": plan["request"],
    })
    record: dict[str, Any] = {
        "applied": False,
        "attempted": True,
        "sentAt": None,
        "planPath": os.path.abspath(plan_path),
        "planHash": fp,
        "stage": plan["stage"],
        "userSaid": str(user_said).strip(),
        "request": plan["request"],
        "ok": False,
        "error": None,
        "response": None,
        "battleLogFound": False,
        "battleLogPath": None,
        "battleLogSummary": None,
        "battleLogReport": None,
        "battleLogError": None,
    }
    try:
        fn = sender or (lambda p: send_plan_once(
            p, cdp=cdp, headless=headless, chromium=chromium, timeout_ms=timeout_ms))
        record["sentAt"] = dt.datetime.now(dt.timezone.utc).isoformat()
        record["response"] = fn(plan)
        record["ok"] = True
        record["applied"] = True
    except Exception as exc:  # noqa: BLE001 - 记录任何执行失败，但绝不自动重试
        record["error"] = f"{type(exc).__name__}: {exc}"
        record["applied"] = False
    if record["ok"]:
        try:
            battle = extract_battle_payload(record.get("response"))
            if battle is None:
                battle = extract_battle_payload(plan.get("request"))
            if battle is not None:
                log = normalize_battle_log(battle)
                record["battleLogFound"] = True
                record["battleLogSummary"] = summarize_battle_log(log)
                record["battleLogReport"] = build_battle_report(battle)
                if battle_log_target:
                    _write_json(battle_log_target, log)
                    record["battleLogPath"] = battle_log_target
            elif battle_log_target:
                record["battleLogError"] = "响应与请求参数中未找到服务端战斗结果 br"
        except Exception as exc:  # noqa: BLE001 - 请求已发送，日志解析失败不改写发送结果
            record["battleLogError"] = f"{type(exc).__name__}: {exc}"
    _write_json(out, record)
    return record


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="自动挑战最小闭环（只读预览 + 确认后单次请求）")
    sub = ap.add_subparsers(dest="command", required=True)
    p_prev = sub.add_parser("preview", help="本地校验计划并输出预览与计划指纹（不连接游戏）")
    p_prev.add_argument("--plan", required=True, help="仓库外的挑战计划 JSON")
    p_prev.add_argument("--guard-task", help="可选的 aoqi-op-guard.py 任务契约 JSON")
    p_prev.add_argument("--json", action="store_true", help="以 JSON 输出预览摘要")
    p_prev.add_argument("--out", help="将预览 JSON 写入文件（仓库外）")

    p_apply = sub.add_parser("apply", help="用户确认后发送一次挑战请求")
    p_apply.add_argument("--plan", required=True, help="仓库外的挑战计划 JSON")
    p_apply.add_argument("--confirm-hash", required=True, help="preview 输出的计划指纹")
    p_apply.add_argument("--confirm-file", default="", help="必填：sim/confirm.py 输出 JSON（verdict=confirmed 且含关卡 stage）")
    p_apply.add_argument("--user-said", required=True, help="用户明确确认挑战计划的原话")
    p_apply.add_argument("--guard-task", help="可选的 aoqi-op-guard.py 任务契约 JSON")
    p_apply.add_argument("--out", default=DEFAULT_OUT, help=f"执行记录输出（仓库外，默认 {DEFAULT_OUT}）")
    p_apply.add_argument("--battle-log-out", help="可选：保存服务端原始 br 与逐回合摘要（仓库外 JSON）")
    p_apply.add_argument("--cdp", help=f"已登录浏览器的 CDP 地址（默认 {DEFAULT_CDP}）")
    p_apply.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    p_apply.add_argument("--chromium", help="配合 --headless 指定浏览器可执行文件")
    p_apply.add_argument("--timeout", type=int, default=20000, help="请求超时毫秒数（默认 20000）")
    return ap


def cmd_preview(args: argparse.Namespace) -> int:
    plan = validate_plan(load_plan(args.plan), guard_task_path=args.guard_task)
    fp = plan_hash(plan)
    if args.out:
        _assert_outside_repo(args.out)
    summary = {
        "stage": plan["stage"],
        "title": plan.get("title"),
        "entry": plan["entry"],
        "user_named_pages": plan["user_named_pages"],
        "lineup": plan["lineup"],
        "request": plan["request"],
        "guardTask": plan.get("guardTask"),
        "planHash": fp,
        "previewOnly": True,
    }
    if args.json:
        text = json.dumps(summary, ensure_ascii=False, indent=2)
        if args.out:
            _write_json(args.out, summary)
        print(text)
    else:
        if args.out:
            _write_json(args.out, summary)
        print(summarize_plan(plan, fp))
    return EXIT_OK


def cmd_apply(args: argparse.Namespace) -> int:
    try:
        record = execute_once(
            args.plan, args.confirm_hash, args.user_said, args.out,
            confirm_file=args.confirm_file, guard_task_path=args.guard_task, cdp=args.cdp, headless=args.headless,
            chromium=args.chromium, timeout_ms=args.timeout,
            battle_log_out=args.battle_log_out,
        )
    except PlanError as exc:
        print(f"已拦截：{exc}", file=sys.stderr)
        return EXIT_BLOCKED
    print(json.dumps({
        "applied": record["applied"],
        "attempted": record["attempted"],
        "ok": record["ok"],
        "stage": record["stage"],
        "planHash": record["planHash"],
        "out": os.path.abspath(args.out),
        "error": record["error"],
        "battleLogPath": record.get("battleLogPath"),
        "battleLogSummary": record.get("battleLogSummary"),
        "battleLogReport": record.get("battleLogReport"),
        "battleLogError": record.get("battleLogError"),
    }, ensure_ascii=False, indent=2))
    return EXIT_OK if record["ok"] and record["applied"] else EXIT_BLOCKED


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "preview":
            return cmd_preview(args)
        return cmd_apply(args)
    except PlanError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return EXIT_BLOCKED
    except RuntimeError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())
