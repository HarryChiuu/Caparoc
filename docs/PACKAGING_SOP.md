# 打包 SOP — 在另一台主機上重建打包環境並產出執行檔

> **最後更新**: 2026-12-01（對應 v5.5.1；環境管理自 2026-11-04 起為 uv）

本文件給「手上有這個 repo、但機器上還沒有打包環境」的人照著做。
開發機上已經建好環境的話，直接跳到各平台的「每次打包」那一節。

> **PyInstaller 無法跨平台打包。**
> 它不是編譯器，做的事是把「當下這台機器、這個環境裡實際載入的直譯器與二進位
> 相依檔」原樣收進執行檔——Windows 收 `.pyd`/`.dll` 產出 PE 格式 exe，
> Linux 收 `.so` 產出 ELF 執行檔。
> 因此**要哪個平台的產物，就必須在哪個平台上執行打包**（WSL2 與 Linux
> container 都算 Linux）。原始碼不用改，改的只是「在哪裡跑打包指令」。

**打包的是什麼**：只有 Web UI（進入點 `web/app.py`）。`packaging/caparoc.spec`
用同一份 Analysis 產出兩支執行檔，差別只在有沒有 console 視窗，程式行為完全相同。
CLI（`src/caparoc_controller.py`）**不打包**，需要時從原始碼以 `uv run` 執行。

**相關檔案**

| 檔案 | 作用 |
|------|------|
| `packaging/build.ps1` | Windows 一鍵打包腳本（含全部檢查），**建議唯一入口** |
| `packaging/caparoc.spec` | PyInstaller 設定；產物檔名由 `src/version.py` 的 `__version__` 推導 |
| `packaging/write_build_info.py` | 把當下 commit hash 寫進 `src/_build_info.txt`（打包前必跑） |
| `packaging/make_icon.py` | 產生 `packaging/caparoc.ico` 與 `web/static/favicon.svg`（改圖示時才跑） |
| `pyproject.toml` / `uv.lock` / `.python-version` | 相依套件與 Python 版本（3.13.18）的唯一來源 |
| `requirements.txt` | 由 `uv export` 自動產生，只給無法安裝 uv 的機器備用（不含 dev 套件） |

---

## A. Windows 主機

產物（檔名帶版號，例：5.5.1 → `Caparoc_controller_v5.5.1.exe`）：

| 檔案 | 用途 |
|------|------|
| `dist/Caparoc_controller_v<版號>.exe` | 無 console，**正式交付版**（雙擊不跳黑視窗） |
| `dist/Caparoc_controller_v<版號>-console.exe` | 有 console，內部診斷用，不交付（看得到啟動訊息與 traceback） |

> 5.5.3 起改名：以前有 console 的不帶後綴、無 console 的帶 `-quiet`。

### A-1. 首次建置環境（每台機器只做一次）

**前置需求**
- uv（Python 由 uv 依 `.python-version` 自動下載，不需要先裝 Python）
- Git（`write_build_info.py` 與 `build.ps1` 都會呼叫 git）
- Npcap：**打包與 exe 執行都不需要**。5.5.3 起 exe 的網卡查詢改用 psutil，scapy 已排除在
  exe 之外（見 `docs/EXE_SIZE_REDUCTION_PLAN.md`）；只有從原始碼跑 CLI `caparoc_ip_config.py`
  的 scapy 監聽退路才需要，從 https://npcap.com 安裝。

```powershell
# 1. 安裝 uv（裝完要重開終端機）
winget install --id=astral-sh.uv -e

# 2. 取得原始碼
git clone <repo-url> Caparoc5
cd Caparoc5

# 3. 建立環境：下載 Python 3.13.18、建立 .venv、依 uv.lock 安裝
#    （dev 群組預設一起裝：pyinstaller、pytest、ruff）
uv sync

# 4. 驗證環境（應全部通過；項數會隨測試增加而變動，以實際輸出為準）
uv run pytest
```

<details>
<summary>不能安裝 uv 的機器（備用，不建議）</summary>

`requirements.txt` 是 `uv export --no-dev` 產生的，**只有執行期相依**，
打包與測試用的工具要另外裝，版本請對齊 `uv.lock`：

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m pip install pyinstaller==6.22.3 pytest==9.2.0
```

`build.ps1` 需要 uv，這種環境只能走 A-2 的手動步驟，並把其中的 `uv run`
換成 `.\.venv\Scripts\python -m`（例：`.\.venv\Scripts\python -m PyInstaller packaging/caparoc.spec --noconfirm`）。

</details>

### A-2. 每次打包

```powershell
.\packaging\build.ps1
```

**這是唯一建議的打包方式。** `build.ps1` 依序執行 7 個步驟，任一步不符就中止：

| 步驟 | 內容 |
|------|------|
| 1/7 檢查 uv 環境 | 確認有 uv；清掉殘留的 `VIRTUAL_ENV`／`CONDA_PREFIX`；`uv sync --locked`（lock 過期即失敗）；確認 Python 在專案 `.venv` 內 |
| 2/7 檢查 DLL | 確認 `<python>\DLLs` 有 libffi／libssl／libcrypto |
| 3/7 前端進版檢查 | `web/templates`、`web/static` 有未提交改動但 `src/version.py` 沒動 → 中止 |
| 4/7 工作區檢查 | `git status` 不乾淨 → 中止（hash 會帶 `-dirty`） |
| 5/7 測試 | `uv run pytest -q` |
| 6/7 建置 | `write_build_info.py` → PyInstaller；輸出存到 `%TEMP%\caparoc-build-<時間>.log`，出現 `Library not found` 即中止 |
| 7/7 驗證產物 | 兩支 exe 都存在、大小介於 5～60 MB；列出 `dist\` 內其他（舊版）exe 提醒勿交付錯檔 |

參數：

| 參數 | 用途 |
|------|------|
| `-SkipTests` | 略過 pytest（只在確定剛跑過時用） |
| `-Force` | 工作區不乾淨或前端未進版時仍繼續（只降為警告，hash 會帶 `-dirty`） |

<details>
<summary>手動三步驟（腳本壞掉時的退路，不建議平常使用）</summary>

```powershell
uv sync --locked                            # ← 確保套件與 uv.lock 一致
uv run python packaging/write_build_info.py # ← 不可省略，理由見下方 A-4
uv run pyinstaller packaging/caparoc.spec --noconfirm
```

⚠️ 手動跑就必須自己記得 A-5 的每一項檢查，以及「build 輸出零
`Library not found`」這個檢查點——漏掉不會有任何錯誤，只會產出一支
啟動即崩潰、或顯示錯誤 hash 的 exe。

⚠️ 在 Windows PowerShell 5.1 裡不要寫成 `uv run pyinstaller ... 2>&1 | Tee-Object`：
PyInstaller 的進度訊息走 stderr，5.1 會把每行包成錯誤紀錄，**成功的 build
也會被報成失敗**。要留 log 就用 `cmd /c "... > build.log 2>&1"`（`build.ps1` 的做法）。

</details>

### A-3. 🔴 一定要用專案 `.venv` 的 Python（`uv run`）

`_ctypes` / `_ssl` 依賴的 libffi、libssl-3-x64、libcrypto-3-x64，uv 的 CPython
放在 `<python>\DLLs`，PyInstaller 預設就找得到；bz2／lzma／expat 已編進模組，
不再有獨立 DLL。**不需要任何 PATH 設定**，也不需要啟用環境，一律 `uv run` 即可。

不要拿其他專案的 Python 或共用環境打包——它們不是依 `uv.lock` 建的，
套件版本與測試過的不一致。

✅ **檢查點**：build 輸出**完全沒有** `Library not found` 才算成功
（`build.ps1` 會自動檢查，出現就中止）。若出現，代表某個 DLL 沒被收進去，
exe 啟動時會報 `ImportError: DLL load failed while importing _ssl`。

> 歷史：conda 時代（2026-11-04 改用 uv 之前）這些 DLL 在 `<env>\Library\bin`，
> 漏設 PATH 就會被漏收——build 不失敗、exe 啟動即 ImportError（2026-09-08 事故）。
> 這個檢查點就是當時留下的。

**以下警告屬正常，可忽略**（不含 `Library not found` 字樣，不會觸發中止）：

```
WARNING: Hidden import "tzdata" not found!
```

- `tzdata` 是 hook 的選配 hidden import，本專案沒有用到 `zoneinfo`。
- 5.5.2 以前還會出現 `WARNING: Library wpcap.dll required via ctypes not found`（scapy 的 Npcap 相依）；
  5.5.3 起 spec 排除 scapy，這行不會再出現。若又出現，代表有程式重新 import 了 scapy，
  exe 會變大約 4 MB，請檢查。

### A-4. 🔴 為什麼要先跑 `write_build_info.py`

spec 的 `datas` 會收 `src/_build_info.txt`，那是打包產物、不進版控，
沒先產生的話 PyInstaller 會直接因找不到檔案而失敗。
它記下 `git rev-parse --short HEAD`（工作區不乾淨時加上 `-dirty`），
讓 exe 知道自己是哪個 commit 打包的（見 `src/version.py` 與 C 節）。

### A-5. 打包前的檢查清單

> ✅ 以下每一項 `build.ps1` 都會自動檢查並在不符時中止。
> 手動打包時才需要自己逐項確認。

- [ ] **動過 `web/templates/` 或 `web/static/` 就一定要進版**（至少 PATCH，改
      `src/version.py` 的 `__version__`）。前端資源的快取鍵是這個字串，不進版
      的話使用者瀏覽器會繼續用舊的 style.css／app.js——症狀是「新功能沒出現」，
      沒有錯誤訊息也沒有 log。
- [ ] `git status` 乾淨。工作區有未提交變更時 hash 會被標成 `-dirty`，
      現場回報問題時會拿著這個 hash 卻 checkout 不出對應的程式碼。
- [ ] `uv run pytest` 通過。

### A-6. 產物驗證

```powershell
Get-ChildItem dist\*.exe | Select-Object Name, Length, LastWriteTime
```

- 兩支 `Caparoc_controller_v<版號>*.exe` 都在，大小各約 **21 MB**。
  > 若膨脹到 100 MB 以上，代表 spec 的 `excludes` 沒生效，scapy 把
  > matplotlib／numpy／PIL／tkinter 一起拖進來了（`build.ps1` 超過 60 MB 即中止）。
- 檔名帶版號，新舊版不會互相覆蓋，`dist\` 會累積舊版 exe——**交付前確認拿的是
  這次的版號**。

實際啟動一次 `dist\Caparoc_controller_v<版號>-console.exe`（console 版），確認沒有
`ImportError`，且畫面上顯示的版號與 hash 正確。

### A-7. 程式圖示（只在改圖時需要）

spec 的 `icon=` 指向 `packaging/caparoc.ico`，它與網頁的 `web/static/favicon.svg`
都由 `packaging/make_icon.py` 從同一組幾何常數產生（不依賴 Pillow 等影像套件）：

```powershell
uv run python packaging/make_icon.py
```

- 要改圖就改這支腳本再重跑，**不要手改** `.ico` 或 `.svg`，否則分頁與 exe 圖示會不一致。
- `favicon.svg` 屬於 `web/static`，重跑後記得進版（A-5 第一項）。
- 換圖後檔案總管仍顯示舊圖是 Windows 的圖示快取，不是打包失敗；
  把 exe 改名或複製到別的資料夾就會看到新圖。

---

## B. Linux 主機

產物：`dist/Caparoc_controller_v<版號>`、`dist/Caparoc_controller_v<版號>-console`
（ELF 執行檔，無副檔名）。

> ⚠️ **本專案目前尚未在 Linux 上實際驗證過。** 下列流程是依現有程式碼推導的，
> 打包本身可行（spec 全用 `pathlib`／`SPECPATH`，沒有寫死 Windows 路徑或
> `.exe` 副檔名），但**執行期有兩處已知的平台差異需要先處理**，見 B-4。
> `build.ps1` 是 Windows 專用，Linux 上沒有對應腳本，A-5 的檢查要手動確認。

### B-1. 首次建置環境

**前置需求**：uv、Git（`libpcap` 只有從原始碼跑 CLI 的 scapy 監聽才需要；exe 不含 scapy）

```bash
# 1. 系統層相依（Debian/Ubuntu；其他發行版換成對應套件管理器）
sudo apt update
sudo apt install -y git curl libpcap0.8 net-tools
#   libpcap0.8 —— 只有 CLI caparoc_ip_config.py 的 scapy 監聽需要，只打包 exe 可省略
#   net-tools  —— 提供 arp 指令；很多新版發行版預設不裝（見 B-4）

# 2. 安裝 uv（裝完重開 shell 或依提示 source 環境）
curl -LsSf https://astral.sh/uv/install.sh | sh

# 3. 取得原始碼
git clone <repo-url> Caparoc5
cd Caparoc5

# 4. 建立環境：下載 Python 3.13.18、建立 .venv、依 uv.lock 安裝（含 dev 群組的 pyinstaller）
uv sync

# 5. 驗證環境
uv run pytest
```

不能安裝 uv 的話用 venv 也可以（與 A-1 備用做法相同，版本對齊 `uv.lock`）：

```bash
python3.13 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install pyinstaller==6.22.3 pytest==9.2.0
```

之後 B-2 的 `uv run` 換成在已啟用的 venv 裡直接執行 `python` / `pyinstaller`。

### B-2. 每次打包

```bash
uv sync --locked
uv run python packaging/write_build_info.py
uv run pyinstaller packaging/caparoc.spec --noconfirm
```

指令與 Windows 的手動步驟完全相同，只有 shell 換成 bash。
一律用 `uv run`，確保抓的是專案 `.venv` 裡的 `.so`，而非系統 Python 的。
`--locked` 讓 `uv.lock` 過期時直接失敗，而不是悄悄改 lock。

### B-3. 產物驗證

```bash
ls -lh dist/
./dist/Caparoc_controller_v<版號>     # 直接執行，確認沒有 ImportError
```

> **console 開關在 Linux 上沒有意義。** spec 裡 `console=False` 是
> Windows／macOS 的「雙擊不跳黑視窗」開關；Linux 從終端機執行本來就看得到
> stdout。兩支產物在 Linux 上行為實質相同，交付時給不帶後綴的正式版即可。

### B-4. ⚠️ Linux 上的已知行為差異（打包不會報錯，但功能會靜默失效）

這兩點跟「能不能打包」無關，是「打包出來的東西在 Linux 上能不能正確運作」。
要交付 Linux 版的話得先處理：

**1. ARP 後援探索會找不到裝置**

`src/caparoc_ip_core.py` 的 `arp_table()`（docstring 明寫「僅適用 Windows」）
取每行的 `parts[0], parts[1]` 當 IP 與 MAC，這是 Windows `arp -a` 的欄位排列。
Linux 的 `arp -a` 輸出格式不同（`hostname (ip) at mac ...`），每一行都會被
`is_valid_ip()`／MAC 格式檢查濾掉，回傳空 list。

程式碼本身有容錯（沒有 `arp` 指令 → 回空 list），所以**不會噴錯，只會
安靜地找不到裝置**。要支援的話得補 Linux 的解析分支，或改用 `ip neigh`。

**2. DHCP 救援需要綁定特權埠**

exe 的網卡列舉改用 psutil（5.5.3 起），不需要權限；但「新控制模組初始設定」要綁
UDP 67（< 1024 的特權埠），Linux 上需要 root 或 `CAP_NET_BIND_SERVICE`：

```bash
# 擇一：授予 capability（較安全，不用每次 sudo）
sudo setcap cap_net_bind_service+eip ./dist/Caparoc_controller_v<版號>

# 或直接用 sudo 執行
sudo ./dist/Caparoc_controller_v<版號>
```

沒給權限時各呼叫點會走 `try/except` 退路——一樣是**靜默降級**，
現場會表現為偵測時顯示「無法綁定 UDP port 67 於 …」。

---

## C. 兩平台共通：版號與 commit hash 的關係

- `__version__`（`src/version.py`）是**手寫**的，代表「語意上是哪一版」，
  也決定產物檔名與前端資源的快取鍵。
- `BUILD_HASH` 由 `write_build_info.py` 在打包當下烙進產物，代表
  「究竟是哪次改動打包的」。

兩者都需要，是因為版號不會自己跟著程式碼變：改完忘了進版就重打包，
就會出現「版號相同但程式碼不同」的兩支 exe；臨時改個參數就打包，產物則對不上
任何 commit（hash 會帶 `-dirty`）。現場回報問題時靠 hash 精確還原程式碼。

`src/_build_info.txt` 在 `.gitignore` 裡，打包後不會被清掉，連 `git status`
都看不到它。開發模式下 `version.py` 刻意**不讀**這個檔案而是即時問 git，
就是為了避免「打包過一次之後，開發模式的 hash 永遠凍結在當時」。
打包後的 exe 則相反：只讀內嵌的 `_build_info.txt`（spec 把它收在 `_MEIPASS` 根目錄），
不碰 git。
