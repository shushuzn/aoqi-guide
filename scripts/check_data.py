#!/usr/bin/env python3
"""校验仓库内 JSON 数据、静态站点引用与图鉴数据一致性。

用法::

    python3 scripts/check_data.py
"""
from __future__ import annotations

import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCAN_DIRS = ('docs/data', 'sim/models', 'sim/stages')
REF_RE = re.compile(r'''(?:href|src)\s*=\s*["']([^"']+)["']''', re.IGNORECASE)
SKILL_CONTRACT_CLAUSES = (
    '严格按授权范围改动',
    '只做只读核对并回答',
    '不得执行 `git revert`',
    '不得覆盖工作区已有改动',
    '账号操作门禁（点击前必做）',
    'scripts/aoqi-op-guard.py check',
    '不碰年费福利或其它活动',
    '截图只写“活动页”这种泛称时',
    '当前桌面优先',
    '不得改在虚拟桌面或另开浏览器重新登录操作',
    '自选奖励先核验再确认',
    'scripts/aoqi-op-guard.py check-exchange',
    'proposal.user_confirmation',
    '明确肯定确认',
    '禁止自动兑换、补兑、顺手兑换或批量兑换',
    'kind: select',
    'state_check',
    '用户明确确认前不得点击「选TA」「确定」「确认领取」',
    '最终点击的 surface 必须写具体选项名',
    '直接给出具体推荐选项及依据',
    '不得只列多个候选或把选择推回用户',
    '不逐页乱翻候选池',
    '不含源兽/元魂/星神等级',
    '不得用 `claim` / `nurture` 绕过',
    '不得写 `aoqi-owned.json`、`aoqi-actual-panels.json` 或攻略推荐 `rec` 充当实际核验来源',
    '先点「选TA」「确定」再补方案',
    '源兽状态只读接口采集',
    'scripts/aoqi-source-scan.py',
    '不得在账号背包存在有效配对时只出 6 人阵',
    '--summon-pair 召唤师模型sid:契约兽模型sid',
    '普通候选池口径仍排除未配对契约兽',
    'scripts/aoqi-source-pareto.py',
    '只查最新两个时代',
    '4→5',
    '剩余同名源兽升阶缺口',
    '不得把具体选择结论、账号数据或凭据写入仓库',
    '金币天赋为随机重随，可能降低当前天赋战力并持续消耗金币',
    '达到目标后立即停止',
    '禁止把 `docs/data/` 全量纳入 grep',
    '执行阻塞问题立即修复',
    '养成无需逐项点名',
    '按通关或培养需要自主执行',
    '必须立即做解除阻塞所需的最小修复',
    '不得停在报错等待用户另行确认',
    '关键节点才输出可见进展并继续推进',
    '单次只读查询、单次尝试、无变化的刷新、连续同类操作和常规中间步骤不是关键节点',
    '不得逐步播报或逐条发进度',
    '应合并到下一个关键节点一次性输出',
    '关键节点必须立即向用户发出可见的进展消息',
    '不得只在工具调用、日志或内部推理里继续执行而零输出',
    '进展汇报不是结案结论，不得只输出进展就停下',
    '输出后必须继续执行下一步可执行操作',
    '有冷却/等待窗口时等待到可执行时点后继续',
    '只有目标全部完成，或全部剩余路径已被外部条件、规则或用户明确确认门禁真正阻断时，才可输出最终结论并结束',
    '关键进展：',
    '无需等待用户另行确认或单独下达改进命令',
    '不得用 `aoqi-api.py eval`、临时脚本、手动协议调用或 GUI 点击绕过包装发送写请求',
    '同阵刷关默认至少 10 次',
    '挑战失败不得停止',
    '不得停止、不得结束任务或停在“已进入本地模拟”',
    '不得等待用户再次下达“继续挑战”',
    '直到小关通关',
    '遇到缺模型时不得停止',
    '必须按官方技能原文逐只整段补充建模',
    '缺面板时补齐/刷新面板',
    'scripts/aoqi-lineup-audit.py',
    '不得凭名称子串、OCR 或印象断言',
    '仓库已拥有需取回',
    '目标进化前置只从官方 `pet-evo-config.json` 的 `requiredRaces` 读取',
    '攻略阵容里的精灵不得当作目标前置',
    '已验证结论不得重复验证',
    '不得原样重试或重复验证',
    '命中已排除路径必须直接换方案',
    '新确认的通用硬约束必须立即落入全局写前校验',
    '仓库外尝试台账',
    '领取内容必须逐项写具体奖励',
    '自选奖励必须列全所有可选分支',
    '随机奖励必须列全奖池物品或明确逐项为随机',
    '禁止用“礼包 / 自选礼包 / 通用养成 / 以弹窗为准 / 等”等笼统名称代替具体内容',
    '写“以领取弹窗为准”按违规处理',
    '领取内容禁止笼统命名',
)


def iter_json_files():
    for rel in SCAN_DIRS:
        base = os.path.join(ROOT, rel)
        if not os.path.isdir(base):
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames.sort()
            for name in sorted(filenames):
                if name.endswith('.json'):
                    yield os.path.join(dirpath, name)


def check_json_files() -> int:
    failed = 0
    for path in iter_json_files():
        try:
            with open(path, 'r', encoding='utf-8') as fh:
                json.load(fh)
        except Exception as exc:
            failed += 1
            print(f'JSON 校验失败：{os.path.relpath(path, ROOT)}：{exc}')
    return failed


def load_json(rel: str):
    with open(os.path.join(ROOT, rel), 'r', encoding='utf-8') as fh:
        return json.load(fh)


def check_site_data() -> int:
    """核对索引、分桶、头图与派生指纹/补丁数据的引用关系。"""
    failed = 0
    index_path = os.path.join(ROOT, 'docs', 'data', 'spirits-index.json')
    if not os.path.exists(index_path):
        return 0

    idx = load_json('docs/data/spirits-index.json')
    rows = idx.get('rows') or []
    bucket_size = int(idx.get('bucketSize') or 2500)
    if 'count' in idx and idx['count'] != len(rows):
        print(f"索引计数不一致：count={idx['count']}，rows={len(rows)}")
        failed += 1

    index_ids = [str(row[0]) for row in rows]
    if len(set(index_ids)) != len(index_ids):
        print('索引存在重复精灵 id')
        failed += 1
    index_id_set = set(index_ids)

    buckets = {}
    for path in sorted(glob.glob(os.path.join(ROOT, 'docs', 'data', 'spirits', '*.json'))):
        if os.path.basename(path) == 'api-extra.json':
            continue
        data = load_json(os.path.relpath(path, ROOT))
        bucket_id = str(data.get('bucket'))
        if bucket_id in buckets:
            print(f'分桶重复：{bucket_id}')
            failed += 1
        buckets[bucket_id] = data.get('items') or []

    bucket_ids = set()
    for sid in index_ids:
        bucket_id = str(int(sid) // bucket_size)
        bucket = buckets.get(bucket_id)
        if bucket is None:
            print(f'缺少分桶文件：{sid} -> {bucket_id}.json')
            failed += 1
            continue
        item = next((it for it in bucket if str(it.get('id')) == sid), None)
        if item is None:
            print(f'分桶内缺少索引精灵：{sid}')
            failed += 1
            continue
        thumb = item.get('thumb')
        if not thumb or not os.path.exists(os.path.join(ROOT, 'docs', 'data', thumb)):
            print(f'缺少精灵头图：{sid} -> {thumb!r}')
            failed += 1

    for bucket_id, items in buckets.items():
        for item in items:
            bucket_ids.add(str(item.get('id')))
    extras = bucket_ids - index_id_set
    if extras:
        print(f'分桶存在索引外精灵：{sorted(extras)[:10]}')
        failed += 1

    extra_path = os.path.join(ROOT, 'docs', 'data', 'spirits-h5-extra.json')
    if os.path.exists(extra_path):
        extra = load_json('docs/data/spirits-h5-extra.json')
        if not isinstance(extra, dict) or extra.get('schema') != 'aoqi-spirits-h5-extra/1' \
                or not isinstance(extra.get('rows'), list):
            print('图鉴补充表结构非法：docs/data/spirits-h5-extra.json')
            failed += 1
        else:
            extra_ids = set()
            for i, row in enumerate(extra['rows']):
                if not isinstance(row, list) or len(row) < 4 or not str(row[0]).strip() \
                        or not str(row[1]).strip():
                    print(f'图鉴补充表第 {i} 行格式非法')
                    failed += 1
                    continue
                sid = str(row[0])
                if sid in extra_ids:
                    print(f'图鉴补充表存在重复 sid：{sid}')
                    failed += 1
                extra_ids.add(sid)
                if sid in index_id_set:
                    print(f'图鉴补充表与索引 sid 重复：{sid}')
                    failed += 1

    avatars_path = os.path.join(ROOT, 'docs', 'data', 'spirits-avatars.json')
    if os.path.exists(avatars_path):
        avatars = load_json('docs/data/spirits-avatars.json')
        av_ids = {str(it.get('id')) for it in avatars.get('items') or []}
        missing = sorted(av_ids - index_id_set)
        if missing:
            print(f'头像指纹库含索引外精灵：{missing[:10]}')
            failed += 1

    h5_path = os.path.join(ROOT, 'docs', 'data', 'spirits-h5.json')
    if os.path.exists(h5_path):
        h5 = load_json('docs/data/spirits-h5.json')
        missing = sorted(set(h5.get('items') or {}) - index_id_set)
        if missing:
            print(f'H5 补充数据含索引外精灵：{missing[:10]}')
            failed += 1

    for html_path in sorted(glob.glob(os.path.join(ROOT, 'docs', '*.html'))):
        with open(html_path, 'r', encoding='utf-8') as fh:
            text = fh.read()
        for ref in REF_RE.findall(text):
            if ref.startswith(('http://', 'https://', '//', 'mailto:', 'javascript:', 'data:', '#')):
                continue
            target = ref.split('#', 1)[0].split('?', 1)[0]
            if not target:
                continue
            resolved = os.path.normpath(os.path.join(ROOT, 'docs', target))
            if not os.path.exists(resolved):
                print(f'HTML 本地引用缺失：{os.path.relpath(html_path, ROOT)} -> {ref}')
                failed += 1

    return failed


FORBIDDEN_NOTE_PHRASES = (
    '按当前游戏技能描述更新',
    '按当前技能描述更新',
    '本次优化了相关逻辑',
)
TEXT_NEGATIONS = ('禁止', '不得', '严禁', '不要')
TEXT_SCAN_SKIP_DIRS = {'.git', '.pytest_cache', '.ruff_cache', '__pycache__'}


def iter_text_hygiene_files(base: str):
    """遍历全部 Markdown 文档、模型/关卡 JSON 与 Markdown 说明。"""
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = sorted(d for d in dirnames if d not in TEXT_SCAN_SKIP_DIRS)
        for name in sorted(filenames):
            if not name.endswith(('.md', '.json')):
                continue
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, base).replace(os.sep, '/')
            if name.endswith('.md') or name.endswith('.json') and rel.startswith(('sim/models/', 'sim/stages/')):
                yield path, rel


def text_hygiene_violations(base: str = ROOT) -> list[str]:
    """检查文档与模型 notes 中的无信息过程套话；带禁止/不得等否定语气的条款不报错。"""
    violations: list[str] = []
    for path, rel in iter_text_hygiene_files(base):
        try:
            with open(path, 'r', encoding='utf-8') as fh:
                lines = fh.read().splitlines()
        except (OSError, UnicodeDecodeError):
            continue
        for lineno, line in enumerate(lines, 1):
            for phrase in FORBIDDEN_NOTE_PHRASES:
                if phrase not in line:
                    continue
                if any(neg in line for neg in TEXT_NEGATIONS):
                    continue
                violations.append(f'文本含过程套话：{rel}:{lineno}：{phrase}')
    return violations


def check_text_hygiene() -> int:
    """禁止在文档、模型 notes 与 stage 中写入无信息过程措辞。"""
    violations = text_hygiene_violations(ROOT)
    for item in violations:
        print(item)
    return len(violations)


def check_skill_contract() -> int:
    """确认技能文档与拆分后的参考文档保留了账号操作门禁与禁止探索式入口的关键条款。"""
    paths = [os.path.join(ROOT, 'skills', 'aoqi-guide', 'SKILL.md')]
    ref_dir = os.path.join(ROOT, 'skills', 'aoqi-guide', 'references')
    if os.path.isdir(ref_dir):
        paths.extend(sorted(
            os.path.join(ref_dir, name) for name in os.listdir(ref_dir)
            if name.endswith('.md')
        ))
    for path in paths:
        if not os.path.exists(path):
            print('缺少技能文件：' + os.path.relpath(path, ROOT))
            return 1
    text = '\n'.join(open(path, 'r', encoding='utf-8').read() for path in paths)
    missing = [clause for clause in SKILL_CONTRACT_CLAUSES if clause not in text]
    if missing:
        for clause in missing:
            print(f'技能缺少账号操作硬约束：{clause}')
        return len(missing)
    return 0


def main() -> int:
    json_failed = check_json_files()
    site_failed = check_site_data()
    skill_failed = check_skill_contract()
    text_failed = check_text_hygiene()
    checked = sum(1 for _ in iter_json_files())
    if json_failed or site_failed or skill_failed or text_failed:
        print(
            f'校验失败：JSON 错误 {json_failed} 处，站点数据/引用错误 {site_failed} 处，'
            f'技能门禁缺失 {skill_failed} 处，文本规范违规 {text_failed} 处'
        )
        return 1
    print(f'JSON 与站点数据校验通过（{checked} 个 JSON 文件），技能契约与文本规范校验通过')
    return 0


if __name__ == '__main__':
    sys.exit(main())