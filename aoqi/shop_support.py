# -*- coding: utf-8 -*-
"""统一商店包装的共享基础设施。

集中维护商品价格/选项解析、严格计数、自选宠物获取串接与操作门禁调用，
避免大型商店脚本各自复制同一套规则；脚本专用配置与限制周期仍留在各自脚本。
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from . import pet_acquire
from .write_utils import parse_strict_int


class ShopConfigError(RuntimeError):
    """配置或参数解析错误。"""


def _guard_path(guard_path: str | os.PathLike[str] | None = None) -> str:
    if guard_path:
        return os.path.abspath(os.fspath(guard_path))
    return str(Path(__file__).resolve().parent.parent / "scripts" / "aoqi-op-guard.py")


def parse_cost(value: str) -> dict[str, int]:
    parts = str(value or "").split(":")
    if len(parts) != 3:
        raise ShopConfigError(f"无法解析商品价格：{value!r}")
    try:
        return {"type": int(parts[0]), "id": int(parts[1]), "num": int(parts[2])}
    except ValueError as e:
        raise ShopConfigError(f"无法解析商品价格：{value!r}") from e


def resolve_option(item: dict[str, Any], value: str) -> tuple[dict[str, Any] | None, str | None]:
    options = item.get("options") or []
    text = str(value).strip()
    if text.startswith("#") and text[1:].isdigit():
        idx = int(text[1:]) - 1
        if 0 <= idx < len(options):
            return options[idx], None
        return None, f"选项序号越界：{value}（共 {len(options)} 项）"
    if text.isdigit():
        idx = int(text)
        if 0 <= idx < len(options):
            return options[idx], None
        return None, f"选项下标越界：{value}（0 基，共 {len(options)} 项）"
    exact_ident = [o for o in options if o.get("ident") == text]
    if len(exact_ident) == 1:
        return exact_ident[0], None
    exact_label = [o for o in options if o.get("label") == text]
    if len(exact_label) == 1:
        return exact_label[0], None
    named = [o for o in options if text and text in f"{o.get('ident','')} {o.get('label','')}"]
    if len(named) == 1:
        return named[0], None
    if len(named) > 1:
        return None, f"选项匹配到多个：{value} → {[o.get('ident') for o in named]}"
    return None, f"未找到选项：{value}"


def strict_count(value: Any, label: str) -> int:
    if value is None:
        return 0
    return int(parse_strict_int(value, label=label, positive=False))


def shop_pet_choice_meta(opt: dict[str, Any], pack: list[dict[str, Any]],
                         warehouse: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, str | None]:
    """校验 Choice 中 PetOpen/PetGain 选项并生成购买后的进化/入库计划。"""
    return pet_acquire.resolve_pet_acquisition(
        opt.get("kind"), opt.get("raceId"), pack, warehouse,
        label=str(opt.get("label") or opt.get("raceId") or ""),
    )


def shop_apply_pet_choice(row: dict[str, Any], client: Any, wait_ms: int,
                          throttle_ms: int) -> dict[str, Any]:
    """PetOpen 购买成功后串接取回前置（如需）与 1022_1 进化/新获得。"""
    return pet_acquire.apply_pet_acquisition(row, client, wait_ms, throttle_ms)


def guard_check(task_path: str, user_said: str = "", *,
                guard_path: str | os.PathLike[str] | None = None) -> None:
    cmd = [sys.executable, _guard_path(guard_path), "check-exchange", "--task",
           os.path.abspath(task_path), "--user-said", str(user_said or "")]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        msg = (proc.stderr or proc.stdout or "gate failed").strip()
        raise SystemExit("任务契约校验未通过：" + msg)


def guard_step(task_path: str, surface: str, *,
               guard_path: str | os.PathLike[str] | None = None) -> None:
    cmd = [sys.executable, _guard_path(guard_path), "step", "--task",
           os.path.abspath(task_path), "--surface", surface]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        msg = (proc.stderr or proc.stdout or "gate failed").strip()
        raise SystemExit(f"操作门禁未通过（{surface}）：{msg}")
