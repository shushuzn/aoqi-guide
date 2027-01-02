"""抓取并归档《奥奇传说》页游官网「精灵大全」的全部精灵图鉴。

用法：
    python3 scripts/archive_spirits.py              # 增量：只补新精灵 / 新页面，已有缓存直接复用
    python3 scripts/archive_spirits.py --refetch    # 忽略缓存，重抓列表、接口与全部图鉴页
    python3 scripts/archive_spirits.py --offline    # 只用缓存重建 docs/data，不访问网络

流程：
    1. 列表页 daquan_list.html → 解析全部精灵 id、名字与官方头图地址（roster.json / thumbs_src.json）
    2. 官方数值接口 getAll.jsonp → 职业 / 属性 / 神属性 / 极限战力 / 极限属性 / 上线时间
    3. 并发抓取 jingling/<id>.html 图鉴页到缓存 raw/
    4. 并发抓取官方列表头图（140×130 缩略图）到缓存 thumbs_raw/，转成 WebP 写入 docs/data/thumbs/<桶>/<id>.webp
    5. 解析两种页面模板（新版 tujianTable / 旧版文章页），合并官方数值与头图路径
    6. 写出 docs/data/spirits-index.json（索引）与 docs/data/spirits/<bucket>.json（分桶存档）

依赖：Python 3.9+、beautifulsoup4、lxml、Pillow（WebP）。仅使用标准库访问网络。
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
_repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _repo_root not in sys.path:
    sys.path.insert(0, _repo_root)

from aoqi import write_utils as WRITE_UTILS  # noqa: E402,F401
from aoqi.spirits_archive import (  # noqa: E402,F401
    API_URL,
    BUCKET_SIZE,
    CST,
    EXTRA_SCHEMA,
    INDEX_COLS,
    INDEX_SCHEMA,
    LIST_URL,
    PAGE_URL,
    ROSTER_SCHEMA,
    SPIRITS_INDEX,
    THUMB_DIR,
    THUMB_QUALITY,
    THUMB_SIZE,
    UA,
    _evo_key,
    _evolution_title_names,
    _load_spirits_index,
    _repo_root,
    api_extra_record,
    api_fields,
    build_archive,
    build_roster,
    build_thumbs,
    clean,
    ensure_file,
    era_of,
    evolution_aliases,
    evolution_path,
    fetch_bytes,
    fetch_thumbs,
    fix_img,
    load_api_list,
    norm_name,
    normalize_thumb_src,
    parse_article,
    parse_list_html,
    parse_page,
    parse_tujian,
    txt,
)


def main() -> int:
    ap = argparse.ArgumentParser(description='抓取并归档奥奇传说页游官网全部精灵图鉴')
    ap.add_argument('--repo', default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    help='仓库根目录（默认脚本的上一级目录）')
    ap.add_argument('--cache', default=None, help='缓存目录（默认 <repo>/.spirits-cache）')
    ap.add_argument('--workers', type=int, default=8, help='抓取图鉴页的并发数（默认 8）')
    ap.add_argument('--refetch', action='store_true', help='忽略已有缓存，重抓列表、接口、图鉴页与全部头图，并重新转 WebP')
    ap.add_argument('--offline', action='store_true', help='不访问网络，只用缓存重建 docs/data')
    ap.add_argument('--h5-data', default=None, help='H5 精灵字典补充数据（默认 docs/data/spirits-h5.json）')
    ap.add_argument('--date', default=None, help='索引 updatedAt 日期（YYYY-MM-DD，默认北京时间今天）')
    args = ap.parse_args()

    repo = os.path.abspath(args.repo)
    cache = os.path.abspath(args.cache or os.path.join(repo, '.spirits-cache'))
    raw_dir = os.path.join(cache, 'raw')
    os.makedirs(raw_dir, exist_ok=True)
    out_dir = os.path.join(repo, 'docs', 'data')
    h5_path = os.path.abspath(args.h5_data or os.path.join(out_dir, 'spirits-h5.json'))
    h5_items: dict = {}
    if os.path.exists(h5_path):
        try:
            with open(h5_path, encoding='utf-8') as fh:
                h5_items = json.load(fh).get('items') or {}
        except Exception as err:  # noqa: BLE001
            print(f'读取 H5 补充数据失败（忽略）：{h5_path}: {err}', file=sys.stderr)
    use_cache = not args.refetch

    list_path = os.path.join(cache, 'daquan_list.html')
    api_path = os.path.join(cache, 'getAll.jsonp')
    if args.offline:
        for path, label in ((list_path, '列表页'), (api_path, '数值接口')):
            if not os.path.exists(path):
                print(f'离线模式缺少{label}缓存：{path}', file=sys.stderr)
                return 1

    # 1) 列表
    if not args.offline:
        ensure_file(list_path, LIST_URL, use_cache, timeout=60)
    entries = parse_list_html(open(list_path, encoding='utf-8', errors='ignore').read())
    if not entries:
        print('解析精灵大全列表失败：没有找到任何 li.daquanItem 条目', file=sys.stderr)
        return 1
    roster, aliases = build_roster(entries)
    WRITE_UTILS.atomic_write_json(os.path.join(cache, 'roster.json'), roster, indent=0)
    thumbs_src: dict[str, str] = {}
    for eid, _name, src in entries:
        if src:
            thumbs_src[eid] = src  # 同一 id 多条时取最后一条（与主名规则一致）
    WRITE_UTILS.atomic_write_json(os.path.join(cache, 'thumbs_src.json'), thumbs_src, indent=None)
    print(f'[1/5] 精灵大全列表：{len(entries)} 条记录 → {len(roster)} 只精灵（别名 {len(aliases)} 条，头图地址 {len(thumbs_src)} 条）', flush=True)

    # 2) 官方数值接口
    if not args.offline:
        ensure_file(api_path, API_URL, use_cache, timeout=60)
    api_list = load_api_list(api_path)
    print(f'[2/5] 官方数值接口：{len(api_list)} 条', flush=True)

    # 3) 图鉴页
    ids = sorted(roster, key=int)
    todo = [i for i in ids if args.refetch or not os.path.exists(os.path.join(raw_dir, f'{i}.html'))]
    if args.offline:
        missing = todo
        if missing:
            print(f'离线模式缺少 {len(missing)} 个图鉴页缓存：{missing[:5]}…', file=sys.stderr)
            return 1
        todo = []
    print(f'[3/5] 图鉴页：共 {len(ids)} 只，待抓取 {len(todo)} 只（并发 {args.workers}）', flush=True)
    failed = []

    def grab(i: str):
        try:
            data = fetch_bytes(PAGE_URL.format(id=i), timeout=20)
            with open(os.path.join(raw_dir, f'{i}.html'), 'wb') as fh:
                fh.write(data)
            return i, True
        except Exception as err:  # noqa: BLE001
            print(f'  抓取失败 {i}: {err}', file=sys.stderr, flush=True)
            return i, False

    t0 = time.time()
    done = 0
    if todo:
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
            for i, ok in ex.map(grab, todo):
                done += 1
                if not ok:
                    failed.append(i)
                if done % 300 == 0:
                    print(f'  {done}/{len(todo)} 已完成，用时 {time.time() - t0:.0f}s', flush=True)
    print(f'  抓取结束：成功 {len(todo) - len(failed)}，失败 {len(failed)}，用时 {time.time() - t0:.1f}s', flush=True)
    if failed:
        print(f'有 {len(failed)} 页抓取失败，未重建数据；修复网络后重跑即可（已抓到的页面会复用）', file=sys.stderr)
        return 1

    # 4) 官方头图：raw 缓存（thumbs_raw/<id>.bin）→ docs/data/thumbs/<桶>/<id>.webp
    thumbs_raw_dir = os.path.join(cache, 'thumbs_raw')
    thumb_failed: list[str] = []
    if not args.offline:
        thumb_failed = fetch_thumbs(thumbs_raw_dir, thumbs_src, ids, args.refetch, args.workers)
        if thumb_failed:
            print(f'有 {len(thumb_failed)} 张头图抓取失败：{thumb_failed[:5]}…（其余照常构建，缺失的头图不写 thumb 字段）',
                  file=sys.stderr)
    else:
        missing_thumbs = [i for i in ids if not os.path.exists(os.path.join(thumbs_raw_dir, f'{i}.bin'))]
        if missing_thumbs:
            print(f'离线模式缺少 {len(missing_thumbs)} 张头图缓存：{missing_thumbs[:5]}…', file=sys.stderr)
    thumb_made = build_thumbs(thumbs_raw_dir, out_dir, ids, args.refetch)
    have_thumbs = sum(1 for i in ids if os.path.exists(os.path.join(out_dir, THUMB_DIR, str(int(i) // BUCKET_SIZE), f'{i}.webp')))
    print(f'[4/5] 官方头图：新转 WebP {thumb_made} 张，现有 {have_thumbs}/{len(ids)} 张', flush=True)

    # 5) 解析 + 合并 + 写出
    api_by_name: dict[str, dict] = {}
    for x in api_list:
        api_by_name.setdefault(norm_name(x.get('elfName', '')), x)

    records = []
    no_name = 0
    tujian_pages = 0
    for i in ids:
        raw = open(os.path.join(raw_dir, f'{i}.html'), encoding='utf-8', errors='ignore').read()
        rec = parse_page(raw, roster[i], i)
        h5 = h5_items.get(i) or {}
        if isinstance(h5, dict):
            if h5.get('obtain'):
                rec['obtain'] = list(h5['obtain'])
            if h5.get('evoPath'):
                rec['evoPath'] = list(h5['evoPath'])
                rec['evoSource'] = 'h5'
        if rec.get('evoPath') and not rec.get('evoSource'):
            rec['evoSource'] = 'title'
        if rec['template'] == 'tujian':
            tujian_pages += 1
        ax = api_by_name.get(norm_name(rec['listName'])) or api_by_name.get(norm_name(rec['name']))
        if ax:
            rec.update(api_fields(ax))
        merged_aliases = list(dict.fromkeys((aliases.get(i) or []) + (rec.get('aliases') or [])))
        if merged_aliases:
            rec['aliases'] = merged_aliases
        if not rec.get('name'):
            no_name += 1
        records.append(rec)

    updated_at = args.date or datetime.datetime.now(CST).strftime('%Y-%m-%d')
    summary = build_archive(records, api_list, out_dir, updated_at)
    print(f'[5/5] 写出完成：{summary["records"]} 条精灵（tujian 模板 {tujian_pages}），{summary["buckets"]} 个桶，'
          f'额外接口记录 {summary["extras"]} 条，命中数值 {summary["withStats"]} 条，带头图 {summary["withThumbs"]} 条，无名字 {no_name}', flush=True)
    print(f'输出目录：{out_dir}；索引 updatedAt={updated_at}')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
