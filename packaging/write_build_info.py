#!/usr/bin/env python3
"""
把當下的 git commit hash 寫進 `src/_build_info.txt`，供打包時內嵌。

── 為什麼需要這一步 ────────────────────────────────────────────────
`src/version.py` 的 `__version__` 是手寫的，而 Web 與 CLI 是**兩個各自獨立
打包的 exe**，可能在不同 commit 上被打包出去。光靠版號無法回答「現場這支
exe 到底是哪次改動打包的」——exe 裡沒有 .git，使用者機器上也沒有這個 repo，
所以 hash 必須在**打包當下**寫成檔案一起收進去。

開發模式不需要跑這支：`version.py` 找不到 `_build_info.txt` 時會自己去問
`git rev-parse`。這支的存在意義**只在打包情境**。

── 用法 ────────────────────────────────────────────────────────────
    python packaging/write_build_info.py      # 打包前執行一次

工作目錄不限（路徑一律以本檔案位置推算）。寫入的檔案不進版控。
"""

import subprocess
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent

# 本檔也是一個進入點，同樣要在任何輸出之前掛上編碼防護——打包腳本常被
# CI 或批次檔以重導向方式執行，正是 cp950 裝不下 emoji 的情境。
sys.path.insert(0, str(_ROOT / "src"))
from console_io import force_safe_stdio  # noqa: E402

force_safe_stdio()

_OUT = _ROOT / "src" / "_build_info.txt"


def main() -> int:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=_ROOT, capture_output=True, text=True, timeout=10,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"[build-info] 無法執行 git: {exc}", file=sys.stderr)
        return 1

    if out.returncode != 0:
        print(f"[build-info] git 失敗: {out.stderr.strip()}", file=sys.stderr)
        return 1

    commit = out.stdout.strip()
    if not commit:
        print("[build-info] git 回傳空的 hash", file=sys.stderr)
        return 1

    # 工作區有未提交的變更時標上 -dirty。打包一份「跟任何 commit 都不完全相符」
    # 的產物是常見狀況（臨時改個參數就打包），但現場回報問題時必須看得出來，
    # 否則會拿著 hash 去 checkout，得到的卻不是這支 exe 實際跑的程式碼。
    status = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=_ROOT, capture_output=True, text=True, timeout=10,
    )
    if status.returncode == 0 and status.stdout.strip():
        commit += "-dirty"
        print("[build-info] ⚠️ 工作區有未提交變更，hash 標記為 -dirty")

    _OUT.write_text(commit, encoding="utf-8")
    print(f"[build-info] {commit} → {_OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
