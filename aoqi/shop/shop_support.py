# -*- coding: utf-8 -*-
"""统一商店包装的共享基础设施。

集中维护商品价格/选项解析、严格计数、自选宠物获取串接与操作门禁调用，
避免大型商店脚本各自复制同一套规则；脚本专用配置与限制周期仍留在各自脚本。
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from aoqi.core import op_guard
from aoqi.core import write_utils as WRITE_UTILS
from aoqi.pet import pet_acquire

from ..core.write_utils import parse_strict_int


class ShopConfigError(RuntimeError):
    """配置或参数解析错误。"""


def _guard_path(guard_path: str | os.PathLike[str] | None = None) -> str:
    if guard_path:
        return os.path.abspath(os.fspath(guard_path))
    return str(Path(__file__).resolve().parents[2] / "scripts" / "aoqi-op-guard.py")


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


def parse_limit(value: str, limit_fields: dict[int, tuple[str, str]]) -> dict[str, Any]:
    parts = str(value or "").split(":")
    try:
        limit_type = int(parts[0])
        limit_num = int(parts[-1])
    except (ValueError, IndexError) as e:
        raise ShopConfigError(f"无法解析限购：{value!r}") from e
    if limit_type not in limit_fields:
        raise ShopConfigError(f"不支持的限购周期类型：{value!r}")
    field, label = limit_fields[limit_type]
    return {"type": limit_type, "num": limit_num, "field": field, "label": label}


def parse_material(value: str) -> dict[str, int]:
    parts = str(value or "").split(":")
    if len(parts) != 3:
        raise ShopConfigError(f"无法解析材料：{value!r}")
    try:
        return {"type": int(parts[0]), "id": int(parts[1]), "num": int(parts[2])}
    except ValueError as e:
        raise ShopConfigError(f"无法解析材料：{value!r}") from e


def material_label(mtype: int, mid: int) -> str:
    if mtype == 104 and mid == 1:
        return "钻石"
    if mtype == 8 and mid == 1:
        return "金币"
    if mtype == 8 and mid == 33:
        return "金豆"
    return f"材料{mtype}:{mid}"


def extract_shop_state(raw: dict[str, Any] | None, shop_key: str) -> dict[str, Any] | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ValueError(f"商店回包必须是对象：{type(raw).__name__}")
    shop = raw.get(shop_key)
    if shop is None:
        return None
    if not isinstance(shop, dict):
        raise ValueError(f"商店回包 {shop_key} 必须是对象：{type(shop).__name__}")
    return shop if shop else None


def item_state(raw: dict[str, Any], item: dict[str, Any], *, shop_key: str) -> dict[str, Any]:
    shop = extract_shop_state(raw, shop_key) or {}
    key = f"bi{item['index']}"
    st = shop.get(key)
    if st is None:
        st = {}
    if not isinstance(st, dict):
        raise ValueError(f"商店状态 {key} 必须是对象")
    return {
        "used": strict_count(st.get(item["limitKey"]), f"商店状态 {key}.{item['limitKey']}"),
        "raw": st,
    }


def option_owned(st: dict[str, Any], opt_idx: int) -> bool:
    if not isinstance(st, dict):
        raise ValueError("商品状态必须是对象")
    raw = st.get("raw")
    if not isinstance(raw, dict):
        raise ValueError("商品状态 raw 必须是对象")
    pv = raw.get("pv")
    if pv is None:
        pv = {}
    if not isinstance(pv, dict):
        raise ValueError("商品状态 pv 必须是对象")
    pl = pv.get("pl")
    if pl is None:
        pl = []
    if not isinstance(pl, list):
        raise ValueError("商品状态 pv.pl 必须是数组")
    flags: list[bool] = []
    for idx, entry in enumerate(pl):
        if not isinstance(entry, dict):
            raise ValueError(f"商品状态 pv.pl[{idx}] 必须是对象")
        flags.append(any(WRITE_UTILS.require_optional_bool_flag(entry.get(k), label=f"pv.pl[{idx}].{k}")
                         for k in ("pg", "po")))
    return flags[opt_idx] if 0 <= opt_idx < len(flags) else False


def pick_inventory_keys(picks: list[dict[str, Any]], items: dict[int, dict[str, Any]]) -> list[str]:
    keys: list[str] = []
    for pick in picks:
        item = items.get(int(pick["item"]))
        if not item:
            continue
        if item.get("kind") == "BatchMaterial":
            grant = item.get("grant") or {}
            keys.append(f"{int(grant.get('type') or 0)}:{int(grant.get('id') or 0)}")
        elif item.get("kind") == "Choice" and pick.get("opt"):
            opt, err = resolve_option(item, str(pick["opt"]))
            if not err and opt and opt.get("kind") == "Material":
                keys.append(f"{int(opt.get('type') or 0)}:{int(opt.get('id') or 0)}")
    return sorted(set(keys), key=lambda x: tuple(int(t) for t in x.split(":")))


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
    del guard_path  # 保留旧签名；校验直接复用公共包 aoqi.core.op_guard，不再启动子进程。
    path = os.path.abspath(task_path)
    try:
        task = op_guard.load_task(path)
        op_guard.validate_exchange_confirmation(task, str(user_said or ""))
    except op_guard.GuardError as exc:
        raise SystemExit(f"任务契约校验未通过：门禁拦截：{exc}") from exc


def guard_step(task_path: str, surface: str, *,
               guard_path: str | os.PathLike[str] | None = None) -> None:
    del guard_path
    path = os.path.abspath(task_path)
    try:
        task = op_guard.load_task(path)
        op_guard.check_surface(task, surface)
    except op_guard.GuardError as exc:
        raise SystemExit(f"操作门禁未通过（{surface}）：门禁拦截：{exc}") from exc
