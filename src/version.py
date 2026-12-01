#!/usr/bin/env python3
"""
應用程式版本號 — 全專案唯一真相來源。

── 為什麼需要這支模組 ──────────────────────────────────────────────
`docs/TODO.md` 技術債 #11：前端資源的 cache-busting 版號 `?v=` 原本**手寫在
index.html 兩處**（stylesheet 與 app.js），改版時只要漏改一處，使用者的瀏覽器
就會沿用舊的快取檔案，回報「新功能沒出現」——沒有錯誤訊息、沒有 log，
是 TODO 自評「最難查」的一種故障。而且當時全專案**沒有任何版本常數**，
連個可以對照的來源都沒有。

現在 index.html 改用 `{{ app_version }}` 佔位符，由 `web/app.py` 在回應時
替換（見該檔 `_render_index()`）。要發版就只改這裡一個數字。

── 版號規則（什麼情況要 +1）────────────────────────────────────────
採 Semantic Versioning（semver.org）的 MAJOR.MINOR.PATCH，
對應 docs/CHANGELOG.md 的版本。

⚠️ **判準是「對使用者的相容性影響」，不是「這次改了多少東西」。**
改一整天但只是把既有功能變好用，那是 PATCH；改三行卻讓舊設定檔失效，
那是 MAJOR。憑「感覺改很多」跳 MINOR 是最常見的誤用。

  MAJOR  **不相容**：使用者升級後，原本能用的東西會壞掉。
         · config.json 格式改變，舊設定檔無法沿用
         · 移除既有功能（某個 CLI 指令或頁面不見了）
         · 操作流程根本改變，使用者原本的做法不再適用
         （目前為止 0 次）

  MINOR  **新增功能**，且向後相容：使用者「多了什麼可以做」。
         · 新頁面／新面板         例：系統狀態頁的版本面板
         · 新 CLI 指令或參數       例：`s <ch>`、`--version`
         · 新 API 端點            例：GET /api/version
         · 支援新硬體或新通訊功能

  PATCH  **沒有新東西**，且向後相容：能做的事跟上一版一模一樣。
         · 修 bug
         · 文案、樣式、版面調整
         · 效能改善、重構
         · **既有功能的可用性改進** ← 最容易被誤判成 MINOR
           例：把救援面板搬到更顯眼的位置、加一個捲過去的按鈕。
           使用者不會因此「多了什麼可以做」，只是更容易找到本來就有的
           東西——這是 PATCH，不是 MINOR。

三條機械規則（semver 規範，無例外）：
  1. 任一段 +1，右邊全部歸零：4.16.2 → 4.17.0，**不是** 4.17.2
  2. 版號只能往上，不可重複使用
  3. 同一版含多種變更時**取最高的那一段**（有新功能又有修 bug → MINOR）

**鐵則：只要動到 `web/templates/` 或 `web/static/` 底下任何檔案，就一定要進版**
（至少 PATCH）。前端資源的快取鍵是這個字串，不進版的話使用者的瀏覽器會繼續
用舊的 style.css／app.js——症狀是「新功能沒出現」，沒有錯誤訊息也沒有 log，
是 TODO 自評最難查的一類故障。只改 Python 而沒動前端時，才可以不進版。

判斷不了 MINOR 還 PATCH 時**選 PATCH**：低估只是版號不精確，高估會讓
「MINOR」這個訊號失去意義——每次都跳 MINOR 的話，使用者就無從得知
哪一版真的多了功能。

註：semver 原本是為函式庫設計的（相容性指的是 API 對呼叫端的相容性）。
本專案是終端使用者的應用程式，因此「相容性」的對象換成**使用者、設定檔、
設備**，判準精神相同。

── 5.0.0 是刻意的例外（2026-09-08）──────────────────────────────
`4.16.10 → 5.0.0` **不是**上述相容性判準的結果——打包沒有讓任何舊東西
失效，設定檔格式沒變，功能一個都沒少。這是專案負責人決定的**里程碑版號**：
交付形式從「原始碼 + Python 環境」變成「一個 exe」，面向的使用者也從
開發者變成現場人員，用 5.0 標記這個分界。

往後仍照上面的規則走（5.0.1、5.1.0…）。里程碑跳版是人的決定，不是規則
推導得出來的東西，所以只有在專案負責人明說時才這樣做。

── 為什麼版號之外還需要 commit hash ────────────────────────────────
`__version__` 是**手寫**的。打包產物只有 Web UI 一支（同一份 Analysis 輸出
正式版與診斷版兩個變體：`Caparoc_controller_v<版號>.exe`（無 console，交付）／
`-console.exe`（內部診斷）），
CLI 不打包、一律從原始碼執行。版號仍會出現兩種對不上的情況：

  - 版號相同但程式碼不同：改完忘了進版就重打包
  - 工作區不乾淨時打包：產物裡有未 commit 的改動（hash 會帶 `-dirty`）

版號只能表達「語意上是哪一版」，無法定位「究竟是哪次改動打包的」。
`BUILD_HASH` 補的就是這段精度：打包當下把 git commit hash 烙進產物，
現場回報問題時可精確還原當時的程式碼。

⚠️ 不要在這裡 import 任何專案模組。本模組被 `web/app.py` 與打包腳本
（Phase 5.3）共用，必須保持零相依，才能在任何情境下安全載入。
"""

import subprocess
import sys
from pathlib import Path

__version__ = "5.5.3"

# 前端靜態資源的 cache-busting 版號。目前與應用程式版本一致；
# 若日後需要在不進主版號的情況下強制前端更新，可在此獨立調整。
#
# ⚠️ 刻意**不含** BUILD_HASH：快取鍵一旦跟著 hash 走，每次重新打包都會讓
# 使用者重抓全部前端資源，即使前端一個字都沒改。版號才是「前端變了沒」的
# 正確語意，hash 是給人追程式碼用的。
ASSET_VERSION = __version__


def _build_info_path() -> Path:
    """
    `_build_info.txt` 的位置。

    它是**內嵌資源**（跟著執行檔走、唯讀），不是外部資料——frozen 時必須指向
    `sys._MEIPASS`，指到 exe 旁邊會永遠讀不到。這裡刻意重複一小段 paths.py 的
    frozen 判斷，而非 `import paths`：本模組的零相依約束（見檔頭）是為了讓它
    能在任何載入順序下安全使用，包括 paths 本身尚未就緒的情境。
    """
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / "_build_info.txt"   # type: ignore[attr-defined]
    return Path(__file__).resolve().parent / "_build_info.txt"


def _read_build_hash() -> str:
    """
    取得建置當下的 git commit hash（短格式）。

    來源依情境而定，**不是固定順序**：

      · frozen：只讀 `_build_info.txt`。exe 裡沒有 .git，使用者機器上也不會有
        這個 repo；而且 exe 可能剛好被放在某個無關的 git 專案底下，去戳 git
        會回報出一個完全不相干的 hash。
      · 開發模式：只問 `git rev-parse`，**刻意不讀 `_build_info.txt`**。

    ⚠️ 開發模式為什麼要跳過 `_build_info.txt`：
    那個檔案是**打包產物**，由 `packaging/write_build_info.py` 寫進原始碼樹，
    打包完不會有人清掉（它在 .gitignore 裡，連 `git status` 都看不到它）。
    先前這裡讓檔案優先於 git，結果是**只要打包過一次，開發模式的 hash 就永遠
    凍結在當時那一次**——之後不管再 commit 幾次，畫面上都還是舊 hash，
    甚至一直掛著打包當下的 `-dirty` 標記。而 hash 存在的唯一理由就是定位
    「現在跑的是哪份程式碼」，凍結的 hash 比沒有 hash 更糟：它會說謊。
    開發模式下 git 本來就在，即時查詢才是正確答案。

    兩者都失敗時回 "unknown" 而非 raise：版號顯示不到不該讓程式起不來，
    這支模組在 import 期間就會被呼叫（見下方 BUILD_HASH）。
    """
    if getattr(sys, "frozen", False):
        try:
            text = _build_info_path().read_text(encoding="utf-8").strip()
            if text:
                return text
        except OSError:
            pass
        return "unknown"

    try:
        # cwd 綁在本檔案所在目錄，不受呼叫端的工作目錄影響。
        # timeout 是必要的——git 若因故卡住（網路磁碟上的 repo、index.lock
        # 被佔用），不能讓它卡死程式啟動。
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=Path(__file__).resolve().parent,
            capture_output=True, text=True, timeout=3,
        )
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass

    return "unknown"


BUILD_HASH: str = _read_build_hash()

# 給人看的完整版本字串：`4.15.0 (a1b2c3d)`。
# hash 不明時退化成純版號，不顯示 "(unknown)" 這種只會造成疑慮的雜訊。
VERSION_STRING: str = (
    f"{__version__} ({BUILD_HASH})" if BUILD_HASH != "unknown" else __version__
)
