"""逐梦之途请求/响应 JS 构造器。

由 `aoqi.newbie.newbietraining` 兼容导出，命令与常量统一来自 `aoqi.newbie.newbietraining_config`。
"""
from __future__ import annotations

import json
from typing import Any

from aoqi.core import write_utils as WRITE_UTILS

from .newbietraining_config import (
    ACT_ID,
    ACTIVITY_NAME,
    CMD_GET_INFO,
    CMD_TASK_PRIZE,
    COMMANDS,
    OPS,
    ConfigError,
)


def build_action(
    op: str,
    *,
    map_id: int | None = None,
    node: int | None = None,
    task_id: int | None = None,
    guide_id: int | None = None,
    ch: int | None = None,
    ci: str | None = None,
) -> dict[str, Any]:
    """按客户端 NT_Client 协议生成写命令 payload；只构造不发送。"""
    if op in ("info", "claimable"):
        return {"op": op, "cmd": CMD_GET_INFO, "payload": {}, "requiresCi": False}
    if op == "claim-tasks":
        return {"op": op, "cmd": CMD_TASK_PRIZE, "payload": {}, "requiresCi": True, "batch": True}
    if op not in COMMANDS:
        raise ConfigError(f"不支持的操作：{op}（可选：{', '.join(OPS)}）")
    cmd = COMMANDS[op]
    payload: dict[str, Any] = {}
    requires_ci = False
    if op == "change-map":
        if map_id is None:
            raise ConfigError("change-map 需要 --map-id")
        payload = {"mapId": int(map_id)}
    elif op == "move":
        if map_id is None or node is None:
            raise ConfigError("move 需要 --map-id 和 --node")
        payload = {"mapId": int(map_id), "node": int(node)}
    elif op in ("challenge", "challenge-boss", "quick-pass", "open-box", "try-use-pass", "video"):
        requires_ci = True
    elif op == "pass-reward":
        if map_id is None or node is None:
            raise ConfigError("pass-reward 需要 --map-id 和 --node")
        requires_ci = True
        payload = {"mi": int(map_id), "ni": int(node)}
    elif op == "task-prize":
        if task_id is None:
            raise ConfigError("task-prize 需要 --task-id")
        requires_ci = True
        payload = {"tk": int(task_id)}
    elif op == "finish-introduce":
        if guide_id is None:
            raise ConfigError("finish-introduce 需要 --guide-id")
        payload = {"id": int(guide_id)}
    elif op == "old-player-bonus":
        if ch is None:
            raise ConfigError("old-player-bonus 需要 --ch")
        requires_ci = True
        payload = {"ch": int(ch)}
    if ci:
        text = str(ci).strip()
        payload["ci"] = int(text) if text.isdigit() else ci
        requires_ci = False
    return {
        "op": op,
        "cmd": cmd,
        "payload": payload,
        "requiresCi": requires_ci,
        "helperFormation": op == "try-use-pass",
        "activity": ACTIVITY_NAME,
        "actId": ACT_ID,
    }


def build_js(action: dict[str, Any] | None, apply: bool, wait_ms: int) -> str:
    cfg = {
        "command": action.get("cmd") if action else None,
        "payload": (action or {}).get("payload") or {},
        "requiresCi": bool((action or {}).get("requiresCi")),
        "helperFormation": bool((action or {}).get("helperFormation")),
        "fixedCi": ((action or {}).get("payload") or {}).get("ci") or None,
        "apply": bool(apply),
        "waitMs": max(1000, int(wait_ms)),
    }
    return WRITE_UTILS.inject_write_resp_classifier(r"""
(async () => {
  const A = window.AQLib;
  const cfg = __CONFIG__;
  __WRITE_RESP_CLASSIFIER__
  const out = {
    ok: false,
    applied: !!cfg.apply,
    infoCmd: '1034_2_0',
    command: cfg.command || null,
    payload: cfg.payload || null,
    requiresCi: !!cfg.requiresCi,
    before: null,
    response: null,
    after: null,
    errors: [],
  };
  const sock = A && A.SocketClient && A.SocketClient.instance;
  function xt(cmd, payload) {
    return new Promise((resolve) => {
      let done = false;
      const on = (e) => {
        if (done) return;
        done = true;
        cleanup();
        resolve((e && e.params) ? e.params : (e || {}));
      };
      const cleanup = () => {
        try { sock.removeEventListener(cmd, on); } catch (e) {}
        clearTimeout(t);
      };
      const t = setTimeout(() => {
        if (done) return;
        done = true;
        cleanup();
        resolve({ __timeout: true });
      }, cfg.waitMs);
      try {
        sock.addEventListener(cmd, on);
        sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, payload);
      } catch (e) {
        if (done) return;
        done = true;
        cleanup();
        resolve({ __error: (e && e.message) || String(e) });
      }
    });
  }
  function freshCi() {
    if (!A.ActUtil || typeof A.ActUtil.getNewChangeSetId !== 'function') {
      throw new Error('AQLib.ActUtil.getNewChangeSetId 不可用');
    }
    return A.ActUtil.getNewChangeSetId();
  }
  function withFsvc() {
    return new Promise((resolve, reject) => {
      try {
        if (typeof A.forSvc !== 'function') throw new Error('AQLib.forSvc 不可用');
        A.forSvc(A.ServiceConfig.FormationService, resolve);
      } catch (e) { reject(e); }
    });
  }
  function ok(r) {
    if (!r || r.__timeout || r.__error) return false;
    if (r.br && typeof r.br === 'object') return true;
    return classifyWriteResp(r, false, false).ok;
  }
  try {
    if (!sock) throw new Error('SocketClient 未就绪');
    out.before = await xt('1034_2_0', {});
    out.beforeOk = ok(out.before);
    if (!out.beforeOk) out.errors.push('getInfo 失败：' + JSON.stringify(out.before).slice(0, 300));
    if (cfg.apply && cfg.command) {
      if (out.beforeOk) {
        let payload = Object.assign({}, cfg.payload || {});
        if (cfg.helperFormation) {
          const svc = await withFsvc();
          const f = svc.getCurrentFormation();
          const formObj = f.toServerObj();
          payload = Object.assign({}, formObj, cfg.payload || {});
        }
        if (cfg.requiresCi && !payload.ci) payload.ci = freshCi();
        out.payload = payload;
        out.response = await xt(cfg.command, payload);
        out.responseOk = ok(out.response);
        if (!out.responseOk) out.errors.push('写命令失败：' + JSON.stringify(out.response).slice(0, 300));
        out.after = await xt('1034_2_0', {});
        out.afterOk = ok(out.after);
        if (!out.afterOk) out.errors.push('写后回读失败：' + JSON.stringify(out.after).slice(0, 300));
      } else {
        out.errors.push('写前状态读取失败，已拒绝发送写请求');
      }
    }
    out.ok = out.errors.length === 0 && out.beforeOk && (!cfg.apply || !!out.responseOk);
  } catch (e) {
    out.errors.push('fatal: ' + ((e && e.message) || String(e)));
    out.ok = false;
  }
  return out;
})()
""".replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False)))


def build_claim_tasks_js(task_ids: list[int], wait_ms: int) -> str:
    cfg = {"taskIds": [int(x) for x in task_ids], "waitMs": max(1000, int(wait_ms))}
    return WRITE_UTILS.inject_write_resp_classifier(r"""
(async () => {
  const A = window.AQLib;
  const cfg = __CONFIG__;
  __WRITE_RESP_CLASSIFIER__
  const out = { ok: false, applied: true, command: '1034_2_21', taskIds: cfg.taskIds, claims: [], after: null, errors: [] };
  const sock = A && A.SocketClient && A.SocketClient.instance;
  function xt(cmd, payload) {
    return new Promise((resolve) => {
      let done = false;
      const on = (e) => {
        if (done) return;
        done = true;
        cleanup();
        resolve((e && e.params) ? e.params : (e || {}));
      };
      const cleanup = () => {
        try { sock.removeEventListener(cmd, on); } catch (e) {}
        clearTimeout(t);
      };
      const t = setTimeout(() => {
        if (done) return;
        done = true;
        cleanup();
        resolve({ __timeout: true });
      }, cfg.waitMs);
      try {
        sock.addEventListener(cmd, on);
        sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, payload);
      } catch (e) {
        if (done) return;
        done = true;
        cleanup();
        resolve({ __error: (e && e.message) || String(e) });
      }
    });
  }
  function freshCi() {
    if (!A.ActUtil || typeof A.ActUtil.getNewChangeSetId !== 'function') {
      throw new Error('AQLib.ActUtil.getNewChangeSetId 不可用');
    }
    return A.ActUtil.getNewChangeSetId();
  }
  function ok(r) {
    if (!r || r.__timeout || r.__error) return false;
    if (r.br && typeof r.br === 'object') return true;
    return classifyWriteResp(r, false, false).ok;
  }
  try {
    if (!sock) throw new Error('SocketClient 未就绪');
    if (!Array.isArray(cfg.taskIds) || cfg.taskIds.length === 0) {
      throw new Error('没有可领取任务');
    }
    for (const taskId of cfg.taskIds) {
      const response = await xt('1034_2_21', { ci: freshCi(), tk: taskId });
      const passed = ok(response);
      out.claims.push({ taskId: taskId, ok: passed, response: response });
      if (!passed) {
        out.errors.push('任务 ' + taskId + ' 领取失败：' + JSON.stringify(response).slice(0, 300));
        break;
      }
    }
    out.after = await xt('1034_2_0', {});
    out.afterOk = ok(out.after);
    if (!out.afterOk) out.errors.push('写后回读失败：' + JSON.stringify(out.after).slice(0, 300));
    out.ok = out.errors.length === 0 && out.afterOk && out.claims.every((x) => x.ok);
  } catch (e) {
    out.errors.push('fatal: ' + ((e && e.message) || String(e)));
    out.ok = false;
  }
  return out;
})()
""".replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False)))


def build_enemy_team_js(team_id: int) -> str:
    """查询敌方队伍配置并解析成可与离线阵容脚本对接的 pose 结构（只读）。"""
    tid = int(team_id)
    if tid <= 0:
        raise ConfigError(f"敌方队伍 id 必须为正整数：{team_id!r}")
    return r"""
(async () => {
  const A = window.AQLib;
  const teamId = __TEAM_ID__;
  return await new Promise((resolve) => {
    let done = false;
    const timer = setTimeout(() => {
      if (!done) { done = true; resolve({ ok: false, error: 'timeout' }); }
    }, 8000);
    const finish = (value) => {
      if (done) return;
      done = true;
      clearTimeout(timer);
      resolve(value);
    };
    try {
      if (!A || !A.forSvc || !A.ServiceConfig) {
        finish({ ok: false, error: 'AQLib 未就绪' });
        return;
      }
      A.forSvc(A.ServiceConfig.ConfigureFormation, (fs) => {
        A.forSvc(A.ServiceConfig.PetDictionaryDataService, (ds) => {
          try {
            const r = fs.getFormationObjByTeamId(teamId);
            if (!r) {
              finish({ ok: false, teamId, error: '敌方队伍配置为空' });
              return;
            }
            const ps = String(r.ps || '').split('#');
            const byId = {};
            (r.pets || []).forEach((p) => { byId[p.id] = p; });
            const pose = [];
            for (let i = 0; i < ps.length; i++) {
              const raw = ps[i];
              const v = parseInt(raw, 10);
              const ent = { slot: i + 1, raw, pet: null };
              if (v > 0 && byId[v]) {
                const p = byId[v];
                let d = null;
                try { d = ds.getDataItemByRaceId(p.r); } catch (e) {}
                ent.pet = {
                  teamPetId: p.id,
                  raceId: p.r,
                  name: (d && (d._orgName || d.name)) || p.n || '',
                  attr: (d && (d._att1Desc || d.att1Desc || d._attribute1)) || '',
                  job: d ? (d._job !== undefined ? d._job : (d.job !== undefined ? d.job : null)) : null,
                  pos: (d && (d._positionDesc || d.positionDesc)) || ''
                };
              }
              pose.push(ent);
            }
            finish({
              ok: true,
              teamId,
              ps: r.ps,
              heroSkill: r.heroSkill,
              pcs: r.pcs,
              transformSkill: r.transformSkill,
              addpi: r.addpi,
              pose
            });
          } catch (e) {
            finish({ ok: false, teamId, error: String((e && e.message) || e) });
          }
        });
      });
    } catch (e) {
      finish({ ok: false, teamId, error: String((e && e.message) || e) });
    }
  });
})()
""".replace("__TEAM_ID__", json.dumps(tid))


def build_formation_js(
    ps: str,
    wait_ms: int = 10000,
    *,
    hero_skill: int | None = None,
    psychics_skill: int | None = None,
    affix_attribute_id: int | None = None,
    transform_target: int | None = None,
) -> str:
    """把指定 9 槽阵型串写入当前阵型（FormationService 2_2_14），回读并校验。

    省略 hero_skill / psychics_skill / affix_attribute_id 时沿用当前阵型；
    传入时一并写入，避免换阵后英雄技或阵法属性被静默清空。
    transform_target 非空时把当前阵型的赋能技指定到该精灵实例 id（写入 tsd 目标）。
    """
    text = str(ps or "").strip()
    parts = text.split("#") if text else []
    if len(parts) != 9 or not all(p.isdigit() for p in parts):
        raise ConfigError(f"阵型串格式应为 9 段数字：{ps!r}")
    if affix_attribute_id is not None and not (0 <= int(affix_attribute_id) <= 9):
        raise ConfigError(f"阵法属性 id 应为 0..9：{affix_attribute_id!r}")
    if transform_target is not None and int(transform_target) <= 0:
        raise ConfigError(f"赋能技目标精灵 id 应为正整数：{transform_target!r}")
    cfg = {
        "ps": text,
        "waitMs": max(1000, int(wait_ms)),
        "heroSkill": int(hero_skill) if hero_skill is not None else None,
        "psychicsSkill": int(psychics_skill) if psychics_skill is not None else None,
        "affixAttributeId": int(affix_attribute_id) if affix_attribute_id is not None else None,
        "transformTarget": int(transform_target) if transform_target is not None else None,
    }
    return r"""
(async () => {
  return await new Promise((resolve) => {
    const A = window.AQLib;
    const cfg = __CONFIG__;
    const sock = A && A.SocketClient && A.SocketClient.instance;
    if (!sock) { resolve({ ok: false, error: 'SocketClient 未就绪', svc_ps: null }); return; }
    try {
      if (typeof A.forSvc !== 'function') throw new Error('AQLib.forSvc 不可用');
      A.forSvc(A.ServiceConfig.FormationService, (svc) => {
        let done = false;
        let timer = null;
        function finish(extra) {
          if (done) return;
          done = true;
          try { sock.removeEventListener('2_2_14', onEvt); } catch (e) {}
          if (timer) clearTimeout(timer);
          setTimeout(() => {
            try {
              const f = svc.getCurrentFormation();
              const got = String(f.ps || '');
              const matched = got === String(cfg.ps);
              const gotTransform = (f && typeof f.transformSkillToString === 'function') ? String(f.transformSkillToString()) : '';
              const evtFl = extra && extra.params && Array.isArray(extra.params.fl) ? extra.params.fl : [];
              const evtTsd = evtFl.length && evtFl[0] ? String(evtFl[0].tsd || '') : '';
              const transformNeedle = cfg.transformTarget === null ? '' : ('&' + cfg.transformTarget + ':0');
              const transformMatched = cfg.transformTarget === null
                || gotTransform.indexOf(transformNeedle) >= 0 || evtTsd.indexOf(transformNeedle) >= 0;
              resolve(Object.assign({
                ok: matched && transformMatched && !(extra && extra.error),
                svc_ps: got,
                svc_power: svc.formationBattlePower,
                svc_hero_skill: f.heroSkill,
                svc_psychics_skill: f.psychicsSkill,
                svc_affix: f.affixAttributeId,
                svc_transform: gotTransform,
                event_transform: evtTsd,
                error: (extra && extra.error) || (matched ? null : 'readback-mismatch')
                  || (transformMatched ? null : 'transform-readback-mismatch'),
              }, extra || {}));
            } catch (e) {
              resolve({ ok: false, svc_ps: null, error: String((e && e.message) || e) });
            }
          }, 500);
        }
        function onEvt(ev) {
          const p = (ev && ev.params) ? ev.params : null;
          finish({ event: true, params: p });
        }
        try {
          const f0 = svc.getCurrentFormation();
          const planId = svc.getCurrentFormationPlanId();
          sock.addEventListener('2_2_14', onEvt, null);
          timer = setTimeout(() => finish({ timeout: true, error: 'timeout' }), cfg.waitMs);
          let transform = (f0 && typeof f0.transformSkillToString === 'function') ? f0.transformSkillToString() : '';
          if (cfg.transformTarget !== null) {
            let skillId = 0;
            try {
              const ti = f0.transformSkillInfo || f0._transformSkillInfo;
              skillId = Number((ti && (ti.transformSkill || ti._transformSkill)) || 0);
            } catch (e) {}
            if (!(skillId > 0)) skillId = parseInt(String(transform).split('&')[0], 10) || 0;
            if (!(skillId > 0)) throw new Error('当前阵型没有可指定的赋能技');
            transform = String(skillId) + '&' + cfg.transformTarget + ':0';
          }
          const heroSkill = cfg.heroSkill !== null ? cfg.heroSkill : f0.heroSkill;
          const psychicsSkill = cfg.psychicsSkill !== null ? cfg.psychicsSkill : f0.psychicsSkill;
          const affixAttributeId = cfg.affixAttributeId !== null ? cfg.affixAttributeId : f0.affixAttributeId;
          svc.setFormPositionWithPlans(
            [f0.id], [planId], [cfg.ps],
            [affixAttributeId], [heroSkill], [psychicsSkill], [transform]
          );
        } catch (e) {
          finish({ error: String((e && e.message) || e) });
        }
      });
    } catch (e) {
      resolve({ ok: false, svc_ps: null, error: String((e && e.message) || e) });
    }
  });
})()
""".replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False))
