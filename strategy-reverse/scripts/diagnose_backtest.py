# 回测诊断：止损是不是太紧（被扫掉后行情是否走对）+ 亏损的时间/币种分布。
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
AFTER_BARS = 30          # 止损后观察 30 根 bar
CONFIRM_MOVE_BPS = 10    # 朝原方向走 10bps 视为"行情证明方向对"


def diagnose() -> None:
    """重放止损笔，检查其离场后价格是否证明原方向正确。"""
    # 复用回测产出：直接在引擎上重跑拿到平仓明细（内存里），不再落盘中间文件
    from run_backtest import EXIT_RULES, load_bars, run

    engine = run()
    stops = [r for r in engine.closed if r["reason"] == "止损"]
    data = {c: load_bars(c) for c in ["BTC", "ETH"]}
    arrays = {
        c: {
            "close": np.array([b.close_price for b in data[c]]),
            "time": [b.datetime for b in data[c]],
        }
        for c in ["BTC", "ETH"]
    }

    confirmed = 0
    checked = 0
    for rec in stops:
        closes = arrays[rec["coin"]]["close"]
        times = arrays[rec["coin"]]["time"]
        exit_i = _find_index(times, rec["close_time"])
        if exit_i is None or exit_i + AFTER_BARS >= len(closes):
            continue
        checked += 1
        direction = 1 if rec["side"] == "long" else -1
        move = direction * (closes[exit_i + AFTER_BARS] / rec["exit"] - 1)
        if move >= CONFIRM_MOVE_BPS / 10000:
            confirmed += 1

    print(f"止损笔 {len(stops)}，可检查 {checked}")
    print(f"止损后 {AFTER_BARS} 根内朝原方向走 ≥{CONFIRM_MOVE_BPS}bps 的比例: {confirmed}/{checked} = {confirmed / max(checked, 1) * 100:.0f}%")

    # 亏损按时段与币种分布（UTC 小时）
    loss_hours: dict[int, float] = {}
    for rec in engine.closed:
        if rec["pnl"] < 0:
            hour = rec["open_time"].hour
            loss_hours[hour] = loss_hours.get(hour, 0) + rec["pnl"]
    worst = sorted(loss_hours.items(), key=lambda kv: kv[1])[:5]
    print("最差 UTC 小时段（小时, 合计亏损）:", worst)

    by_coin: dict[str, float] = {}
    for rec in engine.closed:
        by_coin[rec["coin"]] = by_coin.get(rec["coin"], 0) + rec["pnl"]
    print("分币种净利:", {k: f"{v:+,.0f}" for k, v in by_coin.items()})

    by_side: dict[str, float] = {}
    for rec in engine.closed:
        by_side[rec["side"]] = by_side.get(rec["side"], 0) + rec["pnl"]
    print("分方向净利:", {k: f"{v:+,.0f}" for k, v in by_side.items()})


def _find_index(times: list[datetime], target: datetime) -> int | None:
    """按时间戳找 bar 索引（二分）。"""
    lo, hi = 0, len(times) - 1
    while lo <= hi:
        mid = (lo + hi) // 2
        if times[mid] == target:
            return mid
        if times[mid] < target:
            lo = mid + 1
        else:
            hi = mid - 1
    return None


if __name__ == "__main__":
    diagnose()
