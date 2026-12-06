"""Unified, CPU-optimized, dependency-free PNG line chart renderer."""

from __future__ import annotations

import math
import struct
import zlib
from collections.abc import Sequence
from datetime import datetime, timezone

from finance_core.domain.calculations import to_finite_float

FONT = {
    "0": ("111", "101", "101", "101", "111"),
    "1": ("010", "110", "010", "010", "111"),
    "2": ("111", "001", "111", "100", "111"),
    "3": ("111", "001", "111", "001", "111"),
    "4": ("101", "101", "111", "001", "001"),
    "5": ("111", "100", "111", "001", "111"),
    "6": ("111", "100", "111", "101", "111"),
    "7": ("111", "001", "010", "010", "010"),
    "8": ("111", "101", "111", "101", "111"),
    "9": ("111", "101", "111", "001", "111"),
    "A": ("010", "101", "111", "101", "101"),
    "B": ("110", "101", "110", "101", "110"),
    "C": ("011", "100", "100", "100", "011"),
    "D": ("110", "101", "101", "101", "110"),
    "E": ("111", "100", "110", "100", "111"),
    "F": ("111", "100", "110", "100", "100"),
    "G": ("011", "100", "101", "101", "011"),
    "H": ("101", "101", "111", "101", "101"),
    "I": ("111", "010", "010", "010", "111"),
    "J": ("001", "001", "001", "101", "010"),
    "K": ("101", "101", "110", "101", "101"),
    "L": ("100", "100", "100", "100", "111"),
    "M": ("101", "111", "111", "101", "101"),
    "N": ("101", "111", "111", "111", "101"),
    "O": ("010", "101", "101", "101", "010"),
    "P": ("110", "101", "110", "100", "100"),
    "Q": ("010", "101", "101", "111", "011"),
    "R": ("110", "101", "110", "101", "101"),
    "S": ("011", "100", "010", "001", "110"),
    "T": ("111", "010", "010", "010", "010"),
    "U": ("101", "101", "101", "101", "111"),
    "V": ("101", "101", "101", "101", "010"),
    "W": ("101", "101", "111", "111", "101"),
    "X": ("101", "101", "010", "101", "101"),
    "Y": ("101", "101", "010", "010", "010"),
    "Z": ("111", "001", "010", "100", "111"),
    ".": ("000", "000", "000", "000", "010"),
    "-": ("000", "000", "111", "000", "000"),
    "/": ("001", "001", "010", "100", "100"),
    "(": ("001", "010", "010", "010", "001"),
    ")": ("100", "010", "010", "010", "100"),
}

_BG_PIXEL = bytes((15, 23, 42, 255))
_GRID_PIXEL = bytes((30, 41, 59, 255))
_TEXT_PIXEL = bytes((203, 213, 225, 255))
_UP_PIXEL = bytes((74, 222, 128, 255))
_DOWN_PIXEL = bytes((248, 113, 113, 255))


def _chunk(kind: bytes, data: bytes) -> bytes:
    payload = kind + data
    return struct.pack(">I", len(data)) + payload + struct.pack(">I", zlib.crc32(payload))


def render_chart(
    values: Sequence[object],
    symbol: str = "",
    period: str = "",
    timestamps: Sequence[object] = (),
) -> bytes | None:
    """Render a closing-price line chart as PNG bytes without external dependencies.

    Preserves gaps where observations are None/NaN and keeps timestamps aligned
    index-for-index with values.
    """
    prices = [to_finite_float(v) for v in values]
    available = [v for v in prices if v is not None]
    if len(available) < 2:
        return None

    width, height = 640, 360
    left, right, top, bottom = 88, 620, 35, 320
    pixels = bytearray(_BG_PIXEL * (width * height))
    stride = width * 4

    def dot(x: float, y: float, color_bytes: bytes) -> None:
        ix, iy = round(x), round(y)
        if 0 <= ix < width and 0 <= iy < height:
            offset = iy * stride + ix * 4
            pixels[offset : offset + 4] = color_bytes

    def line(x1: float, y1: float, x2: float, y2: float, color_bytes: bytes) -> None:
        dx = x2 - x1
        dy = y2 - y1
        count = max(math.ceil(abs(dx)), math.ceil(abs(dy)), 1)
        step_x = dx / count
        step_y = dy / count
        for i in range(count + 1):
            ix = round(x1 + step_x * i)
            iy = round(y1 + step_y * i)
            if 0 <= ix < width and 0 <= iy < height:
                offset = iy * stride + ix * 4
                pixels[offset : offset + 4] = color_bytes

    def text(value: str, x: float, y: float) -> None:
        cursor = round(x)
        base_y = round(y)
        for char in str(value).upper():
            glyph = FONT.get(char)
            if glyph:
                for dy, row in enumerate(glyph):
                    py = base_y + dy * 2
                    if not (0 <= py < height - 1):
                        continue
                    for dx, bit in enumerate(row):
                        if bit == "1":
                            px = cursor + dx * 2
                            if 0 <= px < width - 1:
                                off1 = py * stride + px * 4
                                off2 = off1 + stride
                                pixels[off1 : off1 + 8] = _TEXT_PIXEL * 2
                                pixels[off2 : off2 + 8] = _TEXT_PIXEL * 2
            cursor += 8

    low, high = min(available), max(available)
    if low == high:
        padding = max(abs(high) * 0.01, 0.01)
        low, high = low - padding, high + padding
    span = high - low

    # Fast horizontal gridlines via slice assignment
    grid_segment = _GRID_PIXEL * (right - left + 1)
    for index in range(5):
        gy = round(bottom - (bottom - top) * index / 4)
        start = gy * stride + left * 4
        pixels[start : start + len(grid_segment)] = grid_segment
        price = low + span * index / 4
        if abs(price) < 1:
            label = f"{price:.4f}"
        elif span < 10:
            label = f"{price:.2f}"
        else:
            label = f"{round(price)}"
        text(label.rjust(8), 12, gy - 5)

    total = len(prices)
    plot_color = _UP_PIXEL if available[-1] >= available[0] else _DOWN_PIXEL
    previous: tuple[float, float] | None = None
    for index, value in enumerate(prices):
        if value is None:
            previous = None
            continue
        x = left + (right - left) * index / max(total - 1, 1)
        y = bottom - (value - low) / span * (bottom - top)
        if previous is not None:
            line(previous[0], previous[1], x, y, plot_color)
            line(previous[0], previous[1] + 1, x, y + 1, plot_color)
        else:
            dot(x, y, plot_color)
        previous = (x, y)

    if timestamps:
        valid_ts_indices = [i for i, v in enumerate(prices) if v is not None and i < len(timestamps)]
        if valid_ts_indices:
            for idx in (valid_ts_indices[0], valid_ts_indices[-1]):
                ts = to_finite_float(timestamps[idx])
                if ts is not None:
                    x = left + (right - left) * idx / max(total - 1, 1)
                    try:
                        dt = datetime.fromtimestamp(ts, tz=timezone.utc)
                        text(dt.strftime("%b %d"), max(left, min(x - 24, right - 50)), bottom + 8)
                    except (OSError, OverflowError, ValueError):
                        pass

    title = f"{symbol} ({period})" if period else symbol
    if title:
        text(title, left, 12)

    scanlines = b"".join(b"\x00" + bytes(pixels[y * stride : (y + 1) * stride]) for y in range(height))
    compressed = zlib.compress(scanlines, level=1)

    header = b"\x89PNG\r\n\x1a\n"
    ihdr = _chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
    idat = _chunk(b"IDAT", compressed)
    iend = _chunk(b"IEND", b"")
    return header + ihdr + idat + iend
