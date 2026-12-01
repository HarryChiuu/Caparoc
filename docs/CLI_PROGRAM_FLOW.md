# CAPAROC Controller 完整程式流程

> **文件版本**: v6.0  
> **最後更新**: 2026年12月1日  
> **對應程式版本**: 5.5.1（`src/version.py`）— `caparoc_backend.py` + `caparoc_controller.py`

> 📌 本文件描述 **CLI**（`caparoc_controller.py`）的程式流程，以及它所呼叫的 `CaparocBackend` 方法。
> 程式碼才是真相來源；本文刻意**只寫函式名稱、不寫行號**（行號一改就過時），
> 要找位置請直接搜尋函式名。Web UI（`web/app.py`）的流程見 [WEB_UI_FEATURE_REFERENCE.md](WEB_UI_FEATURE_REFERENCE.md)。

---

## 📚 目錄

1. [程式架構總覽](#1-程式架構總覽)
2. [完整啟動流程](#2-完整啟動流程)
3. [核心功能詳解](#3-核心功能詳解)
4. [Assembly 通訊機制](#4-assembly-通訊機制)
5. [背景執行緒管理](#5-背景執行緒管理)
6. [錯誤處理與重連](#6-錯誤處理與重連)

---

## 1. 程式架構總覽

### 1.0 模組結構

```
src/
├── caparoc_backend.py     ← CaparocBackend（裝置邏輯，CLI 與 Web 共用）
├── caparoc_controller.py  ← CaparocController(CaparocBackend)（CLI 命令迴圈）
├── caparoc_http.py        ← 設備 HTTP 介面（/webif/systeminfo，讀模組型號 → 額定範圍）
├── caparoc_ip_core.py     ← IP 探索 / 寫入後確認（discover / wait_for_device）
├── caparoc_ip_config.py   ← 獨立的 IP 設定工具
├── app_config.py          ← 統一設定檔 config/config.json 的載入與寫回
├── logging_manager.py     ← 日誌（.log + .jsonl，未捕捉例外寫入 log）
├── paths.py               ← 路徑解析（開發模式 / 打包後 exe 旁的 config、logs）
├── console_io.py          ← 主控台輸出編碼防護（force_safe_stdio）
└── version.py             ← __version__ / VERSION_STRING
web/
└── app.py                 ← FastAPI Web UI（透過 CaparocBackend.connect() 長駐連線）
```

**繼承關係**:
```python
# caparoc_controller.py
from caparoc_backend import CaparocBackend

class CaparocController(CaparocBackend):  # MRO: Controller → Backend → object
    def __init__(self, device_ip=None):
        if device_ip is None:
            device_ip = _load_default_ip()   # config/config.json 的 device.default_ip
        super().__init__(device_ip)
        ...                                  # 重複設定一次 I/O、監控、心跳屬性（見下方註）
        self.help_shown = False              # CLI 專屬屬性
```

> ⚠️ `CaparocController.__init__` 在 `super().__init__()` 之後，又把 `output_instance`、
> `current_output_data`、`monitor_*`、`heartbeat_*` 等屬性用相同的值重新指定一次。
> 這是前後端分離時遺留的冗餘，行為上無害（值與後端相同），但**新增後端屬性時不必在這裡同步**。

**職責分工**:

| 檔案 | 類別 | 職責 | 使用者 |
|------|------|------|--------|
| `caparoc_backend.py` | `CaparocBackend` | 裝置通訊、狀態讀取、通道控制、額定電流、監控、心跳、0xF5 網路設定 | CLI + Web |
| `caparoc_controller.py` | `CaparocController` | CLI 命令迴圈、IP 設定互動選單、幫助訊息、設備/網路資訊顯示 | 僅 CLI |

### 1.1 核心類別

#### CaparocBackend（caparoc_backend.py）

```python
class CaparocBackend:
    """CAPAROC 裝置操作後端（無 CLI 互動邏輯）"""

    # 設備配置
    device_ip: str                    # 設備 IP
    module_count: int                 # 模組數量（Input Assembly Byte 1 動態檢測）
    channels_per_module: int = 4      # 每模組最大掃描通道數（含空槽）
    driver: CIPDriver | None          # 目前使用中的 CIP 驅動

    # Assembly Instances
    output_instance = 0x64            # Output Assembly (18 bytes)
    input_instance  = 0x65            # Input Assembly (244 bytes)
    config_instance = 0x66            # Config Assembly（額定電流寫入的回退路徑）

    # 通道對應 / 模組能力
    _ch_id_map: dict                  # {全域通道編號: (module, channel)}，_read_current_status 每次更新
    _nominal_readonly_modules: set    # 不支援 CIP 寫入額定電流的模組（_probe_all_modules）
    _module_nominal_range: dict       # {module: (lo, hi)}，來自 HTTP 型號（_load_module_ranges）
    _module_nominal_fixed: dict       # {module: A}，固定額定型號

    # 狀態 / 輸出緩衝
    channels_initialized: bool
    current_output_data: bytearray(18)

    # 監控系統
    monitor_running: bool
    monitor_interval: float = 2.0     # 秒
    monitor_mode: str = 'silent'      # 'silent' 或 'display'

    # 心跳系統
    heartbeat_running: bool
    heartbeat_interval: float = 300.0 # 閒置多久才送心跳（秒）
    _HB_POLL_SEC = 5.0                # 心跳執行緒的輪詢週期
    _hb_stop: threading.Event         # 停止訊號（可立即叫醒輪詢）

    # 長駐連線（Web 用）
    _cip_driver / _connected          # connect() / disconnect() 管理；is_connected 屬性

    # 鎖
    _cip_lock                         # 所有 CIP generic_message 共用
    io_data_lock                      # current_output_data
    monitor_lock                      # last_status_snapshot
```

#### CaparocController（caparoc_controller.py）

```python
class CaparocController(CaparocBackend):
    """CLI 包裝層：繼承 CaparocBackend，加上命令列介面"""

    help_shown: bool                       # 避免重連時重複顯示幫助

    run()                                  # CLI 入口：連線 → 檢查 → 同步 → 命令迴圈
    _show_help_message()                   # 完整幫助文字
    _configure_device_ip()                 # 連線失敗時 [C] 變更 IP 的互動流程
    _validate_ip(ip_str)                   # IPv4 格式驗證
    _ask_save_default_ip(new_ip)           # 詢問是否寫入 config.json
    _handle_setting_connip(driver)         # `setting` 指令選單
    _handle_settingdeviceip_command(driver)# setting → [4] 硬體 IP 子選單
    _handle_write_device_ip(driver)        # 寫入設備 IP（雙重確認）
    show_device_info()                     # `device info`
    show_network_info()                    # `network info`
```

模組層級另有兩支薄包裝：`_load_default_ip()` / `_save_default_ip(ip)`，分別轉呼叫
`app_config.get('device', 'default_ip')` 與 `app_config.save_device_ip(ip)`。

### 1.2 功能模組

| 模組 | 功能 | 所在類別 | 主要方法 |
|------|------|----------|----------|
| **額定電流設定** | Class 0x0F Parameter Object，失敗回退 Config Assembly | CaparocBackend | `set_nominal_current` / `set_nominal_current_batch` |
| **通道控制** | Output Assembly 寫入 + 讀回驗證 | CaparocBackend | `set_channel` |
| **狀態顯示** | Input Assembly 解析 | CaparocBackend | `show_status` / `show_channel_detail` |
| **即時監控** | 背景執行緒週期讀取 | CaparocBackend | `start_monitor` / `stop_monitor` |
| **心跳保活** | 閒置時送讀取請求 | CaparocBackend | `_start_heartbeat` / `_stop_heartbeat` |
| **設備 / 網路資訊** | Identity、Class 0x0F 全域參數、0xF5/0xF6 | CaparocBackend（讀）+ Controller（顯示） | `get_device_info` / `get_network_info` |
| **硬體 IP 寫入** | CIP Class 0xF5 Attr 3 + Attr 5 | CaparocBackend | `set_device_ip` / `read_device_network_config` |
| **長駐連線** | Web 服務用 | CaparocBackend | `connect` / `disconnect`（CLI 不使用） |
| **CLI 命令迴圈** | 解析與執行 CLI 命令 | CaparocController | `run` |
| **連線設定選單** | 變更 / 恢復 / 存為預設 IP、硬體 IP 修改 | CaparocController | `_handle_setting_connip` |

---

## 2. 完整啟動流程

### 2.1 模組載入（import 時即執行）

`caparoc_controller.py` 在任何 `print` 之前依序執行：

```
force_safe_stdio()            ← console_io：stdout/stderr errors='replace'；windowed exe 下 None → _NullStream
  │
_FIRST_RUN_CREATED = ensure_first_run_files()
  │                           ← paths：僅打包後（frozen）執行，補 config/config.json 與 logs/
  │                             ⚠️ 必須早於 import app_config（它在 import 期間就讀 config.json）
  │
import caparoc_backend        ← 內部呼叫 logging_manager.setup() 與 install_crash_logging()
import app_config
_NOMINAL_MIN, _NOMINAL_MAX = app_config.nominal_range()   ← config 的 nominal_current.min/max
logging_manager.setup()       ← 單例，重複呼叫無害
```

### 2.2 主程式入口

```
main()
  │
  ├─► 若 argv 含 --version / -V
  │    └─ print(f"CAPAROC 控制工具 {VERSION_STRING}") 後直接 return
  │       （在任何連線之前處理；build hash 只在這裡出現，不進啟動橫幅）
  │
  ├─► controller = CaparocController()   # IP 取自 config/config.json 的 device.default_ip
  │
  └─► while True:  # 重連機制
       │
       ├─► result = controller.run()
       │
       ├─► if result == 'reconnect':
       │    └─► print("[系統] 重新啟動連線與初始化流程...") → continue
       │
       └─► else:
            └─► break  # 退出或錯誤
```

### 2.3 run() 方法完整流程圖

> `run()` 使用 `with CIPDriver(self.device_ip) as driver:` 建立連線，連線生命週期綁定在此 `with` 區塊。
> CLI **不走** `connect()`／`disconnect()`（那是 Web 長駐連線用的），差異見 [2.4](#24-cli-與-web-connect-的差異)。

```
CaparocController.run()
 │
 ├─► 【啟動橫幅】
 │    ├─ logger.info("CAPAROC PM EIP Controller v{APP_VERSION} 啟動")
 │    ├─ 🚀 版本（只印版號，不含 build hash）
 │    ├─ 預設連線 IP
 │    └─ 若 _FIRST_RUN_CREATED 非空：列出已建立的設定檔 / 日誌目錄與 config 路徑
 │
 ├─► try:
 │    with CIPDriver(self.device_ip) as driver:   ← 連線生命週期開始
 │    │   self.driver = driver
 │    │
 │    ├─► 【步驟 0: 裝置連線檢查】
 │    │    │   ↳ CaparocBackend.check_device_connection(driver)
 │    │    │
 │    │    ├─► 讀取 Input Assembly (0x65, attr 3, connected=False)
 │    │    ├─► 長度 >= 6 bytes 才算連線成功
 │    │    ├─► device_info: module_count (Byte 1)、total_channels (= module_count × 4)、
 │    │    │               voltage (Byte 4-5 ÷100)、device_type='CAPAROC PM EIP'
 │    │    │   （CAPAROC 不支援以 Identity Object 驗證連線，故改讀 Input Assembly）
 │    │    │
 │    │    ├─► [成功] 顯示 ✅ Pycomm3 TCP 連線成功、IP、設備類型、模組/通道數、電壓
 │    │    │
 │    │    └─► [失敗] 顯示錯誤與 5 項檢查清單，進入選單:
 │    │         [R] 重新連線 → return 'reconnect'
 │    │         [C] 變更 IP  → _configure_device_ip()
 │    │                         ├─ 輸入 → _validate_ip() → 確認 [Y/N]
 │    │                         ├─ [Y] → _ask_save_default_ip(new_ip)（可選寫入 config.json）
 │    │                         └─ 回傳新 IP → self.device_ip = new_ip → return 'reconnect'
 │    │                            （輸入 cancel 則回到 R/C/Q 選單）
 │    │         [Q] 退出     → return None
 │    │
 │    ├─► 【步驟 1: 全域系統狀態檢查】
 │    │    │   ↳ check_global_system_status()
 │    │    │
 │    │    ├─► _read_input_assembly()（走 _cip_get，持 _cip_lock）
 │    │    ├─► Byte 0 全域狀態位元
 │    │    │    ├─ bit 0 Undervoltage / bit 1 Overvoltage / bit 2 System Error → errors[]
 │    │    │    └─ bit 3 80% Warning / bit 4 Total Shutdown / bit 7 Config Processing → warnings[]
 │    │    ├─► Byte 1 模組數量：< 1 或 > 4 → warnings[]
 │    │    ├─► Byte 2-3 總電流 (LE ÷10.0)、Byte 4-5 電壓 (LE ÷100.0)
 │    │    ├─► 電壓範圍
 │    │    │    ├─ < 9.0V  → errors[]   ├─ > 30.5V → errors[]
 │    │    │    ├─ < 18.0V → warnings[] └─ > 26.0V → warnings[]
 │    │    └─► 回傳 {safe = 無 errors, warnings, errors, voltage, total_current,
 │    │                module_count, global_status_byte}
 │    │
 │    │    run() 端：
 │    │    ├─ self.module_count = status['module_count']
 │    │    ├─ 顯示電壓 / 總電流 / 模組數 / 狀態位元組；errors、warnings 同時寫入 log
 │    │    └─ 若 safe == False → 詢問「是否仍要繼續? [y/N]」
 │    │         ├─ y/yes → 繼續（風險自負）
 │    │         └─ 空白/n/no → return None
 │    │
 │    ├─► 【步驟 2: 同步設備實際輸出狀態】
 │    │    │   ↳ _sync_output_from_device()（Web 的 connect() 走同一支）
 │    │    │
 │    │    ├─► 讀 Input Assembly
 │    │    ├─► current_output_data = bytearray(18)
 │    │    ├─► for mod in 1..max(Byte1, module_count):
 │    │    │       byte_value = 0x80 | (各通道 status bit0 為 1 者 → 1 << (ch-1))
 │    │    │       current_output_data[mod] = byte_value
 │    │    └─► 讀取失敗 → logger.warning（buffer 維持全零，首次操作可能關掉同模組其他通道）
 │    │
 │    │    之後 channels_initialized = True
 │    │
 │    ├─► 【步驟 3: 啟動 CIP 連線狀態與心跳】
 │    │    ├─► _activate_connection_state(driver)
 │    │    │    └─ 送一次 connected=True 的 Get Attribute Single (0x65)
 │    │    │       （CAPAROC 需要此請求，後續控制命令才會生效；設備 Web 頁才顯示 connected）
 │    │    └─► _start_heartbeat(driver)
 │    │         └─ 啟動心跳背景執行緒（driver 參數已不使用，執行緒一律讀 self.driver）
 │    │
 │    ├─► 【步驟 4: 幫助訊息】
 │    │    ├─ help_shown == False → _show_help_message(); help_shown = True
 │    │    └─ help_shown == True  → 「重新連線成功…（輸入 'h' 查看幫助）」
 │    │
 │    └─► 【步驟 5: 命令迴圈】 while True: cmd = input("\n> ").strip().lower()
 │         │
 │         ├─ q / quit          → 停監控（若有）→ _stop_heartbeat() → log → break
 │         ├─ h / help          → _show_help_message()
 │         ├─ reconnect         → 停監控 → _stop_heartbeat() → return 'reconnect'
 │         ├─ s / status        → _update_activity() → show_status()
 │         ├─ s <ch> / status <ch> → _update_activity() → show_channel_detail(ch)
 │         ├─ init <ch> <amps>  → 詳見 3.1
 │         ├─ verify <ch>       → get_module_and_channel(ch)
 │         │                      → _read_nominal_current(module, channel, verbose=True)
 │         ├─ on <ch> / off <ch>→ _update_activity() → get_module_and_channel(ch)
 │         │                      → set_channel(module, channel, True/False)   詳見 3.2
 │         ├─ device info / device / devinfo   → show_device_info()
 │         ├─ network info / network / netinfo → show_network_info()
 │         ├─ setting           → _handle_setting_connip(driver)               詳見 3.5
 │         │                      回傳 'reconnect' → 停監控 → 停心跳 → return 'reconnect'
 │         ├─ monitor start [interval] [mode] / stop / status → 詳見 3.4
 │         │
 │         ├─ except KeyboardInterrupt → 停監控、停心跳 → break
 │         └─ except Exception        → print("❌ 錯誤: {e}") 後繼續迴圈
 │
 └─► except Exception（CIPDriver 建立/開啟失敗等）
      └─ 顯示錯誤與檢查清單（含 Port 44818）→ 同一組 R / C / Q 選單
```

> 💡 `break` 離開命令迴圈後 `with` 區塊結束、driver 關閉，`run()` 回傳 `None`，`main()` 隨之結束。

### 2.4 CLI 與 Web connect() 的差異

`connect()`（Web 用）與 CLI 的 `run()` 走相同的前段（`check_device_connection` →
`_sync_output_from_device` → `_activate_connection_state` → `_start_heartbeat`），但 `connect()`
**另外**做了下列事情，CLI **沒有**：

| 項目 | `connect()`（Web） | `run()`（CLI） |
|------|-------------------|----------------|
| `check_global_system_status()` 與 [y/N] 確認 | ❌ | ✅ |
| `_read_current_status()` 先建立 `_ch_id_map` | ✅ | ✅（5.5.2 起，於全域狀態檢查後） |
| `_load_module_ranges()`（HTTP 讀模組型號 → 每模組額定範圍、固定額定型號） | ✅ | ❌ |
| `_probe_all_modules()`（額定電流可寫性探測，結果快取） | ✅ | ❌ |
| `self._connected = True`（`is_connected` 屬性） | ✅ | ✅（5.5.2 起，啟動心跳後設定；`run()` 開頭與連線失敗時清除） |

影響：

- CLI 的 `init` 驗證只用全域範圍（config 的 `nominal_current.min/max`），不會套用每模組範圍或擋下固定額定型號。
- 全域通道編號一律採 `_ch_id_map` 的緊湊編號（跳過空槽），CLI 與 Web UI 一致；
  反查用 `get_global_channel()`、通道數用 `get_channel_count()`。`_ch_id_map` 尚未建立時才退回等差公式。
- 📝 5.5.1 以前 CLI 不建地圖也不設 `_connected`：2／4 通道混裝時 `s` 的 `#N` 與 `on N` 會錯開，
  `device info`／`network info` 一律顯示「尚未連線」。5.5.2 已修正。

---

## 3. 核心功能詳解

### 3.1 額定電流設定 (init 命令)

**命令格式**: `init <ch> <amps>`  
**範例**: `init 2 6`（設定 CH2 為 6A）

#### 完整流程

```
init <ch> <amps>
 │
 ├─► 【CLI 參數驗證】（run() 內）
 │    ├─ 參數數量必須為 3
 │    ├─ 通道 1 ~ get_total_channels()（= module_count × 4）
 │    ├─ 電流 _NOMINAL_MIN ~ _NOMINAL_MAX（config nominal_current，預設 1-20A）
 │    └─ module, channel = get_module_and_channel(ch)
 │
 └─► set_nominal_current(module, channel, current_amps, verify=True)
      │
      ├─► _validate_nominal_args(module, channel, amps)
      │    ├─ driver 存在、module 1-16、channel 1-channels_per_module
      │    ├─ get_module_fixed_nominal(module) 有值 → 拒絕（固定額定型號不可調）
      │    ├─ get_module_nominal_range(module) 有值 → 以模組範圍驗證
      │    └─ 否則以全域範圍驗證
      │
      ├─► _update_activity()；ch_label, global_ch = _channel_label(module, channel)
      │
      ├─► 修改前讀取當前值
      │    └─ _read_nominal_current(module, channel)
      │       └─ Input Assembly，get_channel_offset(module, channel) + 1
      │       └─ 顯示: ⚠️ 變更警告: CHX 目前為 YA，修改設定為 ZA
      │
      ├─► _write_nominal_current(module, channel, amps, ch_label, global_ch)
      │    │
      │    ├─► 【主要路徑】Class 0x0F Parameter Object
      │    │    instance = _get_nominal_param_instance(module, channel)
      │    │             = 5 + ((module-1)×4 + (channel-1))×3 + 1
      │    │    _cip_set(0x0F, instance, attr 1, bytes([amps]))   → 成功即 return True
      │    │
      │    └─► 【回退路徑】Config Assembly (0x66) Read-Modify-Write（整段持 _cip_lock）
      │         ├─ Get Attribute Single 0x04/0x66/attr 3
      │         ├─ offset = get_config_channel_offset(module, channel)
      │         │  config[offset] = amps；config[offset+2] = 2 (No Change)
      │         ├─ 其他「額定 > 0 且 Status == 0」的通道 Status 補成 2，避免被意外關閉
      │         └─ Set Attribute Single 寫回整份 Config Assembly
      │
      └─► 驗證（verify=True）
           │
           └─► for attempt in 1.._NOMINAL_VERIFY_ATTEMPTS (6):
                ├─ time.sleep(_NOMINAL_VERIFY_INTERVAL = 0.5)
                ├─ actual = _read_nominal_current(module, channel)
                └─ actual == amps → ✅ 變更成功 (耗時 attempt×0.5s)，寫 log，return True

           逾時仍未讀到新值：印出驗證警告（建議 `verify <ch>`），**仍 return True**
           （寫入已被設備接受，沿用舊行為）
```

**關鍵機制**:
- ✅ **Class 0x0F 為主**：適用所有可寫模組（含 2 通道型）；Config Assembly 只是回退
- ✅ **回退路徑 RMW 同一次持鎖**：避免與其他執行緒交錯而把過期快照整份寫回
- ✅ **漸進式驗證**：最快 0.5s，最慢 3s
- 多通道請用 `set_nominal_current_batch()`（Web 使用）：先全部寫入，再用單次 Input Assembly 讀取一起驗證

詳細的 Instance 計算與探測機制見 [NOMINAL_CURRENT_IMPLEMENTATION.md](NOMINAL_CURRENT_IMPLEMENTATION.md)。

---

### 3.2 通道控制 (on/off 命令)

**命令格式**: `on <ch>` 或 `off <ch>`  
**範例**: `on 1`, `off 3`

#### 完整流程

```
on/off <ch>
 │
 ├─► _update_activity()
 ├─► module, channel = get_module_and_channel(ch)
 │
 └─► set_channel(module, channel, state, show_result=True)
      │
      ├─► if not driver: return False
      ├─► _update_activity()
      │
      ├─► 【位元操作】with io_data_lock:
      │    ├─ byte_offset = module          # 模組 1 → byte 1，模組 2 → byte 2 …
      │    ├─ bit_position = channel - 1
      │    ├─ 開啟: new = cur | (1 << bit) | 0x80
      │    └─ 關閉: new = (cur & ~(1 << bit)) | 0x80
      │    current_output_data[byte_offset] = new；寫 log（CTRL）
      │
      ├─► 【寫入 Output Assembly】with _cip_lock:
      │    ├─ generic_message(service=0x10, class=0x04, instance=0x64, attr=3,
      │    │                  request_data=18 bytes, connected=False)
      │    ├─ 成功 → 立即讀回 Output Assembly（0x0E），比對 byte[module]
      │    │         不符 → 印出並 logger.warning（設備收下但未套用）
      │    └─ 失敗 / 例外 → 印出、logger.error、return False
      │
      └─► show_result=True（CLI）:
           ├─ time.sleep(0.5)
           └─ _read_and_show_result(module, channel, state)
                └─ 讀 Input Assembly，流動電流 = data[offset+2] / 10.0
                   開啟且 > 0.05A → ✅；否則 ⚠️ 命令已發送但電流仍為 …
```

> Web 路徑呼叫 `set_channel(..., show_result=False)`，省下 0.5 秒與一次 CIP 往返。

**Output Assembly 模組控制位元組（Byte 1-16）位元對應**:
```
Bit 7  Bit 6  Bit 5  Bit 4  Bit 3  Bit 2  Bit 1  Bit 0
 0x80   -      -      -     CH4    CH3    CH2    CH1

範例:
0x81 = 0b10000001 → CH1 開啟
0x83 = 0b10000011 → CH1, CH2 開啟
0x8F = 0b10001111 → 全部開啟
0x80 = 0b10000000 → 全部關閉
```

---

### 3.3 狀態顯示 (s 命令)

```
show_status()
 │
 ├─► _read_input_assembly()
 │
 ├─► 【1. 全域系統狀態】(Byte 0)
 │    └─ 欠壓 / 過壓 / 系統錯誤 / 80%警告 / 總電流關斷 / Config 處理中；全無 → ✅ 正常
 │
 ├─► 【2. 系統參數】
 │    ├─ Byte 1: 模組數量
 │    ├─ Byte 2-3: 總電流 (÷10.0)
 │    └─ Byte 4-5: 電壓 (÷100.0)
 │
 └─► 【3. 各通道狀態】for module in 1..module_count, ch in 1..4:
      ├─ offset = get_channel_offset(module, ch) = 6 + (module-1)×12 + (ch-1)×3
      ├─ status = data[offset]；nominal = data[offset+1]；flowing = data[offset+2] / 10.0
      ├─ 使用率 = calc_utilization(flowing, nominal)（額定為 0 時為 None，不顯示）
      └─ 附加警告: 無負載（開啟但 < 0.05A）/ 80% / 過載 / 短路 / 硬體故障 / 總電流關斷
```

> 💡 `show_status()` 的 `#N` 取自 `get_global_channel()`（緊湊編號），額定為 0 的空槽顯示「— 空槽」、
> 不配編號，與 `s <ch>`、`on`/`off`、Web UI 一致。（5.5.1 以前用等差公式，混裝 2 通道模組時會錯開。）

**顯示格式**（多模組）:
```
🌐 全域系統狀態:
   ✅ 正常

📊 系統參數:
   電壓: 24.00 V
   全域總電流: 5.20 A  (設備報告)
   模組數量: 2 個

📊 通道狀態:

   📦 模組 1:
   ────────────────────────────────────────
   M1.CH1 (#1): 🟢 開  2.30A / 4A  (57%)
   M1.CH2 (#2): ⚫ 關  0.00A / 4A  (0%)
   ...
```

#### `s <ch>` 單一通道詳細狀態

```
show_channel_detail(global_ch)
 │
 ├─► status = _read_current_status()      ← 同時更新 _ch_id_map
 ├─► channels.get(global_ch) 不存在 → 「不存在或為空槽」並列出可用通道
 └─► 顯示: 狀態、實際電流、額定電流、使用率（< 80% ✅ / < 100% ⚠️ / 其餘 ❌）、
          警告/錯誤清單、狀態位元 0b(bit5..bit0) 逐項解析（CHANNEL_STATUS_BITS）
```

---

### 3.4 即時監控 (monitor 命令)

**命令格式**:
- `monitor start [interval] [mode]` - 啟動監控
- `monitor stop` - 停止監控
- `monitor status` - 顯示監控狀態（`show_monitor_info()`）

**參數說明**:
- `interval`: 更新頻率（秒），預設 2.0，**下限 0.5，無上限**
- `mode`: `silent`（僅警報）或 `display`（持續顯示），預設 `silent`
- 未指定的參數沿用上次設定值

#### 完整流程

```
monitor start [interval] [mode]
 │
 ├─► CLI: interval 轉 float 失敗 / mode 不合法 → 提示後略過
 │
 ├─► start_monitor(interval, mode)
 │    ├─ monitor_running → 「監控已在運行中」return False
 │    ├─ interval < 0.5 → return False
 │    ├─ with monitor_lock: last_status_snapshot = {}
 │    ├─ monitor_running = True；Thread(target=_monitor_worker, daemon=True).start()
 │    └─ 顯示: ✅ 即時監控已啟動 / 更新頻率 / 模式
 │
 └─► 背景執行緒: _monitor_worker()
      │
      └─► while monitor_running:
           ├─► current_status = _read_current_status()
           │    ├─ _cip_lock.acquire(timeout=2.0)，取不到 → 回傳 _last_known_status
           │    ├─ 讀 Input Assembly (connected=False)
           │    ├─ 逐模組/通道解析；額定為 0 的空槽跳過；更新 _ch_id_map
           │    ├─ 成功時 _update_activity()（讓心跳不必再送）
           │    └─ 失聯/恢復只各記一次 log（_last_read_ok）
           │
           ├─► changes = _detect_changes(current_status)
           │    ├─ channel_state_changes: 開 ↔ 關
           │    ├─ current_anomalies: 前後皆開啟且電流變化 > 30%
           │    └─ system_alerts: 新出現的 80% / 過載 / 短路；電壓變化 > 1.0V
           │
           ├─► changes 寫入 log（警報/異常 WARNING、狀態變化 INFO）
           │
           ├─► display → _show_monitor_status(status, changes)
           │   silent  → 有變化才 _show_monitor_alerts(changes)
           │
           ├─► with monitor_lock: last_status_snapshot = current_status
           └─► time.sleep(monitor_interval)
```

**Display 模式**:
```
======================================================================
🔄 即時監控 [14:23:15] - 更新頻率: 2.0s
======================================================================
📊 系統: 24.0V | 5.2A | 2 模組

通道              狀態     電流           警告/錯誤
----------------------------------------------------------------------
M1.CH1 (#1)     🟢 開   2.3A / 4.0A  ✅
M1.CH2 (#2)     ⚫ 關   0.0A / 4.0A  ✅

🔔 檢測到變化:
  ▸ M1.CH2 (#2) 狀態變更: 開啟
  ▸ M1.CH3 (#3) 電流變化 191.7%: 1.2A → 3.5A
======================================================================
```

**Silent 模式**:
```
======================================================================
🔔 監控警報 [14:23:15]
======================================================================
  ▸ M1.CH2 (#2) 狀態變更: 開啟
  ▸ M1.CH3 (#3) 電流變化 191.7%: 1.2A → 3.5A
  ▸ M1.CH1 (#1) ⚠️ 80% 警告
======================================================================
>
```

---

### 3.5 連線設定 (setting 命令)

```
_handle_setting_connip(driver)
 │   顯示目前連線 IP 與預設 IP（config/config.json）
 │
 ├─ [1] 變更並連線   → 輸入並 _validate_ip() → self.device_ip = new_ip → return 'reconnect'
 ├─ [2] 恢復預設值   → self.device_ip = _load_default_ip()（已是預設則先確認）→ return 'reconnect'
 ├─ [3] 存為預設值   → _save_default_ip(self.device_ip)（不重連）
 ├─ [4] 硬體 IP 修改 → _handle_settingdeviceip_command(driver)
 │    ├─ [1] 讀取 → read_device_network_config(driver)
 │    │         （0xF5 Attr 1 Status / Attr 3 Config Control / Attr 5 IP·遮罩·閘道）
 │    ├─ [2] 寫入 → _handle_write_device_ip(driver)
 │    │    ├─ 先顯示 read_device_network_config() 的目前設定
 │    │    ├─ 輸入新 IP、遮罩（Enter=沿用）、閘道（Enter=0.0.0.0）
 │    │    ├─ 雙重確認（[Y/N] 與 [YES/no]）
 │    │    ├─ set_device_ip(driver, new_ip, subnet, gateway)
 │    │    │    ├─ Step 1: 0xF5 Attr 3 = 0（切 Static；DHCP 下不先切會被拒）
 │    │    │    └─ Step 2: 0xF5 Attr 5 = IP+遮罩+閘道+NS1+NS2+空 Domain Name
 │    │    │       （送出後連線中斷而拋例外 → success=True, unverified=True）
 │    │    └─ 成功 → self.device_ip = new_ip → _save_default_ip(new_ip) → return 'reconnect'
 │    └─ [0] 返回
 └─ [0] 返回主選單
```

所有 IP 變更都寫入 log（`log_module='SETTING'`）。

---

### 3.6 設備資訊 / 網路資訊

| 指令 | Controller 方法 | 資料來源（Backend） |
|------|-----------------|---------------------|
| `device info` | `show_device_info()` | `get_device_info()`：Identity Object (0x01 inst 1, attr 1/2/3/4/6/7) + Class 0x0F inst 1-4（參數鎖定 / 介面鎖定 / 循序啟動延遲 / 運作模式） |
| `network info` | `show_network_info()` | `get_network_info()`：0xF5 Attr 5（IP/遮罩/閘道/DNS/Domain Name）、Attr 6（Host Name 備援）、0xF6 Attr 3（MAC） |

兩者皆為唯讀；讀取失敗的欄位顯示 `—`，全部失敗才提示「所有欄位皆讀取失敗」（以 `is None` 判斷，不可用 `any()`）。
⚠️ 現行 CLI 因未設定 `_connected` 而會被 `is_connected` 擋下，見 [2.4](#24-cli-與-web-connect-的差異)。

---

## 4. Assembly 通訊機制

### 4.1 Assembly Instances 總覽

| Instance | 名稱 | 大小 | 方向 | 用途 | 本程式用法 |
|----------|------|------|------|------|------------|
| **0x64** | Output Assembly | 18 bytes | PC → 設備 | 通道開關 | 寫入（connected=False）+ 讀回驗證 |
| **0x65** | Input Assembly | 244 bytes | 設備 → PC | 狀態 | 唯讀 |
| **0x66** | Config Assembly | 244 bytes | PC ↔ 設備 | 配置 | 讀取；額定電流寫入的**回退**路徑 |

額定電流的主要寫入路徑是 **Class 0x0F Parameter Object**，不是 Config Assembly。

### 4.2 Output Assembly (0x64) - 18 bytes

**結構**（本程式的使用方式）:
```
Byte 0:     全域控制（本程式不寫入，維持 0x00）
Byte 1-16:  模組 1-16 的通道控制位元組（bit 0-3 = CH1-4，bit 7 = Release 必須為 1）
Byte 17:    未使用
```

`set_channel()` 以 `byte_offset = module` 定位；`_sync_output_from_device()` 依同樣規則重建整個 buffer。

**CIP 訊息格式**:
```python
driver.generic_message(
    service=0x10,           # Set Attribute Single
    class_code=0x04,        # Assembly Object
    instance=0x64,          # Output Assembly
    attribute=3,            # Data
    request_data=bytes(self.current_output_data),  # 18 bytes
    connected=False
)
```

---

### 4.3 Input Assembly (0x65) - 244 bytes

**全域資訊 (6 bytes)**:
```
Byte 0:   Global status (位元遮罩)
Byte 1:   Module count (0-16)
Byte 2-3: Total current (Little Endian, ×0.1A)
Byte 4-5: System voltage (Little Endian, ×0.01V)
```

**Global Status Byte 0**:
```
Bit 0: Undervoltage
Bit 1: Overvoltage
Bit 2: System error
Bit 3: 80% warning
Bit 4: Total current shutdown
Bit 5: Reserved
Bit 6: Reserved
Bit 7: Config processing
```

**通道資訊 (每通道 3 bytes, 從 Byte 6 開始，每模組固定 12 bytes)**:
```
模組 1: CH1 Byte 6-8 / CH2 9-11 / CH3 12-14 / CH4 15-17
模組 2: CH1 Byte 18-20 / CH2 21-23 / CH3 24-26 / CH4 27-29
...

每個通道 3 bytes:
  Byte 0: Channel status (位元遮罩)
  Byte 1: Nominal current (A；0 = 空槽，例如 2 通道模組的 CH3/CH4)
  Byte 2: Flowing current (×0.1A, 0-255 → 0.0-25.5A)
```

**Channel Status Byte**（`CaparocBackend.CHANNEL_STATUS_BITS`）:
```
Bit 0: On/Off (1=開, 0=關)        is_on
Bit 1: 80% warning                warning_80
Bit 2: Overload                   overload
Bit 3: Short circuit              short_circuit
Bit 4: Hardware fault             hardware_fault
Bit 5: Total shutdown             total_shutdown
Bit 6-7: Reserved
```

**Offset 計算**: `get_channel_offset(module, channel)`
```python
offset = 6 + (module - 1) * 12 + (channel - 1) * 3

  M1.CH1: 6    M1.CH4: 15
  M2.CH1: 18   M2.CH4: 27
```

---

### 4.4 Config Assembly (0x66) - 244 bytes

**結構**:
```
Header (6 bytes):
  Byte 0-1: Param1-2 (Global locks)
  Byte 2-3: Param3 (Global switch-on delay, INT)
  Byte 4-5: Param4-5 (Operating mode, Reserved)

通道參數 (每通道 3 bytes):
  Module 1, CH1: Byte 6-8
    Byte 0: Nominal current
    Byte 1: Programming lock
    Byte 2: Status (0=Off, 1=On, 2=No Change)
  Module 1, CH2: Byte 9-11
  ...
```

**Offset 計算**: `get_config_channel_offset(module, channel)`，公式與 Input Assembly 相同。

**Read-Modify-Write**（僅在 `_write_nominal_current()` 回退路徑與 `update_config_parameter()` 使用；
後者目前全 repo 無呼叫端）:
```
1. 持 _cip_lock
2. 讀取完整 Config Assembly
3. 修改目標通道（Status 設 2）；其他已設定且 Status==0 的通道補成 2
4. 寫回完整資料
5. 釋放鎖
```

---

## 5. 背景執行緒管理

### 5.1 心跳執行緒

**目的**: 閒置時送出輕量讀取，保持 CIP 連線活躍

```
_heartbeat_worker()                       ← 不接受 driver 參數，每圈重讀 self.driver
 │
 └─► while heartbeat_running:
      │
      ├─► idle = time.time() - last_activity_time
      │
      ├─► if self.driver is not None and idle >= heartbeat_interval (300s):
      │    └─► with _cip_lock:
      │          driver.generic_message(service=0x0E, class=0x04, instance=0x65,
      │                                 attribute=3, connected=True)
      │         成功 → last_activity_time 更新；若先前失敗過 → log「心跳恢復正常」
      │         失敗 → 只記一次 warning（_hb_fail_logged），不印到畫面
      │
      └─► if _hb_stop.wait(_HB_POLL_SEC = 5.0): break   ← 可被 _stop_heartbeat() 立刻叫醒
```

**啟動**: `_start_heartbeat(driver=None)`（參數僅為相容保留）  
**停止**: `_stop_heartbeat()` → `heartbeat_running = False` → `_hb_stop.set()` → `join(timeout=2)`，
逾時則記 warning（代表卡在 CIP 通訊）

> 監控執行緒與 Web 的 WebSocket 推送每次成功讀取都會呼叫 `_update_activity()`，
> 因此有在輪詢時心跳實際上不會送出。

---

### 5.2 監控執行緒

```
_monitor_worker()
 │
 └─► while monitor_running:
      ├─► _read_current_status()
      ├─► _detect_changes(current_status)
      ├─► 變化寫入 log
      ├─► display: _show_monitor_status() / silent: 有變化才 _show_monitor_alerts()
      ├─► last_status_snapshot = current_status（持 monitor_lock）
      └─► time.sleep(monitor_interval)
      （例外 → logger.error 後 sleep 繼續）
```

**啟動**: `start_monitor(interval, mode)`  
**停止**: `stop_monitor()` → `monitor_running = False` → `join(timeout=1)`  
**狀態**: `show_monitor_info()`

---

### 5.3 執行緒安全

**鎖機制**:
```python
# CIP 通訊鎖：所有 generic_message 共用，防止並發破壞 pycomm3 的 TCP 串流
self._cip_lock
#   _cip_get / _cip_set / _cip_set_detail 內建持鎖，呼叫端不必（也不該）自行上鎖
#   _read_current_status 用 acquire(timeout=2.0)，取不到回傳快取 _last_known_status
#   Read-Modify-Write（_write_nominal_current 回退、update_config_parameter）全程持鎖

# I/O 資料鎖
with self.io_data_lock:
    # current_output_data（set_channel）

# 監控資料鎖
with self.monitor_lock:
    # last_status_snapshot

# 心跳停止訊號
self._hb_stop = threading.Event()
```

---

## 6. 錯誤處理與重連

### 6.1 連線失敗處理

兩個入口顯示相同的選單：
- `check_device_connection()` 回傳 `connected=False`（設備有 TCP 但 Input Assembly 讀不到）
- `with CIPDriver(...)` 拋例外（外層 `except Exception`，檢查清單多列 Port 44818）

```
連線失敗
 │
 ├─► 顯示錯誤訊息（IP、錯誤原因、檢查清單）並寫 log（CONN）
 │
 └─► 選單（迴圈直到有效輸入）
      ├─ [R] 重新連線 → return 'reconnect'
      ├─ [C] 變更 IP  → _configure_device_ip() → return 'reconnect'（取消則回選單）
      └─ [Q] 退出程式 → return None
```

**檢查清單**:
1. 設備是否已開機
2. 網路線是否正確連接
3. IP 位址是否正確
4. 電腦與設備是否在同一網段
5. 防火牆是否阻擋連線（Port 44818）

---

### 6.2 重新連線機制

`'reconnect'` 由 `run()` 回傳前**自行**停掉背景執行緒（`reconnect`、`setting` 兩條路徑），
`with` 區塊結束時關閉 driver；`main()` 只負責再呼叫一次 `run()`。

```
main() 循環
 │
 └─► while True:
      ├─► result = controller.run()
      ├─► if result == 'reconnect': continue  # 同一個 controller 實例再跑一次 run()
      └─► else: break
```

**保留狀態**（同一個實例）:
- ✅ `help_shown` - 避免重複顯示幫助
- ✅ `device_ip` - 可能已被 [C] / setting 改過
- ✅ 監控參數 `monitor_interval` / `monitor_mode`

**重新建立的狀態**:
- 🔄 `driver` - 新的 `with CIPDriver(...)`
- 🔄 `module_count` / `current_output_data` - 由步驟 1、2 重新讀取
- 🔄 心跳執行緒 - 重新啟動

> `channels_initialized` 在 CLI 中不會被重設為 False（只有 `disconnect()` 會），
> 但每次 `run()` 都會在同步後重新設為 True，實務上無影響。

---

### 6.3 命令錯誤處理

```python
while True:
    try:
        cmd = input("\n> ").strip().lower()
        ...
        elif cmd.startswith('init '):
            try:
                ...
            except ValueError:
                print("⚠️  參數格式錯誤")      # 附用法說明
            except Exception as e:
                print(f"❌ 設定失敗: {e}")
        elif cmd.startswith('verify '):
            try: ...
            except (ValueError, IndexError):
                print("⚠️  用法: verify <通道編號>")
        ...
    except KeyboardInterrupt:
        # 停監控、停心跳，離開迴圈
        break
    except Exception as e:
        print(f"❌ 錯誤: {e}")   # 例如 `on abc` 的 ValueError 落到這裡
```

未列在命令表中的輸入不會有任何提示（直接回到提示字元）。

---

## 📊 重要常數與配置

```python
# Assembly Instances
output_instance = 0x64
input_instance  = 0x65
config_instance = 0x66

# 資料大小
OUTPUT_SIZE = 18    # ⚠️ 實際為 18 bytes（非 EDS 標示的 20）
INPUT_SIZE  = 244
CONFIG_SIZE = 244

# 通道配置
channels_per_module = 4   # 每模組最大掃描通道數（含空槽）
# 模組數：Input Assembly Byte 1；_validate_nominal_args 接受 1-16

# 額定電流範圍（config/config.json 的 nominal_current，預設）
nominal_current.min = 1    # A
nominal_current.max = 20   # A
# 連線後若取得模組型號，Web 路徑改用每模組範圍（_module_nominal_range）

# 額定電流驗證
_NOMINAL_VERIFY_ATTEMPTS = 6
_NOMINAL_VERIFY_INTERVAL = 0.5   # 秒（最長 3 秒）

# 電壓門檻（check_global_system_status）
錯誤: < 9.0V 或 > 30.5V
警告: < 18.0V 或 > 26.0V

# 監控配置
monitor_interval = 2.0   # 秒，預設
最小 0.5 秒，無上限

# 心跳配置
heartbeat_interval = 300.0   # 閒置多少秒才送心跳
_HB_POLL_SEC       = 5.0     # 檢查週期
```

---

## 🔍 除錯建議

**當遇到問題時**:

1. **連線問題**
   - 執行 `reconnect` 命令
   - 用 `setting` 檢查連線 IP 與預設 IP
   - 查看 `logs/caparoc_YYYY-MM-DD.log` 的 `[CONN]` 紀錄

2. **控制失效**
   - 使用 `s` 查看狀態
   - 留意 `set_channel` 的「驗證警告」（設備收下但未套用）
   - 檢查額定電流是否為 0（空槽）

3. **狀態異常**
   - 使用 `s` 顯示完整狀態、`s <ch>` 看單一通道的狀態位元
   - 檢查 Global Status Byte
   - 查看系統電壓是否正常

4. **監控問題**
   - 使用 `monitor status` 查看狀態
   - 確認更新頻率設定
   - 監控期間的變化與錯誤都會寫入 log

---

## 📚 相關文件

- [使用者指南](USER_GUIDE.md) - 命令使用說明
- [額定電流實作](NOMINAL_CURRENT_IMPLEMENTATION.md) - init 命令與 Class 0x0F 詳解
- [診斷工具指南](DIAGNOSTIC_TOOLS_GUIDE.md) - 問題診斷
- [開發筆記](DEVELOPMENT_NOTES.md) - 技術細節
- [Web UI 功能參考](WEB_UI_FEATURE_REFERENCE.md) - Web 介面流程

---

## 📝 版本歷史

- **v6.0** (2026-12-01): 對照 5.5.1 程式碼全面校正——額定電流改為 Class 0x0F 為主、Config Assembly 回退；
  `set_channel(module, channel, state)` 與 Output Byte 1-16 對應模組；心跳改 Event 輪詢；
  新增 `s <ch>`、`device info`、`network info`、`setting` 選單、`--version`、首次執行初始化與 CLI/Web 差異；
  移除行號與已不存在的函式名稱
- **v5.0** (2026-04-27): 反映 Phase 3.5 前後端分離架構（CaparocBackend + CaparocController 繼承）
- **v4.0** (2025-11-25): 完整流程重寫，整合所有功能
- **v3.7** (2025-11-13): 額定電流設定優化（漸進式重試）
- **v3.6** (2025-11-12): 監控功能完成
- **v3.5** (2025-10-28): 多模組支援
- **v3.0** (2025-10-27): 基於手冊規範重構

---

**文件結束**
