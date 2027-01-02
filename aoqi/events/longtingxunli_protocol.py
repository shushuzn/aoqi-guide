"""龙庭巡礼协议常量与 JS 构造（从 longtingxunli.py 拆出）。"""
from __future__ import annotations

import json
from typing import Any

CMD_INFO = "1008_20261231_ltxl_0_0"


CMD_BUY_ENERGY = "1008_20261231_ltxl_0_1"


CMD_CLAIM_SCORE = "1008_20261231_ltxl_0_6"


CMD_CREATE_TEAM = "1008_20261231_ltxl_1_1"


CMD_DISMISS_TEAM = "1008_20261231_ltxl_1_2"


CMD_PUBLIC_TEAM = "1008_20261231_ltxl_1_3"


CMD_RANDOM_JOIN = "1008_20261231_ltxl_1_6"


CMD_EXIT_TEAM = "1008_20261231_ltxl_1_7"


CMD_FIGHT = "1008_20261231_ltxl_1_8"


EVENT_FIGHT_RESULT = "1008_20261231_ltxl_1_10"


EVENT_TEAM_CHANGED = "1008_20261231_ltxl_1_9"


COMMANDS = {
    "info": CMD_INFO,
    "create-team": CMD_CREATE_TEAM,
    "fight": CMD_FIGHT,
    "claim-score": CMD_CLAIM_SCORE,
    "dismiss-team": CMD_DISMISS_TEAM,
    "public-team": CMD_PUBLIC_TEAM,
    "random-join": CMD_RANDOM_JOIN,
    "assist": CMD_RANDOM_JOIN,
    "exit-team": CMD_EXIT_TEAM,
}


OPS = tuple(COMMANDS)


MAX_ENERGY = 400


ENERGY_RECOVER_TIME = 108


FIGHT_CD_MS = 20000


TICKET_IDS = (3305, 3306)


TICKET_NAMES = {3305: "普通门票", 3306: "高级门票"}


TICKET_CONFIG_IDS = {3305: 1, 3306: 2}


def build_state_js(wait_ms: int = 15000) -> str:
    """读取 ltxl 状态、门票数量、当前阵型时代与服务器时间（只读）。"""
    cmd_js = json.dumps(CMD_INFO)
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
  const on = (e) => finish((e && e.params) ? e.params : e);
  const timer = setTimeout(() => finish({{ __timeout: true }}), {max(1, int(wait_ms))});
  try {{
    sock.addEventListener({cmd_js}, on);
    sock.sendXtMessage(A.ExtMap.getExtNameFromCmd({cmd_js}), {cmd_js}, {{}});
  }} catch (err) {{
    finish({{ __error: String(err && err.message || err) }});
  }}
}}))().then(async (info) => {{
  if (!info || info.__error || info.__timeout) return info;
  const A = window.AQLib;
  const SC = A && A.ServiceContainer;
  const out = {{ info, items: {{}}, formation: null, userId: null, serverNow: 0 }};
  try {{
    out.serverNow = (A.DateUtil && typeof A.DateUtil.getServerTimeInMS === 'function')
      ? Number(A.DateUtil.getServerTimeInMS()) : Date.now();
  }} catch (e) {{ out.serverNow = Date.now(); }}
  try {{ out.userId = Number(A.UserInfo && A.UserInfo.userId) || null; }} catch (e) {{}}
  for (let attempt = 0; attempt < 30; attempt++) {{
    try {{
      const isvc = SC && SC.getService('ItemService');
      const i3305 = isvc && isvc.getItemById(3305);
      const i3306 = isvc && isvc.getItemById(3306);
      if (i3305 && i3306) {{
        out.items['3305'] = Number(isvc.getMyItemQuantityById(3305)) || 0;
        out.items['3306'] = Number(isvc.getMyItemQuantityById(3306)) || 0;
        break;
      }}
    }} catch (e) {{}}
    await new Promise((r) => setTimeout(r, 300));
  }}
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
    """发送单个写命令并等待同命令回包（不自动重试）。"""
    cmd_js = json.dumps(cmd)
    payload_js = json.dumps(payload, ensure_ascii=False)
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
  const on = (e) => finish((e && e.params) ? e.params : e);
  const timer = setTimeout(() => finish({{ __timeout: true }}), {max(1, int(wait_ms))});
  try {{
    const payload = {payload_js};
    try {{
      if (A.ActUtil && typeof A.ActUtil.getNewChangeSetId === 'function') {{
        payload.ci = A.ActUtil.getNewChangeSetId();
      }}
    }} catch (e) {{}}
    sock.addEventListener(cmd, on);
    sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, payload);
  }} catch (err) {{
    finish({{ __error: String(err && err.message || err) }});
  }}
}}))()"""


def build_fight_js(team_id: str | int, use_system_training: bool, wait_ms: int = 30000) -> str:
    """发送 1_8 队伍挑战，并等待 1_10 战斗结果事件。"""
    cmd_js = json.dumps(CMD_FIGHT)
    ev_js = json.dumps(EVENT_FIGHT_RESULT)
    id_js = json.dumps(team_id)
    use_js = "true" if use_system_training else "false"
    return f"""(() => new Promise((resolve) => {{
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) {{ resolve({{ __error: 'SocketClient 未就绪' }}); return; }}
  const cmd = {cmd_js};
  const ev = {ev_js};
  const teamId = {id_js};
  let done = false;
  let ack = null;
  let result = null;
  const finish = (extra) => {{
    if (done) return;
    done = true;
    try {{ sock.removeEventListener(cmd, onAck); }} catch (e) {{}}
    try {{ sock.removeEventListener(ev, onResult); }} catch (e) {{}}
    clearTimeout(timer);
    clearTimeout(ackTimer);
    resolve(Object.assign({{ ack, result }}, extra || {{}}));
  }};
  const onAck = (e) => {{
    ack = (e && e.params) ? e.params : e;
    if (ack && ack.r !== undefined && Number(ack.r) !== 1 && !ack.br) {{
      ackTimer = setTimeout(() => finish({{ __ackError: true }}), 200);
    }}
  }};
  const onResult = (e) => {{
    const p = (e && e.params) ? e.params : e;
    if (!p || p.id === undefined || String(p.id) !== String(teamId)) return;
    result = p;
    finish();
  }};
  let timer = setTimeout(() => finish({{ __timeout: true }}), {max(1, int(wait_ms))});
  let ackTimer = null;
  try {{
    const payload = {{ id: teamId, use: {use_js} }};
    try {{
      if (A.ActUtil && typeof A.ActUtil.getNewChangeSetId === 'function') {{
        payload.ci = A.ActUtil.getNewChangeSetId();
      }}
    }} catch (e) {{}}
    sock.addEventListener(cmd, onAck);
    sock.addEventListener(ev, onResult);
    sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, payload);
  }} catch (err) {{
    finish({{ __error: String(err && err.message || err) }});
  }}
}}))()"""


def build_random_join_js(star: int = -1, wait_ms: int = 30000) -> str:
    """发送 1_6 随机匹配，并等待 1_9 中的 team 事件。"""
    cmd_js = json.dumps(CMD_RANDOM_JOIN)
    ev_js = json.dumps(EVENT_TEAM_CHANGED)
    star_js = int(star)
    return f"""(() => new Promise((resolve) => {{
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) {{ resolve({{ __error: 'SocketClient 未就绪' }}); return; }}
  const cmd = {cmd_js};
  const ev = {ev_js};
  let done = false;
  let ack = null;
  let result = null;
  const finish = (extra) => {{
    if (done) return;
    done = true;
    try {{ sock.removeEventListener(cmd, onAck); }} catch (e) {{}}
    try {{ sock.removeEventListener(ev, onTeam); }} catch (e) {{}}
    clearTimeout(timer);
    resolve(Object.assign({{ ack, result }}, extra || {{}}));
  }};
  const onAck = (e) => {{
    ack = (e && e.params) ? e.params : e;
    if (ack && ack.r !== undefined && Number(ack.r) !== 1) {{
      setTimeout(() => finish({{ __ackError: true }}), 200);
    }}
  }};
  const onTeam = (e) => {{
    const p = (e && e.params) ? e.params : e;
    if (!p || p.team == null) return;
    result = p;
    finish();
  }};
  const timer = setTimeout(() => finish({{ __timeout: true }}), {max(1, int(wait_ms))});
  try {{
    const payload = {{ s: {star_js} }};
    try {{
      if (A.ActUtil && typeof A.ActUtil.getNewChangeSetId === 'function') {{
        payload.ci = A.ActUtil.getNewChangeSetId();
      }}
    }} catch (e) {{}}
    sock.addEventListener(cmd, onAck);
    sock.addEventListener(ev, onTeam);
    sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(cmd), cmd, payload);
  }} catch (err) {{
    finish({{ __error: String(err && err.message || err) }});
  }}
}}))()"""


def build_assist_js(count: int = 1, use: bool = True, wait_ms: int = 30000) -> str:
    """在同一页面会话内完成随机匹配并连续挑战：1_6 → 1_9 team → 1_8/1_10。"""
    join_cmd = json.dumps(CMD_RANDOM_JOIN)
    ev_join = json.dumps(EVENT_TEAM_CHANGED)
    fight_cmd = json.dumps(CMD_FIGHT)
    ev_fight = json.dumps(EVENT_FIGHT_RESULT)
    cost_map = json.dumps({str(k): int(v.get("costEnergy") or 0) for k, v in BOSS_PLANS.items()})
    return f"""(async () => {{
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) return {{ __error: 'SocketClient 未就绪' }};
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const joinCmd = {join_cmd};
  const evJoin = {ev_join};
  const fightCmd = {fight_cmd};
  const evFight = {ev_fight};
  const costMap = {cost_map};
  const cleanTeam = (t) => ({{
    id: t.id, m: t.m, s: t.s, isp: !!t.isp, mft: t.mft, bd: t.bd,
    tm: (t.tm || []).map((x) => ({{ ui: x.ui, nn: x.nn, isl: !!x.isl, d: x.d }})),
  }});
  const join = await new Promise((resolve) => {{
    let done = false, ack = null, result = null;
    const finish = (extra) => {{
      if (done) return; done = true;
      try {{ sock.removeEventListener(joinCmd, onAck); }} catch (e) {{}}
      try {{ sock.removeEventListener(evJoin, onTeam); }} catch (e) {{}}
      clearTimeout(timer); clearTimeout(ackTimer);
      resolve(Object.assign({{ ack, result }}, extra || {{}}));
    }};
    const onAck = (e) => {{
      ack = (e && e.params) ? e.params : e;
      if (ack && ack.r !== undefined && Number(ack.r) !== 1) ackTimer = setTimeout(() => finish({{ __ackError: true }}), 200);
    }};
    const onTeam = (e) => {{
      const p = (e && e.params) ? e.params : e;
      if (!p || p.team == null) return;
      result = p; finish();
    }};
    let timer = setTimeout(() => finish({{ __timeout: true }}), {max(1, int(wait_ms))});
    let ackTimer = null;
    try {{
      const payload = {{ s: -1 }};
      try {{
        if (A.ActUtil && typeof A.ActUtil.getNewChangeSetId === 'function') {{
          payload.ci = A.ActUtil.getNewChangeSetId();
        }}
      }} catch (e) {{}}
      sock.addEventListener(joinCmd, onAck);
      sock.addEventListener(evJoin, onTeam);
      sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(joinCmd), joinCmd, payload);
    }} catch (err) {{ finish({{ __error: String(err && err.message || err) }}); }}
  }});
  const jres = join.result || {{}};
  if (!jres.team) return {{ join: {{ ack: join.ack, __timeout: !!join.__timeout, __error: join.__error || null }}, fights: [] }};
  const teamRaw = jres.team;
  const team = cleanTeam(teamRaw);
  const teamId = team.id;
  const planIndex = Number(team.m) || 0;
  const fights = [];
  for (let i = 0; i < {int(count)}; i++) {{
    if (i > 0) await wait(21000);
    const fr = await new Promise((resolve) => {{
      let done = false, ack = null, result = null;
      const finish = (extra) => {{
        if (done) return; done = true;
        try {{ sock.removeEventListener(fightCmd, onAck); }} catch (e) {{}}
        try {{ sock.removeEventListener(evFight, onResult); }} catch (e) {{}}
        clearTimeout(timer); clearTimeout(ackTimer);
        resolve(Object.assign({{ ack, result }}, extra || {{}}));
      }};
      const onAck = (e) => {{
        ack = (e && e.params) ? e.params : e;
        if (ack && ack.r !== undefined && Number(ack.r) !== 1) ackTimer = setTimeout(() => finish({{ __ackError: true }}), 200);
      }};
      const onResult = (e) => {{
        const p = (e && e.params) ? e.params : e;
        if (!p || p.id === undefined || String(p.id) !== String(teamId)) return;
        result = p; finish();
      }};
      let timer = setTimeout(() => finish({{ __timeout: true }}), {max(1, int(wait_ms))});
      let ackTimer = null;
      try {{
        const payload = {{ id: teamId, use: {json.dumps(bool(use))} }};
        try {{
          if (A.ActUtil && typeof A.ActUtil.getNewChangeSetId === 'function') {{
            payload.ci = A.ActUtil.getNewChangeSetId();
          }}
        }} catch (e) {{}}
        sock.addEventListener(fightCmd, onAck);
        sock.addEventListener(evFight, onResult);
        sock.sendXtMessage(A.ExtMap.getExtNameFromCmd(fightCmd), fightCmd, payload);
      }} catch (err) {{ finish({{ __error: String(err && err.message || err) }}); }}
    }});
    const raw = fr.result || fr.ack || null;
    const clean = raw && typeof raw === 'object' ? {{
      _cmd: raw._cmd, r: raw.r, id: raw.id, isw: raw.isw, isbe: raw.isbe,
      bd: raw.bd, tm: raw.tm, score: raw.score, energy: raw.energy,
      hasBr: raw.br != null,
    }} : raw;
    fights.push({{
      ack: fr.ack || null, result: clean,
      __timeout: !!fr.__timeout, __error: fr.__error || null, __ackError: !!fr.__ackError,
    }});
    if (fr.__timeout || fr.__error || fr.__ackError) break;
    if (clean && (clean.isw || clean.isbe || !clean.hasBr)) break;
  }}
  return {{ joinAck: join.ack || null, team, planIndex, costEnergy: Number(costMap[String(planIndex)] || 0), fights }};
}})()"""


BOSS_PLANS: dict[int, dict[str, Any]] = {
    1: {"name": "黄金", "teamId": 30001, "maxHp": 2000000000, "score": 1900, "leaderScore": 5000,
        "bonusEnergy": 80, "costEnergy": 20, "seasonLevel": 25},
    2: {"name": "希望", "teamId": 30013, "maxHp": 2000000000, "score": 1900, "leaderScore": 5000,
        "bonusEnergy": 80, "costEnergy": 20, "seasonLevel": 33},
    3: {"name": "薄伽丘", "teamId": 30003, "maxHp": 2000000000, "score": 1900, "leaderScore": 5000,
        "bonusEnergy": 80, "costEnergy": 20, "seasonLevel": 25},
    4: {"name": "时空", "teamId": 30004, "maxHp": 2000000000, "score": 1900, "leaderScore": 5000,
        "bonusEnergy": 80, "costEnergy": 20, "seasonLevel": 25},
    5: {"name": "次元", "teamId": 30005, "maxHp": 2000000000, "score": 1900, "leaderScore": 5000,
        "bonusEnergy": 80, "costEnergy": 20, "seasonLevel": 25},
    6: {"name": "秩序", "teamId": 30006, "maxHp": 2000000000, "score": 1900, "leaderScore": 5000,
        "bonusEnergy": 80, "costEnergy": 20, "seasonLevel": 25},
    7: {"name": "王者", "teamId": 30011, "maxHp": 500000000, "score": 1900, "leaderScore": 5000,
        "bonusEnergy": 80, "costEnergy": 20, "seasonLevel": 25},
    8: {"name": "不休", "teamId": 30014, "maxHp": 2000000000, "score": 1900, "leaderScore": 5000,
        "bonusEnergy": 80, "costEnergy": 20, "seasonLevel": 33},
    9: {"name": "双生", "teamId": 30012, "maxHp": 2000000000, "score": 1900, "leaderScore": 5000,
        "bonusEnergy": 80, "costEnergy": 20, "seasonLevel": 25},
    10: {"name": "阿瑞斯", "teamId": 30007, "maxHp": 1000000000, "score": 1000, "leaderScore": 2500,
         "bonusEnergy": 18, "costEnergy": 15, "seasonLevel": 12},
    11: {"name": "修尔", "teamId": 30008, "maxHp": 1000000000, "score": 1000, "leaderScore": 2500,
         "bonusEnergy": 18, "costEnergy": 15, "seasonLevel": 12},
    12: {"name": "诺亚", "teamId": 30009, "maxHp": 1000000000, "score": 1000, "leaderScore": 2500,
         "bonusEnergy": 18, "costEnergy": 15, "seasonLevel": 12},
    13: {"name": "玻丽娅", "teamId": 30010, "maxHp": 500000000, "score": 500, "leaderScore": 1000,
         "bonusEnergy": 12, "costEnergy": 12, "seasonLevel": 5},
}


SCORE_REWARDS: list[dict[str, Any]] = [
    {"serverId": 1, "threshold": 1000, "desc": "龙元*250", "materialId": 3304, "amount": 250},
    {"serverId": 2, "threshold": 3000, "desc": "龙元*500", "materialId": 3304, "amount": 500},
    {"serverId": 3, "threshold": 5000, "desc": "龙元*500", "materialId": 3304, "amount": 500},
    {"serverId": 4, "threshold": 10000, "desc": "龙元*1250", "materialId": 3304, "amount": 1250},
    {"serverId": 5, "threshold": 20000, "desc": "龙元*2500", "materialId": 3304, "amount": 2500},
    {"serverId": 6, "threshold": 30000, "desc": "龙元*2500", "materialId": 3304, "amount": 2500},
    {"serverId": 7, "threshold": 40000, "desc": "龙元*2500", "materialId": 3304, "amount": 2500},
    {"serverId": 8, "threshold": 50000, "desc": "龙元*2500", "materialId": 3304, "amount": 2500},
    {"serverId": 9, "threshold": 60000, "desc": "龙元*2500", "materialId": 3304, "amount": 2500},
    {"serverId": 10, "threshold": 70000, "desc": "龙元*2500", "materialId": 3304, "amount": 2500},
    {"serverId": 11, "threshold": 80000, "desc": "龙元*2500", "materialId": 3304, "amount": 2500},
    {"serverId": 12, "threshold": 90000, "desc": "龙元*2500", "materialId": 3304, "amount": 2500},
    {"serverId": 13, "threshold": 100000, "desc": "龙元*2500", "materialId": 3304, "amount": 2500},
]
