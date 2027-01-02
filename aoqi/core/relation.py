"""精灵羁绊/团队（RelationService，2_43_1..4）常量、状态归一、计划、JS 构造与回读核验核心。

从 `scripts/aoqi-relation.py` 迁入；脚本保留原始说明、`load_api_module` 注入、
参数解析、CLI `main` 与静态兼容导出。
"""
from __future__ import annotations

import json
import os
from typing import Any

from aoqi.core import write_utils as WRITE_UTILS

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-relation.json")

CMD_GET_INFO = "2_43_1"

CMD_ACTIVATE = "2_43_2"

CMD_VERIFY_ZDL = "2_43_3"

CMD_CLAIM_PHASE = "2_43_4"

COMMANDS = {
    "info": CMD_GET_INFO,
    "activate": CMD_ACTIVATE,
    "verify-zdl": CMD_VERIFY_ZDL,
    "claim-phase": CMD_CLAIM_PHASE,
}

class RelationError(Exception):
    pass

def load_extra_race_ids(owned_path: str | None) -> list[int]:
    """从仓库外拥有缓存读取 raceId，仅用于定位团队定义，不用于判断可激活。"""
    if not owned_path:
        return []
    p = os.path.abspath(owned_path)
    if not os.path.isfile(p):
        return []
    data = WRITE_UTILS.load_json_file(owned_path, label="拥有精灵缓存")
    if isinstance(data, dict):
        pets = data.get("pets")
        if not isinstance(pets, list):
            raise ValueError(f"拥有精灵缓存缺少 pets 列表：{owned_path}")
    elif isinstance(data, list):
        pets = data
    else:
        raise ValueError(f"拥有精灵缓存必须是对象或数组：{owned_path}")
    pets = WRITE_UTILS.require_object_list(pets, label="拥有精灵缓存 pets", source=owned_path)
    out: set[int] = set()
    for index, pet in enumerate(pets):
        raw = pet.get("raceId")
        if raw is None or raw == "":
            continue
        if isinstance(raw, bool):
            raise ValueError(f"拥有精灵缓存第 {index} 项 raceId 非法：{raw!r}：{owned_path}")
        try:
            rid = int(raw)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"拥有精灵缓存第 {index} 项 raceId 非法：{raw!r}：{owned_path}") from exc
        if rid > 0:
            out.add(rid)
    return sorted(out)

def build_state_js(team_id: int | None = None, timeout_ms: int = 10000,
                   fallback_race_ids: list[int] | None = None) -> str:
    fallback = json.dumps([int(x) for x in (fallback_race_ids or []) if int(x) > 0])
    tid = "null" if team_id is None else str(int(team_id))
    return f"""(() => {{
  const teamId = {tid};
  const fallbackRaceIds = {fallback};
  const timeoutMs = {max(1, int(timeout_ms))};
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const A = window.AQLib;
  if (!A) return Promise.resolve({{ ok: false, stage: 'bootstrap', error: 'AQLib 未就绪' }});
  const SC = A.ServiceContainer || A.ServiceCenter || window.ServiceContainer || window.ServiceCenter;
  const sock = A.SocketClient && A.SocketClient.instance;
  if (!SC || !sock) return Promise.resolve({{ ok: false, stage: 'bootstrap', error: 'SocketClient/ServiceContainer 未就绪' }});
  return (async () => {{
    // 轮询等待本次要用的服务就绪，替代固定 sleep；AQLibClient 可用 settle_sec=0 启动。
    const readyDeadline = Date.now() + Math.max(timeoutMs, 15000);
    let ready = false, lastReadyErr = '';
    while (Date.now() < readyDeadline) {{
      try {{
        const pd0 = SC.getService('PetDataService');
        const rs0 = SC.getService('RelationService');
        const ps0 = pd0 && pd0.getMyPets(0, false);
        if (rs0 && Array.isArray(ps0)) {{
          if (ps0.length === 0) {{ ready = true; break; }}
          const p0 = ps0[0];
          const d0 = SC.getService('PetDictionaryDataService');
          const d0v = d0 && d0.getDataItemByRaceId(Number(p0.raceId));
          const ts0 = rs0.getPetRelationTeams(Number(p0.raceId));
          if (d0v && Array.isArray(ts0)) {{ ready = true; break; }}
        }}
      }} catch (e) {{ lastReadyErr = String(e && e.message || e); }}
      await sleep(200);
    }}
    if (!ready) return {{ ok: false, stage: 'ready', error: '等待服务就绪超时: ' + lastReadyErr }};
    const cmd = '{CMD_GET_INFO}';
    const info = await new Promise((resolve) => {{
      let done = false;
      const finish = (v) => {{ if (done) return; done = true; try {{ sock.removeEventListener(cmd, on); }} catch (e) {{}} clearTimeout(timer); resolve(v); }};
      const on = (e) => finish((e && e.params) ? e.params : e);
      const timer = setTimeout(() => finish({{ __timeout: true }}), timeoutMs);
      try {{
        sock.addEventListener(cmd, on);
        sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, {{}});
      }} catch (err) {{ finish({{ __error: String(err && err.message || err) }}); }}
    }});
    if (!info || info.__timeout) return {{ ok: false, stage: 'info', error: '读取羁绊信息超时' }};
    if (info.__error) return {{ ok: false, stage: 'info', error: String(info.__error) }};
    if (info.r !== 1) return {{ ok: false, stage: 'info', params: info, error: '读取羁绊信息失败 r=' + info.r }};
    const pd = SC.getService('PetDataService');
    const rs = SC.getService('RelationService');
    let pets = [];
    try {{
      const rawPets = pd.getMyPets(0, false);
      if (!Array.isArray(rawPets)) throw new Error('getMyPets 返回不是数组');
      pets = rawPets.map((p, idx) => {{
        if (!p || typeof p !== 'object' || Array.isArray(p)) throw new Error('pack[' + idx + '] 不是对象');
        const id = Number(p.id), raceId = Number(p.raceId);
        const level = Number(p.level);
        if (!Number.isInteger(id) || id <= 0 || !Number.isInteger(raceId) || raceId <= 0 || !Number.isFinite(level) || level < 0) {{
          throw new Error('pack[' + idx + '] 精灵记录非法：id=' + id + ' raceId=' + raceId + ' level=' + p.level);
        }}
        let power = 0;
        try {{ power = Number(p.battlePower) || 0; }} catch (e) {{ power = 0; }}
        return {{
          id: id, raceId: raceId, name: String(p.name || ''),
          level: level, power,
        }};
      }});
    }} catch (e) {{
      return {{ ok: false, stage: 'pack', error: '读取背包精灵失败: ' + String(e && e.message || e) }};
    }}
    const seenTeam = new Map();
    let targetTeam = null;
    const packRaceIds = [];
    const seenRace = new Set();
    for (const p of pets) {{ if (!seenRace.has(p.raceId)) {{ seenRace.add(p.raceId); packRaceIds.push(p.raceId); }} }}
    function collect(rids, stopOnTarget) {{
      for (const rid of rids) {{
        let ts = [];
        try {{ ts = rs.getPetRelationTeams(rid) || []; }} catch (e) {{}}
        for (const t of ts) {{
          if (!t || t.id == null) continue;
          const id = Number(t.id);
          if (!seenTeam.has(id)) seenTeam.set(id, t);
          if (teamId != null && id === teamId) {{
            targetTeam = seenTeam.get(id);
            if (stopOnTarget) return true;
          }}
        }}
      }}
      return false;
    }}
    if (teamId != null) {{
      // 优先从背包精灵定位目标团队；找到后立即停止，不再扫描全部拥有精灵。
      let found = collect(packRaceIds, true);
      if (!found && fallbackRaceIds.length) found = collect(fallbackRaceIds, true);
      seenTeam.clear();
      if (targetTeam) seenTeam.set(Number(targetTeam.id), targetTeam);
    }} else {{
      collect(packRaceIds, false);
      if (seenTeam.size === 0 && fallbackRaceIds.length) collect(fallbackRaceIds, false);
    }}
    const teams = [];
    for (const t of seenTeam.values()) {{
      try {{ if (typeof t.updateData === 'function') t.updateData(info); }} catch (e) {{}}
      const members = (t.membersData || []).map((m) => {{
        const mRaceIds = (m.raceIds || []).map(Number);
        const viewRaceId = Number(m.viewRaceId) || 0;
        let best = null;
        for (const p of pets) {{
          let all = [p.raceId];
          try {{ all = (A.PetRaceUtil.getAllSkinAndPetRaceIds([p.raceId]) || []).map(Number); }} catch (e) {{}}
          if (mRaceIds.indexOf(p.raceId) >= 0 || all.indexOf(viewRaceId) >= 0) {{
            if (!best || p.power > best.power) best = p;
          }}
        }}
        let petName = '';
        try {{
          const d = SC.getService('PetDictionaryDataService').getDataItemByRaceId(viewRaceId);
          petName = String(d && (d.name || d.orgName) || '');
        }} catch (e) {{}}
        return {{
          viewRaceId, pointId: Number(m.getPointId ? m.getPointId() : -1), raceIds: mRaceIds,
          name: petName, isActivated: !!m.isActivated,
          verifiedZdl: Number(m.verifiedZdl) || 0, reqVerifyZdl: Number(m.reqVerifyZdl) || -1,
          activatePoints: Number(m.activatePoints) || 0, verifyZdlPoints: Number(m.verifyZdlPoints) || 0,
          curPoints: Number(m.getCurPoints ? m.getCurPoints() : 0) || 0,
          maxPoints: Number(m.getMaxPoints ? m.getMaxPoints() : 0) || 0,
          pet: best,
        }};
      }});
      const phases = [];
      let rawPhases = [];
      try {{ rawPhases = t.phases || []; }} catch (e) {{}}
      for (let i = 0; i < rawPhases.length; i++) {{
        const ph = rawPhases[i] || {{}};
        let claimed = false, hasReward = false;
        try {{ claimed = !!t.hasGainedPhasePrize(i); }} catch (e) {{}}
        try {{ hasReward = typeof ph.hasReward === 'function' ? !!ph.hasReward() : !!ph.reward; }} catch (e) {{}}
        phases.push({{
          index: i, phaseNo: i + 1, name: String(ph.name || ''),
          points: Number(ph.points) || 0, claimed, hasReward,
        }});
      }}
      teams.push({{
        id: Number(t.id), name: String(t.name || ''),
        curPoints: Number(t.getCurPoints ? t.getCurPoints() : 0) || 0,
        maxPoints: Number(t.getMaxPoints ? t.getMaxPoints() : 0) || 0,
        curPhase: Number(t.getCurPhase ? t.getCurPhase() : -1),
        phases, members,
      }});
    }}
    teams.sort((a, b) => a.id - b.id);
    return {{ ok: true, infoR: info.r, packCount: pets.length, extraRaceCount: fallbackRaceIds.length, teams }};
  }})().catch((e) => ({{ ok: false, stage: 'state', error: String(e && e.message || e) }}));
}})()"""

def build_command_js(cmd: str, payload: dict[str, Any], timeout_ms: int = 10000) -> str:
    payload_json = json.dumps(payload, ensure_ascii=False)
    return f"""(() => {{
  const timeoutMs = {max(1, int(timeout_ms))};
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!sock) return Promise.resolve({{ ok: false, error: 'SocketClient 未就绪' }});
  const cmd = '{cmd}';
  const payload = {payload_json};
  return new Promise((resolve) => {{
    let done = false;
    const finish = (v) => {{ if (done) return; done = true; try {{ sock.removeEventListener(cmd, on); }} catch (e) {{}} clearTimeout(timer); resolve(v); }};
    const on = (e) => finish({{ ok: true, params: (e && e.params) ? e.params : e }});
    const timer = setTimeout(() => finish({{ ok: false, timeout: true, error: '等待回包超时' }}), timeoutMs);
    try {{
      sock.addEventListener(cmd, on);
      sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, payload);
    }} catch (err) {{ finish({{ ok: false, error: String(err && err.message || err) }}); }}
  }});
}})()"""

def _classify_response(raw: Any) -> dict[str, Any]:
    # 羁绊写命令要求显式 r=1。
    return WRITE_UTILS.classify_write_resp(raw, require_r=True, allow_r_zero=False)

def response_ok(raw: Any) -> bool:
    return bool(_classify_response(raw)["ok"])

def response_error(raw: Any) -> str:
    status = _classify_response(raw)
    if status["ok"]:
        return "unknown error"
    if status.get("kind") == "missing_r":
        return "missing r"
    return WRITE_UTILS.write_resp_error_text(
        raw, status, empty_text="empty response", timeout_text="timeout",
        dollar_prefix="server", missing_r_text="missing r", r_formatter=lambda r: f"r={r}",
    )

def normalize_state(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict) or not raw.get("ok"):
        detail = ""
        if isinstance(raw, dict):
            detail = str(raw.get("error") or raw.get("stage") or response_error(raw))
        raise RelationError(f"读取羁绊状态失败：{detail or 'empty response'}")
    teams = []
    for t in raw.get("teams") or []:
        if not isinstance(t, dict):
            continue
        members = []
        for m in t.get("members") or []:
            if not isinstance(m, dict):
                continue
            pet = m.get("pet") if isinstance(m.get("pet"), dict) else None
            req = int(m.get("reqVerifyZdl") or -1)
            verified = int(m.get("verifiedZdl") or 0)
            members.append({
                "viewRaceId": int(m.get("viewRaceId") or 0),
                "pointId": int(m.get("pointId") or -1),
                "raceIds": [int(x) for x in (m.get("raceIds") or [])],
                "name": str(m.get("name") or ""),
                "isActivated": bool(m.get("isActivated")),
                "verifiedZdl": verified,
                "reqVerifyZdl": req,
                "isVerifiedZdl": bool(req > 0 and verified >= req),
                "activatePoints": int(m.get("activatePoints") or 0),
                "verifyZdlPoints": int(m.get("verifyZdlPoints") or 0),
                "curPoints": int(m.get("curPoints") or 0),
                "maxPoints": int(m.get("maxPoints") or 0),
                "pet": ({
                    "id": int(pet.get("id") or 0),
                    "raceId": int(pet.get("raceId") or 0),
                    "name": str(pet.get("name") or ""),
                    "level": int(pet.get("level") or 0),
                    "power": int(pet.get("power") or 0),
                } if pet else None),
                "packPetId": int(pet.get("id") or 0) if pet else 0,
                "packPower": int(pet.get("power") or 0) if pet else 0,
            })
        phases = []
        for ph in t.get("phases") or []:
            if not isinstance(ph, dict):
                continue
            phases.append({
                "index": int(ph.get("index") or 0),
                "phaseNo": int(ph.get("phaseNo") or 0),
                "name": str(ph.get("name") or ""),
                "points": int(ph.get("points") or 0),
                "claimed": bool(ph.get("claimed")),
                "hasReward": bool(ph.get("hasReward")),
            })
        teams.append({
            "id": int(t.get("id") or 0),
            "name": str(t.get("name") or ""),
            "curPoints": int(t.get("curPoints") or 0),
            "maxPoints": int(t.get("maxPoints") or 0),
            "curPhase": int(t.get("curPhase") if t.get("curPhase") is not None else -1),
            "phases": phases,
            "members": members,
        })
    return {
        "ok": True,
        "packCount": int(raw.get("packCount") or 0),
        "extraRaceCount": int(raw.get("extraRaceCount") or 0),
        "teams": teams,
    }

def get_team(state: dict[str, Any], team_id: int) -> dict[str, Any]:
    for t in state.get("teams") or []:
        if int(t.get("id") or 0) == team_id:
            return t
    raise RelationError(f"未找到团队 {team_id}（背包与拥有缓存中都没有可定位该团队定义的精灵）")

def member_label(m: dict[str, Any]) -> str:
    return f"{m.get('viewRaceId')} {m.get('name') or '未知精灵'}"

def parse_pids(raw: str | None) -> list[int] | None:
    if raw is None or str(raw).strip() == "" or str(raw).strip().lower() == "auto":
        return None
    out: list[int] = []
    for part in str(raw).replace("，", ",").split(","):
        s = part.strip()
        if not s:
            continue
        try:
            pid = int(s)
        except ValueError:
            raise RelationError(f"--pids 含非法实例 id：{s}")
        if pid > 0 and pid not in out:
            out.append(pid)
    if not out:
        raise RelationError("--pids 未提供有效实例 id；auto 或省略表示自动选择")
    return out

def plan_activate(team: dict[str, Any], pids: list[int] | None) -> dict[str, Any]:
    members = team.get("members") or []
    items: list[dict[str, Any]] = []
    blocked: list[dict[str, Any]] = []
    if pids is not None:
        by_pid: dict[int, list[dict[str, Any]]] = {}
        for m in members:
            pid = int(m.get("packPetId") or 0)
            if pid:
                by_pid.setdefault(pid, []).append(m)
        for pid in pids:
            ms = by_pid.get(pid) or []
            if not ms:
                blocked.append({"petId": pid, "reason": "pet-not-in-team-pack"})
                continue
            for m in ms:
                if m.get("isActivated"):
                    blocked.append({"petId": pid, "raceId": m.get("viewRaceId"), "name": m.get("name"), "reason": "already-activated"})
                    continue
                items.append({
                    "petId": pid, "raceId": m.get("viewRaceId"), "name": m.get("name"),
                    "pointId": m.get("pointId"), "points": m.get("activatePoints"),
                })
    else:
        for m in members:
            pid = int(m.get("packPetId") or 0)
            if not pid:
                continue
            if m.get("isActivated"):
                blocked.append({"petId": pid, "raceId": m.get("viewRaceId"), "name": m.get("name"), "reason": "already-activated"})
                continue
            items.append({
                "petId": pid, "raceId": m.get("viewRaceId"), "name": m.get("name"),
                "pointId": m.get("pointId"), "points": m.get("activatePoints"),
            })
    return {"items": items, "blocked": blocked, "pids": [x["petId"] for x in items], "expectedDelta": sum(int(x.get("points") or 0) for x in items)}

def plan_verify_zdl(team: dict[str, Any], pids: list[int] | None) -> dict[str, Any]:
    members = team.get("members") or []
    items: list[dict[str, Any]] = []
    blocked: list[dict[str, Any]] = []
    if pids is not None:
        by_pid: dict[int, list[dict[str, Any]]] = {}
        for m in members:
            pid = int(m.get("packPetId") or 0)
            if pid:
                by_pid.setdefault(pid, []).append(m)
        targets: list[tuple[int, dict[str, Any]]] = []
        for pid in pids:
            ms = by_pid.get(pid) or []
            if not ms:
                blocked.append({"petId": pid, "reason": "pet-not-in-team-pack"})
                continue
            for m in ms:
                targets.append((pid, m))
    else:
        targets = [(int(m.get("packPetId") or 0), m) for m in members if int(m.get("packPetId") or 0)]
    for pid, m in targets:
        req = int(m.get("reqVerifyZdl") or -1)
        power = int(m.get("packPower") or 0)
        if req <= 0:
            blocked.append({"petId": pid, "raceId": m.get("viewRaceId"), "name": m.get("name"), "reason": "no-zdl-requirement"})
            continue
        if not m.get("isActivated"):
            blocked.append({"petId": pid, "raceId": m.get("viewRaceId"), "name": m.get("name"), "reason": "not-activated", "reqVerifyZdl": req, "power": power})
            continue
        if m.get("isVerifiedZdl"):
            blocked.append({"petId": pid, "raceId": m.get("viewRaceId"), "name": m.get("name"), "reason": "already-verified", "verifiedZdl": m.get("verifiedZdl"), "reqVerifyZdl": req})
            continue
        if power < req:
            blocked.append({"petId": pid, "raceId": m.get("viewRaceId"), "name": m.get("name"), "reason": "power-below-requirement", "reqVerifyZdl": req, "power": power})
            continue
        items.append({
            "petId": pid, "raceId": m.get("viewRaceId"), "name": m.get("name"),
            "pointId": m.get("pointId"), "points": m.get("verifyZdlPoints"),
            "power": power, "reqVerifyZdl": req,
        })
    return {"items": items, "blocked": blocked, "pids": [x["petId"] for x in items], "expectedDelta": sum(int(x.get("points") or 0) for x in items)}

def plan_claim_phase(team: dict[str, Any], phase_no: int) -> dict[str, Any]:
    phases = team.get("phases") or []
    idx = int(phase_no) - 1
    if idx < 0 or idx >= len(phases):
        raise RelationError(f"--phase 必须在 1..{len(phases)} 之间")
    ph = phases[idx]
    cur = int(team.get("curPoints") or 0)
    if cur < int(ph.get("points") or 0):
        raise RelationError(f"团队 {team.get('id')} 当前 {cur} 点，未达到阶段 {phase_no}「{ph.get('name')}」所需 {ph.get('points')} 点")
    if ph.get("claimed"):
        raise RelationError(f"团队 {team.get('id')} 阶段 {phase_no}「{ph.get('name')}」奖励已领取")
    if not ph.get("hasReward"):
        raise RelationError(f"团队 {team.get('id')} 阶段 {phase_no}「{ph.get('name')}」没有可领取奖励")
    return {"phaseNo": phase_no, "phaseIndex": idx, "phaseName": ph.get("name"), "points": ph.get("points"), "payload": {"ti": int(team.get("id") or 0), "index": idx}}

def verify_after_activate(before: dict[str, Any], after: dict[str, Any], plan: dict[str, Any]) -> tuple[bool, list[str]]:
    errors: list[str] = []
    team_id = int(before.get("id") or 0)
    try:
        after_team = get_team({"teams": [after]}, team_id)
    except RelationError as e:
        return False, [str(e)]
    after_members = after_team.get("members") or []
    for item in plan.get("items") or []:
        m = next((x for x in after_members if int(x.get("viewRaceId") or 0) == int(item.get("raceId") or 0)), None)
        if not m or not m.get("isActivated"):
            errors.append(f"回读未激活：{item.get('name')}({item.get('raceId')})")
    expected = int(before.get("curPoints") or 0) + int(plan.get("expectedDelta") or 0)
    if int(after_team.get("curPoints") or 0) < expected:
        errors.append(f"回读点数不足：{after_team.get('curPoints')} < {expected}")
    return (len(errors) == 0), errors

def verify_after_verify_zdl(before: dict[str, Any], after: dict[str, Any], plan: dict[str, Any]) -> tuple[bool, list[str]]:
    errors: list[str] = []
    team_id = int(before.get("id") or 0)
    try:
        after_team = get_team({"teams": [after]}, team_id)
    except RelationError as e:
        return False, [str(e)]
    after_members = after_team.get("members") or []
    for item in plan.get("items") or []:
        m = next((x for x in after_members if int(x.get("viewRaceId") or 0) == int(item.get("raceId") or 0)), None)
        if not m or int(m.get("verifiedZdl") or 0) < int(item.get("reqVerifyZdl") or 0):
            errors.append(f"回读未通过战力验证：{item.get('name')}({item.get('raceId')}) 需要 {item.get('reqVerifyZdl')}，当前 {m.get('verifiedZdl') if m else None}")
    expected = int(before.get("curPoints") or 0) + int(plan.get("expectedDelta") or 0)
    if int(after_team.get("curPoints") or 0) < expected:
        errors.append(f"回读点数不足：{after_team.get('curPoints')} < {expected}")
    return (len(errors) == 0), errors

def verify_after_claim_phase(after: dict[str, Any], plan: dict[str, Any]) -> tuple[bool, list[str]]:
    team_id = int((plan.get("payload") or {}).get("ti") or 0)
    idx = int(plan.get("phaseIndex") or 0)
    for t in after.get("teams") or []:
        if int(t.get("id") or 0) != team_id:
            continue
        phases = t.get("phases") or []
        if idx >= len(phases) or not phases[idx].get("claimed"):
            return False, [f"回读阶段 {idx + 1} 仍未标记已领取"]
        return True, []
    return False, [f"回读未找到团队 {team_id}"]

def summarize_state(state: dict[str, Any], team_ids: list[int] | None = None) -> str:
    lines: list[str] = []
    teams = state.get("teams") or []
    if team_ids:
        teams = [t for t in teams if int(t.get("id") or 0) in team_ids]
    if not teams:
        return "未找到可读取的羁绊团队（背包与拥有缓存中没有成员精灵）"
    for t in teams:
        phases = t.get("phases") or []
        next_ph = next((p for p in phases if not p.get("claimed") and int(t.get("curPoints") or 0) < int(p.get("points") or 0)), None)
        if next_ph is None:
            next_ph = next((p for p in phases if int(t.get("curPoints") or 0) < int(p.get("points") or 0)), None)
        cur_phase = t.get("curPhase")
        phase_label = "未达成任何阶段"
        if isinstance(cur_phase, int) and cur_phase >= 0 and cur_phase < len(phases):
            phase_label = f"阶段{cur_phase + 1}「{phases[cur_phase].get('name')}」"
        next_label = ""
        if next_ph:
            next_label = f"，下一阶段 {next_ph.get('phaseNo')}「{next_ph.get('name')}」需 {next_ph.get('points')} 点"
        lines.append(f"团队 {t.get('id')} {t.get('name')}：{t.get('curPoints')}/{t.get('maxPoints')} 点，当前 {phase_label}{next_label}")
        for p in phases:
            mark = "已领" if p.get("claimed") else ("可领" if int(t.get("curPoints") or 0) >= int(p.get("points") or 0) else "未达")
            lines.append(f"  阶段{p.get('phaseNo')} {p.get('name')}：{p.get('points')} 点 [{mark}]")
        for m in t.get("members") or []:
            pet = m.get("pet")
            pet_s = f"背包实例 {pet.get('id')} 战力 {pet.get('power')} Lv{pet.get('level')}" if pet else "背包无匹配精灵"
            act = "已激活" if m.get("isActivated") else "未激活"
            req = m.get("reqVerifyZdl")
            if req and int(req) > 0:
                zdl = "已过战力验证" if m.get("isVerifiedZdl") else f"未过战力验证({m.get('verifiedZdl')}/{req})"
            else:
                zdl = "无战力验证"
            lines.append(f"  - {member_label(m)}：{act}，{zdl}，{pet_s}")
    return "\n".join(lines)

def write_json(path: str, data: dict[str, Any]) -> None:
    WRITE_UTILS.atomic_write_json(path, data, indent=1)
