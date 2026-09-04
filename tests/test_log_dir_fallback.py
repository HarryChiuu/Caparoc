#!/usr/bin/env python3
"""
log 目錄建立防護測試（Phase 5.0 打包前必修 ③，不需設備、不需網路）。

── 為什麼需要這支測試 ──────────────────────────────────────────────
`_setup_logger()` 的 `log_dir.mkdir(...)` 在 **import 期間**執行。exe 若放在
唯讀位置（無管理員權限的 Program Files、唯讀網路磁碟、防寫 USB），mkdir 會
拋 `PermissionError`，程式在任何畫面出現之前就以 traceback 退出，使用者只
看到一個閃一下就消失的黑視窗。

本測試釘住：mkdir 失敗時改退回 `%LOCALAPPDATA%\\Caparoc\\logs`，且不再向上
拋例外中止程式。
"""

import logging
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import logging_manager  # noqa: E402


def _make_manager(log_dir):
    """不經 __init__（會真的架 handler 寫檔到預設路徑），直接組出可測的實例。"""
    mgr = logging_manager.LogManager.__new__(logging_manager.LogManager)
    mgr.config = dict(logging_manager.LogManager.DEFAULT_CONFIG)
    mgr.config["log_dir"] = str(log_dir)
    mgr._logger = logging.getLogger("caparoc.test_log_dir_fallback")
    return mgr


def test_mkdir_permission_error_falls_back_to_localappdata(tmp_path, monkeypatch):
    """主要 log 目錄 mkdir 失敗時，不拋例外，改用 LOCALAPPDATA 下的路徑。"""
    fake_localappdata = tmp_path / "fake_localappdata"
    fake_localappdata.mkdir()
    monkeypatch.setenv("LOCALAPPDATA", str(fake_localappdata))

    unwritable = tmp_path / "readonly_logs"
    mgr = _make_manager(unwritable)

    real_mkdir = Path.mkdir

    def _mkdir_side_effect(self, *args, **kwargs):
        if self == unwritable:
            raise PermissionError("模擬唯讀位置")
        return real_mkdir(self, *args, **kwargs)

    with patch.object(Path, "mkdir", autospec=True, side_effect=_mkdir_side_effect):
        mgr._setup_logger(enable_gui_queue=False)

    fallback_dir = fake_localappdata / "Caparoc" / "logs"
    assert fallback_dir.exists(), "應退回並實際建立 LOCALAPPDATA 下的 log 目錄"

    # handler 必須真的指向退回目錄，不能停在「印出訊息但繼續寫入原本壞掉的路徑」
    file_handlers = [h for h in mgr._logger.handlers if hasattr(h, "baseFilename")]
    assert file_handlers, "應至少掛上一個檔案 handler"
    for h in file_handlers:
        assert str(fallback_dir) in h.baseFilename, (
            f"handler 寫入路徑應在退回目錄下，實際: {h.baseFilename}"
        )


def test_mkdir_success_does_not_use_fallback(tmp_path, monkeypatch):
    """正常可寫入時，不應誤觸退回邏輯。"""
    fake_localappdata = tmp_path / "fake_localappdata"
    fake_localappdata.mkdir()
    monkeypatch.setenv("LOCALAPPDATA", str(fake_localappdata))

    log_dir = tmp_path / "logs"
    mgr = _make_manager(log_dir)
    mgr._setup_logger(enable_gui_queue=False)

    assert log_dir.exists()
    assert not (fake_localappdata / "Caparoc").exists()
