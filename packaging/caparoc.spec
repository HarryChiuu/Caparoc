# -*- mode: python ; coding: utf-8 -*-
"""
CAPAROC 控制工具 — PyInstaller 打包設定（Phase 5.3）。

── 用法 ────────────────────────────────────────────────────────────
    .\\packaging\\build.ps1                      ← 建議：一鍵完成下面三步與檢查

    # 手動的話（一律用 uv run，確保用到專案 .venv）：
    uv sync --locked
    uv run python packaging/write_build_info.py   ← 不可省略，理由見下
    uv run pyinstaller packaging/caparoc.spec --noconfirm

產物（檔名帶版號，見下方 BASE_NAME）：
    dist/Caparoc_controller_v<版號>.exe          （無 console，正式交付版）
    dist/Caparoc_controller_v<版號>-console.exe  （有 console，內部診斷用，不交付）
    例：5.5.3 → dist/Caparoc_controller_v5.5.3.exe
（5.5.3 起改名：原本有 console 的不帶後綴、無 console 的帶 `-quiet`；
 因為只交付無 console 版，正式版改為不帶後綴，診斷版改加 `-console`。）
兩者共用同一份 Analysis（依賴只分析一次），差別只在 console 開關。

⚠️ **產物名稱是交付給現場的檔名，改了要同步三個地方**：本檔的兩個 `name=`、
docs/PACKAGING_SOP.md 的驗證步驟、以及現場既有的捷徑。2026-09-09 那次是
build 完再手動改名，導致 spec/SOP 都寫 `caparoc.exe` 而現場拿到的是
`Caparoc_controller.exe`——照 SOP 跑不出手上這份產物，驗證步驟也對不上檔名。

── 為什麼兩者都要出（2026-09-08 決定）─────────────────────────────
console=True 能看到啟動訊息、連線狀態、未捕捉例外的 traceback——現場
除錯的第一手線索；但雙擊會多跳一個黑視窗，可能被現場人員誤關或覺得
礙眼。console=False 乾淨，但這麼做**前提是**未捕捉例外不能無聲消失，
已在 src/logging_manager.py 補上 install_crash_logging()（sys.excepthook /
threading.excepthook 兩者都導進 log 檔）——這件事沒做完前不該出
無 console 版本，否則等於把診斷能力直接關掉。
兩個版本行為完全相同，只差看不看得到那個黑視窗，各自需要時對應著用。

── 🔴 一定要用專案 .venv 的 Python 打包（uv run）─────────────────
`_ctypes` / `_ssl` 依賴的 libffi、libssl-3-x64、libcrypto-3-x64 這幾個 DLL，
uv 的 CPython 放在 <python>\\DLLs，PyInstaller 預設就找得到；bz2／lzma／expat
已編進模組，不再有獨立 DLL。所以不需要任何 PATH 設定。

（conda 時代這些 DLL 在 <env>\\Library\\bin，漏掉 PATH 就會被漏收，build 不失敗
但 exe 啟動即 ImportError。2026-09-08 的事故，2026-11 改用 uv 後不再適用。）

仍然保留的檢查點：build 輸出**完全沒有** "Library not found" 才算成功；
packaging/build.ps1 會自動檢查，出現就中止。
若出現，代表某個 DLL 沒被收進去，exe 啟動時會報：

    ImportError: DLL load failed while importing _ssl: 找不到指定的程序。

── 🔴 為什麼要先跑 write_build_info.py ─────────────────────────────
下面的 datas 會收 `src/_build_info.txt`。那個檔案是打包產物、不進版控，
沒先產生的話 PyInstaller 會直接因找不到檔案而失敗。
它讓 exe 知道自己是哪個 commit 打包的（見 src/version.py）。
"""

import re
from pathlib import Path

# spec 執行時 __file__ 未定義，PyInstaller 提供 SPECPATH 指向本檔所在目錄
ROOT = Path(SPECPATH).parent          # noqa: F821  (SPECPATH by PyInstaller)

# ── 產物檔名帶版號 ──────────────────────────────────────────────────
# 為什麼要帶：dist/ 底下一旦累積多次打包的產物，光看檔名分不出哪支是哪一版，
# 交付時很容易拿錯——2026-09-15 就發生過現場拿到的 zip 裡裝的是舊版 exe。
# 檔名帶版號之後，新舊版是兩個不同的檔案，不會互相覆蓋也不會被搞混。
#
# 版號用 **正則從原始碼撈**，不 import src/version.py：那支模組在 import 期會
# 執行 git 查詢（_read_build_hash），在打包情境下既不需要也可能拖慢或失敗。
# 這裡只要那一個字串。
_VERSION_SRC = (ROOT / 'src' / 'version.py').read_text(encoding='utf-8')
_m = re.search(r'^__version__\s*=\s*"([^"]+)"', _VERSION_SRC, re.MULTILINE)
if not _m:
    raise SystemExit('無法從 src/version.py 解析 __version__，請確認格式為 __version__ = "x.y.z"')
APP_VERSION = _m.group(1)

BASE_NAME = f'Caparoc_controller_v{APP_VERSION}'


a = Analysis(
    [str(ROOT / 'web' / 'app.py')],
    pathex=[str(ROOT / 'src')],
    binaries=[],
    datas=[
        # ── 內嵌資源（跟著 exe 走、唯讀）──────────────────────────
        # 對應 src/paths.py 的 RESOURCE_DIR / sys._MEIPASS
        (str(ROOT / 'web' / 'templates'), 'web/templates'),
        (str(ROOT / 'web' / 'static'), 'web/static'),
        # 首次執行初始化的範本（Phase 5.4）：exe 旁沒有 config/ 時，
        # ensure_first_run_files() 從這裡複製出 config/config.json。
        (str(ROOT / 'config' / 'config.example.json'), 'config'),
        # 建置 commit hash。收到 _MEIPASS **根目錄**——version.py 的
        # _build_info_path() 就是去根目錄找它，收進子目錄會永遠讀不到。
        (str(ROOT / 'src' / '_build_info.txt'), '.'),
    ],
    hiddenimports=[],
    # hooks-contrib 已內建 hook-uvicorn / hook-websockets / hook-psutil，
    # pycomm3 是純 Python，都不需要 hiddenimports。
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # scapy（選配依賴，用於網卡列舉與 DHCP 救援）會連帶拖進
        # matplotlib/numpy/PIL/tkinter，體積從 21 MB 膨脹到 103 MB。
        # 這些是 scapy 的繪圖／GUI 週邊，本專案完全不用。
        'matplotlib', 'numpy', 'PIL', 'tkinter', '_tkinter',
        'IPython', 'watchfiles',
        # 5.5.3：exe 的網卡查詢改用 psutil，scapy 只剩 CLI 的 caparoc_ip_config.py
        # 使用（不打包）。排除後 unittest（只有 scapy.utils 引用）也隨之消失。
        # setuptools/_distutils_hack 只被 PyInstaller 的 pyi_rth_setuptools 掛鉤引用；
        # pydoc/pydoc_data 只被互動模式的 help() 引用——exe 皆用不到。
        # 依據見 docs/EXE_SIZE_REDUCTION_PLAN.md。
        'scapy', 'setuptools', '_distutils_hack', 'pydoc', 'pydoc_data',
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)                     # noqa: F821

# 共用參數：兩個 EXE 除了 name 與 console 之外完全一致，避免各寫一份、
# 改一處忘了改另一處。
_EXE_COMMON = dict(
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    # 由 packaging/make_icon.py 產生，與 web/static/favicon.svg 同一份圖形；
    # 要改圖改那支腳本，不要手改 .ico
    icon=str(ROOT / 'packaging' / 'caparoc.ico'),
)

exe_console = EXE(                    # noqa: F821
    pyz, a.scripts, a.binaries, a.datas, [],
    name=f'{BASE_NAME}-console',
    debug=False,
    console=True,      # 內部診斷用（不交付）：啟動訊息、連線狀態、未捕捉例外的 traceback
    **_EXE_COMMON,
)

exe_quiet = EXE(                      # noqa: F821
    pyz, a.scripts, a.binaries, a.datas, [],
    name=BASE_NAME,                    # 正式交付版不帶後綴
    debug=False,
    console=False,     # 正式交付版：雙擊無黑視窗
    **_EXE_COMMON,
)
