"""奥奇传说「下一步」只读汇总器。

把多个标准只读预览脚本输出的新鲜快照聚合为可执行下一步：
- `aoqi-activity.py`（schema `aoqi-activity/1`）
- `aoqi-daily.py`（schema `aoqi-daily/1`）
- `aoqi-vipgift.py`（schema `aoqi-vipgift/1`）
- `aoqi-urc.py --op info`（schema `aoqi-urc/1`）
- `aoqi-longtingxunli.py --op info`（schema `aoqi-longtingxunli/1`）
- `aoqi-lingchuwen.py --op info`（schema `aoqi-lingchuwen/1`）
- `aoqi-eternalbattlefield.py --op info`（schema `aoqi-eternalbattlefield/1`）
- `aoqi-eternalbattlefield-shop.py`（schema `aoqi-eternalbattlefield-shop/1`）

只使用 `--max-age-minutes`（有限正数）内的快照；过期、损坏、`ok` 非 true、内层
结构畸形或未提供的来源不产出下一步，内层结构畸形记入 `errorSources` 与 `warnings`。
永恒战场普通关卡若在尝试记录中已失败则不推荐该关卡，改列入 `blocked` 并保留伤害
占比与缺口；尝试记录损坏或任一记录条目格式无效时同样不推荐永恒战场关卡。
每条建议附带只读 `suggestedCommand`（不含任何写参数）。结果 JSON 只写仓库外。
"""

from __future__ import annotations

import datetime as dt
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from aoqi import write_utils as WRITE_UTILS  # noqa: E402
from aoqi.next_step import (  # noqa: E402,F401
    ACTIVITY_LABELS,
    DEFAULT_ATTEMPT_LEDGER,
    DEFAULT_OUT,
    EBF_SHOP_CURRENCY,
    REPO,
    SOURCE_SCHEMAS,
    SourceFormatError,
    _activity_command,
    _as_int,
    _collect_activity,
    _collect_daily,
    _collect_ebf_info,
    _collect_ebf_shop,
    _collect_lingchuwen,
    _collect_ltxl,
    _collect_urc,
    _collect_vipgift,
    _count_items,
    _doc_timestamp,
    _ledger_problem,
    _names_preview,
    _need_bool_field,
    _need_dict,
    _need_int_field,
    _need_list,
    _opt_bool_field,
    _opt_dict,
    _opt_int_field,
    _opt_list,
    build_parser,
    build_report,
    check_freshness,
    load_doc,
    load_exchange_policy,
    load_ledger,
    parse_time,
)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    wu = WRITE_UTILS
    try:
        out_path = wu.assert_outside_repo(args.out, label="结果 JSON", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    try:
        wu.validate_age_limit(args.max_age_minutes, allow_none=False, allow_zero=False,
                              label="--max-age-minutes")
    except ValueError:
        print("错误：--max-age-minutes 必须为有限正数", file=sys.stderr)
        return 2
    now = parse_time(args.now) if args.now else dt.datetime.now(dt.timezone.utc)
    if now is None:
        print("错误：--now 不是合法 ISO8601 时间", file=sys.stderr)
        return 2
    docs = {
        "activity": load_doc(args.activity),
        "daily": load_doc(args.daily),
        "vipgift": load_doc(args.vipgift),
        "urc": load_doc(args.urc),
        "ltxl": load_doc(args.ltxl),
        "lingchuwen": load_doc(args.lingchuwen),
        "ebf-info": load_doc(args.ebf_info),
        "ebf-shop": load_doc(args.ebf_shop),
    }
    report = build_report(docs, load_ledger(args.ebf_attempt_ledger), now, args.max_age_minutes)
    wu.atomic_write_json(out_path, report, indent=2)
    if report["nextSteps"]:
        print("下一步建议：")
        for i, step in enumerate(report["nextSteps"], 1):
            print(f"{i}. [{step['action']}] {step['title']}：{step['detail']}")
    else:
        print("当前没有基于新鲜只读快照验证的可执行下一步。")
    if report["staleSources"]:
        print("已忽略过期/无效来源：" + "、".join(report["staleSources"]), file=sys.stderr)
    if report["missingSources"]:
        print("未提供来源：" + "、".join(report["missingSources"]) + "（不作为可执行依据）", file=sys.stderr)
    for warning in report.get("warnings") or []:
        print(f"警告：{warning}", file=sys.stderr)
    for item in report["blocked"]:
        print(f"已阻断：{item['title']}；{item['reason']}（建议：{item['nextAction']}）", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
