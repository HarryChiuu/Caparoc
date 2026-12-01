# tests/manual — 需實機或管理員權限的手動工具

這裡的東西**不是自動化測試**，`pytest` 也不會收集（見專案根目錄 `pytest.ini`
的 `norecursedirs`）。它們需要真的連上設備、或需要管理員權限、或是互動式選單。

自動化測試在上一層的 `tests/test_*.py`，不需實機、不需網路，用 `uv run pytest` 執行。

命名慣例：`check_*.py` 為診斷工具（多數唯讀），`*_tool.py` 為會改動設備的工具。

| 檔案 | 用途 | 會不會改到設備 | 未帶 IP 時的預設 |
|------|------|----------------|------------------|
| `check_hostname.py` | 主機名稱來源診斷：分辨畫面上的名稱來自 attr 5 的 Domain Name 還是 attr 6 的 Host Name | ❌ 唯讀 | `192.168.50.111` |
| `check_network_info.py` | 讀取 IP / 遮罩 / 閘道 / MAC / hostname（0xF5、0xF6） | ❌ 唯讀 | `192.168.50.111` |
| `check_ip_config.py` | 互動式選單：讀取網路設定、設定靜態 IP、切換 DHCP | ⚠️ 選項 2/3 會改 | `192.168.50.221` |
| `check_scapy_dcp.py` | PROFINET DCP 探測（需**管理員**權限，scapy raw socket） | ❌ 唯讀 | `192.168.2.111` |
| `dcp_ip_config_tool.py` | 互動式選單：監聽 DHCP Discover 取得 MAC、新設備完整設定（mini DHCP server 分配 IP → CIP 固化為靜態）。需**管理員**權限；選單中的 DCP Identify／Set IP 項目對 CAPAROC 無效，僅保留提示 | ⚠️ 選項 5 會改 | 不需 IP（PC 須在 `192.168.50.x` 網段，且 port 67 未被 BootP-DHCP Tool 佔用） |

執行方式（在專案根目錄；一律用 `uv run`，直接用系統 Python 會缺套件）：

```bash
uv run python tests/manual/check_hostname.py 192.168.50.111
```

需要管理員權限的兩支，請在「以系統管理員身分執行」的終端機中同樣以 `uv run python ...` 執行。
各腳本檔頭 docstring 中的 `python tests/manual/...` 範例同樣要加上 `uv run`。
