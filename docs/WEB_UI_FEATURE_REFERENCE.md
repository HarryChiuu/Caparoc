# CAPAROC 控制器 — 功能與 API 參考

> **用途**：給開發者的 Web UI 功能、HTTP REST API、WebSocket 與後端方法參考。CLI 的操作方式請看 [USER_GUIDE.md](USER_GUIDE.md)。  
> **版本**：v5.5.1（2026-12-01）  
> **架構**：`CaparocBackend` (src/caparoc_backend.py) ← `CaparocController(CaparocBackend)` (src/caparoc_controller.py，CLI) + `web/app.py` (FastAPI Web UI)  
> **以程式碼為準**：本文件與 `web/app.py` 不一致時，以程式碼為準並回頭修正本文件。

**啟動方式**（專案根目錄）：

```bash
uv run python web/app.py            # 實機模式，預設 port 8001，自動開啟瀏覽器
uv run python web/app.py --demo     # Demo 模式，不連線實際設備
uv run python web/app.py --port 9000
```

- 監聽埠優先序：`--port N` > 環境變數 `CAPAROC_PORT` > `config.json` 的 `web.port`（預設 8001，避開 NVIDIA Overlay 間歇佔用的 8000）。選定埠被佔用時往上試 10 個埠。
- 用 `uvicorn web.app:app` 啟動時 `web.port` 會被忽略，且 `/api/shutdown`、閒置自動關閉、`/api/restart-mode` 需要直接執行入口設定的 `uvicorn.Server`（見 §7、§8）。

---

## 1. CLI 指令對照

CLI 指令的完整用法、參數與輸出範例在 [USER_GUIDE.md 的「CLI 指令一覽」](USER_GUIDE.md)，這裡只列 CLI、後端方法與 HTTP API 的對應關係。

| CLI 指令 | 後端方法 | HTTP API 對應 |
|----------|----------|---------------|
| `on <ch>` / `off <ch>` | `set_channel(module, channel, state)` | `POST /api/channel/{id}/on`、`/off` |
| `init <ch> <amps>` | `set_nominal_current(module, channel, amps, verify=True)` | `POST /api/channel/{id}/nominal`、`POST /api/channels/nominal`（批次） |
| `verify <ch>` | `_read_nominal_current(module, channel)` | 無（Web 由 `/api/status` 的 `nominal_amps` 取得） |
| `s` / `status` | `show_status()`（內部用 `check_global_system_status()`、`_read_current_status()`） | `GET /api/status`、WebSocket `/ws/status` |
| `s <ch>` | `show_channel_detail(ch)` | 無（Web 由 `/api/status` 的通道物件取得） |
| `device` / `devinfo` | `get_device_info()` | `GET /api/device/info` |
| `network` / `netinfo` | `get_network_info()` | `GET /api/device/network` |
| `monitor start/stop/status` | `start_monitor()` / `stop_monitor()` / `show_monitor_info()` | 無（Web 改用 WebSocket 推送 + `GET /api/history`） |
| `setting` [1] 變更並連線 | `disconnect()` + `connect()` | `POST /api/connect?ip=` |
| `setting` [3] 存為預設值 | `app_config.save_device_ip()` | 無獨立端點；Web 連線成功時自動寫入 `default_ip` |
| `setting` [4] 硬體 IP 修改 | `set_device_ip()` | `POST /api/ipconfig/static` |
| `reconnect` | `disconnect()` + `connect()` | `POST /api/disconnect` → `POST /api/connect` |
| `q` / `quit` | `_stop_heartbeat()` + `stop_monitor()` | `POST /api/shutdown` |

> 設備搜尋、DHCP 救援等初始設定功能在 CLI 側是 `src/caparoc_ip_config.py`，與 Web 共用 `src/caparoc_ip_core.py`。

---

## 2. 後端 API（`CaparocBackend`）

> Web UI 直接呼叫這些方法，不經過 CLI 互動層。`driver` 參數凡標為可省略者，省略時使用 backend 自己持有的連線。

### 2.1 連線管理

| 方法 | 說明 |
|------|------|
| `connect() → bool` | 建立 CIP 連線、偵測模組、同步通道狀態、啟動心跳。Web 啟動與 `/api/connect` 都走這支 |
| `disconnect()` | 停止心跳並關閉 CIP driver |
| `is_connected`（property） | 目前是否有可用的 CIP session |
| `check_device_connection(driver) → dict` | 讀取 Input Assembly 0x65 驗證可連線，回傳 `connected` / `error` / `device_info`（模組數、總通道數、電壓字串） |
| `_activate_connection_state(driver) → bool` | 建立 CIP 連線狀態（`connected=True`），第一次控制前必須執行；`connect()` 內已處理 |
| `_start_heartbeat(driver=None)` / `_stop_heartbeat()` | 心跳執行緒，閒置 `heartbeat_interval`（300 s）後送一次 CIP 請求保活 |

### 2.2 系統狀態

#### `check_global_system_status() → dict`
讀取 Input Assembly Byte 0–5，解析全域狀態。

```python
{
    'safe':               bool,   # True = 無嚴重錯誤
    'warning':            list,   # 警告訊息列表（字串）
    'error':              list,   # 錯誤訊息列表（字串）
    'voltage':            float,  # 系統電壓（V）
    'total_current':      float,  # 全域總電流（A）
    'module_count':       int,    # 偵測到的模組數量
    'global_status_byte': int     # 原始 Byte 0 值
}
```

**`global_status_byte` 位元定義**：

| Bit | 意義 |
|-----|------|
| 0 | 欠壓（Undervoltage） |
| 1 | 過壓（Overvoltage） |
| 2 | 系統錯誤（System Error） |
| 3 | 80% 總電流警告 |
| 4 | 總電流關斷 |
| 7 | Config Assembly 處理中 |

### 2.3 即時狀態

#### `_read_current_status() → dict | None`
輕量化狀態讀取，供 WebSocket 迴圈、`/api/status` 與 CLI 監控使用。讀取失敗回 `None`。

```python
{
    'timestamp':          float,   # time.time()
    'global_status_byte': int,
    'module_count':       int,
    'total_current':      float,   # A
    'voltage':            float,   # V
    'channels': {
        1: {
            'module':           int,
            'channel':          int,    # 模組內通道編號
            'is_on':            bool,
            'flowing_current':  float,  # 實際電流（A），解析度 0.1A
            'nominal_current':  float,  # 額定電流（A）
            'warning_80':       bool,
            'overload':         bool,
            'short_circuit':    bool,
            'hardware_fault':   bool,
            'total_shutdown':   bool
        },
        # ... 依模組數量動態生成
    }
}
```

Web 端經 `_format_status()` 轉成前端格式（見 §6.2）。

### 2.4 通道控制

#### `set_channel(module, channel, state, show_result=True) → bool`

```python
module, ch = backend.get_module_and_channel(3)   # 全域通道 3 → (1, 3)
backend.set_channel(module, ch, True, show_result=False)
```

- 參數是**模組內**的 `(module, channel)`，全域編號先用 `get_module_and_channel()` 轉換
- `show_result=True` 時寫入後等待並回讀、輸出到終端機；Web 端傳 `False`（狀態由 WebSocket 下一拍推送）
- 使用 Output Assembly 0x64，Byte[module] 的 bit0–3 = CH1–CH4，bit7 固定 = 1（release）

### 2.5 額定電流設定

| 方法 | 說明 |
|------|------|
| `set_nominal_current(module, channel, current_amps, verify=True) → bool` | Config Assembly Read-Modify-Write；`verify=True` 時輪詢最多 6 次（每 0.5 s）確認設備已套用 |
| `set_nominal_current_batch(targets, verify=True) → dict` | `targets=[(module, channel, amps), ...]`；先全部寫入再一次讀 Input Assembly 統一驗證，8 通道約 3 秒（逐一呼叫最壞 24 秒）。回傳 `{'ok', 'fail', 'results': [{'module','channel','amps','ok','actual','error'}]}` |
| `_read_nominal_current(module, channel, verbose=False) → int \| None` | 從 Input Assembly 讀取實際額定電流（CLI `verify` 使用） |
| `is_module_nominal_readonly(module) → bool` | 該模組額定電流是否無法遠端設定（旋鈕型或固定型號，探測結果快取於 `config/nominal_probe_cache.json`） |
| `get_module_nominal_range(module) → (min, max) \| None` | 型號標示的可調範圍；HTTP 讀不到型號時為 `None` |
| `get_module_fixed_nominal(module) → int \| None` | 固定額定型號的安培數；可調型為 `None` |
| `_probe_all_modules(force=False)` | 探測各模組額定電流可寫性；`force=True` 忽略快取（`/api/device/reprobe-nominal`）。⚠️ 探測會短暫改寫額定電流再還原 |

### 2.6 設備資訊與網路設定

| 方法 | CIP 來源 | 回傳 |
|------|----------|------|
| `get_device_info()` | Identity Object 0x01 + Class 0x0F | `{'identity': {vendor_id, device_type, product_code, revision_major, revision_minor, serial_number, product_name}, 'system_config': {param_lock, ui_lock, switch_on_delay_ms, operating_mode}}`，讀不到的欄位為 `None` |
| `get_network_info()` | 0xF5 Attr 5（Attr 6 備援）+ 0xF6 Attr 3 | `{ip, subnet_mask, gateway, dns1, dns2, hostname, mac}`，讀不到的欄位為 `None` |
| `read_device_network_config(driver=None)` | 0xF5 Attr 1/3/5 | `{success, ip, subnet, gateway, config_control (0=Static/1=BOOTP/2=DHCP), config_control_str, status, error}` |
| `get_device_hostname(driver=None)` | 0xF5 Attr 6 | `str \| None` |
| `set_device_hostname(hostname, driver=None)` | 0xF5 Attr 6（寫入後回讀） | `{success, error, applied: bool\|None, readback}` |
| `set_device_ip(driver=None, new_ip, subnet, gateway)` | 0xF5 Attr 3 切 Static + Attr 5 | `{success, error}`；寫入後設備 IP 立即改變，連線中斷為正常現象 |
| `set_device_dhcp(driver=None)` | 0xF5 Attr 3 | `{success, error}`；之後設備向 DHCP server 取新 IP |

### 2.7 工具方法

| 方法 | 說明 | 回傳 |
|------|------|------|
| `get_total_channels()` | 系統總通道數（module_count × 4） | `int` |
| `get_module_and_channel(global_ch)` | 全域通道編號 → (模組, 通道) | `(int, int)` |
| `get_channel_offset(module, channel)` | 通道在 Input Assembly 中的 byte offset | `int` |
| `get_config_channel_offset(module, channel)` | 通道在 Config Assembly 中的 Nominal Current byte offset | `int` |
| `start_monitor(interval, mode)` / `stop_monitor()` | CLI 監控背景執行緒 | `bool` |
| `show_monitor_info()` / `show_status()` / `show_channel_detail(ch)` | 終端機輸出用 | — |

---

## 3. 關鍵資料結構

### 3.1 Input Assembly（0x65，244 bytes）

| Byte | 說明 |
|------|------|
| 0 | 全域系統狀態（bit 0–4, 7） |
| 1 | 模組計數器（0–16） |
| 2–3 | 全域總電流（little-endian uint16, ÷10 = A） |
| 4–5 | 輸入電壓（little-endian uint16, ÷100 = V） |
| 6+ | 通道資料區塊（每模組 12 bytes，每通道 3 bytes） |

**通道 3-byte 結構**（offset = `6 + (module-1)*12 + (channel-1)*3`）：

| Byte | 說明 |
|------|------|
| +0 | Status（bit0=開關、bit1=80%警告、bit2=過載、bit3=短路、bit4=硬體故障、bit5=總電流關斷） |
| +1 | 額定電流（USINT，A） |
| +2 | 實際電流（USINT，÷10 = A） |

### 3.2 Output Assembly（0x64，18 bytes）

| Byte | 說明 |
|------|------|
| 0 | 通常為 0 |
| 1–16 | 各模組通道開關控制（bit7=release 恆=1；bit0–3 = CH1–CH4 開關） |
| 17 | 保留 |

### 3.3 Config Assembly（0x66，讀/寫）

| Byte 區段 | 說明 |
|-----------|------|
| 0–5 | Header（保留） |
| 6+ | 每通道 3 bytes：[Nominal Current] [Programming Lock] [Status: 0=Off/1=On/2=NoChange] |

> ⚠️ 寫入時 Status 欄位務必設為 `2`（No Change），避免誤關其他通道。

---

## 4. Web UI 頁面一覽

> **導覽機制**：SPA 式 `v-if` 分頁切換，由 `app.js` 的 `currentPage` ref 控制。
> **沒有 router、沒有 hash、不寫入瀏覽歷史**——下表的「頁面代號」是 `navItems` 裡的 `page` 值，
> 不是可直接輸入的網址錨點。唯一的網址參數是 `?ip=`（見 §4.2）。

側邊欄由上而下即操作流程：先看狀態（1–2）、再調參數（3）、出問題才查（4–5）、最後才是連線與初次架設（6–7）。
**頁面代號未隨顯示名稱更動**，改代號要連 `currentPage` 的所有判斷一起改，不值得。

| # | 頁面 | 頁面代號 | 主要 API | 功能 |
|---|------|----------|----------|------|
| 1 | 通道控制 | `dashboard` | WebSocket `/ws/status`、`POST /api/channel/{id}/on\|off`、`GET /api/labels` | 系統狀態摘要（電壓、總電流、全域旗標）；依模組分組的通道卡片：滑桿開關（ON/OFF 表示目前狀態，送出後轉圈等 WebSocket 回報才翻轉）、通道自訂名稱（唯讀）、電流與使用率長條、額定電流、80%／過載／短路／硬體故障／總關斷旗標。斷線時保留最後資料並標示；未連線時顯示「前往連線設定」與 DHCP 救援入口 |
| 2 | 設備監控 | `charts` | WebSocket、`GET /api/history?minutes=30` | 電壓／總電流雙 Y 軸圖 + 每模組通道電流圖（可勾選通道）；時間窗 30 s／1 分／10 分／30 分、暫停、拖曳平移／滾輪縮放回看歷史與「▶ 回到最新」 |
| 3 | 通道設定 | `channel-settings` | `POST /api/channels/nominal`、`POST /api/channel/{id}/nominal`、`GET /api/config/limits`、`GET/POST /api/labels/*`、`POST /api/device/reprobe-nominal` | 全部通道批次套用、單一模組套用、單一通道設定額定電流；依模組可調範圍限制輸入；無法遠端設定的模組顯示 badge 並反灰，點擊開說明 modal（方式 A 開啟遠端設定／方式 B 旋鈕），modal 內可「重新偵測」；通道自訂名稱（存本機 `config.json`） |
| 4 | 系統狀態 | `system-status` | `GET /api/device/info`、`GET /api/device/webif`、`GET /api/version`、`POST /api/labels/device` | 設備識別（含可編輯的設備自訂名稱）、全域設定（CIP）；三個「原廠介面」面板：硬體與韌體、LED 狀態（含燈號說明 modal）、故障事件記憶（HTTP）；本程式版本與建置資訊 |
| 5 | 系統日誌 | `logs` | `GET /api/logs`、`POST /api/logs/clear` | 等級標籤（全部／INFO／SYSTEM／WARNING／ERROR，附筆數）、關鍵字搜尋、自動更新開關（暫停後顯示新進筆數，可「回到即時」）、重整、複製、清空、載入更多 |
| 6 | 連線設定 | `connection` | `POST /api/connect`、`POST /api/disconnect`、`GET/DELETE /api/connect/recent`、`POST /api/ipconfig/discover`、`GET /api/device/network` | IP 連線表單（下拉最近連線 IP，可刪除）、連線／斷線；「同時監看其他設備」以新分頁開 `?ip=`；頁內網段掃描；設備網路資訊面板（MAC / hostname） |
| 7 | 初始設定 | `ip-config` | `GET /api/ipconfig/{current,interfaces,hostname}`、`POST /api/ipconfig/{discover,static,dhcp,hostname,detect-mac,assign,dhcp-cancel}`、`POST /api/restart-mode` | 搜尋 CAPAROC 控制模組（選網卡，結果可直接連線或帶入表單）；變更控制模組 IP（Static／DHCP，二次確認 modal）；控制模組名稱（設備主機名稱）；DHCP 失聯救援（偵測 MAC → 指派 IP 並固化，可中斷）；最下方「DEMO 模擬模式」進入按鈕（二次確認） |

### 4.1 頂部列（所有頁面共用）

- **DEMO 標記 + 離開按鈕**：僅 demo 模式顯示，按下呼叫 `POST /api/restart-mode?demo=false`
- 連線狀態與快速連線／斷線按鈕
- 亮色／暗色主題切換（存 `localStorage` 的 `caparoc_theme`）
- **關閉按鈕**：呼叫 `POST /api/shutdown` 並嘗試關閉分頁

### 4.2 多設備（`?ip=`）

一個伺服器、一個 port、多個瀏覽器分頁，每個分頁釘一台設備：`http://localhost:8001/?ip=192.168.2.111`。

- 前端所有 `/api` 請求都經 `withIp()`／`apiFetch()` 自動附上 `?ip=`，WebSocket 也是 `/ws/status?ip=...`
- 沒帶 `?ip=` 時走預設設備（目前預設 backend 的 `device_ip`，初始為 `device.default_ip`），與單設備時代行為一致
- 後端每個 IP 一個 `CaparocBackend`，各自持有 CIP session 與鎖；歷史緩衝也按 IP 分開
- 同時連線上限 `web.max_devices`（預設 3）。超過時 `POST /api/connect` 回 **409**；其他端點拿不到新 backend 時退回預設設備，不丟例外
- 以 body 指定目標的端點（`/api/channels/nominal`、`/api/ipconfig/hostname` 用 `ip`；`/api/ipconfig/static` 用 `ip_target`）由前端在 body 內帶入

> ⚠️ **三種「名稱」別搞混**：
> - **主機名稱**（`/api/ipconfig/hostname`）— 寫在**設備**裡（CIP 0xF5 **Attr 6**），換一台電腦連線也看得到
> - **通道／設備自訂名稱**（`/api/labels/*`）— 只存在**這台電腦**的 `config.json`，以序號綁定
> - **產品名稱**（`/api/device/info` 的 `identity.product_name`）— Identity Object，唯讀

> ⚠️ **`/api/device/network` 與 `/api/ipconfig/current` 容易混淆**：
> 前者走 `get_network_info()`（0xF5 + 0xF6），提供 **MAC / hostname**，但**沒有** IP 取得方式；
> 後者走 `read_device_network_config()`（0xF5 Attr1/3/5），提供 **`config_control`
> （Static / BOOTP / DHCP）**，是初始設定頁判斷目前模式所必需。
> 兩者用途不同，**新增欄位前先確認要加在哪一支**。
>
> 主機名稱又是第三種：`get_network_info()` 讀的是「Attr 5 的 Domain Name 優先、
> 空的才退回 Attr 6」，而 `/api/ipconfig/hostname` **只讀寫 Attr 6**。
> 實機確認名稱存在 Attr 6（Attr 5 的 Domain Name 是空的），且 **Attr 6 立即生效、
> 不需重啟設備**。⚠️ 改名絕不可寫 Attr 5——那是整包 IP/遮罩/閘道/DNS，
> 與 `set_device_ip()` 同一個 attribute，寫錯會讓設備失聯。

> ⚠️ **系統狀態頁有兩個獨立資料源，別把欄位加錯邊**：
> 上半部（設備識別／全域設定）走 **CIP**（`/api/device/info`，需 `is_connected`）；
> 下半部三個「原廠介面」面板走 **HTTP/80**（`/api/device/webif`，**不需 CIP 連線**）。
> 兩邊都有「韌體版本」但**意義不同**：CIP 那個是 Identity Object 的 revision（如 `1.3`），
> webif 那個是原廠 Web 介面回報的 `fwversion`（如 `1.0.0`）。UI 已加註說明，勿合併。

---

## 5. HTTP REST API（`web/app.py`）

### 5.0 共通規則

- **`?ip=`**：大多數設備相關端點接受可省略的 `ip` query 參數，指定操作哪一台設備（見 §4.2）。
- **錯誤格式**：FastAPI 標準 `{"detail": "<訊息>"}`。常見狀態碼：
  - `403` 跨站寫入被擋（見下方）
  - `409` 衝突：已達 `max_devices`、掃描／DHCP 作業進行中、切換到目前已在的模式
  - `422` 參數不合法（IP 格式、額定電流超出範圍、pydantic 驗證失敗）
  - `500` 設備寫入失敗；`502` 主機名稱寫入失敗
  - `503` 設備未連線（需 CIP 的端點），或 UDP/67 無法綁定
  - `504` DHCP 救援逾時；`499` DHCP 救援被手動中斷
- **Demo 模式**：除 `/`、`/api/config/limits`、`/api/version`、`/api/labels*`、`/api/logs*`、`/api/history`、`/api/disconnect`、`/api/shutdown`、`/api/restart-mode` 外，所有端點在 `--demo` 下回固定的模擬資料、不碰網路（見 §7）。

#### 跨站寫入防護（5.4.2 起）

5.4.2 之前是 `CORSMiddleware(allow_origins=["*"])`，等於允許任何網站對本機控制 API 發請求。網頁與 API 同源，本來就不需要跨站，所以整個拿掉 CORS，改由 middleware `_reject_cross_site_writes` 擋跨站寫入：

- 只檢查**寫入方法**（GET／HEAD／OPTIONS 以外，即 POST／PUT／DELETE）。GET 不擋：不改變設備狀態，且 WebSocket 升級走 GET。
- 判斷函式 `_is_cross_site(origin, host)`：
  - 沒有 `Origin` 標頭 → **放行**（curl、腳本、測試）。這道防線不是身分驗證，只防「使用者的瀏覽器被別的網頁利用」。
  - `Origin: null`（沙盒 iframe、`file://` 頁面）→ 擋
  - `Origin` 的主機:埠（不分大小寫）≠ `Host` 標頭 → 擋。同主機不同埠也算跨站（例如頁面在 8001、API 自動換到 8002）。
- 被擋時回 **HTTP 403** `{"detail": "不允許跨站請求"}`。
- 不再回任何 CORS 標頭，因此別的網站的 JavaScript 也讀不到 GET 的回應內容。
- 測試：`tests/test_cross_site_guard.py`（直接測 `_is_cross_site()`）。

> 外部工具要呼叫寫入 API 時，不帶 `Origin`，或讓 `Origin` 與實際連線的 `Host` 相同即可。

### 5.1 端點總表

| 方法 | 路徑 | 說明 | 需 CIP 連線 |
|------|------|------|:---:|
| GET | `/` | Web UI 頁面（`no-store`，`{{ app_version }}` 換成資源版號） | |
| GET | `/api/config/limits` | 額定電流可調上下限 | |
| GET | `/api/version` | 版本、建置 hash、demo 旗標 | |
| GET | `/api/status` | 設備狀態快照 | 否（未連線回 `connected:false`） |
| POST | `/api/connect` | 建立連線 | |
| POST | `/api/disconnect` | 斷線並釋出名額 | |
| GET | `/api/connect/recent` | 最近成功連線的設備 | |
| DELETE | `/api/connect/recent/{ip}` | 從最近連線清單移除 | |
| GET | `/api/labels` | 通道／設備自訂名稱 | |
| POST | `/api/labels/channel/{channel_id}` | 設定通道名稱 | |
| POST | `/api/labels/device` | 設定設備名稱 | |
| GET | `/api/device/network` | 網路資訊（MAC / hostname） | ✔ |
| GET | `/api/device/info` | 設備識別 + 全域設定 | ✔ |
| GET | `/api/device/webif` | 原廠 Web 介面補充資訊（HTTP/80） | |
| POST | `/api/device/reprobe-nominal` | 重新探測額定電流可寫性 | ✔ |
| POST | `/api/channel/{channel_id}/on` | 開啟通道 | ✔ |
| POST | `/api/channel/{channel_id}/off` | 關閉通道 | ✔ |
| POST | `/api/channel/{channel_id}/nominal` | 設定單一通道額定電流 | ✔ |
| POST | `/api/channels/nominal` | 批次設定額定電流 | ✔ |
| GET | `/api/ipconfig/current` | 目前 IP 設定（含 Static/DHCP） | ✔ |
| GET | `/api/ipconfig/hostname` | 讀取設備主機名稱 | ✔ |
| POST | `/api/ipconfig/hostname` | 寫入設備主機名稱 | ✔ |
| GET | `/api/ipconfig/interfaces` | 本機網卡清單 | |
| POST | `/api/ipconfig/discover` | 網段掃描 | |
| POST | `/api/ipconfig/static` | 設定靜態 IP 並自動重連 | ✔ |
| POST | `/api/ipconfig/dhcp` | 切換為 DHCP | ✔ |
| POST | `/api/ipconfig/detect-mac` | 監聽 DHCP Discover 找 MAC | |
| POST | `/api/ipconfig/dhcp-cancel` | 中斷 DHCP 監聽／指派 | |
| POST | `/api/ipconfig/assign` | DHCP 救援：指派 IP 並固化 | |
| GET | `/api/logs` | 記憶體 log 緩衝 | |
| POST | `/api/logs/clear` | 清空記憶體 log 緩衝 | |
| GET | `/api/history` | 歷史曲線資料 | |
| POST | `/api/shutdown` | 優雅關閉伺服器 | |
| POST | `/api/restart-mode` | 重啟並切換 demo／實機模式 | |
| WS | `/ws/status` | 狀態推送（見 §6） | |

另有 `/static/*`（StaticFiles）與 FastAPI 自帶的 `/docs`、`/openapi.json`。

### 5.2 系統資訊

#### `GET /api/config/limits`
不檢查連線。來源 `config.json` 的額定電流範圍。

```json
{ "nominal_current": { "min": 1, "max": 20 } }
```

#### `GET /api/version`
不檢查連線。刻意不併進 `/api/status`（版本在行程生命週期內是常數）。

```json
{ "version": "5.5.1", "build_hash": "7a49130", "version_string": "5.5.1 (7a49130)", "demo": false }
```

`demo` 是前端決定顯示「進入 demo」或「離開 demo」的依據。

### 5.3 狀態與連線

#### `GET /api/status?ip=`
未連線回 `{"connected": false, "device_ip": "..."}`；已連線回與 WebSocket 相同的格式（§6.2）。

#### `POST /api/connect?ip=`
- 每個 IP 有自己的 backend，連新的一台**不會**斷開其他分頁的設備。
- 成功：`{"success": true, "ip": "192.168.2.111", "recent": [ ... ]}`，並寫入最近連線清單與 `default_ip`。
- `409` 已達 `max_devices` 上限；`503` 無法連線。
- Demo：`{"success": true, "ip": "192.168.2.111 [DEMO]"}`。

#### `POST /api/disconnect?ip=`
斷線、從登錄簿移除該 backend（預設設備除外）以空出名額，並清掉該 IP 的歷史緩衝。回 `{"success": true}`。

#### `GET /api/connect/recent`
`{"recent": [{"ip", "name", "serial", "last_connected"}, ...]}`，最新在前。不檢查連線。

#### `DELETE /api/connect/recent/{ip}`
`{"success": true, "recent": [...]}`；IP 格式錯誤回 `422`。不動 `default_ip`。

**最近連線清單**存在 `config/config.json` 的 `device.recent`，不是 localStorage——現場換一台筆電、換瀏覽器或清快取都不該讓它消失，且打包成 exe 後跟著 `config/` 一起走。

- **只在連線成功後寫入**（`_remember_connection()`）：連不上的位址進了清單只會變成下次的干擾項。
- 寫入時**一併更新 `device.default_ip`**，下次開機自動連最後一台連上的設備。
- 每筆 `{ip, name, serial, last_connected}`；`name`/`serial` 取自 Identity Object，讀不到就留 `null`，**絕不讓它影響連線流程**。
- 同 IP 只留一筆（重連即移到最前）；上限 `device.recent_max`（預設 5，讀取時夾在 1~50）。
- `DELETE` 刻意**不動 `default_ip`**：「這台不想再出現在下拉」與「換開機預設值」是兩件事。

### 5.4 自訂名稱（labels）

| 端點 | Body | 回應 |
|------|------|------|
| `GET /api/labels?ip=` | — | `{"key": "sn:1378815610", "channels": {"1": "..."}, "device_label": "..."}` |
| `POST /api/labels/channel/{channel_id}?ip=` | `LabelBody {"text": str = ""}` | `{"success": true, "key": ..., "channels": ..., "device_label": ...}`；`channel_id < 1` → `422`；寫檔失敗 → `500` |
| `POST /api/labels/device?ip=` | `LabelBody {"text": str = ""}` | 同上 |

名稱存在 **`config/config.json` 的 `labels` 區塊**，以設備識別字串為 key，格式與 backend 的 `_probe_cache_key()` 一致：讀得到序號用 `sn:<serial>`，讀不到退回 `ip:<ip>`。

- ⚠️ **純本機資料**：CAPAROC 的 CIP 物件沒有可寫的通道名稱欄位，名稱不會、也無法同步到設備。換一台電腦要重新輸入，或把 `config.json` 一起帶走。通道設定頁有一行說明告知使用者這件事。
- **不檢查 is_connected**：未連線時仍要能顯示上次存的名稱。
- **名稱不進 `/api/status` 與 WebSocket payload**：塞入靜態文字等於每秒重推，且後端得每秒多讀一次 CIP 取序號去搶 `_cip_lock`。改由本組端點取一次，前端渲染時合併。
- 序號取自連線時 `_remember_connection()` 已經讀到的值（快取於 `_label_key_cache`，以 IP 為索引），名稱端點**不額外做 CIP 讀取**。
- 單則上限 32 字（`app_config.LABEL_MAX_LEN`）；空字串＝刪除該鍵，全部清空時連 `labels` 區塊一併移除。
- `--demo` 下 key 固定為 `ip:demo`，三個端點都可正常運作（會真的寫入 `config.json`）。

### 5.5 設備資訊

#### `GET /api/device/network?ip=`
需連線，否則 `503`。回 `get_network_info()` 原樣：

```json
{
  "ip": "192.168.50.111",
  "subnet_mask": "255.255.255.0",
  "gateway": "192.168.50.1",
  "dns1": "0.0.0.0",
  "dns2": "0.0.0.0",
  "hostname": "caparoc1",
  "mac": "CC:CC:EA:9F:C9:72"
}
```

#### `GET /api/device/info?ip=`
需連線，否則 `503`。回 `get_device_info()` 原樣：

```json
{
  "identity": {
    "vendor_id": 278, "device_type": 44, "product_code": 33,
    "revision_major": 1, "revision_minor": 3,
    "serial_number": 1378815610, "product_name": "CAPAROC PM EIP"
  },
  "system_config": {
    "param_lock": 0, "ui_lock": 0, "switch_on_delay_ms": 0, "operating_mode": 0
  }
}
```

#### `POST /api/device/reprobe-nominal?ip=`
需連線。強制重新探測各模組額定電流可寫性並覆寫快取（只有更換模組但總數不變導致快取失準時才需要）。⚠️ 探測會短暫改寫額定電流再還原。

```json
{ "success": true, "readonly_modules": [2] }
```

#### `GET /api/device/webif?ip=`（原廠 Web 介面）

| | `/api/device/info`、`/api/device/network` | `/api/device/webif` |
|---|---|---|
| 傳輸 | EtherNet/IP CIP，TCP 44818 | HTTP GET（`/webif/systeminfo` + `/webif/processdata`），TCP 80 |
| 狀態性 | 有 session（註冊握手 + heartbeat 維持） | 無狀態、免認證 |
| 併發控制 | 佔用 `CIPDriver` 與 `_cip_lock` | 完全不碰 CIP，可與 CIP 讀寫並行 |
| 前置條件 | **需 `backend.is_connected`**，否則 HTTP 503 | **不需連線**，只要 `backend.device_ip` 可達 |
| 失敗回應 | HTTP 503 | HTTP 200 + `{"available": false}` |
| 實作 | `CaparocBackend` | `src/caparoc_http.py` 的 `fetch_http_info()` |

> **為什麼不 gate `is_connected`**：webif 與 CIP 是兩條獨立傳輸。CIP session 掉了但設備還活著時，
> 這裡仍讀得到——而每模組的故障事件記憶正是那個時候最有價值。
> 也因此本端點**不丟 503**：抓不到只是補充資料缺席，不是錯誤路徑。
> 代價是設備真的不見時會等約 5 秒（兩支端點各 2.5 秒逾時），故前端採「進頁面讀一次 + 手動 ↻」，
> **不併入 WebSocket 推送**。

> **NET LED 判讀**（ODVA Network Status LED 規範）：綠色恆亮＝至少有一條 CIP 連線在線；
> 綠色閃爍＝已上線但目前無 CIP 連線；紅閃＝連線逾時；紅恆亮＝IP 衝突。
> ⚠️ 它反映的是**任何 client** 的連線，不僅本程式，**不可拿來取代 `backend.is_connected`**。

**「LED 狀態」面板呈現**：狀態欄只畫燈點（`.led-dot`），不寫 `green` / `blinking-green` 等原始字串
（仍保留在 `title` 供除錯）。顏色與閃爍的完整判讀集中在標題列「ℹ️ 燈號說明」按鈕開啟的 modal
（顏色通則 + NET／MOD／通道燈各自意義）。燈色用獨立 token `--led-green` / `--led-red` / `--led-yellow`
（**不沿用** `--ok` / `--err` / `--amber`——那組為白天模式文字對比被加深，當小圓點會發灰），
兩個主題都是飽和發光色。故障面板的每模組通道表用 `table-layout: fixed` + `<colgroup>` 鎖欄寬，
確保多模組時各表對齊。

回應範例：

```json
{
  "available": true,
  "powermodule": {
    "name": "CAPAROC PM EIP",
    "orderid": "1393553",
    "serialnumber": "1378815610",
    "hwversion": 0,
    "fwversion": "1.0.0",
    "dnsname": "caparoc1",
    "ip": "192.168.50.111",
    "mac": "cc:cc:ea:9f:c9:72",
    "leds": [
      { "name": "NET", "color": "green", "label": "Connected" }
    ],
    "voltage": 24.24,
    "totalcurrent": 0.4,
    "cumulativeerror": "off",
    "percent80error": "off",
    "totalcurrenterror": "off"
  },
  "modules": [
    {
      "index": 1,
      "name": "CAPAROC E4 12-24DC/1-4A",
      "serialnumber": "1378554559",
      "hwversion": 1,
      "fwversion": "1.0.2",
      "channels": 4,
      "nominal_min": 1,
      "nominal_max": 4,
      "nominal_range_label": "1–4 A",
      "fault_events": ["Overload channel 2"],
      "channels_data": [
        {
          "channel": 1, "nominalcurrent": 2, "current": 0.0, "led": "off",
          "errorid": 0, "errorid_text": "-", "errorcounter": 0
        }
      ]
    }
  ],
  "source": { "systeminfo": true, "processdata": true }
}
```

**欄位備註**：
- `percent80error` — 原廠鍵名是 `80percenterror`（開頭數字，JS 端存取不安全），已改名。
- `nominalcurrent` 為**整數安培不除**；`current` ÷10、`voltage` ÷100、`totalcurrent` ÷10。
- `source.processdata: false` 代表 `/webif/processdata` 沒抓到，即時欄位為 `null`、`channels_data` 為 `[]`，但靜態的模組清單與 `fault_events` 仍有效。
- `systeminfo` 抓不到 → 整支回 `{"available": false}`（沒有模組清單就沒有意義）。

### 5.6 通道控制與額定電流

#### `POST /api/channel/{channel_id}/on?ip=`、`POST /api/channel/{channel_id}/off?ip=`
`channel_id` 為 1-based 全域通道編號。回 `{"success": true, "channel": 3, "state": "on"}`。
`503` 未連線；`500` 寫入失敗。回應不等回讀——實際狀態由下一拍 WebSocket 推送。

#### `POST /api/channel/{channel_id}/nominal?current_amps=4&ip=`
`current_amps`（必填，float，四捨五入成整數）。回 `{"success": true, "channel": 3, "nominal_amps": 4}`。
`422` 超出 `config.json` 的範圍；`503` 未連線；`500` 設定失敗。

#### `POST /api/channels/nominal`
Body（`NominalBatchRequest`）：

```json
{ "channel_ids": [1, 2, 5], "current_amps": 4, "ip": null }
```

回應：

```json
{
  "ok": 2, "fail": 0, "nominal_amps": 4,
  "skipped": [5],
  "results": [
    { "channel": 1, "ok": true, "actual": 4, "error": null },
    { "channel": 2, "ok": true, "actual": 4, "error": null }
  ]
}
```

- 屬於無法遠端設定模組（`is_module_nominal_readonly`）的通道列入 `skipped`，不送 CIP 寫入。
- `422`：超出範圍、`channel_ids` 為空、所選通道全部在唯讀模組；`503` 未連線。
- 為什麼要批次：逐一呼叫單通道端點 8 通道最壞要 24 秒，期間 WebSocket 推送會被 `_cip_lock` 卡住。

### 5.7 IP 設定與初始設定

#### `GET /api/ipconfig/current?ip=`
需連線。回 `read_device_network_config()`：`{success, ip, subnet, gateway, config_control, config_control_str, status, error}`。

#### `GET /api/ipconfig/hostname?ip=`
需連線。`{"success": true, "hostname": "caparoc1", "error": null}`；讀不到回 `success: false`（HTTP 200）。

#### `POST /api/ipconfig/hostname`
Body（`HostnameBody`）：`{"hostname": "caparoc1", "ip": null}`（`ip` 為目標設備）。
回 `set_device_hostname()`：`{success, error, applied, readback}`——`applied` 為 `true` 已生效、`false` 待重啟設備、`null` 回讀失敗。
`503` 未連線；`502` 寫入失敗。Demo 下在記憶體中模擬，名稱超過 64 字或非 ASCII 回 `422`。

#### `GET /api/ipconfig/interfaces`
`{"interfaces": [{"name", "description", "ip", "mac", "broadcast"}, ...]}`。多網卡機器上掃描必須指定網卡。

#### `POST /api/ipconfig/discover?timeout=2.0&iface_ip=`
- `timeout`：0.5–10.0 秒（預設 2.0）；`iface_ip`：從哪張網卡掃描（網卡自己的 IP），省略＝全部網卡。
- EtherNet/IP List Identity 廣播，無回應時退回 ARP table。不檢查連線。
- 回 `{"devices": [{ip, name, serial, revision, vendor_id, mac, ...}], "via": "EIP"|"ARP"|null, "broadcasts": [...]}`。
- `422` 網卡 IP 格式錯誤；`409` 已有掃描進行中（`_discover_lock`）。

#### `POST /api/ipconfig/static`
Body（`StaticIpRequest`）：

```json
{ "ip": "192.168.50.120", "subnet": "255.255.255.0", "gateway": "", "ip_target": "192.168.50.111" }
```

- `ip` 是要寫入的**新** IP；`ip_target` 是要操作的設備（該分頁目前連著的位址），省略取預設設備。
- 伺服器端完成「寫入 → 斷線 → 換 IP（登錄簿與歷史緩衝改 key）→ 等設備上線（最多 30 s）→ 重連」。
- 回 `{"success": true, "new_ip": "...", "online": bool, "reconnected": bool}`。
- `503` 未連線；`422` IP／遮罩／閘道格式錯誤；`500` 寫入失敗。

#### `POST /api/ipconfig/dhcp?ip=`
切換為 DHCP 並斷線。新 IP 無法預知，需用搜尋找回。回 `{"success": true, "note": "..."}`；`503` 未連線；`500` 寫入失敗。

#### `POST /api/ipconfig/detect-mac?iface_ip=...&timeout=90`
監聽 UDP/67 的 DHCP Discover，找出正在請求位址的設備 MAC（設備切成 DHCP 但網段沒有 DHCP server 而失聯時唯一能發現它的方法）。

- `iface_ip`（必填）；`timeout` 5–180 秒（預設 90——設備約每 60 秒才送一次 Discover）。
- 回 `{"macs": [{"mac": "cc:cc:ea:9f:c9:72", "count": 3}], "iface_ip": "...", "cancelled": bool}`。
- `422` 網卡 IP 錯誤；`409` 另一項 DHCP 作業進行中（`_dhcp_lock`）；`503` UDP/67 綁定失敗（例如 BootP-DHCP Tool 佔用）。

#### `POST /api/ipconfig/assign`
Body（`DhcpAssignRequest`）：

```json
{ "iface_ip": "192.168.50.10", "mac": "cc:cc:ea:9f:c9:72", "ip": "192.168.50.111",
  "subnet": "255.255.255.0", "gateway": "", "timeout": 120.0 }
```

流程：開迷你 DHCP server 把 `ip` 指派給 `mac` → 等設備上線（40 s）→ 用該 IP 自己的 backend 連線並固化為靜態 IP → 重連。
回 `{"success": true, "assigned": bool, "online": bool, "static_set": bool, "connected": bool, "ip": "..."}`。

- `422` 格式錯誤；`409` DHCP 作業進行中，或已達 `max_devices` 無法為救回的設備建立 backend；`503` UDP/67 綁定失敗；`504` 逾時未收到該 MAC 的 DHCP 請求；`499` 已手動中斷。
- 只會斷開「待指派 IP」上既有的連線，不影響其他分頁的設備。

#### `POST /api/ipconfig/dhcp-cancel`
設定中斷旗標，讓佔著 UDP/67 的作業在下一輪（監聽約 0.25 s、指派約 1 s）自行結束並釋放鎖。回 `{"success": true, "was_running": bool}`。

### 5.8 日誌與歷史

#### `GET /api/logs`

| 參數 | 預設 | 說明 |
|------|------|------|
| `level` | `all` | `all` \| `info`（DEBUG+INFO）\| `system`（SYSTEM，自訂等級 25）\| `warning` \| `error`（ERROR+CRITICAL）\| `warn`（舊版相容：WARNING 以上 + SYSTEM） |
| `limit` | 200 | 1–500 |
| `offset` | 0 | 分頁偏移 |
| `q` | `""` | 訊息關鍵字（不分大小寫，最長 200） |
| `since_id` | 0 | 前端暫停時記下的 `latest_id`，用來計算 `new_since` |

```json
{
  "total": 120, "offset": 0, "limit": 200,
  "entries": [ { "id": 812, "ts": 1764560000.1, "time": "14:30:00", "level": "INFO", "logger": "caparoc.web", "msg": "..." } ],
  "counts": { "all": 120, "info": 90, "system": 20, "warning": 8, "error": 2 },
  "latest_id": 812,
  "new_since": 0
}
```

- 資料來源是記憶體緩衝（最多 500 筆，最新在前），啟動時預載當日 `.log` 檔最後 400 行（`ts` 為 0）。
- `counts` 是關鍵字篩選後、等級篩選前的各類別筆數；`new_since` 不受等級／關鍵字影響。

#### `POST /api/logs/clear`
清空記憶體緩衝（不動 `.log` 檔）。回 `{"success": true}`。

#### `GET /api/history?minutes=10&ip=`
`minutes` 1–30（預設 10）。每台設備一份緩衝（1800 筆，約 30 分鐘 × 每次推送一筆），由 WebSocket 迴圈寫入。

```json
{
  "timestamps": ["14:30:00", "14:30:01"],
  "voltage": [24.1, 24.12],
  "total_current": [3.2, 3.3],
  "channels": { "1": [1.2, 1.25], "2": [0.8, 0.8] }
}
```

無資料時回 `{"timestamps": [], "voltage": [], "total_current": [], "channels": {}}`。

### 5.9 伺服器控制

#### `POST /api/shutdown`
0.3 秒後設定 `uvicorn.Server.should_exit`，走完 lifespan shutdown（平行斷開所有設備，最多等 3 秒）。回應 body 為 `null`。

#### `POST /api/restart-mode?demo=true|false`
重啟伺服器並切換 demo／實機模式（`demo` 必填）。

- 回 `{"restarting": true, "demo": true}`；切到目前已在的模式回 `409`。
- 以目前啟動參數增刪 `--demo`，其餘（`--port` 等）保留，重啟後監聽同一個埠。
- uvicorn 結束後以 `os.execv` 換上新行程（打包 exe 與開發模式都適用），並設環境變數 `CAPAROC_RESTARTED=1` 讓新行程**不另開瀏覽器**；原分頁輪詢 `/api/version` 等伺服器回來後自行 reload。
- ⚠️ 切進 demo 會讓真實設備斷線。前端把「進入 demo」放在初始設定頁最下方並要求二次確認；「離開 demo」常駐在頂部 DEMO 標記旁。

---

## 6. WebSocket（`/ws/status`）

### 6.1 連線與推送

- 網址：`ws://<host>:<port>/ws/status?ip=<設備 IP>`；`ip` 省略時看預設設備。每個瀏覽器分頁一條連線。
- 連上後伺服器**持續**推送 JSON，間隔 `web.ws_push_interval`（預設 1.0 秒；設備每次讀取約 0.3 秒，低於 0.5 意義不大）。未連線時也照樣推送 `connected: false`。
- 客戶端不需送任何訊息；伺服器不處理 client → server 訊息。
- 讀取失敗（`_read_current_status()` 回 `None`）時伺服器會主動 `disconnect()` 該設備，讓前端能正常重連。
- 已連線且有通道資料時寫入該設備的歷史緩衝（`/api/history` 的來源）。多個分頁看同一台時只有第一條連線負責寫入（`_history_writer`），避免取樣率倍增；它斷線後由下一條接手。
- 前端斷線重連採指數退避；使用者按關閉按鈕後不再重連。

### 6.2 已連線（`connected: true`）

與 `GET /api/status` 相同（`_format_status()`）：

```json
{
  "connected": true,
  "device_ip": "192.168.50.111",
  "module_count": 2,
  "voltage": 24.15,
  "total_current": 3.2,
  "undervoltage": false,
  "overvoltage": false,
  "system_error": false,
  "warn_80_global": false,
  "total_shutdown": false,
  "channels": [
    {
      "id": 1,
      "module": 1,
      "channel": 1,
      "on": true,
      "current_amps": 1.2,
      "nominal_amps": 4.0,
      "nominal_readonly": false,
      "nominal_min": 1,
      "nominal_max": 4,
      "nominal_fixed": null,
      "warn_80": false,
      "overload": false,
      "short_circuit": false,
      "hardware_fault": false,
      "total_shutdown": false
    }
  ],
  "timestamp": 1764560000.12
}
```

- `id` 是全域通道編號；`module`/`channel` 是模組內位置。
- `nominal_min`/`nominal_max`：型號可調範圍，HTTP 讀不到型號時為 `null`，前端退回 `/api/config/limits`。
- `nominal_fixed`：固定額定型號的安培數；可調型為 `null`。前端據此區分「不可調」與「旋鈕未轉 RC」兩種反灰原因。
- `timestamp`：`time.time()` 浮點數（demo 也是同型別，`tests/test_demo_payload.py` 把關）。

### 6.3 未連線（`connected: false`）

```json
{ "connected": false, "device_ip": "192.168.50.111" }
```

讀取失敗的那一拍另帶 `"error": "讀取失敗"`。前端收到時保留最後資料並標示「資料已停止更新」；呼叫 `POST /api/connect` 可重新連線。

### 6.4 閒置自動關閉

- 每條 WebSocket 結束時若已無任何連線，啟動 `web.ws_idle_shutdown` 秒（預設 10）倒數，到時呼叫 `_request_server_exit()` 優雅關閉伺服器。
- 倒數期間有新連線（例如重整頁面）即取消。
- 只有在**曾有前端連過**之後才會觸發（倒數是由 WebSocket 斷線啟動的）；伺服器啟動後從沒開過頁面則不會自動關閉。
- 設為 `0`（或負值）即停用自動關閉。（5.5.1 以前設 0 會立刻關機，5.5.2 已修正。）

---

## 7. Demo 模式

- 啟動：`uv run python web/app.py --demo`，或在 UI 用 `POST /api/restart-mode?demo=true` 切換。
- 啟動時不連線任何設備；頂部顯示 DEMO 標記，`GET /api/version` 的 `demo` 為 `true`。
- `/api/status` 與 WebSocket 推送 `_generate_demo_payload()`：2 個模組 8 通道，電流以正弦波小幅波動，涵蓋 80% 警告、過載、短路、硬體故障、總關斷、關閉、正常等狀態；模組 2 模擬「額定電流無法遠端設定」，兩模組各有型號範圍（1–4 A、2–10 A）。
- 控制、IP 設定、掃描、DHCP 救援等端點回固定的成功結果，不碰網路；主機名稱在記憶體中可讀寫。
- `/api/device/webif` 由 `_demo_webif_info()` 走 `caparoc_http.merge_http_info()` 產生，結構與實機一致。
- 名稱（labels）在 demo 下以 `ip:demo` 為 key，**會真的寫進 `config.json`**。
- `/api/device/info`、`/api/device/network` 的 demo 回應與實機同結構（5.5.2 起；識別值取自 EDS），由 `tests/test_demo_payload.py` 把關。

---

## 8. 連線生命週期

```
uv run python web/app.py
  ↓
lifespan 啟動：清除過期 log（logging.retention_days）
  ↓ （--demo 則到此為止）
backend.connect()                ← 預設設備（device.default_ip）
  ├─ check_device_connection()   ← 驗證連線 + 取得模組數
  ├─ 同步設備實際通道狀態至 output buffer
  ├─ _activate_connection_state()
  └─ _start_heartbeat()          ← 閒置 300 s 後自動保活
  ↓ 成功 → _remember_connection()（最近連線清單 + default_ip）
  ↓ 失敗 → 服務照常啟動，可從連線設定頁手動重試
服務運作：WebSocket 推送 / REST API / 其他分頁以 ?ip= 各自 connect()
  ↓
關閉觸發：POST /api/shutdown、閒置自動關閉、POST /api/restart-mode、Ctrl+C
  ↓
lifespan 結束：平行 disconnect() 所有 backend（daemon 執行緒，總計最多等 3 s）
  ↓
（restart-mode 時）os.execv 以新參數重啟
```

在其他程式中使用 backend：

```python
backend = CaparocBackend("192.168.2.111")
if backend.connect():
    status = backend._read_current_status()
backend.disconnect()
```

---

## 9. 設定與 Log

### 9.1 `config/config.json`

所有鍵啟動時讀入、沒有熱重載。缺鍵一律取 `src/app_config.py` 的 `DEFAULTS`。範本見 `config/config.example.json`。

```json
{
  "device": {
    "default_ip": "192.168.2.111",
    "recent": [
      {"ip": "192.168.50.111", "name": "CAPAROC PM EIP",
       "serial": "1378815610", "last_connected": "2026-09-03T11:42:10"}
    ],
    "recent_max": 5
  },
  "web": {
    "port": 8001,
    "ws_push_interval": 1.0,
    "ws_idle_shutdown": 10.0,
    "max_devices": 3
  }
}
```

| 鍵 | 誰寫 | 說明 |
|---|---|---|
| `device.default_ip` | CLI `setting [3]`、Web 連線成功時 | 開機自動連線的位址 |
| `device.recent` | **程式自動維護**，連線成功時更新 | Web 連線設定頁 IP 下拉清單，最新在前 |
| `device.recent_max` | 手動 | `recent` 保留筆數，讀取時夾在 1~50 |
| `web.port` | 手動 | 監聽埠；只在 `python web/app.py` 啟動時生效 |
| `web.ws_push_interval` | 手動 | WebSocket 推送間隔（秒） |
| `web.ws_idle_shutdown` | 手動 | 最後一個分頁離線後自動關閉的秒數 |
| `web.max_devices` | 手動 | 同時可連線的設備數上限 |
| `labels` | Web 自訂名稱端點 | 見 §5.4 |

- 讀取：`app_config.get("device", "default_ip")` / `app_config.section("web")` / `app_config.recent_devices()`
- 寫入：`app_config.save_device_ip(ip)` / `app_config.record_connection(ip, name, serial)` / `app_config.forget_device_ip(ip)`
- 所有寫入都走 read-modify-write（`_write_config()`），**不會洗掉其他區塊**
- 舊的 `config/device_config.json` 已於設定檔合併時遷移（留下 `.migrated`）

### 9.2 Log 系統

- 管理：`src/logging_manager.py`
- 格式：`%(asctime)s [%(levelname)s] [%(log_module)s] %(message)s`
- 輸出：`logs/caparoc_YYYY-MM-DD.log`（相對於資料目錄；開發模式為專案根目錄，打包後在 exe 旁邊；可由 `logging.log_dir` 覆寫）
- 保留：`logging.retention_days`，Web 服務啟動時清除過期檔
- Web 端另有記憶體緩衝供 `/api/logs` 使用（見 §5.8），自訂等級 `SYSTEM`（25）

**log_module 標籤**：

| 模組 | 觸發場景 |
|------|----------|
| `SYS` | 程式啟動/退出 |
| `CONN` | 連線成功/失敗、心跳 |
| `CTRL` | 通道開關操作 |
| `INIT` | 額定電流設定 |
| `SETTING` | CLI IP 設定選單操作 |
| `WEB` | Web 服務啟動/關閉、手動連線、IP 變更、掃描、DHCP 救援、主機名稱 |
| `CLI` | CLI 控制器啟動 |
| `CRASH` | 未攔截的例外（`logging_manager` 的全域例外攔截） |

---

## 已修正的不一致（5.5.2）

撰寫本文件時發現的三處程式與說明落差，已於 5.5.2 修正（詳見 CHANGELOG）：

1. `web.ws_idle_shutdown = 0` 原本會立即關機，現在依註解約定視為停用。
2. `/api/device/network`、`/api/device/info` 的 demo 回應改為與實機同結構。
3. `web/app.py` 開頭 docstring 的 uvicorn 範例改為 port 8001。

---

*最後更新：2026-12-01*
