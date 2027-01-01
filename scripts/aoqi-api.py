#!/usr/bin/env python3
"""奥奇传说 H5 游戏接口统一包装：把 AQLib.ServiceContainer 下全部服务的公开方法、属性与事件常量化。

接口目录：docs/data/aqlib-api.json（由本脚本 --dump-catalog 从运行中的游戏页面生成）。
实时调用：默认经共享登录会话复用同一个常驻无头游戏页面（默认 http://127.0.0.1:9333，
          可用 --cdp 或 AOQI_CDP 覆盖）；若 CDP 不存在会自动调用 aoqi-session.py 启动
          保存在仓库外 .aoqi-login/profile 的持久化浏览器。--headless 也复用该共享会话，
          不再为单个脚本重复启动浏览器。

常用命令（在仓库根目录执行）：
  python3 scripts/aoqi-api.py list --filter Pet
  python3 scripts/aoqi-api.py list --methods --filter getMyPets
  python3 scripts/aoqi-api.py describe PetDataService getMyPets
  python3 scripts/aoqi-api.py events --filter PetData
  python3 scripts/aoqi-api.py call PetDataService.getMyPets 0 false --out /tmp/my-pets.json
  python3 scripts/aoqi-api.py call PetDataService.viewSinglePet 314092 --event view_single_pet
  python3 scripts/aoqi-api.py call PetWarehouseService.viewAllPetInWarehouse --callback
  python3 scripts/aoqi-api.py get FormationService.formationBattlePower
  python3 scripts/aoqi-api.py dump-catalog

Python 用法：
  import importlib.util
  spec = importlib.util.spec_from_file_location("aoqi_api", "scripts/aoqi-api.py")
  api = importlib.util.module_from_spec(spec); spec.loader.exec_module(api)
  with api.connect() as client:
      pets = client.PetDataService.getMyPets(0, False)["value"]
      cur = client.PetDataService.get("myPets")["value"]

约束：默认只做只读查询；会改变账号状态的方法（放生、转移、治疗、上阵、领取等）必须有用户明确指令才调用，
调用结果与账号面板写到仓库外，不要把具体数据写进版本库。
"""
from __future__ import annotations

import argparse
import datetime as dt
import functools
import importlib.util
import json
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_aoqi_api", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
REPO = os.path.dirname(HERE)
CATALOG_FILE = os.path.join(REPO, "docs", "data", "aqlib-api.json")
DEFAULT_CDP = "http://127.0.0.1:9333"
CHROMIUM_CANDIDATES = (
    "/usr/local/bin/chromium",
    "chromium",
    "chromium-browser",
    "google-chrome",
    "google-chrome-stable",
)


def find_chromium(explicit: str | None = None) -> str | None:
    """定位 Chromium：显式路径优先，其次 AOQI_CHROMIUM，再回退系统常见路径。"""
    if explicit:
        return explicit
    env = os.environ.get("AOQI_CHROMIUM")
    if env:
        return env
    for cand in CHROMIUM_CANDIDATES:
        if os.path.isabs(cand):
            if os.path.exists(cand):
                return cand
            continue
        found = shutil.which(cand)
        if found:
            return found
    return None


def headless_launch_kwargs(chromium: str | None = None) -> dict:
    """构造 Playwright 无头浏览器启动参数；未指定时自动使用系统 Chromium。"""
    kwargs: dict = {
        "headless": True,
        "args": [
            "--use-gl=angle",
            "--use-angle=swiftshader",
            "--enable-unsafe-swiftshader",
            "--ignore-gpu-blocklist",
        ],
    }
    exe = find_chromium(chromium)
    if exe:
        kwargs["executable_path"] = exe
    return kwargs


def connect_error_message(headless: bool, cdp: str, exc: Exception) -> str:
    """按连接方式区分 CDP 连接失败与无头浏览器启动/加载失败。"""
    label = "无头浏览器启动/加载失败" if headless else f"连接 {cdp} 失败"
    return f"{label}：{type(exc).__name__}: {exc}"
H5_URL = "https://aoqi.100bt.com/h5/index.html?gId=7"
CATALOG_SCHEMA = "aqlib-api/1"
BASE_METHODS = [
    "constructor", "addEventListener", "removeEventListener", "hasEventListener",
    "dispatchEvent", "dispatchEventWith", "once", "willTrigger",
]

CATALOG_JS = r"""
() => {
  const A = window.AQLib;
  const SC = A && A.ServiceContainer;
  if (!SC) return {error: 'AQLib not ready'};
  const BASE = new Set(__BASE__);
  const map = SC._serviceInstanceMap || {};
  function typeName(v) {
    if (v === null) return 'null';
    if (Array.isArray(v)) return 'array';
    return typeof v;
  }
  function paramsOf(fn) {
    let s = '';
    try { s = Function.prototype.toString.call(fn); } catch (e) { return []; }
    const m = /^[^(]*\(([^)]*)\)/.exec(s);
    if (!m) return [];
    const raw = m[1].trim();
    if (!raw) return [];
    const out = []; let depth = 0, cur = '';
    for (const ch of raw) {
      if ('([{'.includes(ch)) depth++;
      else if (')]}'.includes(ch)) depth--;
      if (ch === ',' && depth === 0) { out.push(cur.trim()); cur = ''; }
      else cur += ch;
    }
    if (cur.trim()) out.push(cur.trim());
    return out;
  }
  function describeService(name) {
    const svc = map[name];
    if (svc === null || svc === undefined) return null;
    const methods = {}, props = {};
    const seenNames = new Set();
    let cur = Object.getPrototypeOf(svc);
    while (cur && cur !== Object.prototype) {
      let descs;
      try { descs = Object.getOwnPropertyDescriptors(cur); } catch (e) { break; }
      for (const k of Object.keys(descs)) {
        if (seenNames.has(k)) continue;
        seenNames.add(k);
        if (k.startsWith('$') || BASE.has(k)) continue;
        const d = descs[k];
        if (typeof d.value === 'function') {
          methods[k] = {params: paramsOf(d.value)};
        } else if (d.get) {
          props[k] = d.set ? 'accessor' : 'getter';
        }
      }
      cur = Object.getPrototypeOf(cur);
    }
    let ownKeys = [];
    try { ownKeys = Object.getOwnPropertyNames(svc); } catch (e) {}
    for (const k of ownKeys) {
      if (k.startsWith('_') || k.startsWith('$') || seenNames.has(k) || BASE.has(k)) continue;
      let d;
      try { d = Object.getOwnPropertyDescriptor(svc, k); } catch (e) { continue; }
      if (!d) continue;
      seenNames.add(k);
      if (typeof d.value === 'function') {
        methods[k] = {params: paramsOf(d.value)};
      } else if (d.get) {
        props[k] = d.set ? 'accessor' : 'getter';
      } else {
        props[k] = typeName(d.value);
      }
    }
    const sm = {}, sp = {};
    Object.keys(methods).sort().forEach(k => { sm[k] = methods[k]; });
    Object.keys(props).sort().forEach(k => { sp[k] = props[k]; });
    return {methods: sm, properties: sp};
  }
  const services = {};
  Object.keys(map).sort().forEach(n => {
    const d = describeService(n);
    if (d) services[n] = d;
  });
  let declared = [];
  try {
    const cfg = A.ServiceConfig || SC.ServiceConfig || window.ServiceConfig;
    const confs = (cfg && cfg._configs) || {};
    declared = Object.keys(confs).sort();
  } catch (e) {}
  const events = {};
  for (const k of Object.keys(A)) {
    if (!/Event$/.test(k)) continue;
    const v = A[k];
    if (!v || (typeof v !== 'object' && typeof v !== 'function')) continue;
    const o = {};
    let n = 0;
    for (const kk of Object.keys(v)) {
      const vv = v[kk];
      if (typeof vv === 'string' || typeof vv === 'number') { o[kk] = vv; n++; }
    }
    if (n) events[k] = o;
  }
  const sortedEvents = {};
  Object.keys(events).sort().forEach(k => {
    const o = {};
    Object.keys(events[k]).sort().forEach(kk => { o[kk] = events[k][kk]; });
    sortedEvents[k] = o;
  });
  return {url: location.href, declared: declared, services: services, events: sortedEvents};
}
""".replace("__BASE__", json.dumps(BASE_METHODS))

BRIDGE_JS = r"""
async (req) => {
  const A = window.AQLib;
  const SC = A && A.ServiceContainer;
  if (!SC) return {ok: false, error: 'AQLib 未就绪'};
  const MAX_KEYS = Number(req.maxKeys) > 0 ? Number(req.maxKeys) : 500;
  const MAX_DEPTH = req.maxDepth !== undefined && req.maxDepth !== null ? Number(req.maxDepth) : 6;
  const INCLUDE_PRIVATE = !!req.includePrivate;
  const seen = new WeakSet();
  const getterCache = new WeakMap();
  function publicGetters(v) {
    const proto = Object.getPrototypeOf(v);
    if (!proto || proto === Object.prototype) return [];
    let names = getterCache.get(proto);
    if (names) return names;
    names = [];
    const known = new Set();
    let cur = proto;
    while (cur && cur !== Object.prototype) {
      let ks = [];
      try { ks = Object.getOwnPropertyNames(cur); } catch (e) {}
      for (const k of ks) {
        if (known.has(k) || k.startsWith('_') || k.startsWith('$') || k === 'constructor') continue;
        let d;
        try { d = Object.getOwnPropertyDescriptor(cur, k); } catch (e) { continue; }
        if (d && typeof d.get === 'function') { known.add(k); names.push(k); }
      }
      cur = Object.getPrototypeOf(cur);
    }
    getterCache.set(proto, names);
    return names;
  }
  function safe(v, depth) {
    const t = typeof v;
    if (v === null || t === 'undefined') return null;
    if (t === 'string' || t === 'boolean') return v;
    if (t === 'number') return Number.isFinite(v) ? v : String(v);
    if (t === 'bigint') return String(v);
    if (t === 'function') return '[Function ' + (v.name || 'anonymous') + ']';
    if (t === 'symbol') return String(v);
    if (depth > MAX_DEPTH) return '[MaxDepth]';
    if (seen.has(v)) return '[Circular]';
    seen.add(v);
    try {
      if (Array.isArray(v)) {
        const n = Math.min(v.length, MAX_KEYS);
        const arr = [];
        for (let i = 0; i < n; i++) {
          try { arr.push(safe(v[i], depth + 1)); } catch (e) { arr.push('[Thrown]'); }
        }
        if (v.length > n) arr.push('[+' + (v.length - n) + ']');
        return arr;
      }
      if (v instanceof Map) {
        const o = {__type: 'Map', size: v.size, entries: []};
        let i = 0;
        for (const pair of v) {
          if (i++ >= Math.min(MAX_KEYS, 100)) { o.truncated = true; break; }
          o.entries.push([safe(pair[0], depth + 1), safe(pair[1], depth + 1)]);
        }
        return o;
      }
      if (v instanceof Set) {
        const arr = [];
        let i = 0;
        for (const item of v) {
          if (i++ >= MAX_KEYS) { arr.push('[+more]'); break; }
          arr.push(safe(item, depth + 1));
        }
        return arr;
      }
      if (typeof ArrayBuffer !== 'undefined' && ArrayBuffer.isView && ArrayBuffer.isView(v)) {
        return {__type: v.constructor && v.constructor.name || 'TypedArray', length: v.length};
      }
      const proto = Object.getPrototypeOf(v);
      const plain = !proto || proto === Object.prototype;
      const getters = plain ? [] : publicGetters(v);
      let keys = Object.keys(v);
      if (getters.length && !INCLUDE_PRIVATE) keys = keys.filter((k) => !k.startsWith('_') && !k.startsWith('$'));
      const o = {};
      let i = 0;
      for (const k of keys) {
        if (i++ >= MAX_KEYS) { o.__truncated = 'more keys omitted'; break; }
        try { o[k] = safe(v[k], depth + 1); } catch (e) { o[k] = '[Thrown]'; }
      }
      for (const k of getters) {
        if (Object.prototype.hasOwnProperty.call(o, k)) continue;
        if (i++ >= MAX_KEYS) { o.__truncated = 'more keys omitted'; break; }
        try { o[k] = safe(v[k], depth + 1); } catch (e) { o[k] = '[Thrown]'; }
      }
      if (!Object.keys(o).length) {
        const cn = v.constructor && v.constructor.name;
        if (cn && cn !== 'Object') return {__class: cn};
      }
      return o;
    } catch (e) { return '[Unserializable]'; } finally { seen.delete(v); }
  }
  function errOf(e) {
    return {
      ok: false,
      error: String(e && e.message !== undefined ? e.message : e),
      errorName: String(e && e.name || ''),
      stack: String(e && e.stack || '').slice(0, 800)
    };
  }
  async function handleOne(req) {
  if (req.action === 'xt') {
    const sock = A && A.SocketClient && A.SocketClient.instance;
    if (!sock) return {ok: false, error: 'SocketClient 未就绪'};
    const cmd = String(req.cmd || '');
    const timeoutMs = Number(req.timeoutMs) > 0 ? Number(req.timeoutMs) : 10000;
    return await new Promise((resolve) => {
      let done = false;
      let timer = null;
      const finish = (v) => {
        if (done) return;
        done = true;
        try { sock.removeEventListener(cmd, h); } catch (e) {}
        if (timer) clearTimeout(timer);
        resolve(v);
      };
      const h = (e) => finish({ok: true, kind: 'xt', value: safe(e && e.params, 0)});
      timer = setTimeout(() => finish({ok: false, error: 'XT timeout'}), timeoutMs);
      try {
        sock.addEventListener(cmd, h);
        sock.sendXtMessage(req.ext, cmd, req.payload || {});
      } catch (e) {
        finish(errOf(e));
      }
    });
  }
  let svc;
  try { svc = SC.getService(req.service); } catch (e) { return errOf(e); }
  if (!svc) return {ok: false, error: '未找到服务：' + req.service + '（可能尚未实例化）'};

  if (req.action === 'get') {
    let v;
    try { v = svc[req.name]; } catch (e) { return errOf(e); }
    return {ok: true, service: req.service, property: req.name, value: safe(v, 0)};
  }

  let method;
  try { method = svc[req.method]; } catch (e) { return errOf(e); }
  if (typeof method !== 'function') {
    return {ok: false, error: '服务 ' + req.service + ' 没有方法 ' + req.method};
  }
  const args = Array.isArray(req.args) ? req.args.slice() : [];
  const events = [];
  const callbackArgs = [];
  let returned = null;
  const mode = req.waitFor || 'return';
  const timeoutMs = Number(req.timeoutMs) > 0 ? Number(req.timeoutMs) : 10000;

  return await new Promise((resolve) => {
    let done = false;
    const cleanup = [];
    const finish = (payload) => {
      if (done) return;
      done = true;
      clearTimeout(timer);
      cleanup.forEach((fn) => { try { fn(); } catch (e) {} });
      payload.service = req.service;
      payload.method = req.method;
      if (events.length) payload.events = events;
      if (callbackArgs.length) payload.callbackArgs = callbackArgs;
      resolve(payload);
    };
    const timer = setTimeout(() => finish({
      ok: false, timedOut: true,
      error: '等待超时（' + timeoutMs + ' ms，模式 ' + mode + '）'
    }), timeoutMs);

    const signal = (kind) => {
      if (mode === 'event' && kind !== 'event') return;
      if (mode === 'callback' && kind !== 'callback') return;
      if (mode === 'return') return;
      finish({ok: true, kind: kind, value: returned});
    };

    try {
      if (req.event) {
        if (typeof svc.addEventListener !== 'function') {
          finish({ok: false, error: '服务 ' + req.service + ' 不支持 addEventListener'});
          return;
        }
        const handler = (e) => {
          let payload;
          try {
            payload = e && e.param !== undefined ? e.param : (e && e.data !== undefined ? e.data : e);
          } catch (err) { payload = String(err); }
          events.push({type: String((e && e.type) || req.event), param: safe(payload, 0)});
          signal('event');
        };
        svc.addEventListener(req.event, handler);
        cleanup.push(() => svc.removeEventListener(req.event, handler));
      }
      if (req.callback) {
        const cb = (...a) => {
          callbackArgs.push(a.map((x) => safe(x, 0)));
          signal('callback');
        };
        let at = args.length;
        if (req.callbackAt !== undefined && req.callbackAt !== null) {
          const n = Number(req.callbackAt);
          if (Number.isFinite(n) && n >= 0) at = Math.min(n, args.length);
        }
        args.splice(at, 0, cb);
      }
      if (mode !== 'return' && !req.callback && !req.event) {
        finish({ok: false, error: '模式 ' + mode + ' 需要 callback 或 event'});
        return;
      }
      let ret;
      try { ret = method.apply(svc, args); } catch (e) { finish(errOf(e)); return; }
      if (ret && typeof ret.then === 'function') {
        ret.then((v) => {
          returned = safe(v, 0);
          if (mode === 'return') finish({ok: true, kind: 'return', value: returned});
        }, (e) => finish(errOf(e)));
      } else {
        returned = safe(ret, 0);
        if (mode === 'return') finish({ok: true, kind: 'return', value: returned});
      }
    } catch (e) { finish(errOf(e)); }
  });
  }
  if (Array.isArray(req.batch)) {
    const out = [];
    for (const sub of req.batch) out.push(await handleOne(sub || {}));
    return {ok: true, service: '__batch__', kind: 'batch', value: out};
  }
  return await handleOne(req);
}
"""


def now_utc() -> str:
    return dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_cli_arg(text: str):
    """命令行参数：能按 JSON 解析就转成对应类型（数字/布尔/null/数组/对象），否则当普通字符串。"""
    try:
        return json.loads(text)
    except Exception:
        return text


def parse_target(target: str) -> tuple[str, str]:
    if "." not in target:
        raise SystemExit(f"目标格式应为 Service.method 或 Service.property：{target!r}")
    service, member = target.split(".", 1)
    service, member = service.strip(), member.strip()
    if not service or not member:
        raise SystemExit(f"目标格式应为 Service.method 或 Service.property：{target!r}")
    return service, member


def build_request(service: str, method: str, args: list | None = None, *, callback: bool = False,
                  callback_at: int | None = None, event: str | None = None, wait_for: str | None = None,
                  timeout_ms: int = 10000, max_keys: int | None = None, max_depth: int | None = None,
                  include_private: bool = False, action: str = "call") -> dict:
    """构造发给页面桥接脚本的请求；callback 由页面侧插入函数，不随 JSON 传输。"""
    if action == "get":
        req = {"action": "get", "service": service, "name": method}
        if max_keys is not None:
            req["maxKeys"] = int(max_keys)
        if max_depth is not None:
            req["maxDepth"] = int(max_depth)
        if include_private:
            req["includePrivate"] = True
        return req
    if wait_for is None:
        if event and callback:
            wait_for = "any"
        elif event:
            wait_for = "event"
        elif callback:
            wait_for = "callback"
        else:
            wait_for = "return"
    if wait_for not in ("return", "callback", "event", "any"):
        raise SystemExit(f"未知的 wait_for：{wait_for!r}")
    req = {
        "action": "call",
        "service": service,
        "method": method,
        "args": list(args or []),
        "waitFor": wait_for,
        "timeoutMs": int(timeout_ms),
    }
    if callback:
        req["callback"] = True
        if callback_at is not None:
            req["callbackAt"] = int(callback_at)
    if event:
        req["event"] = event
    if max_keys is not None:
        req["maxKeys"] = int(max_keys)
    if max_depth is not None:
        req["maxDepth"] = int(max_depth)
    if include_private:
        req["includePrivate"] = True
    return req


def build_xt_request(ext: str, cmd: str, payload: dict | None = None,
                     timeout_ms: int = 10000) -> dict:
    """构造通过页面 SocketClient 发送并等待同 cmd 响应的桥接子请求。"""
    return {
        "action": "xt",
        "ext": str(ext or ""),
        "cmd": str(cmd or ""),
        "payload": dict(payload or {}),
        "timeoutMs": int(timeout_ms),
    }


def build_batch_request(requests: list[dict]) -> dict:
    """构造按顺序执行的批量桥接请求，单次 page.evaluate 返回 results 数组。"""
    return {"batch": [dict(r or {}) for r in (requests or [])]}


def load_catalog(path: str | None = None) -> dict:
    path = path or CATALOG_FILE
    if not os.path.exists(path):
        raise SystemExit(f"缺少接口目录 {path}；先执行 python3 scripts/aoqi-api.py dump-catalog")
    with open(path, encoding="utf-8") as f:
        cat = json.load(f)
    if cat.get("schema") != CATALOG_SCHEMA:
        raise SystemExit(f"接口目录版本不匹配：{cat.get('schema')!r}（期望 {CATALOG_SCHEMA}）")
    return cat


def catalog_describe(cat: dict, service: str, member: str | None = None):
    svc = (cat.get("services") or {}).get(service)
    if svc is None:
        declared = service in (cat.get("declared") or [])
        hint = "该服务已声明但当前未实例化，无方法清单" if declared else "接口目录中没有该服务"
        raise SystemExit(f"未知服务 {service}：{hint}")
    if member is None:
        return svc
    if member in (svc.get("methods") or {}):
        return {"kind": "method", "service": service, "name": member, **svc["methods"][member]}
    if member in (svc.get("properties") or {}):
        return {"kind": "property", "service": service, "name": member, "type": svc["properties"][member]}
    raise SystemExit(f"服务 {service} 没有方法或属性 {member}")


def catalog_events(cat: dict, namespace: str | None = None, pattern: str | None = None) -> dict:
    events = cat.get("events") or {}
    if namespace:
        if namespace not in events:
            raise SystemExit(f"接口目录中没有事件命名空间 {namespace}")
        events = {namespace: events[namespace]}
    if pattern:
        p = pattern.lower()
        out = {}
        for ns, consts in events.items():
            if p in ns.lower():
                out[ns] = dict(consts)
                continue
            hit = {k: v for k, v in consts.items() if p in k.lower() or p in str(v).lower()}
            if hit:
                out[ns] = hit
        events = out
    return events


def _load_scan_module():
    """复用 aoqi-scan.py 的账号凭据与会话换取函数（仅 --headless 模式需要）。"""
    spec = importlib.util.spec_from_file_location("aoqi_scan_for_api", os.path.join(HERE, "aoqi-scan.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class ServiceProxy:
    """按需分发的服务代理：client.<服务>.<方法>(...) 直接走页面桥接调用。"""

    def __init__(self, client: "AQLibClient", name: str):
        object.__setattr__(self, "_client", client)
        object.__setattr__(self, "_name", name)

    @property
    def name(self) -> str:
        return self._name

    def call(self, method: str, *args, **kwargs) -> dict:
        return self._client.call(self._name, method, *args, **kwargs)

    def get(self, prop: str) -> dict:
        return self._client.get(self._name, prop)

    def __getattr__(self, item: str):
        if item.startswith("_"):
            raise AttributeError(item)
        return functools.partial(self._client.call, self._name, item)

    def __dir__(self):
        names = set(super().__dir__())
        try:
            names.update(self._client.catalog_methods(self._name))
        except SystemExit:
            pass
        return sorted(names)


MAINTENANCE_TEXT_MARKERS = ("夜已经很深了", "小奥奇们好好休息", "探险时间")
MAINTENANCE_START_HOUR = 2
MAINTENANCE_MESSAGE = ("游戏当前处于夜间停服时间（夜间停服从凌晨 02:00 开始，"
                       "页面提示“夜已经很深了”），请开服后再操作")
LOADING_TEXT_MARKERS = ("正在加载游戏", "100%")
BROWSER_FALLBACK_MARKERS = ("您的浏览器版本较低无法运行游戏",)
PAGE_LOAD_ATTEMPTS = 3
PAGE_LOAD_RETRY_DELAY_SEC = 1.5
PAGE_CRITICAL_RESOURCE_TYPES = frozenset({"document", "script", "stylesheet", "xhr", "fetch"})
READY_CHECK_JS = (
    "() => { try { const A = window.AQLib; const s = A && A.SocketClient && A.SocketClient.instance; "
    "const lp = document.querySelector('.page'); "
    "if (lp) { const cs = getComputedStyle(lp); if (cs.display !== 'none' && parseFloat(cs.opacity || '1') > 0.05) return false; } "
    "const ss = s && s._socketServerClient; "
    "const link = !!(ss && (typeof ss.isConnected === 'function' ? ss.isConnected() : ss.connected)); "
    "return !!(A && A.ServiceContainer && s && link && typeof s.sendXtMessage === 'function' "
    "&& A.ExtMap && typeof A.ExtMap.getExtNameFromCmd === 'function'); } catch (e) { return false; } }"
)
PAGE_STATE_JS = (
    "() => { try { const A = window.AQLib; const s = A && A.SocketClient && A.SocketClient.instance; "
    "const ss = s && s._socketServerClient; "
    "const connected = !!(ss && (typeof ss.isConnected === 'function' ? ss.isConnected() : ss.connected)); "
    "return {aqLib: !!A, service: !!(A && A.ServiceContainer), extMap: !!(A && A.ExtMap), "
    "socket: !!s, connected}; } catch (e) { return null; } }"
)
WEBGL_CHECK_JS = (
    "() => { try { const c = document.createElement('canvas'); "
    "return !!(c.getContext('webgl') || c.getContext('experimental-webgl')); } catch (e) { return false; } }"
)


def detect_maintenance_message(page_text: str) -> str | None:
    """从页面正文识别奥奇传说夜间停服提示；命中时返回明确的停服说明。"""
    text = str(page_text or "")
    if any(marker in text for marker in MAINTENANCE_TEXT_MARKERS):
        return MAINTENANCE_MESSAGE
    return None


def diagnose_loading_stall(page_text: str, now: dt.datetime | None = None, *,
                           webgl_available: bool | None = None) -> str | None:
    """页面停在加载阶段时的诊断；02:00 前不得判为夜间停服。"""
    text = str(page_text or "")
    if detect_maintenance_message(text):
        return None
    if not any(marker in text for marker in LOADING_TEXT_MARKERS):
        return None
    if now is None:
        now = dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))
    elif now.tzinfo is not None:
        now = now.astimezone(dt.timezone(dt.timedelta(hours=8)))
    hhmm = now.strftime("%H:%M")
    if webgl_available is False:
        return (f"检测到浏览器 WebGL 不可用（可能由 --disable-gpu 启动导致），游戏无法初始化；"
                f"页面停在加载阶段（{text.strip()[:40]}）；请改用可启用 WebGL 的浏览器页面或 --headless")
    if now.hour < MAINTENANCE_START_HOUR:
        return (f"页面停在加载阶段（{text.strip()[:40]}）；当前本地时间 {hhmm} 早于夜间停服 "
                f"02:00，不是停服，按页面加载/登录会话/网络异常排查，不要反复重登")
    return (f"页面停在加载阶段（{text.strip()[:40]}）；夜间停服从 02:00 开始，但只有出现停服文案 "
            f"或 closed 资源时才判为停服，当前先按页面加载/会话/网络异常排查")


def diagnose_page_readiness(state: dict | None) -> str | None:
    """识别已加载框架但网络连接未建立的页面状态。"""
    if not isinstance(state, dict):
        return None
    if state.get("aqLib") and state.get("socket") and not state.get("connected"):
        return "AQLib 已就绪，但 SocketClient 未连接（登录会话未建立或已掉线）"
    return None


def detect_maintenance_assets(resource_urls) -> str | None:
    """从已加载资源识别停服画面资源（closed/closed*.mix）。"""
    for url in resource_urls or []:
        if "/closed/closed" in str(url):
            return MAINTENANCE_MESSAGE
    return None


def detect_page_init_failure(page_text: str) -> str | None:
    """识别 H5 页面进入“浏览器版本较低”兜底分支（常见于同步脚本 503/超时）。"""
    text = str(page_text or "")
    if any(marker in text for marker in BROWSER_FALLBACK_MARKERS):
        return "页面初始化失败（依赖脚本未加载，出现“浏览器版本较低”兜底提示）"
    return None


def _trim_url(url: str, limit: int = 160) -> str:
    text = str(url or "")
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


def summarize_page_load_failures(responses=(), failed_requests=(), limit: int = 4) -> str:
    """把页面加载期间的关键资源 4xx/5xx 与请求失败汇总为一行诊断。"""
    items = []
    seen = set()
    for status, url, _rtype in responses or []:
        try:
            code = int(status)
        except (TypeError, ValueError):
            continue
        if code < 400 or str(url) in seen:
            continue
        seen.add(str(url))
        items.append(f"HTTP {code} {_trim_url(url)}")
    for url, failure in failed_requests or []:
        if str(url) in seen:
            continue
        seen.add(str(url))
        items.append(f"{failure} {_trim_url(url)}")
    if not items:
        return ""
    shown = items[:limit]
    suffix = f"；另有 {len(items) - limit} 项" if len(items) > limit else ""
    return "静态资源错误：" + "；".join(shown) + suffix


def _page_body_text(page) -> str:
    try:
        return str(page.evaluate("() => (document.body && document.body.innerText) || ''") or "")
    except Exception:
        return ""


def probe_webgl(page) -> bool | None:
    """检查页面能否创建 WebGL 上下文；无法读取检查结果时返回 None。"""
    try:
        value = page.evaluate(WEBGL_CHECK_JS)
    except Exception:
        return None
    return value if isinstance(value, bool) else None


WEBGL_UNAVAILABLE_MESSAGE = (
    "无头浏览器 WebGL 不可用，无法初始化游戏；需启用 SwiftShader 或使用支持 WebGL 的 Chromium"
)


def create_game_context(browser, sid: str, *, viewport: dict, user_agent: str):
    """创建已注入 h5_auth_sid 的游戏页面上下文。"""
    ctx = browser.new_context(viewport=viewport, locale="zh-CN", user_agent=user_agent)
    ctx.add_cookies([{
        "name": "h5_auth_sid",
        "value": sid,
        "domain": ".100bt.com",
        "path": "/",
        "httpOnly": False,
        "secure": True,
    }])
    return ctx


def open_game_page(browser, sid: str, *, viewport: dict, user_agent: str):
    """创建登录上下文与页面并预检 WebGL；失败时关闭上下文后抛错。"""
    ctx = create_game_context(browser, sid, viewport=viewport, user_agent=user_agent)
    try:
        page = ctx.new_page()
        if probe_webgl(page) is False:
            raise RuntimeError(WEBGL_UNAVAILABLE_MESSAGE)
    except Exception:
        try:
            ctx.close()
        except Exception:
            pass
        raise
    return ctx, page


AQLIB_READY_JS = "() => !!(window.AQLib && window.AQLib.ServiceContainer)"


def wait_aqlib_ready(page, *, timeout: float = 30.0, poll_interval: float = 0.5,
                     sleep=time.sleep, monotonic=time.monotonic) -> None:
    """等待页面出现 AQLib.ServiceContainer；超时抛出 TimeoutError。"""
    deadline = monotonic() + max(0.0, float(timeout))
    while True:
        try:
            if page.evaluate(AQLIB_READY_JS):
                return
        except Exception:
            pass
        if monotonic() >= deadline:
            break
        sleep(poll_interval)
    raise TimeoutError("H5 游戏框架加载超时：AQLib.ServiceContainer 未就绪")


def launch_game_page(playwright, sid: str, *, user_agent: str, chromium: str | None = None,
                     viewport: dict | None = None, url: str = H5_URL,
                     ready_timeout: float = 30.0, poll_interval: float = 0.5,
                     settle_sec: float = 0.0, sleep=time.sleep,
                     monotonic=time.monotonic):
    """启动共享 SwiftShader 无头浏览器并打开已登录游戏页；失败关闭浏览器后抛错。"""
    browser = playwright.chromium.launch(**headless_launch_kwargs(chromium))
    try:
        _ctx, page = open_game_page(
            browser, sid,
            viewport=viewport or {"width": 1280, "height": 800},
            user_agent=user_agent,
        )
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        wait_aqlib_ready(
            page, timeout=ready_timeout, poll_interval=poll_interval,
            sleep=sleep, monotonic=monotonic,
        )
        if settle_sec > 0:
            sleep(settle_sec)
    except Exception:
        try:
            browser.close()
        except Exception:
            pass
        raise
    return browser, page


def _page_ready_diagnostic(page) -> str | None:
    """检查页面是否存在 AQLib 就绪但 SocketClient 未连接的状态。"""
    try:
        state = page.evaluate(PAGE_STATE_JS)
    except Exception:
        return None
    return diagnose_page_readiness(state if isinstance(state, dict) else None)


def _page_loading_stall_message(page) -> str | None:
    """检查页面是否卡在加载阶段并返回带时间/WebGL 判断的诊断。"""
    text = _page_body_text(page)
    if diagnose_loading_stall(text) is None:
        return None
    return diagnose_loading_stall(text, webgl_available=probe_webgl(page))


def _page_maintenance_message(page) -> str | None:
    """检查页面正文与已加载资源，命中夜间停服时返回明确提示。"""
    msg = detect_maintenance_message(_page_body_text(page))
    if msg:
        return msg
    try:
        urls = page.evaluate("() => performance.getEntriesByType('resource').map((r) => r.name || '')")
        return detect_maintenance_assets(urls)
    except Exception:
        return None


def _load_headless_game_page(page, url: str, *, startup_timeout: float,
                             attempts: int = PAGE_LOAD_ATTEMPTS,
                             retry_delay: float = PAGE_LOAD_RETRY_DELAY_SEC,
                             sleep=time.sleep) -> None:
    """打开 H5 页面并等待游戏框架就绪；关键资源 5xx/超时导致初始化失败时重新加载页面。"""
    bad_responses = []
    failed_requests = []
    critical_request_failed = []

    def on_response(response):
        try:
            status = int(response.status)
            if status < 400:
                return
            rtype = str(getattr(response.request, "resource_type", "") or "")
            if rtype in PAGE_CRITICAL_RESOURCE_TYPES:
                bad_responses.append((status, str(response.url), rtype))
        except Exception:
            pass

    def on_request_failed(request):
        try:
            rtype = str(getattr(request, "resource_type", "") or "")
            if rtype not in PAGE_CRITICAL_RESOURCE_TYPES:
                return
            failure = str(request.failure or "")
            if failure:
                failed_requests.append((str(request.url), failure))
                if rtype in ("document", "script"):
                    critical_request_failed.append(str(request.url))
        except Exception:
            pass

    page.on("response", on_response)
    page.on("requestfailed", on_request_failed)
    total = max(1, int(attempts))
    last_diag = ""
    for attempt in range(1, total + 1):
        bad_responses.clear()
        failed_requests.clear()
        critical_request_failed.clear()
        goto_error = None
        try:
            response = page.goto(url, wait_until="domcontentloaded", timeout=60000)
            if response is not None:
                status = int(getattr(response, "status", 200) or 200)
                if status >= 400:
                    bad_responses.append((status, url, "document"))
        except Exception as exc:
            goto_error = f"页面打开失败（{type(exc).__name__}: {str(exc)[:160]}）"

        deadline = time.time() + max(0.1, float(startup_timeout))
        ready = False
        checks = 0
        attempt_diag = None
        while time.time() < deadline:
            try:
                if page.evaluate(READY_CHECK_JS):
                    ready = True
                    break
            except Exception:
                pass
            checks += 1
            critical_resource_error = bool(critical_request_failed) or any(
                status >= 400 and rtype in ("document", "script")
                for status, _url, rtype in bad_responses
            )
            if checks % 2 == 0:
                msg = _page_maintenance_message(page)
                if msg:
                    raise RuntimeError(msg)
                text = _page_body_text(page)
                init_msg = detect_page_init_failure(text)
                if init_msg:
                    attempt_diag = init_msg
                    break
                if critical_resource_error:
                    break
            elif critical_resource_error:
                break
            sleep(0.5)
        if ready:
            return

        msg = _page_maintenance_message(page)
        if msg:
            raise RuntimeError(msg)
        if attempt_diag is None:
            init_msg = detect_page_init_failure(_page_body_text(page))
            loading = _page_loading_stall_message(page)
            if init_msg:
                attempt_diag = init_msg
            elif loading:
                attempt_diag = loading
            elif goto_error:
                attempt_diag = goto_error
            else:
                ready_diag = _page_ready_diagnostic(page)
                attempt_diag = ready_diag or "H5 未加载出完整游戏框架（AQLib/ExtMap/SocketClient 未就绪）"
        res_msg = summarize_page_load_failures(bad_responses, failed_requests)
        if res_msg:
            attempt_diag = f"{attempt_diag}；{res_msg}"
        last_diag = attempt_diag or "未知加载失败"
        if attempt < total:
            print(f"无头页面加载失败（第 {attempt}/{total} 次）：{last_diag}；重新加载",
                  file=sys.stderr, flush=True)
            sleep(max(0.0, float(retry_delay)) * (2 ** (attempt - 1)))
    raise RuntimeError(f"自动登录失败（已尝试 {total} 次）：{last_diag}")


def _load_session_module():
    path = os.path.join(HERE, "aoqi-session.py")
    spec = importlib.util.spec_from_file_location("aoqi_session_for_api", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class AQLibClient:
    """已登录游戏页面的接口客户端；默认经共享 CDP 复用常驻浏览器，不重新登录。"""

    def __init__(self, cdp: str | None = None, *, headless: bool = False, timeout_ms: int = 10000,
                 catalog_file: str | None = None, chromium: str | None = None, startup_timeout: float = 40.0,
                 settle_sec: float = 11.0):
        self.cdp = cdp or os.environ.get("AOQI_CDP") or DEFAULT_CDP
        self.headless = headless
        self.timeout_ms = timeout_ms
        self.catalog_file = catalog_file or CATALOG_FILE
        self.chromium = chromium
        self.startup_timeout = startup_timeout
        self.settle_sec = max(0.0, float(settle_sec))
        self._pw = None
        self._browser = None
        self._owns_browser = False
        self._use_lock = None
        self._session_mod = None
        self.page = None
        self._catalog = None

    # ----- 连接管理 -----
    def connect(self) -> "AQLibClient":
        if self.page is not None:
            return self
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise RuntimeError("缺少 playwright（pip install -r requirements-browser.txt）") from exc
        try:
            self._pw = sync_playwright().start()
        except Exception as exc:
            raise RuntimeError(f"无法启动浏览器驱动：{type(exc).__name__}: {exc}") from exc
        try:
            session = _load_session_module()
            self._session_mod = session
            session.ensure_session(
                self.cdp, chromium=self.chromium,
                timeout=max(120.0, float(self.startup_timeout)),
            )
            self._use_lock = session.acquire_use_lock(self.cdp)
            self._browser = self._pw.chromium.connect_over_cdp(self.cdp)
            self.page = self._find_game_page(deadline=time.time() + 15)
        except Exception as exc:
            self.close()
            if isinstance(exc, RuntimeError):
                raise
            raise RuntimeError(connect_error_message(self.headless, self.cdp, exc)) from exc
        return self

    def _find_game_page(self, deadline: float | None = None):
        deadline = deadline or (time.time() + 15)
        last_err = None
        while time.time() < deadline:
            pages = []
            try:
                for ctx in self._browser.contexts:
                    pages.extend(ctx.pages)
            except Exception as exc:
                last_err = exc
                pages = []
            for pg in pages:
                try:
                    if "aoqi.100bt.com" not in (pg.url or ""):
                        continue
                    if pg.evaluate(READY_CHECK_JS):
                        return pg
                except Exception as exc:
                    last_err = exc
                    continue
            for pg in pages:
                try:
                    if "aoqi.100bt.com" not in (pg.url or ""):
                        continue
                    msg = _page_maintenance_message(pg)
                    if msg:
                        raise RuntimeError(msg)
                except RuntimeError:
                    raise
                except Exception:
                    continue
            time.sleep(0.3)
        detail = f"（{type(last_err).__name__}: {last_err}）" if last_err else ""
        loading = None
        try:
            for pg in pages:
                if "aoqi.100bt.com" in (pg.url or ""):
                    loading = _page_loading_stall_message(pg)
                    if loading:
                        break
        except Exception:
            loading = None
        if loading:
            raise RuntimeError(f"{self.cdp} 中没有已就绪的奥奇传说游戏页面：{loading}")
        ready_diag = None
        try:
            for pg in pages:
                if "aoqi.100bt.com" in (pg.url or ""):
                    ready_diag = _page_ready_diagnostic(pg)
                    if ready_diag:
                        break
        except Exception:
            ready_diag = None
        if ready_diag:
            raise RuntimeError(f"{self.cdp} 中没有已就绪的奥奇传说游戏页面：{ready_diag}")
        raise RuntimeError(f"{self.cdp} 中没有已就绪的奥奇传说游戏页面{detail}；请先在虚拟屏登录并进入主界面")

    def _open_headless_page(self):
        scan = _load_scan_module()
        acc = scan.load_account()
        sid = scan.fetch_session_cookie(acc)
        browser = self._pw.chromium.launch(**headless_launch_kwargs(self.chromium))
        try:
            _ctx, page = open_game_page(
                browser, sid,
                viewport={"width": 1280, "height": 800}, user_agent=scan.UA,
            )
            _load_headless_game_page(page, scan.H5_URL, startup_timeout=self.startup_timeout)
            if self.settle_sec > 0:
                time.sleep(self.settle_sec)
        except Exception:
            try:
                browser.close()
            except Exception:
                pass
            raise
        return browser, page

    def close(self) -> None:
        try:
            if self._browser is not None and self._owns_browser:
                self._browser.close()
        except Exception:
            pass
        finally:
            self._browser = None
            self._owns_browser = False
            self.page = None
        try:
            if self._pw is not None:
                self._pw.stop()
        except Exception:
            pass
        finally:
            self._pw = None
        if self._use_lock is not None:
            try:
                if self._session_mod is not None:
                    self._session_mod.release_use_lock(self._use_lock)
                else:
                    self._use_lock.close()
            except Exception:
                pass
            self._use_lock = None

    def __enter__(self) -> "AQLibClient":
        return self.connect()

    def __exit__(self, *exc) -> None:
        self.close()

    # ----- 目录信息 -----
    def _ensure_catalog(self) -> dict:
        if self._catalog is None:
            self._catalog = load_catalog(self.catalog_file)
        return self._catalog

    def catalog_methods(self, service: str) -> list[str]:
        svc = (self._ensure_catalog().get("services") or {}).get(service) or {}
        return sorted((svc.get("methods") or {}).keys())

    def describe(self, service: str | None = None, member: str | None = None):
        cat = self._ensure_catalog()
        if service is None:
            return cat
        return catalog_describe(cat, service, member)

    def events(self, namespace: str | None = None, pattern: str | None = None) -> dict:
        return catalog_events(self._ensure_catalog(), namespace, pattern)

    # ----- 调用 -----
    def _bridge(self, req: dict) -> dict:
        if self.page is None:
            raise RuntimeError("尚未连接游戏页面，先 client.connect() 或使用 with connect() as client")
        try:
            return self.page.evaluate(BRIDGE_JS, req)
        except Exception as exc:
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    def call(self, service: str, method: str, *args, timeout_ms: int | None = None,
             callback: bool = False, callback_at: int | None = None, event: str | None = None,
             wait_for: str | None = None, max_keys: int | None = None, max_depth: int | None = None,
             include_private: bool = False) -> dict:
        req = build_request(service, method, list(args), callback=callback, callback_at=callback_at,
                            event=event, wait_for=wait_for, timeout_ms=timeout_ms or self.timeout_ms,
                            max_keys=max_keys, max_depth=max_depth, include_private=include_private)
        return self._bridge(req)

    def call_raw(self, args: list | None = None, **kwargs) -> dict:
        """参数列表已经是 Python 列表时使用（等价于 call(service, method, *args)）。"""
        service = kwargs.pop("service")
        method = kwargs.pop("method")
        return self.call(service, method, *(args or []), **kwargs)

    def call_batch(self, requests: list[dict]) -> dict:
        """在一次页面调用内顺序执行多个 service/xt 子请求，返回 {ok, value: [subresult...]}。"""
        return self._bridge(build_batch_request(requests))

    def get(self, service: str, prop: str, max_keys: int | None = None, max_depth: int | None = None,
            include_private: bool = False) -> dict:
        return self._bridge(build_request(service, prop, action="get", max_keys=max_keys,
                                          max_depth=max_depth, include_private=include_private))

    def eval(self, js: str):
        if self.page is None:
            raise RuntimeError("尚未连接游戏页面，先 client.connect() 或使用 with connect() as client")
        return self.page.evaluate(js)

    def service(self, name: str) -> ServiceProxy:
        return ServiceProxy(self, name)

    def __getattr__(self, item: str):
        if item.startswith("_"):
            raise AttributeError(item)
        if item in ("page", "cdp", "headless", "timeout_ms", "catalog_file", "chromium", "startup_timeout", "settle_sec"):
            raise AttributeError(item)
        return ServiceProxy(self, item)


def connect(cdp: str | None = None, **kwargs) -> AQLibClient:
    """连接已登录游戏页面并返回客户端（可作上下文管理器）。"""
    return AQLibClient(cdp, **kwargs).connect()


# ----- 命令行 -----

def _format_method(service: str, name: str, meta: dict) -> str:
    params = ", ".join(meta.get("params") or [])
    return f"{service}.{name}({params})"


def _emit(payload, args) -> None:
    text = json.dumps(payload, ensure_ascii=False, indent=None if getattr(args, "compact", False) else 2)
    out = getattr(args, "out", None)
    if out:
        try:
            out = WRITE_UTILS.assert_outside_repo(out, label="--out", repo_root=REPO)
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc
        WRITE_UTILS.atomic_write_text(out, text + "\n")
        print(out)
    else:
        print(text)


def _client_from_args(args) -> AQLibClient:
    return AQLibClient(getattr(args, "cdp", None), headless=getattr(args, "headless", False),
                       timeout_ms=getattr(args, "timeout", 10000), chromium=getattr(args, "chromium", None))


def cmd_list(args) -> int:
    cat = load_catalog(args.catalog)
    services = cat.get("services") or {}
    declared = set(cat.get("declared") or [])
    pattern = (args.filter or "").lower()
    if args.methods:
        rows = []
        for svc in sorted(set(services) | declared):
            entry = services.get(svc)
            if entry is None:
                continue
            for name, meta in (entry.get("methods") or {}).items():
                line = _format_method(svc, name, meta)
                if pattern and pattern not in line.lower():
                    continue
                rows.append((svc, name, meta, line))
        if args.json:
            _emit([{"service": s, "method": m, **meta} for s, m, meta, _ in rows], args)
            return 0
        for _, _, _, line in rows:
            print(line)
        return 0
    names = []
    for svc in sorted(set(services) | declared):
        if pattern and pattern not in svc.lower():
            continue
        names.append(svc)
    if args.json:
        _emit([{
            "name": n,
            "instantiated": n in services,
            "declared": n in declared,
            "methods": sorted(((services.get(n) or {}).get("methods") or {}).keys()),
        } for n in names], args)
        return 0
    for n in names:
        if n in services:
            print(n)
        else:
            print(f"{n}  (已声明, 未实例化)")
    return 0


def cmd_describe(args) -> int:
    cat = load_catalog(args.catalog)
    if args.member:
        info = catalog_describe(cat, args.service, args.member)
        if args.json:
            _emit(info, args)
        elif info["kind"] == "method":
            print(_format_method(args.service, info["name"], info))
        else:
            print(f"{args.service}.{info['name']}: {info['type']}")
        return 0
    svc = catalog_describe(cat, args.service)
    if args.json:
        _emit({"service": args.service, **svc}, args)
        return 0
    print(f"{args.service}")
    params = []
    for name, meta in (svc.get("methods") or {}).items():
        params.append(_format_method(args.service, name, meta))
    if params:
        print("  方法：")
        for line in params:
            print(f"    {line}")
    props = svc.get("properties") or {}
    if props:
        print("  属性：")
        for name, typ in props.items():
            print(f"    {args.service}.{name}: {typ}")
    return 0


def cmd_events(args) -> int:
    cat = load_catalog(args.catalog)
    events = catalog_events(cat, args.namespace, args.filter)
    if args.json:
        _emit(events, args)
        return 0
    for ns, consts in events.items():
        for name, value in consts.items():
            print(f"{ns}.{name} = {json.dumps(value, ensure_ascii=False)}")
    return 0


def cmd_call(args) -> int:
    service, method = parse_target(args.target)
    if args.json_args:
        try:
            values = json.loads(args.json_args)
        except Exception as exc:
            raise SystemExit(f"--json-args 不是合法 JSON：{exc}") from exc
        if not isinstance(values, list):
            raise SystemExit("--json-args 必须是 JSON 数组")
        if args.values:
            raise SystemExit("--json-args 与位置参数不能同时使用")
    else:
        values = [parse_cli_arg(v) for v in args.values]
    client = _client_from_args(args)
    with client:
        res = client.call(service, method, *values, callback=args.callback, callback_at=args.callback_at,
                          event=args.event, wait_for=args.wait, max_keys=args.max_keys, max_depth=args.max_depth,
                          include_private=args.include_private)
    _emit(res, args)
    return 0 if res.get("ok") else 2


def cmd_get(args) -> int:
    service, prop = parse_target(args.target)
    client = _client_from_args(args)
    with client:
        res = client.get(service, prop, max_keys=args.max_keys, max_depth=args.max_depth,
                         include_private=args.include_private)
    _emit(res, args)
    return 0 if res.get("ok") else 2


def cmd_eval(args) -> int:
    client = _client_from_args(args)
    with client:
        try:
            value = client.eval(args.js)
        except Exception as exc:
            _emit({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, args)
            return 2
    _emit({"ok": True, "value": value}, args)
    return 0


def cmd_dump_catalog(args) -> int:
    client = AQLibClient(getattr(args, "cdp", None), headless=getattr(args, "headless", False),
                         chromium=getattr(args, "chromium", None))
    with client:
        try:
            res = client.page.evaluate(CATALOG_JS)
        except Exception as exc:
            raise SystemExit(f"接口目录探测失败：{type(exc).__name__}: {exc}") from exc
    if not isinstance(res, dict) or res.get("error"):
        raise SystemExit(f"接口目录探测失败：{(res or {}).get('error') if isinstance(res, dict) else res}")
    cat = {
        "schema": CATALOG_SCHEMA,
        "generatedAt": now_utc(),
        "source": "live-h5",
        "url": res.get("url") or H5_URL,
        "declared": res.get("declared") or [],
        "services": res.get("services") or {},
        "events": res.get("events") or {},
    }
    out = os.path.abspath(args.out or CATALOG_FILE)
    WRITE_UTILS.atomic_write_json(out, cat, indent=1)
    n_methods = sum(len(s.get("methods") or {}) for s in cat["services"].values())
    n_props = sum(len(s.get("properties") or {}) for s in cat["services"].values())
    n_events = sum(len(v) for v in cat["events"].values())
    print(f"接口目录已写入：{out}")
    print(f"服务 {len(cat['services'])} 个（已声明 {len(cat['declared'])} 个），方法 {n_methods} 个，属性 {n_props} 个，"
          f"事件命名空间 {len(cat['events'])} 个（常量 {n_events} 个）")
    return 0


def _add_live_args(ap: argparse.ArgumentParser) -> None:
    ap.add_argument("--cdp", help=f"已登录浏览器的 CDP 地址（默认环境变量 AOQI_CDP 或 {DEFAULT_CDP}）")
    ap.add_argument("--headless", action="store_true",
                    help="复用共享登录会话（默认即 CDP；不存在时自动启动共享无头会话）")
    ap.add_argument("--chromium", help="配合 --headless 指定浏览器可执行文件（默认读取 AOQI_CHROMIUM 或系统 Chromium）")
    ap.add_argument("--out", help="把结果 JSON 写到指定文件（仓库外临时路径），stdout 只打印文件路径")
    ap.add_argument("--compact", action="store_true", help="紧凑 JSON 输出")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="奥奇传说 H5 接口统一包装")
    sub = ap.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list", help="离线列出接口目录中的服务/方法")
    p_list.add_argument("--filter", help="按名称子串过滤（不区分大小写）")
    p_list.add_argument("--methods", action="store_true", help="列出方法签名而不是服务名")
    p_list.add_argument("--json", action="store_true", help="输出 JSON")
    p_list.add_argument("--catalog", help=f"接口目录文件（默认 {CATALOG_FILE}）")
    p_list.add_argument("--out", help="结果写入文件")
    p_list.add_argument("--compact", action="store_true")
    p_list.set_defaults(func=cmd_list)

    p_desc = sub.add_parser("describe", help="离线查看服务或方法/属性说明")
    p_desc.add_argument("service")
    p_desc.add_argument("member", nargs="?")
    p_desc.add_argument("--json", action="store_true")
    p_desc.add_argument("--catalog")
    p_desc.add_argument("--out")
    p_desc.add_argument("--compact", action="store_true")
    p_desc.set_defaults(func=cmd_describe)

    p_ev = sub.add_parser("events", help="离线查询事件常量")
    p_ev.add_argument("--namespace", help="只查某个事件命名空间（如 PetDataEvent）")
    p_ev.add_argument("--filter", help="按命名空间/常量名/值子串过滤")
    p_ev.add_argument("--json", action="store_true")
    p_ev.add_argument("--catalog")
    p_ev.add_argument("--out")
    p_ev.add_argument("--compact", action="store_true")
    p_ev.set_defaults(func=cmd_events)

    p_call = sub.add_parser("call", help="实时调用服务方法")
    p_call.add_argument("target", help="Service.method")
    p_call.add_argument("values", nargs="*", help="按 JSON 字面量解析的参数（解析失败按字符串）")
    p_call.add_argument("--json-args", help="直接用 JSON 数组给全部参数")
    p_call.add_argument("--callback", action="store_true", help="向参数列表插入回调函数并等它被调用")
    p_call.add_argument("--callback-at", type=int, help="回调函数插入位置（默认追加到末尾）")
    p_call.add_argument("--event", help="调用期间监听服务事件，事件触发即返回")
    p_call.add_argument("--wait", choices=["return", "callback", "event", "any"], help="等待哪个信号结束")
    p_call.add_argument("--timeout", type=int, default=10000, help="超时毫秒数（默认 10000）")
    p_call.add_argument("--max-keys", type=int, help="序列化时对象/数组最多保留的键数（默认 500）")
    p_call.add_argument("--max-depth", type=int, help="序列化最大深度（默认 6）")
    p_call.add_argument("--include-private", action="store_true", help="同时输出实例的下划线内部字段")
    _add_live_args(p_call)
    p_call.set_defaults(func=cmd_call)

    p_get = sub.add_parser("get", help="实时读取服务属性")
    p_get.add_argument("target", help="Service.property")
    p_get.add_argument("--max-keys", type=int, help="序列化时对象/数组最多保留的键数（默认 500）")
    p_get.add_argument("--max-depth", type=int, help="序列化最大深度（默认 6）")
    p_get.add_argument("--include-private", action="store_true", help="同时输出实例的下划线内部字段")
    _add_live_args(p_get)
    p_get.set_defaults(func=cmd_get)

    p_eval = sub.add_parser("eval", help="在游戏页面执行一段 JS 表达式")
    p_eval.add_argument("js")
    _add_live_args(p_eval)
    p_eval.set_defaults(func=cmd_eval)

    p_dump = sub.add_parser("dump-catalog", help="从运行中的游戏页面重新生成接口目录")
    p_dump.add_argument("--out", help=f"输出文件（默认 {CATALOG_FILE}）")
    p_dump.add_argument("--cdp")
    p_dump.add_argument("--headless", action="store_true")
    p_dump.add_argument("--chromium")
    p_dump.set_defaults(func=cmd_dump_catalog)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except RuntimeError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
