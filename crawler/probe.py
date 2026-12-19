#!/usr/bin/env python3
"""快速探测：当前环境能不能正常访问亚马逊的搜索页和商品页。"""
import sys

from collect import UAS, is_block_page, log  # noqa: F401  (is_block_page 在 collect 里)
import subprocess

PROBES = [
    ("搜索页", "https://www.amazon.com/s?k=novel&i=digital-text&rh=p_36%3A-0",
     'data-component-type="s-search-result"'),
    ("分类页", "https://www.amazon.com/s?i=digital-text&rh=n%3A7735167011%2Cp_36%3A-0&s=price-asc-rank",
     'data-component-type="s-search-result"'),
    ("商品页", "https://www.amazon.com/dp/B00C4PGF80", 'id="productTitle"'),
]


def main():
    ok_all = True
    for label, url, need in PROBES:
        ok = False
        for ua in UAS[:3]:
            proc = subprocess.run(
                ["curl", "-sSL", "--compressed", "--max-time", "30", "-A", ua,
                 "-H", "Accept-Language: en-US,en;q=0.9",
                 "-w", "\n__CODE__:%{http_code}", url],
                capture_output=True, text=True, errors="ignore")
            body = proc.stdout or ""
            code = body.rsplit("__CODE__:", 1)[-1].strip() if "__CODE__:" in body else "?"
            body = body.rsplit("\n__CODE__:", 1)[0]
            good = code == "200" and need in body and not is_block_page(body)
            log(f"{label}: UA={ua[13:45]} code={code} len={len(body)} "
                f"{'OK' if good else 'BLOCKED'}")
            if good:
                ok = True
                break
        ok_all = ok_all and ok
    log("PROBE RESULT: " + ("ALL OK" if ok_all else "BLOCKED"))
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
