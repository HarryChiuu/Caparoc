#!/usr/bin/env python3
"""
/api/logs 的篩選、搜尋、筆數統計與「暫停後新紀錄」計數（不需設備、不需網路）

用法：
  uv run python -m pytest tests/test_logs_api.py

── 為什麼需要這支測試 ──────────────────────────────────────────────
5.5.0 的日誌頁從「10/20 筆分頁」改成「單一捲動區＋等級標籤＋搜尋＋暫停提示」，
前端完全依賴這支 API 回傳的 counts／latest_id／new_since。它們算錯的話畫面
不會報錯，只會顯示錯的數字（標籤上的筆數、「有 N 筆新紀錄」），很難察覺。
"""
import importlib.util
import sys
from pathlib import Path

_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(_ROOT / "src"))


def _load_web_app():
    """web/ 不是 package，用 importlib 直接載入 app.py（import 時不會連線設備）。"""
    spec = importlib.util.spec_from_file_location("caparoc_web_app_logs", _ROOT / "web" / "app.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


app_mod = _load_web_app()

# 依序 id 1..7，最舊在前（與 _LOG_BUFFER 的 append 順序一致）
_FIXTURE = [
    ("DEBUG",    "除錯訊息"),
    ("INFO",     "連線成功: 192.168.2.111"),
    ("SYSTEM",   "Web 服務啟動"),
    ("WARNING",  "設備失聯 (192.168.2.111)"),
    ("ERROR",    "開啟失敗"),
    ("CRITICAL", "總關斷"),
    ("INFO",     "M1.CH1 開啟 命令送出"),
]


def _fill_buffer():
    app_mod._LOG_BUFFER.clear()
    for i, (level, msg) in enumerate(_FIXTURE, start=1):
        app_mod._LOG_BUFFER.append(
            {"id": i, "ts": 0, "time": "12:00:00", "level": level, "logger": "caparoc", "msg": msg}
        )


def _get(level="all", limit=200, offset=0, q="", since_id=0):
    # 直接呼叫路由函式：Query() 預設值只在 FastAPI 注入時才會展開，所以每個參數都要明確給
    return app_mod.get_logs(level=level, limit=limit, offset=offset, q=q, since_id=since_id)


def test_counts_cover_every_level_once():
    _fill_buffer()
    r = _get()
    assert r["counts"] == {"all": 7, "info": 3, "system": 1, "warning": 1, "error": 2}
    # 四個互斥類別加起來必須等於全部，否則標籤列的數字對不起來
    assert sum(r["counts"][k] for k in ("info", "system", "warning", "error")) == r["counts"]["all"]


def test_newest_first_and_latest_id():
    _fill_buffer()
    r = _get()
    assert [e["id"] for e in r["entries"]] == [7, 6, 5, 4, 3, 2, 1]
    assert r["latest_id"] == 7


def test_level_filter_single_groups():
    _fill_buffer()
    assert [e["level"] for e in _get(level="error")["entries"]] == ["CRITICAL", "ERROR"]
    assert [e["level"] for e in _get(level="warning")["entries"]] == ["WARNING"]
    assert [e["level"] for e in _get(level="info")["entries"]] == ["INFO", "INFO", "DEBUG"]


def test_legacy_warn_filter_still_works():
    _fill_buffer()
    levels = {e["level"] for e in _get(level="warn")["entries"]}
    assert levels == {"WARNING", "ERROR", "CRITICAL", "SYSTEM"}


def test_search_is_case_insensitive_and_drives_counts():
    _fill_buffer()
    r = _get(q="  web  ")
    assert [e["msg"] for e in r["entries"]] == ["Web 服務啟動"]
    # counts 反映搜尋後的結果，標籤上的數字才會跟畫面一致
    assert r["counts"]["all"] == 1 and r["counts"]["system"] == 1


def test_new_since_ignores_filters():
    _fill_buffer()
    # 暫停在 id=4；之後進來 5、6、7 三筆。即使目前篩選 ERROR、搜尋關鍵字，
    # 「有 N 筆新紀錄」計的仍是所有新紀錄。
    assert _get(level="error", q="開啟", since_id=4)["new_since"] == 3
    assert _get()["new_since"] == 0


def test_limit_takes_newest_prefix():
    _fill_buffer()
    r = _get(limit=2)
    assert [e["id"] for e in r["entries"]] == [7, 6]
    assert r["total"] == 7


def test_empty_buffer():
    app_mod._LOG_BUFFER.clear()
    r = _get()
    assert r["entries"] == [] and r["latest_id"] == 0 and r["counts"]["all"] == 0
