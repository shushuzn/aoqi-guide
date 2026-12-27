#!/usr/bin/env python3
"""奥奇传说 H5 活动奖励只读预览与固定奖励领取接口包装。

默认只做只读查询：接收当前账号的「五日目标 / 关注Bilibili / 回归豪礼签到 /
回归豪礼收集奖励」状态，列出可领取项并写入仓库外 JSON。只有显式 `--apply`
并点名 `--activities` 时才调用对应领取接口，相邻请求节流、任一步失败即停，
最后重新查询状态逐项校验是否真的到账。

硬约束：
- 仅支持固定奖励（Material 类）；遇到 Choice / 任选 / 自选奖励（例如回归签到
  第 3 天「指定精灵神运极品」）只标记为 `needsSelect`，不自动领取，必须另走
  `aoqi-op-guard.py` 的 `kind: select` 门禁与用户确认流程。
- 默认走已登录页面的 CDP；`--headless` 会另起登录并可能顶号，仅用户允许时使用。
- 结果只写仓库外，禁止提交账号数据。
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-activity.json")
SUPPORTED = ["fiveday", "bilibili", "reback-login", "reback-collect"]

# 五日目标任务规则：来自官方 FiveDayGoalConfig（2026-12-25 版本）。
# 只包含普通任务奖励（1-52，不含 46/47 的累计大奖）。
FDG_TASKS = [
    {"id": 1, "need": 1, "tab": 1, "disabled": False},
    {"id": 2, "need": 5, "tab": 1, "disabled": True},
    {"id": 3, "need": 1, "tab": 1, "disabled": False},
    {"id": 4, "need": 100, "tab": 1, "disabled": False},
    {"id": 5, "need": 3, "tab": 1, "disabled": False},
    {"id": 6, "need": 3, "tab": 1, "disabled": False},
    {"id": 7, "need": 50000, "tab": 1, "disabled": False},
    {"id": 8, "need": 8, "tab": 1, "disabled": False},
    {"id": 9, "need": 5, "tab": 1, "disabled": False},
    {"id": 48, "need": 1, "tab": 1, "disabled": False},
    {"id": 10, "need": 1, "tab": 2, "disabled": False},
    {"id": 11, "need": 1, "tab": 2, "disabled": False},
    {"id": 12, "need": 4, "tab": 2, "disabled": False},
    {"id": 13, "need": 3, "tab": 2, "disabled": False},
    {"id": 14, "need": 20, "tab": 2, "disabled": False},
    {"id": 15, "need": 2, "tab": 2, "disabled": False},
    {"id": 16, "need": 5, "tab": 2, "disabled": False},
    {"id": 17, "need": 10, "tab": 2, "disabled": True},
    {"id": 18, "need": 5, "tab": 2, "disabled": False},
    {"id": 49, "need": 2, "tab": 2, "disabled": False},
    {"id": 19, "need": 600, "tab": 3, "disabled": False},
    {"id": 20, "need": 15, "tab": 3, "disabled": False},
    {"id": 21, "need": 15, "tab": 3, "disabled": True},
    {"id": 22, "need": 10, "tab": 3, "disabled": False},
    {"id": 23, "need": 3, "tab": 3, "disabled": False},
    {"id": 24, "need": 1, "tab": 3, "disabled": False},
    {"id": 25, "need": 10, "tab": 3, "disabled": False},
    {"id": 26, "need": 5, "tab": 3, "disabled": False},
    {"id": 27, "need": 200, "tab": 3, "disabled": False},
    {"id": 50, "need": 1, "tab": 3, "disabled": False},
    {"id": 28, "need": 8, "tab": 4, "disabled": False},
    {"id": 29, "need": 1200, "tab": 4, "disabled": False},
    {"id": 30, "need": 1, "tab": 4, "disabled": False},
    {"id": 31, "need": 1, "tab": 4, "disabled": False},
    {"id": 32, "need": 1, "tab": 4, "disabled": False},
    {"id": 33, "need": 1, "tab": 4, "disabled": False},
    {"id": 34, "need": 200000, "tab": 4, "disabled": False},
    {"id": 35, "need": 15, "tab": 4, "disabled": False},
    {"id": 36, "need": 40, "tab": 4, "disabled": False},
    {"id": 37, "need": 13, "tab": 5, "disabled": False},
    {"id": 38, "need": 1, "tab": 5, "disabled": False},
    {"id": 39, "need": 3, "tab": 5, "disabled": False},
    {"id": 40, "need": 1, "tab": 5, "disabled": True},
    {"id": 41, "need": 20, "tab": 5, "disabled": False},
    {"id": 42, "need": 1, "tab": 5, "disabled": False},
    {"id": 43, "need": 200, "tab": 5, "disabled": False},
    {"id": 44, "need": 2, "tab": 5, "disabled": False},
    {"id": 45, "need": 25, "tab": 5, "disabled": True},
    {"id": 51, "need": 2, "tab": 5, "disabled": False},
    {"id": 52, "need": 12, "tab": 5, "disabled": False},
]

# 关注 Bilibili 活动（ClientSA 5157）粉丝数门槛与奖励档位索引（bi=0..4）。
BILI_PRIZES = [
    {"bi": 0, "need": 360000, "desc": "36万粉丝奖励"},
    {"bi": 1, "need": 363000, "desc": "36.3万粉丝奖励"},
    {"bi": 2, "need": 366000, "desc": "36.6万粉丝奖励"},
    {"bi": 3, "need": 369000, "desc": "36.9万粉丝奖励"},
    {"bi": 4, "need": 372000, "desc": "37.2万粉丝奖励"},
]

# 回归豪礼 TAB2 回归签到（1039_0_*）：day 1-14；Choice 奖励不自动领取。
REBACK_LOGIN_RULES = [
    {"index": 0, "day": 1, "desc": "通灵师任选", "choice": True},
    {"index": 1, "day": 2, "desc": "随机红色星神", "choice": False},
    {"index": 2, "day": 3, "desc": "指定精灵神运极品", "choice": True},
    {"index": 3, "day": 4, "desc": "养成道具", "choice": False},
    {"index": 4, "day": 5, "desc": "养成道具", "choice": False},
    {"index": 5, "day": 6, "desc": "养成道具", "choice": False},
    {"index": 6, "day": 7, "desc": "四大年费任选", "choice": True},
    {"index": 7, "day": 8, "desc": "养成道具", "choice": False},
    {"index": 8, "day": 9, "desc": "随机红色星神", "choice": False},
    {"index": 9, "day": 10, "desc": "指定精灵神运极品", "choice": True},
    {"index": 10, "day": 11, "desc": "养成道具", "choice": False},
    {"index": 11, "day": 12, "desc": "养成道具", "choice": False},
    {"index": 12, "day": 13, "desc": "养成道具", "choice": False},
    {"index": 13, "day": 14, "desc": "红星+神源兽", "choice": False},
]

# 回归豪礼 TAB5 收集奖励（1039_2_*）当前账号档位 lv=4 的阈值与奖励。
REBACK_COLLECT_RULES = {
    4: [
        {"index": 0, "need": 30, "desc": "经验*10000000"},
        {"index": 1, "need": 60, "desc": "金币*240000"},
        {"index": 2, "need": 90, "desc": "元魂觉醒碎片*200"},
        {"index": 3, "need": 120, "desc": "源兽经验*9000"},
        {"index": 4, "need": 150, "desc": "聚星石*400"},
        {"index": 5, "need": 180, "desc": "金豆*100000"},
        {"index": 6, "need": 210, "desc": "源兽碎片*200"},
        {"index": 7, "need": 240, "desc": "星神经验*200000"},
        {"index": 8, "need": 270, "desc": "元魂经验*800"},
        {"index": 9, "need": 300, "desc": "源兽碎片*200"},
        {"index": 10, "need": 330, "desc": "神觉水晶*150"},
        {"index": 11, "need": 360, "desc": "聚星精华*150"},
        {"index": 12, "need": 390, "desc": "聚星结晶*200"},
        {"index": 13, "need": 420, "desc": "拓星精华*50"},
        {"index": 14, "need": 450, "desc": "金币*240000"},
        {"index": 15, "need": 480, "desc": "源兽碎片*200"},
    ],
}

ACTIVITY_JS_TEMPLATE = r"""
(async () => {
  const A = window.AQLib;
  const cfg = __CONFIG__;
  const APPLY = !!cfg.apply;
  const throttleMs = Math.max(0, Number(cfg.throttleMs) || 0);
  const waitMs = Math.max(1000, Number(cfg.waitMs) || 8000);
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const out = { applied: APPLY, activities: {}, errors: [] };

  function nowIso() { return new Date().toISOString(); }
  function freshCi() {
    if (!A.ActUtil || typeof A.ActUtil.getNewChangeSetId !== 'function') {
      throw new Error('AQLib.ActUtil.getNewChangeSetId 不可用');
    }
    return A.ActUtil.getNewChangeSetId();
  }
  function respOk(r) {
    if (!r || r.__timeout || r.__error) return false;
    if (r.r === undefined || r.r === null) return true;
    return Number(r.r) === 1;
  }
  function respErr(r) {
    if (!r) return 'empty response';
    if (r.__timeout) return 'timeout';
    if (r.__error) return String(r.__error);
    if (r.$ !== undefined) return 'server $=' + String(r.$);
    if (r.r !== undefined && r.r !== null && Number(r.r) !== 1) return 'server r=' + String(r.r);
    return 'unknown';
  }
  // 直接监听 socket 回包，避免错误响应不触发回调导致一直等待。
  function xt(cmd, payload) {
    return new Promise((resolve) => {
      const sock = A.SocketClient.instance;
      let done = false;
      const cleanup = () => {
        try { sock.removeEventListener(cmd, on); } catch (e) {}
        clearTimeout(t);
      };
      const on = (e) => {
        if (done) return;
        done = true;
        cleanup();
        resolve((e && e.params) ? e.params : (e || {}));
      };
      const t = setTimeout(() => {
        if (done) return;
        done = true;
        cleanup();
        resolve({ __timeout: true });
      }, waitMs);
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

  // ---------- 五日目标 ----------
  async function fdgRead() {
    const raw = await xt('1008_20211105_fdt_0', null);
    if (!respOk(raw)) throw new Error('五日目标 getInfo 失败: ' + respErr(raw));
    const rules = cfg.fdgTasks;
    const claimable = [];
    for (const rule of rules) {
      const st = raw['p' + rule.id] || {};
      const cp = Number(st.cp || 0);
      if (!rule.disabled && !st.hg && cp >= rule.need) claimable.push(rule.id);
    }
    return { raw: raw, claimable: claimable };
  }
  async function runFiveday() {
    const act = { activity: 'fiveday', ok: false, initial: null, claimable: [], claimed: [], failed: null, final: null };
    try {
      const st0 = await fdgRead();
      act.initial = { claimableCount: st0.claimable.length, claimableIds: st0.claimable };
      act.claimable = st0.claimable;
      const done = new Set();
      if (APPLY) {
        for (const pid of st0.claimable) {
          const payload = { id: pid, ci: freshCi(), ch: 0 };
          const resp = await xt('1008_20211105_fdt_1', payload);
          act.claims = act.claims || [];
          act.claims.push({ id: pid, ok: respOk(resp), resp: resp });
          if (!respOk(resp)) {
            act.failed = { id: pid, error: respErr(resp), resp: resp };
            break;
          }
          done.add(pid);
          if (throttleMs > 0) await sleep(throttleMs);
        }
        if (!act.failed) {
          const st1 = await fdgRead();
          const left = st1.claimable.filter((id) => done.has(id));
          act.final = { claimableCount: st1.claimable.length, claimableIds: st1.claimable };
          if (left.length) {
            act.failed = { id: left[0], error: '未在重读状态中变为已领: ' + left.join(',') };
          }
          act.claimed = Array.from(done).filter((id) => !st1.claimable.includes(id));
        } else {
          const st1 = await fdgRead();
          act.final = { claimableCount: st1.claimable.length, claimableIds: st1.claimable };
          act.claimed = Array.from(done).filter((id) => !st1.claimable.includes(id));
        }
      }
      act.ok = !act.failed;
    } catch (e) {
      act.failed = { error: (e && e.message) || String(e) };
    }
    if (act.failed) out.errors.push('fiveday: ' + JSON.stringify(act.failed));
    out.activities.fiveday = act;
  }

  // ---------- 关注 Bilibili（ClientSA 5157） ----------
  async function biliRead() {
    const raw = await xt('1019_0', { ai: 5157 });
    if (!respOk(raw)) throw new Error('Bilibili getInfo 失败: ' + respErr(raw));
    const fans = Number(raw.bilibil || 0);
    const claimable = [];
    for (const p of cfg.biliPrizes) {
      const st = raw['b' + p.bi] || {};
      if (fans >= p.need && !st.oo) claimable.push(p.bi);
    }
    return { raw: raw, fans: fans, claimable: claimable };
  }
  async function runBilibili() {
    const act = { activity: 'bilibili', ok: false, initial: null, claimable: [], claimed: [], failed: null, final: null };
    try {
      const st0 = await biliRead();
      act.initial = { fans: st0.fans, claimableCount: st0.claimable.length, claimableIndices: st0.claimable };
      act.claimable = st0.claimable;
      const done = new Set();
      if (APPLY) {
        for (const bi of st0.claimable) {
          const payload = { bi: bi, ci: freshCi(), ai: 5157 };
          const resp = await xt('1019_1', payload);
          act.claims = act.claims || [];
          act.claims.push({ bi: bi, ok: respOk(resp), resp: resp });
          if (!respOk(resp)) {
            act.failed = { bi: bi, error: respErr(resp), resp: resp };
            break;
          }
          done.add(bi);
          if (throttleMs > 0) await sleep(throttleMs);
        }
        const st1 = await biliRead();
        act.final = { fans: st1.fans, claimableCount: st1.claimable.length, claimableIndices: st1.claimable };
        if (!act.failed) {
          const left = st1.claimable.filter((i) => done.has(i));
          if (left.length) act.failed = { bi: left[0], error: '未在重读状态中变为已领' };
        }
        act.claimed = Array.from(done).filter((i) => !st1.claimable.includes(i));
      }
      act.ok = !act.failed;
    } catch (e) {
      act.failed = { error: (e && e.message) || String(e) };
    }
    if (act.failed) out.errors.push('bilibili: ' + JSON.stringify(act.failed));
    out.activities.bilibili = act;
  }

  // ---------- 回归豪礼 TAB2 回归签到 ----------
  async function rLoginRead() {
    const raw = await xt('1039_0_0', null);
    if (!respOk(raw)) throw new Error('回归签到 getInfo 失败: ' + respErr(raw));
    const ld = Number(raw.ld || 0);
    const go = Array.isArray(raw.go) ? raw.go.map(Number) : [];
    const claimable = [];
    const needsSelect = [];
    for (const r of cfg.rebackLoginRules) {
      if (r.day <= ld && go.indexOf(r.index) < 0) {
        if (r.choice) needsSelect.push({ index: r.index, day: r.day, desc: r.desc });
        else claimable.push(r.index);
      }
    }
    return { raw: raw, ld: ld, go: go, claimable: claimable, needsSelect: needsSelect };
  }
  async function runRebackLogin() {
    const act = { activity: 'reback-login', ok: false, initial: null, claimable: [], needsSelect: [], claimed: [], failed: null, final: null };
    try {
      const st0 = await rLoginRead();
      act.initial = { ld: st0.ld, claimedIndices: st0.go, claimableCount: st0.claimable.length, needsSelectCount: st0.needsSelect.length };
      act.claimable = st0.claimable;
      act.needsSelect = st0.needsSelect;
      const done = new Set();
      if (APPLY) {
        for (const idx of st0.claimable) {
          const payload = { id: idx, ci: freshCi() };
          const resp = await xt('1039_0_1', payload);
          act.claims = act.claims || [];
          act.claims.push({ id: idx, ok: respOk(resp), resp: resp });
          if (!respOk(resp)) {
            act.failed = { id: idx, error: respErr(resp), resp: resp };
            break;
          }
          done.add(idx);
          if (throttleMs > 0) await sleep(throttleMs);
        }
        const st1 = await rLoginRead();
        act.final = { ld: st1.ld, claimedIndices: st1.go, claimableCount: st1.claimable.length, needsSelectCount: st1.needsSelect.length };
        if (!act.failed) {
          const left = st1.claimable.filter((i) => done.has(i));
          if (left.length) act.failed = { id: left[0], error: '未在重读状态中变为已领' };
        }
        act.claimed = Array.from(done).filter((i) => st1.go.indexOf(i) >= 0);
      }
      act.ok = !act.failed;
    } catch (e) {
      act.failed = { error: (e && e.message) || String(e) };
    }
    if (act.failed) out.errors.push('reback-login: ' + JSON.stringify(act.failed));
    out.activities['reback-login'] = act;
  }

  // ---------- 回归豪礼 TAB5 收集奖励 ----------
  async function rCollectRead() {
    const raw = await xt('1039_2_0', null);
    if (!respOk(raw)) throw new Error('回归收集奖励 getInfo 失败: ' + respErr(raw));
    const lv = Number(raw.lv || 0);
    const sl = Array.isArray(raw.sl) ? raw.sl.map(Number) : [];
    const total = sl.reduce((a, b) => a + (Number.isFinite(b) ? b : 0), 0);
    const pb = Array.isArray(raw.pb) ? raw.pb.map(Boolean) : [];
    const rules = cfg.rebackCollectRules[String(lv)];
    if (!rules) throw new Error('不支持的回归收集奖励档位 lv=' + lv);
    const claimable = [];
    for (const r of rules) {
      if (!pb[r.index] && total >= r.need) claimable.push(r.index);
    }
    return { raw: raw, lv: lv, total: total, pb: pb, claimable: claimable, rules: rules };
  }
  async function runRebackCollect() {
    const act = { activity: 'reback-collect', ok: false, initial: null, claimable: [], claimed: [], failed: null, final: null };
    try {
      const st0 = await rCollectRead();
      act.initial = { lv: st0.lv, totalScore: st0.total, claimedIndices: st0.pb.map((x, i) => x ? i : -1).filter((i) => i >= 0), claimableCount: st0.claimable.length, claimableIndices: st0.claimable };
      act.claimable = st0.claimable;
      act.items = st0.rules.filter((r) => st0.claimable.includes(r.index)).map((r) => ({ index: r.index, desc: r.desc, need: r.need }));
      const done = new Set();
      if (APPLY) {
        for (const idx of st0.claimable) {
          const payload = { id: idx, ci: freshCi() };
          const resp = await xt('1039_2_1', payload);
          act.claims = act.claims || [];
          act.claims.push({ id: idx, ok: respOk(resp), resp: resp });
          if (!respOk(resp)) {
            act.failed = { id: idx, error: respErr(resp), resp: resp };
            break;
          }
          done.add(idx);
          if (throttleMs > 0) await sleep(throttleMs);
        }
        const st1 = await rCollectRead();
        act.final = { lv: st1.lv, totalScore: st1.total, claimedIndices: st1.pb.map((x, i) => x ? i : -1).filter((i) => i >= 0), claimableCount: st1.claimable.length, claimableIndices: st1.claimable };
        if (!act.failed) {
          const left = st1.claimable.filter((i) => done.has(i));
          if (left.length) act.failed = { id: left[0], error: '未在重读状态中变为已领: ' + left.join(',') };
        }
        act.claimed = Array.from(done).filter((i) => st1.pb[i]);
      }
      act.ok = !act.failed;
    } catch (e) {
      act.failed = { error: (e && e.message) || String(e) };
    }
    if (act.failed) out.errors.push('reback-collect: ' + JSON.stringify(act.failed));
    out.activities['reback-collect'] = act;
  }

  try {
    if (cfg.activities.indexOf('fiveday') >= 0) await runFiveday();
    if (cfg.activities.indexOf('bilibili') >= 0) await runBilibili();
    if (cfg.activities.indexOf('reback-login') >= 0) await runRebackLogin();
    if (cfg.activities.indexOf('reback-collect') >= 0) await runRebackCollect();
    out.finishedAt = nowIso();
    out.ok = out.errors.length === 0;
  } catch (e) {
    out.errors.push('fatal: ' + ((e && e.message) || String(e)));
    out.ok = false;
  }
  return out;
})()
"""


def load_api_module():
    path = os.path.join(HERE, "aoqi-api.py")
    spec = importlib.util.spec_from_file_location("aoqi_api_for_activity", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def parse_activities(value: str | None) -> list[str]:
    if not value:
        return list(SUPPORTED)
    names = [x.strip() for x in str(value).replace("，", ",").split(",") if x.strip()]
    if not names:
        raise SystemExit("--activities 不能为空")
    bad = [x for x in names if x not in SUPPORTED]
    if bad:
        raise SystemExit(f"不支持的活动：{', '.join(bad)}（可选：{', '.join(SUPPORTED)}）")
    out: list[str] = []
    for n in names:
        if n not in out:
            out.append(n)
    return out


def build_activity_js(activities: list[str], apply: bool, throttle_ms: int, wait_ms: int) -> str:
    cfg = {
        "activities": activities,
        "apply": bool(apply),
        "throttleMs": max(0, int(throttle_ms)),
        "waitMs": max(1000, int(wait_ms)),
        "fdgTasks": FDG_TASKS,
        "biliPrizes": BILI_PRIZES,
        "rebackLoginRules": REBACK_LOGIN_RULES,
        "rebackCollectRules": {str(k): v for k, v in REBACK_COLLECT_RULES.items()},
    }
    return ACTIVITY_JS_TEMPLATE.replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False, separators=(",", ":")))


def summarize(val: dict) -> dict:
    acts = val.get("activities") or {}
    summary: dict = {
        "ok": bool(val.get("ok")),
        "applied": bool(val.get("applied")),
        "activities": {},
        "errors": val.get("errors") or [],
    }
    for name, act in acts.items():
        item: dict = {"ok": act.get("ok"), "failed": act.get("failed")}
        if name == "fiveday":
            item["claimable"] = len(act.get("claimable") or [])
            item["claimed"] = len(act.get("claimed") or [])
            item["remaining"] = (act.get("final") or {}).get("claimableCount", item["claimable"])
        elif name == "bilibili":
            item["fans"] = (act.get("initial") or {}).get("fans")
            item["claimable"] = len(act.get("claimable") or [])
            item["claimed"] = len(act.get("claimed") or [])
            item["remaining"] = (act.get("final") or {}).get("claimableCount", item["claimable"])
        elif name == "reback-login":
            item["claimableFixed"] = len(act.get("claimable") or [])
            item["needsSelect"] = act.get("needsSelect") or []
            item["claimed"] = len(act.get("claimed") or [])
            item["remainingFixed"] = (act.get("final") or {}).get("claimableCount", item["claimable"]) if act.get("final") else len(act.get("claimable") or [])
        elif name == "reback-collect":
            item["totalScore"] = (act.get("initial") or {}).get("totalScore")
            item["claimable"] = len(act.get("claimable") or [])
            item["claimed"] = len(act.get("claimed") or [])
            item["items"] = [x.get("desc") for x in (act.get("items") or [])]
            item["remaining"] = (act.get("final") or {}).get("claimableCount", item["claimable"])
        summary["activities"][name] = item
    return summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="活动奖励只读预览与固定奖励领取（默认只读，--apply 才领固定奖励，自选奖励不自动领）")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--cdp", help="已登录 H5 浏览器的 CDP 地址（默认复用 127.0.0.1:9333，不重新登录）")
    group.add_argument("--headless", action="store_true", help="改用保存的账号凭据另起无头浏览器；会重新换会话，仅用户允许时使用")
    ap.add_argument("--chromium", help="配合 --headless 指定 Chromium 可执行文件")
    ap.add_argument("--activities", help=f"要处理的活动，逗号分隔（可选：{', '.join(SUPPORTED)}；默认全部）")
    ap.add_argument("--apply", action="store_true", help="领取固定奖励；不传时只读预览")
    ap.add_argument("--throttle-ms", type=int, default=1050, help="相邻领取请求间隔毫秒数（默认 1050）")
    ap.add_argument("--wait-ms", type=int, default=8000, help="等待接口回包的毫秒数（默认 8000）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}；建议放仓库外）")
    args = ap.parse_args(argv)

    out_path = os.path.abspath(args.out)
    if os.path.commonpath([REPO, out_path]) == REPO:
        print("提示：输出在仓库目录内，请确认该文件已被 .gitignore 忽略，禁止提交账号数据。", file=sys.stderr)
    activities = parse_activities(args.activities)

    api = load_api_module()
    client = api.AQLibClient(
        cdp=args.cdp,
        headless=bool(args.headless),
        chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"),
        startup_timeout=60,
    )
    started = time.time()
    with client:
        val = client.eval(build_activity_js(activities, bool(args.apply), args.throttle_ms, args.wait_ms))
    val["schema"] = "aoqi-activity/1"
    val["collectedAt"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    val["elapsedSec"] = round(time.time() - started, 1)
    val["activitiesRequested"] = activities
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(val, f, ensure_ascii=False, indent=1)
        f.write("\n")
    summary = summarize(val)
    summary["out"] = out_path
    summary["elapsedSec"] = val.get("elapsedSec")
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if val.get("ok") else 2


if __name__ == "__main__":
    sys.exit(main())