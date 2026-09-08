"""
主控台輸出編碼防護
==================

**問題**：本專案有 400+ 處 `print()` 帶 emoji（✅ ❌ ⚠️ 🔍 …）。Windows 的
**真實主控台**在 Python 3.6+ 走 Unicode API（PEP 528），emoji 印得出來；
但 stdout 一旦被**導向檔案或 pipe**（打包成 exe 由排程／服務啟動、
`python web/app.py > run.log`、被其他程式包起來執行），就會退回地區編碼
——繁體中文 Windows 是 **cp950**，裝不下任何 emoji。

**為什麼這比「畫面難看」嚴重**：這些 `print` 多半在 `try` 區塊內，
`UnicodeEncodeError` 會被外層的 `except Exception` 當成「操作失敗」吞掉。
實測 `CaparocBackend.connect()` 就這樣在設備完全正常（ping 通、CIP 可連）
的情況下回報連線失敗，log 只留下一行看不出所以然的：

    [ERROR] [CONN] connect() 例外: 'cp950' codec can't encode character '\u274c'

使用者看到的是「連不上設備」，實際上設備好好的。

**修法**：在進入點把 stdout/stderr 的 `errors` 改成 `replace`，裝不下的字元
退化成 `?`，不再拋例外。

⚠️ **刻意不改 `encoding`**：改成 UTF-8 會讓 cp950 主控台的**中文**變亂碼——
為了救裝飾用的 emoji 去弄壞真正重要的訊息，是賠本生意。

用法（每個進入點在 **任何輸出之前** 呼叫一次，重複呼叫無害）::

    from console_io import force_safe_stdio
    force_safe_stdio()

── 第二個問題：PyInstaller windowed 模式下 sys.stdout 是 None ──────────
2026-09-08 實測 `caparoc-quiet.exe`（`console=False`）：程式**啟動就崩潰**，
log 留下：

    AttributeError: 'NoneType' object has no attribute 'isatty'
    ValueError: Unable to configure formatter 'default'

根因是 uvicorn 設定 logger 時會呼叫 `sys.stderr.isatty()` 判斷要不要上色。
`console=False` 打包出的 exe 沒有任何 console 可接，`sys.stdout` 與
`sys.stderr` 直接是 **None**，不是「無法寫入的流」——`stream.reconfigure()`
那段 try/except 早就防到了 stream 是 None 的情況本身不會讓程式崩潰，但
**沒有換掉這個 None**，於是後面任何函式庫（uvicorn、logging.StreamHandler
等）只要對它呼叫方法就會炸。

**修法**：is None 時換成一個吃得下任何呼叫、什麼都不做的假流，而不是留著
None 讓每個呼叫端各自處理。這是 `pythonw.exe` / windowed exe 的通用陷阱，
不是本專案獨有——但只有真的打包成 windowed 模式才會發生，開發模式下
`sys.stdout` 永遠是真的 stream，故先前的試打包（console=True）沒踩到過。
"""

import sys


class _NullStream:
    """裝不下任何東西也不會抱怨的假流，換掉 windowed exe 底下的 None。

    只實作函式庫實際會呼叫到的方法——這不是要偽裝成完整的 file-like
    物件，只是不讓「stdout 是 None」這件事把非本專案程式碼（uvicorn、
    logging）炸掉。
    """

    def write(self, *_a, **_k):
        return 0

    def flush(self):
        pass

    def isatty(self):
        return False


def force_safe_stdio() -> None:
    """讓 print 不會因為主控台編碼裝不下某個字元而拋 UnicodeEncodeError。

    同時處理 windowed exe 下 stdout/stderr 為 None 的情況——見上方模組
    docstring「第二個問題」。
    """
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name, None)
        if stream is None:
            # windowed 模式（PyInstaller console=False）：沒有 None 可
            # reconfigure，直接換成假流。必須先做這步，否則下面的
            # reconfigure 呼叫在 stream 為 None 時雖不崩潰，但也留不下
            # 任何看得懂 isatty() 的東西給後面的函式庫用。
            setattr(sys, name, _NullStream())
            continue
        try:
            stream.reconfigure(errors="replace")
        except Exception:
            # 理由同上：沒得保護不該讓程式起不來，一律吞掉。
            pass
