#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""账号脚本公共工具：原子写文件/JSON、写回包分类、写后刷新状态、退出码与 CLI 参数解析助手。"""
from __future__ import annotations

import datetime as dt
import json
import math
import os
import re
import stat
import tempfile
from typing import Any

WRITE_RESP_CLASSIFIER_JS = r"""  function isNonFatalDollar(v) {
    if (typeof v !== 'string') return false;
    const parts = v.split('#').map((x) => x.trim());
    return parts.length > 0 && parts.every((p) => /^3-/.test(p));
  }
  function classifyWriteResp(r, requireR, allowRZero) {
    if (!r) return {ok: false, definiteFail: false, ambiguous: true, kind: 'empty_response', error: 'empty response'};
    if (r.__timeout) return {ok: false, definiteFail: false, ambiguous: true, kind: 'timeout', error: 'timeout'};
    if (r.__error) return {ok: false, definiteFail: false, ambiguous: true, kind: 'error', error: String(r.__error)};
    if (r.$ !== undefined) {
      const dollarR = r.r;
      const successNotice = isNonFatalDollar(r.$) && dollarR !== undefined && dollarR !== null && Number(dollarR) === 1;
      if (!successNotice) return {ok: false, definiteFail: false, ambiguous: true, kind: 'dollar', error: 'server $=' + String(r.$)};
    }
    if (r.r === undefined || r.r === null) {
      if (requireR) return {ok: false, definiteFail: false, ambiguous: true, kind: 'missing_r', error: 'missing r'};
      return {ok: true, definiteFail: false, ambiguous: false, kind: 'ok', error: ''};
    }
    const rawR = r.r;
    if (allowRZero && (rawR === '' || (typeof rawR === 'string' && rawR.trim() === '') || Number(rawR) === 0)) {
      return {ok: true, definiteFail: false, ambiguous: false, kind: 'ok', error: ''};
    }
    if (Number(rawR) === 1) return {ok: true, definiteFail: false, ambiguous: false, kind: 'ok', error: ''};
    return {ok: false, definiteFail: true, ambiguous: false, kind: 'r', error: 'server r=' + String(rawR)};
  }"""

PET_DATA_HYDRATION_JS = r"""  const ensurePetDataHydrated = async (pd) => {
    const countKeys = (obj) => {
      try { return obj && typeof obj === 'object' ? Object.keys(obj).length : 0; }
      catch (e) { return 0; }
    };
    const initial = countKeys(pd && pd._petData);
    if (initial > 0) return {ok: true, loaded: initial, source: 'existing'};
    try {
      const A = window.AQLib;
      const ItemCtor = A && A.PetDataItem;
      if (!ItemCtor || typeof ItemCtor.create !== 'function') throw new Error('PetDataItem missing');
      if (typeof JSZip !== 'function') throw new Error('JSZip missing');
      const res = await fetch('config/petdata.json.aqz', {cache: 'force-cache'});
      if (!res || !res.ok) throw new Error('petdata http ' + (res ? res.status : 'fail'));
      const zip = await JSZip.loadAsync(await res.arrayBuffer());
      const file = zip.file('petdata.json');
      if (!file) throw new Error('petdata.json missing');
      const rows = JSON.parse(await file.async('text'));
      if (!Array.isArray(rows) || rows.length === 0) throw new Error('petdata empty');
      if (!pd._petData || typeof pd._petData !== 'object') pd._petData = {};
      let loaded = 0;
      for (const row of rows) {
        try {
          const item = ItemCtor.create(row);
          if (item && Number(item.raceId) > 0) { pd._petData[item.raceId] = item; loaded++; }
        } catch (e) {}
      }
      if (loaded === 0) throw new Error('petdata no items parsed');
      return {ok: true, loaded: loaded, source: 'fetch'};
    } catch (e) {
      return {ok: false, loaded: 0, error: String((e && e.message) || e)};
    }
  };
  const resetPetBuildCache = (pet) => {
    try {
      const pb = pet && pet.petBuild;
      if (!pb) return;
      if (typeof pb.anyChanged === 'function') pb.anyChanged();
      else { pb._battleProp = null; pb._battlePower = 0; }
    } catch (e) {}
  };"""


def require_object_list(value: Any, *, label: str, source: str = "") -> list[dict[str, Any]]:
    """严格校验对象列表：类型必须是 list，任意条目不是对象即带下标报错。"""
    suffix = f"：{source}" if source else ""
    if not isinstance(value, list):
        raise ValueError(f"{label}必须是列表{suffix}")
    for index, item in enumerate(value):
        if not isinstance(item, dict):
            raise ValueError(f"{label}存在非对象条目（第 {index} 项）{suffix}")
    return value


def require_dict_value(value: Any, *, label: str, source: str = "",
                       allow_none: bool = False) -> dict[str, Any] | None:
    """严格校验对象字段；allow_none 时 None 返回 None，其他非对象直接带来源报错。"""
    suffix = f"：{source}" if source else ""
    if value is None and allow_none:
        return None
    if not isinstance(value, dict):
        raise ValueError(f"{label}必须是对象{suffix}")
    return value


def parse_strict_int(value: Any, *, label: str, source: str = "", positive: bool = False,
                     allow_none: bool = False) -> int | None:
    """严格解析整数：拒绝 bool/浮点/非数字字符串；allow_none 时 None 原样返回。"""
    suffix = f"：{source}" if source else ""
    if value is None:
        if allow_none:
            return None
        raise ValueError(f"{label}缺失或类型非法：{value!r}{suffix}")
    if isinstance(value, bool):
        raise ValueError(f"{label}必须是整数：{value!r}{suffix}")
    if isinstance(value, int):
        num = value
    elif isinstance(value, str) and re.fullmatch(r"[+-]?\d+", value.strip()):
        num = int(value.strip())
    else:
        raise ValueError(f"{label}必须是整数：{value!r}{suffix}")
    if positive and num <= 0:
        raise ValueError(f"{label}必须为正整数：{value!r}{suffix}")
    if not positive and num < 0:
        raise ValueError(f"{label}必须为非负整数：{value!r}{suffix}")
    return num


def require_optional_bool_flag(value: Any, *, label: str, source: str = "") -> bool:
    """严格解析可选布尔标志：None 视为 False，只接受 bool 或 0/1。"""
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    suffix = f"：{source}" if source else ""
    raise ValueError(f"{label}必须是布尔值或 0/1：{value!r}{suffix}")


def require_pet_snapshot_list(value: Any, *, label: str, source: str = "",
                              require_bag: str | None = None) -> list[dict[str, Any]]:
    """严格校验并规范化精灵快照列表：保留扩展字段，id/raceId 必须为正整数，level 非负。"""
    rows = require_object_list(value, label=label, source=source)
    suffix = f"：{source}" if source else ""
    out: list[dict[str, Any]] = []
    for index, rec in enumerate(rows):
        where = f"{label}[{index}]"
        pet_id = parse_strict_int(rec.get("id"), label=f"{where}.id", source=source or label, positive=True)
        race_id = parse_strict_int(rec.get("raceId"), label=f"{where}.raceId", source=source or label, positive=True)
        level_raw = rec.get("level")
        level = 0 if level_raw is None else parse_strict_int(
            level_raw, label=f"{where}.level", source=source or label, positive=False)
        name = rec.get("name")
        if name is not None and not isinstance(name, str):
            raise ValueError(f"{where}.name 必须是字符串{suffix}")
        item = dict(rec)
        item["id"] = pet_id
        item["raceId"] = race_id
        item["level"] = level
        if name is not None:
            item["name"] = name
        if require_bag is not None:
            bag = rec.get("bag")
            if bag is not None and not isinstance(bag, str):
                raise ValueError(f"{where}.bag 必须是字符串{suffix}")
            if bag is None:
                item["bag"] = require_bag
        out.append(item)
    return out


def strict_snapshot_pets(snapshot: Any, *, label: str = "拥有精灵快照") -> list[dict[str, Any]]:
    """严格提取快照中的 pets/pack/warehouse 精灵并规范化 id/raceId/level/bag。"""
    if not isinstance(snapshot, dict):
        raise ValueError(f"{label}不是对象：{type(snapshot).__name__}")
    rows: list[tuple[dict[str, Any], str | None, str]] = []
    for key, bag in (("pets", None), ("pack", "pack"), ("warehouse", "warehouse")):
        raw = snapshot.get(key)
        if raw is None:
            continue
        if not isinstance(raw, list):
            raise ValueError(f"快照 {key} 必须是数组")
        for idx, p in enumerate(raw):
            if not isinstance(p, dict):
                raise ValueError(f"快照 {key}[{idx}] 必须是对象")
            rows.append((p, bag, f"{key}[{idx}]"))
    seen: set[tuple[int, str]] = set()
    pets: list[dict[str, Any]] = []
    for p, bag, where in rows:
        race_id = parse_strict_int(p.get("raceId"), label=f"{where}.raceId", positive=True)
        pet_id = parse_strict_int(p.get("id"), label=f"{where}.id", positive=True)
        level_raw = p.get("level")
        level = 0 if level_raw is None else parse_strict_int(level_raw, label=f"{where}.level", positive=False)
        key = (pet_id, bag or str(p.get("bag") or ""))
        raw_bag = str(p.get("bag") or bag or "")
        if raw_bag == "warehouse":
            raw_bag = "vip"
        if key in seen:
            continue
        seen.add(key)
        rec = {
            "raceId": race_id,
            "id": pet_id,
            "name": str(p.get("name") or ""),
            "level": level,
            "bag": raw_bag,
        }
        power = p.get("power")
        if power is not None:
            if isinstance(power, (bool, str)) or not isinstance(power, (int, float)):
                raise ValueError(f"{where}.power 必须是数字：{power!r}")
            rec["power"] = power
        pets.append(rec)
    return pets


def load_json_file(path: str, *, label: str = "JSON 文件") -> Any:
    """读取 JSON 文件；打开、解析失败统一带标签与路径报错，不返回空值兜底。"""
    target = os.path.abspath(path)
    try:
        with open(target, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError) as exc:
        raise ValueError(f"{label}读取失败：{path}：{exc}") from exc


def load_json_object(path: str, *, label: str = "JSON 文件") -> dict[str, Any]:
    data = load_json_file(path, label=label)
    if not isinstance(data, dict):
        raise ValueError(f"{label}必须是 JSON 对象：{path}")
    return data


def _parse_int(text: str, *, label: str, index_label: str, source: str, positive: bool) -> int:
    raw = text.strip()
    if not re.fullmatch(r"[+-]?\d+", raw):
        suffix = f"：{source}" if source else ""
        raise ValueError(f"{label} {index_label}存在非法值：{text!r}{suffix}")
    value = int(raw)
    if positive and value <= 0:
        suffix = f"：{source}" if source else ""
        raise ValueError(f"{label} {index_label}必须为正整数：{text!r}{suffix}")
    return value


def parse_int_list(value: Any, *, label: str, source: str = "", positive: bool = False,
                   dedupe: bool = False, allow_none: bool = False) -> list[int]:
    """解析整数列表（仅接受 list/tuple/set，逐项严格校验，拒绝 bool/非法字符串）。"""
    suffix = f"：{source}" if source else ""
    if value is None:
        if allow_none:
            return []
        raise ValueError(f"{label}必须是列表{suffix}")
    if not isinstance(value, (list, tuple, set)):
        raise ValueError(f"{label}必须是列表{suffix}")
    out: list[int] = []
    for index, item in enumerate(value):
        if isinstance(item, bool):
            raise ValueError(f"{label}第 {index} 项存在非法值：{item!r}{suffix}")
        if isinstance(item, int):
            n = item
        elif isinstance(item, str):
            n = _parse_int(item, label=label, index_label=f"第 {index} 项", source=source, positive=positive)
        else:
            raise ValueError(f"{label}第 {index} 项存在非法值：{item!r}{suffix}")
        if positive and n <= 0:
            raise ValueError(f"{label}第 {index} 项必须为正整数：{item!r}{suffix}")
        if dedupe and n in out:
            continue
        out.append(n)
    return out


def parse_positive_int_list(value: Any, *, label: str, source: str = "",
                            dedupe: bool = True) -> list[int]:
    """解析正整数列表/逗号分隔字符串/单个正整数；空值返回空列表，非法值带来源报错且去重保序。"""
    if value is None:
        return []
    if isinstance(value, bool):
        raise ValueError(f"{label} 含非法整数：{value!r}")
    if isinstance(value, int):
        if value <= 0:
            raise ValueError(f"{label} 含非正整数：{value!r}")
        return [value]
    if isinstance(value, str):
        text = value.replace("，", ",")
        items = [part.strip() for part in text.split(",") if part.strip()]
        out: list[int] = []
        suffix = f"：{source}" if source else ""
        for part in items:
            if not re.fullmatch(r"[+-]?\d+", part):
                raise ValueError(f"{label} 含非法整数：{part!r}{suffix}")
            n = int(part)
            if n <= 0:
                raise ValueError(f"{label} 含非正整数：{part!r}{suffix}")
            if dedupe and n in out:
                continue
            out.append(n)
        return out
    if isinstance(value, (list, tuple, set)):
        suffix = f"：{source}" if source else ""
        out = []
        for item in value:
            if isinstance(item, bool):
                raise ValueError(f"{label} 含非法整数：{item!r}{suffix}")
            if isinstance(item, int):
                n = item
            elif isinstance(item, str):
                text = item.strip()
                if not re.fullmatch(r"[+-]?\d+", text):
                    raise ValueError(f"{label} 含非法整数：{item!r}{suffix}")
                n = int(text)
            else:
                raise ValueError(f"{label} 含非法整数：{item!r}{suffix}")
            if n <= 0:
                raise ValueError(f"{label} 含非正整数：{item!r}{suffix}")
            if dedupe and n in out:
                continue
            out.append(n)
        return out
    raise ValueError(f"{label} 必须是逗号分隔字符串或整数列表")


def require_pet_records(value: Any, *, label: str, source: str = "") -> list[dict[str, Any]]:
    """校验精灵对象列表：每项必须是带正整数 id 的对象；用于状态快照合并/扫描边界。"""
    pets = require_object_list(value, label=label, source=source)
    suffix = f"：{source}" if source else ""
    for index, rec in enumerate(pets):
        pid = rec.get("id")
        if isinstance(pid, bool):
            raise ValueError(f"{label} 第 {index} 项 id 非法：{pid!r}{suffix}")
        try:
            pid_int = int(pid)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{label} 第 {index} 项 id 非法：{pid!r}{suffix}") from exc
        if pid_int <= 0:
            raise ValueError(f"{label} 第 {index} 项 id 必须为正整数：{pid!r}{suffix}")
    return pets


def merge_pet_scan_states(prev: Any, new: Any) -> dict[str, Any]:
    """把按 pet_ids 局部重扫结果合并回上一轮快照；prev/new 的 pets 都须为带正整数 id 的对象列表。"""
    def load_pets(state: Any, label: str) -> list[dict[str, Any]]:
        if state is None:
            return []
        if not isinstance(state, dict):
            raise ValueError(f"{label} 必须是 JSON 对象")
        raw = state.get("pets")
        if raw is None:
            return []
        return require_pet_records(raw, label=f"{label} pets", source=label)

    if not isinstance(new, dict):
        raise ValueError("new 必须是 JSON 对象")
    new_pets = load_pets(new, "new")
    prev_pets = load_pets(prev, "prev")
    if not prev_pets:
        return new
    merged = dict(prev)
    by_id: dict[int, dict[str, Any]] = {}
    for rec in prev_pets:
        by_id[int(rec["id"])] = rec
    for rec in new_pets:
        by_id[int(rec["id"])] = rec
    merged["pets"] = list(by_id.values())
    for key in ("balances", "stargodCatalog", "collectedAt", "errs", "warehouseFailed"):
        if key in new:
            merged[key] = new[key]
    return merged


def parse_eras(value: str) -> list[str]:
    """解析逗号分隔的精灵时代列表，空值直接以 SystemExit 报错。"""
    eras = [x.strip() for x in str(value or "").replace("，", ",").split(",") if x.strip()]
    if not eras:
        raise SystemExit("--eras 不能为空")
    return eras


def atomic_write_text(path: str, content: str, mode: int | None = None) -> None:
    """同目录临时文件 + flush/fsync + os.replace 原子写入；失败清理临时文件并保留旧文件。"""
    target = os.path.abspath(path)
    directory = os.path.dirname(target) or "."
    os.makedirs(directory, exist_ok=True)
    if mode is None:
        try:
            mode = stat.S_IMODE(os.stat(target).st_mode)
        except OSError:
            mode = 0o644
    fd, tmp = tempfile.mkstemp(prefix="." + os.path.basename(target) + ".", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, target)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    try:
        dfd = os.open(directory, os.O_RDONLY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    except OSError:
        pass


def atomic_write_json(path: str, data: Any, *, indent: int | None = 1, mode: int | None = None,
                      ensure_ascii: bool = False, separators: tuple[str, str] | None = None) -> None:
    """原子写入 JSON 文本（末尾带换行），供账号写操作结果与缓存文件统一使用。"""
    kwargs: dict[str, Any] = {"ensure_ascii": ensure_ascii, "indent": indent}
    if separators is not None:
        kwargs["separators"] = separators
    text = json.dumps(data, **kwargs) + "\n"
    atomic_write_text(path, text, mode=mode)


def write_scan_snapshot(out_path: str, val: Any, *, ok: bool) -> dict[str, Any]:
    """扫描成功写主快照；失败只写 <stem>.failed.json，绝不覆盖已有主快照。"""
    directory = os.path.dirname(out_path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    if ok and isinstance(val, dict):
        atomic_write_json(out_path, val, indent=1)
        return {"ok": True, "savedOut": out_path, "failedOut": None, "outPreserved": None}
    failed_path = os.path.splitext(out_path)[0] + ".failed.json"
    if isinstance(val, dict):
        atomic_write_json(failed_path, val, indent=1)
    return {
        "ok": False,
        "savedOut": None,
        "failedOut": failed_path if isinstance(val, dict) else None,
        "outPreserved": os.path.exists(out_path),
        "error": None if isinstance(val, dict) else "扫描结果不是 JSON 对象",
    }


def is_nonfatal_dollar(value: Any) -> bool:
    """服务端 $ 扩展错误号：仅 3- 开头（客户端 handleExtErrCode 不处理 3 类）视为非致命提示。"""
    if not isinstance(value, str):
        return False
    parts = [x.strip() for x in value.split("#")]
    return bool(parts) and all(re.match(r"^3-", p) for p in parts)


def _is_one(value: Any) -> bool:
    if value is None or isinstance(value, bool):
        return False
    try:
        return float(value) == 1.0
    except (TypeError, ValueError):
        return False


def classify_write_resp(resp: Any, require_r: bool = False, allow_r_zero: bool = False) -> dict[str, Any]:
    """Python 版写回包分类，与 JS classifyWriteResp 保持同一判定口径。

    require_r=True 时缺失 r 归为不确定写；allow_r_zero=True 时保留历史脚本把 r=0/空串
    视为成功的口径（仅应用于已确认该命令兼容 r=0 的脚本）。
    """
    if not isinstance(resp, dict):
        return {"ok": False, "definiteFail": False, "ambiguous": True, "kind": "empty_response", "error": "empty response"}
    if resp.get("__timeout"):
        return {"ok": False, "definiteFail": False, "ambiguous": True, "kind": "timeout", "error": "timeout"}
    if resp.get("__error"):
        return {"ok": False, "definiteFail": False, "ambiguous": True, "kind": "error", "error": str(resp["__error"])}
    if "$" in resp:
        if not (is_nonfatal_dollar(resp.get("$")) and _is_one(resp.get("r"))):
            return {"ok": False, "definiteFail": False, "ambiguous": True, "kind": "dollar",
                    "error": "server $=" + str(resp["$"])}
    raw_r = resp.get("r")
    if raw_r is None:
        if require_r:
            return {"ok": False, "definiteFail": False, "ambiguous": True, "kind": "missing_r", "error": "missing r"}
        return {"ok": True, "definiteFail": False, "ambiguous": False, "kind": "ok", "error": ""}
    if allow_r_zero and (raw_r == "" or (isinstance(raw_r, str) and raw_r.strip() == "")):
        return {"ok": True, "definiteFail": False, "ambiguous": False, "kind": "ok", "error": ""}
    try:
        r_value = float(raw_r)
    except (TypeError, ValueError):
        r_value = None
    if r_value == 1:
        return {"ok": True, "definiteFail": False, "ambiguous": False, "kind": "ok", "error": ""}
    if allow_r_zero and r_value == 0:
        return {"ok": True, "definiteFail": False, "ambiguous": False, "kind": "ok", "error": ""}
    return {"ok": False, "definiteFail": True, "ambiguous": False, "kind": "r", "error": "server r=" + str(raw_r)}


def inject_write_resp_classifier(template: str) -> str:
    """把共享 JS 分类器注入模板；缺少占位符时立即报错，避免运行时缺函数。"""
    if "__WRITE_RESP_CLASSIFIER__" not in template:
        raise ValueError("JS 模板缺少 __WRITE_RESP_CLASSIFIER__ 占位符")
    return template.replace("__WRITE_RESP_CLASSIFIER__", WRITE_RESP_CLASSIFIER_JS, 1)


def write_resp_error_text(resp: Any, status: dict[str, Any], *, empty_text: str = "回包不是对象",
                          timeout_text: str = "等待服务器回包超时", dollar_prefix: str = "服务端异常",
                          missing_r_text: str = "回包缺少 r", r_formatter: Any = None) -> str | None:
    """按分类结果生成兼容各脚本话术的错误文本；ok 时返回 None。"""
    if status.get("ok"):
        return None
    kind = status.get("kind")
    if kind == "empty_response":
        return empty_text
    if kind == "timeout":
        return timeout_text
    if kind == "error":
        return str((resp or {}).get("__error")) if isinstance(resp, dict) else empty_text
    if kind == "dollar":
        return f"{dollar_prefix} $={(resp or {}).get('$')}" if isinstance(resp, dict) else empty_text
    if kind == "missing_r":
        return missing_r_text
    if r_formatter is not None:
        return r_formatter((resp or {}).get("r") if isinstance(resp, dict) else None)
    r_value = (resp or {}).get("r") if isinstance(resp, dict) else None
    return f"服务器返回失败 r={r_value!r}"


def refresh_is_stale(info: Any) -> bool:
    return not (isinstance(info, dict) and info.get("ok") is True)


def refresh_warning_messages(info: Any) -> list[str]:
    """提取拥有缓存刷新附带的候选池失败告警（不改变缓存本身是否 ok 的判定）。"""
    if not isinstance(info, dict):
        return []
    messages = [str(w) for w in (info.get("warnings") or []) if str(w)]
    pool_error = info.get("poolError")
    if pool_error:
        msg = "候选池刷新失败：" + str(pool_error)
        if msg not in messages:
            messages.append(msg)
    return messages


def attach_refresh_status(result: dict[str, Any], wrote: bool, strict_refresh: bool = False) -> dict[str, Any]:
    """把写后拥有缓存刷新结果转成可汇总的 cacheStale/warnings/strictRefresh。"""
    info = result.get("ownedRefreshAfter")
    cache_stale = bool(wrote and refresh_is_stale(info))
    warnings: list[str] = []
    for refresh_info in (result.get("ownedRefresh"), info):
        for msg in refresh_warning_messages(refresh_info):
            if msg not in warnings:
                warnings.append(msg)
    if cache_stale:
        detail = info.get("error") if isinstance(info, dict) else "缺少写后拥有缓存刷新记录"
        msg = "写后拥有缓存刷新失败：" + str(detail or "未知错误")
        if msg not in warnings:
            warnings.append(msg)
    result["cacheStale"] = cache_stale
    result["warnings"] = warnings
    return {
        "ownedRefreshAfter": info,
        "cacheStale": cache_stale,
        "warnings": warnings,
        "strictRefresh": bool(strict_refresh),
    }


def result_exit_code(ok: bool, cache_stale: bool, strict_refresh: bool = False) -> int:
    if not ok:
        return 2
    if strict_refresh and cache_stale:
        return 3
    return 0

def summarize_write_counts(attempted: Any = 0, ok: Any = 0, ambiguous: Any = 0, confirmed: Any = 0) -> dict[str, int]:
    """统一账号写统计字段，并把不确定写拆成回读已确认与仍待确认两部分。"""
    def _n(value: Any) -> int:
        try:
            return max(0, int(value or 0))
        except (TypeError, ValueError):
            return 0
    attempted_n, ok_n, ambiguous_n = _n(attempted), _n(ok), _n(ambiguous)
    confirmed_n = min(ambiguous_n, _n(confirmed))
    return {
        "writeAttempted": attempted_n,
        "writeOk": ok_n,
        "ambiguousWrite": ambiguous_n,
        "ambiguousConfirmedWrite": confirmed_n,
        "ambiguousPendingWrite": ambiguous_n - confirmed_n,
    }


def write_uncertainty_warnings(counts: dict[str, Any], *, action: str = "请只读复核") -> list[str]:
    """按汇总写统计生成区分「回读已确认」与「仍待复核」的告警列表。"""
    confirmed = int(counts.get("ambiguousConfirmedWrite") or 0)
    pending = int(counts.get("ambiguousPendingWrite") or 0)
    warnings: list[str] = []
    if confirmed > 0:
        warnings.append(f"写响应不确定：{confirmed} 个写请求已通过回读确认成功")
    if pending > 0:
        warnings.append(f"写响应不确定：{pending} 个写请求未确认回包，{action}")
    return warnings


def finalize_write_result(result: dict[str, Any], *, action: str = "请只读复核",
                          add_warnings: bool = True,
                          verified_by_readback: bool | None = None) -> dict[str, Any]:
    """在写脚本结果对象上统一补齐两态写统计、回读确认标记与汇总告警。

    `verified_by_readback` 为 None 时保留结果中已有的真值并按不确定写统计补齐；
    多轮写脚本可显式传入按全部轮次聚合后的最终布尔值覆盖统计推导。
    """
    counts = summarize_write_counts(
        result.get("writeAttempted"),
        result.get("writeOk"),
        result.get("ambiguousWrite"),
        result.get("ambiguousConfirmedWrite"),
    )
    result.update(counts)
    result["writeUncertain"] = counts["ambiguousWrite"] > 0
    if verified_by_readback is not None:
        result["verifiedByReadback"] = bool(verified_by_readback)
    else:
        # 保留脚本按单次回读结果写入的真值；没有既有标记时按不确定写是否全部回读确认计算。
        result["verifiedByReadback"] = bool(
            result.get("verifiedByReadback")
            or (
                counts["ambiguousWrite"] > 0
                and counts["ambiguousConfirmedWrite"] == counts["ambiguousWrite"]
            )
        )
    if add_warnings:
        warnings = result.get("warnings")
        if not isinstance(warnings, list):
            warnings = []
            result["warnings"] = warnings
        for msg in write_uncertainty_warnings(counts, action=action):
            if msg not in warnings:
                warnings.append(msg)
    return result


def parse_utc_timestamp(value: Any) -> dt.datetime | None:
    """解析 ISO8601 时间戳为 UTC；空值、非字符串或非法格式返回 None，不带时区按 UTC。"""
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = dt.datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def validate_age_limit(value: Any, *, allow_none: bool = True, allow_zero: bool = True,
                       label: str = "max_age_minutes") -> float | None:
    """校验新鲜度上限：只接受有限非负数（默认允许 None 与 0），拒绝 NaN/Inf/布尔/字符串。"""
    if value is None:
        if allow_none:
            return None
        raise ValueError(f"{label} 不能为空")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise ValueError(f"{label} 必须为有限数值：{value!r}")
    number = float(value)
    if number < 0 or (number == 0 and not allow_zero):
        raise ValueError(f"{label} 必须为{'非负' if allow_zero else '正'}数：{value!r}")
    return number


def assert_outside_repo(path: str, *, label: str = "输出文件", repo_root: str | None = None) -> str:
    """校验输出路径不在仓库目录内（解析符号链接后按路径前缀判断），返回绝对路径。"""
    repo = os.path.realpath(repo_root or os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    target = os.path.realpath(os.path.abspath(os.path.expanduser(path)))
    try:
        inside = os.path.commonpath([repo, target]) == repo
    except ValueError:
        inside = False
    if inside:
        raise ValueError(f"{label}必须位于仓库外：{path}")
    return target


def load_local_confirm_gate():
    """加载统一的关卡挑战本地确认门禁模块。"""
    import importlib.util
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "aoqi-local-confirm-gate.py")
    spec = importlib.util.spec_from_file_location("aoqi_local_confirm_gate_for_write_utils", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def validate_local_confirm_file(path: str, stage_ids: Any = None) -> tuple[bool, list[str], dict[str, Any]]:
    """所有关卡挑战写前统一校验：委托 aoqi-local-confirm-gate.py。"""
    return load_local_confirm_gate().validate_file(path, stage_ids)
