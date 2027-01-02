"""排位赛协议常量与 JS 构造（从 qualifying.py 拆出）。"""
from __future__ import annotations

import json
from typing import Any

EXT_NAME = "ArenaExtension"


CMD_GET_INFO = "16_6_0"


CMD_MATCH = "16_6_5"


CMD_CANCEL_MATCH = "16_6_6"


CMD_READY = "16_6_7"


CMD_GIVE_UP = "16_6_14"


EVENT_MATCHED = "16_6_11"


EVENT_FINISH = "16_6_12"


EVENT_TIMEOUT = "16_6_13"


MATCH_CD_MS = 20000


MATCH_TIMEOUT_SEC = 130


READY_TIMEOUT_SEC = 130


ERR_MESSAGES = {
    -101: "不存在的战斗结果",
    -102: "服务暂停",
    -103: "不在匹配中",
    -104: "对方已经离开",
    -105: "不存在该玩家",
    -106: "设置阵型失败",
    -107: "获取排行榜错误",
    -108: "已经获得",
    -109: "没有奖励",
    -110: "参数错误",
    -111: "领取错误",
    -113: "app错误",
    -116: "已经在匹配到玩家了，无法取消",
    -117: "正在匹配中",
    -119: "没有邀请该玩家",
    -120: "不在比赛时间内，无法进行匹配和邀请",
    -126: "匹配过于频繁，请稍后再试",
}


RANK_RANGES = [
    (0, "无段位", (0,)),
    (1, "白银3", (1, 2, 3)),
    (2, "白银2", (4, 5, 6)),
    (3, "白银1", (7, 8, 9)),
    (4, "黄金3", (10, 11, 12)),
    (5, "黄金2", (13, 14, 15)),
    (6, "黄金1", (16, 17, 18)),
    (7, "钻石4", (19, 20, 21)),
    (8, "钻石3", (22, 23, 24)),
    (9, "钻石2", (25, 26, 27)),
    (10, "钻石1", (28, 29, 30)),
    (11, "传说", (31,)),
    (12, "王者", (31,)),
]


CMD_MAP = {
    "info": CMD_GET_INFO,
    "match": CMD_MATCH,
    "cancelMatch": CMD_CANCEL_MATCH,
    "ready": CMD_READY,
    "giveUp": CMD_GIVE_UP,
    "matchSuccess": EVENT_MATCHED,
    "finish": EVENT_FINISH,
    "timeout": EVENT_TIMEOUT,
}


JS_RUNTIME = r"""
  function getNowMs() {
    try {
      if (A.DateUtil && typeof A.DateUtil.getServerTimeInMS === 'function') return Number(A.DateUtil.getServerTimeInMS());
      if (A.UserInfo && typeof A.UserInfo.getServerTime === 'function') {
        const d = A.UserInfo.getServerTime();
        if (d && typeof d.getTime === 'function') return d.getTime();
      }
    } catch (e) {}
    return Date.now();
  }
  function sendXt(cmd, payload) {
    const ext = (A.ExtMap && typeof A.ExtMap.getExtNameFromCmd === 'function')
      ? A.ExtMap.getExtNameFromCmd(cmd) : '';
    sock.sendXtMessage(ext, cmd, payload == null ? null : payload);
  }
  function stateObj() {
    if (!window.__aoqiQualifying) {
      window.__aoqiQualifying = { listeners: {}, events: {}, waiters: [] };
    }
    const st = window.__aoqiQualifying;
    if (!st.listeners) st.listeners = {};
    if (!st.events) st.events = {};
    if (!st.waiters) st.waiters = [];
    return st;
  }
  function notify(st) {
    const waiters = st.waiters.splice(0);
    for (const w of waiters) {
      try { w(); } catch (e) {}
    }
  }
  function attach(st, cmd) {
    if (st.listeners[cmd]) return;
    const fn = (e) => {
      const p = (e && e.params && typeof e.params === 'object') ? e.params : {};
      (st.events[cmd] = st.events[cmd] || []).push(p);
      notify(st);
    };
    st.listeners[cmd] = fn;
    try { sock.addEventListener(cmd, fn); } catch (e) {}
  }
  function clearQueue(st, cmd) {
    st.events[cmd] = [];
  }
  function takeEvent(st, cmd) {
    const arr = st.events[cmd];
    if (!arr || !arr.length) return null;
    return arr.shift();
  }
  function waitFor(st, cmds, ms) {
    return new Promise((resolve) => {
      let done = false;
      let timer = null;
      const check = () => {
        for (const c of cmds) {
          const ev = takeEvent(st, c);
          if (ev !== null) return { cmd: c, params: ev };
        }
        return null;
      };
      const finish = (value) => {
        if (done) return;
        done = true;
        if (timer) clearTimeout(timer);
        resolve(value);
      };
      const waiter = () => {
        if (done) return;
        const value = check();
        if (value) finish(value);
        else if (!done) st.waiters.push(waiter);
      };
      timer = setTimeout(() => finish(null), Math.max(1, Number(ms)));
      const initial = check();
      if (initial) finish(initial);
      else st.waiters.push(waiter);
    });
  }
"""


def js_config(cfg: dict[str, Any]) -> str:
    return json.dumps(cfg, ensure_ascii=False)


def build_read_js(wait_ms: int = 8000) -> str:
    cfg = {"cmd": CMD_GET_INFO, "waitMs": max(1000, int(wait_ms))}
    return r"""
(async () => {
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) return { ok: false, __error: 'SocketClient 未就绪' };
  const cfg = __CONFIG__;
  __JS_RUNTIME__
  const response = await new Promise((resolve) => {
    let done = false;
    let timer = null;
    const finish = (value) => {
      if (done) return;
      done = true;
      if (timer) clearTimeout(timer);
      try { sock.removeEventListener(cfg.cmd, on); } catch (e) {}
      resolve(value);
    };
    const on = (e) => finish((e && e.params && typeof e.params === 'object') ? e.params : {});
    timer = setTimeout(() => finish({ __timeout: true }), cfg.waitMs);
    try {
      sock.addEventListener(cfg.cmd, on);
      sendXt(cfg.cmd, null);
    } catch (err) {
      finish({ __error: String((err && err.message) || err) });
    }
  });
  return { ok: true, resp: response, serverNowMs: getNowMs() };
})()
""".replace("__CONFIG__", js_config(cfg)).replace("__JS_RUNTIME__", JS_RUNTIME)


def build_match_start_js(wait_ms: int = 8000) -> str:
    cfg = {"cmd": CMD_MATCH, "waitMs": max(1000, int(wait_ms))}
    return r"""
(async () => {
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) return { sent: false, __error: 'SocketClient 未就绪' };
  const cfg = __CONFIG__;
  __JS_RUNTIME__
  const st = stateObj();
  for (const c of Object.keys(st.listeners || {})) {
    try { sock.removeEventListener(c, st.listeners[c]); } catch (e) {}
  }
  st.listeners = {};
  st.events = {};
  st.waiters = [];
  ['16_6_5', '16_6_11', '16_6_13'].forEach((c) => attach(st, c));
  try {
    sendXt(cfg.cmd, null);
  } catch (err) {
    return { sent: false, __error: String((err && err.message) || err) };
  }
  const ev = await waitFor(st, ['16_6_5'], cfg.waitMs);
  return { sent: true, ack: ev ? ev.params : { __timeout: true } };
})()
""".replace("__CONFIG__", js_config(cfg)).replace("__JS_RUNTIME__", JS_RUNTIME)


def build_match_poll_js(wait_ms: int = 5000) -> str:
    cfg = {"waitMs": max(1, int(wait_ms))}
    return r"""
(async () => {
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) return { __error: 'SocketClient 未就绪' };
  const cfg = __CONFIG__;
  __JS_RUNTIME__
  const st = window.__aoqiQualifying;
  if (!st) return { __error: '尚未发送匹配请求' };
  ['16_6_11', '16_6_13'].forEach((c) => attach(st, c));
  const ev = await waitFor(st, ['16_6_11', '16_6_13'], cfg.waitMs);
  if (!ev) return { state: 'waiting' };
  if (ev.cmd === '16_6_11') return { state: 'matched', match: ev.params };
  return { state: 'timeout_event', params: ev.params };
})()
""".replace("__CONFIG__", js_config(cfg)).replace("__JS_RUNTIME__", JS_RUNTIME)


def build_cancel_match_js(wait_ms: int = 8000) -> str:
    cfg = {"cmd": CMD_CANCEL_MATCH, "waitMs": max(1, int(wait_ms))}
    return r"""
(async () => {
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) return { sent: false, __error: 'SocketClient 未就绪' };
  const cfg = __CONFIG__;
  __JS_RUNTIME__
  const st = stateObj();
  attach(st, cfg.cmd);
  clearQueue(st, cfg.cmd);
  try {
    sendXt(cfg.cmd, null);
  } catch (err) {
    return { sent: false, __error: String((err && err.message) || err) };
  }
  const ev = await waitFor(st, [cfg.cmd], cfg.waitMs);
  return { sent: true, ack: ev ? ev.params : { __timeout: true } };
})()
""".replace("__CONFIG__", js_config(cfg)).replace("__JS_RUNTIME__", JS_RUNTIME)


def build_ready_start_js(wait_ms: int = 8000) -> str:
    cfg = {"cmd": CMD_READY, "waitMs": max(1000, int(wait_ms))}
    return r"""
(async () => {
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) return { sent: false, __error: 'SocketClient 未就绪' };
  const cfg = __CONFIG__;
  __JS_RUNTIME__
  const st = stateObj();
  ['16_6_7', '16_6_12', '16_6_13'].forEach((c) => {
    attach(st, c);
    clearQueue(st, c);
  });
  let ci;
  try {
    if (!A.ActUtil || typeof A.ActUtil.getNewChangeSetId !== 'function') {
      throw new Error('AQLib.ActUtil.getNewChangeSetId 不可用');
    }
    ci = A.ActUtil.getNewChangeSetId();
  } catch (err) {
    return { sent: false, __error: String((err && err.message) || err) };
  }
  if (ci === undefined || ci === null || ci === '') {
    return { sent: false, __error: 'ActUtil.getNewChangeSetId 返回空值' };
  }
  const payload = { ci: ci, to: null };
  try {
    sendXt(cfg.cmd, payload);
  } catch (err) {
    return { sent: false, payload: payload, __error: String((err && err.message) || err) };
  }
  const ev = await waitFor(st, ['16_6_7'], cfg.waitMs);
  return { sent: true, ci: ci, payload: payload, ack: ev ? ev.params : { __timeout: true } };
})()
""".replace("__CONFIG__", js_config(cfg)).replace("__JS_RUNTIME__", JS_RUNTIME)


def build_finish_poll_js(wait_ms: int = 5000) -> str:
    cfg = {"waitMs": max(1, int(wait_ms))}
    return r"""
(async () => {
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) return { __error: 'SocketClient 未就绪' };
  const cfg = __CONFIG__;
  __JS_RUNTIME__
  const st = window.__aoqiQualifying;
  if (!st) return { __error: '尚未进入出战准备' };
  ['16_6_12', '16_6_13'].forEach((c) => attach(st, c));
  const ev = await waitFor(st, ['16_6_12', '16_6_13'], cfg.waitMs);
  if (!ev) return { state: 'waiting' };
  if (ev.cmd === '16_6_12') return { state: 'finished', finish: ev.params };
  return { state: 'timeout_event', params: ev.params };
})()
""".replace("__CONFIG__", js_config(cfg)).replace("__JS_RUNTIME__", JS_RUNTIME)


def build_give_up_js(wait_ms: int = 8000) -> str:
    cfg = {"cmd": CMD_GIVE_UP, "waitMs": max(1, int(wait_ms))}
    return r"""
(async () => {
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) return { sent: false, __error: 'SocketClient 未就绪' };
  const cfg = __CONFIG__;
  __JS_RUNTIME__
  const st = stateObj();
  attach(st, cfg.cmd);
  clearQueue(st, cfg.cmd);
  try {
    sendXt(cfg.cmd, null);
  } catch (err) {
    return { sent: false, __error: String((err && err.message) || err) };
  }
  const ev = await waitFor(st, [cfg.cmd], cfg.waitMs);
  return { sent: true, ack: ev ? ev.params : { __timeout: true } };
})()
""".replace("__CONFIG__", js_config(cfg)).replace("__JS_RUNTIME__", JS_RUNTIME)


def build_cleanup_js() -> str:
    return r"""
(() => {
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  const st = window.__aoqiQualifying;
  if (sock && st && st.listeners) {
    for (const c of Object.keys(st.listeners)) {
      try { sock.removeEventListener(c, st.listeners[c]); } catch (e) {}
    }
  }
  try { delete window.__aoqiQualifying; } catch (e) { window.__aoqiQualifying = null; }
  return { ok: true };
})()
"""
