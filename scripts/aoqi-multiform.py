#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""精灵多形态切换接口包装（PetSkinExtension `1020_1_0`）。

协议来源（H5 客户端 `MultipleFormPetService` / `MultipleFormPetController` / `MultipleFormPetClient`）：
- `MultipleFormPetService.getSwitchPetRaceIds(raceId)` 返回该精灵所在多形态组的全部
  `raceId`（`MultipleFormPetConfig.FORM_CONF`，例如 `[3095,3096]`、`[7611,7612,7613,7614]`）。
- `MultipleFormPetClient.switchForm(petId, targetRaceId, callback)` 发送 XT
  `PetSkinExtension` `1020_1_0 {pi:<精灵实例id>, ti:<目标形态 raceId>}`。
- 背包精灵通过 `PetDataService.getMyPets(0,false)` 读取（`id/raceId/name/nameAuto/customName/level/isRentPet`）。
- 写后通过 `PJXExtension` `2_1_R {pi:<id>}` 回读单只精灵 `p.r`（raceId）确认形态已切换。

行为：
- `--op info` 只读列出背包精灵及其多形态组（当前 `raceId` 与可选目标形态 `raceId/名称`）；
- `--op switch --pet-id N --target-race-id R` 默认只读预览；写操作必须显式
  `--apply --user-said <用户原话>`，写前重读状态并重新生成计划，校验精灵存在、非租借、
  目标形态属于同一多形态组且不是当前形态后只发送一次 `1020_1_0`；写后回读 `2_1_R`
  与背包状态，回读不一致或失败立即停止不重试；
- 结果只写仓库外 JSON。
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
import sys
import time
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_aoqi_multiform", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
REPO = os.path.realpath(os.path.join(HERE, ".."))
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-multiform.json")

PET_EXT = "PJXExtension"
FORM_EXT = "PetSkinExtension"
CMD_SWITCH_FORM = "1020_1_0"
CMD_VIEW_SINGLE = "2_1_R"


def load_api_module() -> Any:
    path = os.path.join(HERE, "aoqi-api.py")
    spec = importlib.util.spec_from_file_location("aoqi_api_for_multiform", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def build_read_js() -> str:
    return """(() => new Promise((resolve) => {
  const A = window.AQLib;
  const SC = A && A.ServiceContainer;
  if (!A || !SC) { resolve({ __error: 'AQLib ServiceContainer 未就绪' }); return; }
  try {
    const pd = SC.getService('PetDataService');
    if (!pd || typeof pd.getMyPets !== 'function') {
      resolve({ __error: 'PetDataService 未就绪' }); return;
    }
    const ms = SC.getService('MultipleFormPetService');
    if (!ms || typeof ms.getSwitchPetRaceIds !== 'function') {
      resolve({ __error: 'MultipleFormPetService 未就绪' }); return;
    }
    let dict = null;
    try { dict = SC.getService('PetDictionaryDataService'); } catch (e) {}
    const nameOf = (raceId) => {
      if (!dict || typeof dict.getDataItemByRaceId !== 'function') return '';
      try {
        const d = dict.getDataItemByRaceId(Number(raceId));
        if (!d) return '';
        return String(d.orgName || d._orgName || d.name || '');
      } catch (e) { return ''; }
    };
    const list = pd.getMyPets(0, false) || [];
    const pets = [];
    for (const p of list) {
      const id = Number(p.id) || 0;
      const raceId = Number(p.raceId) || 0;
      let forms = [];
      try {
        forms = (ms.getSwitchPetRaceIds(raceId) || [])
          .map((x) => Number(x))
          .filter((x) => Number.isFinite(x) && x > 0);
      } catch (e) {
        resolve({ __error: '读取多形态配置失败：' + String((e && e.message) || e) });
        return;
      }
      const seen = new Set();
      forms = forms.filter((x) => (seen.has(x) ? false : (seen.add(x), true)));
      const formNames = {};
      for (const rid of forms) formNames[String(rid)] = nameOf(rid);
      const level = Number(p.level);
      pets.push({
        id: id,
        raceId: raceId,
        name: String(p.nameAuto || p.name || ''),
        baseName: String(p.name || ''),
        customName: String(p.customName || ''),
        level: Number.isFinite(level) ? level : null,
        isRentPet: !!p.isRentPet,
        forms: forms,
        formNames: formNames,
      });
    }
    resolve({ ok: true, pets: pets });
  } catch (err) {
    resolve({ __error: String((err && err.message) || err) });
  }
}))()"""


def build_xt_js(ext: str, cmd: str, payload: dict[str, Any] | None, wait_ms: int = 8000) -> str:
    cfg = {"ext": ext, "cmd": cmd, "payload": payload, "waitMs": max(1000, int(wait_ms))}
    return r"""(() => new Promise((resolve) => {
  const A = window.AQLib;
  const sock = A && A.SocketClient && A.SocketClient.instance;
  if (!A || !sock) { resolve({ __error: 'SocketClient 未就绪' }); return; }
  const cfg = __CONFIG__;
  const payload = cfg.payload === null ? null : Object.assign({}, cfg.payload || {});
  let done = false;
  const finish = (v) => {
    if (done) return;
    done = true;
    try { sock.removeEventListener(cfg.cmd, on); } catch (e) {}
    clearTimeout(timer);
    resolve(v);
  };
  const on = (e) => finish((e && e.params) ? e.params : (e || {}));
  const timer = setTimeout(() => finish({ __timeout: true }), cfg.waitMs);
  try {
    sock.addEventListener(cfg.cmd, on);
    sock.sendXtMessage(cfg.ext, cfg.cmd, payload);
  } catch (err) {
    finish({ __error: String((err && err.message) || err) });
  }
}))()""".replace("__CONFIG__", json.dumps(cfg, ensure_ascii=False))


def build_view_js(pet_id: int, wait_ms: int = 8000) -> str:
    return build_xt_js(PET_EXT, CMD_VIEW_SINGLE, {"pi": int(pet_id)}, wait_ms)


def _as_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except Exception:
        return None


def _normalize_form_names(raw: Any) -> dict[str, str]:
    if not isinstance(raw, dict):
        return {}
    out: dict[str, str] = {}
    for key, value in raw.items():
        rid = _as_int(key)
        if rid is not None and rid > 0:
            out[str(rid)] = str(value or "")
    return out


def normalize_pet(item: Any) -> dict[str, Any]:
    if not isinstance(item, dict):
        raise RuntimeError(f"精灵条目不是对象：{item!r}")
    pet_id = _as_int(item.get("id"))
    if not pet_id or pet_id <= 0:
        raise RuntimeError(f"精灵缺少 id：{item!r}")
    race_id = _as_int(item.get("raceId"))
    if race_id is None or race_id <= 0:
        raise RuntimeError(f"精灵 id={pet_id} 缺少 raceId：{item!r}")
    raw_forms = item.get("forms")
    if raw_forms is None:
        raw_forms = []
    if not isinstance(raw_forms, list):
        raise RuntimeError(f"精灵 id={pet_id} 的 forms 不是数组：{item!r}")
    forms: list[int] = []
    seen: set[int] = set()
    for raw_rid in raw_forms:
        rid = _as_int(raw_rid)
        if rid is None or rid <= 0:
            raise RuntimeError(f"精灵 id={pet_id} 的多形态 raceId 无效：{raw_rid!r}")
        if rid not in seen:
            seen.add(rid)
            forms.append(rid)
    form_names = _normalize_form_names(item.get("formNames"))
    names = {str(rid): form_names.get(str(rid), "") for rid in forms}
    level = _as_int(item.get("level"))
    return {
        "id": pet_id,
        "raceId": race_id,
        "name": str(item.get("name") or item.get("baseName") or ""),
        "baseName": str(item.get("baseName") or item.get("name") or ""),
        "customName": str(item.get("customName") or ""),
        "level": level,
        "isRentPet": bool(item.get("isRentPet")),
        "forms": forms,
        "formNames": names,
        "multiForm": len(forms) > 1,
    }


def normalize_state(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict) or not raw.get("ok"):
        error = raw.get("error") if isinstance(raw, dict) else None
        raise RuntimeError(f"读取多形态状态失败：{error or raw!r}")
    pets_raw = raw.get("pets")
    if not isinstance(pets_raw, list):
        raise RuntimeError("精灵列表不是数组")
    pets = [normalize_pet(x) for x in pets_raw]
    multi = [p for p in pets if p["multiForm"]]
    return {
        "pets": pets,
        "count": len(pets),
        "multiFormCount": len(multi),
        "multiFormPets": multi,
    }


def summarize_state(state: dict[str, Any]) -> dict[str, Any]:
    return {
        "count": state["count"],
        "multiFormCount": state["multiFormCount"],
        "multiFormPets": state["multiFormPets"],
        "pets": state["pets"],
    }


def _pet_by_id(state: dict[str, Any], pet_id: int) -> dict[str, Any] | None:
    for pet in state.get("pets") or []:
        if int(pet["id"]) == int(pet_id):
            return pet
    return None


def make_switch_plan(state: dict[str, Any], pet_id: int | None,
                     target_race_id: int | None) -> dict[str, Any]:
    blocked: list[str] = []
    target_pet = None
    if pet_id is None:
        blocked.append("缺少 --pet-id")
    elif pet_id <= 0:
        blocked.append("--pet-id 必须为正整数")
    if target_race_id is None:
        blocked.append("缺少 --target-race-id")
    elif target_race_id <= 0:
        blocked.append("--target-race-id 必须为正整数")
    if pet_id is not None and pet_id > 0:
        target_pet = _pet_by_id(state, pet_id)
        if target_pet is None:
            blocked.append(f"背包中找不到精灵 id={pet_id}")
        elif target_pet["isRentPet"]:
            blocked.append(f"精灵 id={pet_id} 为租借精灵，不能切换形态")
        elif not target_pet["forms"]:
            blocked.append(f"精灵 id={pet_id}（raceId={target_pet['raceId']}）不在多形态配置组")
        elif len(target_pet["forms"]) <= 1:
            blocked.append(f"精灵 id={pet_id}（raceId={target_pet['raceId']}）没有可切换形态")
    if target_pet is not None and target_pet["forms"] and target_race_id is not None and target_race_id > 0:
        if target_race_id not in target_pet["forms"]:
            blocked.append(
                f"目标形态 raceId={target_race_id} 不属于精灵 id={pet_id} 的多形态组 "
                + ",".join(str(x) for x in target_pet["forms"])
            )
        elif target_race_id == target_pet["raceId"]:
            blocked.append(f"精灵 id={pet_id} 已是目标形态 raceId={target_race_id}")

    if blocked:
        return {
            "op": "switch",
            "allowed": False,
            "blockedReasons": blocked,
            "needsWrite": False,
            "petId": pet_id,
            "raceIdBefore": target_pet["raceId"] if target_pet else None,
            "targetRaceId": target_race_id,
            "targetName": (
                target_pet["formNames"].get(str(target_race_id), "")
                if target_pet and target_race_id is not None else ""
            ),
            "request": None,
        }
    assert pet_id is not None and target_race_id is not None and target_pet is not None
    return {
        "op": "switch",
        "allowed": True,
        "blockedReasons": [],
        "needsWrite": True,
        "petId": int(pet_id),
        "petName": target_pet["name"],
        "raceIdBefore": target_pet["raceId"],
        "targetRaceId": int(target_race_id),
        "targetName": target_pet["formNames"].get(str(target_race_id), ""),
        "group": list(target_pet["forms"]),
        "request": {
            "type": "xt", "ext": FORM_EXT, "cmd": CMD_SWITCH_FORM,
            "payload": {"pi": int(pet_id), "ti": int(target_race_id)},
        },
    }


def make_plan(op: str, state: dict[str, Any], pet_id: int | None = None,
              target_race_id: int | None = None) -> dict[str, Any]:
    if op == "info":
        return {"op": "info", "allowed": True, "blockedReasons": [], "needsWrite": False}
    if op == "switch":
        return make_switch_plan(state, pet_id, target_race_id)
    raise ValueError(f"未知 op：{op}")


def _classify_response(resp: Any, mode: str = "switch") -> dict[str, Any]:
    # 形态切换历史接受缺失 r/空串/0/1。
    return WRITE_UTILS.classify_write_resp(resp, require_r=False, allow_r_zero=True)


def _response_error(resp: Any, mode: str = "switch") -> str | None:
    status = _classify_response(resp, mode)
    if status["ok"]:
        return None
    return WRITE_UTILS.write_resp_error_text(
        resp, status, empty_text="回包不是对象", timeout_text="等待服务器回包超时",
        dollar_prefix="服务端异常", missing_r_text="回包缺少 r",
        r_formatter=lambda r: f"形态切换失败：r={r!r}",
    )


def parse_view_pet(resp: Any) -> dict[str, Any]:
    if not isinstance(resp, dict):
        raise RuntimeError(f"单只精灵回包不是对象：{resp!r}")
    if resp.get("__timeout"):
        raise RuntimeError("读取单只精灵详情超时")
    if resp.get("__error"):
        raise RuntimeError(f"读取单只精灵详情失败：{resp['__error']}")
    if (resp.get("$") is not None and str(resp.get("$")) != ""
            and not WRITE_UTILS.is_nonfatal_dollar(resp.get("$"))):
        raise RuntimeError(f"读取单只精灵详情服务端异常：$={resp['$']}")
    p = resp.get("p")
    if not isinstance(p, dict):
        raise RuntimeError(f"单只精灵回包缺少 p：{resp!r}")
    return p


def pet_view_race_id(raw: dict[str, Any]) -> int | None:
    if "r" in raw:
        return _as_int(raw.get("r"))
    return _as_int(raw.get("raceId"))


def pet_view_name(raw: dict[str, Any]) -> str:
    custom = str(raw.get("customName") or "").strip()
    if custom:
        return custom
    return str(raw.get("n") or raw.get("name") or "")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="精灵多形态切换接口包装（1020_1_0；默认只读预览，写操作须 --apply --user-said）"
    )
    ap.add_argument("--op", choices=["info", "switch"], default="info", help="info / switch")
    ap.add_argument("--pet-id", type=int, help="目标精灵实例 id")
    ap.add_argument("--target-race-id", type=int, help="目标形态 raceId（须在同组配置中）")
    ap.add_argument("--apply", action="store_true", help="发送写命令（必须同时提供 --user-said）")
    ap.add_argument("--user-said", help="用户明确要求执行该写操作的原话")
    ap.add_argument("--cdp", help="已打开游戏的 Chrome CDP 地址，例如 http://127.0.0.1:9333")
    ap.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
    ap.add_argument("--chromium", help="Chromium 可执行文件路径")
    ap.add_argument("--wait-ms", type=int, default=8000, help="等待接口回包毫秒数（默认 8000）")
    ap.add_argument("--throttle-ms", type=int, default=1000, help="写请求后等待回读毫秒数（默认 1000）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}，必须放仓库外）")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.apply and args.op == "info":
        print("提示：--op info 是只读查询，不需要 --apply。", file=sys.stderr)
        args.apply = False
    if args.apply and not str(args.user_said or "").strip():
        print("错误：--apply 必须提供用户明确指令原话 --user-said", file=sys.stderr)
        return 2

    try:
        out_path = WRITE_UTILS.assert_outside_repo(args.out, label="结果 JSON", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    started = dt.datetime.now(dt.timezone.utc)
    timings: dict[str, float] = {}
    result: dict[str, Any] = {
        "schema": "aoqi-multiform/1",
        "generatedAt": started.isoformat(),
        "op": args.op,
        "readOnly": not args.apply,
        "applied": False,
        "plan": None,
        "stateBefore": None,
        "writes": [],
        "verification": {},
        "stateAfter": None,
        "verified": None,
        "writeAttempted": 0,
        "writeOk": 0,
        "ambiguousWrite": 0,
        "ambiguousConfirmedWrite": 0,
        "verifiedByReadback": False,
        "errors": [],
    }

    client = None
    try:
        api = load_api_module()
        client = api.AQLibClient(
            cdp=args.cdp, headless=bool(args.headless),
            chromium=args.chromium or os.environ.get("AOQI_CHROMIUM"),
            startup_timeout=60, settle_sec=0,
        )
        t0 = time.time()
        client.connect()
        timings["connectSec"] = round(time.time() - t0, 2)
        client.__enter__()

        def read_state() -> dict[str, Any]:
            t1 = time.time()
            raw = client.eval(build_read_js())
            timings["readSec"] = round(timings.get("readSec", 0.0) + time.time() - t1, 2)
            return normalize_state(raw)

        def send_xt(req: dict[str, Any]) -> Any:
            t1 = time.time()
            resp = client.eval(build_xt_js(req["ext"], req["cmd"], req.get("payload"), args.wait_ms))
            timings["writeSec"] = round(timings.get("writeSec", 0.0) + time.time() - t1, 2)
            return resp

        def view_pet(pet_id: int) -> dict[str, Any]:
            t1 = time.time()
            raw = client.eval(build_view_js(pet_id, args.wait_ms))
            timings["viewSec"] = round(timings.get("viewSec", 0.0) + time.time() - t1, 2)
            return parse_view_pet(raw)

        state = read_state()
        result["stateBefore"] = summarize_state(state)
        plan = make_plan(args.op, state, args.pet_id, args.target_race_id)
        result["plan"] = plan

        if args.op == "info":
            result["ok"] = True
            result["summary"] = result["stateBefore"]
        elif not args.apply:
            result["ok"] = True
            if plan.get("blockedReasons"):
                result["blocked"] = True
            result["summary"] = {
                "wouldWrite": bool(plan.get("needsWrite")),
                "blockedReasons": plan.get("blockedReasons") or [],
                "petId": plan.get("petId"),
                "raceIdBefore": plan.get("raceIdBefore"),
                "targetRaceId": plan.get("targetRaceId"),
                "targetName": plan.get("targetName"),
            }
        elif not plan.get("allowed"):
            result["ok"] = True
            result["blocked"] = True
            result["summary"] = {"blockedReasons": plan.get("blockedReasons") or []}
        else:
            current = read_state()
            replan = make_switch_plan(current, args.pet_id, args.target_race_id)
            if not replan.get("allowed"):
                result["errors"].append(
                    "写前重读阻断：" + "；".join(replan.get("blockedReasons") or ["无法切换形态"])
                )
                result["ok"] = False
            else:
                req = replan["request"]
                resp = send_xt(req)
                write_entry = {"request": req, "response": resp}
                result["writes"].append(write_entry)
                result["writeAttempted"] += 1
                status = _classify_response(resp, "switch")
                if status["ok"]:
                    result["writeOk"] += 1
                elif status["ambiguous"]:
                    result["ambiguousWrite"] += 1
                    write_entry["ambiguous"] = True
                err = _response_error(resp, "switch")
                if err and not status["ambiguous"]:
                    result["errors"].append(f"精灵形态切换失败：{err}")
                    result["ok"] = False
                else:
                    time.sleep(max(0, args.throttle_ms) / 1000.0)
                    raw_pet = view_pet(int(args.pet_id or 0))
                    race_after = pet_view_race_id(raw_pet)
                    pet_name_after = pet_view_name(raw_pet)
                    checks = []
                    if race_after is None:
                        checks.append("2_1_R 回读缺少 r")
                    elif race_after != int(args.target_race_id or 0):
                        checks.append(
                            f"2_1_R 回读 raceId={race_after} 与目标 {args.target_race_id} 不一致"
                        )
                    state_after = read_state()
                    state_pet = _pet_by_id(state_after, int(args.pet_id or 0))
                    state_race = state_pet["raceId"] if state_pet else None
                    if state_pet is None:
                        checks.append(f"状态回读找不到精灵 id={args.pet_id}")
                    elif state_race != int(args.target_race_id or 0):
                        checks.append(
                            f"背包状态 raceId={state_race} 与目标 {args.target_race_id} 不一致"
                        )
                    result["verification"] = {
                        "petId": int(args.pet_id or 0),
                        "petNameAfter": pet_name_after,
                        "raceIdBefore": replan.get("raceIdBefore"),
                        "raceIdAfter": race_after,
                        "stateRaceIdAfter": state_race,
                        "targetRaceId": int(args.target_race_id or 0),
                        "targetName": replan.get("targetName"),
                        "group": replan.get("group"),
                    }
                    result["stateAfter"] = summarize_state(state_after)
                    if checks:
                        prefix = "写响应不确定且" if status["ambiguous"] else ""
                        result["errors"].append(f"{prefix}精灵形态切换回读校验失败：" + "；".join(checks))
                        result["verified"] = False
                        result["ok"] = False
                    else:
                        result["verified"] = True
                        result["applied"] = True
                        result["summary"] = {
                            "petId": int(args.pet_id or 0),
                            "petName": pet_name_after,
                            "raceIdBefore": replan.get("raceIdBefore"),
                            "raceIdAfter": race_after,
                            "targetName": replan.get("targetName"),
                        }
                        result["ok"] = True
                        if status["ambiguous"]:
                            result["verifiedByReadback"] = True
                            result["ambiguousConfirmedWrite"] += 1
                            write_entry["verifiedByReadback"] = True

    except Exception as exc:
        result["ok"] = False
        result["errors"].append(str(exc))
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass

    result["timings"] = timings
    result["finishedAt"] = dt.datetime.now(dt.timezone.utc).isoformat()
    result.setdefault("ok", False)
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    WRITE_UTILS.finalize_write_result(result, action="请先只读复核单写结果")
    WRITE_UTILS.atomic_write_json(out_path, result, indent=2)
    status = "OK" if result.get("ok") else "FAILED"
    print(f"{status} op={args.op} out={out_path}")
    if result.get("summary") and isinstance(result["summary"], dict):
        for key in ("count", "multiFormCount", "wouldWrite", "petId", "raceIdBefore",
                    "raceIdAfter", "targetRaceId", "targetName", "blockedReasons"):
            if key in result["summary"]:
                print(f"  {key}: {result['summary'][key]}")
    for err in result.get("errors") or []:
        print(f"  error: {err}", file=sys.stderr)
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())