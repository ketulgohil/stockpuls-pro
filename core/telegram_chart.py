"""Zero-dependency pure-Python PNG candlestick chart renderer for Telegram sendPhoto."""

from __future__ import annotations

import struct
import zlib
from typing import Iterable, Sequence

# Dark StockPulse theme (R, G, B)
_BG = (15, 19, 28)
_GRID = (34, 42, 58)
_UP = (34, 197, 94)
_DOWN = (239, 68, 68)
_ALERT = (250, 204, 21)
_SMA = (96, 165, 250)
_VOL_UP = (26, 98, 62)
_VOL_DOWN = (118, 42, 48)


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
    return struct.pack("!I", len(data)) + chunk_type + data + struct.pack("!I", crc)


def _encode_png(width: int, height: int, pixels: bytearray) -> bytes:
    raw = bytearray()
    stride = width * 3
    for y in range(height):
        raw.append(0)  # filter type 0 (None)
        start = y * stride
        raw.extend(pixels[start:start + stride])
    ihdr = struct.pack("!IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", zlib.compress(bytes(raw), level=6))
        + _png_chunk(b"IEND", b"")
    )


def _set_px(pixels: bytearray, width: int, height: int, x: int, y: int, color: tuple[int, int, int]) -> None:
    if 0 <= x < width and 0 <= y < height:
        idx = (y * width + x) * 3
        pixels[idx] = color[0]
        pixels[idx + 1] = color[1]
        pixels[idx + 2] = color[2]


def _fill_rect(
    pixels: bytearray,
    width: int,
    height: int,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    color: tuple[int, int, int],
) -> None:
    sx0, sx1 = max(0, min(x0, x1)), min(width - 1, max(x0, x1))
    sy0, sy1 = max(0, min(y0, y1)), min(height - 1, max(y0, y1))
    for y in range(sy0, sy1 + 1):
        row = y * width * 3
        for x in range(sx0, sx1 + 1):
            idx = row + x * 3
            pixels[idx] = color[0]
            pixels[idx + 1] = color[1]
            pixels[idx + 2] = color[2]


def _draw_line(
    pixels: bytearray,
    width: int,
    height: int,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    color: tuple[int, int, int],
    dashed: bool = False,
) -> None:
    dx = abs(x1 - x0)
    dy = -abs(y1 - y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    err = dx + dy
    step = 0
    while True:
        if not dashed or (step // 6) % 2 == 0:
            _set_px(pixels, width, height, x0, y0, color)
        if x0 == x1 and y0 == y1:
            break
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x0 += sx
        if e2 <= dx:
            err += dx
            y0 += sy
        step += 1


def render_candlestick_png(
    candles: Sequence[dict],
    *,
    width: int = 720,
    height: int = 380,
    alert_levels: Iterable[float] = (),
    sma_period: int = 20,
) -> bytes:
    """Render OHLCV candles + optional SMA and dashed alert lines into PNG bytes."""
    bars = [
        c for c in candles
        if c.get("open") is not None and c.get("high") is not None
        and c.get("low") is not None and c.get("close") is not None
    ][-60:]

    pixels = bytearray(_BG * (width * height))
    if not bars:
        return _encode_png(width, height, pixels)

    pad_l, pad_r, pad_t, pad_b = 18, 18, 18, 18
    plot_w = width - pad_l - pad_r
    vol_h = int((height - pad_t - pad_b) * 0.22)
    price_h = (height - pad_t - pad_b) - vol_h - 10
    price_top = pad_t
    price_bot = price_top + price_h
    vol_top = price_bot + 10
    vol_bot = height - pad_b

    levels = [float(lvl) for lvl in alert_levels if lvl is not None]
    lows = [float(b["low"]) for b in bars] + levels
    highs = [float(b["high"]) for b in bars] + levels
    min_p = min(lows)
    max_p = max(highs)
    if max_p <= min_p:
        max_p = min_p + 1.0
    margin = (max_p - min_p) * 0.06
    lo_p = min_p - margin
    hi_p = max_p + margin

    def price_to_y(p: float) -> int:
        ratio = (hi_p - p) / (hi_p - lo_p)
        return int(round(price_top + ratio * price_h))

    # Horizontal gridlines
    for i in range(5):
        gy = price_top + int(round(i * price_h / 4))
        _draw_line(pixels, width, height, pad_l, gy, width - pad_r, gy, _GRID)

    # Alert levels (dashed yellow)
    for lvl in levels:
        ay = price_to_y(lvl)
        _draw_line(pixels, width, height, pad_l, ay, width - pad_r, ay, _ALERT, dashed=True)

    max_vol = max([float(b.get("volume") or 0) for b in bars] + [1.0])
    n = len(bars)
    slot = plot_w / max(n, 1)
    body_w = max(2, int(slot * 0.62))

    closes: list[float] = []
    sma_points: list[tuple[int, int]] = []

    for i, b in enumerate(bars):
        o = float(b["open"])
        h = float(b["high"])
        l = float(b["low"])
        c = float(b["close"])
        v = float(b.get("volume") or 0)
        up = c >= o
        color = _UP if up else _DOWN
        cx = pad_l + int(round((i + 0.5) * slot))

        # Wick
        _draw_line(pixels, width, height, cx, price_to_y(h), cx, price_to_y(l), color)
        # Body
        y_o = price_to_y(o)
        y_c = price_to_y(c)
        half = max(1, body_w // 2)
        if abs(y_c - y_o) < 1:
            _fill_rect(pixels, width, height, cx - half, y_o, cx + half, y_o, color)
        else:
            _fill_rect(pixels, width, height, cx - half, y_o, cx + half, y_c, color)

        # Volume bar
        if v > 0:
            vh = int(round((v / max_vol) * vol_h))
            _fill_rect(pixels, width, height, cx - half, vol_bot - vh, cx + half, vol_bot, _VOL_UP if up else _VOL_DOWN)

        closes.append(c)
        if len(closes) >= sma_period:
            sma = sum(closes[-sma_period:]) / sma_period
            sma_points.append((cx, price_to_y(sma)))

    # SMA overlay line
    for (x0, y0), (x1, y1) in zip(sma_points, sma_points[1:]):
        _draw_line(pixels, width, height, x0, y0, x1, y1, _SMA)

    return _encode_png(width, height, pixels)
