# 从 Binance USDT-M 永续拉取 1 秒 K线，作为 Hyperliquid 成交价的秒级代理。
# 为什么用代理：Hyperliquid 自家逐笔历史只有 AWS S3 归档（requester-pays）；
# BTC/ETH 全球统一定价，秒级路径形状一致，仅差两所间低频基差，不影响微观位置分析。
from __future__ import annotations

import csv
import json
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

# ---- 配置 ----
PROXY_URL = "http://127.0.0.1:10809"
BINANCE_SPOT = "https://api.binance.com/api/v3/klines"  # 合约API不支持1s，用现货做代理
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
SYMBOLS: dict[str, str] = {"BTC": "BTCUSDT", "ETH": "ETHUSDT"}
WINDOW_START = datetime(2026, 10, 10, 15, 0, tzinfo=timezone.utc)   # papertrade 上线（北京 10-10 23:00）
WINDOW_END = datetime(2026, 10, 14, 4, 0, tzinfo=timezone.utc)
BATCH_LIMIT = 1000            # Binance spot klines 单次上限
REQUEST_INTERVAL_SEC = 0.25   # 限速：fapi 权重限制 2400/min，远未到但留余量

_opener = urllib.request.build_opener(
    urllib.request.ProxyHandler({"http": PROXY_URL, "https": PROXY_URL})
)


def fetch_batch(symbol: str, start_ms: int, end_ms: int) -> list[list]:
    """拉取一个时间窗口的 1s K线（最多 1500 根）。"""
    url = (
        f"{BINANCE_SPOT}?symbol={symbol}&interval=1s"
        f"&startTime={start_ms}&endTime={end_ms}&limit={BATCH_LIMIT}"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with _opener.open(req, timeout=30) as resp:
        return json.loads(resp.read())


def fetch_full(symbol: str, out_path: Path) -> int:
    """分批拉满整个时间窗，写 CSV。返回总根数。"""
    start = int(WINDOW_START.timestamp() * 1000)
    end = int(WINDOW_END.timestamp() * 1000)
    total = 0
    with out_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["open_time_ms", "open", "high", "low", "close", "volume"])
        cursor = start
        while cursor < end:
            batch = fetch_batch(symbol, cursor, min(cursor + BATCH_LIMIT * 1000 - 1, end))
            if not batch:
                # 该秒无成交时 Binance 可能留空洞，跳到下一分钟避免死循环
                cursor += 60_000
                continue
            for row in batch:
                # 只留 6 列核心字段：时间戳 + OHLC + 量
                writer.writerow([row[0], row[1], row[2], row[3], row[4], row[5]])
            total += len(batch)
            cursor = int(batch[-1][0]) + 1000
            time.sleep(REQUEST_INTERVAL_SEC)
    return total


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    for coin, symbol in SYMBOLS.items():
        out = DATA_DIR / f"binance_1s_{coin}.csv"
        count = fetch_full(symbol, out)
        size_mb = out.stat().st_size / 1e6
        print(f"{coin}: {count} 根 1s K线 -> {out.name}（{size_mb:.1f} MB）")


if __name__ == "__main__":
    main()
