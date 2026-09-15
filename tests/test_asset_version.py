#!/usr/bin/env python3
"""
前端資源版號（cache-busting `?v=`）單一真相來源的回歸測試。

── 為什麼需要這支測試 ──────────────────────────────────────────────
`docs/TODO.md` 技術債 #11：`?v=` 版號原本手寫在 index.html 兩處，改版漏改一處
就會讓使用者的瀏覽器沿用舊的 style.css／app.js，症狀是「新功能沒出現」，
而且**沒有錯誤訊息、沒有 log**——TODO 自評為最難查的一類故障。

2026-09-04 改為由 `src/version.py` 提供、`web/app.py` 在回應時替換。
本測試把「兩處是否同步」從人工複查變成自動偵測：

  1. index.html 不得再出現寫死的 app 版號（必須是 `{{ app_version }}` 佔位符）
  2. 佔位符必須真的被替換掉（不能把 `{{ app_version }}` 原樣送到瀏覽器）
  3. 兩個 app 資源拿到的版號必須一致，且等於 version.ASSET_VERSION

不需要實機、不需要網路。
"""
import re
import subprocess
import sys
import asyncio
import importlib
import importlib.util
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "src"))

import version as _version  # noqa: E402

_INDEX = _ROOT / "web" / "templates" / "index.html"

# style.css / app.js 是本專案自己的資源，版號必須跟著 ASSET_VERSION 走。
# vendor/ 底下的 chart.js、vue 等是第三方函式庫，`?v=` 是**函式庫自己的版本**，
# 與應用程式版號無關，刻意不納入檢查。
_APP_ASSET_RE = re.compile(r'/static/(?:css/style\.css|js/app\.js)\?v=([^"\']+)')


def _load_web_app():
    """web/ 不是 package，用 importlib 直接載入 app.py（與 test_demo_payload.py 同法）。"""
    sys.argv = ["app.py", "--demo"]          # 避免 import 時嘗試連線真實設備
    spec = importlib.util.spec_from_file_location("caparoc_web_app_ver", _ROOT / "web" / "app.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_index_template_has_no_hardcoded_app_version():
    """index.html 原始檔裡的 app 資源必須用佔位符，不得寫死版號。"""
    raw = _INDEX.read_text(encoding="utf-8")
    hardcoded = [v for v in _APP_ASSET_RE.findall(raw) if v != "{{ app_version }}"]
    assert not hardcoded, (
        f"index.html 仍有寫死的 app 資源版號 {hardcoded}；"
        "請改用 {{ app_version }}，版號只在 src/version.py 維護（TODO 技術債 #11）"
    )


def test_rendered_page_substitutes_placeholder():
    """實際回應不得把佔位符原樣送出——否則瀏覽器會拿 `?v={{ app_version }}` 當快取鍵。"""
    body = asyncio.run(_load_web_app().index()).body.decode("utf-8")
    assert "{{ app_version }}" not in body, "佔位符未被替換，_render_index() 可能失效"


def test_both_app_assets_share_the_single_source_version():
    """兩個 app 資源的版號必須一致，且等於 version.ASSET_VERSION。"""
    body = asyncio.run(_load_web_app().index()).body.decode("utf-8")
    found = _APP_ASSET_RE.findall(body)

    assert len(found) == 2, f"預期 style.css 與 app.js 各一個版號，實際找到 {found}"
    assert found[0] == found[1], f"兩處版號不一致：{found}——正是技術債 #11 的故障樣態"
    assert found[0] == _version.ASSET_VERSION, (
        f"頁面版號 {found[0]} 與 src/version.py 的 {_version.ASSET_VERSION} 不符"
    )


# ── 建置 commit hash（BUILD_HASH / VERSION_STRING）──────────────────────────
# Web 與 CLI 是兩個各自獨立打包的 exe，版號相同不代表程式碼相同。hash 補的是
# 「這支 exe 究竟是哪次改動打包的」這段精度，現場回報問題時據以還原程式碼。

def test_asset_version_excludes_build_hash():
    """
    前端快取鍵**不得**含 hash。

    含了的話，每次重新打包（即使前端一個字都沒改）都會讓所有使用者重抓
    style.css / app.js。版號才是「前端變了沒」的正確語意。
    """
    assert _version.ASSET_VERSION == _version.__version__, (
        f"ASSET_VERSION ({_version.ASSET_VERSION}) 應等於純版號 "
        f"({_version.__version__})，不可摻入 BUILD_HASH"
    )


def test_frozen_build_info_resolves_to_embedded_resource():
    """
    frozen 時 `_build_info.txt` 必須指向 `sys._MEIPASS`（內嵌資源）。

    這是本專案最容易犯的打包錯誤：指到 exe 旁邊（外部資料）會永遠讀不到，
    現場的 exe 顯示 hash 為 unknown，等於這個機制整個失效——而且**開發模式
    下完全看不出來**，因為兩個路徑在開發時是同一個目錄。
    """
    saved_exec = sys.executable
    had_frozen, had_meipass = hasattr(sys, "frozen"), hasattr(sys, "_MEIPASS")
    fake_mei = r"C:\FAKE\_MEI999" if sys.platform == "win32" else "/fake/_MEI999"
    try:
        sys.frozen = True                    # type: ignore[attr-defined]
        sys._MEIPASS = fake_mei              # type: ignore[attr-defined]
        sys.executable = str(Path(fake_mei).parent / "caparoc.exe")
        importlib.reload(_version)
        resolved = _version._build_info_path()
        assert resolved == Path(fake_mei) / "_build_info.txt", (
            f"frozen 時應指向 _MEIPASS，實際是 {resolved}"
        )
    finally:
        sys.executable = saved_exec
        if not had_frozen:
            delattr(sys, "frozen")
        if not had_meipass:
            delattr(sys, "_MEIPASS")
        importlib.reload(_version)


def test_frozen_without_build_info_reports_unknown_not_foreign_repo():
    """
    frozen 且讀不到 `_build_info.txt` 時必須回 "unknown"，不得去問 git。

    exe 可能被放在某個無關的 git 專案底下執行，那會回報出一個**完全不相干
    的 hash**——比誠實說 unknown 更糟，因為它看起來是可信的。
    """
    saved_exec = sys.executable
    had_frozen, had_meipass = hasattr(sys, "frozen"), hasattr(sys, "_MEIPASS")
    # ⚠️ 這個目錄必須**真的存在且在本 repo 內**，否則測試會失去意義：
    # 不存在的 cwd 會讓 subprocess 直接拋 NotADirectoryError，於是無論有沒有
    # frozen 短路都回 unknown，測試永遠通過。用 tests/ 自己（在 repo 內，
    # git 查得到 hash），這樣少了短路就會拿到真 hash 而失敗。
    inside_repo = str(Path(__file__).resolve().parent)
    try:
        sys.frozen = True                    # type: ignore[attr-defined]
        sys._MEIPASS = inside_repo           # type: ignore[attr-defined]
        sys.executable = str(Path(inside_repo) / "caparoc.exe")
        importlib.reload(_version)
        assert _version.BUILD_HASH == "unknown", (
            f"frozen 且無 build info 時應為 unknown，實際是 {_version.BUILD_HASH}"
        )
        assert _version.VERSION_STRING == _version.__version__, (
            "hash 不明時應退化成純版號，不顯示 (unknown) 這種雜訊"
        )
    finally:
        sys.executable = saved_exec
        if not had_frozen:
            delattr(sys, "frozen")
        if not had_meipass:
            delattr(sys, "_MEIPASS")
        importlib.reload(_version)


def test_dev_mode_ignores_stale_build_info_file():
    """
    開發模式必須**無視** `src/_build_info.txt`，一律以即時 git 為準。

    這個檔案是打包產物，打包完沒有人會清掉它——而且它在 .gitignore 裡，
    連 `git status` 都看不見。曾經的行為是「檔案優先於 git」，結果是只要
    打包過一次，開發模式的 hash 就永遠凍結在那一次，之後再 commit 幾次
    畫面都不變，還一直掛著當時的 `-dirty`。

    凍結的 hash 比沒有 hash 更糟：hash 的唯一用途是定位「現在跑的是哪份
    程式碼」，而它會**看起來可信地說謊**。
    """
    real = _version._build_info_path()
    saved = real.read_text(encoding="utf-8") if real.exists() else None
    try:
        real.write_text("deadbee-dirty", encoding="utf-8")
        importlib.reload(_version)
        assert _version.BUILD_HASH != "deadbee-dirty", (
            "開發模式讀到了 _build_info.txt——打包過一次後 hash 就會永遠凍結"
        )
        # 不只是「不等於」：應該真的是當下的 HEAD
        head = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(Path(__file__).resolve().parent),
            capture_output=True, text=True, timeout=10,
        )
        if head.returncode == 0 and head.stdout.strip():
            assert _version.BUILD_HASH == head.stdout.strip(), (
                f"開發模式應回報即時 HEAD {head.stdout.strip()}，"
                f"實際是 {_version.BUILD_HASH}"
            )
    finally:
        if saved is None:
            real.unlink(missing_ok=True)
        else:
            real.write_text(saved, encoding="utf-8")
        importlib.reload(_version)


def test_readme_does_not_restate_the_version_number():
    """
    README 不得自己寫一份版號。

    2026-09-15 的審視發現 README 同一份文件裡有兩個互相矛盾的版號
    （標頭 v4.16.10、開發里程碑 v4.15.0），而 src/version.py 當時已是 5.3.0——
    兩個都落後，而且 README 自己聲稱「唯一真相來源：src/version.py」，
    正是它違反的那一條。

    版號寫在文件裡沒有任何機制保證它會被更新，只會隨時間變成假資訊。
    要查版號的地方有三個都是活的：src/version.py、Web UI 的系統狀態頁、
    以及 CHANGELOG 的最新條目。

    註：CHANGELOG 刻意不納入檢查——它**應該**逐條記載版號，那是它的用途。
    """
    readme = (_ROOT / "README.md").read_text(encoding="utf-8")

    # 只抓「宣告本程式版本」的寫法：v4.16.10 / v5.3.0 這種獨立的三段式版號。
    # 依賴套件的版本（fastapi>=0.136.0）、vendor 函式庫版本（Vue 3.5.42）
    # 不在此列，故要求開頭是 v 且前面不是 >=/== 之類的比較運算子。
    hits = re.findall(r'(?<![=>~^\w.])v\d+\.\d+\.\d+', readme)
    assert not hits, (
        f"README.md 出現寫死的版號 {hits}；版號的唯一真相來源是 src/version.py，"
        f"README 請改為指向它（見本測試的 docstring）"
    )


def test_version_string_contains_version_and_hash():
    """開發模式下（repo 內）VERSION_STRING 應同時含版號與 hash。"""
    assert _version.__version__ in _version.VERSION_STRING
    if _version.BUILD_HASH != "unknown":
        assert _version.BUILD_HASH in _version.VERSION_STRING


if __name__ == "__main__":
    test_index_template_has_no_hardcoded_app_version()
    test_rendered_page_substitutes_placeholder()
    test_both_app_assets_share_the_single_source_version()
    test_asset_version_excludes_build_hash()
    test_frozen_build_info_resolves_to_embedded_resource()
    test_frozen_without_build_info_reports_unknown_not_foreign_repo()
    test_dev_mode_ignores_stale_build_info_file()
    test_version_string_contains_version_and_hash()
    test_readme_does_not_restate_the_version_number()
    print("PASS — 前端資源版號單一真相來源正常")
