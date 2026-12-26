#!/usr/bin/env python3
"""奥奇传说 H5 账号扫描：用已保存的账号凭据自动换新会话并更新已拥有精灵与昵称卡清单。

用法（在仓库根目录执行）：
  python3 scripts/aoqi-scan.py
  python3 scripts/aoqi-scan.py --regen-pool   # 不重登，只读缓存刷新已建模候选池
  python3 scripts/aoqi-scan.py --bind-history --history /path/to/Chrome/Default/History
  python3 scripts/aoqi-scan.py --login-dir ~/.aoqi-login --out-dir ~/aoqi-out

凭据默认保存在仓库根目录 .aoqi-login/account.json（权限 600，已被 .gitignore 忽略，切勿提交）。
扫描依赖 Playwright 与 Chromium；可用 --chromium PATH 或环境变量 AOQI_CHROMIUM 指定浏览器路径。
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import os
import re
import shutil
import sqlite3
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DEFAULT_LOGIN_DIR = os.path.join(REPO, ".aoqi-login")
DEFAULT_OUT_DIR = REPO
LOGIN_DIR = DEFAULT_LOGIN_DIR
ACCOUNT_FILE = os.path.join(LOGIN_DIR, "account.json")
LAST_SCAN_FILE = os.path.join(LOGIN_DIR, "last-scan.json")
OWNED_FILE = os.path.join(DEFAULT_OUT_DIR, "aoqi-owned.json")
POOL_FILE = os.path.join(DEFAULT_OUT_DIR, "aoqi-own-pool.json")
INDEX_FILE = os.path.join(REPO, "docs", "data", "spirits-index.json")
MODELED_FILE = os.path.join(REPO, "docs", "data", "modeled-sids.json")
H5_URL = "https://aoqi.100bt.com/h5/index.html?gId=7"
CB_URL = "https://account.100bt.com/qq/h5qqlogincallback.action"
UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1"

SCAN_JS = r"""
(async () => {
  const A = window.AQLib;
  const out = {pets: [], errs: [], url: location.href};
  if (!A || !A.ServiceContainer) { out.errs.push('no AQLib'); return out; }
  const SC = A.ServiceContainer;
  const seen = {};
  function add(p, bag) {
    if (!p) return;
    const rid = Number(p.raceId), pid = Number(p.id);
    if (!rid || !pid) return;
    const k = bag + ':' + pid;
    if (seen[k]) return;
    seen[k] = 1;
    out.pets.push({raceId: rid, id: pid, name: String(p.name || ''), level: Number(p.level) || 0, power: Number(p.battlePower) || 0, bag: bag});
  }
  try {
    const pd = SC.getService('PetDataService');
    const pack = pd.getMyPets(0, false) || [];
    out.packCount = pack.length;
    pack.forEach(p => add(p, 'pack'));
  } catch (e) { out.errs.push('pack: ' + (e && e.message || e)); }
  try {
    const ws = SC.getService('PetWarehouseService');
    await new Promise((resolve) => {
      let done = false;
      const finish = () => { if (done) return; done = true; clearTimeout(timer); resolve(); };
      const timer = setTimeout(() => { out.errs.push('vip: timeout'); finish(); }, 8000);
      try {
        ws.viewAllPetInWarehouse((list) => {
          out.vipCount = (list || []).length;
          (list || []).forEach(p => add(p, 'vip'));
          finish();
        });
      } catch (e) { out.errs.push('vip: ' + (e && e.message || e)); finish(); }
    });
  } catch (e) { out.errs.push('vip svc: ' + (e && e.message || e)); }
  out.nicknameCards = {owned: [], ownedCount: 0, capacity: 0, maxCapacity: 0};
  try {
    const ncs = SC.getService('NNameCardService');
    if (!ncs) {
      out.errs.push('nick: service missing');
    } else {
      const mats = ncs.materialsMap || {};
      const mine = ncs.myMaterialsMap || {};
      const cards = [];
      for (const k of Object.keys(mine)) {
        const e = mine[k] || {};
        const id = Number(e._materialId || k) || 0;
        const def = mats[k] || mats[String(id)] || {};
        const vals = e.values || {};
        const qty = Number(vals.quantity);
        const used = Number(vals.usedUp);
        let gatheredAt = '';
        try {
          if (e._gatherTime) gatheredAt = new Date(Number(e._gatherTime)).toISOString();
        } catch (e3) {}
        cards.push({
          id: id,
          name: String(def._name || ''),
          description: String(def._description || ''),
          quality: String(def._qualityRule || ''),
          quantity: Number.isFinite(qty) ? qty : 0,
          usedUp: Number.isFinite(used) ? used : 0,
          gatheredAt: gatheredAt
        });
      }
      cards.sort((a, b) => a.id - b.id);
      out.nicknameCards.owned = cards;
      out.nicknameCards.ownedCount = cards.length;
      try {
        const ns = SC.getService('NickNameCardService');
        if (ns) {
          out.nicknameCards.capacity = Number(ns.getNickNameCardCapacity()) || 0;
          out.nicknameCards.maxCapacity = Number(ns.getNickNameMaxCardCapacity()) || 0;
        }
      } catch (e2) { out.errs.push('nick caps: ' + (e2 && e2.message || e2)); }
    }
  } catch (e) { out.errs.push('nick: ' + (e && e.message || e)); }
  return out;
})()
"""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def now_utc() -> str:
    return dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_callback_url(url: str) -> dict | None:
    try:
        u = urllib.parse.urlparse(url)
        q = urllib.parse.parse_qs(u.query)
        game_id = (q.get("gameId") or [""])[0]
        duoduo = (q.get("duoduoId") or [""])[0]
        uu = (q.get("uuId") or [""])[0]
        secret = (q.get("secretCode") or [""])[0]
        if "h5qqlogincallback.action" not in u.path or not (game_id and duoduo and uu and secret):
            return None
        return {"gameId": game_id, "duoduoId": duoduo, "uuId": uu, "secretCode": secret}
    except Exception:
        return None


def _history_urls(path: str) -> list[str]:
    """优先按访问时间倒序读 Chromium History 的 urls 表；数据库被占用时用临时副本。"""
    tmp = None
    try:
        try:
            con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
            rows = con.execute(
                "select url from urls where url like '%h5qqlogincallback.action%' order by last_visit_time desc limit 20"
            ).fetchall()
            con.close()
            return [r[0] for r in rows]
        except sqlite3.Error:
            fd, tmp = tempfile.mkstemp(prefix="aoqi-history-", suffix=".sqlite")
            os.close(fd)
            shutil.copy2(path, tmp)
            con = sqlite3.connect(tmp)
            rows = con.execute(
                "select url from urls where url like '%h5qqlogincallback.action%' order by last_visit_time desc limit 20"
            ).fetchall()
            con.close()
            return [r[0] for r in rows]
    except Exception:
        return []
    finally:
        if tmp and os.path.exists(tmp):
            os.remove(tmp)


def bind_from_history(history_path: str | None = None) -> dict:
    if history_path:
        paths = [history_path]
    else:
        paths = [os.path.join(LOGIN_DIR, "profile", "Default", "History")]
        paths = [p for p in paths if os.path.exists(p)]
    best = None
    for path in paths:
        if not path or not os.path.exists(path):
            continue
        urls = _history_urls(path)
        if not urls:
            # 兜底：从二进制 History 中按正则提取
            raw = open(path, "rb").read().decode("utf-8", "ignore")
            urls = [m.group(0).split("奥奇")[0].rstrip("\\") for m in re.finditer(
                r"https://account\.100bt\.com/qq/h5qqlogincallback\.action\?[^\s\x00-\x1f\"<>]+", raw)]
        for url in urls:
            cred = parse_callback_url(url)
            if cred:
                best = cred
                break
        if best:
            break
    if not best:
        raise SystemExit("未在浏览器历史里找到 QQ 登录回调凭据；请先扫码登录一次。")
    # 立刻验证已提取出的凭据
    fetch_session_cookie(best)
    os.makedirs(LOGIN_DIR, exist_ok=True)
    account = {"schema": "aoqi-account/1", **best, "savedAt": now_utc(), "source": "qq-h5-callback"}
    with open(ACCOUNT_FILE, "w", encoding="utf-8") as f:
        json.dump(account, f, ensure_ascii=False, indent=2)
    os.chmod(ACCOUNT_FILE, 0o600)
    print(f"已保存账号凭据：duoduoId=***{str(best['duoduoId'])[-2:]}（后续可自动换新会话）")
    return account


def load_account() -> dict:
    if not os.path.exists(ACCOUNT_FILE):
        raise SystemExit("缺少 .aoqi-login/account.json；请先执行 python3 aoqi-scan.py --bind-history（或重新扫码登录）。")
    acc = json.load(open(ACCOUNT_FILE, encoding="utf-8"))
    for k in ("gameId", "duoduoId", "uuId", "secretCode"):
        if not acc.get(k):
            raise SystemExit(f"账号凭据字段缺失：{k}")
    return acc


def callback_url(acc: dict) -> str:
    params = {
        "gameId": acc["gameId"],
        "duoduoId": acc["duoduoId"],
        "uuId": acc["uuId"],
        "secretCode": acc["secretCode"],
        "refer": H5_URL,
    }
    return CB_URL + "?" + urllib.parse.urlencode(params)


def fetch_session_cookie(acc: dict) -> str:
    """调用 QQ 登录回调换取新的 h5_auth_sid（URL 编码值），失败则提示重新绑定。"""
    req = urllib.request.Request(callback_url(acc), headers={"User-Agent": UA})
    try:
        resp = urllib.request.build_opener(NoRedirect).open(req, timeout=25)
        sc = resp.headers.get("Set-Cookie") or ""
    except urllib.error.HTTPError as e:
        sc = e.headers.get("Set-Cookie") or ""
        if e.code not in (301, 302, 303, 307, 308) or "h5_auth_sid=" not in sc:
            raise SystemExit(f"登录回调失败（HTTP {e.code}）：保存的账号凭据可能已失效，需要重新扫码登录后执行 --bind-history。")
    except Exception as e:
        raise SystemExit(f"登录回调请求失败：{type(e).__name__}: {e}")
    m = re.search(r"h5_auth_sid=([^;]+)", sc)
    if not m:
        raise SystemExit("登录回调未返回 h5_auth_sid；保存的账号凭据可能已失效，需要重新扫码登录后执行 --bind-history。")
    return m.group(1)


def fetch_scan(acc: dict, chromium: str | None = None) -> dict:
    from playwright.sync_api import sync_playwright

    sid = fetch_session_cookie(acc)
    exe = chromium or os.environ.get("AOQI_CHROMIUM")
    if not exe:
        for cand in ("/usr/local/bin/chromium", shutil.which("chromium"),
                     shutil.which("chromium-browser"), shutil.which("google-chrome")):
            if cand and os.path.exists(cand):
                exe = cand
                break
    with sync_playwright() as p:
        launch_kwargs = {"headless": True}
        if exe:
            launch_kwargs["executable_path"] = exe
        browser = p.chromium.launch(**launch_kwargs)
        ctx = browser.new_context(viewport={"width": 1280, "height": 800}, locale="zh-CN", user_agent=UA)
        ctx.add_cookies([{
            "name": "h5_auth_sid", "value": sid, "domain": ".100bt.com", "path": "/",
            "httpOnly": False, "secure": True,
        }])
        pg = ctx.new_page()
        pg.goto(H5_URL, wait_until="domcontentloaded", timeout=60000)
        # 等 AQLib 出现后固定等待资源与配置初始化完成；不要提前反复调用 getMyPets，
        # 否则首次读取发生在配置未就绪时会抛 basicZhanDouLi 错误。
        deadline = time.time() + 30
        while time.time() < deadline:
            try:
                if pg.evaluate("() => !!(window.AQLib && window.AQLib.ServiceContainer)"):
                    break
            except Exception:
                pass
            time.sleep(0.5)
        else:
            browser.close()
            raise SystemExit("自动登录超时：H5 未加载出游戏框架。")
        time.sleep(11)
        val = None
        pack_ready = False
        for attempt in range(4):
            val = pg.evaluate(SCAN_JS)
            errs = val.get("errs") or []
            pack_err = any(str(e).startswith("pack:") for e in errs)
            nick_err = any(str(e).startswith("nick:") for e in errs)
            if not pack_err and (val.get("packCount") or 0) > 0:
                pack_ready = True
                if not nick_err or attempt == 3:
                    break
            time.sleep(3)
        if not pack_ready:
            browser.close()
            errs = "；".join((val or {}).get("errs") or [])
            raise SystemExit(f"背包精灵数据未就绪：{errs or '未知错误'}")
        browser.close()
    return val


def norm(s: str) -> str:
    out = re.sub(r"\s+", "", str(s or "").strip()).replace("（", "(").replace("）", ")")
    for ch in "•・．‧":
        out = out.replace(ch, "·")
    return out


def levenshtein(a: str, b: str) -> int:
    m, n = len(a), len(b)
    if not m:
        return n
    if not n:
        return m
    prev = list(range(n + 1))
    for i in range(1, m + 1):
        cur = [i] + [0] * n
        for j in range(1, n + 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] != b[j - 1]))
        prev = cur
    return prev[n]


def match_pets(pets: list[dict]) -> tuple[list[str], list[dict]]:
    """与 docs/owned.js 的 matchPets 保持同一套匹配规则。"""
    idx = json.load(open(INDEX_FILE, encoding="utf-8"))
    by_name: dict[str, list[str]] = {}
    by_alias: dict[str, list[str]] = {}
    by_suffix_base: dict[str, list[str]] = {}
    by_era: dict[str, list[tuple[str, str]]] = {}

    def add_unique(m: dict[str, list[str]], key: str, rid: str) -> None:
        arr = m.setdefault(key, [])
        if rid not in arr:
            arr.append(rid)

    for r in idx["rows"]:
        rid = str(r[0])
        key = norm(r[1])
        add_unique(by_name, key, rid)
        names_for_match = [key]
        if len(r) > 8 and r[8]:
            for alias in str(r[8]).split("|"):
                ak = norm(alias)
                if ak:
                    add_unique(by_alias, ak, rid)
                    names_for_match.append(ak)
        for nk in names_for_match:
            base = re.sub(r"\([^()]*\)$", "", nk)
            if base and base != nk:
                add_unique(by_suffix_base, base, rid)
        by_era.setdefault(r[2] or "", []).append((rid, re.sub(r"^\[[^\]]*\]", "", key)))

    cache: dict[str, list[str] | None] = {}

    def lookup(name: str):
        key = norm(name)
        if key in cache:
            return cache[key]
        ids = None
        if key in by_name:
            ids = by_name[key].copy()
        elif key in by_alias:
            ids = by_alias[key].copy()
        stripped = re.sub(r"\(旧\)$", "", key)
        if not ids and stripped != key:
            if stripped in by_name:
                ids = by_name[stripped].copy()
            elif stripped in by_alias:
                ids = by_alias[stripped].copy()
        if not ids and stripped in by_suffix_base:
            ids = by_suffix_base[stripped].copy()
        if not ids:
            m = re.match(r"^\[([^\]]+)\]", stripped)
            era = m.group(1) if m else "历代"
            base_name = re.sub(r"^\[[^\]]*\]", "", stripped)
            cands = [cid for cid, b in by_era.get(era, []) if levenshtein(base_name, b) <= 1]
            if len(cands) == 1:
                ids = cands
        cache[key] = ids
        return ids

    owned = set()
    unmatched = []
    for p in pets:
        ids = lookup(p.get("name", ""))
        if not ids:
            unmatched.append({
                "raceId": int(p.get("raceId") or 0),
                "id": int(p.get("id") or 0),
                "name": p.get("name", ""),
                "level": int(p.get("level") or 0),
                "bag": p.get("bag", ""),
            })
        else:
            owned.update(ids)
    return sorted(owned, key=lambda x: int(x)), unmatched

def regen_pool_from_owned(owned_file: str, pool_file: str) -> list[str]:
    """只读本地 aoqi-owned.json + 已建模清单刷新候选池，不重新登录账号。"""
    if not os.path.exists(owned_file):
        raise SystemExit(f"找不到拥有精灵缓存：{owned_file}；先运行一次 python3 scripts/aoqi-scan.py")
    data = json.load(open(owned_file, encoding="utf-8"))
    pets = data.get("pets")
    if pets:
        # 以当前图鉴索引重新匹配原始精灵列表，避免旧缓存里的 owned 字段漏掉后来补录的图鉴条目
        owned, _unmatched = match_pets(pets)
    else:
        owned = data.get("owned")
    if not owned:
        raise SystemExit(f"{owned_file}: 没有 owned/pets 数据，无法刷新候选池")
    modeled = set(json.load(open(MODELED_FILE, encoding="utf-8"))["ids"])
    pool = sorted({str(x) for x in owned} & modeled, key=lambda x: int(x))
    os.makedirs(os.path.dirname(os.path.abspath(pool_file)), exist_ok=True)
    with open(pool_file, "w", encoding="utf-8") as f:
        json.dump({"schema": "aoqi-own-pool/1", "updatedAt": now_utc(), "own_pool": pool},
                  f, ensure_ascii=False, indent=2)
    return pool


def main() -> None:
    global LOGIN_DIR, ACCOUNT_FILE, LAST_SCAN_FILE, OWNED_FILE, POOL_FILE
    ap = argparse.ArgumentParser(description="奥奇传说账号自动登录扫描")
    ap.add_argument("--bind-history", action="store_true", help="从 Chromium 历史提取最新 QQ 登录回调凭据并保存")
    ap.add_argument("--history", help="指定 History 文件路径（配合 --bind-history）")
    ap.add_argument("--login-dir", default=os.environ.get("AOQI_LOGIN_DIR") or DEFAULT_LOGIN_DIR,
                    help="凭据保存目录（默认仓库根目录 .aoqi-login，已被 .gitignore 忽略）")
    ap.add_argument("--out-dir", default=os.environ.get("AOQI_OUT_DIR") or DEFAULT_OUT_DIR,
                    help="aoqi-owned.json / aoqi-own-pool.json 输出目录（默认仓库根目录）")
    ap.add_argument("--chromium", help="Chromium 可执行文件路径（默认自动查找，也读取 AOQI_CHROMIUM）")
    ap.add_argument("--regen-pool", action="store_true",
                    help="不登录账号，只用已有 aoqi-owned.json 与已建模清单刷新 aoqi-own-pool.json")
    args = ap.parse_args()

    LOGIN_DIR = os.path.abspath(args.login_dir)
    ACCOUNT_FILE = os.path.join(LOGIN_DIR, "account.json")
    LAST_SCAN_FILE = os.path.join(LOGIN_DIR, "last-scan.json")
    out_dir = os.path.abspath(args.out_dir)
    OWNED_FILE = os.path.join(out_dir, "aoqi-owned.json")
    POOL_FILE = os.path.join(out_dir, "aoqi-own-pool.json")

    if args.regen_pool:
        if args.bind_history:
            raise SystemExit("--regen-pool 不能和 --bind-history 同时使用")
        pool = regen_pool_from_owned(OWNED_FILE, POOL_FILE)
        print(f"候选池已刷新：{len(pool)} 只 → {POOL_FILE}")
        return

    if args.bind_history:
        bind_from_history(args.history)
    acc = load_account()
    scan = fetch_scan(acc, args.chromium)
    if scan.get("errs"):
        print("扫描告警：", "；".join(scan["errs"]))
    pets = scan.get("pets") or []
    if not pets:
        raise SystemExit("扫描结果为空：登录可能失败，请重新绑定账号。")

    owned, unmatched = match_pets(pets)
    prev_names = set()
    if os.path.exists(OWNED_FILE):
        try:
            prev_names = {p.get("name", "") for p in json.load(open(OWNED_FILE, encoding="utf-8")).get("pets", [])}
        except Exception:
            prev_names = set()
    cur_names = {p.get("name", "") for p in pets}
    added = sorted(cur_names - prev_names)
    removed = sorted(prev_names - cur_names)

    ts = now_utc()
    cards_info = scan.get("nicknameCards")
    if not isinstance(cards_info, dict):
        cards_info = {"owned": [], "ownedCount": 0, "capacity": 0, "maxCapacity": 0}
    if not isinstance(cards_info.get("owned"), list):
        cards_info["owned"] = []
    cards_info["ownedCount"] = len(cards_info["owned"])
    out = {
        "schema": "aoqi-owned/1", "at": ts, "importedAt": ts, "scannedAt": ts,
        "pets": pets, "owned": owned, "unmatched": unmatched,
        "nicknameCards": cards_info, "errors": scan.get("errs", []),
    }
    os.makedirs(os.path.dirname(OWNED_FILE), exist_ok=True)
    with open(OWNED_FILE, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    modeled = set(json.load(open(MODELED_FILE, encoding="utf-8"))["ids"])
    pool = sorted(set(owned) & modeled, key=lambda x: int(x))
    with open(POOL_FILE, "w", encoding="utf-8") as f:
        json.dump({"schema": "aoqi-own-pool/1", "updatedAt": ts, "own_pool": pool}, f, ensure_ascii=False, indent=2)

    os.makedirs(LOGIN_DIR, exist_ok=True)
    with open(LAST_SCAN_FILE, "w", encoding="utf-8") as f:
        json.dump(scan, f, ensure_ascii=False, indent=1)
    os.chmod(LAST_SCAN_FILE, 0o600)

    bags = collections.Counter(p.get("bag", "") for p in pets)
    era = collections.Counter(p.get("name", "")[:4] if str(p.get("name", "")).startswith("[") else "无时代" for p in pets)
    print(f"扫描完成：{len(pets)} 条（背包 {bags.get('pack', 0)}、仓库 {bags.get('vip', 0)}）")
    print(f"图鉴匹配 {len(owned)} 只，未匹配 {len(unmatched)} 条；已建模候选池 {len(pool)} 只")
    print("时代分布：" + " ".join(f"{k}{v}" for k, v in era.most_common(8)))
    card_names = [str(c.get("name") or f"#{c.get('id', '?')}") for c in cards_info["owned"] if isinstance(c, dict)]
    card_cap = cards_info.get("capacity") or 0
    card_summary = f"昵称卡 {len(card_names)} 张"
    if card_cap:
        card_summary += f"（容量 {card_cap}）"
    print(card_summary + "：" + ("、".join(card_names) if card_names else "无"))
    if added:
        print("新增：" + "、".join(added))
    if removed:
        print("减少：" + "、".join(removed))
    if not added and not removed:
        print("与上次相比精灵清单无变化")


if __name__ == "__main__":
    main()