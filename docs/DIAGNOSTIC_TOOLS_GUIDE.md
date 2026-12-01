# CAPAROC 診斷工具使用指南

> **文件版本**: v1.1  
> **最後更新**: 2026-12-01  
> **對應工具**: `tests/diagnostic_tools.py`（v1.0）、`tests/check_connection.py`、`tests/manual/*.py`  
> **對應程式版本**: v5.5.1（唯一真相來源：`src/version.py`）

---

## 📚 目錄

1. [工具概述](#1-工具概述)
2. [安裝與執行](#2-安裝與執行)
3. [診斷工具清單](#3-診斷工具清單)
4. [常見診斷情境](#4-常見診斷情境)
5. [診斷流程範例](#5-診斷流程範例)
6. [輸出解讀指南](#6-輸出解讀指南)
7. [其他診斷腳本](#7-其他診斷腳本)

---

## 1. 工具概述

### 1.1 用途說明

`tests/diagnostic_tools.py` 是 CAPAROC 控制系統的**深度診斷工具集**，用於：

- 🔍 **問題定位**: 當主程式出現異常時，深入分析通訊問題
- 🧪 **功能測試**: 測試各種 Assembly 寫入方法的可行性
- 📊 **結構分析**: 掃描並對比 Assembly Instance 結構
- 🔬 **配置診斷**: 診斷 Config Assembly 寫入問題

它和 `tests/check_connection.py`、`tests/manual/` 底下的工具一樣，是**需要實機的手動腳本**，
不是自動化測試（`pytest` 只收 `test_*.py`，不會執行它們）。

### 1.2 與主程式的關係

```
web/app.py（Web UI）＋ src/caparoc_controller.py（CLI）   ← 主程式
  ├── 日常操作: 通道控制、狀態監控、額定電流設定
  ├── 適用場景: 正常使用、生產環境
  └── 使用者: 一般操作人員

tests/diagnostic_tools.py（診斷工具）
  ├── 深度診斷: Assembly 分析、寫入測試
  ├── 適用場景: 故障排除、開發除錯
  └── 使用者: 技術人員、開發者
```

**何時使用診斷工具？**

| 情境 | 主程式 | 診斷工具 |
|------|--------|----------|
| 日常開關控制 | ✅ | ❌ |
| 狀態監控 | ✅ | ❌ |
| 額定電流設定失敗 | 嘗試 | ✅ 深入診斷 |
| 通道控制無反應 | 嘗試 | ✅ 深入診斷 |
| 連線不穩定 | 嘗試 | ✅ Assembly 掃描 |
| 開發新功能 | ❌ | ✅ 結構分析 |

### 1.3 使用時機

**建議使用診斷工具的情況**：

1. ✅ 額定電流設定（CLI 的 `init` 指令或 Web UI）持續失敗
2. ✅ 通道控制後狀態未改變
3. ✅ 狀態讀取異常或資料不合理
4. ✅ 需要了解 Assembly 內部結構
5. ✅ 對比不同 Assembly Instance

**不需要使用診斷工具**：

1. ❌ 正常的日常操作
2. ❌ 基本的狀態查詢
3. ❌ 單純連不上設備——先跑 `tests/check_connection.py`（見 [7.1](#71-testscheck_connectionpy--連線快速檢查)）

---

## 2. 安裝與執行

### 2.1 依賴套件

診斷工具與主程式共用同一個 uv 環境（`pycomm3` 已列在 `pyproject.toml`），不需另外安裝：

```bash
# 在專案根目錄建立／同步環境（依 uv.lock 安裝）
uv sync

# 確認 pycomm3 版本
uv pip show pycomm3
# Name: pycomm3
# Version: 1.2.16
```

### 2.2 執行方式

所有指令都在**專案根目錄**執行。

#### 方式 1: 互動式選單

```bash
uv run python tests/diagnostic_tools.py            # 使用預設 IP 192.168.2.111
uv run python tests/diagnostic_tools.py 192.168.50.111
```

**執行後會顯示選單**：
```
╔══════════════════════════════════════════════════════════╗
║          CAPAROC 診斷工具集 v1.0                         ║
║                                                          ║
║  此工具用於診斷 CAPAROC 設備的通訊和配置問題             ║
╚══════════════════════════════════════════════════════════╝

正在連接到 192.168.2.111...
✅ 連接成功！

============================================================
CAPAROC 診斷工具選單
============================================================

1. 掃描 Assembly Instance
2. 顯示通道配置限制
3. 對比 Assembly 結構
4. 測試 Config 寫入方法
5. 診斷 Config Assembly 寫入

q. 退出
============================================================

請選擇: 
```

> 📝 **5.5.1 以前的選單版無法與設備通訊**：`connect()` 建立 `CIPDriver` 後沒有呼叫
> `open()`，之後每個請求都丟 `CommError: failed to send message`（Tool 1 什麼都不列，
> Tool 2～5 顯示「讀取異常」）。5.5.2 已在 `connect()` 內補上 `open()`，IP 錯誤時
> 現在會直接顯示「❌ 連接失敗」。

#### 方式 2: 在 Python 中呼叫

```python
# 檔名例：run_diag.py，放在專案根目錄，以 uv run python run_diag.py 執行
from tests.diagnostic_tools import CaparocDiagnostics

diag = CaparocDiagnostics(device_ip="192.168.50.111")

if diag.connect():
    diag.scan_assemblies()
    diag.compare_assemblies()   # ⚠️ 會對設備送出寫入，見 3.3
    diag.disconnect()
```

`compare_assemblies()`、`test_config_write_methods()`、`diagnose_config_assembly_write()`
會回傳結果 dict，可供程式判讀。

### 2.3 IP 配置

**預設 IP**: `192.168.2.111`（寫死在程式中，**不讀** `config/config.json`）

> 這是舊實驗網段的位址，與現行設定（`config.json` 的 `device.default_ip`）多半不同，
> 實務上請一律在命令列帶 IP。

**修改方式**：
1. 命令列參數（`sys.argv[1]`，見方式 1）
2. 建構子參數 `CaparocDiagnostics(device_ip=...)`（見方式 2）

### 2.4 輸出編碼

`diagnostic_tools.py` 沒有呼叫 `console_io.force_safe_stdio()`（`check_connection.py`
與大部分 `tests/manual/` 腳本有）。直接在主控台執行沒有問題；若要把輸出**重導向到檔案**，
在 cp950 環境下 emoji 可能造成 `UnicodeEncodeError`，請加上 `-X utf8`：

```powershell
uv run python -X utf8 tests/diagnostic_tools.py 192.168.50.111 > diag.txt
```

---

## 3. 診斷工具清單

所有工具都以 **unconnected explicit message**（`connected=False`）存取
Assembly Object（Class 0x04）的 Attribute 3：讀取用 Service 0x0E（Get_Attribute_Single），
寫入用 Service 0x10（Set_Attribute_Single）。

| 工具 | 選單 | 方法 | 會不會寫入設備 |
|------|------|------|----------------|
| Tool 1 | 1 | `scan_assemblies()` | ❌ 唯讀 |
| Tool 2 | 2 | `show_channel_limits()` | ❌ 唯讀 |
| Tool 3 | 3 | `compare_assemblies()` | ⚠️ 把讀到的 Output／Config 原樣寫回 |
| Tool 4 | 4 | `test_config_write_methods()` | ⚠️ 把讀到的 Config 原樣寫回（完整與前 32 bytes） |
| Tool 5 | 5 | `diagnose_config_assembly_write()` | 🔴 寫入**自組的** Config（所有通道 nominal=0） |

### 3.1 Tool 1: scan_assemblies()

#### 功能
逐一讀取 Assembly Instance 0x60–0x70，列出有回應且資料非空的 Instance。

#### 輸出範例
```
============================================================
🔍 Assembly Instance 掃描
============================================================

已知 Assembly:
  Output Assembly: 0x64 (0x64)
  Input Assembly:  0x65 (0x65)
  Config Assembly: 0x66 (0x66)

掃描 Assembly Instance 0x60 - 0x70...
  0x64: 長度  18 bytes - ✅ Output
  0x65: 長度 244 bytes - ✅ Input
  0x66: 長度 244 bytes - ⚙️  Config?
  0x67: 長度  20 bytes - 可用
  0x68: 長度   0 bytes - 空白資料
============================================================
```

#### 輸出解讀
- **✅ Output/Input**: 已知的標準 Assembly
- **⚙️  Config?**: 已知的 Config Assembly 位置
- **空白資料**: 資料全為 0x00
- **⚠️  疑似配置資料!**: 資料中含有 3 或 4 這種位元組（可能是額定電流值），
  並額外列出前 20 bytes 的 hex
- **可用**: 有資料但不屬於以上任何一類
- 讀取失敗或回應為空的 Instance **不會列出**（例外被靜默略過）——
  所以整段掃描沒有任何一行時，代表通訊本身失敗，而不是設備沒有 Assembly。

#### 使用情境
1. 驗證設備 Assembly 配置
2. 尋找未知的 Assembly Instance
3. 確認 EDS 檔案的正確性

---

### 3.2 Tool 2: show_channel_limits()

#### 功能
讀取 Config Assembly（0x66），顯示全域參數與通道參數。

> 只顯示**第 1 個模組的 4 個通道**（`module_count` 在程式中固定為 1，不會依設備自動偵測）。

#### 輸出範例
```
============================================================
📊 通道配置診斷 (Config Assembly)
============================================================

✅ 成功讀取 Config Assembly (244 bytes)

前 32 bytes (Hex):
  0000040200020202030202020402020205020202

全域參數 (Param 1-5):
  Param1 (Global nominal current lock): 0
  Param2 (Global user interface lock):  0
  Param3 (Global switch-on delay):      1024
  Param4 (Global operating mode):       2
  Param5 (Reserved):                    0

通道參數 (Param 6+):
    CH1: nominal=3A, lock=2, status=2
    CH2: nominal=2A, lock=2, status=2
    CH3: nominal=2A, lock=2, status=2
    CH4: nominal=5A, lock=2, status=2
============================================================
```

#### 輸出解讀

**全域參數**（Byte 0–5）:
- `Param1`（Byte 0）: 全域額定電流鎖定，0 = 未鎖定
- `Param2`（Byte 1）: 全域使用者介面鎖定，0 = 未鎖定
- `Param3`（Byte 2–3，UINT little-endian）: 開機延遲（毫秒）
- `Param4`（Byte 4）: 操作模式
- `Param5`（Byte 5）: 保留

**通道參數**（自 Byte 6 起，每通道 3 bytes）:
- `nominal`: 額定電流（A）
- `lock`: 鎖定狀態
  - `0` = Unlocked
  - `1` = Locked via button
  - `2` = Locked via communication
- `status`: 通道狀態碼

讀取失敗時會列出可能原因（Instance 0x66 不正確、Config Assembly 不存在、通訊問題）。

#### 使用情境
1. 查看當前配置
2. 驗證額定電流設定
3. 檢查鎖定狀態

---

### 3.3 Tool 3: compare_assemblies()

#### 功能
讀取 Input（0x65）、Output（0x64）、Config（0x66）三個 Assembly，
再把讀到的 Output 與 Config **原樣寫回**，測試是否可寫。

> ⚠️ 寫回的內容與讀到的相同，正常情況下狀態不變；但讀取與寫入之間若有其他程式
> （例如 Web UI）改了通道開關，會被這次寫回蓋掉。執行前請先關閉其他控制程式。

#### 輸出範例
```
======================================================================
🔬 Assembly 結構對照診斷
======================================================================

📥 [1/5] 讀取 Input Assembly (0x65)...
  ✅ 成功讀取: 244 bytes

📤 [2/5] 讀取 Output Assembly (0x64)...
  ✅ 成功讀取: 18 bytes

⚙️  [3/5] 讀取 Config Assembly (0x66)...
  ✅ 成功讀取: 244 bytes

🧪 [4/5] 測試 Output Assembly (0x64) 寫入...
  ✅ 寫入成功

🧪 [5/5] 測試 Config Assembly (0x66) 寫入...
  ❌ 寫入失敗: <設備回傳的錯誤>

======================================================================
📊 分析結果
======================================================================

🔍 Assembly 大小比較:
  Input Assembly (0x65):  244 bytes ✅
  Output Assembly (0x64):  18 bytes ✅
  Config Assembly (0x66): 244 bytes ✅

🔍 寫入功能測試:
  Output Assembly (0x64): ✅ 可寫入
  Config Assembly (0x66): ❌ 無法寫入

💡 診斷結論:
  ❌ Config Assembly (0x66) 無法寫入
  ✅ 建議使用 Parameter Object (Class 0x0F) 方法
======================================================================
```

讀取失敗的 Assembly 會跳過對應的寫入測試（`⏭️  跳過`），大小欄顯示 `N/A`。

#### 輸出解讀

**大小比較**:
- Input: 244 bytes - 狀態資料
- Output: 18 bytes - 控制資料（EDS 標示 20 bytes，實測為 18；`caparoc_backend.py` 亦以 18 bytes 處理）
- Config: 244 bytes - 配置資料

**寫入測試結果**:
- ✅ Output 可寫入 - 正常，用於通道控制
- ❌ Config 無法寫入 - 預期行為；主程式設定額定電流走的是 Parameter Object（Class 0x0F）

#### 使用情境
1. 驗證 Assembly 可用性
2. 診斷寫入失敗原因
3. 確認正確的通訊方法

---

### 3.4 Tool 4: test_config_write_methods()

#### 功能
先讀取 Config Assembly，再以兩種長度把**讀到的內容**寫回，觀察設備是否接受。

#### 輸出範例
```
======================================================================
🧪 Config Assembly 寫入方法測試
======================================================================

📖 讀取當前 Config Assembly...
  ✅ 讀取成功: 244 bytes

🧪 [測試 1] Service 0x10, Attribute 3, 完整 244 bytes
  ❌ 失敗: <設備回傳的錯誤>

🧪 [測試 2] Service 0x10, Attribute 3, 前 32 bytes
  ❌ 失敗: <設備回傳的錯誤>

======================================================================
📊 測試結果摘要
======================================================================
  full_244: ❌ <設備回傳的錯誤>
  partial_32: ❌ <設備回傳的錯誤>

💡 所有測試都失敗 - Config Assembly 可能在運行時唯讀
   建議使用 Parameter Object (Class 0x0F) 方法
======================================================================
```

#### 輸出解讀

**測試項目**:
1. `full_244`: 完整寫回讀到的資料（實際長度以讀到的為準）
2. `partial_32`: 只寫回前 32 bytes

**診斷結論**:
- 全部失敗 → Config Assembly 執行期唯讀，改用 Parameter Object
- 部分成功 → 可能只接受特定長度

讀不到 Config Assembly 時直接終止，不做寫入。

---

### 3.5 Tool 5: diagnose_config_assembly_write()

#### 功能
以不同的 Param3（開機延遲）值組出完整 244 bytes 的 Config 並寫入，
找出 Param3 的「No Change」值。預設測試值 `[0, 10000, 65535]`，
從 Python 呼叫時可用 `test_values=[...]` 指定。

> 🔴 **這是唯一會寫入「與現況不同」內容的工具。** 組出的緩衝區是：
> Param1/2 = 0、Param3 = 測試值、Param4/5 = 2、**每個通道 nominal = 0**、lock = 2、status = 2，
> 其餘補 2。目前設備拒絕 Config Assembly 寫入所以沒有影響；但若某天寫入**成功**，
> 等於把所有通道的額定電流清為 0。**不要在生產設備上執行。**

#### 輸出範例
```
======================================================================
🔬 Config Assembly 寫入診斷測試
======================================================================
測試目標: 找出 Param3 的正確「No Change」值
測試值: [0, 10000, 65535]
======================================================================

🧪 測試 Param3 = 0 (0x0000)
----------------------------------------------------------------------
  前 16 bytes: 00000000020200020200020200020200
  ❌ 寫入失敗: <設備回傳的錯誤>

🧪 測試 Param3 = 10000 (0x2710)
----------------------------------------------------------------------
  前 16 bytes: 00001027020200020200020200020200
  ❌ 寫入失敗: <設備回傳的錯誤>

🧪 測試 Param3 = 65535 (0xFFFF)
----------------------------------------------------------------------
  前 16 bytes: 0000ffff020200020200020200020200
  ❌ 寫入失敗: <設備回傳的錯誤>

======================================================================
📊 測試結果摘要
======================================================================
  Param3 =     0 (0x0000): ❌ 失敗
    錯誤: <設備回傳的錯誤>
  Param3 = 10000 (0x2710): ❌ 失敗
    錯誤: <設備回傳的錯誤>
  Param3 = 65535 (0xFFFF): ❌ 失敗
    錯誤: <設備回傳的錯誤>
======================================================================
```

#### 輸出解讀

**測試值說明**:
- `0` - 最小值
- `10000` - 中間值（10 秒延遲）
- `65535` - 最大值（0xFFFF）

**可能結果**:
- 全部失敗 → Config Assembly 完全唯讀
- 某值成功 → 找到可被接受的值（同時代表設備的通道設定已被覆寫，見上方警告）

---

## 4. 常見診斷情境

> 以下情境都假設已先用 `tests/check_connection.py` 確認設備可連線。

### 情境 1: 額定電流設定失敗

**症狀**: CLI 的 `init` 指令或 Web UI 設定額定電流後顯示失敗

**診斷步驟**:

1. **檢查通道配置** — Tool 2：確認當前 nominal 值和 lock 狀態
2. **對比 Assembly** — Tool 3：確認 Config Assembly 是否可寫入
3. **測試寫入方法**（非生產設備）— Tool 4：確認哪些長度可行

**可能原因與解決方案**:

| 原因 | 診斷工具發現 | 解決方案 |
|------|--------------|----------|
| 鎖定狀態 | Tool 2 顯示 lock=1 | 硬體解鎖（長按 PWR 3 秒） |
| Config 唯讀 | Tool 3 寫入失敗 | 預期行為，主程式走 Parameter Object |
| 參數錯誤 | Tool 2 顯示異常值 | 重新設定參數 |

---

### 情境 2: 通道控制無反應

**症狀**: `on` / `off` 指令（或 Web UI 開關）執行後，通道狀態未改變

**診斷步驟**:

1. **掃描 Assembly** — Tool 1：確認 Output Assembly (0x64) 存在且可讀取
2. **對比 Assembly** — Tool 3：確認 Output Assembly 是否可寫入
3. **檢查配置** — Tool 2：確認額定電流已設定（不可為 0）

**可能原因與解決方案**:

| 原因 | 診斷工具發現 | 解決方案 |
|------|--------------|----------|
| 未設定額定電流 | Tool 2 顯示 nominal=0 | 執行額定電流設定 |
| Output 無法寫入 | Tool 3 寫入失敗 | 檢查連線或設備狀態 |
| Assembly 錯誤 | Tool 1 未找到 0x64 | 檢查 EDS 配置 |

---

### 情境 3: 狀態讀取異常

**症狀**: CLI `s` / `status` 或 Web UI 顯示的資料不合理或全為 0

**診斷步驟**:

1. **掃描 Assembly** — Tool 1：確認 Input Assembly (0x65) 是否存在
2. **對比 Assembly** — Tool 3：檢查 Input Assembly 實際大小
3. **檢查配置** — Tool 2：比對 Config 與 Input 的額定電流是否一致

**可能原因與解決方案**:

| 原因 | 診斷工具發現 | 解決方案 |
|------|--------------|----------|
| Instance 錯誤 | Tool 1 找到其他 Instance | 修正程式中的 Instance 號碼 |
| 資料格式錯誤 | Tool 3 顯示異常大小 | 檢查 EDS 檔案 |
| 設備未回應 | Tool 3 讀取失敗 | 檢查連線 |

---

### 情境 4: 連線不穩定

**症狀**: 間歇性連線失敗或讀寫錯誤

**診斷步驟**:

1. **重複執行 `tests/check_connection.py`** — 觀察 ping／port 是否時好時壞
2. **重複執行 Tool 1** — 觀察每次掃描結果是否一致

**可能原因與解決方案**:

| 現象 | 可能原因 | 解決方案 |
|------|----------|----------|
| 結果不一致 | 網路不穩 | 檢查網路線、交換器 |
| 間歇性失敗 | 設備負載高 | 降低輪詢頻率（`config.json` 的 `web.ws_push_interval`） |
| 特定操作失敗 | 通訊逾時 | 確認同時連線的程式數量 |

---

## 5. 診斷流程範例

### 5.1 完整診斷步驟

```
Step 1: 基本連線檢查
  ├── uv run python tests/check_connection.py <IP>
  └── 確認: 4/4 通過

Step 2: Assembly 結構掃描
  ├── Tool 1 (scan_assemblies)
  ├── 確認: 0x64, 0x65, 0x66 都存在
  └── 記錄: 任何異常的 Instance

Step 3: 配置狀態檢查
  ├── Tool 2 (show_channel_limits)
  ├── 確認: nominal 電流值合理、lock 狀態正確
  └── 記錄: 異常的配置值

Step 4: 讀寫能力測試
  ├── Tool 3 (compare_assemblies)
  ├── 確認: Input 可讀取、Output 可寫入
  └── 確認: Config 寫入結果（預期失敗）

Step 5: 深入診斷（僅限非生產設備）
  ├── Tool 4 (test_config_write_methods)
  └── Tool 5 (diagnose_config_assembly_write)
```

### 5.2 問題定位方法

#### 使用「二分法」定位

```
在診斷工具中測試同一個基本功能：
  診斷工具也失敗 → 問題在設備或通訊層：檢查硬體連線、Assembly 結構
  診斷工具成功   → 問題在主程式邏輯：檢查程式碼、參數設定
```

#### 使用「對比法」診斷

```
可行操作:   Output Assembly 寫入 ✅、Input Assembly 讀取 ✅
不可行操作: Config Assembly 寫入 ❌

結論: 通訊基本正常；Config Assembly 需要特殊方法 → 改用 Parameter Object
```

---

## 6. 輸出解讀指南

### 6.1 Input Assembly (0x65) 資料格式

與 `src/caparoc_backend.py` 的解析一致：

| Byte | 內容 | 換算 |
|------|------|------|
| 0 | Global Status（位元旗標，見 6.3） | — |
| 1 | 模組數量 | 每模組 4 通道 |
| 2–3 | 總電流（UINT little-endian） | × 0.1 A |
| 4–5 | 系統電壓（UINT little-endian） | × 0.01 V |
| 6 起 | 各通道 3 bytes：Status、額定電流、流動電流 | 額定為整數 A；流動 × 0.1 A |

通道起始位置：`6 + (模組-1) × 12 + (通道-1) × 3`（例：模組 1 CH4 = 15、模組 2 CH1 = 18）。
額定電流為 0 的位置是空槽，主程式會略過。

```
範例 Hex dump:
00 01 2C00 B009 01 03 0F ...

Byte 0    00      Global Status：無警示
Byte 1    01      1 個模組
Byte 2-3  2C00    0x002C = 44   → 4.4 A
Byte 4-5  B009    0x09B0 = 2480 → 24.80 V
Byte 6-8  01 03 0F
          ↳ CH1 Status 0x01 = On；額定 3 A；流動 0x0F = 15 → 1.5 A
```

### 6.2 錯誤訊息對照表

| 錯誤訊息 | 原因 | 解決方案 |
|----------|------|----------|
| `failed to send message` | CIP session 未開啟或網路不通 | 先跑 `check_connection.py` 確認網路與 IP |
| `Permission denied` / `Attribute not settable` | 該屬性不允許寫入 | 使用 Parameter Object |
| `Device state conflict` / `Object state conflict` | 設備目前狀態不接受此操作 | 確認設備未在設定中、未被鎖定 |
| `Insufficient command data` / `Too much data` | 寫入資料長度不符 | 確認 Assembly 大小 |
| `Service not supported` | 服務不支援 | 使用正確的 Service Code |
| `Object does not exist` | Instance 不存在 | 確認 Instance 編號 |
| `Attribute not supported` | 屬性不支援 | 確認 Attribute 編號 |

> 字串來自 pycomm3 的 CIP General Status 對照表（`pycomm3/cip/status_info.py`），
> 實際顯示時可能附帶 extended status。

### 6.3 狀態位元組解析

#### Global Status Byte（Input Assembly Byte 0）

```
Bit 位置: 7  6  5  4  3  2  1  0
值範例:   0  0  0  0  1  0  1  0  = 0x0A

解析:
  Bit 0 (0): Undervoltage       欠壓      - 無
  Bit 1 (1): Overvoltage        過壓      - 有 ⚠️
  Bit 2 (0): System Error       系統錯誤  - 無
  Bit 3 (1): 80% Warning        80% 警告  - 有 ⚠️
  Bit 4 (0): Total Shutdown     總電流關斷 - 無
  Bit 5-6  : Reserved
  Bit 7 (0): Config Processing  Config 處理中 - 無
```

#### Channel Status Byte（各通道 3 bytes 中的第 1 個）

```
Bit 位置: 7  6  5  4  3  2  1  0
值範例:   0  0  0  0  1  0  1  1  = 0x0B

解析:
  Bit 0 (1): On/Off               開啟 ✅
  Bit 1 (1): 80% Warning          80% 警告 ⚠️
  Bit 2 (0): Overload             過載 - 無
  Bit 3 (1): Short Circuit        短路 ⚠️
  Bit 4 (0): Hardware Fault       硬體故障 - 無
  Bit 5 (0): Total Current Shutdown 總電流關斷 - 無
  Bit 6-7  : Reserved
```

---

## 7. 其他診斷腳本

以下腳本都在專案根目錄以 `uv run python <腳本> [參數]` 執行，需實機，`pytest` 不會收集。

### 7.1 `tests/check_connection.py` — 連線快速檢查

```bash
uv run python tests/check_connection.py [IP]
```

- **IP**：命令列優先；未給時讀 `config/config.json` 的 `device.default_ip`，
  讀不到才用 `192.168.50.111`。
- 依序執行四項檢查：

| 步驟 | 內容 |
|------|------|
| [1/4] | `ping` 3 次 |
| [2/4] | TCP 連線 EtherNet/IP 埠 44818（逾時 3 秒） |
| [3/4] | 確認可 import pycomm3 並顯示版本 |
| [4/4] | 開啟 CIP session、讀 Input Assembly (0x65)，顯示模組數量（通道數）與系統電壓 |

- 前三項任一失敗時 [4/4] 會跳過（`⏭️  跳過`），最後列出「通過: N/4」與各項建議。
- CAPAROC **不支援** Identity Object（Class 0x01），所以第 4 步改讀 Input Assembly 驗證連線。
- 腳本在 pycomm3 未安裝時提示 `pip install pycomm3`；本專案請改執行 `uv sync`。
- 全部通過時建議的下一步是 `python web/app.py`（Web UI）或 `python src/caparoc_controller.py`（CLI），
  在本專案請以 `uv run` 前綴執行。

### 7.2 `tests/manual/` — 網路設定與 Layer 2 工具

詳見 `tests/manual/README.md`。命名慣例：`check_*.py` 為唯讀診斷，`*_tool.py` 會改動設備。

| 腳本 | 參數（未給時的行為） | 用途 | 會不會改到設備 |
|------|----------------------|------|----------------|
| `check_hostname.py` | `[IP]`（預設 `192.168.50.111`） | 分辨主機名稱來自 TCP/IP Object attr 5 的 Domain Name 還是 attr 6 的 Host Name | ❌ 唯讀 |
| `check_network_info.py` | `[IP]`（預設 `192.168.50.111`） | 讀取 IP／遮罩／閘道／DNS、hostname、MAC、介面速率 | ❌ 唯讀 |
| `check_ip_config.py` | `[IP]`（未給時以 List Identity 廣播探索、失敗再查 ARP table，列出設備供選擇） | 選單：[1] 讀取網路設定、[2] 設定靜態 IP、[3] 切換 DHCP、[0] 離開；[2]/[3] 送出後連線失效，程式結束 | ⚠️ [2]/[3] 會改 |
| `check_scapy_dcp.py` | `[IP]`（預設 `192.168.2.111`） | 4 步驟：scapy／權限檢查 → ARP 取 MAC → DCP Identify 廣播 → 解析 IP Suite | ❌ 唯讀（需**管理員**） |
| `dcp_ip_config_tool.py` | 無參數；啟動後先選網卡 | 選單：[1]～[3] DCP Identify／Set IP（**此設備不支援**，只顯示提示）、[4] 監聽 DHCP Discover 取得 MAC、[5] 新設備完整設定（mini DHCP server 分配 IP → CIP 固化為靜態） | ⚠️ [5] 會改（需**管理員**、Npcap） |

---

## 📊 診斷工具速查表

| 工具 | 用途 | 輸出資訊 | 寫入設備 |
|------|------|----------|----------|
| `check_connection.py` | 連線快速檢查 | ping／port／pycomm3／CIP 四項結果 | ❌ |
| Tool 1 | Assembly 掃描 | Instance 清單與大小 | ❌ |
| Tool 2 | 配置檢查 | 全域參數與 CH1–4 配置值 | ❌ |
| Tool 3 | 結構對比 | 三個 Assembly 大小與寫入測試結果 | ⚠️ 原樣寫回 |
| Tool 4 | 寫入測試 | 兩種長度的寫入結果 | ⚠️ 原樣寫回 |
| Tool 5 | 深度診斷 | 各 Param3 值的寫入結果 | 🔴 寫入自組內容 |

---

## 🔍 進階使用技巧

### 技巧 1: 批次診斷腳本

只跑唯讀的工具，適合在現場設備上一次收集資訊：

```python
# 放在專案根目錄，以 uv run python full_diag.py <IP> 執行
import sys
from tests.diagnostic_tools import CaparocDiagnostics

def full_diagnostic(ip):
    diag = CaparocDiagnostics(ip)
    if not diag.connect():
        print("連線失敗，終止診斷")
        return

    print("\n[1/2] 掃描 Assembly...")
    diag.scan_assemblies()

    print("\n[2/2] 檢查配置...")
    diag.show_channel_limits()

    diag.disconnect()

if __name__ == "__main__":
    full_diagnostic(sys.argv[1] if len(sys.argv) > 1 else "192.168.50.111")
```

### 技巧 2: 結果導出

最簡單的方式是重導向（記得 `-X utf8`，見 2.4）：

```powershell
uv run python -X utf8 full_diag.py 192.168.50.111 > diagnostic_result.txt
```

或在程式中擷取單一工具的輸出：

```python
from contextlib import redirect_stdout
from io import StringIO

buf = StringIO()
with redirect_stdout(buf):
    diag.scan_assemblies()

with open('diagnostic_result.txt', 'w', encoding='utf-8') as f:
    f.write(buf.getvalue())
```

---

## 📝 相關文件

- [使用手冊](USER_GUIDE.md) - Web UI 與 CLI 使用說明
- [CLI 程式流程](CLI_PROGRAM_FLOW.md) - CLI 運作細節
- [額定電流實作](NOMINAL_CURRENT_IMPLEMENTATION.md) - Parameter Object 寫入方式
- [tests/manual/README.md](../tests/manual/README.md) - 手動工具清單
- [連接問題排查（歷史文件）](history/TROUBLESHOOTING_CONNECTION.md) - `failed to send message` 等連線錯誤

---

## ⚠️ 注意事項

1. **執行前確認**：Tool 3～5 會對設備送出寫入，確保設備處於安全狀態
2. **生產環境**：不要在生產設備上執行 Tool 4 和 Tool 5
3. **獨佔使用**：執行 Tool 3 前關閉 Web UI／CLI，避免寫回時蓋掉其他程式的通道狀態
4. **網路影響**：診斷過程中會頻繁通訊，可能影響網路效能

---

**文件結束**
