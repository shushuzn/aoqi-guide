"""邮件/离线附件接口包装（MailBoxExtension）。

协议来源（H5 客户端 mailbox/MailBoxClient、MailBoxDataInstance、MailBoxPanel、ReadLetterPanel）：
- `62_2 {}`：读取全部邮件，回包 `al` 数组，条目字段：
  `li` 邮件 id、`sn` 发件人、`tt` 标题、`ct` 正文、`st` 时间、`rd` 是否已读、
  `gt` 是否已领取附件、`gf` 附件奖励串（`type:id:num#...`，`?` 后为已拥有奖励补偿，`_` 分隔补偿组）。
- `62_4 {li}`：标记单封邮件已读。
- `62_5 {li, ci}`：领取单封邮件附件；`ci` 为 AmountUpdateService 变更集 key。
- `62_6 {lis:"id1,id2", ci}`：批量领取附件，客户端单次最多 100 封；回包 `lis` 为实际领取的邮件 id 列表，
  `ra=false` 表示仅领取了未达物品上限的邮件；错误码 10 无可领奖励、11 不可再次一键领取、13/14/15 物品超上限、17 昵称卡超限；
  `$="1-1000"` 表示当天受限不可领取。
- `62_3 {lis:"id1,id2"}`：批量删除邮件，客户端单次最多 40 封；只允许已读且无未领取附件的邮件。

行为：
- 默认只读；任何写操作必须显式 `--apply --user-said <用户原话>`；
- `--op info`：只读列出邮件、附件明细与可领取/可删除统计；
- `--op claim`：只读预览或领取附件（默认全部可领取邮件，可用 `--mail-ids` 限定），
  写前重读并重新规划，分批 `62_6`，写后回读 `gt=true`；任选/未知状态/解析不出的附件直接阻断；失败即停不重试；
- `--op read`：标记已读（默认全部未读，可用 `--mail-ids` 限定），写后回读 `rd=true`；
- `--op delete`：删除已读且无未领取附件的邮件（默认全部可删，可用 `--mail-ids` 限定），写后回读邮件消失；
- 结果只写仓库外 JSON。
"""

from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


_repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)

from aoqi import (
    api_client,  # noqa: E402
    mail_cli,  # noqa: E402
)
from aoqi.mail import (  # noqa: E402,F401
    CLAIM_BATCH_MAX,
    CMD_CLAIM,
    CMD_CLAIM_MULTI,
    CMD_DELETE,
    CMD_LIST,
    CMD_READ,
    DEFAULT_OUT,
    DELETE_BATCH_MAX,
    MAIL_ERRORS,
    MAIL_EXT,
    _as_bool,
    _as_int,
    _chunks,
    _classify_response,
    _mail_by_id,
    _parse_id_list,
    _parse_token,
    _response_error,
    build_parser,
    build_read_js,
    build_xt_js,
    make_claim_plan,
    make_delete_plan,
    make_plan,
    make_read_plan,
    normalize_mail,
    normalize_mail_state,
    normalize_state,
    parse_gift,
    parse_mail_ids,
    summarize_state,
)

REPO = os.path.realpath(os.path.join(HERE, ".."))


def load_api_module():
    return api_client






def main(argv: list[str] | None = None) -> int:
    return mail_cli.main(argv, load_api=load_api_module)


if __name__ == "__main__":
    raise SystemExit(main())
