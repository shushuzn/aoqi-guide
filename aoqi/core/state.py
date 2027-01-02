# -*- coding: utf-8 -*-
"""状态文件读取与原子写入。

写入流程：同目录临时文件 → flush/fsync → chmod → os.replace，失败时清理临时文件
且不破坏原文件。后续快照、缓存与任务契约统一通过本模块落盘。
"""
from __future__ import annotations

import json
import os
import stat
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


def _resolve_mode(target: str, mode: int | None) -> int:
    if mode is not None:
        return mode
    try:
        return stat.S_IMODE(os.stat(target).st_mode)
    except OSError:
        return 0o644


def atomic_write_text(
    path: str | os.PathLike[str],
    content: str,
    *,
    mode: int | None = None,
    fsync: bool = True,
) -> None:
    """原子写入文本；mode=None 时保留已有文件权限，失败清理临时文件。"""
    target = os.path.abspath(os.fspath(path))
    directory = os.path.dirname(target) or "."
    os.makedirs(directory, exist_ok=True)
    effective_mode = _resolve_mode(target, mode)
    fd, tmp_path = tempfile.mkstemp(
        prefix="." + os.path.basename(target) + ".",
        suffix=".tmp",
        dir=directory,
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
            fh.flush()
            if fsync:
                os.fsync(fh.fileno())
        os.chmod(tmp_path, effective_mode)
        os.replace(tmp_path, target)
        if fsync:
            _fsync_dir(directory)
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def atomic_write_json(
    path: str | os.PathLike[str],
    data: Any,
    *,
    indent: int | None = 1,
    mode: int | None = None,
    ensure_ascii: bool = False,
    sort_keys: bool = False,
    separators: tuple[str, str] | None = None,
    fsync: bool = True,
) -> None:
    """原子写入 JSON 文本（末尾带换行）；先完成序列化，失败不触碰原文件。"""
    kwargs: dict[str, Any] = {
        "ensure_ascii": ensure_ascii,
        "indent": indent,
        "sort_keys": sort_keys,
    }
    if separators is not None:
        kwargs["separators"] = separators
    text = json.dumps(data, **kwargs) + "\n"
    atomic_write_text(path, text, mode=mode, fsync=fsync)
