#!/usr/bin/env python3
# -*- coding: utf-8 -*-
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
import collections
import concurrent.futures
import datetime
import html
import importlib.util
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from bs4 import BeautifulSoup
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_archive_spirits", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()

def _load_spirits_index():
    path = os.path.join(HERE, "aoqi-spirits-index.py")
    spec = importlib.util.spec_from_file_location("aoqi_spirits_index_for_archive_spirits", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


SPIRITS_INDEX = _load_spirits_index()


LIST_URL = 'http://aoqi.100bt.com/jingling/daquan_list.html'
PAGE_URL = 'http://aoqi.100bt.com/jingling/{id}.html'
API_URL = 'http://service.100bt.com/aoqielf/getAll.jsonp'
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'
BUCKET_SIZE = 2500
CST = datetime.timezone(datetime.timedelta(hours=8))
THUMB_SIZE = '140x130'      # 官网列表头图规格（imageMogr2/thumbnail/140x130!）
THUMB_QUALITY = 80          # WebP 质量
THUMB_DIR = 'thumbs'

ROSTER_SCHEMA = 'aoqi-spirits-roster/1'
INDEX_SCHEMA = 'aoqi-spirits-index/1'
EXTRA_SCHEMA = 'aoqi-spirits-extra/1'
INDEX_COLS = ['id', 'name', 'era', 'attr', 'godAttr', 'role', 'power', 'release', 'aliases']


# --------------------------------------------------------------------------
# 网络
# --------------------------------------------------------------------------

def fetch_bytes(url: str, timeout: int = 20, retries: int = 3) -> bytes:
    last_err = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = resp.read()
            if len(data) < 500:
                raise IOError(f'response too small: {len(data)} bytes')
            return data
        except urllib.error.HTTPError as err:
            last_err = err
            if err.code == 404:
                break
            time.sleep(0.5 * (attempt + 1))
        except Exception as err:  # noqa: BLE001 - 网络异常重试
            last_err = err
            time.sleep(0.5 * (attempt + 1))
    raise RuntimeError(f'fetch failed: {url}: {last_err}')


def ensure_file(path: str, url: str, use_cache: bool, timeout: int = 30) -> None:
    if use_cache and os.path.exists(path) and os.path.getsize(path) > 500:
        return
    data = fetch_bytes(url, timeout=timeout)
    tmp = path + '.tmp'
    with open(tmp, 'wb') as fh:
        fh.write(data)
    os.replace(tmp, path)


# --------------------------------------------------------------------------
# 官方头图（列表页 140×130 缩略图）
# --------------------------------------------------------------------------

def fetch_thumbs(raw_dir: str, thumbs_src: dict[str, str], ids: list[str], refetch: bool, workers: int) -> list[str]:
    """并发抓取官方列表头图到 raw 缓存（<id>.bin 原图字节，跳过已存在的）。"""
    os.makedirs(raw_dir, exist_ok=True)
    todo = [i for i in ids
            if refetch or not (os.path.exists(os.path.join(raw_dir, f'{i}.bin'))
                               and os.path.getsize(os.path.join(raw_dir, f'{i}.bin')) > 500)]
    print(f'  头图：共 {len(ids)} 张，待抓取 {len(todo)} 张（并发 {workers}）', flush=True)
    failed: list[str] = []
    if not todo:
        return failed

    def grab(i: str):
        url = thumbs_src.get(i, '')
        if not url:
            return i, False
        try:
            data = fetch_bytes(url, timeout=25)
            tmp = os.path.join(raw_dir, f'{i}.bin.tmp')
            with open(tmp, 'wb') as fh:
                fh.write(data)
            os.replace(tmp, os.path.join(raw_dir, f'{i}.bin'))
            return i, True
        except Exception as err:  # noqa: BLE001
            print(f'  头图抓取失败 {i}: {err}', file=sys.stderr, flush=True)
            return i, False

    t0 = time.time()
    done = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        for i, ok in ex.map(grab, todo):
            done += 1
            if not ok:
                failed.append(i)
            if done % 400 == 0:
                print(f'  {done}/{len(todo)} 已完成，用时 {time.time() - t0:.0f}s', flush=True)
    print(f'  头图抓取结束：成功 {len(todo) - len(failed)}，失败 {len(failed)}，用时 {time.time() - t0:.1f}s', flush=True)
    return failed


def build_thumbs(raw_dir: str, out_dir: str, ids: list[str], refetch: bool) -> int:
    """把 raw 缓存里的官方头图转成 WebP，写到 docs/data/thumbs/<桶>/<id>.webp，返回新写入数量。"""
    made = 0
    for i in ids:
        raw = os.path.join(raw_dir, f'{i}.bin')
        if not os.path.exists(raw):
            continue
        dst = os.path.join(out_dir, THUMB_DIR, str(int(i) // BUCKET_SIZE), f'{i}.webp')
        if not refetch and os.path.exists(dst) and os.path.getmtime(dst) >= os.path.getmtime(raw):
            continue
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        try:
            with Image.open(raw) as im:
                if im.mode not in ('RGB', 'RGBA'):
                    im = im.convert('RGBA')
                im.save(dst, 'WEBP', quality=THUMB_QUALITY, method=4)
            made += 1
        except Exception as err:  # noqa: BLE001
            print(f'  头图转换失败 {i}: {err}', file=sys.stderr, flush=True)
    return made


# --------------------------------------------------------------------------
# 1. 精灵大全列表
# --------------------------------------------------------------------------

def normalize_thumb_src(dsrc: str) -> str:
    """把列表页 img 的懒加载地址（可能包着 getImg/force?src=…）归一成官方头图 URL。

    官网列表 img 的 src 是 loading28.gif 占位，真实图片在 dsrc：新版是
    img0.100bt.com/dynamic/getImg/force?width=140&height=130&src=<立绘 URL>，
    老精灵直接是 CDN 地址。取 src 参数、http→https，并统一挂上 140×130 缩略参数。
    """
    u = (dsrc or '').strip()
    if not u or 'loading28.gif' in u:
        return ''
    if 'getImg' in u:
        q = urllib.parse.parse_qs(urllib.parse.urlparse(u).query)
        u = (q.get('src') or [''])[0].strip()
        if not u:
            return ''
    u = re.sub(r'^http://', 'https://', u)
    if '?' not in u:
        u += f'?imageMogr2/thumbnail/{THUMB_SIZE}!'
    return u


def parse_list_html(text: str) -> list[tuple[str, str, str]]:
    """返回列表页顺序的 (id, name, 头图 URL) 条目。只收 /jingling/<id>.html 链接，跳过指向心得页的条目。"""
    soup = BeautifulSoup(text, 'lxml')
    entries: list[tuple[str, str, str]] = []
    for li in soup.select('li.daquanItem'):
        a = li.find('a', href=True)
        if not a:
            continue
        m = re.search(r'/jingling/(\d+)\.html$', a['href'].strip())
        if not m:
            continue
        name = (a.get('title') or '').strip()
        if not name:
            span = li.select_one('.ttell')
            name = span.get_text(strip=True) if span else ''
        if name:
            img = li.find('img')
            src = normalize_thumb_src((img.get('dsrc') or img.get('src') or '') if img else '')
            entries.append((m.group(1), html.unescape(name), src))
    return entries


def build_roster(entries: list[tuple[str, str, str]]) -> tuple[dict[str, str], dict[str, list[str]]]:
    """同一 id 在列表里出现多次时取最后一条为主名，其余不同名字记为别名（如 53213 玄火 / 天羽）。"""
    names: dict[str, list[str]] = collections.OrderedDict()
    for eid, name, *_ in entries:
        names.setdefault(eid, [])
        if name not in names[eid]:
            names[eid].append(name)
    roster: dict[str, str] = {}
    aliases: dict[str, list[str]] = {}
    for eid, lst in names.items():
        roster[eid] = lst[-1]
        if len(lst) > 1:
            aliases[eid] = lst[:-1]
    return roster, aliases


# --------------------------------------------------------------------------
# 2. 解析图鉴页
# --------------------------------------------------------------------------

def clean(s) -> str:
    if s is None:
        return ''
    s = str(s)
    s = re.sub(r'(?is)<(script|style)[^>]*>.*?</\1>', '', s)
    s = re.sub(r'(?i)<br\s*/?>', '\n', s)
    s = re.sub(r'(?i)</(p|div|tr|li|h[1-6]|table|ul|ol|blockquote)>', '\n', s)
    s = re.sub(r'(?i)</t[dh]>', '\t', s)
    s = re.sub(r'<[^>]+>', '', s)
    s = html.unescape(s).replace('\xa0', ' ').replace('\u3000', ' ')
    out = []
    for ln in s.split('\n'):
        ln = re.sub(r'[ \t]+', ' ', ln).strip(' \t')
        if ln:
            out.append(ln)
    return '\n'.join(out).strip()


def txt(node) -> str:
    return re.sub(r'\s+', ' ', node.get_text(' ', strip=True)).strip()


def parse_tujian(soup: BeautifulSoup) -> dict:
    """新版图鉴页：table.tujianTable，含成长故事 / BOSS打法 / 神属材料 / 技能表 / 强化推荐。"""
    d: dict = {}
    name_el = soup.select_one('.nameWrp .name') or soup.select_one('.nameWrp.toh .name')
    d['name'] = txt(name_el) if name_el else ''
    img = soup.select_one('img.tujianImg')
    if img and img.get('src'):
        d['img'] = img['src']
    table = soup.select_one('table.tujianTable')
    if not table:
        return d
    section = None
    skills: list[dict] = []
    rec: dict[str, str] = {}
    fields: dict[str, str] = {}
    for tr in table.find_all('tr'):
        cells = tr.find_all(['th', 'td'], recursive=False)
        if not cells:
            continue
        texts = [clean(c.decode_contents()) for c in cells]
        if len(cells) == 1:
            t = texts[0]
            if t == '技能表':
                section = 'skills'
                continue
            if t == '强化推荐':
                section = 'rec'
                continue
            if t.startswith('必备实用宝典'):
                section = None
                continue
            if section != 'rec' and t:
                d.setdefault('pageTitle', t)
            continue
        key = texts[0]
        if section == 'skills':
            if key == '分类' and len(texts) > 1 and texts[1].startswith('技能名'):
                continue
            if len(cells) >= 3:
                nm_raw = texts[1]
                m = re.match(r'^(.*?)[（(]([^（）()]{1,16})[）)]\s*$', nm_raw)
                if m:
                    nm, typ = m.group(1).strip(), m.group(2).strip()
                else:
                    nm, typ = nm_raw.strip(), ''
                skills.append({'cat': key, 'name': nm, 'type': typ, 'effect': texts[2]})
            continue
        if section == 'rec':
            rec[key] = '\t'.join(texts[1:]).strip()
            continue
        if key in ('成长故事', 'BOSS打法', '神属材料'):
            fields[key] = clean(cells[1].decode_contents())
    d['story'] = fields.get('成长故事', '')
    d['boss'] = fields.get('BOSS打法', '')
    d['evo'] = fields.get('神属材料', '')
    d['skills'] = skills
    d['rec'] = rec
    return d


def parse_article(soup: BeautifulSoup) -> dict:
    """旧版文章页：h1.article-title + .article-info + .article_desc + 正文容器。"""
    d: dict = {}
    t_el = soup.select_one('h1.article-title') or soup.select_one('h1.wz_tit') or soup.select_one('h1')
    d['name'] = txt(t_el) if t_el else ''
    info = soup.select_one('.article-info') or soup.select_one('.date_tit')
    if info:
        m = re.search(r'时间[：:]\s*([0-9\-: ]+)', info.get_text(' ', strip=True))
        if m:
            d['time'] = m.group(1).strip()
    desc = soup.select_one('.article_desc')
    if desc:
        d['desc'] = clean(desc.decode_contents())
    content = (soup.select_one('.article-content .content') or soup.select_one('#wz_mcontent')
               or soup.select_one('.wz_content') or soup.select_one('.article-content'))
    if content:
        for tag in content.select('script, style'):
            tag.decompose()
        d['article'] = clean(content.decode_contents())
        im = content.find('img')
        if im and im.get('src'):
            d['img'] = im['src']
    return d


def _evo_key(s: str) -> str:
    k = re.sub(r'\s+', '', str(s or '')).replace('（', '(').replace('）', ')')
    for ch in '•・．‧':
        k = k.replace(ch, '·')
    k = re.sub(r'^\[[^\]]*\]', '', k)
    return k


def _evolution_title_names(raw_html: str) -> list[str]:
    """从官方图鉴页 title 的「A B C进化图鉴」取出链上的形态名（保留页面写法）。"""
    m = re.search(r'<title[^>]*>(.*?)</title>', raw_html, re.S | re.I)
    if not m:
        return []
    title = html.unescape(re.sub(r'\s+', ' ', m.group(1))).strip()
    core = re.sub(r'^奥奇传说', '', title)
    core = re.sub(r'_?百田.*$', '', core).strip()
    if '进化图鉴' not in core:
        return []
    chain = core.split('进化图鉴', 1)[0]
    names = [x.strip() for x in re.split(r'[\s/／]+', chain) if x.strip()]
    out: list[str] = []
    seen: set[str] = set()
    for n in names:
        if '图鉴' in n or '技能' in n or '奥奇' in n or len(n) > 14:
            continue
        k = _evo_key(n)
        if not k or k in seen:
            continue
        seen.add(k)
        out.append(n)
    return out


def evolution_aliases(raw_html: str, canonical_name: str) -> list[str]:
    """从官方图鉴页 title 的进化链里提取前身名，作为匹配别名。"""
    names = _evolution_title_names(raw_html)
    if len(names) < 2:
        return []
    seen = {_evo_key(canonical_name)}
    out: list[str] = []
    for n in names:
        k = _evo_key(n)
        if not k or k in seen:
            continue
        seen.add(k)
        out.append(n)
    return out


def evolution_path(raw_html: str, canonical_name: str) -> list[str]:
    """把官方标题的进化链整理成「初始形态 → … → 当前形态」的正序路径。

    多数旧版图鉴页标题按「最终形态 前身 …」倒序书写，少数按正序；优先用当前主名
    在链中的位置判断方向，不在链中时按主流倒序处理，并把末位规范为当前主名，
    避免官网列表名和页面标题用字不一致（如 海布蓝 / 海布兰）造成当前形态对不上。
    """
    names = _evolution_title_names(raw_html)
    if len(names) < 2:
        return []
    ck = _evo_key(canonical_name)
    keys = [_evo_key(n) for n in names]
    if keys[-1] == ck:
        path = list(names)
    elif keys[0] == ck:
        path = list(reversed(names))
    else:
        path = list(reversed(names))
        path[-1] = canonical_name
    if _evo_key(path[-1]) != ck:
        path[-1] = canonical_name
    out: list[str] = []
    seen: set[str] = set()
    for n in path:
        k = _evo_key(n)
        if not k or k in seen:
            continue
        seen.add(k)
        out.append(n)
    return out if len(out) >= 2 else []


def parse_page(raw_html: str, list_name: str, page_id: str) -> dict:
    soup = BeautifulSoup(raw_html, 'lxml')
    if soup.select_one('table.tujianTable'):
        d = parse_tujian(soup)
        template = 'tujian'
    else:
        d = parse_article(soup)
        template = 'article'
    page_name = (d.get('name') or '').strip()
    nm = page_name
    if template == 'article' or not nm or '图鉴' in nm:
        nm = list_name
    rec: dict = {
        'id': page_id,
        'name': nm,
        'listName': list_name,
        'url': PAGE_URL.format(id=page_id),
        'template': template,
    }
    if template == 'tujian':
        for k in ('story', 'boss', 'evo'):
            rec[k] = d.get(k, '')
        rec['skills'] = d.get('skills', [])
        rec['rec'] = d.get('rec', {})
        if d.get('pageTitle'):
            rec['pageTitle'] = d['pageTitle']
    else:
        rec['articleTitle'] = d.get('name', '')
        if d.get('time'):
            rec['articleTime'] = d['time']
        if d.get('desc'):
            rec['desc'] = d['desc']
        rec['article'] = d.get('article', '')
    if d.get('img'):
        rec['img'] = d['img']
    aliases = evolution_aliases(raw_html, nm)
    if aliases:
        rec['aliases'] = aliases
    path = evolution_path(raw_html, nm)
    if path:
        rec['evoPath'] = path
    return rec


# --------------------------------------------------------------------------
# 3. 官方数值接口
# --------------------------------------------------------------------------

def norm_name(s: str) -> str:
    return SPIRITS_INDEX.normalize_name(s)


def load_api_list(path: str) -> list[dict]:
    """接口带 ?callback=cb 时返回 JSONP（cb({...})），不带参数时直接返回 JSON，两种都兼容。"""
    raw = open(path, encoding='utf-8', errors='ignore').read().strip()
    if not raw.startswith('{'):
        i, j = raw.find('('), raw.rfind(')')
        if i != -1 and j > i:
            raw = raw[i + 1:j]
    return json.loads(raw)['list']


def api_fields(x: dict) -> dict:
    ts = x.get('addTime', {}).get('time')
    rel = ''
    if ts:
        rel = datetime.datetime.fromtimestamp(ts / 1000, CST).strftime('%Y-%m-%d')
    stats = {k: x.get(k) for k in ('life', 'pa', 'pd', 'ma', 'md', 'speed')}
    out: dict = {
        'role': (x.get('skill') or '').strip(),
        'attr': (x.get('normCharacter') or '').strip(),
        'godAttr': (x.get('godCharacter') or '').strip(),
        'power': x.get('sword') or 0,
        'release': rel,
    }
    if any(v for v in stats.values() if v):
        out['stats'] = stats
    return out


# --------------------------------------------------------------------------
# 4. 归档构建
# --------------------------------------------------------------------------

def era_of(name: str, release: str) -> str:
    m = re.match(r'^\[([^\]]+)\]', name or '')
    if m and m.group(1) in ('灵初', '神运', '星迹', '炫彩'):
        return m.group(1)
    if release:
        if release >= '2025-05-27':
            return '灵初'
        if release >= '2023-11-21':
            return '神运'
        if release >= '2022-05-31':
            return '星迹'
    return '历代'


def fix_img(u: str) -> str:
    return re.sub(r'^http://', 'https://', u or '')


def api_extra_record(x: dict) -> dict:
    ts = x.get('addTime', {}).get('time')
    rel = datetime.datetime.fromtimestamp(ts / 1000, CST).strftime('%Y-%m-%d') if ts else ''
    d: dict = {'name': (x.get('elfName') or '').strip()}
    for k_src, k_dst in (('skill', 'role'), ('normCharacter', 'attr'), ('godCharacter', 'godAttr')):
        if x.get(k_src):
            d[k_dst] = x[k_src].strip()
    if x.get('sword'):
        d['power'] = x['sword']
    if rel:
        d['release'] = rel
    st = {k: x.get(k) for k in ('life', 'pa', 'pd', 'ma', 'md', 'speed')}
    if any(v for v in st.values() if v):
        d['stats'] = st
    if x.get('hdLink'):
        d['url'] = x['hdLink'].strip()
    d['source'] = 'api'
    return d


def build_archive(records: list[dict], api_list: list[dict], out_dir: str, updated_at: str) -> dict:
    spirit_dir = os.path.join(out_dir, 'spirits')
    os.makedirs(spirit_dir, exist_ok=True)
    # 保留已合并进主索引的 H5 补充条目（source=h5-extra）；官网重建时不能丢失。
    supplement_items: list[dict] = []
    for fn in sorted(os.listdir(spirit_dir)):
        if not fn.endswith('.json') or fn == 'api-extra.json':
            continue
        try:
            with open(os.path.join(spirit_dir, fn), encoding='utf-8') as fh:
                doc = json.load(fh)
        except Exception:
            continue
        for item in doc.get('items') or []:
            if isinstance(item, dict) and item.get('source') == 'h5-extra':
                supplement_items.append(item)
    for fn in os.listdir(spirit_dir):
        if fn.endswith('.json') and fn != 'api-extra.json':
            os.remove(os.path.join(spirit_dir, fn))

    out_recs = []
    for r in records:
        rel = r.get('release', '') or ''
        rec: dict = {'id': r['id'], 'name': r['name'], 'era': era_of(r['name'], rel)}
        for k in ('attr', 'godAttr', 'role'):
            if r.get(k):
                rec[k] = r[k]
        if r.get('power'):
            rec['power'] = r['power']
        if rel:
            rec['release'] = rel
        if r.get('stats') and any(v for v in r['stats'].values() if v):
            rec['stats'] = r['stats']
        if r.get('img'):
            rec['img'] = fix_img(r['img'])
        if r.get('aliases'):
            rec['aliases'] = r['aliases']
        if r.get('obtain'):
            rec['obtain'] = r['obtain']
        if r.get('evoPath'):
            rec['evoPath'] = r['evoPath']
            if r.get('evoSource'):
                rec['evoSource'] = r['evoSource']
        rec['url'] = r['url']
        rec['template'] = r['template']
        thumb_rel = f'{THUMB_DIR}/{int(r["id"]) // BUCKET_SIZE}/{r["id"]}.webp'
        if os.path.exists(os.path.join(out_dir, thumb_rel)):
            rec['thumb'] = thumb_rel
        if r['template'] == 'tujian':
            if r.get('pageTitle'):
                rec['pageTitle'] = r['pageTitle']
            for k in ('story', 'boss', 'evo', 'skills', 'rec'):
                if r.get(k):
                    rec[k] = r[k]
        else:
            for k in ('articleTitle', 'articleTime', 'desc', 'article'):
                if r.get(k):
                    rec[k] = r[k]
        out_recs.append(rec)

    buckets: dict[int, list[dict]] = collections.defaultdict(list)
    archived_ids = {str(rec['id']) for rec in out_recs}
    for rec in out_recs:
        buckets[int(rec['id']) // BUCKET_SIZE].append(rec)
    for item in supplement_items:
        if str(item.get('id')) in archived_ids:
            continue
        buckets[int(item['id']) // BUCKET_SIZE].append(item)
    for b, items in buckets.items():
        items.sort(key=lambda x: int(x['id']), reverse=True)
        WRITE_UTILS.atomic_write_json(
            os.path.join(spirit_dir, f'{b}.json'),
            {'bucket': b, 'items': items}, separators=(',', ':'))

    roster_names = {norm_name(r['listName']) for r in records}
    extras = sorted(
        [api_extra_record(x) for x in api_list if norm_name(x['elfName']) not in roster_names],
        key=lambda d: d['name'],
    )
    WRITE_UTILS.atomic_write_json(
        os.path.join(spirit_dir, 'api-extra.json'),
        {'schema': EXTRA_SCHEMA, 'source': API_URL, 'count': len(extras), 'items': extras},
        separators=(',', ':'))

    rows = []
    for rec in sorted(out_recs, key=lambda x: int(x['id']), reverse=True):
        rows.append([
            int(rec['id']), rec['name'], rec.get('era', ''), rec.get('attr', ''), rec.get('godAttr', ''),
            rec.get('role', ''), rec.get('power', 0), rec.get('release', ''), '|'.join(rec.get('aliases', [])),
        ])
    for item in supplement_items:
        if str(item.get('id')) in archived_ids:
            continue
        rows.append([
            int(item['id']), item.get('name', ''), item.get('era', ''), item.get('attr', ''),
            item.get('godAttr', ''), item.get('role', ''), item.get('power', 0),
            item.get('release', ''), '|'.join(item.get('aliases', [])),
        ])
    rows.sort(key=lambda x: int(x[0]), reverse=True)
    index = {
        'schema': INDEX_SCHEMA,
        'title': '奥奇传说页游 官方精灵图鉴索引',
        'source': f'百田奥奇传说官网 精灵大全 {LIST_URL}',
        'apiSource': API_URL,
        'updatedAt': updated_at,
        'count': len(rows),
        'extraCount': len(extras),
        'withStats': sum(1 for r in rows if r[5]),  # 命中官方数值接口（有职业字段）的精灵数
        'withThumbs': sum(1 for rec in out_recs if rec.get('thumb')),
        'thumbs': {'dir': THUMB_DIR, 'size': THUMB_SIZE, 'format': 'webp'},
        'bucketSize': BUCKET_SIZE,
        'cols': INDEX_COLS,
        'rows': rows,
    }
    WRITE_UTILS.atomic_write_json(
        os.path.join(out_dir, 'spirits-index.json'), index, separators=(',', ':'))

    return {'records': len(out_recs), 'buckets': len(buckets), 'extras': len(extras),
            'withStats': index['withStats'], 'withThumbs': index['withThumbs']}


# --------------------------------------------------------------------------
# 主流程
# --------------------------------------------------------------------------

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


if __name__ == '__main__':
    sys.exit(main())