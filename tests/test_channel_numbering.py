"""
全域通道編號（緊湊編號）一致性測試 — 不需實機、不需網路。

── 為什麼需要這支測試 ──────────────────────────────────────────────
2 通道模組在 Input Assembly 裡仍佔 4 個通道位置，CH3/CH4 的 nominal=0（空槽）。
Web UI 與 `on`/`off` 走 _ch_id_map 的緊湊編號（跳過空槽），但 5.5.1 以前
CLI 的 `s` 與額定電流訊息用等差公式 (module-1)*4+ch，CLI 啟動時也不建地圖。
M1 為 2 通道、M2 為 4 通道時：`s` 把 M2.CH1 標成 #5，但 `on 5` 開的是 M2.CH3。
"""
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "src"))

from caparoc_backend import CaparocBackend  # noqa: E402


@pytest.fixture
def backend():
    b = CaparocBackend.__new__(CaparocBackend)
    b.channels_per_module = 4
    b.module_count = 2
    b._ch_id_map = {}
    return b


def _mixed_map():
    """M1 = 2 通道、M2 = 4 通道：_read_current_status() 建出的緊湊地圖。"""
    return {1: (1, 1), 2: (1, 2), 3: (2, 1), 4: (2, 2), 5: (2, 3), 6: (2, 4)}


def test_global_channel_uses_compact_map(backend):
    backend._ch_id_map = _mixed_map()
    assert backend.get_global_channel(2, 1) == 3     # 公式會算成 5
    assert backend.get_global_channel(2, 4) == 6


def test_global_channel_roundtrips_with_module_and_channel(backend):
    backend._ch_id_map = _mixed_map()
    for gch in backend._ch_id_map:
        assert backend.get_global_channel(*backend.get_module_and_channel(gch)) == gch


def test_global_channel_falls_back_to_formula_without_map(backend):
    assert backend.get_global_channel(2, 1) == 5


def test_channel_count_excludes_empty_slots(backend):
    backend._ch_id_map = _mixed_map()
    assert backend.get_channel_count() == 6          # 不是 module_count*4 = 8


def test_channel_count_falls_back_without_map(backend):
    assert backend.get_channel_count() == 8


def test_channel_label_matches_compact_number(backend):
    backend._ch_id_map = _mixed_map()
    label, gch = backend._channel_label(2, 1)
    assert gch == 3
    assert label == "M2.CH1 (#3)"
