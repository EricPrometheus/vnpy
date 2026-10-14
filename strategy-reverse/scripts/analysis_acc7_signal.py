# -*- coding: utf-8 -*-
"""acc7 入场信号细化 / 出场规则深挖 / 分天策略漂移对比。

前置: analysis_acc7.py 的结论显示 ETH long 逆势、short 顺势。
本脚本量化: 前5分钟收益符号 x 开仓方向交叉表、raw收益率分布、
逐分钟开仓密度、分天信号漂移, 为重放模拟定参。
运行: python -I scripts/analysis_acc7_signal.py
"""
from __future__ import annotations

import sys
from collections import defaultdict
from datetime import timedelta, timezone
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from analysis_acc7 import (  # noqa: E402
    CN_TZ, KLINE_FILES, TRADES_FILE, bar_close_before, load_json, load_klines,
    load_trades, pct,
)


def cross_table(trades: list[dict[str, Any]], klines: dict[str, dict[int, tuple[float, float, float, float]]]) -> None:
    """前5分钟涨跌 x 方向 交叉表 (全样本与分天), 输出胜率与均益。"""
    for symbol in ("ETH", "BTC"):
        bars = klines[symbol]
        sub = [t for t in trades if t["market"] == symbol]
        rows: list[tuple[str, str, dict[str, Any]]] = []
        for trade in sub:
            ts_ms = int(trade["open_dt"].timestamp() * 1000)
            base = bar_close_before(bars, ts_ms)
            past = bar_close_before(bars, ts_ms - 5 * 60_000)
            if base is None or past is None:
                continue
            mom = base / past - 1
            tag = "涨" if mom > 0 else "跌"
            rows.append((trade["cn_day"], f"{tag}->{trade['side']}",
                         {"pnl": trade["pnlUsd"], "margin": trade["marginUsd"],
                          "win": trade["pnlUsd"] > 0}))
        print(f"-- {symbol} 前5分钟涨跌 x 方向 (n={len(rows)})")
        _print_group(rows, "全部")
        for day in sorted({r[0] for r in rows}):
            _print_group([r for r in rows if r[0] == day], day)


def _print_group(rows: list[tuple[str, str, dict[str, Any]]], label: str) -> None:
    """打印一组交叉统计。"""
    buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for _, key, info in rows:
        buckets[key].append(info)
    parts: list[str] = []
    for key in ("涨->long", "涨->short", "跌->long", "跌->short"):
        items = buckets.get(key, [])
        if not items:
            parts.append(f"{key}: 0")
            continue
        wins = sum(1 for x in items if x["win"])
        total_pnl = sum(x["pnl"] for x in items)
        parts.append(f"{key}: n={len(items)} 胜率={wins/len(items):.0%} "
                     f"PnL={total_pnl:+,.0f}$ 平均ret={total_pnl/sum(x['margin'] for x in items):+.2f}")
    print(f"   [{label}] " + " | ".join(parts))


def raw_return_dist(trades: list[dict[str, Any]]) -> None:
    """盈利/亏损笔的 raw 收益率(move x leverage)分布 -> 找止盈/止损线。"""
    wins = [t for t in trades if t["pnlUsd"] > 0]
    losses = [t for t in trades if t["outcome"] == "closed" and t["pnlUsd"] < 0]
    print("[raw ret = move x leverage]")
    for label, group in (("盈利笔", wins), ("亏损平仓笔", losses)):
        raw = [t["move"] * t["leverage"] for t in group]
        print(fmt_dist(label, raw))
    # 细桶直方图
    for label, group in (("盈利笔", wins), ("亏损平仓笔", losses)):
        edges = [i * 0.05 for i in range(0, 21)]  # 0 ~ 1.0 step 0.05
        counts = [0] * len(edges)
        for trade in group:
            value = trade["move"] * trade["leverage"]
            idx = min(int(value / 0.05), len(edges) - 1)
            counts[idx] += 1
        tops = [(f"{edges[i]:.2f}-{edges[i]+0.05:.2f}", c) for i, c in enumerate(counts) if c >= 8]
        print(f"  {label} raw-ret 0.05桶(>=8笔): " + ", ".join(f"{k}x{v}" for k, v in tops))


def fmt_dist(label: str, values: list[float]) -> str:
    """分位数一行。"""
    return (f"  {label:<8} n={len(values):<4} p10={pct(values,10):.3f} p25={pct(values,25):.3f} "
            f"p50={pct(values,50):.3f} p75={pct(values,75):.3f} p90={pct(values,90):.3f}")


def minute_density(trades: list[dict[str, Any]]) -> None:
    """同一分钟内的开仓笔数分布。"""
    per_minute: dict[int, int] = defaultdict(int)
    for trade in trades:
        key = int(trade["open_dt"].timestamp() // 60)
        per_minute[key] += 1
    counts = sorted(per_minute.values(), reverse=True)
    total_minutes = len(counts)
    print(f"[开仓密度] 有开仓的分钟数={total_minutes}, 单分钟最高={counts[0]}, "
          f"p50={pct([float(c) for c in counts], 50):.0f}, "
          f">=5笔的分钟数={sum(1 for c in counts if c >= 5)}")


def exit_instant_signal(
    trades: list[dict[str, Any]],
    klines: dict[str, dict[int, tuple[float, float, float, float]]],
) -> None:
    """平仓时刻的即时行情: 平仓分钟 close vs 开仓分钟 close 已在 move 体现;
    这里看持仓期间最大顺向位移(用分钟high/low)是否远超平仓位移 -> 是否利润回吐出场。"""
    print("[利润回吐检查] 持仓期间最大顺向位移 vs 平仓时位移 (ETH/BTC 分钟高低价)")
    for symbol in ("ETH",):
        bars = klines[symbol]
        gaps: list[float] = []
        for trade in (t for t in trades if t["market"] == symbol and t["pnlUsd"] > 0):
            start_ms = int(trade["open_dt"].timestamp() // 60 * 60_000)
            end_ms = int(parse_iso(trade["closedAt"]).timestamp() // 60 * 60_000)
            sign = 1 if trade["side"] == "long" else -1
            best = 0.0
            ts = start_ms
            while ts <= end_ms + 60_000:
                bar = bars.get(ts)
                if bar is not None:
                    _, high, low, _ = bar
                    favorable = (high / trade["entryPrice"] - 1) if sign > 0 else (1 - low / trade["entryPrice"])
                    best = max(best, favorable)
                ts += 60_000
            if trade["move"] > 0:
                gaps.append(best - trade["move"])
        print(f"  {symbol} 盈利笔: 期间最高顺向位移-平仓位移 n={len(gaps)} "
              f"p50={pct(gaps,50):+.4%} p90={pct(gaps,90):+.4%} (大值=明显回吐出场/移动止盈)")


def parse_iso(iso_str: str):
    """ISO -> datetime。"""
    from datetime import datetime
    return datetime.fromisoformat(iso_str.replace("Z", "+00:00"))


def daily_signal_drift(
    trades: list[dict[str, Any]],
    klines: dict[str, dict[int, tuple[float, float, float, float]]],
) -> None:
    """10-13 vs 10-14: 入场方向对信号的反应是否漂移 + 每30分钟开仓强度。"""
    print("[分天漂移] 前5分钟下跌时的多空选择")
    bars = klines["ETH"]
    by_day: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for trade in (t for t in trades if t["market"] == "ETH"):
        ts_ms = int(trade["open_dt"].timestamp() * 1000)
        base = bar_close_before(bars, ts_ms)
        past = bar_close_before(bars, ts_ms - 5 * 60_000)
        if base is None or past is None:
            continue
        tag = "跌" if base < past else "涨"
        by_day[trade["cn_day"]][f"{tag}_{trade['side']}"] += 1
    for day in sorted(by_day):
        print(f"  {day}: " + " ".join(f"{k}={v}" for k, v in sorted(by_day[day].items())))
    # 30分钟开仓强度对比
    print("[30分钟开仓强度] (每30分钟ETH开仓笔数, 展示活跃段)")
    bucket: dict[str, int] = defaultdict(int)
    for trade in (t for t in trades if t["market"] == "ETH"):
        local = trade["open_dt"].astimezone(CN_TZ)
        slot = local.replace(minute=(local.minute // 30) * 30, second=0, microsecond=0)
        bucket[slot.strftime("%m-%d %H:%M")] += 1
    for slot in sorted(bucket)[-24:]:
        print(f"  {slot}  {bucket[slot]:>3} 笔")


def main() -> None:
    """入口。"""
    trades = load_trades()
    klines = load_klines()
    cross_table(trades, klines)
    raw_return_dist(trades)
    minute_density(trades)
    exit_instant_signal(trades, klines)
    daily_signal_drift(trades, klines)


if __name__ == "__main__":
    main()
