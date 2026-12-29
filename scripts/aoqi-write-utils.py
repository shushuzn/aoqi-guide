#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""账号写操作公共工具：原子写文件/JSON、写回包分类、写后刷新状态与退出码助手。"""
from __future__ import annotations

import json
import os
import stat
import tempfile
from typing import Any

WRITE_RESP_CLASSIFIER_JS = r"""  function classifyWriteResp(r, requireR) {
    if (!r) return {ok: false, definiteFail: false, ambiguous: true, error: 'empty response'};
    if (r.__timeout) return {ok: false, definiteFail: false, ambiguous: true, error: 'timeout'};
    if (r.__error) return {ok: false, definiteFail: false, ambiguous: true, error: String(r.__error)};
    if (r.$ !== undefined) return {ok: false, definiteFail: false, ambiguous: true, error: 'server $=' + String(r.$)};
    if (r.r === undefined || r.r === null) {
      if (requireR) return {ok: false, definiteFail: false, ambiguous: true, error: 'missing r'};
      return {ok: true, definiteFail: false, ambiguous: false, error: ''};
    }
    if (Number(r.r) === 1) return {ok: true, definiteFail: false, ambiguous: false, error: ''};
    return {ok: false, definiteFail: true, ambiguous: false, error: 'server r=' + String(r.r)};
  }"""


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


def atomic_write_json(path: str, data: Any, *, indent: int = 1, mode: int | None = None,
                      ensure_ascii: bool = False) -> None:
    """原子写入 JSON 文本（末尾带换行），供账号写操作结果与缓存文件统一使用。"""
    text = json.dumps(data, ensure_ascii=ensure_ascii, indent=indent) + "\n"
    atomic_write_text(path, text, mode=mode)


def classify_write_resp(resp: Any, require_r: bool = False) -> dict[str, Any]:
    """Python 版写回包分类，与 JS classifyWriteResp 保持同一判定口径。"""
    if not isinstance(resp, dict):
        return {"ok": False, "definiteFail": False, "ambiguous": True, "error": "empty response"}
    if resp.get("__timeout"):
        return {"ok": False, "definiteFail": False, "ambiguous": True, "error": "timeout"}
    if resp.get("__error"):
        return {"ok": False, "definiteFail": False, "ambiguous": True, "error": str(resp["__error"])}
    if "$" in resp:
        return {"ok": False, "definiteFail": False, "ambiguous": True, "error": "server $=" + str(resp["$"])}
    if resp.get("r") is None:
        if require_r:
            return {"ok": False, "definiteFail": False, "ambiguous": True, "error": "missing r"}
        return {"ok": True, "definiteFail": False, "ambiguous": False, "error": ""}
    try:
        r_value = float(resp["r"])
    except (TypeError, ValueError):
        r_value = None
    if r_value == 1:
        return {"ok": True, "definiteFail": False, "ambiguous": False, "error": ""}
    return {"ok": False, "definiteFail": True, "ambiguous": False, "error": "server r=" + str(resp["r"])}


def refresh_is_stale(info: Any) -> bool:
    return not (isinstance(info, dict) and info.get("ok") is True)


def attach_refresh_status(result: dict[str, Any], wrote: bool, strict_refresh: bool = False) -> dict[str, Any]:
    """把写后拥有缓存刷新结果转成可汇总的 cacheStale/warnings/strictRefresh。"""
    info = result.get("ownedRefreshAfter")
    cache_stale = bool(wrote and refresh_is_stale(info))
    warnings = []
    if cache_stale:
        detail = info.get("error") if isinstance(info, dict) else "缺少写后拥有缓存刷新记录"
        warnings.append("写后拥有缓存刷新失败：" + str(detail or "未知错误"))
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
