#!/usr/bin/env python3
"""拥有精灵全量建模门禁：账号里每一只已拥有精灵都必须有完整模型才能使用本地模拟。

检查对象是拥有清单 ``pets`` 中的全部实例（背包 pack + 仓库 vip，不去重遗漏）：
- 无法按名称/属性解析为模型 sid：计为未建模（unresolved）；
- 解析到 sid 但 ``sim/models/<sid>.json`` 不存在：计为缺少模型（missingModels）；
- 模型声明了 ``model_assumptions`` 占位/近似：计为未完成（placeholderModels）。

任一项存在即 ``complete=false``，调用方必须输出清单并拒绝继续模拟。
"""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_MODELS_DIR = os.path.join(HERE, "models")

try:
    from owned_contracts import _load_index, _resolve_pet_sid
except ImportError:  # 允许作为顶层包导入
    from sim.owned_contracts import _load_index, _resolve_pet_sid


def _group_add(groups: dict, key: str, pet: dict, sid: str | None = None) -> None:
    rec = groups.get(key)
    if rec is None:
        rec = {
            "sid": sid,
            "raceId": pet.get("raceId"),
            "name": str(pet.get("name") or ""),
            "instances": 0,
            "bags": {},
        }
        groups[key] = rec
    rec["instances"] += 1
    bag = str(pet.get("bag") or "unknown")
    rec["bags"][bag] = rec["bags"].get(bag, 0) + 1


def check_owned_models(owned_file: str, *, models_dir: str | None = None,
                       index_path: str | None = None) -> dict:
    path = str(owned_file or "")
    if not path or not os.path.isfile(path):
        raise ValueError(f"找不到账号拥有清单：{owned_file}")
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"拥有清单读取失败：{path}：{exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("pets"), list):
        raise ValueError(f"拥有清单缺少 pets 列表：{path}")

    mdir = models_dir or DEFAULT_MODELS_DIR
    by_name, attr_by_sid = _load_index(index_path)
    unresolved: dict = {}
    missing: dict = {}
    placeholders: dict = {}
    owned_sids: set[str] = set()
    pet_count = 0
    for pet in data["pets"]:
        if not isinstance(pet, dict):
            continue
        pet_count += 1
        sid = _resolve_pet_sid(pet, by_name, attr_by_sid)
        if not sid:
            key = f"race:{pet.get('raceId')}:name:{pet.get('name')}"
            _group_add(unresolved, key, pet)
            continue
        owned_sids.add(sid)
        mpath = os.path.join(mdir, f"{sid}.json")
        if not os.path.isfile(mpath):
            _group_add(missing, sid, pet, sid)
            continue
        try:
            with open(mpath, "r", encoding="utf-8") as f:
                model = json.load(f)
        except (OSError, json.JSONDecodeError) as exc:
            _group_add(placeholders, sid, pet, sid)
            placeholders[sid]["reason"] = f"模型文件读取失败：{exc}"
            continue
        assumptions = model.get("model_assumptions") if isinstance(model, dict) else None
        if assumptions:
            _group_add(placeholders, sid, pet, sid)
            placeholders[sid]["reason"] = "模型含 model_assumptions 占位/近似项"
            placeholders[sid]["assumptions"] = list(assumptions)

    missing_list = sorted(missing.values(), key=lambda x: str(x.get("sid")))
    unresolved_list = sorted(unresolved.values(),
                             key=lambda x: (str(x.get("raceId")), x.get("name") or ""))
    placeholder_list = sorted(placeholders.values(), key=lambda x: str(x.get("sid")))
    complete = not missing_list and not unresolved_list and not placeholder_list
    total_gap = len(missing_list) + len(unresolved_list) + len(placeholder_list)
    if complete:
        message = (f"拥有精灵建模完整：{pet_count} 只实例 / {len(owned_sids)} 个模型 sid，"
                   f"均存在 sim/models 模型且无占位假设")
    else:
        message = (f"拥有精灵未全部建模完成，无法使用本地模拟：{pet_count} 只实例中 "
                   f"缺模型 {len(missing_list)} 只、无法解析 {len(unresolved_list)} 只、"
                   f"占位模型 {len(placeholder_list)} 只（共 {total_gap} 项）")
    return {
        "schema": "aoqi-owned-model-gate/1",
        "ownedFile": os.path.abspath(path),
        "modelsDir": os.path.abspath(mdir),
        "petCount": pet_count,
        "uniqueOwnedSids": len(owned_sids),
        "complete": complete,
        "missingModels": missing_list,
        "unresolved": unresolved_list,
        "placeholderModels": placeholder_list,
        "missingCount": len(missing_list),
        "unresolvedCount": len(unresolved_list),
        "placeholderCount": len(placeholder_list),
        "message": message,
    }


def format_report(result: dict, limit: int = 40) -> str:
    lines = [result.get("message") or "拥有精灵建模检查失败"]
    missing = result.get("missingModels") or []
    if missing:
        lines.append(f"缺少模型（sim/models/<sid>.json 不存在，{len(missing)} 只）：")
        for row in missing[:limit]:
            lines.append(f"  - sid={row.get('sid')} raceId={row.get('raceId')} {row.get('name')} ×{row.get('instances')}")
        if len(missing) > limit:
            lines.append(f"  ... 其余 {len(missing)-limit} 只见 JSON")
    unresolved = result.get("unresolved") or []
    if unresolved:
        lines.append(f"无法解析模型 sid（{len(unresolved)} 只）：")
        for row in unresolved[:limit]:
            lines.append(f"  - raceId={row.get('raceId')} {row.get('name')} ×{row.get('instances')}")
        if len(unresolved) > limit:
            lines.append(f"  ... 其余 {len(unresolved)-limit} 只见 JSON")
    placeholders = result.get("placeholderModels") or []
    if placeholders:
        lines.append(f"占位/近似模型（{len(placeholders)} 只）：")
        for row in placeholders[:limit]:
            lines.append(f"  - sid={row.get('sid')} {row.get('name')}：{row.get('reason')}")
    return "\n".join(lines)


def enforce_for_simulation(owned_path: str | None, *, models_dir: str | None = None,
                           out_path: str | None = None, quiet: bool = False) -> dict:
    """模拟入口统一调用；不完整时输出报告并抛出 SystemExit(2)。"""
    if not owned_path or not os.path.isfile(owned_path):
        # 显式离线夹具/纯关卡单测可以不带账号拥有清单；账号实际模拟通过
        # --owned-file 或仓库外默认 aoqi-owned.json 触发全量门禁。
        return {
            "schema": "aoqi-owned-model-gate/1",
            "ownedFile": None,
            "complete": None,
            "available": False,
            "message": "未提供账号拥有清单，跳过全量拥有精灵建模门禁（离线夹具模式）",
        }
    try:
        result = check_owned_models(owned_path, models_dir=models_dir)
    except ValueError as exc:
        if not quiet:
            print(str(exc), file=sys.stderr)
        raise SystemExit(2)
    if out_path:
        try:
            with open(out_path, "w", encoding="utf-8") as f:
                json.dump(result, f, ensure_ascii=False, indent=2)
                f.write("\n")
        except OSError:
            pass
    if not result["complete"]:
        if not quiet:
            print(format_report(result), file=sys.stderr)
            print("→ 拥有精灵未全部建模完成，已阻断本地模拟（solve/confirm 不可用）；"
                  "请补齐上述模型并重新运行模拟检查。", file=sys.stderr)
        raise SystemExit(2)
    return result


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="检查账号全部拥有精灵是否已建模完成")
    ap.add_argument("--owned-file", default=os.path.join(os.path.dirname(HERE), "aoqi-owned.json"))
    ap.add_argument("--models-dir", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    try:
        result = check_owned_models(args.owned_file, models_dir=args.models_dir)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
            f.write("\n")
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(format_report(result))
    return 0 if result["complete"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
