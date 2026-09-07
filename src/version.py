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
`__version__` 對應 docs/CHANGELOG.md 的版本，語意為 MAJOR.MINOR.PATCH。

  MAJOR  不相容的變更：設定檔格式改了、既有 API 語意變了、
         使用者必須做些什麼才能繼續用。目前為止沒發生過。
  MINOR  新增功能：新頁面／新面板、新 CLI 指令、新 API 端點。
  PATCH  修 bug、文案與樣式調整、重構。使用者看得到差異但沒有新東西。

**鐵則：只要動到 `web/templates/` 或 `web/static/` 底下任何檔案，就一定要進版**
（至少 PATCH）。前端資源的快取鍵是這個字串，不進版的話使用者的瀏覽器會繼續
用舊的 style.css／app.js——症狀是「新功能沒出現」，沒有錯誤訊息也沒有 log，
是 TODO 自評最難查的一類故障。只改 Python 而沒動前端時，才可以不進版。

判斷不了 MINOR 還 PATCH 時選 PATCH：版號跳太多只是不精確，跳太少才會有人
拿著舊快取回報幽靈 bug。

── 為什麼版號之外還需要 commit hash ────────────────────────────────
`__version__` 是**手寫**的，而 Web 與 CLI 是**兩個各自獨立打包的 exe**
（`caparoc.exe` / `caparoc_cli.exe`），兩者可能在不同時間點、不同 commit 上
被打包出去。於是版號會出現兩種對不上的情況：

  - 版號相同但程式碼不同：改完忘了進版就重打包
  - 版號不同但只有一邊更新：進了版卻只重打包 CLI，現場的 Web exe 仍是舊碼

版號只能表達「語意上是哪一版」，無法定位「究竟是哪次改動打包的」。
`BUILD_HASH` 補的就是這段精度：打包當下把 git commit hash 烙進產物，
現場回報問題時可精確還原當時的程式碼。

⚠️ 不要在這裡 import 任何專案模組。本模組被 `web/app.py` 與打包腳本
（Phase 5.3）共用，必須保持零相依，才能在任何情境下安全載入。
"""

import subprocess
import sys
from pathlib import Path

__version__ = "4.16.1"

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

    兩段式解析，順序不可調換：

      1. `_build_info.txt`——打包時寫入。**frozen 環境只有這條路可走**，
         因為 exe 裡沒有 .git 目錄，使用者的機器上也不會有這個 repo。
      2. `git rev-parse`——開發模式的即時查詢，省去每次改碼都要重跑腳本。

    兩者都失敗時回 "unknown" 而非 raise：版號顯示不到不該讓程式起不來，
    這支模組在 import 期間就會被呼叫（見下方 BUILD_HASH）。
    """
    info_path = _build_info_path()
    try:
        text = info_path.read_text(encoding="utf-8").strip()
        if text:
            return text
    except OSError:
        pass

    # frozen 環境沒有 .git，也不該去戳使用者機器上的任何 repo：exe 可能剛好被
    # 放在某個無關的 git 專案底下，那會回報出一個完全不相干的 hash。
    if getattr(sys, "frozen", False):
        return "unknown"

    try:
        # cwd 綁在本檔案所在目錄，不受呼叫端的工作目錄影響。
        # timeout 是必要的——git 若因故卡住（網路磁碟上的 repo、index.lock
        # 被佔用），不能讓它卡死程式啟動。
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=info_path.parent,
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
