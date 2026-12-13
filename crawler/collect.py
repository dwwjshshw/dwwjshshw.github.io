#!/usr/bin/env python3
"""
每天增量收集 amazon.com 上免费的中文 Kindle 电子书。

策略：
  1. 抓中文分类的列表页（按价格升序 + 价格=0 过滤），得到"当前免费"的 ASIN 集合。
  2. 新出现的 ASIN 才去抓商品页（作者、简介、封面、语言、出版社、页数、评分），并核验价格确实是 0。
  3. 已在库里的书只更新列表页字段；连续 3 天没出现在免费列表里的标记为 inactive。
  4. 每天随机复核一部分老书的价格，防止免费状态过期。
  5. 输出 site/data/books.json（去重后的发布数据）和 meta.json。
"""
import argparse
import datetime as dt
import html
import json
import os
import random
import re
import sys
import time
import subprocess
from concurrent.futures import ThreadPoolExecutor

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(BASE, "data", "raw.json")
SITE = os.path.join(BASE, "site", "data")
BOOKS_OUT = os.path.join(SITE, "books.json")
META_OUT = os.path.join(SITE, "meta.json")

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
HEADERS = {
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

NODES = [("7735167011", "cn_simplified"), ("7588761011", "cn_fiction")]
KEYWORDS = [
    "繁體中文版", "简体中文版", "中文版", "古典名著", "中華傳世珍藏", "外研社双语读库",
    "四大名著", "论语", "道德经", "诗经", "唐诗", "宋词", "史记", "三国演义", "西游记",
    "红楼梦", "水浒传", "孙子兵法", "资治通鉴", "鲁迅", "老舍", "张爱玲", "金庸", "武侠",
    "玄幻", "修真", "穿越", "言情", "科幻", "悬疑", "推理", "儿童 绘本", "童话", "散文",
    "诗词", "传记", "哲学", "心理学", "经济学", "投资 理财", "编程", "中医", "养生",
    "菜谱", "佛教", "圣经", "瑜伽", "健身", "英语 学习", "考试", "法律", "军事",
    "历史 中国", "人工智能", "ChatGPT", "机器学习", "股票", "基金", "创业", "职场",
]


CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
TRAD_ONLY = set("們個這說國學會時對開關進來麼樣點沒為與後發現實體臺灣萬東車馬長門問間陽陰書寫讀語講認識覺聽華兒頭題風飛鳥魚龍鳳黃綠紅藍燈點鐘錢鐵銀銅陣隊際雜雞鴨鵝鷹麥麵黨龜")
SIMP_ONLY = set("们个这说国学会时对开关进来么样点没为与后发现实体台湾万东车马长门问间阳阴书写读语讲认识觉听华儿头题风飞鸟鱼龙凤黄绿红蓝灯点钟钱铁银铜阵队际杂鸡鸭鹅鹰麦面党龟")

STOP = {"Foreign Languages", "Foreign Language Fiction", "Foreign Language Nonfiction",
        "Foreign Language Study", "Chinese (Simplified)", "Chinese (Traditional)", "Chinese",
        "Kindle eBooks", "Books", "Kindle Store", "General", "Other", "Reference"}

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
    "Literary Criticism": "文学评论", "Asian": "亚洲研究", "China": "中国研究", "Geography": "地理",
    "Essays": "散文", "Anthologies": "选集", "Single Authors": "作家文集", "Christian Books & Bibles": "基督教",
    "Bibles": "圣经", "Buddhism": "佛教", "Islam": "伊斯兰教", "Psychology": "心理学",
    "Sociology": "社会学", "Economics": "经济学", "Marketing": "营销", "Management": "管理",
    "Investing": "投资", "Personal Finance": "理财", "Programming": "编程", "Databases": "数据库",
    "Networking": "网络", "Graphic Design": "设计", "Photography": "摄影", "Music": "音乐",
    "Architecture": "建筑", "Cooking by Ingredient": "烹饪", "Diets & Weight Loss": "减肥",
    "Exercise & Fitness": "健身", "Pets & Animal Care": "宠物", "Parenting": "育儿",
    "Mental Health": "心理健康", "Nursing": "护理", "Erotica": "成人", "Westerns": "西部",
    "Historical Fiction": "历史小说", "Short Stories": "短篇", "Classics": "经典",
    "Fairy Tales": "童话", "Military": "军事", "True Crime": "纪实犯罪", "Automotive": "汽车",
    "Aviation": "航空", "Railroads": "铁路", "Transportation": "交通", "Outdoors & Nature": "户外",
    "Weddings": "婚礼", "Aging": "养老", "Death & Grief": "生死", "Veterinary Medicine": "兽医",
    "Dentistry": "牙科", "Home Improvement": "家装", "Antiques & Collectibles": "收藏",
}

RULES = [
    ("国学经典", ["论语", "孟子", "中庸", "道德经", "庄子", "老子", "周易", "易经", "诗经", "礼记",
              "春秋", "孙子兵法", "三十六计", "古文观止", "国学", "四书五经", "传习录", "菜根谭",
              "三字经", "弟子规", "楚辞"]),
    ("旅行", ["旅行", "旅游", "攻略", "穷游", "自助游", "游记", "锦囊", "travel guide"]),
    ("历史", ["史记", "资治通鉴", "汉书", "三国志", "通史", "断代史", "中国史", "世界史", "历史",
            "王朝", "帝国", "战争史", "人物传记", "回忆录", "自传"]),
    ("宗教哲学", ["佛经", "佛教", "禅", "圣经", "古兰经", "哲学", "宗教", "灵修", "金刚经", "心经",
              "坛经", "基督教", "伊斯兰", "道教", "儒家", "逻辑学"]),
    ("计算机技术", ["编程", "程序", "算法", "python", "java", "javascript", "人工智能", "机器学习",
               "深度学习", "数据分析", "前端", "后端", "linux", "excel", "chatgpt", "代码",
               "软件开发", "数据库", "云计算"]),
    ("经管理财", ["经济", "管理", "投资", "理财", "股票", "基金", "创业", "营销", "财务", "金融",
              "商业", "职场", "领导力", "致富", "财富", "销售", "谈判"]),
    ("生活健康", ["养生", "中医", "健康", "菜谱", "食谱", "烹饪", "减肥", "健身", "瑜伽", "育儿",
              "美容", "家常菜", "饮食", "睡眠", "艾灸", "经络"]),
    ("语言学习", ["英语", "日语", "词汇", "语法", "口语", "雅思", "托福", "四六级", "词典", "字典",
              "双语", "翻译", "听力"]),
    ("童书", ["儿童", "绘本", "宝宝", "亲子", "少儿", "小学生", "幼儿园", "睡前故事", "童话", "寓言"]),
    ("文学小说", ["小说", "长篇", "短篇", "散文", "诗集", "词集", "文集", "名著", "演义", "故事集",
              "作品集", "选集", "文学", "诗歌", "随笔"]),
    ("社科人文", ["心理", "社会", "文化", "教育", "法律", "政治", "军事", "地理", "人类学", "传播",
              "新闻", "美学", "艺术", "伦理"]),
]


def log(*a):
    print(*a, flush=True)


def is_captcha(body):
    low = body[:200000].lower()
    return ("api-services-support@amazon.com" in low
            or "enter the characters you see below" in low
            or "<title>robot check" in low)


def fetch(url, tries=3, need=None):
    """用 curl 取页面：浏览器 UA + 正确的 TLS/压缩处理，比 urllib 更不容易被拦。"""
    cmd = ["curl", "-sSL", "--compressed", "--max-time", "45",
           "-A", UA, "-H", "Accept-Language: en-US,en;q=0.9",
           "-H", "Accept: text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
           "-w", "\n__HTTP_CODE__:%{http_code}", url]
    for attempt in range(tries):
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, errors="ignore", timeout=90)
        except subprocess.TimeoutExpired:
            log(f"  timeout {url[:80]}")
            time.sleep(3 + 4 * attempt)
            continue
        body = proc.stdout or ""
        code = ""
        if "__HTTP_CODE__:" in body:
            body, code = body.rsplit("\n__HTTP_CODE__:", 1)
            code = code.strip()
        ok = code == "200" and len(body) > 20000 and not is_captcha(body)
        if ok and need and need not in body:
            ok = False
        if ok:
            return body
        log(f"  retry {attempt + 1}/{tries} status={code} len={len(body)} {url[:80]}")
        time.sleep(4 + 5 * attempt + random.random() * 2)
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


def parse_listing(body, source):
    out = []
    for card in re.split(r'data-component-type="s-search-result"', body)[1:]:
        m = re.search(r'data-asin="([A-Z0-9]{10})"', card)
        if not m:
            continue
        asin = m.group(1)
        t = re.search(r"<h2[^>]*>(.*?)</h2>", card, re.S)
        title = html.unescape(re.sub(r"<[^>]+>", "", t.group(1))).strip() if t else ""
        img = re.search(r'<img[^>]*class="s-image"[^>]*src="([^"]+)"', card)
        author = ""
        am = re.search(r'<span class="a-size-base">by </span><span class="a-size-base">([^<]{1,80})</span>', card)
        if am:
            author = html.unescape(am.group(1)).strip()
        out.append({
            "asin": asin,
            "title": re.sub(r"\s+", " ", title),
            "author": author,
            "list_cover": img.group(1) if img else "",
            "source": source,
        })
    return out


def detail_url(asin):
    return "https://www.amazon.com/dp/" + asin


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
                       ("dbs_dp_rpi_r_d_book_details_ebook_pages", "Print length"),
                       ("dbs_dp_rpi_r_d_book_details_file_size", "File size")]:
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
    d["price_first"] = first
    d["free"] = (first == "0") or (first is None and "$0.00" in body)

    i = body.find("wayfinding-breadcrumbs")
    crumbs = []
    if i > 0:
        for _node, txt in re.findall(r'<a[^>]*node=(\d+)[^>]*>\s*([^<]{1,60})\s*</a>', body[i:i + 4000]):
            txt = html.unescape(txt).strip()
            if txt and txt not in ("Kindle Store", "Kindle eBooks", "Books"):
                crumbs.append(txt)
    d["crumbs"] = crumbs[:4]
    return d


def detect_lang(raw_title, byline, lang_field, title):
    s = raw_title + " " + byline + " " + (lang_field or "")
    if "Traditional Chinese" in s:
        return "繁体"
    if sum(1 for ch in title if ch in TRAD_ONLY) > sum(1 for ch in title if ch in SIMP_ONLY):
        return "繁体"
    return "简体"


def norm_title(t):
    t = re.sub(r"\s*\((?:Simplified |Traditional )?Chinese Edition\)\s*$", "", t)
    return re.sub(r"\s*\((?:Kindle Edition|English Edition)\)\s*$", "", t).strip()


def guess_cat(*parts):
    blob = " ".join(parts).lower()
    for name, kws in RULES:
        if any(k in blob for k in kws):
            return name
    return "其他"


def cat_for(d):
    det = d.get("details") or {}
    title = d["title"]
    crumbs = [c for c in (d.get("crumbs") or []) if c not in STOP]
    cat = CATMAP.get(crumbs[0], crumbs[0]) if crumbs else ""
    if re.search(r"travel guide|旅行|旅游|攻略|锦囊|穷游", title + " " + (d.get("desc") or "")[:120], re.I):
        cat = "旅行"
    if not cat:
        cat = guess_cat(title, (d.get("desc") or "")[:200], d.get("author", ""), det.get("Publisher", ""))
    return {"经管": "经管理财", "社科": "社科人文", "宗教": "宗教哲学", "计算机技术": "计算机",
            "Japanese": "语言学习"}.get(cat, cat)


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


def crawl_listings(pages, workers):
    tasks = []
    for node, tag in NODES:
        for sort in ("price-asc-rank", "review-rank"):
            for page in range(1, pages + 1):
                tasks.append((f"https://www.amazon.com/s?i=digital-text&rh=n%3A{node}"
                              f"%2Cp_36%3A-0&s={sort}&page={page}", tag))
    for kw in KEYWORDS:
        from urllib.parse import quote
        tasks.append((f"https://www.amazon.com/s?k={quote(kw)}&i=digital-text"
                      f"&rh=p_36%3A-0&s=price-asc-rank&page=1", "kw"))
    random.shuffle(tasks)

    found = {}
    lock = __import__("threading").Lock()

    def work(task):
        url, tag = task
        body = fetch(url, tries=2, need='data-component-type="s-search-result"')
        if not body:
            return 0
        items = parse_listing(body, tag)
        with lock:
            for it in items:
                found.setdefault(it["asin"], it)
        time.sleep(0.2 + random.random() * 0.5)
        return len(items)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for n, _ in enumerate(pool.map(work, tasks)):
            if (n + 1) % 20 == 0:
                log(f"  listings {n + 1}/{len(tasks)} asins={len(found)}")
    return found


def crawl_details(asins, workers, delay=0.3):
    out = {}

    def work(asin):
        body = fetch(detail_url(asin), tries=2, need='id="productTitle"')
        if not body:
            return asin, None
        try:
            d = parse_detail(asin, body)
        except Exception as exc:  # noqa: BLE001
            log(f"  parse error {asin}: {exc}")
            return asin, None
        time.sleep(delay + random.random() * 0.4)
        return asin, d

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for n, (asin, d) in enumerate(pool.map(work, asins)):
            if d:
                out[asin] = d
            if (n + 1) % 25 == 0:
                log(f"  details {n + 1}/{len(asins)} ok={len(out)}")
    return out


def build_record(asin, card, detail, today):
    det = detail["details"]
    title = norm_title(detail["title"] or card.get("title", ""))
    lang_field = det.get("Language", "")
    return {
        "asin": asin,
        "title": title,
        "author": detail["author"] or card.get("author", ""),
        "lang": detect_lang(detail["title"], detail["author"], lang_field, title),
        "publisher": det.get("Publisher", ""),
        "date": det.get("Publication date", ""),
        "pages": det.get("Print length", ""),
        "rating": detail["rating"],
        "reviews": detail["reviews"],
        "desc": detail["desc"],
        "cover": detail["cover"] or card.get("list_cover", ""),
        "cat": cat_for(detail),
        "first_seen": today,
        "last_seen": today,
        "price_checked": today,
        "active": True,
        "missing_days": 0,
    }


def publish(raw, today):
    books = []
    for b in raw.values():
        if not b.get("active"):
            continue
        if not b.get("title"):
            continue
        books.append(dict(b))

    # 同一本书的中文名/英文名版本共用一张封面，合并掉
    def rank(x):
        return (1 if CJK.search(x["title"]) else 0, x.get("reviews", 0), float(x.get("rating") or 0))

    by_img, singles = {}, []
    for b in books:
        key = img_id(b.get("cover"))
        if key:
            by_img.setdefault(key, []).append(b)
        else:
            singles.append(b)

    published = []
    for key, group in by_img.items():
        if len(group) >= 3:            # 出版社占位图，保留但不显示封面
            for b in group:
                b["cover"] = ""
                published.append(b)
        elif len(group) == 2:
            published.append(max(group, key=rank))
        else:
            published.append(group[0])
    published.extend(singles)

    best = {}
    for b in published:
        key = re.sub(r"[\s\-—·:：,，.。!！?？()（）\[\]【】\"'“”‘’]+", "", b["title"]).lower()
        if key not in best or rank(b) > rank(best[key]):
            best[key] = b
    published = list(best.values())
    published.sort(key=lambda b: (-float(b.get("rating") or 0), -b.get("reviews", 0), b["title"]))
    for b in published:
        b["url"] = "https://www.amazon.com/dp/" + b["asin"] + "/"
        b["thumb"] = re.sub(r"\._S[XY]\d+_\.", "._SY346_.", b["cover"]) if b["cover"] else ""
    return published


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pages", type=int, default=48, help="每个分类排序抓多少页列表")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--max-new", type=int, default=0, help="本次最多抓多少本新书（0 = 不限）")
    ap.add_argument("--verify", type=int, default=25, help="每天随机复核多少本老书")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--publish-only", action="store_true", help="只用本地数据重新生成站点文件，不联网")
    args = ap.parse_args()

    today = dt.date.today().isoformat()
    raw = load_raw()
    log(f"start {today}: {len(raw)} records in store")

    if args.publish_only:
        published = publish(raw, today)
        meta = {
            "updated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "date": today,
            "total": len(published),
            "added_today": 0,
            "seen_today": 0,
            "inactive": sum(1 for r in raw.values() if not r.get("active")),
        }
        save_json(BOOKS_OUT, published)
        save_json(META_OUT, meta)
        log(f"publish-only: {len(published)} books")
        return 0

    log("step 1/3 crawl listings")
    found = crawl_listings(args.pages, args.workers)
    log(f"  found {len(found)} free asins in listings")
    if not found:
        log("ERROR: 列表页一本都没抓到，可能是被亚马逊限流/拦截；保留旧数据，本次不写入。")
        return 2

    new_asins = [a for a in found if a not in raw]
    random.shuffle(new_asins)
    if args.max_new:
        new_asins = new_asins[:args.max_new]
    log(f"step 2/3 fetch details for {len(new_asins)} new asins")

    details = crawl_details(new_asins, args.workers) if new_asins else {}
    added = 0
    for asin, detail in details.items():
        if not detail["free"]:
            continue
        lang = detail["details"].get("Language", "")
        if "Chinese" not in lang and not CJK.search(detail["title"]):
            continue
        raw[asin] = build_record(asin, found[asin], detail, today)
        added += 1
    log(f"  added {added} books")

    seen_today = 0
    for asin, card in found.items():
        rec = raw.get(asin)
        if not rec:
            continue
        rec["last_seen"] = today
        rec["missing_days"] = 0
        rec["active"] = True
        if not rec.get("author") and card.get("author"):
            rec["author"] = card["author"]
        seen_today += 1

    for asin, rec in raw.items():
        if asin in found:
            continue
        rec["missing_days"] = rec.get("missing_days", 0) + 1
        if rec["missing_days"] >= 3:
            rec["active"] = False

    stale = [a for a, r in raw.items() if r.get("active") and r.get("price_checked") != today]
    random.shuffle(stale)
    stale = stale[:args.verify]
    if stale:
        log(f"step 3/3 re-verify {len(stale)} existing books")
        recheck = crawl_details(stale, args.workers)
        for asin, detail in recheck.items():
            rec = raw[asin]
            rec["price_checked"] = today
            if not detail["free"]:
                rec["active"] = False
                log(f"  no longer free: {rec['title'][:30]}")
                continue
            rec["rating"] = detail["rating"] or rec.get("rating", "")
            rec["reviews"] = detail["reviews"] or rec.get("reviews", 0)
            if detail["desc"] and len(detail["desc"]) > len(rec.get("desc", "")):
                rec["desc"] = detail["desc"]

    published = publish(raw, today)
    meta = {
        "updated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "date": today,
        "total": len(published),
        "added_today": added,
        "seen_today": seen_today,
        "inactive": sum(1 for r in raw.values() if not r.get("active")),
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
