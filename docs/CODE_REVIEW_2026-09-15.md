# 全專案程式碼審視報告（2026-09-15）

審視基準：`git log` HEAD = `a1667ba`，工作區含未提交的 5.3.0 多設備分頁功能。
審視當下的測試現況：`179 passed`；`ruff check` 全過，但 **caparoc 環境未安裝 ruff**（見 §2-D3，已修）。

本文件是一次性的健檢快照，**不是** TODO 的替代品。收掉的項目請在此標記
`✅ 已於 <日期> 完成`，並把仍待辦的搬進 `docs/TODO.md` 的工作佇列。

> ## 處理進度
>
> **✅ §1（5.3.0 收尾）與 §2（高優先）已於 2026-09-15 全數完成。**
> 驗證：`180 passed`、`ruff check` 全過、demo 模式實跑七個端點與 WebSocket 皆正常。
> **§3（中優先）與 §4（低優先）尚未開始。**

> 審視方法：三個獨立的 agent 分別讀後端 Python、前端（Vue 3 + CSS + HTML）、
> 測試／工具鏈／文件，各自產出發現後由人工交叉核對。
> **已剔除的誤報**：前端報告曾指「圖表通道曲線比 x 軸晚一格」——重讀
> `app.js:325-335` 後確認不成立（push 後立即 shift，兩邊同為 1800 點）。
> 該項只保留「從 payload 消失的通道 key 不會被清」這半。

---

## §0 摘要：最重要的三件事

1. **三處 CIP 呼叫繞過 `_cip_lock`**（§2-B1）——目前靠時序才安全，不是靠設計。
2. **打包流程靠人記住三個步驟**（§2-D1／D2）——漏一步會靜默產出啟動即崩潰的 exe，
   且 spec 的產物名稱與 `dist/` 實際檔名對不上。
3. **`CaparocBackend` 2481 行 God object**（§3-A1）——上面兩項的共同根源；
   建議先抽 `CipTransport`，不必一次拆完。

---

## §1 進行中的 5.3.0 多設備分頁（提交前必須收掉）　✅ 已完成

| # | 項目 | 位置 |
|---|------|------|
| 1-1 | CHANGELOG 未補 5.3.0 條目（仍停在 5.2.3） | `docs/CHANGELOG.md` |
| 1-2 | 新設定鍵 `web.max_devices` 未寫進範本與 README | `config/config.example.json`、`README.md` |
| 1-3 | `/api/ipconfig/assign` 仍操作模組層全域 `backend`，多分頁下會挪走別的分頁正在看的實例 | `web/app.py` 約 1288、1321 |
| 1-4 | README 自寫版號 v4.16.10／v4.15.0，與 `src/version.py` 的 5.3.0 矛盾 | `README.md:4`、`:316` |

---

## §2 高優先（會出錯，或會對使用者說謊）　✅ 已完成

### A. 前端即時資料層

- **A1 `ws://` 寫死** — `web/static/js/app.js:344`。HTTPS 下混合內容規則直接封鎖，
  無 JS 例外、只會一直 `onclose`，症狀是「即時數值不動」但沒有任何錯誤。
  改 `location.protocol === 'https:' ? 'wss:' : 'ws:'`。
- **A2 WebSocket 重連固定 3 秒、無退避、無使用者可見狀態** — `app.js:340-348`。
  伺服器掛掉後每 3 秒敲一次（一天 28800 次），畫面停在最後一筆資料且無提示；
  `state.connected` 只反映**設備** CIP 狀態，分不出「設備斷」與「控制程式斷」。
  加指數退避（3→6→12，上限 30s，`onopen` 重置）與「失去連線」橫幅。
- **A3 日誌分頁被輪詢拉回第 0 頁** — `app.js:1790`。自動更新開著時（預設開），
  使用者翻到第 2 頁最多 2 秒後被拉回，分頁 UI 形同不能用。
  翻頁時自動關閉 `logAutoScroll`。
- **A4 `fetchLogs` 無 in-flight 序號** — `app.js:1506-1521`。輪詢／切篩選／手動重整
  三路並發，慢回應後到會蓋掉新結果。加遞增序號比對；`_initCharts` 的
  `/api/history` 同樣處理。

### B. 後端健壯性

- **B1 三處 CIP 呼叫繞過 `_cip_lock`** — `src/caparoc_backend.py:538`、`692`、`1061`
  直接 `generic_message()`，違反 `_cip_get` docstring 自己訂的「所有 CIP 存取都走這裡」。
  `_sync_output_from_device` 在 `connect()` 內執行時心跳尚未啟動，**暫時**安全——
  靠時序而非設計。三處改走 `_cip_get`／`_cip_set`，或至少補 `with self._cip_lock:`。
- **B2 心跳執行緒吞掉 driver 已被換掉的事實** — `caparoc_backend.py:209-244`。
  `_heartbeat_worker(driver)` 把 driver 當參數捕捉，`disconnect()` 後仍握著舊物件；
  `join(timeout=1)` 因外層 `sleep(5.0)` 很可能逾時，執行緒繼續對已關閉的 socket 送訊息，
  錯誤被外層 `except Exception: sleep(5.0)` 完全吃掉。
  改讀 `self.driver`，並用 `threading.Event().wait(5.0)` 讓停止即時生效。
- **B3 靜默失敗** — `_cleanup_driver()`（:373-382）與 `_sync_output_from_device()`（:557-558）
  的 `except Exception: pass` 均無 log。後者失敗時 output buffer 停在全零，
  之後第一次 `set_channel` 會把該模組其他運作中的通道一起關掉——
  正是 :533-535 註解說要防止的事，卻無任何痕跡可查。
- **B4 `RemoteHandler.emit()` 是空殼，但設定讓人以為能開** — `src/logging_manager.py:184-199`。
  `DEFAULTS` 與 `config.json` 都帶完整 `logging.remote` 區塊，`_setup_logger` 也真的會掛上，
  但 `emit()` 只有 TODO 註解。使用者填好 url／token、服務正常啟動，log 一筆都不會送，
  且無任何警告。要嘛實作，要嘛 `enabled=true` 時 warning 並移除無對應的
  `batch_size`／`flush_interval_sec`。

### C. 文件與版號一致性

- **C1 README 版號矛盾**（同 1-4）。建議移除硬寫版號，並在
  `tests/test_asset_version.py` 加一項斷言 README 不得出現自述版號。

### D. 打包與工具鏈

- **D1 產物名稱三方不一致** — `packaging/caparoc.spec:110`（`name='caparoc'`）、
  `:118`（`'caparoc-quiet'`）、`docs/PACKAGING_SOP.md:17`（宣稱 `dist/caparoc.exe`），
  但 `dist/` 實際是 `Caparoc_controller.exe` / `Caparoc_controller-quiet.exe`。
  照 SOP 跑不出現在手上的產物。定一個名字後三處同步。
- **D2 打包三步驟純手動，漏 PATH 會靜默產出壞 exe** — `docs/PACKAGING_SOP.md:44-47`。
  建議 `packaging/build.ps1` 串起：`git status --porcelain` 檢查 → `pytest -q` →
  由 `$env:CONDA_PREFIX` 自動組 `Library\bin` 前置 PATH → `write_build_info.py` →
  PyInstaller → 檢查輸出有無 `Library not found` → 驗證產物存在與大小。
- **D3 `ruff` 不在任何依賴清單** — `ruff.toml` 存在且用得很認真，但
  `requirements.txt` 與 `environment.yml` 都沒有 ruff；照 SOP 建的新環境跑不了 lint，
  這層安全網在新機器上等於不存在。（`environment.yml` 同樣缺 `pyinstaller`。）

### 實作備註（2026-09-15）

- **B1 實際發現的繞鎖點比報告列的多一處，也少一處。** 全檔 `generic_message`
  共 11 個呼叫點：1070／1093／1665 本來就正確持鎖（且都有註解說明理由），
  180／2158 是連線建立前用區域 driver、當時無併發對象。真正未上鎖的是
  `_sync_output_from_device`、`update_config_parameter`（讀＋寫兩處）、
  `_wait_for_config_processing`。
  三者的修法不同：第一個與最後一個改走 `_cip_get`（各自獨立上鎖即可，
  後者是輪詢迴圈，**必須**逐次釋放否則整段 10 秒卡住別人）；
  `update_config_parameter` 則是 Read-Modify-Write，整段包在同一個
  `with self._cip_lock:` 內才具原子性——它寫回的是**完整** Config Assembly，
  中途被插入一次寫入就會把對方的修改整份蓋掉。

- **B2 順帶修掉停止延遲。** 除了「執行緒握著舊 driver」之外，
  `time.sleep(5.0)` 讓 `_stop_heartbeat()` 的 `join(timeout=1)` 幾乎必然逾時。
  改用 `threading.Event().wait()` 後停止是即時的，join 放寬到 2 秒並在
  真的逾時時留 warning（那表示它卡在 socket 上，是值得知道的事）。

- **B4 只補警告，未刪設定鍵。** 報告建議一併移除 `batch_size`／
  `flush_interval_sec`，但 `config.example.json` 的 🚧 註解已明確列出
  六個鍵全部無作用，只刪其中兩個反而讓骨架不完整，也會讓使用者既有的
  config.json 結構對不上。真正的缺陷是「靜默」，已在 `_setup_logger`
  掛上 handler 時補 warning 解決。

- **D1 產物名稱以 `dist/` 的實際檔名為準**（`Caparoc_controller`），
  而非 spec 原本的 `caparoc`：現場拿到的、捷徑指向的都是前者，
  改 spec 去配合現實比反過來安全。spec 檔頭已補上「改名要同步三處」的警告。

- **新增 `packaging/build.ps1`**（D2）。已實測步驟 1～6：
  未啟用環境、環境名不符、工作區不乾淨三個 guard 都正確中止，
  `-Force` 可通過並跑完 pytest 與 `write_build_info.py`。
  第 7 步（產物驗證）未實跑完整 PyInstaller——**沒有使用者授權不打包**。
  ⚠️ 檔案必須存成 **UTF-8 with BOM**：Windows PowerShell 5.1 讀無 BOM 的
  UTF-8 會當成 ANSI，中文全部變亂碼且引號配對失敗，整支腳本無法解析。

---

## §3 中優先（結構與可維護性）

### A. 後端結構

- **A1 `CaparocBackend` 是 2481 行 God object** — CIP 編解碼、連線／心跳／監控執行緒、
  額定探測與快取 I/O、網路設定（0xF5／0xF6），**以及 137 個 `print()` 的終端機 UI**
  全在一個 class。建議切成 `CipTransport` / `CaparocDevice` / `DeviceNetworkConfig` /
  `NominalProbeCache`，顯示層搬去 controller。**先抽 `CipTransport` 即可順帶解掉 §2-B1。**
- **A2 CLI 子類別重複初始化父類別 20 個屬性** — `src/caparoc_controller.py:105-146`
  在 `super().__init__()` 之後把 `output_instance`、`monitor_*`、`heartbeat_*` 等全部重賦值一次，
  與 `caparoc_backend.py:53-114` 逐行重複。父類別新增欄位時會靜默失去同步
  （`_cip_lock`、`_ch_id_map` 就沒被複製，只是碰巧無害）。整段刪掉，只留 `help_shown`。
- **A3 `run()` 單一函式 359 行** — `caparoc_controller.py:593-951`，11 個 `elif` 分支
  加兩份幾乎逐字相同的連線失敗選單（:617-650 與 :920-951）。
  改指令表 + 抽 `_connection_failure_menu()`。
- **A4 IP 驗證有三份實作** — `controller._validate_ip()` 手刻（會把 `1.2.3.04` 判為有效）、
  `ip_core.is_valid_ip()` 用 `ipaddress`、`app_config._is_ipv4()` 第三份。
  CLI 改用 `ip_core` 那支；`app_config` 因零相依約束保留但加交叉引用註解。
- **A5 死碼約 160 行** — `update_config_parameter()`（:663-758）、
  `_wait_for_config_processing()`（:1288-1334）、`read_channel_status()`（:1478）
  全專案零呼叫者；最後一個讀的 `current_input_data` 從未被填值，**永遠回傳全零**，
  是會說謊的 API。另 `logging_manager._JsonlHandler`（:132-153）與
  `DEFAULT_CONFIG['write_jsonl']`（:209）同屬漏刪（`app_config.py:232` 註解已載明
  「JSONL handler 已於 2026-05-14 移除」）。
- **A6 `web/app.py` 六組無鎖全域狀態** — `_log_serial`、`_ws_client_count`、`_ws_had_client`、
  `_ws_auto_task`、`_history_writer`、`_label_key_cache`、`_history_buffers`
  跨執行緒共享而未上鎖（只有 `_backends` 有鎖）。`_log_serial += 1`（:163）
  從任意工作執行緒呼叫，會漏號。收攏成 `AppState`，並依領域拆 `APIRouter`。
- **A7 HTTP handler 直接呼叫 backend 私有方法** — `web/app.py:478`、`:1544` 的
  `dev._read_current_status()`。backend 開一支 public `read_status()`。
- **A8 同步 handler 內做阻塞 CIP I/O** — `get_status`、`channel_on`／`off`、`set_nominal`
  是 `def` 而非 `async def`；`set_nominal` 最長阻塞 3 秒並整段持有 `_cip_lock`，
  同時卡住 WebSocket 推送。統一 `async def` + `await asyncio.to_thread(...)`。
- **A9 WebSocket 失聯 payload 形狀不統一** — `web/app.py:1539-1575`。讀取失敗與
  未連線兩條路徑產生欄位集合不同的 payload，前端要處理兩種形狀；
  迴圈亦無 receive，半開連線（休眠、拔線）要等 TCP 逾時才察覺，
  期間 `_ws_client_count` 不歸零、閒置自動關機不觸發。
- **A10 無法到達的 `return`** — `web/app.py:851-852`。
- **A11 硬編碼時間常數散落各處** — 心跳 300s（`backend.py:101`）、心跳輪詢 5.0s（:241）、
  probe 等待 0.8s（:882）、額定驗證 6×0.5s（:999-1000）、
  `_cip_lock.acquire(timeout=2.0)`（:1652）、`caparoc_http` 的 2.5s、
  log buffer 500（`app.py:101`）、歷史 1800（:114）、`wait_for_device` 30／40／30s。
  開一個 `timings` 設定區塊，至少收心跳間隔、HTTP timeout、驗證輪詢三項。
- **A12 backend 幾乎無型別註記** — 公開方法皆無 annotation，回傳 dict 形狀只存在 docstring；
  同專案的 `app_config`／`paths`／`ip_core` 都有。
- **A13 print 與 logger 雙軌且不對稱** — 137 個 `print()`，多處只 print 不 log
  （`_activate_connection_state` :178-197 的成功／失敗全部只印終端機）。
  web 模式下終端機通常無人盯著，這些訊息等同遺失。

### B. 前端結構

- **B1 `app.js` 是單一 1900 行 `setup()`，return 手工維護約 90 個鍵** — 漏加一個鍵
  模板就靜默顯示空白（Vue 3 prod build 不報 warning）。
  **Vue 3 支援原生 ES module，不需要 build step**：`<script type="module">` +
  `vue.esm-browser.prod.js`（同樣 vendored），拆成 `useDevice` / `useCharts` /
  `useIpConfig` / `useLabels` / `useLogs` / `useTheme`。這是前端投報率最高的一項。
- **B2 圖表歷史在所有頁面持續累積** — `app.js:318-337`。使用者整天停在通道控制頁，
  記憶體照樣長到 1800 點 ×（2 + N 通道）。後端 `/api/history` 已存同一份歷史且
  `_initCharts()` 進頁就會撈 30 分鐘，前端這份純屬重複。
- **B3 消失的通道 key 不會被清** — `app.js:329-335` 的 shift 迴圈跑全部 key，
  但 push 只處理當下 payload 有的通道；某通道從 payload 消失後（模組被拔除而未觸發
  設備切換偵測）陣列不再被清，也永遠留在記憶體。push 後刪掉 `state.channels` 不存在的 key。
- **B4 11 處 `setTimeout` 清訊息未被追蹤** — `app.js:738, 762, 1084, 1184, 1277, 1295,
  1338, 1394, 1456, 1464, 1488`。`onUnmounted` 清了其他 timer 但沒清這些。
  SPA 目前不卸載根元件所以無害，**但 B1 拆成 composable 後就會變成真的洩漏**。
  包一個 `flashFeedback()` helper，順帶消除 11 份重複樣板。
- **B5 系統狀態區塊整段複製兩份** — `index.html:118-143` 與 `:224-249`，
  26 行逐字重複，靠 `:221-223` 的註解提醒同步。註解不是機制——這正是 `4006f55`
  那類「改了一處沒改另一處」的溫床。抽成 `<sys-status-panel>` 全域元件
  （`app.js:1925` 的 `ui-icon` 已示範 in-DOM template 也能註冊元件）。
- **B6 無障礙全面缺失**：
  - 側邊欄是 `<li @click>`，無 `tabindex`／`role`／鍵盤事件（`index.html:84-95`）——
    Tab 完全跳過，鍵盤使用者**無法切換頁面**，而這是全站唯一導覽機制。
  - 13 個 `<label class="field-label">` 都沒有 `for`（:1071, 1109, 1229, 1367, 1376,
    1380, 1384, 1435, 1490, 1539, 1542, 1546, 1550）。
  - 無 `:focus-visible`：`style.css` 全檔 `:focus` 僅 8 處且全是 input／select，
    `.log-select:focus` 還主動 `outline: none`；數十顆按鈕鍵盤操作下看不出焦點。
  - 四個 modal（`index.html:452, 964, 1585, 1631`）無 Esc 關閉、無焦點陷阱、
    無 `role="dialog"`；`app.js` 全檔 `Escape` 命中 0 次。:1631 那個會重啟服務並讓實機斷線。
  - 建議與 B5 一併做（改動落在同一批行）。

### C. 測試

- **C1 40+ REST 端點零 HTTP 層測試** — 全 repo 無 `TestClient`。
  新增 `tests/test_web_api.py`，demo 模式下跑過所有 GET 與可安全重入的 POST。
- **C2 demo 模式被 import 期的 `sys.argv` 綁死** — `web/app.py:29`。
  demo 功能完整（假 payload／webif／網卡、可讀寫 hostname），是理想測試替身，
  但測試只能靠 `sys.argv` + `importlib` 重載的 hack。
  改 `os.environ.get("CAPAROC_DEMO") == "1" or "--demo" in sys.argv`，
  並把重複的 `_load_web_app()` 抽進 `tests/conftest.py`。
- **C3 `caparoc_ip_config.py`（601 行）與 `caparoc_controller.py`（970 行）零測試** —
  前者含 DHCP mini-server、MAC 偵測三條路徑、靜態 IP 寫入（寫錯會讓現場設備失聯）。
- **C4 前端 5900 行零 lint 零測試** — 5.2.3 的 `<ui-icon />` 事故正是靜態檢查可攔的類別
  （當時還先誤判為快取，白繞一圈）。最小成本：pytest 加一支純文字回歸測試，
  斷言 `index.html` 不得出現自閉合的自訂元素，不需 Node。
- **C5 無 CI、無 pre-commit、無型別檢查** — 文件裡「81 passed」「171 passed」與實際
  179 三個數字互相矛盾，正是沒有權威來源的症狀。
  `.github/workflows/ci.yml`（windows-latest + py3.12，ruff + pytest）；
  pre-commit 只掛 `ruff check`（尊重 `ruff.toml` 檔頭「刻意不導入 formatter」的決定）。

### D. 設定

- **D1 `config.example.json` 與 `DEFAULTS` 的 `default_ip` 不同** —
  範本 `192.168.50.10` vs `app_config.py:56` 的 `192.168.2.111`，
  而範本自稱「省略者取 DEFAULTS」。加測試斷言兩者每個鍵路徑一致。
- **D2 `labels` 區塊在 `DEFAULTS` 但範本完全沒提** — 程式會寫進使用者的 config.json，
  使用者看到一個範本從未說明的區塊。比照 `device.recent` 加 `_comment`。
- **D3 `config.json` 混入執行期資料** — `device.recent` 與 `labels` 跟使用者設定同檔，
  想 reset 設定會連標籤一起洗掉。拆成 `config.json` + `state.json`。

---

## §4 低優先（清理）

- **4-1 `archive/` 五支舊版程式簽進版控**（約 357 KB，`caparoc_controller_old.py` 151 KB，
  自 2025-05 未動）。git 本身就是歷史；打 tag（如 `pre-v4-archive`）後刪除。
- **4-2 `docs/` 約 11,400 行且互相重疊** — `TODO.md` 自己承認底下 1600 行是歷史，
  其「已完成功能」章節（約 580 行）與 CHANGELOG 同源。
  歷史段落移入 `docs/history/TODO_ARCHIVE.md`；CHANGELOG 按年切檔。
- **4-3 `AIagent_init.md` 不進版控且過時** — 專案名寫成 `Caparoc_breaker_control`，
  內含與實際工作方式衝突的通用樣板；且無 `CLAUDE.md`／`AGENTS.md`，
  等於每台機器的 agent 指引都不同。把真正專案特有的規則（版號鐵則、config 單一來源、
  `tests/manual` 慣例、打包三步驟）萃取成進版控的 `CLAUDE.md`。
- **4-4 `caparoc_cli.exe` 從未存在** — `src/version.py:72-78` 與 `PACKAGING_SOP.md` C 節
  以「兩個 exe 可能在不同 commit」論證 `BUILD_HASH` 的必要性，但 spec 的
  console／quiet 兩支是同一份 Analysis 同時產出，必然同 commit。
- **4-5 vendor 腳本的 `?v=` 手寫** — `index.html:1664-1666` 的 Chart.js／hammer／zoom
  走手寫版號，與 `{{ app_version }}` 機制脫鉤；升級卻忘了改就是
  TODO #11 已解決過一次的同一類故障。
- **4-6 CSS token 缺口** — log 等級配色是 12 組寫死 hex × 2 主題 = 24 個裸色值
  （`style.css:1995-2010`、`:2196-2210`）；另 `border-radius` 7 種值、
  `font-size` 8 種 rem 值無 token。
- **4-7 760px 以下只有 6 條規則**（`style.css:2213-2219`）— `.ch-table`（5 欄）、
  `.data-table`（7 欄）、`.chart-toolbar`（6 顆按鈕）都會橫向溢出；
  且 `app.js:117` 的側邊欄自動收合用 640px，與 CSS 的 760px 斷點不一致。
- **4-8 `tests/check_connection.py`（224 行）與 `tests/diagnostic_tools.py`（549 行）
  是腳本不是測試** — 兩者都需實機、都無 `test_*` 函式，性質同 `tests/manual/`；
  `pytest.ini:30` 甚至為它們特地放行。2026-09-04 的 collection error 事故根因就是這種混放。
- **4-9 文件指向不存在的 `caparoc_gui.py`** — `caparoc_backend.py:5`、
  `logging_manager.py:7,46,318`，`enable_gui_queue` 路徑因此永遠是死的。
- **4-10 依賴只有下限無上限** — `fastapi>=0.136.0` 等全部無上界；
  FastAPI／uvicorn 的破壞性變更會影響 lifespan 與 WebSocket。
  另 `pyinstaller` 是未註解掉的生產依賴（其他開發工具都已註解）。

---

## §5 值得保留的優點（重構時勿弄丟）

- **註解多在解釋「為什麼」並指向具體事故**：`app_config.py:144-155` 的 `_write_lock`
  記錄了實測復現步驟（「8 個通道標籤同時 POST，HTTP 全部 200，實際只存下 2 筆」）；
  `version.py:116-160` 的「凍結的 hash 比沒有 hash 更糟：它會說謊」；
  `app.js:1119-1123`、`:268-273` 亦然。
- **`pytest.ini` 三道防線**（`testpaths` / `norecursedirs` / `python_files`）
  且檔頭載明 2026-09-04 事故緣由。
- **`ruff.toml` 只收會指出真實缺陷的規則**，刻意排除 formatter 並說明理由。
- **`.gitignore` 白名單組合精確** — `git ls-files` 逐項驗證，無任何 log／build／dist／
  `config.json`／`nominal_probe_cache.json`／`__pycache__` 被追蹤。
- **vendor 全部本地化** + `vendor/README.md` 上游對照表，對離線 exe 場景是正解。
- **前端無 `innerHTML`／`v-html`**，所有設備字串走插值，XSS 面為零。
- **`caparoc_http.py` 整支**：純函式、永不 raise、parser 可獨立測試——
  可作為其他模組的重構目標形狀。
- **`_cip_set_detail`（`backend.py:436-449`）** 對「設備明確回錯」與「改 IP 後拿不到回應」
  的區分，是正確的協定層設計。
