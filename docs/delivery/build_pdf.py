#!/usr/bin/env python3
"""
把 DELIVERY_MANUAL.md 轉成交付用 PDF。

用法（在專案根目錄）：
    uv run --with markdown --with pypdf python docs/delivery/build_pdf.py

markdown／pypdf 只在執行時臨時載入，不寫進專案相依套件。
PDF 由系統內建的 Microsoft Edge（找不到時用 Chrome）以無頭模式列印。

── 流程 ─────────────────────────────────────────────────────────────
1. Markdown → HTML，前面加上封面與目錄，套用 print.css
2. 第一次列印：目錄頁碼留空，讓 Edge 產生 PDF 書籤（--generate-pdf-document-outline）
3. 用 pypdf 讀書籤，得到每個 h1/h2 實際落在第幾頁
4. 把頁碼填回目錄，第二次列印成最終 PDF
   目錄的頁數兩次相同（頁碼只佔原本留好的固定寬度），所以讀到的頁碼不會因填入而位移。

產出：output/CAPAROC Breaker Controller_DELIVERY MANUAL_v<版本>.pdf
"""
import datetime as _dt
import html
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import markdown
from pypdf import PdfReader

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
SRC_MD = HERE / "DELIVERY_MANUAL.md"
CSS = HERE / "print.css"
OUT_DIR = ROOT / "output"

PRODUCT = "CAPAROC Breaker Controller"
DOCTYPE = "DELIVERY MANUAL"


def read_version() -> str:
    text = (ROOT / "src" / "version.py").read_text(encoding="utf-8")
    m = re.search(r'^__version__\s*=\s*"([^"]+)"', text, re.M)
    if not m:
        sys.exit("找不到 src/version.py 的 __version__")
    return m.group(1)


def find_browser() -> str:
    # Chrome 優先：它會等 PDF 寫完才結束。Edge 的啟動程式會先返回、PDF 稍後才寫出，
    # 由 print_pdf() 的等待迴圈處理。
    candidates = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]
    for c in candidates:
        if Path(c).exists():
            return c
    found = shutil.which("msedge") or shutil.which("chrome")
    if not found:
        sys.exit("找不到 Microsoft Edge 或 Google Chrome，無法列印 PDF")
    return found


def render_body(md_text: str):
    md = markdown.Markdown(extensions=["tables", "fenced_code", "md_in_html", "toc"],
                           extension_configs={"toc": {"toc_depth": "1-2"}})
    body = md.convert(md_text)
    return body, md.toc_tokens


def flatten_toc(tokens):
    """toc_tokens（巢狀）→ [(level, id, name)]，只取 h1/h2。"""
    out = []
    for t in tokens:
        out.append((t["level"], t["id"], html.unescape(t["name"])))
        for c in t.get("children", []):
            if c["level"] <= 2:
                out.append((c["level"], c["id"], html.unescape(c["name"])))
    return out


def build_html(body: str, toc, pages: dict, version: str, date: str) -> str:
    items = []
    for level, hid, name in toc:
        p = pages.get(name, "")
        items.append(
            f'<li class="l{level}"><a href="#{hid}"><span class="t">{html.escape(name)}</span>'
            f'<span class="dots"></span><span class="p">{p}</span></a></li>')
    css = CSS.read_text(encoding="utf-8").replace(
        "__RUNNING_TITLE__", f"{PRODUCT} · {DOCTYPE} v{version}")
    return f"""<!doctype html>
<html lang="zh-Hant-TW"><head><meta charset="utf-8">
<title>{PRODUCT} {DOCTYPE} v{version}</title>
<base href="{HERE.as_uri()}/">
<style>{css}</style></head>
<body>
<section class="cover">
  <p class="product">{PRODUCT}</p>
  <p class="doctype">{DOCTYPE}</p>
  <div class="rule"></div>
  <div class="meta"><b>版本</b>v{version}<br><b>日期</b>{date}</div>
</section>
<nav class="toc"><h1 id="toc">目錄</h1><ol>{''.join(items)}</ol></nav>
<main>{body}</main>
</body></html>"""


def print_pdf(browser: str, html_path: Path, pdf_path: Path):
    # 獨立的 user-data-dir：Edge 已在背景執行時，沒有它的話指令會被轉交給
    # 既有行程後立即結束，PDF 根本不會產生
    profile = html_path.parent / "browser-profile"
    cmd = [browser, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
           f"--user-data-dir={profile}", "--no-first-run", "--disable-extensions",
           "--generate-pdf-document-outline", "--run-all-compositor-stages-before-draw",
           "--virtual-time-budget=10000",
           f"--print-to-pdf={pdf_path}", html_path.as_uri()]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=180)
    # 等檔案出現且大小穩定（Edge 會在啟動程式返回後才寫檔）
    last, stable = -1, 0
    for _ in range(240):
        size = pdf_path.stat().st_size if pdf_path.exists() else 0
        stable = stable + 1 if size and size == last else 0
        if stable >= 4:
            return
        last = size
        time.sleep(0.25)
    sys.exit(f"列印失敗：{pdf_path} 沒有產生")


def outline_pages(pdf_path: Path) -> dict:
    """讀 PDF 書籤 → {標題: 頁碼(1 起算)}。同名標題取第一次出現。"""
    reader = PdfReader(str(pdf_path))
    pages = {}

    def walk(nodes):
        for n in nodes:
            if isinstance(n, list):
                walk(n)
                continue
            title = re.sub(r"\s+", " ", n.title).strip()
            pages.setdefault(title, reader.get_destination_page_number(n) + 1)

    walk(reader.outline)
    return pages


def main():
    # Windows 終端機預設 cp950，印中文訊息會變亂碼
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    version = read_version()
    date = _dt.date.today().strftime("%Y-%m-%d")
    browser = find_browser()
    body, tokens = render_body(SRC_MD.read_text(encoding="utf-8"))
    toc = flatten_toc(tokens)

    OUT_DIR.mkdir(exist_ok=True)
    final_pdf = OUT_DIR / f"{PRODUCT}_{DOCTYPE}_v{version}.pdf"

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        page_html = tmp / "manual.html"

        # 第一次：取得各標題頁碼
        page_html.write_text(build_html(body, toc, {}, version, date), encoding="utf-8")
        draft = tmp / "draft.pdf"
        print_pdf(browser, page_html, draft)
        found = outline_pages(draft)
        pages = {name: found.get(re.sub(r"\s+", " ", name).strip(), "") for _, _, name in toc}
        missing = [n for n, p in pages.items() if p == ""]
        if missing:
            print(f"⚠️  書籤中找不到 {len(missing)} 個標題，目錄頁碼留空：{missing[:5]}")

        # 第二次：填入頁碼
        page_html.write_text(build_html(body, toc, pages, version, date), encoding="utf-8")
        print_pdf(browser, page_html, final_pdf)

    total = len(PdfReader(str(final_pdf)).pages)
    print(f"✅ {final_pdf}（{total} 頁）")


if __name__ == "__main__":
    main()
