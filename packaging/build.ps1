<#
.SYNOPSIS
    CAPAROC 控制工具 —— Windows 打包腳本（一鍵完成 docs/PACKAGING_SOP.md 的 A-2 ~ A-6）。

.DESCRIPTION
    打包本身只有三個步驟，但**每一步漏掉都不會讓 build 失敗**，
    而是產出一支看起來正常、實際壞掉或說謊的 exe：

      · 用錯 Python（不是專案 .venv 裡的那一個）
        → 套件版本與 uv.lock 不一致，或 DLL 沒被收進去，build 只吐幾行警告，
          exe 一啟動就 ImportError: DLL load failed while importing _ssl
      · 沒有先跑 write_build_info.py
        → PyInstaller 因找不到 src/_build_info.txt 直接失敗（這個至少會響）
      · 動過前端卻沒進版
        → 使用者瀏覽器沿用舊的 style.css／app.js，症狀是「新功能沒出現」，
          沒有錯誤訊息也沒有 log
      · 工作區不乾淨
        → hash 被標成 -dirty，現場回報問題時 checkout 不出對應的程式碼

    這支腳本把上述檢查全部自動化。文件仍然保留（說明「為什麼」），
    但實際操作請跑這支，不要照著文件手打。

.PARAMETER SkipTests
    略過 pytest。只在確定剛跑過時使用。

.PARAMETER Force
    工作區不乾淨或前端未進版時仍繼續（hash 會帶 -dirty）。

.EXAMPLE
    .\packaging\build.ps1

.EXAMPLE
    .\packaging\build.ps1 -SkipTests -Force
#>
[CmdletBinding()]
param(
    [switch]$SkipTests,
    [switch]$Force
)

$ErrorActionPreference = 'Stop'

$Root = Split-Path -Parent $PSScriptRoot
$Spec = Join-Path $PSScriptRoot 'caparoc.spec'

function Write-Step  { param($m) Write-Host "`n=== $m ===" -ForegroundColor Cyan }
function Write-Ok    { param($m) Write-Host "  [OK] $m" -ForegroundColor Green }
function Write-Warn2 { param($m) Write-Host "  [!]  $m" -ForegroundColor Yellow }
function Fail        { param($m) Write-Host "`n[FAIL] $m`n" -ForegroundColor Red; exit 1 }

Push-Location $Root
try {

    # ── 1. 環境檢查 ────────────────────────────────────────────────────────
    Write-Step '1/7 檢查 uv 環境'

    if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
        Fail @'
找不到 uv。請先安裝（裝完要重開終端機）：
    winget install --id=astral-sh.uv -e
'@
    }

    # 殘留的 VIRTUAL_ENV／CONDA_PREFIX 會讓 uv 噴警告，也容易讓人誤以為在用別的環境。
    # uv run 一律使用專案的 .venv，這裡只是清掉雜訊。
    Remove-Item Env:VIRTUAL_ENV -ErrorAction SilentlyContinue
    Remove-Item Env:CONDA_PREFIX -ErrorAction SilentlyContinue

    # --locked：uv.lock 與 pyproject.toml 不一致就失敗，而不是悄悄改 lock。
    # 打包用的版本必須就是 lock 裡測過的那一組。
    uv sync --locked
    if ($LASTEXITCODE -ne 0) { Fail 'uv sync --locked 失敗：uv.lock 可能過期，請先跑 uv lock 並提交' }

    $pyVersion = (uv run python -c "import sys; print(sys.version.split()[0])").Trim()
    $pyExe     = (uv run python -c "import sys; print(sys.executable)").Trim()
    if ($pyExe -notlike "$Root*") { Fail "Python 不在專案 .venv 內：$pyExe" }
    Write-Ok "Python $pyVersion（$pyExe）"

    # ── 2. DLL 檢查 ────────────────────────────────────────────────────────
    Write-Step '2/7 檢查 DLL'

    # uv 的 CPython 把 libffi／libssl／libcrypto 放在 DLLs 資料夾，PyInstaller
    # 預設找得到，不再需要 conda 時代的 Library\bin。這裡只確認它們真的在，
    # 缺了就提早失敗，而不是等 exe 啟動才 ImportError。
    $base = (uv run python -c "import sys; print(sys.base_prefix)").Trim()
    foreach ($pat in 'libffi*.dll', 'libssl*.dll', 'libcrypto*.dll') {
        if (-not (Get-ChildItem (Join-Path $base 'DLLs') -Filter $pat -ErrorAction SilentlyContinue)) {
            Fail "$base\DLLs 找不到 $pat，Python 安裝可能不完整"
        }
    }
    Write-Ok "libffi／libssl／libcrypto 皆在 $base\DLLs"

    # ── 3. 前端進版檢查 ────────────────────────────────────────────────────
    Write-Step '3/7 檢查前端改動是否已進版'

    $versionFile = Join-Path $Root 'src\version.py'
    $versionText = Get-Content $versionFile -Raw
    if ($versionText -notmatch '__version__\s*=\s*"([0-9]+\.[0-9]+\.[0-9]+)"') {
        Fail '無法從 src/version.py 解析 __version__'
    }
    $version = $Matches[1]
    Write-Ok "版號：$version"

    # 上一個 tag 或 commit 以來，前端檔案有沒有動過而 version.py 沒動。
    # 這是「改了前端卻忘了進版」最常見的形狀：兩者都在同一批未提交變更裡。
    $frontendDirty = git status --porcelain -- web/templates web/static 2>$null
    $versionDirty  = git status --porcelain -- src/version.py 2>$null
    if ($frontendDirty -and -not $versionDirty) {
        $msg = @"
web/templates 或 web/static 有未提交的改動，但 src/version.py 沒有動。

前端資源的快取鍵就是 __version__。不進版的話，使用者的瀏覽器會繼續用舊的
style.css／app.js——症狀是「新功能沒出現」，而且沒有錯誤訊息、沒有 log。

請改 src/version.py 的 __version__（至少 PATCH），或加 -Force 略過。
"@
        if ($Force) { Write-Warn2 ($msg -replace "`n", ' ') } else { Fail $msg }
    } else {
        Write-Ok '前端與版號狀態一致'
    }

    # ── 4. 工作區乾淨檢查 ──────────────────────────────────────────────────
    Write-Step '4/7 檢查工作區'

    $dirty = git status --porcelain 2>$null
    if ($dirty) {
        $n = ($dirty | Measure-Object -Line).Lines
        $msg = "工作區有 $n 項未提交變更，build hash 會被標成 -dirty；現場回報問題時無法 checkout 出對應的程式碼。請先提交，或加 -Force 略過。"
        if ($Force) { Write-Warn2 $msg } else { Fail $msg }
    } else {
        Write-Ok '工作區乾淨'
    }

    # ── 5. 測試 ────────────────────────────────────────────────────────────
    Write-Step '5/7 執行測試'

    if ($SkipTests) {
        Write-Warn2 '已略過（-SkipTests）'
    } else {
        uv run pytest -q
        if ($LASTEXITCODE -ne 0) { Fail 'pytest 未通過，中止打包' }
        Write-Ok '測試通過'
    }

    # ── 6. 打包 ────────────────────────────────────────────────────────────
    Write-Step '6/7 建置'

    uv run python (Join-Path $PSScriptRoot 'write_build_info.py')
    if ($LASTEXITCODE -ne 0) { Fail 'write_build_info.py 失敗' }
    Write-Ok '已寫入 src/_build_info.txt'

    # 把 build 輸出留下來，稍後檢查有無 "Library not found"。
    # 這是 DLL 缺漏唯一的訊號，而它只是幾行 WARNING，滾動時極容易滑過去。
    $logPath = Join-Path $env:TEMP "caparoc-build-$(Get-Date -Format yyyyMMdd-HHmmss).log"

    # ⚠️ 不可寫成 `python ... 2>&1 | Tee-Object`。
    # Windows PowerShell 5.1 在 pipeline 裡重導向原生程式的 stderr 時，會把每一行
    # 包成 ErrorRecord（NativeCommandError）。PyInstaller 的進度訊息全部走 stderr，
    # 於是即使 build 成功也會噴滿紅字、$? 變成 $false，整支腳本被 $ErrorActionPreference
    # = 'Stop' 中斷——**build 其實是好的，腳本卻報失敗**。
    # 改用 cmd 層級的重導向：輸出直接進檔案，PowerShell 不碰 stderr 串流。
    cmd /c "uv run pyinstaller `"$Spec`" --noconfirm > `"$logPath`" 2>&1"
    $buildExit = $LASTEXITCODE
    Get-Content $logPath -Tail 15
    if ($buildExit -ne 0) { Fail "PyInstaller 失敗（exit $buildExit），完整輸出：$logPath" }

    $missing = Select-String -Path $logPath -Pattern 'Library not found' -SimpleMatch
    if ($missing) {
        Fail @"
build 輸出出現 $($missing.Count) 行 'Library not found'——DLL 沒有被收進去。
產出的 exe 啟動時會 ImportError，**不要交付**。

完整輸出：$logPath
$($missing | Select-Object -First 5 | ForEach-Object { '  ' + $_.Line })
"@
    }
    Write-Ok "build 輸出零 'Library not found'"

    # ── 7. 產物驗證 ────────────────────────────────────────────────────────
    Write-Step '7/7 驗證產物'

    # 檔名帶版號（spec 的 BASE_NAME 由 src/version.py 推導），所以這裡也要
    # 跟著版號組名字——寫死的話每次改版都要回來改這支腳本。
    $consoleName = "Caparoc_controller_v$version-console.exe"   # 內部診斷用
    $quietName   = "Caparoc_controller_v$version.exe"           # 正式交付版
    $expected = @($consoleName, $quietName)
    $distDir = Join-Path $Root 'dist'
    foreach ($name in $expected) {
        $f = Join-Path $distDir $name
        if (-not (Test-Path $f)) { Fail "找不到產物 $name（spec 的 BASE_NAME 可能被改過）" }
        $mb = [math]::Round((Get-Item $f).Length / 1MB, 1)
        # 正常約 21 MB。膨脹到 100 MB 以上代表 spec 的 excludes 沒生效，
        # scapy 把 matplotlib／numpy／PIL／tkinter 一起拖了進來。
        if ($mb -gt 60) { Fail "$name 為 $mb MB，遠超預期的 ~21 MB：spec 的 excludes 可能沒生效" }
        if ($mb -lt 5)  { Fail "$name 只有 $mb MB，明顯不完整" }
        Write-Ok "$name — $mb MB"
    }

    # 舊版產物提醒。檔名帶版號之後新舊版不再互相覆蓋，好處是不會搞混，
    # 代價是 dist/ 會越積越多——交付時挑錯檔案的風險換了個形式存在，
    # 所以這裡主動把「不是這次產出的 exe」列出來。
    $stale = Get-ChildItem (Join-Path $distDir '*.exe') -ErrorAction SilentlyContinue |
             Where-Object { $expected -notcontains $_.Name }
    if ($stale) {
        Write-Warn2 "dist\ 另有 $($stale.Count) 支舊版 exe，交付前請確認拿的是 v$version："
        $stale | ForEach-Object { Write-Host "         $($_.Name)" -ForegroundColor DarkGray }
    }

    Write-Host "`n完成。版號 $version，產物在 dist\" -ForegroundColor Green
    Write-Host "交付檔：dist\$quietName（無 console）。請先實際啟動一次 dist\$consoleName（console 版）確認沒有 ImportError。" -ForegroundColor Green
    Write-Host "（5.5.3 起 exe 不含 scapy；若 build 又出現 wpcap.dll 警告，代表有程式重新 import 了 scapy。）`n" -ForegroundColor DarkGray

} finally {
    Pop-Location
}
