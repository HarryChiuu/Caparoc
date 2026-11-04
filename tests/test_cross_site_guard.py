"""
跨站寫入防護的單元測試。

`web/app.py` 的 `_is_cross_site()` 是整道防線的判斷邏輯：寫入請求（POST／PUT／
DELETE）若帶有 `Origin`，其主機與埠必須等於 `Host` 標頭，否則視為別的網站的頁面
在利用使用者的瀏覽器操作設備。

為什麼值得測：判斷錯誤的兩個方向代價都高，而且都沒有錯誤訊息——
  - 誤放行：任何網頁都能對區網內的控制 API 發請求（切通道、改 IP）
  - 誤擋：正常使用者按下開關卻得到 403，現場以為設備壞了

middleware 本身只是把這個函式接上 403，專案沒裝 httpx（TestClient 需要），
所以測判斷函式而不是起一個 client。
"""
import importlib.util
import sys
from pathlib import Path

_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(_ROOT / "src"))


def _load_web_app():
    spec = importlib.util.spec_from_file_location("caparoc_web_app_guard", _ROOT / "web" / "app.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_is_cross_site = _load_web_app()._is_cross_site


def test_same_origin_is_allowed():
    # 區網其他電腦用 IP 開頁面，再從該頁面按開關
    assert _is_cross_site("http://192.168.2.50:8001", "192.168.2.50:8001") is False
    # 本機用 localhost
    assert _is_cross_site("http://localhost:8001", "localhost:8001") is False


def test_host_comparison_ignores_case():
    assert _is_cross_site("http://PC01.corp:8001", "pc01.corp:8001") is False


def test_other_site_is_rejected():
    assert _is_cross_site("https://evil.example", "192.168.2.50:8001") is True


def test_same_host_different_port_is_rejected():
    # 本機另一個埠上的頁面（例如別的開發伺服器）不是同源
    assert _is_cross_site("http://localhost:3000", "localhost:8001") is True
    # 自動換埠：頁面在 8001、API 在 8002 也不是同源
    assert _is_cross_site("http://192.168.2.50:8001", "192.168.2.50:8002") is True


def test_null_origin_is_rejected():
    # 沙盒 iframe 與 file:// 頁面送出的 Origin 就是字串 "null"
    assert _is_cross_site("null", "localhost:8001") is True


def test_no_origin_is_allowed():
    # curl、腳本、測試不帶 Origin；這道防線不是身分驗證，不擋它們
    assert _is_cross_site(None, "localhost:8001") is False
    assert _is_cross_site("", "localhost:8001") is False


def test_missing_host_with_origin_is_rejected():
    assert _is_cross_site("http://localhost:8001", None) is True
