# 打包 SOP — 在另一台主機上重建打包環境並產出執行檔

本文件給「手上有這個 repo、但機器上還沒有打包環境」的人照著做。
開發機上已經建好環境的話，直接跳到各平台的「每次打包」那一節。

> **PyInstaller 無法跨平台打包。**
> 它不是編譯器，做的事是把「當下這台機器、這個環境裡實際載入的直譯器與二進位
> 相依檔」原樣收進執行檔——Windows 收 `.pyd`/`.dll` 產出 PE 格式 exe，
> Linux 收 `.so` 產出 ELF 執行檔。
> 因此**要哪個平台的產物，就必須在哪個平台上執行打包**（WSL2 與 Linux
> container 都算 Linux）。原始碼不用改，改的只是「在哪裡跑打包指令」。

---

## A. Windows 主機

產物：`dist/Caparoc_controller.exe`（有 console，診斷用）、`dist/Caparoc_controller-quiet.exe`（無 console，現場交付用）。

### A-1. 首次建置環境（每台機器只做一次）

**前置需求**
- Anaconda 或 Miniconda
- Git
- Npcap（**選配**）—— 只有需要網卡列舉、PROFINET DCP 寫入設備 IP、新裝置 DHCP
  救援這些 Layer 2 功能時才要裝。缺少時各呼叫點都有 `try/except ImportError`
  退路，主功能不受影響。從 https://npcap.com 安裝。

```powershell
# 1. 取得原始碼
git clone <repo-url> Caparoc5
cd Caparoc5

# 2. 建立專屬環境（環境名為 caparoc，定義見 environment.yml）
conda env create -f environment.yml

# 3. 啟用環境
conda activate caparoc

# 4. 驗證環境（應全部通過；項數會隨測試增加而變動，以實際輸出為準）
python -m pytest
```

### A-2. 每次打包

```powershell
conda activate caparoc
.\packaging\build.ps1
```

**這是唯一建議的打包方式。** `build.ps1` 依序完成環境檢查、DLL 路徑前置、
前端進版檢查、工作區檢查、pytest、`write_build_info.py`、PyInstaller、
以及產物驗證——底下 A-3 ~ A-6 描述的每一項它都會自動擋下。

參數：

| 參數 | 用途 |
|------|------|
| `-SkipTests` | 略過 pytest（只在確定剛跑過時用） |
| `-Force` | 工作區不乾淨或前端未進版時仍繼續（hash 會帶 `-dirty`） |

<details>
<summary>手動三步驟（腳本壞掉時的退路，不建議平常使用）</summary>

```powershell
conda activate caparoc                      # ← 不可省略，理由見下方 A-3
python packaging/write_build_info.py        # ← 不可省略，理由見下方 A-4
pyinstaller packaging/caparoc.spec --noconfirm
```

⚠️ 手動跑就必須自己記得 A-5 的每一項檢查，以及「build 輸出零
`Library not found`」這個檢查點——漏掉不會有任何錯誤，只會產出一支
啟動即崩潰、或顯示錯誤 hash 的 exe。

</details>

**非互動式 shell（CI、腳本）裡 `conda activate` 報 `Run 'conda init'` 時**，
先掛載 conda 的 PowerShell hook：

```powershell
& "$env:USERPROFILE\anaconda3\shell\condabin\conda-hook.ps1"
conda activate caparoc
```

### A-3. 🔴 為什麼一定要先 `conda activate caparoc`

未啟用環境就打包，`_ctypes` / `_ssl` / `_bz2` / `pyexpat` 依賴的
**ffi.dll、libssl-3-x64.dll、libbz2.dll、libexpat.dll、liblzma.dll** 不會被收進去
——它們在 `<env>\Library\bin`，不在 `<env>\DLLs`。

build **不會失敗**，只吐幾行容易滑過去的警告：

```
WARNING: Library not found: could not resolve 'ffi.dll', ...
```

然後 exe 一啟動就死：

```
ImportError: DLL load failed while importing _ssl: 找不到指定的程序。
```

✅ **檢查點**：build 輸出**完全沒有** `Library not found` 才算成功。

⚠️ **Git Bash 的 `export PATH` 沒用**——Windows 解析 DLL 不吃 Git Bash 的路徑轉換。
要用 PowerShell 的 `conda activate`，真的不行才退而求其次手動加路徑：

```powershell
$env:Path = "<env>\Library\bin;<env>\Scripts;<env>;" + $env:Path
```

另外**不要拿 `sv` 環境打包**。它是開發機上與其他專案共用的環境，裝有
torch／ultralytics／opencv 等本專案完全不用的套件，而且沒有 PyInstaller。

### A-4. 🔴 為什麼要先跑 `write_build_info.py`

spec 的 `datas` 會收 `src/_build_info.txt`，那是打包產物、不進版控，
沒先產生的話 PyInstaller 會直接因找不到檔案而失敗。
它讓 exe 知道自己是哪個 commit 打包的（見 `src/version.py`）。

### A-5. 打包前的檢查清單

> ✅ 以下每一項 `build.ps1` 都會自動檢查並在不符時中止。
> 手動打包時才需要自己逐項確認。

- [ ] **動過 `web/templates/` 或 `web/static/` 就一定要進版**（至少 PATCH，改
      `src/version.py` 的 `__version__`）。前端資源的快取鍵是這個字串，不進版
      的話使用者瀏覽器會繼續用舊的 style.css／app.js——症狀是「新功能沒出現」，
      沒有錯誤訊息也沒有 log。
- [ ] `git status` 乾淨。工作區有未提交變更時 hash 會被標成 `-dirty`，
      現場回報問題時會拿著這個 hash 卻 checkout 不出對應的程式碼。
- [ ] `python -m pytest` 通過。

### A-6. 產物驗證

```powershell
Get-ChildItem dist\*.exe | Select-Object Name, Length, LastWriteTime
```

- 兩支檔案都在，大小各約 **21 MB**。
  > 若膨脹到 100 MB 以上，代表 spec 的 `excludes` 沒生效，scapy 把
  > matplotlib／numpy／PIL／tkinter 一起拖進來了。

實際啟動一次 `dist\Caparoc_controller.exe`（console 版），確認沒有 `ImportError`。

> `wpcap.dll` 相關的警告屬正常，可忽略——那是 scapy 的選配相依，
> 執行期缺少時有退路。

---

## B. Linux 主機

產物：`dist/Caparoc_controller`、`dist/Caparoc_controller-quiet`（ELF 執行檔，無副檔名）。

> ⚠️ **本專案目前尚未在 Linux 上實際驗證過。** 下列流程是依現有程式碼推導的，
> 打包本身可行（spec 全用 `pathlib`／`SPECPATH`，沒有寫死 Windows 路徑或
> `.exe` 副檔名），但**執行期有兩處已知的平台差異需要先處理**，見 B-4。

### B-1. 首次建置環境

**前置需求**：Miniconda（或 venv）、Git、`libpcap`（scapy 需要，對應 Windows 的 Npcap）

```bash
# 1. 取得原始碼
git clone <repo-url> Caparoc5
cd Caparoc5

# 2. 系統層相依（Debian/Ubuntu；其他發行版換成對應套件管理器）
sudo apt update
sudo apt install -y git libpcap0.8 net-tools
#   libpcap0.8 —— scapy 的 Layer 2 功能需要
#   net-tools  —— 提供 arp 指令；很多新版發行版預設不裝（見 B-4）

# 3. 建立環境
conda env create -f environment.yml
conda activate caparoc

# 4. ⚠️ 補裝 PyInstaller（理由同 Windows：environment.yml 裡是註解掉的）
pip install "pyinstaller>=6.22.2"

# 5. 驗證環境
python -m pytest
```

沒有 conda 的話用 venv 也可以：

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install "pyinstaller>=6.22.2"
```

### B-2. 每次打包

```bash
conda activate caparoc
python packaging/write_build_info.py
pyinstaller packaging/caparoc.spec --noconfirm
```

指令與 Windows 完全相同，只有 shell 換成 bash。
同樣建議在**已啟用的環境**裡打包——Linux 上 PyInstaller 通常能自動抓到
`.so`，但啟用環境才能確保抓的是 conda env 裡的版本而非系統 Python 的。

### B-3. 產物驗證

```bash
ls -lh dist/
./dist/caparoc          # 直接執行，確認沒有 ImportError
```

> **`Caparoc_controller-quiet` 在 Linux 上沒有意義。** spec 裡 `console=False` 是
> Windows／macOS 的「雙擊不跳黑視窗」開關；Linux 從終端機執行本來就看得到
> stdout。兩支產物在 Linux 上行為實質相同，交付時給 `dist/caparoc` 即可。

### B-4. ⚠️ Linux 上的已知行為差異（打包不會報錯，但功能會靜默失效）

這兩點跟「能不能打包」無關，是「打包出來的東西在 Linux 上能不能正確運作」。
要交付 Linux 版的話得先處理：

**1. ARP 後援探索會找不到裝置**

`src/caparoc_ip_core.py:304` 的 `arp_table()` 解析的是 Windows `arp -a` 的欄位
排列。Linux 的 `arp -a` 輸出格式不同（`hostname (ip) at mac ...`），現有的
`parts[0], parts[1]` 取法會全部被 `is_valid_ip()` 濾掉，回傳空 list。

程式碼本身有容錯（`FileNotFoundError` → 回空 list），所以**不會噴錯，只會
安靜地找不到裝置**。要支援的話得補 Linux 的解析分支，或改用 `ip neigh`。

**2. scapy 的 Layer 2 功能需要權限**

網卡列舉、PROFINET DCP 寫入設備 IP、DHCP 救援都走 raw socket，
Linux 上需要 root 或 `CAP_NET_RAW`：

```bash
# 擇一：授予 capability（較安全，不用每次 sudo）
sudo setcap cap_net_raw,cap_net_admin+eip ./dist/caparoc

# 或直接用 sudo 執行
sudo ./dist/caparoc
```

沒給權限時各呼叫點會走 `try/except` 退路——一樣是**靜默降級**，
現場會表現為「網卡選單是空的」「改 IP 沒反應」。

---

## C. 兩平台共通：版號與 commit hash 的關係

- `__version__`（`src/version.py`）是**手寫**的，代表「語意上是哪一版」。
- `BUILD_HASH` 由 `write_build_info.py` 在打包當下烙進產物，代表
  「究竟是哪次改動打包的」。

兩者都需要，是因為 Web 與 CLI 是兩個各自獨立打包的執行檔，可能在不同 commit
上被打包出去——版號相同但程式碼不同（改完忘了進版就重打包），或版號不同但
只有一邊更新，都是實際會發生的情況。現場回報問題時靠 hash 精確還原程式碼。

`src/_build_info.txt` 在 `.gitignore` 裡，打包後不會被清掉，連 `git status`
都看不到它。開發模式下 `version.py` 刻意**不讀**這個檔案而是即時問 git，
就是為了避免「打包過一次之後，開發模式的 hash 永遠凍結在當時」。
