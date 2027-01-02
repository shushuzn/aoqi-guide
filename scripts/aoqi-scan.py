#!/usr/bin/env python3
"""奥奇传说 H5 账号扫描：用已保存的账号凭据自动换新会话并更新已拥有精灵与昵称卡清单。

用法（在仓库根目录执行；缓存默认写仓库上级目录，仓库外）：
  python3 scripts/aoqi-scan.py                               # 默认只刷新 owned,pool
  python3 scripts/aoqi-scan.py --need owned,pool,cards       # 按需只刷新指定域，其余保留旧缓存
  python3 scripts/aoqi-scan.py --need panels --panel-sids 321581,322228  # 只补抓目标精灵面板
  python3 scripts/aoqi-scan.py --need panels --refresh-panels            # 全量补抓仓库详情面板
  python3 scripts/aoqi-scan.py --regen-pool                  # 离线只刷新候选池
  python3 scripts/aoqi-scan.py --regen-panels                # 离线只刷新实际面板（合并旧面板）
  python3 scripts/aoqi-scan.py --bind-history --history /path/to/Chrome/Default/History
  python3 scripts/aoqi-scan.py --check-credential              # 只读检查已保存凭据并试换登录会话
  python3 scripts/aoqi-scan.py --login-dir ~/.aoqi-login --out-dir ~/aoqi-out

默认 --need owned,pool 快速刷新：只读取背包 + 仓库精灵列表并更新拥有清单/候选池，约 15 秒，
未要求刷新的 cards / panels 保留旧缓存；--need panels 时可先读背包面板并复用旧仓库面板，
只有 --panel-sids 定点或 --refresh-panels 全量才逐只 viewSinglePet 补抓仓库详情。

凭据默认保存在仓库上级 .aoqi-login/account.json（权限 600），旧仓库内 .aoqi-login 会在默认读取时自动复制迁移。
扫描依赖 Playwright 与 Chromium；可用 --chromium PATH 或环境变量 AOQI_CHROMIUM 指定浏览器路径。
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from aoqi.paths import default_login_dir  # noqa: E402

LEGACY_LOGIN_DIR = os.path.join(REPO, ".aoqi-login")
DEFAULT_LOGIN_DIR = str(default_login_dir(REPO))
DEFAULT_OUT_DIR = os.path.dirname(REPO)
LOGIN_DIR = DEFAULT_LOGIN_DIR
ACCOUNT_FILE = os.path.join(LOGIN_DIR, "account.json")
LAST_SCAN_FILE = os.path.join(LOGIN_DIR, "last-scan.json")
OWNED_FILE = os.path.join(DEFAULT_OUT_DIR, "aoqi-owned.json")
POOL_FILE = os.path.join(DEFAULT_OUT_DIR, "aoqi-own-pool.json")
PANELS_FILE = os.path.join(DEFAULT_OUT_DIR, "aoqi-own-panels.json")
INDEX_FILE = os.path.join(REPO, "docs", "data", "spirits-index.json")
MODELED_FILE = os.path.join(REPO, "docs", "data", "modeled-sids.json")


_repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)

from aoqi import (
    api_client,  # noqa: E402
    credentials,  # noqa: E402
    pet_matching,  # noqa: E402
)
from aoqi import write_utils as WRITE_UTILS  # noqa: E402
from aoqi.scan_core import (  # noqa: E402,F401
    NEED_SCOPES,
    PANEL_KEYS,
    SCAN_JS,
    _history_urls,
    load_json_dict,
    load_known_panels,
    merge_panels,
    normalize_panel,
    now_utc,
    parse_needs,
)

H5_URL = credentials.H5_URL
CB_URL = credentials.CB_URL
UA = credentials.UA
LOGIN_CALLBACK_ATTEMPTS = credentials.LOGIN_CALLBACK_ATTEMPTS
LOGIN_CALLBACK_RETRY_DELAY = credentials.LOGIN_CALLBACK_RETRY_DELAY
LOGIN_CALLBACK_RETRYABLE_HTTP = credentials.LOGIN_CALLBACK_RETRYABLE_HTTP
parse_callback_url = credentials.parse_callback_url
callback_url = credentials.callback_url
fetch_session_cookie = credentials.fetch_session_cookie


def _load_spirits_index():
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    import sys
    if repo not in sys.path:
        sys.path.insert(0, repo)
    from aoqi import spirits_index
    return spirits_index


SPIRITS_INDEX = _load_spirits_index()


def _load_api_module():
    return api_client


def _load_session_module():
    from aoqi import session as session_runtime
    return session_runtime











atomic_write_text = WRITE_UTILS.atomic_write_text


def bind_from_history(history_path: str | None = None) -> dict:
    if history_path:
        paths = [history_path]
    else:
        paths = [os.path.join(LOGIN_DIR, "profile", "Default", "History")]
        same_as_default = os.path.realpath(LOGIN_DIR) == os.path.realpath(DEFAULT_LOGIN_DIR)
        legacy_differs = os.path.realpath(LEGACY_LOGIN_DIR) != os.path.realpath(LOGIN_DIR)
        if same_as_default and legacy_differs:
            paths.append(os.path.join(LEGACY_LOGIN_DIR, "profile", "Default", "History"))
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
    atomic_write_text(ACCOUNT_FILE, json.dumps(account, ensure_ascii=False, indent=2), mode=0o600)
    print(f"已保存账号凭据：duoduoId=***{str(best['duoduoId'])[-2:]}（后续可自动换新会话）")
    return account


def migrate_legacy_login_if_needed() -> bool:
    """默认凭据目录在仓库外；默认路径缺失而旧仓库内凭据存在时复制迁移（保留旧文件）。"""
    return credentials.migrate_legacy_login_if_needed(
        ACCOUNT_FILE, os.path.join(LEGACY_LOGIN_DIR, "account.json"),
        default_login_dir=DEFAULT_LOGIN_DIR, login_dir=LOGIN_DIR,
    )


def load_account() -> dict:
    migrate_legacy_login_if_needed()
    return credentials.load_account_file(ACCOUNT_FILE)


def check_credentials() -> dict:
    """只读检查保存的账号凭据（字段/权限 + 试换登录回调会话），不启动浏览器、不写缓存。"""
    acc = load_account()
    st = os.stat(ACCOUNT_FILE)
    mode = st.st_mode & 0o777
    saved_at = acc.get("savedAt") or "unknown"
    masked = str(acc.get("duoduoId") or "")[-2:]
    print(f"凭证文件：{ACCOUNT_FILE}")
    print(f"字段：gameId={acc.get('gameId')} duoduoId=***{masked} uuId/secretCode=已保存；savedAt={saved_at} mode={oct(mode)}")
    fetch_session_cookie(acc)
    print("登录回调：成功取得 h5_auth_sid（凭据有效；未进入游戏页面，未发送账号写请求）")
    return {
        "ok": True,
        "path": ACCOUNT_FILE,
        "savedAt": saved_at,
        "mode": oct(mode),
        "fields": ["gameId", "duoduoId", "uuId", "secretCode"],
        "callback": "ok",
        "sessionCookie": True,
        "wroteCache": False,
    }


def collect_scan_from_page(pg, known_panels: dict | None = None, max_attempts: int = 4,
                           skip_panels: bool = True, need_cards: bool = True,
                           panel_targets: list[str] | None = None) -> dict:
    """读取账号页面数据。默认跳过仓库逐只详情补抓（快速刷新）；cards 与面板目标按需读取。"""
    val = None
    pack_ready = False
    for attempt in range(max_attempts):
        pg.evaluate(
            "(args) => { window.__aoqiKnownPanels = args.known || {}; window.__aoqiSkipPanels = !!args.skip;"
            " window.__aoqiNeedCards = !!args.cards; window.__aoqiPanelTargets = args.targets || null; }",
            {"known": known_panels or {}, "skip": bool(skip_panels), "cards": bool(need_cards),
             "targets": panel_targets or None},
        )
        val = pg.evaluate(SCAN_JS.replace("__PET_DATA_HELPERS__", WRITE_UTILS.PET_DATA_HYDRATION_JS))
        errs = val.get("errs") or []
        pack_err = any(str(e).startswith(("pack:", "pet:pack:")) for e in errs)
        nick_err = any(str(e).startswith("nick:") for e in errs)
        if not pack_err and (val.get("packCount") or 0) > 0:
            pack_ready = True
            if not nick_err or attempt == max_attempts - 1:
                break
        time.sleep(3)
    if not pack_ready:
        errs = "；".join((val or {}).get("errs") or [])
        raise SystemExit(f"背包精灵数据未就绪：{errs or '未知错误'}")
    return val


def fetch_scan_cdp(cdp_url: str, known_panels: dict | None = None, skip_panels: bool = True,
                   need_cards: bool = True, panel_targets: list[str] | None = None,
                   max_attempts: int = 10) -> dict:
    """连接共享登录会话扫描，复用常驻页面，不重新登录也不关闭浏览器。"""
    from playwright.sync_api import sync_playwright

    session = _load_session_module()
    lock = session.acquire_use_lock(cdp_url)
    try:
        with sync_playwright() as p:
            browser = p.chromium.connect_over_cdp(cdp_url)
            pages = []
            for ctx in browser.contexts:
                pages.extend(ctx.pages)
            candidates = [pg for pg in pages if "aoqi.100bt.com" in (pg.url or "")]
            if not candidates:
                raise SystemExit(f"{cdp_url} 中没有已打开的奥奇传说页面")
            pg = None
            for cand in candidates:
                try:
                    if cand.evaluate("() => !!(window.AQLib && window.AQLib.ServiceContainer)"):
                        pg = cand
                        break
                except Exception:
                    continue
            if pg is None:
                raise SystemExit("奥奇页面尚未加载出游戏框架（AQLib）；请等游戏进入主界面后再试。")
            return collect_scan_from_page(pg, known_panels, max_attempts=max_attempts,
                                          skip_panels=skip_panels, need_cards=need_cards,
                                          panel_targets=panel_targets)
    finally:
        session.release_use_lock(lock)


def fetch_scan(acc: dict, chromium: str | None = None, known_panels: dict | None = None,
               skip_panels: bool = True, need_cards: bool = True,
               panel_targets: list[str] | None = None, ready_timeout: float = 90.0,
               scan_attempts: int = 20) -> dict:
    """确保共享登录会话就绪后复用同一页面扫描，不再每个脚本单启浏览器。"""
    session = _load_session_module()
    cdp_url = os.environ.get("AOQI_CDP") or "http://127.0.0.1:9333"
    try:
        session.ensure_session(
            cdp_url, chromium=chromium or os.environ.get("AOQI_CHROMIUM"),
            timeout=max(120.0, float(ready_timeout)),
        )
    except Exception as exc:
        raise SystemExit(f"自动登录失败：{exc}") from exc
    return fetch_scan_cdp(
        cdp_url, known_panels, skip_panels=skip_panels, need_cards=need_cards,
        panel_targets=panel_targets, max_attempts=scan_attempts,
    )


norm = pet_matching.norm
levenshtein = pet_matching.levenshtein


def load_index() -> dict:
    return pet_matching.load_index(INDEX_FILE)


def make_lookup():
    return pet_matching.make_lookup(INDEX_FILE)


def make_pet_sid_resolver():
    return pet_matching.make_pet_sid_resolver(INDEX_FILE)


def match_pets(pets: list[dict]) -> tuple[list[str], list[dict]]:
    return pet_matching.match_pets(pets, INDEX_FILE)


def summoner_id_of(pet: dict) -> int:
    """读取账号精灵的契约召唤师实例 id；普通精灵返回 0。"""
    if not isinstance(pet, dict):
        return 0
    try:
        return int(pet.get("summonerId") or pet.get("_summonerId") or 0)
    except (TypeError, ValueError):
        return 0


def deployable_owned_sids(pets: list[dict]) -> list[str]:
    """返回全部已拥有图鉴 sid：背包（bag=pack）与仓库（bag=vip）一起纳入，排除契约兽（summonerId > 0）。

    仓库精灵必须进入候选池参与求解；若命中仓库精灵，写阵前需通过背包/仓库搬运接口取回背包并重扫。
    契约兽由 --summon-pair / 关卡 own_contracts 配对机制单独处理，不能作为普通候选单独上阵。
    """
    resolver = make_pet_sid_resolver()
    sids = set()
    for pet in pets or []:
        if not isinstance(pet, dict):
            continue
        if str(pet.get("bag") or "") not in ("pack", "vip"):
            continue
        if summoner_id_of(pet) > 0:
            continue
        sid = resolver(pet)
        if sid:
            sids.add(str(sid))
    return sorted(sids, key=lambda x: int(x))


def warehouse_only_sids(pets: list[dict]) -> list[str]:
    """返回仅在仓库（bag=vip）拥有的图鉴 sid，供候选池标注“仓库，需取回”。"""
    resolver = make_pet_sid_resolver()
    pack: set[str] = set()
    vip: set[str] = set()
    for pet in pets or []:
        if not isinstance(pet, dict) or summoner_id_of(pet) > 0:
            continue
        sid = resolver(pet)
        if not sid:
            continue
        bag = str(pet.get("bag") or "")
        if bag == "pack":
            pack.add(str(sid))
        elif bag == "vip":
            vip.add(str(sid))
    return sorted(vip - pack, key=lambda x: int(x))




def panels_from_pets(pets: list[dict]) -> dict[str, dict]:
    """把账号精灵的实际六维面板按图鉴 sid 汇总；同名多形态用属性区分，仍不唯一的跳过。"""
    lookup = make_lookup()
    idx = load_index()
    idx_attr = {str(r[0]): str(r[3] or "") for r in idx["rows"]}
    panels: dict[str, dict] = {}
    for p in pets:
        panel = normalize_panel(p.get("panel"))
        if not panel:
            continue
        ids = lookup(p.get("name", "")) or []
        if len(ids) > 1:
            attr = str(p.get("attr") or "")
            if attr:
                matched = [sid for sid in ids if idx_attr.get(str(sid), "") == attr]
                if len(matched) == 1:
                    ids = matched
        if len(ids) != 1:
            continue
        panels[str(ids[0])] = panel
    return {sid: panels[sid] for sid in sorted(panels, key=lambda x: int(x))}








def resolve_panel_targets(sids: str | None, names: str | None) -> list[str]:
    """把 --panel-sids（图鉴 sid，兼容别名）解析成游戏内精灵名列表；--panel-names 直接使用。"""
    targets: list[str] = []
    if sids:
        idx = load_index()
        by_sid = {str(r[0]): r for r in idx.get("rows") or []}
        unknown = []
        for raw in str(sids).split(","):
            sid = raw.strip()
            if not sid:
                continue
            row = by_sid.get(sid)
            if not row:
                unknown.append(sid)
                continue
            targets.append(str(row[1]))
            if len(row) > 8 and row[8]:
                targets.extend(str(a).strip() for a in str(row[8]).split("|") if str(a).strip())
        if unknown:
            raise SystemExit("未知图鉴 sid：" + ",".join(unknown))
    if names:
        targets.extend(x.strip() for x in str(names).split(",") if x.strip())
    return list(dict.fromkeys(targets))




def load_modeled_ids() -> set[str]:
    try:
        data = WRITE_UTILS.load_json_object(MODELED_FILE, label="已建模清单")
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    ids = data.get("ids")
    if not isinstance(ids, list):
        raise SystemExit(f"已建模清单缺少 ids 列表：{MODELED_FILE}")
    if any(isinstance(x, bool) or not isinstance(x, (str, int)) or not str(x).strip() for x in ids):
        raise SystemExit(f"已建模清单 ids 含非法条目：{MODELED_FILE}")
    return {str(x) for x in ids}




def write_panels_file(pets: list[dict], panels_file: str, merge_existing: bool = False,
                      keep_sids: set[str] | None = None) -> dict[str, dict]:
    panels = panels_from_pets(pets)
    if merge_existing:
        panels = merge_panels(load_json_dict(panels_file), panels, keep_sids=keep_sids)
    atomic_write_text(panels_file, json.dumps(panels, ensure_ascii=False, indent=2))
    return panels


def regen_panels_from_owned(owned_file: str, panels_file: str) -> dict[str, dict]:
    """只读本地 aoqi-owned.json 的 pets[].panel，按当前图鉴匹配刷新实际面板文件；保留未复刷的旧面板。"""
    if not os.path.exists(owned_file):
        raise SystemExit(f"找不到拥有精灵缓存：{owned_file}；先运行一次 python3 scripts/aoqi-scan.py")
    data = load_json_dict(owned_file)
    raw_pets = data.get("pets")
    if raw_pets is not None and not isinstance(raw_pets, list):
        raise SystemExit(f"{owned_file}: pets 必须是列表")
    if raw_pets:
        try:
            WRITE_UTILS.require_object_list(raw_pets, label="拥有精灵 pets", source=owned_file)
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc
    keep = {str(x) for x in (data.get("owned") or [])} or None
    if not keep and raw_pets:
        keep = set(match_pets(raw_pets)[0])
    return write_panels_file(raw_pets or [], panels_file, merge_existing=True, keep_sids=keep)


def apply_scan_result(scan: dict, needs: list[str] | set[str], *, owned_file: str, pool_file: str,
                      panels_file: str, panel_targets: list[str] | None = None,
                      refresh_panels_all: bool = False, ts: str | None = None) -> dict:
    """按需把一次账号扫描结果写入对应缓存，未要求刷新的域保持原样。

    这是「需要什么刷新什么」的核心落点：
    - owned: 重写拥有精灵身份清单并刷新 scannedAt；
    - pool: 由拥有清单与已建模清单重算候选池；
    - panels: 只合并本次实际取到的面板，保留其他仍拥有精灵的旧面板；
    - cards: 重写昵称卡；未要求时保留旧昵称卡缓存。
    """
    needs_set = set(needs)
    ts = ts or now_utc()
    old = load_json_dict(owned_file)
    old_refresh = old.get("refresh") if isinstance(old.get("refresh"), dict) else {}
    refresh = dict(old_refresh)
    scan_pets = scan.get("pets") if isinstance(scan.get("pets"), list) else []
    scan_owned, scan_unmatched = match_pets(scan_pets) if scan_pets else ([], [])
    summary: dict = {"scopes": [s for s in NEED_SCOPES if s in needs_set], "ts": ts}

    if "owned" in needs_set:
        enum_errs = [str(e) for e in (scan.get("errs") or [])
                     if str(e).startswith(("pack:", "vip:", "pet:"))]
        if enum_errs:
            raise SystemExit("扫描精灵枚举存在错误，拒绝覆盖已有拥有精灵缓存：" + "；".join(enum_errs[:5]))
        if not scan_pets:
            raise SystemExit("扫描结果为空：登录可能失败，请重新绑定账号。")
        pets = scan_pets
        prev_names = {p.get("name", "") for p in old.get("pets", []) if isinstance(p, dict)}
        cur_names = {p.get("name", "") for p in pets if isinstance(p, dict)}
        added = sorted(cur_names - prev_names)
        removed = sorted(prev_names - cur_names)
        out = {
            "schema": "aoqi-owned/1", "at": ts, "importedAt": ts, "scannedAt": ts,
            "pets": pets, "owned": scan_owned, "unmatched": scan_unmatched,
            "nicknameCards": old.get("nicknameCards") if isinstance(old.get("nicknameCards"), dict)
            else {"owned": [], "ownedCount": 0, "capacity": 0, "maxCapacity": 0},
            "errors": scan.get("errs", []),
        }
        refresh["ownedAt"] = ts
        refresh["ownedSource"] = "scan"
        summary.update({"added": added, "removed": removed, "petCount": len(pets),
                        "ownedCount": len(scan_owned), "unmatchedCount": len(scan_unmatched)})
    else:
        out = dict(old) if old else {
            "schema": "aoqi-owned/1", "pets": [], "owned": [], "unmatched": [],
            "nicknameCards": {"owned": [], "ownedCount": 0, "capacity": 0, "maxCapacity": 0},
        }
        added, removed = [], []

    out_owned = [str(x) for x in (out.get("owned") or [])]
    if "pool" in needs_set:
        out_pets = out.get("pets") if isinstance(out.get("pets"), list) else []
        pool_source = deployable_owned_sids(out_pets) if out_pets else out_owned
        if not out_owned and not pool_source:
            raise SystemExit(f"{owned_file}: 没有 owned/pets 数据，无法刷新候选池")
        modeled = load_modeled_ids()
        pool = sorted(set(pool_source) & modeled, key=lambda x: int(x))
        warehouse = sorted(set(warehouse_only_sids(out_pets)) & set(pool), key=lambda x: int(x)) if out_pets else []
        atomic_write_text(
            pool_file,
            json.dumps({"schema": "aoqi-own-pool/1", "updatedAt": ts, "own_pool": pool,
                        "warehouse": warehouse, "warehouseNote": "仓库，需取回"},
                       ensure_ascii=False, indent=2),
        )
        refresh["poolAt"] = ts
        summary["poolCount"] = len(pool)
        summary["warehouseCount"] = len(warehouse)

    if "panels" in needs_set:
        keep_sids = set(out_owned) if out_owned else None
        refreshed_panels = panels_from_pets(scan_pets)
        panels = write_panels_file(scan_pets, panels_file, merge_existing=True, keep_sids=keep_sids)
        panel_sid_at = dict(refresh.get("panelSidAt") or {})
        for sid in refreshed_panels:
            panel_sid_at[str(sid)] = ts
        refresh["panelSidAt"] = panel_sid_at
        refresh["panelsAt"] = ts
        if panel_targets:
            refresh["panelsScope"] = "targeted:" + ",".join(panel_targets)
        elif refresh_panels_all:
            refresh["panelsScope"] = "all"
        else:
            refresh["panelsScope"] = "list"
        summary["panelCount"] = len(panels)
        summary["panelsSkipped"] = scan.get("panelsSkipped", 0)
        summary["panelFetched"] = scan.get("panelFetched", 0)

    if "cards" in needs_set:
        cards_info = scan.get("nicknameCards")
        if not isinstance(cards_info, dict):
            cards_info = {"owned": [], "ownedCount": 0, "capacity": 0, "maxCapacity": 0}
        if not isinstance(cards_info.get("owned"), list):
            cards_info["owned"] = []
        cards_info["ownedCount"] = len(cards_info["owned"])
        out["nicknameCards"] = cards_info
        refresh["cardsAt"] = ts
        summary["cardCount"] = cards_info["ownedCount"]

    out["refresh"] = refresh
    if "owned" in needs_set:
        out["refreshSource"] = "scan"
    if needs_set - {"pool"}:
        atomic_write_text(owned_file, json.dumps(out, ensure_ascii=False, indent=2))
    summary["refresh"] = refresh
    summary["nicknameCards"] = out.get("nicknameCards") if isinstance(out.get("nicknameCards"), dict) else {}
    summary["unmatched"] = out.get("unmatched") or []
    return summary


def regen_pool_from_owned(owned_file: str, pool_file: str) -> list[str]:
    """只读本地 aoqi-owned.json + 已建模清单刷新候选池，不重新登录账号。"""
    if not os.path.exists(owned_file):
        raise SystemExit(f"找不到拥有精灵缓存：{owned_file}；先运行一次 python3 scripts/aoqi-scan.py")
    data = load_json_dict(owned_file)
    pets = data.get("pets")
    if pets is not None and not isinstance(pets, list):
        raise SystemExit(f"{owned_file}: pets 必须是列表")
    if pets:
        try:
            WRITE_UTILS.require_object_list(pets, label="拥有精灵 pets", source=owned_file)
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc
        # 以当前图鉴索引重新匹配原始精灵列表，避免旧缓存里的 owned 字段漏掉后来补录的图鉴条目；
        # 候选池必须同时纳入背包（bag=pack）与仓库（bag=vip）的全部拥有精灵，禁止只算背包；
        # 仓库精灵在池中标注“仓库，需取回”；契约兽（summonerId > 0）由配对参数单独处理。
        owned = deployable_owned_sids(pets)
    else:
        owned = data.get("owned")
    if not owned and not pets:
        raise SystemExit(f"{owned_file}: 没有 owned/pets 数据，无法刷新候选池")
    modeled = load_modeled_ids()
    pool = sorted({str(x) for x in (owned or [])} & modeled, key=lambda x: int(x))
    warehouse = sorted(set(warehouse_only_sids(pets)) & set(pool), key=lambda x: int(x)) if pets else []
    atomic_write_text(
        pool_file,
        json.dumps({"schema": "aoqi-own-pool/1", "updatedAt": now_utc(), "own_pool": pool,
                    "warehouse": warehouse, "warehouseNote": "仓库，需取回"},
                   ensure_ascii=False, indent=2),
    )
    return pool


def main() -> None:
    global LOGIN_DIR, ACCOUNT_FILE, LAST_SCAN_FILE, OWNED_FILE, POOL_FILE, PANELS_FILE
    ap = argparse.ArgumentParser(description="奥奇传说账号按需扫描刷新（只刷新需要的缓存域）")
    ap.add_argument("--bind-history", action="store_true", help="从 Chromium 历史提取最新 QQ 登录回调凭据并保存")
    ap.add_argument("--check-credential", action="store_true",
                    help="只读检查保存的账号凭据：校验字段并试换一次登录会话，不启动浏览器、不扫描、不写缓存")
    ap.add_argument("--history", help="指定 History 文件路径（配合 --bind-history）")
    ap.add_argument("--login-dir", default=os.environ.get("AOQI_LOGIN_DIR") or DEFAULT_LOGIN_DIR,
                    help="凭据保存目录（默认仓库上级 .aoqi-login，自动兼容旧仓库内 .aoqi-login）")
    ap.add_argument("--out-dir", default=os.environ.get("AOQI_OUT_DIR") or DEFAULT_OUT_DIR,
                    help="aoqi-owned.json / aoqi-own-pool.json / aoqi-own-panels.json 输出目录（默认仓库上级目录，仓库外）")
    ap.add_argument("--chromium", help="Chromium 可执行文件路径（默认自动查找，也读取 AOQI_CHROMIUM）")
    ap.add_argument("--ready-timeout", type=float, default=90.0,
                    help="无头模式等待 AQLib.ServiceContainer 就绪秒数（默认 90）")
    ap.add_argument("--scan-attempts", type=int, default=20,
                    help="无头模式精灵数据未就绪时的最大重试次数（每次间隔 3 秒，默认 20）")
    ap.add_argument("--cdp", help="已登录浏览器的 CDP 地址（如 http://127.0.0.1:9333），复用现有会话扫描，不重新登录")
    ap.add_argument("--need", default="owned,pool",
                    help="按需刷新范围（逗号分隔）：owned,pool,panels,cards 或 all；默认 owned,pool，其余域保留旧缓存")
    ap.add_argument("--panel-sids", help="只补抓指定图鉴 sid 的仓库精灵详情面板（逗号分隔；自动加入 panels 范围）")
    ap.add_argument("--panel-names", help="只补抓指定名称的仓库精灵详情面板（逗号分隔；自动加入 panels 范围）")
    ap.add_argument("--refresh-panels", action="store_true",
                    help="全量补抓仓库精灵详情面板（耗时可数分钟；自动加入 panels 范围；建议优先用 --panel-sids 定点刷新）")
    ap.add_argument("--regen-pool", action="store_true",
                    help="离线只刷新候选池（不登录账号，也不动面板/昵称卡缓存）")
    ap.add_argument("--regen-panels", action="store_true",
                    help="离线只从 aoqi-owned.json 刷新实际面板文件（不登录账号，也不会清空旧面板）")
    args = ap.parse_args()

    LOGIN_DIR = os.path.abspath(args.login_dir)
    ACCOUNT_FILE = os.path.join(LOGIN_DIR, "account.json")
    LAST_SCAN_FILE = os.path.join(LOGIN_DIR, "last-scan.json")
    try:
        out_dir = WRITE_UTILS.assert_outside_repo(args.out_dir, label="--out-dir", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return
    OWNED_FILE = os.path.join(out_dir, "aoqi-owned.json")
    POOL_FILE = os.path.join(out_dir, "aoqi-own-pool.json")
    PANELS_FILE = os.path.join(out_dir, "aoqi-own-panels.json")

    if args.check_credential:
        if args.bind_history or args.regen_pool or args.regen_panels:
            raise SystemExit("--check-credential 不能和 --bind-history / --regen-pool / --regen-panels 同时使用")
        check_credentials()
        return

    if args.regen_pool or args.regen_panels:
        if args.bind_history:
            raise SystemExit("--regen-pool / --regen-panels 不能和 --bind-history 同时使用")
        if args.regen_pool:
            pool = regen_pool_from_owned(OWNED_FILE, POOL_FILE)
            print(f"候选池已刷新：{len(pool)} 只 → {POOL_FILE}")
        if args.regen_panels:
            panels = regen_panels_from_owned(OWNED_FILE, PANELS_FILE)
            suffix = "" if panels else "（缓存无 panel 字段，请重新扫描）"
            print(f"实际面板已刷新：{len(panels)} 只 → {PANELS_FILE}{suffix}")
        return

    needs = parse_needs(args.need)
    panel_targets = resolve_panel_targets(args.panel_sids, args.panel_names)
    if args.refresh_panels or panel_targets:
        if "panels" not in needs:
            needs.append("panels")
            needs[:] = [x for x in NEED_SCOPES if x in needs]

    if needs == ["pool"]:
        pool = regen_pool_from_owned(OWNED_FILE, POOL_FILE)
        print("按需刷新范围：pool（离线，不登录账号）")
        print(f"候选池已刷新：{len(pool)} 只 → {POOL_FILE}")
        return

    if args.bind_history:
        bind_from_history(args.history)
    skip_panels = not ("panels" in needs and (args.refresh_panels or bool(panel_targets)))
    need_cards = "cards" in needs
    known_panels = load_known_panels(OWNED_FILE, args.refresh_panels)
    if args.refresh_panels:
        print("全量补抓仓库精灵详情面板：逐只 viewSinglePet 可能耗时数分钟，请耐心等待…", flush=True)
    elif panel_targets:
        print(f"定点补抓面板：{len(panel_targets)} 个目标名 → 仅刷新命中的仓库精灵", flush=True)
    if args.cdp:
        try:
            session = _load_session_module()
            session.ensure_session(
                args.cdp, chromium=args.chromium,
                timeout=max(120.0, float(args.ready_timeout)),
            )
        except Exception as exc:
            raise SystemExit(f"自动登录失败：{exc}") from exc
        scan = fetch_scan_cdp(args.cdp, known_panels, skip_panels=skip_panels,
                              need_cards=need_cards, panel_targets=panel_targets or None,
                              max_attempts=args.scan_attempts)
    else:
        acc = load_account()
        scan = fetch_scan(acc, args.chromium, known_panels, skip_panels=skip_panels,
                          need_cards=need_cards, panel_targets=panel_targets or None,
                          ready_timeout=args.ready_timeout, scan_attempts=args.scan_attempts)
    if scan.get("errs"):
        print("扫描告警：", "；".join(scan["errs"]))

    os.makedirs(LOGIN_DIR, exist_ok=True)
    atomic_write_text(LAST_SCAN_FILE, json.dumps(scan, ensure_ascii=False, indent=1), mode=0o600)

    summary = apply_scan_result(
        scan, needs, owned_file=OWNED_FILE, pool_file=POOL_FILE, panels_file=PANELS_FILE,
        panel_targets=panel_targets or None, refresh_panels_all=bool(args.refresh_panels),
    )
    scopes = summary["scopes"]
    print("按需刷新范围：" + ",".join(scopes) + ("" if set(NEED_SCOPES) <= set(scopes) else
          "（未要求刷新的域保留旧缓存：" + ",".join(x for x in NEED_SCOPES if x not in scopes) + "）"))
    if "owned" in scopes:
        pets = scan.get("pets") or []
        bags = collections.Counter(p.get("bag", "") for p in pets)
        era = collections.Counter(p.get("name", "")[:4] if str(p.get("name", "")).startswith("[") else "无时代" for p in pets)
        print(f"拥有精灵刷新：{summary['petCount']} 条（背包 {bags.get('pack', 0)}、仓库 {bags.get('vip', 0)}）")
        print(f"图鉴匹配 {summary['ownedCount']} 只，未匹配 {summary['unmatchedCount']} 条")
        if summary.get("added"):
            print("新增：" + "、".join(summary["added"]))
        if summary.get("removed"):
            print("减少：" + "、".join(summary["removed"]))
        if not summary.get("added") and not summary.get("removed"):
            print("与上次相比精灵清单无变化")
        print("时代分布：" + " ".join(f"{k}{v}" for k, v in era.most_common(8)))
    if "pool" in scopes:
        print(f"已建模候选池：{summary.get('poolCount', 0)} 只 → {POOL_FILE}")
    if "panels" in scopes:
        print(f"实际六维面板：{summary.get('panelCount', 0)} 只 → {PANELS_FILE}")
        if panel_targets:
            print(f"定点刷新命中 {summary.get('panelFetched', 0)} 只（目标：{'、'.join(panel_targets)}）")
        if summary.get("panelsSkipped"):
            print(f"已跳过 {summary['panelsSkipped']} 只仓库精灵的详情面板补抓；需要补抓用 --panel-sids 定点或 --refresh-panels 全量")
    if "cards" in scopes:
        cards_info = summary.get("nicknameCards") or {}
        card_names = [str(c.get("name") or f"#{c.get('id', '?')}") for c in cards_info.get("owned", []) if isinstance(c, dict)]
        card_cap = cards_info.get("capacity") or 0
        print(f"昵称卡：{len(card_names)} 张" + (f"（容量 {card_cap}）" if card_cap else "") +
              "：" + ("、".join(card_names) if card_names else "无"))
    elif summary.get("refresh", {}).get("cardsAt"):
        print("昵称卡：未请求刷新，保留上次缓存")


if __name__ == "__main__":
    main()