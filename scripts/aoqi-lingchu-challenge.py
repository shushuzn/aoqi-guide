#!/usr/bin/env python3
# -*- coding: utf-8 -*-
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

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from aoqi.paths import default_data_dir  # noqa: E402

DEFAULT_OUT = str(default_data_dir(REPO) / "lingchu-challenge.json")
CMD_INFO = "1019_0"
CMD_FIGHT = "1019_1_0"
CMD_RESTART = "1019_1_2"
COMMANDS = {"info": CMD_INFO, "fight": CMD_FIGHT, "restart": CMD_RESTART}
RESET_COST = 3000
SCHEMA = "aoqi-lingchu-challenge/1"

ACTIVITIES: dict[str, dict[str, Any]] = {
    "lingchublackdante": {
        "label": "永夜帝狱·但丁挑战（灵初黑金但丁）",
        "actId": 5963,
        "nodeCount": 3,
        "formationCount": 2,
        "petLimit": 6,
        "teamIds": [34242, 34243, 34244],
        "resetNeedsBlackGold": True,
        "rule": "连战精英、灵初时代、精英特性；每节点 2 个阵型每阵最多 6 只灵初精灵",
    },
    "sssxingjiangchallenge": {
        "label": "SSS级星绛挑战",
        "actId": 5945,
        "nodeCount": 6,
        "formationCount": 1,
        "petLimit": 9,
        "teamIds": [34199, 34200, 34201, 34202, 34203, 34204],
        "stageNames": ["星轨凝冠①", "星轨凝冠②", "星轨凝冠③", "星海引航①", "星海引航②", "星海引航③"],
        "resetNeedsBlackGold": False,
        "rule": "大回合计时·3、灵初时代；使用当前阵型，角色序列 0-0/0-1/0-2/1-0/1-1/1-2",
    },
}


class ChallengeError(ValueError):
    """输入或状态非法。"""


def _load_write_utils():
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    import sys
    if repo not in sys.path:
        sys.path.insert(0, repo)
    from aoqi import write_utils
    return write_utils


WRITE_UTILS = _load_write_utils()


def ensure_outside_repo(path: str) -> str:
    try:
        return WRITE_UTILS.assert_outside_repo(path, label="输出文件", repo_root=REPO)
    except ValueError as exc:
        raise ChallengeError(f"输出文件必须写到仓库外：{path}") from exc


def load_json(path: str, label: str) -> Any:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        raise ChallengeError(f"无法读取{label}：{path}：{exc}") from exc


def load_owned_pets(path: str | None) -> dict[int, dict[str, Any]]:
    if not path:
        return {}
    data = load_json(path, "拥有精灵缓存")
    rows = data.get("pets") if isinstance(data, dict) else data
    if not isinstance(rows, list):
        raise ChallengeError("拥有精灵缓存缺少 pets 列表")
    out: dict[int, dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        try:
            pid = int(row.get("id") or 0)
            race = int(row.get("raceId") or 0)
        except (TypeError, ValueError):
            continue
        if pid > 0:
            out[pid] = {"id": pid, "raceId": race, "name": str(row.get("name") or ""),
                        "level": row.get("level"), "bag": row.get("bag")}
    return out


def format_role(activity: str, stage: int) -> str:
    if activity == "lingchublackdante":
        return str(int(stage) - 1)
    if activity == "sssxingjiangchallenge":
        idx = int(stage) - 1
        return f"{idx // 3}-{idx % 3}"
    raise ChallengeError(f"未知活动：{activity}")


def parse_state(activity: str, raw: Any) -> dict[str, Any]:
    """解析 1019_0 响应为节点/宠物状态；raw 可以带 response 包装。"""
    if not isinstance(raw, dict):
        raise ChallengeError("活动状态响应必须是对象")
    if isinstance(raw.get("response"), dict):
        outer = raw
        raw = dict(outer["response"])
        for carry in ("gold", "formation"):
            if raw.get(carry) is None and outer.get(carry) is not None:
                raw[carry] = outer[carry]
    if raw.get("__timeout"):
        raise ChallengeError("读取活动状态超时")
    if raw.get("__error"):
        raise ChallengeError(f"读取活动状态异常：{raw.get('__error')}")
    spec = ACTIVITIES[activity]
    if raw.get("ai") is not None and int(raw.get("ai") or 0) != int(spec["actId"]):
        raise ChallengeError(f"活动状态 ai={raw.get('ai')} 与目标 {spec['actId']} 不一致")
    if raw.get("r") is not None and str(raw.get("r")) != "1":
        raise ChallengeError(f"活动状态失败 r={raw.get('r')}")
    nodes: list[bool] = []
    node_values: list[int] = []
    for i in range(1, int(spec["nodeCount"]) + 1):
        try:
            val = int(raw.get(f"p{i}") or 0)
        except (TypeError, ValueError):
            val = 0
        node_values.append(val)
        nodes.append(val >= 1)
    passed_count = sum(1 for x in nodes if x)
    first_unpassed = next((i + 1 for i, x in enumerate(nodes) if not x), None)
    state: dict[str, Any] = {
        "activity": activity,
        "actId": int(spec["actId"]),
        "nodes": nodes,
        "nodeValues": node_values,
        "passedCount": passed_count,
        "firstUnpassed": first_unpassed,
        "allPassed": passed_count == int(spec["nodeCount"]),
        "gold": raw.get("gold") if isinstance(raw.get("gold"), (int, float)) else None,
        "formation": None,
        "rawKeys": sorted(str(k) for k in raw.keys()),
    }
    if activity == "lingchublackdante":
        po = raw.get("po") if isinstance(raw.get("po"), list) else []
        pg = raw.get("pg") if isinstance(raw.get("pg"), list) else []
        state["po"] = po
        state["pg"] = pg
        state["diamondOpened"] = bool(po[0]) if len(po) > 0 else False
        state["blackGoldOpened"] = bool(po[1]) if len(po) > 1 else False
        state["diamondOwned"] = bool(pg[0]) if len(pg) > 0 else False
        state["blackGoldOwned"] = bool(pg[1]) if len(pg) > 1 else False
        state["petOpened"] = state["blackGoldOpened"]
        state["petOwned"] = state["blackGoldOwned"]
        state["canReset"] = bool(state["blackGoldOwned"] and passed_count > 0)
    else:
        state["petOpened"] = bool(raw.get("po")) or bool(raw.get("pg"))
        state["petOwned"] = bool(raw.get("pg"))
        state["canReset"] = passed_count > 0
    formation = raw.get("formation")
    if isinstance(formation, dict):
        state["formation"] = formation
    state["allNodesPassed"] = state["allPassed"]
    return state


def parse_formation(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {"provided": False}
    pets = raw.get("pets") if isinstance(raw.get("pets"), list) else []
    cleaned = []
    unknown = 0
    non_lingchu = 0
    for p in pets:
        if not isinstance(p, dict):
            continue
        is_l = p.get("isLingChu")
        if is_l is None:
            unknown += 1
        elif is_l is False:
            non_lingchu += 1
        try:
            rid = int(p.get("raceId") or 0)
        except (TypeError, ValueError):
            rid = 0
        cleaned.append({"raceId": rid, "name": str(p.get("name") or ""), "isLingChu": is_l})
    return {
        "provided": True,
        "count": len(cleaned),
        "pets": cleaned,
        "unknownEra": unknown,
        "nonLingChu": non_lingchu,
        "allLingChu": None if unknown else (non_lingchu == 0 and len(cleaned) > 0),
    }


def parse_ps_slots(ps: str) -> list[int]:
    parts = str(ps or "").strip().split("#") if str(ps or "").strip() else []
    if len(parts) != 9 or not all(p.isdigit() for p in parts):
        raise ChallengeError(f"阵型串格式应为 9 段数字：{ps!r}")
    return [int(p) for p in parts]


def _formation_server_obj(formation_id: int, ps: str) -> dict[str, Any]:
    return {"id": int(formation_id), "lv": 10, "ps": ps, "hs": 0, "pcs": 0, "tsd": "", "addpi": 0}


def validate_black_dante_formations(formation_file: str, stage: int,
                                    owned: dict[int, dict[str, Any]]) -> tuple[list[str], list[dict[str, Any]], list[str]]:
    """校验黑金但丁某节点 2 个阵型；返回 (阵型串列表, fms, 错误列表)。"""
    errors: list[str] = []
    if not formation_file:
        return [], [], ["黑金但丁挑战必须提供 --formation-file（每节点 2 个 9 槽阵型串）"]
    data = load_json(formation_file, "挑战阵型文件")
    if isinstance(data, dict) and isinstance(data.get("formations"), dict):
        data = data["formations"]
    if not isinstance(data, dict):
        errors.append("阵型文件应为对象：{\"1\": [\"ps1\", \"ps2\"], ...} 或 {\"formations\": {...}}")
        return [], [], errors
    entry = data.get(str(int(stage))) or data.get(int(stage))
    if not isinstance(entry, list) or len(entry) != 2:
        errors.append(f"第 {stage} 阵需要提供 2 个阵型串")
        return [], [], errors
    if not owned:
        errors.append("缺少拥有精灵缓存（--owned-file），无法确认阵型精灵归属与灵初时代")
    seen: set[int] = set()
    fms: list[dict[str, Any]] = []
    out_ps: list[str] = []
    for idx, ps in enumerate(entry):
        try:
            slots = parse_ps_slots(ps)
        except ChallengeError as exc:
            errors.append(f"第 {stage} 阵第 {idx + 1} 队：{exc}")
            continue
        nonzero = [x for x in slots if x > 0]
        if not nonzero:
            errors.append(f"第 {stage} 阵第 {idx + 1} 队阵型为空")
        if len(nonzero) > 6:
            errors.append(f"第 {stage} 阵第 {idx + 1} 队超过 6 只精灵限制（实际 {len(nonzero)}）")
        if len(set(nonzero)) != len(nonzero):
            errors.append(f"第 {stage} 阵第 {idx + 1} 队存在重复精灵实例")
        for pid in nonzero:
            if pid in seen:
                errors.append(f"第 {stage} 阵精灵实例 {pid} 在多个阵型/槽位重复上阵")
            seen.add(pid)
            if owned:
                pet = owned.get(pid)
                if pet is None:
                    errors.append(f"第 {stage} 阵精灵实例 {pid} 不在拥有缓存中")
                    continue
                name = str(pet.get("name") or "")
                if "[灵初]" not in name:
                    errors.append(f"第 {stage} 阵精灵实例 {pid}（{name or '未命名'}）不是灵初时代")
        ps_text = "#".join(str(x) for x in slots)
        out_ps.append(ps_text)
        fms.append(_formation_server_obj(11 + idx, ps_text))
    return out_ps, fms, errors


def validate_xingjiang_formation(activity_state: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
    errors: list[str] = []
    formation = parse_formation(activity_state.get("formation"))
    if not formation.get("provided"):
        errors.append("未读取到当前阵型信息，无法确认灵初时代阵型")
        return formation, errors
    if formation.get("count", 0) <= 0:
        errors.append("当前阵型为空")
    if formation.get("count", 0) > 9:
        errors.append(f"当前阵型超过 9 槽限制（实际 {formation.get('count')}）")
    if formation.get("unknownEra"):
        errors.append("当前阵型存在时代无法确认的精灵（图鉴数据未就绪），无法确认全部为灵初时代")
    elif formation.get("nonLingChu"):
        errors.append("当前阵型存在非灵初时代精灵，星绛挑战仅允许灵初时代精灵出战")
    elif formation.get("allLingChu") is not True:
        errors.append("当前阵型未全部为灵初时代")
    return formation, errors


def plan_action(activity: str, state: dict[str, Any], op: str = "fight", stage: int | None = None,
                formation_file: str | None = None, owned: dict[int, dict[str, Any]] | None = None) -> dict[str, Any]:
    """纯函数：生成 state/plan/fight/restart 计划及阻断原因。"""
    spec = ACTIVITIES[activity]
    out: dict[str, Any] = {
        "schema": SCHEMA, "activity": activity, "label": spec["label"], "op": op,
        "allowed": True, "blockedReasons": [], "request": None,
        "summary": state,
    }
    if op == "status":
        out["summary"] = state
        return out
    if op == "plan":
        out["nextUnpassed"] = state.get("firstUnpassed")
        out["actions"] = []
        if state.get("allPassed"):
            out["actions"].append({"kind": "evolve_claim", "activity": activity,
                                   "reason": "全部节点已通过，若 petOpened 且未拥有请走 aoqi-claim-apply.py 进化领取"})
        elif state.get("firstUnpassed"):
            out["actions"].append({"kind": "fight", "stage": state["firstUnpassed"],
                                   "role": format_role(activity, int(state["firstUnpassed"])),
                                   "reason": "使用官方挑战协议推进下一阵"})
        return out
    if op not in ("fight", "restart"):
        raise ChallengeError(f"不支持的操作：{op}")
    stage_i = int(stage) if stage is not None else (state.get("firstUnpassed") or 1)
    if not (1 <= stage_i <= int(spec["nodeCount"])):
        out["allowed"] = False
        out["blockedReasons"].append(f"stage 必须在 1..{spec['nodeCount']}：{stage_i}")
        return out
    out["stage"] = stage_i
    out["role"] = format_role(activity, stage_i)
    if op == "restart":
        if not state.get("nodes", [False] * spec["nodeCount"])[stage_i - 1]:
            out["allowed"] = False
            out["blockedReasons"].append(f"第 {stage_i} 阵尚未通关，不能重置")
        if spec.get("resetNeedsBlackGold") and not state.get("blackGoldOwned"):
            out["allowed"] = False
            out["blockedReasons"].append("黑金但丁重置需要已拥有黑金形态")
        gold = state.get("gold")
        if isinstance(gold, (int, float)) and gold < RESET_COST:
            out["allowed"] = False
            out["blockedReasons"].append(f"金币不足：当前 {int(gold)}，重置需要 {RESET_COST}")
        out["costGold"] = RESET_COST
        out["request"] = {"cmd": CMD_RESTART, "payload": {"ai": int(spec["actId"]), "role": out["role"]}}
        return out
    # fight
    nodes = state.get("nodes") or [False] * int(spec["nodeCount"])
    if nodes[stage_i - 1]:
        out["allowed"] = False
        out["blockedReasons"].append(f"第 {stage_i} 阵已通关，无需重复挑战")
    if activity == "lingchublackdante":
        if state.get("firstUnpassed") is not None and stage_i != int(state["firstUnpassed"]):
            out["allowed"] = False
            out["blockedReasons"].append(
                f"黑金但丁必须按顺序挑战：当前应为第 {state['firstUnpassed']} 阵，而不是第 {stage_i} 阵")
        ps_list, fms, errors = validate_black_dante_formations(formation_file or "", stage_i, owned or {})
        out["formationPs"] = ps_list
        out["fms"] = fms
        out["blockedReasons"].extend(errors)
        payload = {"ai": int(spec["actId"]), "role": out["role"], "fms": fms}
    else:
        formation, errors = validate_xingjiang_formation(state)
        out["formation"] = formation
        out["blockedReasons"].extend(errors)
        payload = {"ai": int(spec["actId"]), "role": out["role"]}
    if out["blockedReasons"]:
        out["allowed"] = False
    out["request"] = {"cmd": CMD_FIGHT, "payload": payload}
    return out


def build_state_js(activity: str, wait_ms: int = 10000) -> str:
    spec = ACTIVITIES[activity]
    cmd_js = json.dumps(CMD_INFO)
    act_js = str(spec["actId"])
    return f"""(() => new Promise((resolve) => {{
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) {{ resolve({{ __error: 'SocketClient 未就绪' }}); return; }}
  let done = false;
  const finish = (v) => {{
    if (done) return;
    done = true;
    try {{ sock.removeEventListener({cmd_js}, on); }} catch (e) {{}}
    clearTimeout(timer);
    resolve(v);
  }};
  const on = (e) => {{
    const p = (e && e.params) ? e.params : e;
    if (p && p.ai !== undefined && Number(p.ai) !== {act_js}) return;
    finish({{ response: p, gold: readGold() }});
  }};
  const readGold = () => {{
    try {{
      const SC = A.ServiceContainer;
      const ms = SC && SC.getService('MoneyService');
      const v = ms && ms.getMoneyByMoneytpye ? Number(ms.getMoneyByMoneytpye(1)) : NaN;
      return Number.isFinite(v) ? v : null;
    }} catch (e) {{ return null; }}
  }};
  const timer = setTimeout(() => finish({{ __timeout: true }}), {max(1, int(wait_ms))});
  try {{
    sock.addEventListener({cmd_js}, on);
    sock.sendXtMessage(A.ExtMap.getExtNameFromCmd({cmd_js}), {cmd_js}, {{ ai: {act_js} }});
  }} catch (err) {{
    finish({{ __error: String(err && err.message || err) }});
  }}
}}))().then(async (info) => {{
  if (!info || info.__error || info.__timeout) return info;
  const A = window.AQLib;
  const SC = A && A.ServiceContainer;
  const out = Object.assign({{}}, info, {{ formation: null }});
  for (let attempt = 0; attempt < 30; attempt++) {{
    try {{
      const fsvc = SC && SC.getService('FormationService');
      const dict = SC && SC.getService('PetDictionaryDataService');
      const form = fsvc && fsvc.getCurrentFormation();
      const arr = form && form.getFormationPetArray(true);
      if (Array.isArray(arr) && arr.length > 0) {{
        const pets = arr.map((p) => {{
          const raceId = Number(p && (p.raceId || p.id)) || 0;
          let name = p && p.name || '';
          let isLingChu = null;
          try {{
            const item = dict && dict.getDataItemByRaceId(raceId);
            if (item) {{
              name = name || item.name || '';
              if (typeof item.isLingChu === 'function') isLingChu = Boolean(item.isLingChu());
            }}
          }} catch (e) {{}}
          return {{ raceId, name, isLingChu }};
        }});
        if (pets.length > 0) {{
          const allKnown = pets.every((p) => p.isLingChu !== null);
          out.formation = {{
            count: pets.length,
            allLingChu: allKnown ? pets.every((p) => p.isLingChu === true) : null,
            pets
          }};
          break;
        }}
      }}
    }} catch (e) {{}}
    await new Promise((r) => setTimeout(r, 300));
  }}
  return out;
}})"""


def build_action_js(cmd: str, payload: dict[str, Any], wait_ms: int = 15000) -> str:
    """发送单个写命令并等待一次匹配 ai 的回包；不自动重试。"""
    cmd_js = json.dumps(cmd)
    payload_js = json.dumps(payload, ensure_ascii=False)
    version = {v["actId"] for v in ACTIVITIES.values()}
    version_js = "[" + ",".join(str(x) for x in sorted(version)) + "]"
    return f"""(() => new Promise((resolve) => {{
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) {{ resolve({{ __error: 'SocketClient 未就绪' }}); return; }}
  const cmd = {cmd_js};
  let done = false;
  const finish = (v) => {{
    if (done) return;
    done = true;
    try {{ sock.removeEventListener(cmd, on); }} catch (e) {{}}
    clearTimeout(timer);
    resolve(v);
  }};
  const on = (e) => {{
    const p = (e && e.params) ? e.params : e;
    if (p && p.ai !== undefined && {version_js}.indexOf(Number(p.ai)) < 0) return;
    finish(p);
  }};
  const timer = setTimeout(() => finish({{ __timeout: true }}), {max(1, int(wait_ms))});
  try {{
    sock.addEventListener(cmd, on);
    sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, {payload_js});
  }} catch (err) {{
    finish({{ __error: String(err && err.message || err) }});
  }}
}}))()"""


def eval_js(js: str, cdp: str | None = None, headless: bool = False, chromium: str | None = None,
            timeout: int = 45) -> dict[str, Any]:
    api = os.path.join(HERE, "aoqi-api.py")
    fd, tmp = tempfile.mkstemp(prefix="aoqi-lingchu-challenge-", suffix=".json")
    os.close(fd)
    cmd = [sys.executable, api]
    if headless:
        cmd.append("--headless")
        if chromium:
            cmd += ["--chromium", chromium]
    elif cdp:
        cmd += ["--cdp", cdp]
    cmd += ["eval", js, "--out", tmp]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=max(5, int(timeout)))
        raw = load_json(tmp, "浏览器 eval 结果")
        if isinstance(raw, dict) and isinstance(raw.get("value"), dict):
            raw = raw["value"]
        if isinstance(raw, dict) and raw.get("ok") is False and not raw.get("response"):
            return {"__error": str(raw.get("error") or f"eval 失败（rc={proc.returncode}）")}
        if isinstance(raw, dict):
            return raw
        return {"__error": f"eval 返回非对象（rc={proc.returncode}）"}
    except Exception as exc:  # noqa: BLE001
        return {"__error": str(exc)}
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def evaluate_outcome(activity: str, op: str, stage: int, before: dict[str, Any],
                     after: dict[str, Any] | None, action_resp: Any) -> dict[str, Any]:
    """写后断言：结合 1019_1_0/1019_1_2 回包与写后 1019_0 回读判断。"""
    status = WRITE_UTILS.classify_write_resp(action_resp, require_r=False, allow_r_zero=False)
    out: dict[str, Any] = {
        "writeResponseOk": bool(status.get("ok")),
        "writeError": status.get("error") or None,
        "writeAmbiguous": bool(status.get("ambiguous")),
        "retryBlocked": bool(status.get("ambiguous")),
        "beforePassed": bool(before["nodes"][stage - 1]),
        "afterPassed": None,
        "won": None,
        "passed": False,
        "outcome": "unknown",
        "verified": False,
        "verifiedByReadback": False,
        "errors": [],
    }
    if after is None:
        out["errors"].append("写后未取得 1019_0 回读状态")
        return out
    out["afterPassed"] = bool(after["nodes"][stage - 1])
    if op == "restart":
        if not out["writeResponseOk"] and not out["writeAmbiguous"]:
            out["errors"].append(f"写请求失败：{out['writeError']}")
        ok = out["beforePassed"] and not out["afterPassed"]
        out["verified"] = bool(ok)
        out["verifiedByReadback"] = bool(ok and out["writeAmbiguous"])
        if not ok:
            out["errors"].append(
                f"重置回读未确认：期望 p{stage} 由已通过变为未通过，实际 {out['beforePassed']}->{out['afterPassed']}")
        out["outcome"] = "reset" if ok else "reset_unverified"
        return out
    br = action_resp.get("br") if isinstance(action_resp, dict) else None
    if not isinstance(br, dict):
        if not out["writeResponseOk"]:
            out["errors"].append(f"写请求失败：{out['writeError']}")
        else:
            out["errors"].append("写回包缺少 br 字段")
        # 回包异常仍尝试用回读确认
        if out["afterPassed"] and not out["beforePassed"]:
            out["verified"] = True
            out["verifiedByReadback"] = True
            out["passed"] = True
            out["outcome"] = "passed_by_readback"
        return out
    won = br.get("win") == 0
    out["won"] = won
    newly_passed = out["afterPassed"] and not out["beforePassed"]
    if won and newly_passed:
        out["passed"] = True
        out["outcome"] = "passed"
        out["verified"] = True
    elif won and not out["afterPassed"]:
        out["outcome"] = "point_failed"
        out["verified"] = bool(out["writeResponseOk"])
        out["errors"].append("战斗胜利但回读节点未通过（可能站位点数未达标）")
    elif not won:
        unchanged = out["afterPassed"] == out["beforePassed"]
        out["outcome"] = "battle_lost"
        out["verified"] = bool(out["writeResponseOk"] and unchanged)
        if not unchanged:
            out["errors"].append("战斗失败但节点通过状态发生变化")
    else:
        out["outcome"] = "passed_already"
        out["verified"] = bool(out["writeResponseOk"])
        out["passed"] = out["afterPassed"]
    if out["writeAmbiguous"] and out["verified"]:
        out["verifiedByReadback"] = True
    return out


def build_next_steps(activity: str, state: dict[str, Any]) -> list[str]:
    steps: list[str] = []
    if not state.get("allPassed"):
        stage = state.get("firstUnpassed")
        steps.append(f"继续挑战第 {stage} 阵（role={format_role(activity, int(stage))}）")
        return steps
    if state.get("petOwned"):
        steps.append("目标精灵已拥有，无需再进化或领取")
    elif state.get("petOpened"):
        steps.append(f"运行 scripts/aoqi-claim-apply.py --activities {activity} --mode evolve --apply --user-said '<确认原话>' 进化领取")
    else:
        steps.append("全部节点已通过但活动尚未回读 petOpened=true，请先刷新活动状态确认开启动画")
    return steps


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="灵初黑金但丁 / SSS星绛 免费挑战闭环（默认只读，--apply 才写入）")
    ap.add_argument("--activity", required=True, choices=sorted(ACTIVITIES))
    ap.add_argument("--op", choices=("status", "plan", "fight", "restart"), default="status")
    ap.add_argument("--stage", type=int, help="目标阵编号（1..3 或 1..6；默认取未通过的第一阵）")
    ap.add_argument("--formation-file", help="黑金但丁阵型文件：{\"1\":[\"ps1\",\"ps2\"],...}")
    ap.add_argument("--owned-file", help="拥有精灵缓存 JSON（校验实例存在且为灵初）")
    ap.add_argument("--raw-state-file", help="离线回放 1019_0 响应 JSON（用于只读 status/plan 与审计）")
    grp = ap.add_mutually_exclusive_group()
    grp.add_argument("--cdp", help="已登录 H5 浏览器 CDP 地址（默认复用共享会话 127.0.0.1:9333）")
    grp.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动）")
    ap.add_argument("--chromium", help="配合 --headless 指定浏览器可执行文件")
    ap.add_argument("--wait-ms", type=int, default=15000, help="写请求等待回包毫秒数")
    ap.add_argument("--apply", action="store_true", help="实际发送 1019_1_0 / 1019_1_2；不传时只读预览")
    ap.add_argument("--user-said", help="--apply 必填：用户明确要求挑战/重置的原话")
    ap.add_argument("--out", default=DEFAULT_OUT, help="结果 JSON（必须在仓库外）")
    return ap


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
    sys.exit(main())
