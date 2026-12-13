# 免费 Kindle 电子书 · 每日更新

每天自动收集 amazon.com 上标价 $0.00 的多语言 Kindle 电子书（中文、日本語、한국어、Français、Deutsch、Español、Italiano、Português、Русский、Nederlands、العربية、हिन्दी），生成一个亚马逊风格的静态站点。

线上地址：https://dwwjshshw.github.io/

- 站点：`site/index.html`（纯静态，无构建步骤）
- 数据：`site/data/books.json`、`site/data/meta.json`
- 全量存档：`data/raw.json`（含已下架/转收费的书，用于增量对比）
- 抓取脚本：`crawler/collect.py`（Python 3.10+，只用标准库 + curl）

## 工作原理

1. **列表页**：按 `crawler/langs.py` 里每种语言的分类节点（Kindle eBooks → Foreign Languages → 各语言）按"热度"和"上新"两种排序翻页，再加每种语言的母语关键词搜索，全部带 `p_36:-0`（价格 ≤ 0）过滤。官方分类本身并不完整，关键词一轮用来补被归到其它分类的书。
2. **新书**：只有从没见过的 ASIN 才打开商品页，抓简介、作者、封面、语言、出版社、页数、评分，并**再次核验价格确实是 0**（亚马逊的价格筛选并不严格，会混进收费书）。
3. **老书**：只更新列表页字段；连续 3 天没出现在免费列表里的标记 `active=false`，从站点移除。
4. **复核**：每天随机抽 25 本老书重新打开商品页，确认仍然免费。
5. **发布**：按封面图去重（同一本书的英文名/中文名版本会合并），用标题文字（假名、谚文、西里尔、阿拉伯、天城文）纠正亚马逊偶尔标错的语言，输出 `books.json`。

请求失败会重试 5 次（退避 5s→20s→60s→180s→300s）；整批抓不到时等 30 分钟再来一轮，默认最多 3 轮（`--retry-rounds` / `--retry-wait` 可调）。

任何一步被亚马逊限流（返回空页面 / 验证码），脚本会**保留上一次的数据并返回非 0 退出码**，所以线上站点不会变成空白页，但 GitHub Actions 会标红提醒。

## 本地运行

```bash
# 只用现有数据重新生成站点文件（不联网）
python3 crawler/collect.py --publish-only

# 完整增量抓取（默认 48 页/排序，4 并发）
python3 crawler/collect.py --pages 48 --workers 4 --verify 25

# 小范围试跑，不写文件
python3 crawler/collect.py --pages 1 --max-new 3 --verify 0 --dry-run

# 本地预览
cd site && python3 -m http.server 8765
# 打开 http://127.0.0.1:8765
```

## 部署

站点跑在 GitHub Pages（用户站仓库 `dwwjshshw.github.io`），由 `.github/workflows/pages.yml` 构建和发布：

- `push` 到 `main`：只重新部署现有数据；
- `schedule`（每天 22:00 UTC / 北京时间 06:00）或手动 `Run workflow`：先抓数据、提交，再部署。

Pages 需要在仓库 Settings → Pages 里把 Source 设为 **GitHub Actions**（本仓库已配置好）。

## 已知限制

- 亚马逊没有公开的"中文书"总目录，抓取范围受分类页和关键词覆盖限制，做不到数学意义上的"全部"。
- 免费书随时可能改回收费；站点只保证"收集时标价 $0.00"，点进去以亚马逊页面为准。
- 亚马逊对爬虫有反制，机房 IP（包括 GitHub Actions）比家用宽带更容易被拦。被拦时脚本不会破坏数据，但如果连续多天失败，需要换运行环境（本地定时任务或代理）。
- 抓取仅供个人整理使用，请控制频率并遵守亚马逊的服务条款。

## 数据字段

`books.json` 是数组，每条：

| 字段 | 说明 |
| --- | --- |
| `asin` / `url` | 亚马逊商品 ID 与链接 |
| `title` / `author` | 书名、作者 |
| `cover` / `thumb` | 封面原图 / 缩略图 |
| `desc` | 内容简介（商品页原文） |
| `lang` | 简体 / 繁体 |
| `cat` | 站点分类（按亚马逊分类 + 标题关键词推断） |
| `publisher` / `date` / `pages` | 出版社、出版日期、页数 |
| `rating` / `reviews` | 评分、评价数 |
| `first_seen` / `last_seen` | 首次/最近一次确认免费 |
