#!/usr/bin/env python3
"""
產生程式圖示：web/static/favicon.svg 與 packaging/caparoc.ico。

    uv run python packaging/make_icon.py

圖形是「C 字電源環」：品牌藍圓角底、CAPAROC 的 C 做成開口朝右的電源環、
環內一道黃色閃電。兩個檔案都由本檔的同一組幾何常數產生——要改圖就改這裡、
重跑一次，不要手改其中一個檔案，否則網頁分頁和 exe 的圖示會不一致。

── 為什麼自己畫、不用 Pillow／cairosvg ───────────────────────────
.ico 是點陣圖，必須把 SVG 轉成各尺寸的像素。專案沒有影像套件，spec 還刻意
把 PIL 排除在外（見 caparoc.spec 的 excludes），為了一個圖示加依賴不划算。
圖形只有圓角矩形、圓弧、多邊形三種，用超取樣自己算覆蓋率就夠了。

── 為什麼 .ico 要放多個尺寸 ─────────────────────────────────────
Windows 會依顯示位置挑最接近的尺寸（檔案總管小圖示 16、工作列 24/32、
大圖示 48、高 DPI 與「超大圖示」256）。只放一個尺寸時其他位置會被縮放而糊掉。

⚠️ 換了圖示後檔案總管可能仍顯示舊圖，那是 Windows 的圖示快取，
   不是打包失敗；把 exe 改名或複製到別的資料夾就會看到新圖。
"""

from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SVG_OUT = ROOT / "web" / "static" / "favicon.svg"
ICO_OUT = ROOT / "packaging" / "caparoc.ico"

# ── 幾何（64×64 座標系）──────────────────────────────────────────────
VIEW = 64
CORNER = 14                         # 底板圓角半徑
RING_C = (32.0, 32.0)               # 電源環圓心
RING_R = 20.0                       # 環的中心線半徑
RING_W = 6.0                        # 環的線寬（兩端為圓頭）
GAP_DEG = 40.0                      # 右側開口：±40°
BOLT = [(39, 19), (29, 34), (35.5, 34), (33, 45), (43, 29), (36.5, 29)]

BLUE = (0x1D, 0x5A, 0xB8)
WHITE = (0xFF, 0xFF, 0xFF)
AMBER = (0xFB, 0xBF, 0x24)

ICO_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def _hex(c: tuple[int, int, int]) -> str:
    return "#%02x%02x%02x" % c


def _gap_ends() -> tuple[tuple[float, float], tuple[float, float]]:
    """開口兩端（上、下）的座標。SVG 的 y 軸朝下，所以上端是 cy - r·sin。"""
    cx, cy = RING_C
    a = math.radians(GAP_DEG)
    dx, dy = RING_R * math.cos(a), RING_R * math.sin(a)
    return (cx + dx, cy - dy), (cx + dx, cy + dy)


def build_svg() -> str:
    (x1, y1), (x2, y2) = _gap_ends()
    bolt = " ".join(f"{x:g} {y:g}" for x, y in BOLT)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {VIEW} {VIEW}">\n'
        f'  <rect width="{VIEW}" height="{VIEW}" rx="{CORNER}" fill="{_hex(BLUE)}"/>\n'
        f'  <path d="M{x1:.2f} {y1:.2f}A{RING_R:g} {RING_R:g} 0 1 0 {x2:.2f} {y2:.2f}" '
        f'stroke="{_hex(WHITE)}" stroke-width="{RING_W:g}" stroke-linecap="round" fill="none"/>\n'
        f'  <polygon points="{bolt}" fill="{_hex(AMBER)}"/>\n'
        f"</svg>\n"
    )


# ── 點陣化 ───────────────────────────────────────────────────────────
def _in_rounded_rect(x: float, y: float) -> bool:
    if not (0 <= x <= VIEW and 0 <= y <= VIEW):
        return False
    cx = min(max(x, CORNER), VIEW - CORNER)
    cy = min(max(y, CORNER), VIEW - CORNER)
    return (x - cx) ** 2 + (y - cy) ** 2 <= CORNER ** 2


_ENDS = _gap_ends()


def _in_ring(x: float, y: float) -> bool:
    half = RING_W / 2
    for ex, ey in _ENDS:                                   # 圓頭
        if (x - ex) ** 2 + (y - ey) ** 2 <= half ** 2:
            return True
    dx, dy = x - RING_C[0], y - RING_C[1]
    if abs(math.hypot(dx, dy) - RING_R) > half:
        return False
    ang = math.degrees(math.atan2(-dy, dx))                # y 朝下，翻成數學角度
    return abs(ang) >= GAP_DEG


def _in_bolt(x: float, y: float) -> bool:
    inside = False
    n = len(BOLT)
    for i in range(n):
        (xa, ya), (xb, yb) = BOLT[i], BOLT[(i + 1) % n]
        if (ya > y) != (yb > y) and x < xa + (y - ya) * (xb - xa) / (yb - ya):
            inside = not inside
    return inside


def render(size: int) -> bytes:
    """回傳 size×size 的 RGBA（由上而下），非預乘 alpha。"""
    ss = 8 if size <= 64 else 4                            # 每軸取樣數；小圖多取才不會鋸齒
    step = VIEW / size / ss
    out = bytearray()
    for py in range(size):
        for px in range(size):
            r = g = b = a = 0.0
            for sy in range(ss):
                y = (py * ss + sy + 0.5) * step
                for sx in range(ss):
                    x = (px * ss + sx + 0.5) * step
                    if not _in_rounded_rect(x, y):
                        continue
                    if _in_bolt(x, y):
                        c = AMBER
                    elif _in_ring(x, y):
                        c = WHITE
                    else:
                        c = BLUE
                    r += c[0]; g += c[1]; b += c[2]; a += 1
            if a:
                out += bytes((round(r / a), round(g / a), round(b / a), round(255 * a / ss / ss)))
            else:
                out += b"\0\0\0\0"
    return bytes(out)


# ── 檔案格式 ─────────────────────────────────────────────────────────
def _png(size: int, rgba: bytes) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    row = size * 4
    raw = b"".join(b"\0" + rgba[i * row:(i + 1) * row] for i in range(size))
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def _bmp(size: int, rgba: bytes) -> bytes:
    """ICO 內的 32-bit DIB：BGRA、由下而上，高度寫兩倍（含 AND 遮罩）。"""
    header = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, 0, 0, 0, 0, 0)
    row = size * 4
    pixels = bytearray()
    for py in reversed(range(size)):
        line = rgba[py * row:(py + 1) * row]
        for i in range(0, row, 4):
            pixels += bytes((line[i + 2], line[i + 1], line[i], line[i + 3]))
    mask_row = ((size + 31) // 32) * 4                     # 全 0：透明度交給 alpha
    return header + bytes(pixels) + b"\0" * (mask_row * size)


def build_ico() -> bytes:
    # 256 用 PNG（體積小，Vista 以後都支援）；其餘用 BMP，舊版工具相容性最好
    images = [(s, _png(s, render(s)) if s >= 256 else _bmp(s, render(s))) for s in ICO_SIZES]
    out = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    for s, data in images:
        dim = 0 if s >= 256 else s                         # ICO 以 0 表示 256
        out += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    return out + b"".join(d for _, d in images)


def main() -> None:
    SVG_OUT.write_text(build_svg(), encoding="utf-8", newline="\n")
    ICO_OUT.write_bytes(build_ico())
    print(f"寫入 {SVG_OUT.relative_to(ROOT)}")
    print(f"寫入 {ICO_OUT.relative_to(ROOT)}（{', '.join(map(str, ICO_SIZES))} px）")


if __name__ == "__main__":
    main()
