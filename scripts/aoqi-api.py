#!/usr/bin/env python3
# ruff: noqa: F403, F405
"""奥奇传说 H5 游戏接口统一包装：把 AQLib.ServiceContainer 下全部服务的公开方法、属性与事件常量化。

接口目录：docs/data/aqlib-api.json（由本脚本 --dump-catalog 从运行中的游戏页面生成）。
实时调用：默认经共享登录会话复用同一个常驻无头游戏页面（默认 http://127.0.0.1:9333，
          可用 --cdp 或 AOQI_CDP 覆盖）；若 CDP 不存在会自动调用 aoqi-session.py 启动
          保存在仓库外 .aoqi-login/profile 的持久化浏览器。--headless 也复用该共享会话，
          不再为单个脚本重复启动浏览器。

常用命令（在仓库根目录执行）：
  python3 scripts/aoqi-api.py list --filter Pet
  python3 scripts/aoqi-api.py list --methods --filter getMyPets
  python3 scripts/aoqi-api.py describe PetDataService getMyPets
  python3 scripts/aoqi-api.py events --filter PetData
  python3 scripts/aoqi-api.py call PetDataService.getMyPets 0 false --out /tmp/my-pets.json
  python3 scripts/aoqi-api.py call PetDataService.viewSinglePet 314092 --event view_single_pet
  python3 scripts/aoqi-api.py call PetWarehouseService.viewAllPetInWarehouse --callback
  python3 scripts/aoqi-api.py get FormationService.formationBattlePower
  python3 scripts/aoqi-api.py dump-catalog

Python 用法：
  import importlib.util
  spec = importlib.util.spec_from_file_location("aoqi_api", "scripts/aoqi-api.py")
  api = importlib.util.module_from_spec(spec); spec.loader.exec_module(api)
  with api.connect() as client:
      pets = client.PetDataService.getMyPets(0, False)["value"]
      cur = client.PetDataService.get("myPets")["value"]

约束：默认只做只读查询；会改变账号状态的方法（放生、转移、治疗、上阵、领取等）必须有用户明确指令才调用，
调用结果与账号面板写到仓库外，不要把具体数据写进版本库。
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from aoqi import api_client  # noqa: E402
from aoqi import write_utils as WRITE_UTILS  # noqa: E402
from aoqi.api_client import *  # noqa: E402,F401,F403
from aoqi.api_client import _load_headless_game_page  # noqa: E402,F401


def _load_scan_module():
    """复用 aoqi-scan.py 的账号凭据与会话换取函数（仅 --headless 模式需要）。"""
    spec = importlib.util.spec_from_file_location("aoqi_scan_for_api", os.path.join(HERE, "aoqi-scan.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load_session_module():
    path = os.path.join(HERE, "aoqi-session.py")
    spec = importlib.util.spec_from_file_location("aoqi_session_for_api", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


api_client.configure_runtime_loaders(
    scan_loader=lambda: _load_scan_module(),
    session_loader=lambda: _load_session_module(),
)


# ----- 命令行 -----

def _format_method(service: str, name: str, meta: dict) -> str:
    params = ", ".join(meta.get("params") or [])
    return f"{service}.{name}({params})"


def _emit(payload, args) -> None:
    text = json.dumps(payload, ensure_ascii=False, indent=None if getattr(args, "compact", False) else 2)
    out = getattr(args, "out", None)
    if out:
        try:
            out = WRITE_UTILS.assert_outside_repo(out, label="--out", repo_root=REPO)
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc
        WRITE_UTILS.atomic_write_text(out, text + "\n")
        print(out)
    else:
        print(text)


def _client_from_args(args) -> AQLibClient:
    return AQLibClient(getattr(args, "cdp", None), headless=getattr(args, "headless", False),
                       timeout_ms=getattr(args, "timeout", 10000), chromium=getattr(args, "chromium", None))


def cmd_list(args) -> int:
    cat = load_catalog(args.catalog)
    services = cat.get("services") or {}
    declared = set(cat.get("declared") or [])
    pattern = (args.filter or "").lower()
    if args.methods:
        rows = []
        for svc in sorted(set(services) | declared):
            entry = services.get(svc)
            if entry is None:
                continue
            for name, meta in (entry.get("methods") or {}).items():
                line = _format_method(svc, name, meta)
                if pattern and pattern not in line.lower():
                    continue
                rows.append((svc, name, meta, line))
        if args.json:
            _emit([{"service": s, "method": m, **meta} for s, m, meta, _ in rows], args)
            return 0
        for _, _, _, line in rows:
            print(line)
        return 0
    names = []
    for svc in sorted(set(services) | declared):
        if pattern and pattern not in svc.lower():
            continue
        names.append(svc)
    if args.json:
        _emit([{
            "name": n,
            "instantiated": n in services,
            "declared": n in declared,
            "methods": sorted(((services.get(n) or {}).get("methods") or {}).keys()),
        } for n in names], args)
        return 0
    for n in names:
        if n in services:
            print(n)
        else:
            print(f"{n}  (已声明, 未实例化)")
    return 0


def cmd_describe(args) -> int:
    cat = load_catalog(args.catalog)
    if args.member:
        info = catalog_describe(cat, args.service, args.member)
        if args.json:
            _emit(info, args)
        elif info["kind"] == "method":
            print(_format_method(args.service, info["name"], info))
        else:
            print(f"{args.service}.{info['name']}: {info['type']}")
        return 0
    svc = catalog_describe(cat, args.service)
    if args.json:
        _emit({"service": args.service, **svc}, args)
        return 0
    print(f"{args.service}")
    params = []
    for name, meta in (svc.get("methods") or {}).items():
        params.append(_format_method(args.service, name, meta))
    if params:
        print("  方法：")
        for line in params:
            print(f"    {line}")
    props = svc.get("properties") or {}
    if props:
        print("  属性：")
        for name, typ in props.items():
            print(f"    {args.service}.{name}: {typ}")
    return 0


def cmd_events(args) -> int:
    cat = load_catalog(args.catalog)
    events = catalog_events(cat, args.namespace, args.filter)
    if args.json:
        _emit(events, args)
        return 0
    for ns, consts in events.items():
        for name, value in consts.items():
            print(f"{ns}.{name} = {json.dumps(value, ensure_ascii=False)}")
    return 0


def cmd_call(args) -> int:
    service, method = parse_target(args.target)
    if args.json_args:
        try:
            values = json.loads(args.json_args)
        except Exception as exc:
            raise SystemExit(f"--json-args 不是合法 JSON：{exc}") from exc
        if not isinstance(values, list):
            raise SystemExit("--json-args 必须是 JSON 数组")
        if args.values:
            raise SystemExit("--json-args 与位置参数不能同时使用")
    else:
        values = [parse_cli_arg(v) for v in args.values]
    client = _client_from_args(args)
    with client:
        res = client.call(service, method, *values, callback=args.callback, callback_at=args.callback_at,
                          event=args.event, wait_for=args.wait, max_keys=args.max_keys, max_depth=args.max_depth,
                          include_private=args.include_private)
    _emit(res, args)
    return 0 if res.get("ok") else 2


def cmd_get(args) -> int:
    service, prop = parse_target(args.target)
    client = _client_from_args(args)
    with client:
        res = client.get(service, prop, max_keys=args.max_keys, max_depth=args.max_depth,
                         include_private=args.include_private)
    _emit(res, args)
    return 0 if res.get("ok") else 2


def cmd_eval(args) -> int:
    client = _client_from_args(args)
    with client:
        try:
            value = client.eval(args.js)
        except Exception as exc:
            _emit({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, args)
            return 2
    _emit({"ok": True, "value": value}, args)
    return 0


def cmd_dump_catalog(args) -> int:
    client = AQLibClient(getattr(args, "cdp", None), headless=getattr(args, "headless", False),
                         chromium=getattr(args, "chromium", None))
    with client:
        try:
            res = client.page.evaluate(CATALOG_JS)
        except Exception as exc:
            raise SystemExit(f"接口目录探测失败：{type(exc).__name__}: {exc}") from exc
    if not isinstance(res, dict) or res.get("error"):
        raise SystemExit(f"接口目录探测失败：{(res or {}).get('error') if isinstance(res, dict) else res}")
    cat = {
        "schema": CATALOG_SCHEMA,
        "generatedAt": now_utc(),
        "source": "live-h5",
        "url": res.get("url") or H5_URL,
        "declared": res.get("declared") or [],
        "services": res.get("services") or {},
        "events": res.get("events") or {},
    }
    out = os.path.abspath(args.out or CATALOG_FILE)
    WRITE_UTILS.atomic_write_json(out, cat, indent=1)
    n_methods = sum(len(s.get("methods") or {}) for s in cat["services"].values())
    n_props = sum(len(s.get("properties") or {}) for s in cat["services"].values())
    n_events = sum(len(v) for v in cat["events"].values())
    print(f"接口目录已写入：{out}")
    print(f"服务 {len(cat['services'])} 个（已声明 {len(cat['declared'])} 个），方法 {n_methods} 个，属性 {n_props} 个，"
          f"事件命名空间 {len(cat['events'])} 个（常量 {n_events} 个）")
    return 0


def _add_live_args(ap: argparse.ArgumentParser) -> None:
    ap.add_argument("--cdp", help=f"已登录浏览器的 CDP 地址（默认环境变量 AOQI_CDP 或 {DEFAULT_CDP}）")
    ap.add_argument("--headless", action="store_true",
                    help="复用共享登录会话（默认即 CDP；不存在时自动启动共享无头会话）")
    ap.add_argument("--chromium", help="配合 --headless 指定浏览器可执行文件（默认读取 AOQI_CHROMIUM 或系统 Chromium）")
    ap.add_argument("--out", help="把结果 JSON 写到指定文件（仓库外临时路径），stdout 只打印文件路径")
    ap.add_argument("--compact", action="store_true", help="紧凑 JSON 输出")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="奥奇传说 H5 接口统一包装")
    sub = ap.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list", help="离线列出接口目录中的服务/方法")
    p_list.add_argument("--filter", help="按名称子串过滤（不区分大小写）")
    p_list.add_argument("--methods", action="store_true", help="列出方法签名而不是服务名")
    p_list.add_argument("--json", action="store_true", help="输出 JSON")
    p_list.add_argument("--catalog", help=f"接口目录文件（默认 {CATALOG_FILE}）")
    p_list.add_argument("--out", help="结果写入文件")
    p_list.add_argument("--compact", action="store_true")
    p_list.set_defaults(func=cmd_list)

    p_desc = sub.add_parser("describe", help="离线查看服务或方法/属性说明")
    p_desc.add_argument("service")
    p_desc.add_argument("member", nargs="?")
    p_desc.add_argument("--json", action="store_true")
    p_desc.add_argument("--catalog")
    p_desc.add_argument("--out")
    p_desc.add_argument("--compact", action="store_true")
    p_desc.set_defaults(func=cmd_describe)

    p_ev = sub.add_parser("events", help="离线查询事件常量")
    p_ev.add_argument("--namespace", help="只查某个事件命名空间（如 PetDataEvent）")
    p_ev.add_argument("--filter", help="按命名空间/常量名/值子串过滤")
    p_ev.add_argument("--json", action="store_true")
    p_ev.add_argument("--catalog")
    p_ev.add_argument("--out")
    p_ev.add_argument("--compact", action="store_true")
    p_ev.set_defaults(func=cmd_events)

    p_call = sub.add_parser("call", help="实时调用服务方法")
    p_call.add_argument("target", help="Service.method")
    p_call.add_argument("values", nargs="*", help="按 JSON 字面量解析的参数（解析失败按字符串）")
    p_call.add_argument("--json-args", help="直接用 JSON 数组给全部参数")
    p_call.add_argument("--callback", action="store_true", help="向参数列表插入回调函数并等它被调用")
    p_call.add_argument("--callback-at", type=int, help="回调函数插入位置（默认追加到末尾）")
    p_call.add_argument("--event", help="调用期间监听服务事件，事件触发即返回")
    p_call.add_argument("--wait", choices=["return", "callback", "event", "any"], help="等待哪个信号结束")
    p_call.add_argument("--timeout", type=int, default=10000, help="超时毫秒数（默认 10000）")
    p_call.add_argument("--max-keys", type=int, help="序列化时对象/数组最多保留的键数（默认 500）")
    p_call.add_argument("--max-depth", type=int, help="序列化最大深度（默认 6）")
    p_call.add_argument("--include-private", action="store_true", help="同时输出实例的下划线内部字段")
    _add_live_args(p_call)
    p_call.set_defaults(func=cmd_call)

    p_get = sub.add_parser("get", help="实时读取服务属性")
    p_get.add_argument("target", help="Service.property")
    p_get.add_argument("--max-keys", type=int, help="序列化时对象/数组最多保留的键数（默认 500）")
    p_get.add_argument("--max-depth", type=int, help="序列化最大深度（默认 6）")
    p_get.add_argument("--include-private", action="store_true", help="同时输出实例的下划线内部字段")
    _add_live_args(p_get)
    p_get.set_defaults(func=cmd_get)

    p_eval = sub.add_parser("eval", help="在游戏页面执行一段 JS 表达式")
    p_eval.add_argument("js")
    _add_live_args(p_eval)
    p_eval.set_defaults(func=cmd_eval)

    p_dump = sub.add_parser("dump-catalog", help="从运行中的游戏页面重新生成接口目录")
    p_dump.add_argument("--out", help=f"输出文件（默认 {CATALOG_FILE}）")
    p_dump.add_argument("--cdp")
    p_dump.add_argument("--headless", action="store_true")
    p_dump.add_argument("--chromium")
    p_dump.set_defaults(func=cmd_dump_catalog)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except RuntimeError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
