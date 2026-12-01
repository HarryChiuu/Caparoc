# exe 瘦身計畫：網卡查詢改用 psutil、打包排除 scapy（5.5.3）

> **日期**: 2026-12-01
> **狀態**: 已完成（commit `033edf0`）；實機驗證待現場
> **對應版本**: 5.5.2 → 5.5.3

## 背景

5.5.2 的兩支 exe 各 20.4 MB。拆開 PyInstaller 的 PKG／PYZ 後，未壓縮內容約 39.5 MB：

| 內容 | 未壓縮 | 可否移除 |
|---|---|---|
| python313.dll、libcrypto／libssl、pydantic_core | ~21 MB | 否：直譯器、uvicorn 的 `import ssl`、FastAPI 驗證都需要 |
| **scapy** | 6.5 MB（原始碼） | **可**：exe 只用它列網卡 |
| setuptools、pydoc／pydoc_data、unittest | ~3 MB | **可**：無執行期用途（見下方「引用來源」） |
| 其他套件、前端檔案 | ~9 MB | 多數需要 |

## exe 中 scapy 的用途

只有 `src/caparoc_ip_core.py` 的兩個函式，皆為「查本機網卡」，不收發封包：

| 函式 | 呼叫端 | 用途 |
|---|---|---|
| `list_interfaces()` | `GET /api/ipconfig/interfaces` | 「搜尋設備」與「新設備初始設定」的網卡下拉選單 |
| `iface_mac_for(ip)` | DHCP 救援 `detect_dhcp_macs()` | 取本機網卡 MAC，過濾掉本機自己送出的 DHCP 流量 |

DHCP 監聽本身用 `open_dhcp_socket()` 綁 UDP/67 的一般 socket，不經 scapy。

## 變更內容

1. **`caparoc_ip_core.py`**：新增 `_psutil_ipv4_ifaces()`，以 `psutil.net_if_addrs()` 取得
   `(網卡名稱, IPv4, MAC)`；`list_interfaces()`、`iface_mac_for()` 改用它。
   - 過濾準則不變：排除 127.x、無 IP、MAC 空白或全零。
   - **MAC 一律經 `normalize_mac()`**：psutil 在 Windows 回傳 `AA-BB-CC-…`，而
     `detect_dhcp_macs()` 只做 `.lower()` 比對，未正規化會使本機過濾失效，
     本機自己的 DHCP 封包會被當成設備列出。
   - 回傳欄位不變（`name/description/ip/mac/broadcast`），前端免改；
     `description` 由硬體型號（如 `Intel(R) Ethernet …`）變為 Windows 連線名稱（如 `乙太網路 2`）。
2. **`packaging/caparoc.spec`** 的 `excludes` 加入 `scapy`、`setuptools`、`_distutils_hack`、
   `pydoc`、`pydoc_data`。
3. **不變**：CLI 的 `caparoc_ip_config.py` 仍用 scapy（不在 exe 內）；`pyproject.toml` 保留 scapy。
4. 版號 5.5.3、CHANGELOG、測試、文件（USER_GUIDE／PACKAGING_SOP 的 Npcap 說明、交付文件）同步。

### 引用來源（依 5.5.2 的 `build/caparoc/xref-caparoc.html`）

| 模組 | 被誰引用 | 排除後 |
|---|---|---|
| `scapy.all` | `caparoc_ip_core`（本次改掉） | — |
| `unittest` | 只有 `scapy.utils` | 隨 scapy 一起消失，不需另列 |
| `setuptools`、`_distutils_hack` | 只有 PyInstaller 的 `pyi_rth_setuptools` 執行期掛鉤 | 掛鉤不再執行 |
| `pydoc`、`pydoc_data` | 只有 `_sitebuiltins`（互動模式的 `help()`） | exe 不提供互動直譯器 |

## 結果

- exe **20.4 MB → 15.7 MB**（−23%），兩支皆同。
- build log 不再出現 `wpcap.dll`；`build.ps1` 七項檢查全綠，206 passed。
- 打包後 exe 冒煙測試：`/api/version` 為 `5.5.3 (033edf0)`，`/api/ipconfig/interfaces`
  回傳的網卡與 MAC 格式正確；本機以舊 scapy 寫法對照，(IP, MAC) 集合完全相同。

## 預期效果（計畫時）

- exe 約 20.4 MB → 15～16 MB。
- exe 不再需要 Npcap：未安裝時網卡選單原本退化成只有「網段」的清單，改後仍有名稱與 MAC。
- 打包時 `wpcap.dll … not found` 警告消失。

## 驗證

- 自動：`uv run pytest`（新增 `list_interfaces`／`iface_mac_for` 的過濾與 MAC 正規化測試，以 stub 取代 psutil）。
- 打包：`build.ps1` 全綠、檔案大小、DEMO 啟動冒煙測試、實際呼叫 `/api/ipconfig/interfaces`。
- **實機（待現場）**：「初始設定」頁搜尋設備找得到；「新控制模組初始設定」網卡選單正常，
  偵測 DHCP 時不會把本機 MAC 列入清單。
