# -*- coding: utf-8 -*-
"""状态文件读取与原子写入。

写入流程：同目录临时文件 → fsync → chmod → os.replace，失败时清理临时文件且
不破坏原文件。后续快照、缓存与任务契约统一通过本模块落盘。
"""
from __future__ import annotations

import json
import os
import tempfile
from typing import Any


class StateError(RuntimeError):
    """状态文件读取、校验或写入失败。"""


def read_json(
    path: str | os.PathLike[str],
    *,
    expected_schema: str | None = None,
) -> Any:
    file_path = os.fspath(path)
    try:
        with open(file_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        raise StateError(f"状态文件读取失败：{file_path}：{exc}") from exc
    if expected_schema is not None:
        if not isinstance(data, dict) or data.get("schema") != expected_schema:
            actual = data.get("schema") if isinstance(data, dict) else type(data).__name__
            raise StateError(
                f"状态文件 schema 不匹配：{file_path}：期望 {expected_schema}，实际 {actual}"
            )
    return data


def _fsync_dir(directory: str) -> None:
    try:
        fd = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def atomic_write_json(
    path: str | os.PathLike[str],
    data: Any,
    *,
    indent: int | None = 2,
    mode: int = 0o644,
    ensure_ascii: bool = False,
    sort_keys: bool = False,
    fsync: bool = True,
) -> None:
    """原子写入 JSON；失败时保留原文件并清理临时文件。"""
    file_path = os.path.abspath(os.fspath(path))
    directory = os.path.dirname(file_path)
    os.makedirs(directory, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(
        prefix=f".{os.path.basename(file_path)}.",
        suffix=".tmp",
        dir=directory,
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=ensure_ascii, indent=indent, sort_keys=sort_keys)
            if indent is not None:
                fh.write("\n")
            fh.flush()
            if fsync:
                os.fsync(fh.fileno())
        os.chmod(tmp_path, mode)
        os.replace(tmp_path, file_path)
        if fsync:
            _fsync_dir(directory)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise
