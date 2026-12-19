#!/usr/bin/env python3
"""
每天增量收集 amazon.com 上免费的多语言 Kindle 电子书。

数据来源（不只看官方分类，分类列表本身并不完整）：
  1. 每种语言的语言分类节点（Kindle eBooks → Foreign Languages → …），按热度和上新两种排序翻页；
  2. 每种语言的母语关键词搜索（小说、料理、历史……），补上被归到其它分类的书；
  3. 新书才打开商品页，抓简介/作者/封面/语言/出版社/页数/评分，并二次核验价格确实是 0；
  4. 连续 3 天没出现在免费列表里的书下线；每天随机复核一部分老书价格。

输出：site/data/books.json、site/data/meta.json；全量存档 data/raw.json。
"""
import argparse
import datetime as dt
import html
import json
import os
import random
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from langs import LANGS

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(BASE, "data", "raw.json")
SITE = os.path.join(BASE, "site", "data")
BOOKS_OUT = os.path.join(SITE, "books.json")
META_OUT = os.path.join(SITE, "meta.json")

# 亚马逊会按 User-Agent 单独限流，单一 UA 被 503 后换一个通常就能继续，
# 所以每个请求随机挑一个，失败时立刻换。
UAS = [
    ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
     "(KHTML, like Gecko) Chrome/132.0.0.0 Safari/537.36"),
    ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
     "(KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36"),
    ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
     "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
    ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7; rv:135.0) "
     "Gecko/20100101 Firefox/135.0"),
    ("Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:134.0) "
     "Gecko/20100101 Firefox/134.0"),
    ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
     "(KHTML, like Gecko) Version/18.3 Safari/605.1.15"),
    ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_2 like Mac OS X) AppleWebKit/605.1.15 "
     "(KHTML, like Gecko) Version/18.2 Mobile/15E148 Safari/604.1"),
]

CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
KANA = re.compile(r"[\u3040-\u30ff]")
HANGUL = re.compile(r"[\uac00-\ud7af]")
ARABIC = re.compile(r"[\u0600-\u06ff]")
DEVA = re.compile(r"[\u0900-\u097f]")
CYR = re.compile(r"[\u0400-\u04ff]")
LANG_LABEL = {l["code"]: l["label"] for l in LANGS}


def script_lang(title):
    """用文字本身纠正亚马逊分类偶尔标错的语言。"""
    if KANA.search(title):
        return "ja"
    if HANGUL.search(title):
        return "ko"
    if ARABIC.search(title):
        return "ar"
    if DEVA.search(title):
        return "hi"
    if CYR.search(title):
        return "ru"
    return ""

STOP = {"Foreign Languages", "Foreign Language Fiction", "Foreign Language Nonfiction",
        "Foreign Language Study", "Kindle eBooks", "Books", "Kindle Store", "General",
        "Other", "Reference"}

CATMAP = {
    "Literature & Fiction": "文学小说", "Foreign Language Fiction": "小说", "Science & Math": "科学科普",
    "Business & Economics": "经管理财", "Politics & Social Sciences": "社科人文", "History": "历史",
    "Travel": "旅行", "Medical Books": "医学", "Biographies & Memoirs": "传记",
    "Biographies, Diaries & True Accounts": "传记", "Computing, Internet & Digital Media": "计算机",
    "Action & Adventure": "冒险小说", "Religion & Spirituality": "宗教哲学", "Education & Teaching": "教育",
    "Children's eBooks": "童书", "Comics, Manga & Graphic Novels": "漫画", "Humor": "幽默",
    "Poetry": "诗歌", "Romance": "言情", "Fantasy": "奇幻", "Science Fiction": "科幻",
    "Mystery, Thriller & Suspense": "悬疑", "Self-Help": "自助", "Health, Fitness & Dieting": "健康",
    "Cookbooks, Food & Wine": "饮食", "Arts & Photography": "艺术", "Philosophy": "哲学",
    "Language Arts": "语言", "Study Aids": "教辅", "Law": "法律", "Engineering": "工程",
    "Teen & Young Adult": "青少年", "Horror": "恐怖", "Sports & Outdoors": "运动",
    "Crafts, Hobbies & Home": "手工家居", "Parenting & Relationships": "亲子", "Drama": "戏剧",
    "Literary Criticism": "文学评论", "Classics": "经典", "Short Stories": "短篇",
    "Historical Fiction": "历史小说", "Fairy Tales": "童话", "Military": "军事",
    "True Crime": "纪实犯罪", "Psychology": "心理学", "Economics": "经济学", "Bibles": "圣经",
    "Buddhism": "佛教", "Islam": "伊斯兰教", "Cooking by Ingredient": "烹饪",
    "Diets & Weight Loss": "减肥", "Exercise & Fitness": "健身", "Parenting": "育儿",
    "Business & Money": "经管理财", "Computers & Technology": "计算机",
    "Education & Reference": "教育", "Health, Fitness & Dieting": "健康",
    "Humor & Entertainment": "幽默", "Mystery, Thriller & Suspense": "悬疑",
    "Science Fiction & Fantasy": "科幻", "Teen & Young Adult": "青少年",
    "Engineering & Transportation": "工程", "Crafts, Hobbies & Home": "手工家居",
    "Parenting & Relationships": "亲子", "Politics & Social Sciences": "社科人文",
    "Religion & Spirituality": "宗教哲学", "Foreign Language Study": "语言学习",
    "Medical Books": "医学", "Sports & Outdoors": "运动", "Arts & Photography": "艺术",
    "Cookbooks, Food & Wine": "饮食", "Business & Investing": "经管理财",
    "Personal Development & Self-Help": "自助", "Health & Family": "健康",
    "Other Languages": "语言学习", "Deportes": "运动", "Cocina": "饮食",
    "Cuisine": "饮食", "Kochen": "饮食", "Cucina": "饮食", "Кулинария": "饮食",
}

# 分类的中文标签只在中文界面用；其它语言保留亚马逊原文
CAT_ZH = {"文学小说": "文学小说", "小说": "小说", "科学科普": "科学科普", "经管理财": "经管理财",
          "社科人文": "社科人文", "历史": "历史", "旅行": "旅行", "医学": "医学", "传记": "传记",
          "计算机": "计算机", "冒险小说": "冒险小说", "宗教哲学": "宗教哲学", "教育": "教育",
          "童书": "童书", "漫画": "漫画", "幽默": "幽默", "诗歌": "诗歌", "言情": "言情",
          "奇幻": "奇幻", "科幻": "科幻", "悬疑": "悬疑", "自助": "自助", "健康": "健康",
          "饮食": "饮食", "艺术": "艺术", "哲学": "哲学", "语言": "语言", "教辅": "教辅",
          "法律": "法律", "工程": "工程", "青少年": "青少年", "恐怖": "恐怖", "运动": "运动",
          "手工家居": "手工家居", "亲子": "亲子", "戏剧": "戏剧", "其他": "其他"}

RULES = [
    ("国学经典", ["论语", "道德经", "诗经", "孙子兵法", "四书五经", "国学"]),
    ("旅行", ["旅行", "旅游", "攻略", "穷游", "游记", "travel guide", "reise", "voyage", "viaje"]),
    ("历史", ["历史", "史记", "history", "histoire", "geschichte", "historia", "história", "история"]),
    ("宗教哲学", ["佛", "圣经", "哲学", "宗教", "philosophy", "philosophie", "philosophie", "filosofia",
              "философия"]),
    ("计算机技术", ["编程", "算法", "python", "java", "programming", "programmierung", "programación"]),
    ("经管理财", ["经济", "管理", "投资", "理财", "business", "wirtschaft", "économie", "economía",
              "бизнес"]),
    ("生活健康", ["养生", "中医", "健康", "菜谱", "食谱", "cooking", "kochen", "cuisine", "cocina",
              "кулинария"]),
    ("语言学习", ["英语", "日语", "词汇", "语法", "language learning", "sprachkurs", "apprendre"]),
    ("童书", ["儿童", "绘本", "童话", "children", "kinder", "enfants", "niños"]),
    ("文学小说", ["小说", "散文", "诗集", "文集", "名著", "novel", "roman", "novela", "роман"]),
    ("社科人文", ["心理", "社会", "文化", "法律", "psychology", "sociology", "psychologie"]),
]


def log(*a):
    print(*a, flush=True)


def is_block_page(body):
    low = body[:200000].lower()
    return ("api-services-support@amazon.com" in low
            or "enter the characters you see below" in low
            or "<title>robot check" in low)


def fetch(url, tries=5, need=None):
    """取页面。每次尝试换一个 User-Agent，被 503/验证码拦了就立刻换 UA 再来。"""
    for attempt in range(tries):
        ua = random.choice(UAS)
        cmd = ["curl", "-sSL", "--compressed", "--max-time", "45",
               "-A", ua,
               "-H", "Accept-Language: en-US,en;q=0.9",
               "-H", "Accept: text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
               "-H", "Accept-Encoding: gzip, deflate, br",
               "-w", "\n__HTTP_CODE__:%{http_code}", url]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, errors="ignore",
                                  timeout=90)
        except subprocess.TimeoutExpired:
            log(f"  timeout {url[:90]}")
            time.sleep(3 + 4 * attempt)
            continue
        body = proc.stdout or ""
        code = ""
        if "__HTTP_CODE__:" in body:
            body, code = body.rsplit("\n__HTTP_CODE__:", 1)
            code = code.strip()
        ok = code == "200" and len(body) > 20000 and not is_block_page(body)
        if ok and need and need not in body:
            ok = False
        if ok:
            return body
        blocked = code in ("503", "429") or (body and is_block_page(body))
        log(f"  retry {attempt + 1}/{tries} status={code} len={len(body)}"
            f"{' (blocked)' if blocked else ''} ua={ua[13:40]} {url[:60]}")
        # 被拦时换 UA 快速重试；网络错误才走长退避
        time.sleep((1 + attempt * 2) if blocked else (5 + 5 * attempt))
    return None


def clean(text):
    text = re.sub(r"<script.*?</script>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<style.*?</style>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"</p>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t\u00a0]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n", text).strip()


def parse_listing(body, lang_code, source):
    out = []
    for card in re.split(r'data-component-type="s-search-result"', body)[1:]:
        m = re.search(r'data-asin="([A-Z0-9]{10})"', card)
        if not m:
            continue
        t = re.search(r"<h2[^>]*>(.*?)</h2>", card, re.S)
        title = html.unescape(re.sub(r"<[^>]+>", "", t.group(1))).strip() if t else ""
        img = re.search(r'<img[^>]*class="s-image"[^>]*src="([^"]+)"', card)
        am = re.search(r'<span class="a-size-base">by </span><span class="a-size-base">([^<]{1,80})</span>', card)
        out.append({
            "asin": m.group(1),
            "title": re.sub(r"\s+", " ", title),
            "author": html.unescape(am.group(1)).strip() if am else "",
            "list_cover": img.group(1) if img else "",
            "lang_code": lang_code,
            "source": source,
        })
    return out


def parse_detail(asin, body):
    d = {"asin": asin}
    m = re.search(r'<span id="productTitle"[^>]*>(.*?)</span>', body, re.S)
    d["title"] = clean(m.group(1)).strip() if m else ""

    i = body.find('id="bylineInfo"')
    author = ""
    if i > 0:
        seg = body[i:i + 6000].split('id="detailBullets')[0]
        names = re.findall(r'<span class="author[^"]*"[^>]*>.*?<a[^>]*>([^<]{1,80})</a>', seg, re.S)
        author = ", ".join(html.unescape(n).strip() for n in names) if names else ""
    d["author"] = author[:200]

    cover = ""
    i = body.find('id="landingImage"')
    if i > 0:
        seg = body[i:i + 3000]
        m = re.search(r'data-a-dynamic-image="([^"]+)"', seg)
        if m:
            val = html.unescape(m.group(1))
            u = re.search(r"(https://m\.media-amazon\.com/images/I/[^\"\s\]}]+)", val)
            if u:
                cover = u.group(1)
        if not cover:
            m = re.search(r'src="([^"]+)"', seg)
            cover = m.group(1) if m else ""
    if not cover:
        m = re.search(r'id="imgBlkFront"[^>]*?src="([^"]+)"', body)
        cover = m.group(1) if m else ""
    d["cover"] = re.sub(r"\._S[XY]\d+_\.", "._SL1200_.", cover)

    desc = ""
    i = body.find('id="bookDescription_feature_div"')
    if i > 0:
        j = body.find("refreshable_ppd-center", i + 50)
        seg = body[i: j if j > i else i + 12000]
        m = re.search(r'class="a-expander-content[^"]*"[^>]*>(.*?)</div>', seg, re.S)
        desc = clean(m.group(1)) if m else clean(seg)
    d["desc"] = desc[:2000]

    def attr(tag):
        i = body.find(tag)
        if i < 0:
            return []
        seg = body[i:i + 1200]
        seg = re.sub(r"<[^>]+>", " | ", seg)
        seg = html.unescape(re.sub(r"[ \t\u00a0]+", " ", seg))
        return [p.strip() for p in seg.split("|") if p.strip()]

    details = {}
    for tag, label in [("dbs_dp_rpi_r_d_language", "Language"),
                       ("dbs_dp_rpi_r_d_book_details_publisher", "Publisher"),
                       ("dbs_dp_rpi_r_d_book_details_publication_date", "Publication date"),
                       ("dbs_dp_rpi_r_d_book_details_ebook_pages", "Print length")]:
        parts = attr(tag)
        if label in parts:
            k = parts.index(label)
            details[label] = parts[k + 1] if k + 1 < len(parts) else ""
    d["details"] = details

    m = re.search(r"([0-9.]+) out of 5 stars", body)
    d["rating"] = m.group(1) if m else ""
    m = re.search(r'id="acrCustomerReviewText"[^>]*>([\d,]+)', body)
    d["reviews"] = int(m.group(1).replace(",", "")) if m else 0

    pairs = re.findall(r'a-price-symbol">([A-Z]+)</span><span class="a-price-whole">([0-9,]+)', body)
    first = pairs[0][1].replace(",", "") if pairs else None
    d["free"] = (first == "0") or (first is None and "$0.00" in body)

    i = body.find("wayfinding-breadcrumbs")
    crumbs = []
    if i > 0:
        for _n, txt in re.findall(r'<a[^>]*node=(\d+)[^>]*>\s*([^<]{1,60})\s*</a>', body[i:i + 4000]):
            txt = html.unescape(txt).strip()
            if txt and txt not in ("Kindle Store", "Kindle eBooks", "Books"):
                crumbs.append(txt)
    d["crumbs"] = crumbs[:5]
    return d


def norm_title(t):
    t = re.sub(r"\s*\((?:Simplified |Traditional )?Chinese Edition\)\s*$", "", t)
    return re.sub(r"\s*\((?:Kindle Edition|English Edition)\)\s*$", "", t).strip()


def cat_for(d, lang_name, lang_field=""):
    skip = STOP | {lang_name, lang_field}
    crumbs = [c for c in (d.get("crumbs") or []) if c not in skip]
    cat = CATMAP.get(crumbs[0], "") if crumbs else ""
    if not cat:
        blob = " ".join([d.get("title", ""), (d.get("desc") or "")[:200],
                         d.get("author", "")]).lower()
        for name, kws in RULES:
            if any(k in blob for k in kws):
                cat = name
                break
    return cat or "其他"


def img_id(url):
    m = re.search(r"/images/I/([^._]+)", url or "")
    return m.group(1) if m else ""


def load_raw():
    if os.path.exists(RAW):
        with open(RAW, encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)


def crawl_listings(langs, workers, pages_override=None, tasks=None, deadline=None):
    """返回 ({lang_code: {asin: card}}, failed_tasks)"""
    from urllib.parse import quote
    if tasks is None:
        tasks = []
        for lang in langs:
            pages = pages_override or lang.get("pages", 16)
            for node in lang["nodes"]:
                for sort in ("review-rank", "date-desc-rank"):
                    for page in range(1, pages + 1):
                        tasks.append((lang["code"],
                                      f"https://www.amazon.com/s?i=digital-text&rh=n%3A{node}"
                                      f"%2Cp_36%3A-0&s={sort}&page={page}"))
            for kw in lang.get("keywords", []):
                tasks.append((lang["code"],
                              f"https://www.amazon.com/s?k={quote(kw)}&i=digital-text"
                              f"&rh=p_36%3A-0&s=price-asc-rank&page=1"))
        if not tasks:
            log("  ERROR: 没有可用的语言配置，列表页任务为空")
            return {l["code"]: {} for l in langs}, [], 0
        random.shuffle(tasks)

    found = {l["code"]: {} for l in langs}
    lock = __import__("threading").Lock()
    failed = []
    stats = {"attempted": 0}

    def work(task):
        code, url = task
        if deadline and time.time() > deadline:
            return None
        body = fetch(url, need='data-component-type="s-search-result"')
        if not body:
            return task
        items = parse_listing(body, code, "listing")
        with lock:
            stats["attempted"] += 1
            for it in items:
                found[code].setdefault(it["asin"], it)
        time.sleep(0.2 + random.random() * 0.4)
        return None

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for n, bad in enumerate(pool.map(work, tasks)):
            if bad:
                failed.append(bad)
            if (n + 1) % 25 == 0:
                log(f"  listings {n + 1}/{len(tasks)} "
                    + " ".join(f"{k}:{len(v)}" for k, v in found.items() if v))
    return found, failed, stats["attempted"]


def crawl_details(asins, workers, delay=0.25, deadline=None):
    out, failed = {}, []

    def work(asin):
        if deadline and time.time() > deadline:
            return asin, None
        body = fetch("https://www.amazon.com/dp/" + asin, need='id="productTitle"')
        if not body:
            return asin, None
        try:
            d = parse_detail(asin, body)
        except Exception as exc:  # noqa: BLE001
            log(f"  parse error {asin}: {exc}")
            return asin, None
        time.sleep(delay + random.random() * 0.3)
        return asin, d

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for n, (asin, d) in enumerate(pool.map(work, asins)):
            if d:
                out[asin] = d
            else:
                failed.append(asin)
            if (n + 1) % 50 == 0:
                log(f"  details {n + 1}/{len(asins)} ok={len(out)}")
    return out, failed


def run_detail_rounds(asins, workers, rounds, wait, deadline=None):
    out, pending = {}, list(asins)
    for r in range(rounds + 1):
        if not pending:
            break
        if deadline and time.time() > deadline:
            log(f"  time budget exhausted, skipping {len(pending)} remaining detail pages")
            break
        got, pending = crawl_details(pending, workers, deadline=deadline)
        out.update(got)
        if pending and r < rounds:
            log(f"  {len(pending)} detail pages failed, sleep {wait // 60} min then retry")
            time.sleep(wait)
    return out


def build_record(asin, card, detail, lang, today):
    det = detail["details"]
    title = norm_title(detail["title"] or card.get("title", ""))
    return {
        "asin": asin,
        "title": title,
        "author": detail["author"] or card.get("author", ""),
        "lang": lang["code"],
        "lang_label": lang["label"],
        "publisher": det.get("Publisher", ""),
        "date": det.get("Publication date", ""),
        "pages": det.get("Print length", ""),
        "rating": detail["rating"],
        "reviews": detail["reviews"],
        "desc": detail["desc"],
        "cover": detail["cover"] or card.get("list_cover", ""),
        "cat": cat_for(detail, lang["label"], lang.get("field", "")),
        "first_seen": today,
        "last_seen": today,
        "price_checked": today,
        "active": True,
        "missing_days": 0,
    }


def publish(raw):
    codes = {l["code"] for l in LANGS}
    books = [dict(b) for b in raw.values() if b.get("active") and b.get("title")]
    for b in books:
        if b.get("lang") not in codes:
            b["variant"] = b.get("lang")          # 旧数据里的 简体/繁体
            b["lang"] = "zh"
        b.setdefault("lang_label", "中文")

    def rank(x):
        return (1 if CJK.search(x["title"]) else 0, x.get("reviews", 0), float(x.get("rating") or 0))

    by_img, singles = {}, []
    for b in books:
        key = (b["lang"], img_id(b.get("cover")))
        if key[1]:
            by_img.setdefault(key, []).append(b)
        else:
            singles.append(b)

    published = []
    for _key, group in by_img.items():
        if len(group) >= 3:            # 出版社占位图
            for b in group:
                b["cover"] = ""
                b["thumb"] = ""
                published.append(b)
        elif len(group) == 2:
            published.append(max(group, key=rank))
        else:
            published.append(group[0])
    published.extend(singles)

    best = {}
    for b in published:
        key = (b["lang"], re.sub(r"[\s\-—·:：,，.。!！?？()（）\[\]【】\"'“”‘’]+", "", b["title"]).lower())
        if key not in best or rank(b) > rank(best[key]):
            best[key] = b
    published = list(best.values())
    for b in published:
        sl = script_lang(b.get("title", ""))
        if sl and sl != b.get("lang"):
            b["lang"] = sl
            b["lang_label"] = LANG_LABEL.get(sl, b.get("lang_label", ""))

    valid = set(CAT_ZH.values())
    for b in published:
        if b.get("cat") not in valid:
            blob = (b.get("title", "") + " " + (b.get("desc") or "")[:200] + " "
                    + b.get("author", "")).lower()
            b["cat"] = next((name for name, kws in RULES if any(k in blob for k in kws)), "其他")
    published.sort(key=lambda b: (-float(b.get("rating") or 0), -b.get("reviews", 0), b["title"]))
    for b in published:
        b["url"] = "https://www.amazon.com/dp/" + b["asin"] + "/"
        b["thumb"] = re.sub(r"\._S[XY]\d+_\.", "._SY346_.", b["cover"]) if b["cover"] else ""
    return published



def run_emit(langs, args, raw, today):
    """分片模式：只抓取并把结果写到 emit 目录，不做合并/发布。

    多个 GitHub Actions 任务可以并行跑不同语言（各自独立 IP，不容易被限流），
    最后用 merge.py 汇总。"""
    os.makedirs(args.emit_dir, exist_ok=True)
    deadline = time.time() + args.time_budget if args.time_budget else None
    found, failed, attempted = crawl_listings(langs, args.workers, args.pages or None,
                                              deadline=deadline)

    if not failed and not sum(len(v) for v in found.values()):
        log("ERROR: 列表页任务为空，检查 crawler/langs.py 配置")
        return 2

    planned = attempted + len(failed)
    for r in range(args.retry_rounds):
        total = sum(len(v) for v in found.values())
        bad_ratio = len(failed) / planned if planned else 1.0
        if total and bad_ratio <= 0.4:
            break
        if deadline and time.time() > deadline:
            log("  time budget exhausted, skipping listing retry")
            break
        log(f"  listing retry {r + 1}/{args.retry_rounds}: total={total} "
            f"failed={len(failed)}/{planned} ({(bad_ratio * 100):.0f}%), sleep {args.retry_wait}s")
        time.sleep(args.retry_wait)
        more, failed, attempted = crawl_listings(langs, args.workers, args.pages or None,
                                                 tasks=failed or None, deadline=deadline)
        planned = attempted + len(failed)
        for code, items in more.items():
            found.setdefault(code, {})
            for asin, card in items.items():
                found[code].setdefault(asin, card)

    chunk = {"crawled_at": today, "langs": {}, "found": {}, "details": {}}
    for lang in langs:
        code = lang["code"]
        items = found.get(code, {})
        new_asins = [a for a in items if a not in raw]
        random.shuffle(new_asins)
        if args.max_new:
            new_asins = new_asins[:args.max_new]
        log(f"  {code}: {len(items)} free asins, {len(new_asins)} new -> details")
        details = (run_detail_rounds(new_asins, args.workers, 1, 120, deadline=deadline)
                   if new_asins else {})
        chunk["langs"][code] = {"label": lang["label"], "seen": len(items)}
        chunk["found"].update(items)
        chunk["details"].update(details)

    path = os.path.join(args.emit_dir, "+".join(l["code"] for l in langs) + ".json")
    save_json(path, chunk)
    log(f"wrote {path}: found={len(chunk['found'])} details={len(chunk['details'])}")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--pages", type=int, default=0, help="覆盖每种语言的翻页数")
    ap.add_argument("--langs", default="", help="只跑指定语言，逗号分隔，如 zh,ja,fr")
    ap.add_argument("--max-new", type=int, default=0, help="本次最多新增多少本（按语言均分）")
    ap.add_argument("--verify", type=int, default=25, help="每天随机复核多少本老书")
    ap.add_argument("--retry-rounds", type=int, default=3, help="整批失败后等多久再试几轮")
    ap.add_argument("--retry-wait", type=int, default=1800, help="两轮之间等待的秒数（默认 30 分钟）")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--publish-only", action="store_true", help="只用本地数据重新生成站点文件")
    ap.add_argument("--time-budget", type=int, default=0, help="列表页抓取的时间上限（秒），0 = 不限")
    ap.add_argument("--emit-dir", default="", help="分片模式：只抓取，把结果写成 <dir>/<lang>.json，供 merge.py 汇总")
    args = ap.parse_args()

    today = dt.date.today().isoformat()
    langs = LANGS
    if args.langs:
        want = [c.strip() for c in args.langs.split(",") if c.strip()]
        langs = [l for l in LANGS if l["code"] in want]
    raw = load_raw()
    log(f"start {today}: {len(raw)} records, {len(langs)} languages")

    if args.publish_only:
        published = publish(raw)
        meta = {
            "updated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "date": today,
            "total": len(published),
            "added_today": 0,
            "seen_today": 0,
            "langs": [{"code": l["code"], "label": l["label"],
                       "count": sum(1 for b in published if b["lang"] == l["code"])} for l in LANGS],
        }
        save_json(BOOKS_OUT, published)
        save_json(META_OUT, meta)
        log(f"publish-only: {len(published)} books")
        return 0

    if args.emit_dir:
        return run_emit(langs, args, raw, today)

    log("step 1/3 crawl listings")
    found, failed, attempted = crawl_listings(langs, args.workers, args.pages or None)

    def merge_found(target, extra):
        for code, items in extra.items():
            target.setdefault(code, {})
            for asin, card in items.items():
                target[code].setdefault(asin, card)

    if not failed and not sum(len(v) for v in found.values()):
        log("ERROR: 列表页任务为空，检查 crawler/langs.py 配置")
        return 2

    planned = attempted + len(failed)
    for r in range(args.retry_rounds):
        total = sum(len(v) for v in found.values())
        # 偶发几个页面失败（限流抖动）不值得整批重来，留到明天自然会补上；
        # 只有大面积失败（>40%）或一本都没抓到，才值得等一轮再试。
        bad_ratio = len(failed) / planned if planned else 1.0
        if total and bad_ratio <= 0.4:
            if failed:
                log(f"  {len(failed)}/{planned} pages failed, below retry threshold; continuing")
            break
        log(f"  round {r + 1}/{args.retry_rounds}: total={total} "
            f"failed_pages={len(failed)}/{planned} ({(bad_ratio * 100):.0f}%); "
            f"sleep {args.retry_wait // 60} min")
        time.sleep(args.retry_wait)
        more, failed, attempted = crawl_listings(langs, args.workers, args.pages or None,
                                                 tasks=failed or None)
        planned = attempted + len(failed)
        merge_found(found, more)

    total_found = sum(len(v) for v in found.values())
    log("  found " + " ".join(f"{k}:{len(v)}" for k, v in found.items()) + f" total={total_found}")
    if not total_found:
        log("ERROR: 一本都没抓到，可能被限流/拦截；保留旧数据，本次不写入。")
        return 2

    new_by_lang = {l["code"]: [a for a in found[l["code"]] if a not in raw] for l in langs}
    if args.max_new:
        per = max(1, args.max_new // max(1, len(langs)))
        new_by_lang = {k: random.sample(v, min(len(v), per)) for k, v in new_by_lang.items()}
    new_asins = [a for v in new_by_lang.values() for a in v]
    random.shuffle(new_asins)
    log(f"step 2/3 fetch details for {len(new_asins)} new asins")

    details = (run_detail_rounds(new_asins, args.workers,
                                 args.retry_rounds, args.retry_wait)
               if new_asins else {})
    added = 0
    for asin, detail in details.items():
        lang = next((l for l in langs if asin in new_by_lang[l["code"]]), langs[0])
        if not detail["free"]:
            continue
        raw[asin] = build_record(asin, found[lang["code"]][asin], detail, lang, today)
        added += 1
    log(f"  added {added} books")

    seen_today = 0
    for lang in langs:
        for asin, card in found[lang["code"]].items():
            rec = raw.get(asin)
            if not rec:
                continue
            rec["last_seen"] = today
            rec["missing_days"] = 0
            rec["active"] = True
            if not rec.get("author") and card.get("author"):
                rec["author"] = card["author"]
            seen_today += 1

    codes_run = {l["code"] for l in langs}
    for asin, rec in raw.items():
        if rec.get("lang") not in codes_run and not str(rec.get("lang", "")).startswith(("简", "繁")):
            continue
        if rec.get("last_seen") != today:
            rec["missing_days"] = rec.get("missing_days", 0) + 1
            if rec["missing_days"] >= 3:
                rec["active"] = False

    stale = [a for a, r in raw.items() if r.get("active") and r.get("price_checked") != today]
    random.shuffle(stale)
    stale = stale[:args.verify]
    if stale:
        log(f"step 3/3 re-verify {len(stale)} existing books")
        for asin, detail in run_detail_rounds(stale, args.workers, 0, 0).items():
            rec = raw[asin]
            rec["price_checked"] = today
            if not detail["free"]:
                rec["active"] = False
                log(f"  no longer free: {rec['title'][:40]}")
                continue
            rec["rating"] = detail["rating"] or rec.get("rating", "")
            rec["reviews"] = detail["reviews"] or rec.get("reviews", 0)

    published = publish(raw)
    meta = {
        "updated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "date": today,
        "total": len(published),
        "added_today": added,
        "seen_today": seen_today,
        "langs": [{"code": l["code"], "label": l["label"],
                   "count": sum(1 for b in published if b["lang"] == l["code"])} for l in LANGS],
    }
    log(f"publish: {len(published)} books, +{added} today")
    if args.dry_run:
        log("dry run, nothing written")
        return 0
    save_json(RAW, raw)
    save_json(BOOKS_OUT, published)
    save_json(META_OUT, meta)
    log("done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
