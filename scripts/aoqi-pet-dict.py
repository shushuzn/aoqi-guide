#!/usr/bin/env python3
"""精灵图鉴获得方式只读查询：本地图鉴字典 + 进化配置 + 账号拥有缓存 + 入口在线核验。

功能：
- 按 `--race-id` 或 `--name` 定位 H5 图鉴字典条目，输出 `birth / send`、入口动作、
  获取方式分类（复用 `aoqi-challenge-candidates.py` 口径）、进化前置与账号拥有情况；
- 对 `arrow_*` / `btnNewAct_*` 入口，在已登录 H5 页面只读调用
  `PetDictionaryDataService.getDataItemByRaceId` 与 `ActUtil.actIsOnline(entryActivity)`，
  核对线上字典是否漂移，以及图鉴入口指向的活动当前是否在线；
- 明确区分 `entry_offline`（入口活动不在线，点击会走“未开启/活动未开启”提示）、
  `entry_online_unverified`（入口在线，但未核验活动内领取/PetOpen 状态，不能判可领取）、
  `already_owned`、`no_entry`、`unverified_local`；
- 不调用领取、购买、抽字、进化等写接口；`evoType=1/3` 的“直接新获得”仅标注配置允许，
  `PetOpen` 是否开启不在本脚本写请求核验范围内，`directNewGainReady` 始终为 `null`。

说明：
- 默认只读本地缓存，不连接游戏；需要在线核验时显式传 `--cdp`（复用已登录页面）或
  `--headless`（另起登录可能顶号，仅用户允许时使用），也可用 `--raw-probe` 离线回放；
- 结果只写仓库外（默认上级目录 `aoqi-pet-dict.json`）。
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
import sys
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_aoqi_pet_dict", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
REPO = os.path.dirname(HERE)
DEFAULT_DICT = os.path.join(REPO, ".spirits-cache", "pet-dict.json")
DEFAULT_EVO_CONFIG = os.path.join(REPO, "docs", "data", "pet-evo-config.json")
DEFAULT_OWNED = os.path.join(os.path.dirname(REPO), "aoqi-owned.json")
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-pet-dict.json")

ACQUISITION_LABELS = {
    "direct_challenge": "直接挑战",
    "evolution_challenge": "挑战进化",
    "event_evolution": "活动进化",
    "direct_claim": "直接领取/参与领取",
    "other": "其他/未归类",
}

ENTRY_JS_TEMPLATE = r"""
(async () => {
  const raceId = __RACE_ID__;
  const entryActivity = __ENTRY_ACTIVITY__;
  const A = window.AQLib;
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
      A.forSvc(A.ServiceConfig.PetDictionaryDataService, (ds) => {
        try {
          const d = ds.getDataItemByRaceId(raceId);
          if (!d) {
            finish({ ok: false, error: '图鉴字典无此精灵', raceId });
            return;
          }
          const pick = (...vals) => {
            for (const v of vals) {
              if (v !== undefined && v !== null && v !== '') return v;
            }
            return '';
          };
          const out = {
            ok: true,
            raceId,
            dict: {
              raceId: pick(d.raceId, raceId),
              name: pick(d.orgName, d._orgName, d.name),
              birth: pick(d.birthPlace, d._birthPlace),
              send: pick(d.sendPlace, d._sendPlace),
            },
            entryActivity: entryActivity || null,
            activityOnline: null,
          };
          if (entryActivity) {
            try {
              out.activityOnline = !!A.ActUtil.actIsOnline(entryActivity);
            } catch (e) {
              out.activityError = (e && e.message) || String(e);
            }
          }
          finish(out);
        } catch (e) {
          finish({ ok: false, error: (e && e.message) || String(e), raceId });
        }
      });
    } catch (e) {
      finish({ ok: false, error: (e && e.message) || String(e), raceId });
    }
  });
})()
"""


def read_json(path: str, label: str = "JSON 文件") -> Any:
    try:
        return WRITE_UTILS.load_json_file(path, label=label)
    except ValueError as exc:
        raise ValueError(str(exc)) from exc


def assert_outside_repo(path: str) -> str:
    try:
        return WRITE_UTILS.assert_outside_repo(path, label="输出文件", repo_root=REPO)
    except ValueError as exc:
        raise ValueError(f"输出文件必须写到仓库外：{path}") from exc


def load_module(name: str, filename: str) -> Any:
    path = os.path.join(HERE, filename)
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ValueError(f"无法加载模块：{path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_dictionary(path: str) -> list[dict[str, Any]]:
    data = read_json(path)
    if isinstance(data, dict):
        for key in ("items", "data", "pets"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
    if not isinstance(data, list):
        raise ValueError(f"图鉴字典应为数组或含 items 的 JSON：{path}")
    out: list[dict[str, Any]] = []
    for index, row in enumerate(data):
        if not isinstance(row, dict):
            raise ValueError(f"图鉴字典第 {index} 项必须是对象：{path}")
        out.append(row)
    return out


def lookup_dictionary(rows: list[dict[str, Any]], race_id: int | None, name: str | None) -> dict[str, Any]:
    if race_id is not None:
        matches = [r for r in rows if str(r.get("raceId")) == str(race_id)]
        if not matches:
            raise ValueError(f"图鉴字典中找不到 raceId={race_id}")
        return matches[0]
    needle = str(name or "").strip()
    if not needle:
        raise ValueError("必须提供 --race-id 或 --name")
    exact: list[dict[str, Any]] = []
    seen_race: set[str] = set()
    for r in rows:
        if str(r.get("name") or "").strip() == needle:
            key = str(r.get("raceId"))
            if key not in seen_race:
                seen_race.add(key)
                exact.append(r)
    if len(exact) == 1:
        return exact[0]
    if len(exact) > 1:
        ids = ", ".join(str(r.get("raceId")) for r in exact)
        raise ValueError(f"名称 {needle!r} 命中多个 raceId：{ids}；请改用 --race-id")
    fuzzy: list[dict[str, Any]] = []
    seen_race = set()
    for r in rows:
        if needle in str(r.get("name") or ""):
            key = str(r.get("raceId"))
            if key not in seen_race:
                seen_race.add(key)
                fuzzy.append(r)
    if len(fuzzy) == 1:
        return fuzzy[0]
    if len(fuzzy) > 1:
        items = "、".join(f"{r.get('name')}({r.get('raceId')})" for r in fuzzy[:8])
        raise ValueError(f"名称 {needle!r} 命中多个精灵：{items}；请改用 --race-id")
    raise ValueError(f"图鉴字典中找不到名称={needle!r}")


def build_entry_js(race_id: int, entry_activity: str | None) -> str:
    return (ENTRY_JS_TEMPLATE
            .replace("__RACE_ID__", str(int(race_id)))
            .replace("__ENTRY_ACTIVITY__", json.dumps(entry_activity or "", ensure_ascii=False)))


def load_api_module() -> Any:
    return load_module("aoqi_api_for_pet_dict", "aoqi-api.py")


def run_live_probe(race_id: int, entry_activity: str | None, cdp: str | None = None,
                   headless: bool = False, chromium: str | None = None) -> dict[str, Any]:
    api = load_api_module()
    client = api.AQLibClient(
        cdp=cdp, headless=bool(headless),
        chromium=chromium or os.environ.get("AOQI_CHROMIUM"),
        startup_timeout=60,
    )
    with client:
        result = client.eval(build_entry_js(race_id, entry_activity))
    if not isinstance(result, dict):
        return {"ok": False, "error": "在线探针返回格式异常"}
    return result


def build_entry_info(row: dict[str, Any], candidates_mod: Any) -> dict[str, Any]:
    send = str(row.get("send") or "").strip()
    entry = candidates_mod.parse_entry(send)
    entry = dict(entry)
    entry["send"] = send
    if entry.get("entryType") == "arrow" and entry.get("entryActivity"):
        entry["entryAction"] = "showEvolvePanel"
        entry["clientRoute"] = (
            "PetEvoPanelManager.tryEvoByPetDictionaryData -> "
            f"toShowNewAct({entry['entryActivity']!r}, 'showEvolvePanel')"
        )
    return entry


def build_evolution_info(race_id: int, claim_mod: Any, evo_config: dict[str, dict[str, Any]],
                          owned_races: set[int] | None) -> dict[str, Any] | None:
    evo = claim_mod.build_evolution_info({"dictRaceId": race_id}, evo_config, owned_races)
    if not evo:
        return None
    evo = dict(evo)
    evo_type = int(evo.get("evoType") or 0)
    requires_pet_open = evo_type in (1, 3)
    evo["petOpenRequiredForDirectNewGain"] = requires_pet_open
    evo["petOpenVerified"] = False
    evo["directNewGainReady"] = None
    if requires_pet_open:
        evo["directNewGainNote"] = (
            "配置允许直接新获得，但须游戏内该精灵 PetOpen 已开启；本脚本只读，不发送 1022_1，"
            "PetOpen 状态未核验"
        )
        base_path = str(evo.get("recommendedPath") or "")
        evo["configRecommendedPath"] = base_path
        if "直接领取1只1级" in base_path:
            evo["recommendedPath"] = base_path.replace(
                "直接领取1只1级", "配置允许直接新获得1只1级（需 PetOpen 已开启）"
            )
        for opt in evo.get("options") or []:
            if isinstance(opt, dict) and opt.get("key") == "direct_one_level":
                opt["requiresPetOpen"] = True
                opt["ready"] = None
    return evo


def normalize_probe(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict) and isinstance(raw.get("probe"), dict):
        raw = raw["probe"]
    if not isinstance(raw, dict):
        return {"ok": False, "error": "探针回放不是对象"}
    return raw


def evaluate_pet(row: dict[str, Any], entry: dict[str, Any], acquisition_type: str,
                 evolution: dict[str, Any] | None, owned_races: set[int] | None,
                 probe: dict[str, Any] | None, mode: str) -> dict[str, Any]:
    race_id = int(row.get("raceId"))
    send = str(row.get("send") or "").strip()
    name = str(row.get("name") or "")
    birth = str(row.get("birth") or "")
    owned = None if owned_races is None else (race_id in owned_races)

    probe_info: dict[str, Any] = {}
    drift: dict[str, dict[str, Any]] = {}
    if probe is not None:
        if not probe.get("ok"):
            return {
                "raceId": race_id, "name": name, "birth": birth, "send": send,
                "entry": entry, "acquisitionType": acquisition_type,
                "acquisitionLabel": ACQUISITION_LABELS.get(acquisition_type, acquisition_type),
                "owned": owned, "evolution": evolution,
                "probe": probe, "dictDrift": drift,
                "status": "probe_error", "claimable": None,
                "reason": f"图鉴在线探针失败：{probe.get('error') or '未知错误'}",
            }
        live_dict = probe.get("dict") if isinstance(probe.get("dict"), dict) else {}
        for field, local_value in (("send", send), ("birth", birth), ("name", name)):
            live_value = str(live_dict.get(field) or "").strip()
            if live_value and live_value != local_value:
                drift[field] = {"local": local_value, "live": live_value}
        probe_info = {
            "raceId": probe.get("raceId"),
            "entryActivity": probe.get("entryActivity"),
            "activityOnline": probe.get("activityOnline"),
            "activityError": probe.get("activityError"),
            "dict": live_dict,
        }
    elif probe is None:
        probe_info = {}

    def result(status: str, claimable: bool | None, reason: str) -> dict[str, Any]:
        return {
            "raceId": race_id, "name": name, "birth": birth, "send": send,
            "entry": entry, "acquisitionType": acquisition_type,
            "acquisitionLabel": ACQUISITION_LABELS.get(acquisition_type, acquisition_type),
            "owned": owned, "evolution": evolution,
            "probe": probe_info, "dictDrift": drift,
            "status": status, "claimable": claimable, "reason": reason,
        }

    if owned is True:
        return result("already_owned", False, "账号拥有缓存已包含该精灵")
    if not send:
        return result("no_entry", False, "图鉴字典没有 send 获得入口")
    if probe is not None and probe_info.get("activityError"):
        return result("probe_error", None, f"图鉴入口在线检查异常：{probe_info['activityError']}")
    if mode == "local" or probe is None:
        return result("unverified_local", None,
                      f"仅本地核对：获取方式={ACQUISITION_LABELS.get(acquisition_type, acquisition_type)}，"
                      f"入口={send}，未连接游戏核验入口是否在线")
    if entry.get("entryType") == "arrow":
        activity = str(entry.get("entryActivity") or "")
        online = probe_info.get("activityOnline")
        if online is False:
            return result("entry_offline", False,
                          f"图鉴入口活动 {activity} 当前不在线（actIsOnline=false）；点击获得方式只会进入"
                          "未开启/活动未开启提示，不能经该入口领取")
        if online is True:
            return result("entry_online_unverified", None,
                          f"图鉴入口活动 {activity} 在线（actIsOnline=true），但入口在线只表示活动配置存在；"
                          "活动内领取条件及 PetOpen 状态未核验，不能仅凭图鉴入口判定可领取")
        return result("probe_error", None, f"图鉴入口活动 {activity} 在线状态缺失")
    if entry.get("entryType") == "activity":
        activity = str(entry.get("entryActivity") or "")
        online = probe_info.get("activityOnline")
        if online is False:
            return result("entry_offline", False,
                          f"图鉴入口活动 {activity} 当前不在线（actIsOnline=false），不能经该入口领取")
        if online is True:
            return result("entry_online_unverified", None,
                          f"图鉴入口活动 {activity} 在线（actIsOnline=true），但未核验活动内领取状态，"
                          "不能仅凭入口判定可领取")
        return result("probe_error", None, f"图鉴入口活动 {activity} 在线状态缺失")
    return result("entry_unwrapped", None,
                  f"图鉴入口类型 {entry.get('entryType')} 未包装只读状态核验，不凭离线图鉴猜测可领取")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="精灵图鉴获得方式只读查询与入口在线核验（不领取、不写账号）")
    ap.add_argument("--race-id", type=int, help="目标精灵 raceId（如 3924）")
    ap.add_argument("--name", help="目标精灵名称（精确或唯一子串，如 启元黄金·龙尊）")
    ap.add_argument("--dict", default=DEFAULT_DICT, help=f"图鉴字典缓存（默认 {DEFAULT_DICT}）")
    ap.add_argument("--pet-evo-config", default=DEFAULT_EVO_CONFIG,
                    help=f"官方精灵进化配置快照（默认 {DEFAULT_EVO_CONFIG}）")
    ap.add_argument("--owned", default=DEFAULT_OWNED,
                    help=f"账号拥有精灵缓存（只读，默认 {DEFAULT_OWNED}）")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--cdp", help="已登录 H5 浏览器的 CDP 地址（复用会话，不重新登录）")
    group.add_argument("--headless", action="store_true",
                       help="另起无头浏览器；会换会话并可能顶号，仅用户允许时使用")
    ap.add_argument("--chromium", help="配合 --headless 指定 Chromium 可执行文件")
    ap.add_argument("--raw-probe", help="离线回放已保存的图鉴入口探针 JSON（不连接游戏）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON（仓库外，默认 {DEFAULT_OUT}）")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.race_id is None and not args.name:
        print("错误：必须提供 --race-id 或 --name", file=sys.stderr)
        return 2
    try:
        out_path = assert_outside_repo(args.out)
        candidates_mod = load_module("aoqi_candidates_for_pet_dict", "aoqi-challenge-candidates.py")
        claim_mod = load_module("aoqi_claim_check_for_pet_dict", "aoqi-claim-check.py")
        rows = load_dictionary(args.dict)
        row = lookup_dictionary(rows, args.race_id, args.name)
        race_id = int(row.get("raceId"))
        entry = build_entry_info(row, candidates_mod)
        acquisition_type = candidates_mod.classify_acquisition(str(row.get("birth") or ""))
        evo_config = claim_mod.load_evo_config(args.pet_evo_config)
        owned_races = claim_mod.load_owned_races(args.owned)
        evolution = build_evolution_info(race_id, claim_mod, evo_config, owned_races)
        if args.raw_probe:
            probe = normalize_probe(read_json(args.raw_probe, label="探针结果"))
            mode = "replay"
        elif args.cdp or args.headless:
            probe = run_live_probe(
                race_id, entry.get("entryActivity"), cdp=args.cdp,
                headless=bool(args.headless), chromium=args.chromium,
            )
            mode = "live"
        else:
            probe = None
            mode = "local"
    except (OSError, ValueError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1

    pet = evaluate_pet(row, entry, acquisition_type, evolution, owned_races, probe, mode)
    result = {
        "schema": "aoqi-pet-dict/1",
        "generatedAt": dt.datetime.now(dt.timezone.utc).isoformat(),
        "mode": mode,
        "readOnly": True,
        "inputs": {
            "dict": os.path.abspath(args.dict),
            "petEvoConfig": os.path.abspath(args.pet_evo_config) if args.pet_evo_config else None,
            "owned": os.path.abspath(args.owned) if owned_races is not None and args.owned else None,
            "rawProbe": os.path.abspath(args.raw_probe) if args.raw_probe else None,
        },
        "pet": pet,
    }
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    WRITE_UTILS.atomic_write_json(out_path, result, indent=2)

    print(f"图鉴只读查询：{pet['name']}（{pet['raceId']}）| 状态={pet['status']} | "
          f"claimable={pet['claimable']} | 入口={pet['send'] or '无'} | 模式={mode}")
    print(f"原因：{pet['reason']}")
    if pet.get("dictDrift"):
        print(f"警告：线上图鉴字典与本地缓存不一致：{pet['dictDrift']}")
    print(f"结果：{out_path}")
    return 0 if pet["status"] != "probe_error" else 2


if __name__ == "__main__":
    sys.exit(main())
