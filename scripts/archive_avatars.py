#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用 BWiki 的精灵半身像生成「截图识精灵」用的头像指纹库 docs/data/spirits-avatars.json。

背景：游戏里布阵界面 / 仓库 / 奖励头像用的是「半身像」方形裁切，和官网精灵大全的
140×130 头图不是同一张图。官网没有公开这套方形头像素材，BWiki（wiki.biligame.com/aoqi）
收录了约 1400 张精灵半身像（与游戏内头像同一张画），本脚本把它们做成指纹供前端比对。

流程：
    1. 读 docs/data/spirits-index.json，取每只精灵的 id 与名字（去掉 [灵初] 等时代前缀）
    2. BWiki API 搜索文件命名空间里名字带「半身」的图片，按名字对应到精灵 id
    3. 取每张半身像 300px 宽缩略图地址并下载到缓存 .avatars-cache/raw/<id>.bin
    4. 对每张半身像按固定网格裁 6 个「头像候选方框」（缩放 0.85 / 0.93 + 少量偏移），
       再取方框中心 72%、缩到 8×8 RGB 作为指纹（6 × 8×8×3 = 1152 字节，base64 存 JSON）
    5. 写出 docs/data/spirits-avatars.json，供 docs/scan.html 在浏览器里比对

用法：
    python3 scripts/archive_avatars.py            # 增量：缺什么补什么
    python3 scripts/archive_avatars.py --refetch  # 忽略缓存，全部重抓重算
    python3 scripts/archive_avatars.py --offline  # 不访问网络，只用缓存重建 JSON

依赖：Python 3.9+、Pillow。网络只用标准库 urllib。
"""
from __future__ import annotations

import argparse
import base64
import concurrent.futures
import datetime
import importlib.util
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

from PIL import Image


def _load_write_utils():
    spec = importlib.util.spec_from_file_location(
        "aoqi_write_utils_for_archive_avatars",
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "aoqi-write-utils.py"),
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


WRITE_UTILS = _load_write_utils()

API = 'https://wiki.biligame.com/aoqi/api.php'
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'
CST = datetime.timezone(datetime.timedelta(hours=8))
SCHEMA = 'aoqi-spirits-avatars/1'

VEC_N = 8            # 指纹网格边长（8×8 RGB）
INNER = 0.72         # 取裁剪框中心 72%（避开游戏头像四角上的属性图标 / 皮 / 灵 徽标）
CROPS = [            # (缩放, x 偏移, y 偏移)：以半身图宽度为 1，候选头像方框
    (0.85, 0.08, 0.06),
    (0.85, 0.08, 0.00),
    (0.93, 0.00, 0.09),
    (0.93, 0.00, 0.00),
    (0.93, 0.08, 0.03),
    (0.93, 0.04, 0.03),
]


def strip_era(name: str) -> str:
    """去掉名字开头的 [灵初] / [神运] 这类时代前缀。"""
    return re.sub(r'^\[[^\]]+\]', '', (name or '').strip()).strip()


def load_index(repo: str) -> list[list]:
    p = os.path.join(repo, 'docs', 'data', 'spirits-index.json')
    with open(p, encoding='utf-8') as fh:
        return json.load(fh)['rows']


def api_json(params: dict, retries: int = 5, timeout: int = 40) -> dict:
    """BWiki 对短时间内的连续请求会回 HTTP 567（限流），失败后放慢节奏重试。"""
    url = API + '?' + urllib.parse.urlencode(params)
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode('utf-8', 'ignore'))
        except Exception as err:  # noqa: BLE001
            last = err
            time.sleep(2.0 + 2.0 * attempt)
    raise RuntimeError(f'bwiki api failed: {last}')


def fetch_bwiki_titles() -> list[str]:
    """BWiki 文件命名空间里所有名字带「半身」的文件标题（约 1400 个）。"""
    titles: list[str] = []
    off = 0
    while True:
        d = api_json({'action': 'query', 'list': 'search', 'srnamespace': '6', 'srsearch': '半身',
                      'srlimit': '500', 'sroffset': str(off), 'format': 'json'})
        hits = d.get('query', {}).get('search', [])
        titles.extend(h['title'] for h in hits)
        total = d.get('query', {}).get('searchinfo', {}).get('totalhits', 0)
        off += 500
        if off >= total or not hits:
            break
        time.sleep(0.2)
    return list(dict.fromkeys(titles))


def fetch_thumb_urls(titles: list[str], known: dict[str, dict]) -> dict[str, dict]:
    """批量查 imageinfo 拿 300px 宽缩略图地址（每批 40 个标题）。"""
    todo = [t for t in titles if t not in known]
    for i in range(0, len(todo), 40):
        batch = todo[i:i + 40]
        d = api_json({'action': 'query', 'titles': '|'.join(batch), 'prop': 'imageinfo',
                      'iiprop': 'url|size', 'iiurlwidth': '300', 'format': 'json'})
        for p in d.get('query', {}).get('pages', {}).values():
            ii = (p.get('imageinfo') or [{}])[0]
            if ii.get('thumburl'):
                known[p['title']] = {'thumb': ii['thumburl'], 'w': ii.get('width'), 'h': ii.get('height')}
        time.sleep(0.15)
    return known


def download_raw(raw_dir: str, id_by_title: dict[str, str], thumbs: dict[str, dict],
                 refetch: bool, workers: int) -> list[str]:
    os.makedirs(raw_dir, exist_ok=True)
    todo = []
    for title, eid in id_by_title.items():
        dst = os.path.join(raw_dir, f'{eid}.bin')
        if refetch or not (os.path.exists(dst) and os.path.getsize(dst) > 2000):
            todo.append((title, eid))
    print(f'  半身像：匹配 {len(id_by_title)} 只，待下载 {len(todo)} 张（并发 {workers}）', flush=True)
    failed: list[str] = []
    if not todo:
        return failed

    def dl(item):
        title, eid = item
        url = (thumbs.get(title) or {}).get('thumb')
        if not url:
            return eid, False
        dst = os.path.join(raw_dir, f'{eid}.bin')
        try:
            for attempt in range(3):
                try:
                    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Referer': 'https://wiki.biligame.com/'})
                    with urllib.request.urlopen(req, timeout=30) as r:
                        data = r.read()
                    if len(data) < 1000:
                        raise IOError(f'too small {len(data)}')
                    tmp = dst + '.tmp'
                    with open(tmp, 'wb') as fh:
                        fh.write(data)
                    os.replace(tmp, dst)
                    return eid, True
                except Exception:  # noqa: BLE001
                    time.sleep(1.0 * (attempt + 1))
            return eid, False
        except Exception:  # noqa: BLE001
            return eid, False

    t0 = time.time()
    done = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        for eid, ok in ex.map(dl, todo):
            done += 1
            if not ok:
                failed.append(eid)
            if done % 200 == 0:
                print(f'  {done}/{len(todo)} 已下载，用时 {time.time() - t0:.0f}s', flush=True)
    print(f'  下载结束：成功 {len(todo) - len(failed)}，失败 {len(failed)}，用时 {time.time() - t0:.1f}s', flush=True)
    return failed


def crop_vec(im: Image.Image, sf: float, xf: float, yf: float) -> bytes:
    """按候选方框裁出头像 → 取中心 72% → 缩到 8×8 → RGB 字节（8×8×3）。"""
    W, H = im.size
    s = int(W * sf)
    x0 = int(min(W - s, W * xf))
    y0 = int(min(H - s, W * yf))
    box = im.crop((x0, y0, x0 + s, y0 + s))
    c = int(s * INNER)
    off = (s - c) // 2
    small = box.crop((off, off, off + c, off + c)).resize((VEC_N, VEC_N), Image.BOX)
    return small.convert('RGB').tobytes()


def fingerprint(path: str) -> str | None:
    try:
        with Image.open(path) as im:
            im = im.convert('RGB')
            if im.size[0] < 60 or im.size[1] < 60:
                return None
            buf = b''.join(crop_vec(im, sf, xf, yf) for sf, xf, yf in CROPS)
        return base64.b64encode(buf).decode('ascii')
    except Exception as err:  # noqa: BLE001
        print(f'  指纹计算失败 {path}: {err}', file=sys.stderr, flush=True)
        return None


def main() -> int:
    ap = argparse.ArgumentParser(description='用 BWiki 精灵半身像生成截图识精灵头像指纹库')
    ap.add_argument('--repo', default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    ap.add_argument('--cache', default=None, help='缓存目录（默认 <repo>/.avatars-cache）')
    ap.add_argument('--workers', type=int, default=8)
    ap.add_argument('--refetch', action='store_true', help='忽略缓存，重抓标题、缩略图地址与图片并重算指纹')
    ap.add_argument('--offline', action='store_true', help='不访问网络，只用缓存重建 JSON')
    ap.add_argument('--date', default=None, help='updatedAt 日期（YYYY-MM-DD，默认北京时间今天）')
    args = ap.parse_args()

    repo = os.path.abspath(args.repo)
    cache = os.path.abspath(args.cache or os.path.join(repo, '.avatars-cache'))
    os.makedirs(cache, exist_ok=True)
    raw_dir = os.path.join(cache, 'raw')
    titles_path = os.path.join(cache, 'titles.json')
    thumbs_path = os.path.join(cache, 'thumbs.json')

    rows = load_index(repo)
    name_to_id: dict[str, str] = {}
    id_to_name: dict[str, str] = {}
    for r in rows:
        eid, name = str(r[0]), r[1]
        id_to_name[eid] = name
        name_to_id.setdefault(strip_era(name), eid)
        for alias in (r[8] or '').split('|'):
            if alias.strip():
                name_to_id.setdefault(strip_era(alias), eid)

    # 1) BWiki 文件标题
    if args.offline:
        if not os.path.exists(titles_path):
            print(f'离线模式缺少标题缓存：{titles_path}', file=sys.stderr)
            return 1
        titles = json.load(open(titles_path, encoding='utf-8'))
    elif args.refetch or not os.path.exists(titles_path):
        titles = fetch_bwiki_titles()
        WRITE_UTILS.atomic_write_json(titles_path, titles, indent=None)
    else:
        titles = json.load(open(titles_path, encoding='utf-8'))
    print(f'[1/4] BWiki「半身」文件：{len(titles)} 个', flush=True)

    # 2) 标题 → 精灵 id
    id_by_title: dict[str, str] = {}
    seen: set[str] = set()
    for t in titles:
        m = re.match(r'^文件:(.+)半身(\d*)\.(?:png|jpe?g)$', t.strip())
        if not m:
            continue
        base = m.group(1).strip()
        eid = name_to_id.get(base) or name_to_id.get(strip_era(base))
        if eid and eid not in seen and not m.group(2):
            id_by_title[t] = eid
            seen.add(eid)
    print(f'[2/4] 名字对上精灵图鉴的：{len(id_by_title)} / {len(titles)}', flush=True)

    # 3) 缩略图地址 + 下载
    thumbs: dict[str, dict] = {}
    if os.path.exists(thumbs_path):
        thumbs = json.load(open(thumbs_path, encoding='utf-8'))
    if not args.offline:
        thumbs = fetch_thumb_urls(list(id_by_title), thumbs)
        WRITE_UTILS.atomic_write_json(thumbs_path, thumbs, indent=None)
    failed = [] if args.offline else download_raw(raw_dir, id_by_title, thumbs, args.refetch, args.workers)
    print(f'[3/4] 半身像缓存：{len(id_by_title) - len(failed)} 张可用', flush=True)

    # 4) 指纹
    items = []
    for title, eid in id_by_title.items():
        p = os.path.join(raw_dir, f'{eid}.bin')
        if not os.path.exists(p):
            continue
        fp = fingerprint(p)
        if fp:
            items.append({'id': int(eid), 'fp': fp})
    items.sort(key=lambda x: -x['id'])

    updated_at = args.date or datetime.datetime.now(CST).strftime('%Y-%m-%d')
    out = {
        'schema': SCHEMA,
        'title': '奥奇传说页游 精灵头像指纹（截图识精灵）',
        'source': 'BWiki 奥奇传说 精灵半身像 https://wiki.biligame.com/aoqi （版权归百田 / 奥奇传说所有）',
        'updatedAt': updated_at,
        'count': len(items),
        'n': VEC_N,
        'inner': INNER,
        'crops': [[sf, xf, yf] for sf, xf, yf in CROPS],
        'vecBytes': VEC_N * VEC_N * 3,
        'items': items,
    }
    out_dir = os.path.join(repo, 'docs', 'data')
    out_path = os.path.join(out_dir, 'spirits-avatars.json')
    WRITE_UTILS.atomic_write_json(out_path, out, indent=None, separators=(',', ':'))
    print(f'[4/4] 写出 {out_path}：{len(items)} 只精灵头像指纹，{os.path.getsize(out_path) / 1024 / 1024:.2f} MB，updatedAt={updated_at}', flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())