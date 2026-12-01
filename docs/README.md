# Documentation 文件目錄

此目錄包含 **CAPAROC PM EIP ECB 控制系統**（`Caparoc5`）的所有文件。
專案總覽、環境建置（uv）與快速開始請見根目錄的 [README.md](../README.md)。

> **更新日期**: 2026-12-01

## 📚 快速導航

### 🎯 使用者文件
- **[USER_GUIDE.md](USER_GUIDE.md)** - 使用者操作指南（Web UI + CLI）
- **[delivery/DELIVERY_MANUAL.md](delivery/DELIVERY_MANUAL.md)** - 交付技術文件（給現場工程師／維運，只涵蓋 exe）；`uv run --with markdown --with pypdf python docs/delivery/build_pdf.py` 產出 PDF 至 `output/`
- **[DIAGNOSTIC_TOOLS_GUIDE.md](DIAGNOSTIC_TOOLS_GUIDE.md)** - 連線診斷工具（`tests/diagnostic_tools.py`、`tests/check_connection.py`）使用指南

### 💻 開發文件
- **[WEB_UI_FEATURE_REFERENCE.md](WEB_UI_FEATURE_REFERENCE.md)** - Web UI 頁面、HTTP REST API 與 WebSocket 參考
- **[CLI_PROGRAM_FLOW.md](CLI_PROGRAM_FLOW.md)** - CLI 完整程式流程（caparoc_controller + backend）
- **[DEVELOPMENT_NOTES.md](DEVELOPMENT_NOTES.md)** - 開發技術備忘錄（技術決策、踩坑經驗、不能做的事）
- **[NOMINAL_CURRENT_IMPLEMENTATION.md](NOMINAL_CURRENT_IMPLEMENTATION.md)** - 額定電流設定實作細節
- **[PACKAGING_SOP.md](PACKAGING_SOP.md)** - 在另一台主機上建立打包環境、產出 Windows／Linux 執行檔

### 🗂️ 記錄（歷史資料，內容以撰寫當時為準，不一定反映現況）
- **[CHANGELOG.md](CHANGELOG.md)** - 變更記錄，以日期分節（唯一的變更清單）
- **[TODO.md](TODO.md)** - 工作佇列（開頭「目前的工作佇列」）與歷次設計決策記錄
- **[CODE_REVIEW_2026-09-15.md](CODE_REVIEW_2026-09-15.md)** - 2026-09-15 全專案程式碼審視的一次性快照
- **[CHANNEL_LABELS_PLAN.md](CHANNEL_LABELS_PLAN.md)** - 通道自訂標籤（4.3.6）實作規劃與設計決策（已實作完成）
- **[history/](history/)** - 已過時或被取代的歷史文件

### 📦 特殊資料夾
- **[vendor/](vendor/)** - 原廠文件與配置檔案（EDS、手冊）
- **[diagrams/](diagrams/)** - 架構圖與流程圖（HTML + PNG）

---

## 📂 資料夾說明

### [vendor/](vendor/)
存放原廠提供的文件和配置檔案
- **CAPAROC_PM_EIP.eds** - EtherNet/IP 設備描述檔
- **manual-Ch6~7.pdf** - 原廠操作手冊（第 6-7 章）
- 詳見: [vendor/README.md](vendor/README.md)

### [history/](history/)
存放已過時或被取代的歷史文件
- 舊版流程圖
- 已失敗的實作方案
- 早期測試分析
- 詳見: [history/README.md](history/README.md)

### [diagrams/](diagrams/)
架構圖與流程圖。每張圖有可互動的 HTML（深淺色主題）、原始資料 JSON，以及
`*.visual-check.*` 視覺檢查截圖（PNG，1440×900 與 2048×1320、深淺色各一）
- **caparoc-architecture** - 系統架構圖
- **caparoc-cli-workflow** - CLI 操作流程圖

---

## 🔄 文件關係圖

```
使用者 → ../README.md（環境建置、啟動）
  ↓
       USER_GUIDE.md（Web UI 主要操作方式）
  ↓
遇到問題 → DIAGNOSTIC_TOOLS_GUIDE.md

開發人員 → CLI_PROGRAM_FLOW.md → 程式碼實作
           WEB_UI_FEATURE_REFERENCE.md → HTTP API / WebSocket
           DEVELOPMENT_NOTES.md → 技術決策與踩坑記錄

打包交付 → PACKAGING_SOP.md

維護人員 → CHANGELOG.md + TODO.md

參考資料 → vendor/ (原廠文件)
架構圖   → diagrams/ (系統架構、CLI 流程)
歷史記錄 → history/、CODE_REVIEW_2026-09-15.md、CHANNEL_LABELS_PLAN.md
```

---

## 📝 文件更新規範

### 更新時機

| 文件 | 更新時機 |
|------|----------|
| **CLI_PROGRAM_FLOW.md** | 程式流程邏輯變更時 |
| **USER_GUIDE.md** | 命令、頁面或操作方式變更時 |
| **delivery/DELIVERY_MANUAL.md** | 介面、設定檔或交付內容變更時（截圖在 `delivery/images/`，改完重跑 build_pdf.py） |
| **WEB_UI_FEATURE_REFERENCE.md** | 新增 API 端點或頁面時 |
| **DIAGNOSTIC_TOOLS_GUIDE.md** | 診斷工具功能變更時 |
| **PACKAGING_SOP.md** | 打包流程、產物名稱或環境變更時 |
| **CHANGELOG.md** | 每次變更（含版號異動）時 |
| **TODO.md** | 完成/新增功能時 |

### 撰寫原則
- ✅ 使用清晰的中文說明
- ✅ 提供程式碼範例（執行指令一律寫成 `uv run ...`）
- ✅ 包含決策理由
- ✅ 註明更新日期
- ✅ 保持與程式碼同步

---

## 🆕 最近更新

文件與程式碼的變更一律記錄在 **[CHANGELOG.md](CHANGELOG.md)**（以日期分節）。

> 這裡**刻意不再維護第二份變更清單**。原本的「最近更新」章節停在 2026-05-25、
> 落後三個多月都沒人發現，正說明重複的來源只會過期。要查最近改了什麼，
> 一律看 CHANGELOG。

---

**Maintained by**: Harry Chiu
