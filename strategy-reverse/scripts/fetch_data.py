# 拉取四个目标账户的逐笔成交 + BTC/ETH 分钟级K线，供策略反推分析使用。
# 数据源：papertrade 官方 API（成交）+ Hyperliquid info API（K线，成交价即其BBO中间价）。
from __future__ import annotations

import json
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

# ---- 配置（禁止硬编码进逻辑） ----
PROXY_URL = "http://127.0.0.1:10809"
PAPERTRADE_API = "https://papertrade-ai.ninabrekkerese.workers.dev/api/v1/tools"
HYPERLIQUID_INFO = "https://api.hyperliquid.xyz/info"
DATA_DIR = Path(__file__).resolve().parent.parent / "data"

# 四个研究对象：10月13日（北京时间）仍在盈利的前十账户
TARGET_ACCOUNTS: dict[str, str] = {
    "NBS_3": "0x068c53aafbfeb51bf1e75b88f16af22b448f8e8c",
    "acc6_0x99460c6b": "0x99460c6b44fd9d93528b3b6e3365793acb40bb46",
    "acc7_0x169d0806": "0x169d0806f10636f5b13d1bc26119d77d2fff142b",
    "acc9_0x8d3ddfeb": "0x8d3ddfeb1613094ef86758ccb6e8bb64c4929e8c",
}

KLINE_START = datetime(2026, 10, 10, 0, 0, tzinfo=timezone.utc)
# 每段12小时：candleSnapshot 单次有条数上限，分段拉更稳
SEGMENT_HOURS = 12
REQUEST_INTERVAL_SEC = 0.3  # 简单限速，避免触发API限流

_opener = urllib.request.build_opener(
    urllib.request.ProxyHandler({"http": PROXY_URL, "https": PROXY_URL})
)


def _post_json(url: str, payload: dict) -> dict:
    """POST JSON 并解析响应，失败时抛出异常（不吞错误）。"""
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"},
    )
    with _opener.open(req, timeout=30) as resp:
        return json.load(resp)


def fetch_trades(alias: str, wallet: str, max_pages: int = 10) -> list[dict]:
    """拉取单个账户的全部已平仓交易（每页75笔）。"""
    all_trades: list[dict] = []
    for page in range(1, max_pages + 1):
        resp = _post_json(
            f"{PAPERTRADE_API}/get_trade_history", {"wallet": wallet, "pages": page}
        )
        trades = resp.get("data", {}).get("trades", [])
        if not trades:
            break
        all_trades.extend(trades)
        time.sleep(REQUEST_INTERVAL_SEC)
    # API 单次调用 pages 参数一次就能取多页，这里按页循环只为控制内存，实际去重
    seen_ids: set[str] = set()
    unique_trades = [t for t in all_trades if not (t["positionId"] in seen_ids or seen_ids.add(t["positionId"]))]
    out = DATA_DIR / f"trades_{alias}.json"
    out.write_text(json.dumps(unique_trades, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{alias}: {len(unique_trades)} 笔 -> {out.name}")
    return unique_trades


def fetch_klines(coin: str) -> None:
    """拉取 coin 的 1m K线（分段拼接），存为 JSON。"""
    now = datetime.now(timezone.utc)
    candles: list[dict] = []
    seg_start = KLINE_START
    while seg_start < now:
        seg_end = min(seg_start + timedelta(hours=SEGMENT_HOURS), now)
        req_body = {
            "type": "candleSnapshot",
            "req": {
                "interval": "1m",
                "coin": coin,
                "startTime": int(seg_start.timestamp() * 1000),
                "endTime": int(seg_end.timestamp() * 1000),
            },
        }
        batch = _post_json(HYPERLIQUID_INFO, req_body)
        candles.extend(batch)
        seg_start = seg_end
        time.sleep(REQUEST_INTERVAL_SEC)
    # 按开仓时间排序去重（相邻段可能重叠）
    candles.sort(key=lambda c: int(c["t"]))
    deduped = [c for i, c in enumerate(candles) if i == 0 or c["t"] != candles[i - 1]["t"]]
    out = DATA_DIR / f"klines_{coin}_1m.json"
    out.write_text(json.dumps(deduped, ensure_ascii=False), encoding="utf-8")
    print(f"{coin}: {len(deduped)} 根 1m K线 -> {out.name}")


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    for alias, wallet in TARGET_ACCOUNTS.items():
        fetch_trades(alias, wallet)
    for coin in ["BTC", "ETH"]:
        fetch_klines(coin)


if __name__ == "__main__":
    main()
