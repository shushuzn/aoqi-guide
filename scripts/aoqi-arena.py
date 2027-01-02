"""经典/传奇竞技场（ArenaV3）标准接口包装。

协议（H5 `js/services/arenaservice.js`）：
- `16_24_A` 读取全局竞技场状态（`zao1` 经典竞技场、`zao2` 传奇竞技场）；
- `16_24_F {n:username, t:fieldIndex+1, p:rank}` 只读查看对手守阵；
- `16_24_E {p:目标排名, t:fieldIndex+1, i:是否系统养成, c:变化集ID, ci:变化集ID}`
  发起一次挑战；`c` 来自 `InteractHelper.getNewChangeSetId()`，`ci` 来自
  `ActUtil.getNewChangeSetId()`，响应携带 `br` 战报与 `z` 更新后的战区状态。

默认只读：`info` / `defend` / `fight` 预览；写操作必须显式
`--apply --user-said "<用户原话>"`，写前重读并检查次数/守阵/冷却，写后回读 `16_24_A`。
本脚本不修改阵型；结果 JSON 只写仓库外。
"""

from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)


_repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)

from aoqi import (
    api_client,  # noqa: E402
    arena_cli,  # noqa: E402
)
from aoqi.arena import (  # noqa: E402,F401
    CMD_CHALLENGE,
    CMD_DEFEND,
    CMD_INFO,
    DEFAULT_OUT,
    ERROR_TEXT,
    EXT,
    FIELDS,
    ONCE_PRIZES,
    _as_bool,
    _as_int,
    _assert_outside,
    _classify_write,
    _response_error,
    _wrap_resp,
    build_parser,
    build_xt_js,
    make_plan,
    normalize_defend,
    normalize_field,
    normalize_info,
    normalize_once_prizes,
    parse_fight_result,
    parse_player,
    parse_players,
    summarize_info,
)


def load_api_module():
    return api_client


def main(argv: list[str] | None = None) -> int:
    return arena_cli.main(argv, load_api=load_api_module)


if __name__ == "__main__":
    raise SystemExit(main())
