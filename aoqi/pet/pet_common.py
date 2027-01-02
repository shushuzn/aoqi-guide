# -*- coding: utf-8 -*-
"""精灵查看/单只回包解析与写响应分类的共享协议 helper。"""
from __future__ import annotations

from typing import Any

from aoqi.core import write_utils as WRITE_UTILS
from aoqi.core import xt_js as XT_JS

PET_EXT = "PJXExtension"
CMD_VIEW_SINGLE = "2_1_R"


def build_xt_js(ext: str, cmd: str, payload: dict[str, Any] | None, wait_ms: int = 8000) -> str:
    return XT_JS.build_xt_js_nullable(ext, cmd, payload, wait_ms)


def build_view_js(pet_id: int, wait_ms: int = 8000) -> str:
    return build_xt_js(PET_EXT, CMD_VIEW_SINGLE, {"pi": int(pet_id)}, wait_ms)


def pet_by_id(state: dict[str, Any], pet_id: int) -> dict[str, Any] | None:
    for pet in state.get("pets") or []:
        if int(pet["id"]) == int(pet_id):
            return pet
    return None


def classify_response(resp: Any, mode: str = "switch") -> dict[str, Any]:
    return WRITE_UTILS.classify_write_resp(
        resp, require_r=False, allow_r_zero=(mode in ("heal", "follow")),
    )


def classify_response_allow_zero(resp: Any) -> dict[str, Any]:
    return WRITE_UTILS.classify_write_resp(resp, require_r=False, allow_r_zero=True)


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
