# -*- coding: utf-8 -*-
"""acc7 (0x169d0806...142b) 画像 / 入场对齐 / 出场规则 / 按天分层分析。

数据: data/trades_acc7_0x169d0806.json (750笔, API分页上限, 存在截断)
     data/klines_BTC_1m.json, data/klines_ETH_1m.json
输出: 结构化统计 (stdout), 供报告 report_acc7.md 引用。
运行: python -I scripts/analysis_acc7.py
"""
from __future__ import annotations

import json
import sys

# -I 隔离模式会忽略 PYTHONIOENCODING, 这里强制 UTF-8 输出避免 Windows GBK 乱码
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
TRADES_FILE = DATA_DIR / "trades_acc7_0x169d0806.json"
KLINE_FILES = {"BTC": DATA_DIR / "klines_BTC_1m.json", "ETH": DATA_DIR / "klines_ETH_1m.json"}
CN_TZ = timezone(timedelta(hours=8))  # 报告主口径: 北京时间


def load_json(path: Path) -> Any:
    """读取 UTF-8 JSON, 出错直接抛出不吞。"""
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def parse_ts(iso_str: str) -> datetime:
    """ISO 字符串 -> aware datetime (UTC)。"""
    return datetime.fromisoformat(iso_str.replace("Z", "+00:00"))


def pct(values: list[float], p: float) -> float:
    """线性插值分位数。"""
    if not values:
        return float("nan")
    ordered = sorted(values)
    idx = (len(ordered) - 1) * p / 100.0
    low = int(idx)
    high = min(low + 1, len(ordered) - 1)
    frac = idx - low
    return ordered[low] * (1 - frac) + ordered[high] * frac


def fmt_row(label: str, values: list[float], unit: str = "") -> str:
    """一行分位数摘要: p10/p25/p50/p75/p90/mean。"""
    if not values:
        return f"{label:<28} 无样本"
    mean = sum(values) / len(values)
    return (f"{label:<28} n={len(values):<4} "
            f"p10={pct(values, 10):.4g} p25={pct(values, 25):.4g} "
            f"p50={pct(values, 50):.4g} p75={pct(values, 75):.4g} "
            f"p90={pct(values, 90):.4g} mean={mean:.4g} {unit}")


def load_trades() -> list[dict[str, Any]]:
    """读成交并追加派生字段 (持有秒数/收益率/北京日期)。"""
    trades: list[dict[str, Any]] = load_json(TRADES_FILE)
    for trade in trades:
        opened = parse_ts(trade["openedAt"])
        closed = parse_ts(trade["closedAt"])
        trade["open_dt"] = opened
        trade["hold_sec"] = (closed - opened).total_seconds()
        margin = float(trade["marginUsd"])
        trade["ret_on_margin"] = trade["pnlUsd"] / margin if margin else 0.0
        trade["move"] = abs(trade["exitPrice"] - trade["entryPrice"]) / trade["entryPrice"]
        trade["cn_day"] = opened.astimezone(CN_TZ).strftime("%m-%d")
    trades.sort(key=lambda item: item["open_dt"])
    return trades


def load_klines() -> dict[str, dict[int, tuple[float, float, float, float]]]:
    """读 1m K线 -> {symbol: {分钟毫秒: (o,h,l,c)}}。"""
    result: dict[str, dict[int, tuple[float, float, float, float]]] = {}
    for symbol, path in KLINE_FILES.items():
        raw = load_json(path)
        mapping: dict[int, tuple[float, float, float, float]] = {}
        for bar in raw:
            mapping[int(bar["t"])] = (
                float(bar["o"]), float(bar["h"]), float(bar["l"]), float(bar["c"])
            )
        result[symbol] = mapping
    return result


def profile_overall(trades: list[dict[str, Any]]) -> None:
    """第一步: 总体画像。"""
    print("=" * 90)
    span_days = (trades[-1]["open_dt"] - trades[0]["open_dt"]).total_seconds() / 86400
    print(f"[画像-总体] 共 {len(trades)} 笔 (API分页上限750, 首笔 {trades[0]['openedAt']}, 末笔 {trades[-1]['openedAt']})")
    print(f"覆盖时长 {span_days:.2f} 天, 开仓频率 {len(trades) / span_days:.1f} 笔/天")
    wins = [t for t in trades if t["pnlUsd"] > 0]
    losses = [t for t in trades if t["outcome"] == "closed" and t["pnlUsd"] < 0]
    liqs = [t for t in trades if t["outcome"] == "liquidated"]
    flat = [t for t in trades if t["outcome"] == "closed" and abs(t["pnlUsd"]) < 1e-9]
    gross_win = sum(t["pnlUsd"] for t in wins)
    gross_loss = -sum(t["pnlUsd"] for t in losses + liqs)
    print(f"盈利 {len(wins)} ({len(wins)/len(trades):.1%}) | 亏损平仓 {len(losses)} ({len(losses)/len(trades):.1%}) "
          f"| 清算 {len(liqs)} ({len(liqs)/len(trades):.1%}) | 打平 {len(flat)}")
    print(f"总PnL = {sum(t['pnlUsd'] for t in trades):,.0f} USD | 毛利 {gross_win:,.0f} | 毛损 {gross_loss:,.0f} "
          f"| 盈亏比(毛) {gross_win / gross_loss:.3f} | 费用合计 {sum(t['feeUsd'] for t in trades):,.0f}")
    print(fmt_row("杠杆", [float(t["leverage"]) for t in trades], "x"))
    print(fmt_row("保证金USD", [t["marginUsd"] for t in trades], "$"))
    print(fmt_row("名义价值USD", [t["marginUsd"] * t["leverage"] for t in trades], "$"))
    print(fmt_row("持仓秒数", [t["hold_sec"] for t in trades], "s"))
    print(fmt_row("盈利笔收益率(pnl/margin)", [t["ret_on_margin"] for t in wins], ""))
    all_losing = losses + liqs
    print(fmt_row("亏损笔收益率(pnl/margin)", [t["ret_on_margin"] for t in all_losing], ""))
    for market in ("BTC", "ETH"):
        sub = [t for t in trades if t["market"] == market]
        if not sub:
            continue
        longs = sum(1 for t in sub if t["side"] == "long")
        liq_m = sum(1 for t in sub if t["outcome"] == "liquidated")
        print(f"  {market}: {len(sub)} 笔 ({len(sub)/len(trades):.1%}), long {longs} / short {len(sub)-longs} "
              f"(多占比 {longs/len(sub):.1%}), 清算 {liq_m} ({liq_m/len(sub):.1%}), "
              f"PnL {sum(t['pnlUsd'] for t in sub):,.0f}$")


def profile_by_day(trades: list[dict[str, Any]]) -> None:
    """画像按开仓日(北京时间)分层。"""
    print("=" * 90)
    print("[画像-按天(北京时间开仓日)]")
    by_day: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for trade in trades:
        by_day[trade["cn_day"]].append(trade)
    header = (f"{'日期':<6}{'笔数':>5}{'PnL$':>12}{'多占比':>8}{'清算率':>8}{'杠杆p50':>9}"
              f"{'保证金p50':>11}{'持仓p50s':>10}{'胜率':>7}{'盈利ret-p50':>13}")
    print(header)
    for day in sorted(by_day):
        rows = by_day[day]
        wins = [t for t in rows if t["pnlUsd"] > 0]
        liq = sum(1 for t in rows if t["outcome"] == "liquidated")
        longs = sum(1 for t in rows if t["side"] == "long")
        win_ret = [t["ret_on_margin"] for t in wins]
        win_ret_p50 = pct(win_ret, 50) if win_ret else float("nan")
        print(f"{day:<6}{len(rows):>5}{sum(t['pnlUsd'] for t in rows):>12,.0f}"
              f"{longs/len(rows):>8.1%}{liq/len(rows):>8.1%}"
              f"{pct([float(t['leverage']) for t in rows], 50):>9.0f}"
              f"{pct([t['marginUsd'] for t in rows], 50):>11,.0f}"
              f"{pct([t['hold_sec'] for t in rows], 50):>10.0f}"
              f"{len(wins)/len(rows):>7.1%}{win_ret_p50:>13.4f}")


def realized_by_close_day(trades: list[dict[str, Any]]) -> None:
    """按平仓日(北京时间)统计已实现盈亏。"""
    print("=" * 90)
    print("[按平仓日(北京时间)实现盈亏]")
    bucket: dict[str, list[float]] = defaultdict(list)
    for trade in trades:
        key = parse_ts(trade["closedAt"]).astimezone(CN_TZ).strftime("%m-%d")
        bucket[key].append(trade["pnlUsd"])
    for day in sorted(bucket):
        print(f"  {day}: {sum(bucket[day]):>12,.0f} USD  ({len(bucket[day])} 笔平仓)")


def hour_distribution(trades: list[dict[str, Any]]) -> None:
    """UTC 小时开仓分布。"""
    print("=" * 90)
    print("[开仓UTC小时分布]")
    by_hour: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for trade in trades:
        by_hour[trade["open_dt"].hour].append(trade)
    for hour in range(24):
        rows = by_hour.get(hour, [])
        if not rows:
            continue
        longs = sum(1 for t in rows if t["side"] == "long")
        liq = sum(1 for t in rows if t["outcome"] == "liquidated")
        print(f"  {hour:02d}: {len(rows):>4} 笔  多 {longs/len(rows):>5.0%}  清算 {liq/len(rows):>5.0%}")


def concurrency_and_interval(trades: list[dict[str, Any]]) -> None:
    """并发持仓数 / 开仓间隔。"""
    print("=" * 90)
    print("[节奏] 并发持仓与开仓间隔")
    events: list[tuple[datetime, int]] = []
    for trade in trades:
        events.append((trade["open_dt"], 1))
        events.append((parse_ts(trade["closedAt"]), -1))
    events.sort(key=lambda item: (item[0], item[1]))
    concurrent = 0
    peak = 0
    open_levels: list[int] = []
    for _, delta in events:
        concurrent += delta
        peak = max(peak, concurrent)
        if delta == 1:
            open_levels.append(max(concurrent, 0))
    print(f"  峰值同时持仓 {peak}; 开仓时点并发持仓 p50={pct([float(v) for v in open_levels], 50):.0f} "
          f"p90={pct([float(v) for v in open_levels], 90):.0f}")
    ordered = sorted(trades, key=lambda item: item["open_dt"])
    gaps: list[float] = []
    same_minute_pairs = 0
    for prev, cur in zip(ordered, ordered[1:]):
        gap = (cur["open_dt"] - prev["open_dt"]).total_seconds()
        gaps.append(gap)
        if gap <= 60:
            same_minute_pairs += 1
    print(fmt_row("相邻开仓间隔(秒)", gaps, "s"))
    print(f"  间隔<=60秒: {same_minute_pairs} 次 ({same_minute_pairs/len(gaps):.1%})")


def bar_close_before(bars: dict[int, tuple[float, float, float, float]], ts_ms: int) -> float | None:
    """ts_ms 所在分钟(或之前最近6根)的 close; 找不到返回 None。"""
    minute = ts_ms // 60_000 * 60_000
    for offset in range(0, 6):
        bar = bars.get(minute - offset * 60_000)
        if bar is not None:
            return bar[3]
    return None


def entry_alignment(
    trades: list[dict[str, Any]],
    klines: dict[str, dict[int, tuple[float, float, float, float]]],
) -> None:
    """第二步: 入场前 5/15/60 分钟涨跌幅 vs 方向 (动量 or 回归)。

    指标 = 前N分钟收益 × 方向符号, >0 表示顺势开仓, <0 表示逆势抄底摸顶。
    """
    print("=" * 90)
    print("[入场对齐] 指标=前N分钟收益x方向符号; >0顺势(动量), <0逆势(回归)")
    for symbol in ("BTC", "ETH"):
        bars = klines[symbol]
        sub = [t for t in trades if t["market"] == symbol]
        if not sub:
            continue
        stats: dict[str, list[float]] = defaultdict(list)
        matched = 0
        for trade in sub:
            ts_ms = int(trade["open_dt"].timestamp() * 1000)
            base = bar_close_before(bars, ts_ms)
            if base is None:
                continue
            matched += 1
            sign = 1 if trade["side"] == "long" else -1
            for minutes in (5, 15, 60):
                past = bar_close_before(bars, ts_ms - minutes * 60_000)
                if past is None:
                    continue
                momentum = (base - past) / past
                stats[f"{'long' if sign>0 else 'short'}_{minutes}m"].append(momentum * sign)
        print(f"-- {symbol}: K线匹配 {matched}/{len(sub)} 笔")
        for key in sorted(stats):
            values = stats[key]
            share_pos = sum(1 for v in values if v > 0) / len(values)
            print(f"   {key:<10} n={len(values):<4} p10={pct(values,10):+.4%} p50={pct(values,50):+.4%} "
                  f"p90={pct(values,90):+.4%}  顺势比例={share_pos:.1%}")


def text_hist(values: list[float], label: str) -> None:
    """简易文本直方图 (固定分桶)。"""
    edges = [-1.0, -0.5, -0.2, -0.1, -0.05, -0.02, -0.01, 0.0, 0.01, 0.02,
             0.03, 0.04, 0.05, 0.075, 0.1, 0.15, 0.2, 0.3, 0.5, 1.0, 100.0]
    counts = [0] * (len(edges) - 1)
    for value in values:
        placed = False
        for idx in range(len(edges) - 1):
            if edges[idx] <= value < edges[idx + 1]:
                counts[idx] += 1
                placed = True
                break
        if not placed and value >= edges[-1]:
            counts[-1] += 1
    print(f"  {label} 直方图:")
    for idx, count in enumerate(counts):
        if count:
            bar = "#" * min(count, 60)
            print(f"    [{edges[idx]:+.3f},{edges[idx+1]:+.3f}) {count:>4} {bar}")


def exit_rules(trades: list[dict[str, Any]]) -> None:
    """第三步: 出场规则 - 收益率聚集 / 价格位移 / 清算规律 / 持仓时长。"""
    print("=" * 90)
    wins = [t for t in trades if t["pnlUsd"] > 0]
    losses = [t for t in trades if t["outcome"] == "closed" and t["pnlUsd"] < 0]
    liqs = [t for t in trades if t["outcome"] == "liquidated"]
    print("[出场-盈利笔]")
    text_hist([t["ret_on_margin"] for t in wins], "盈利笔 ret_on_margin")
    print(fmt_row("盈利笔 价格位移 move", [t["move"] for t in wins], ""))
    bucket_counter: dict[int, int] = defaultdict(int)
    for trade in wins:
        bucket_counter[int(trade["ret_on_margin"] * 1000)] += 1  # 0.1% 一桶
    top = sorted(bucket_counter.items(), key=lambda kv: -kv[1])[:8]
    print("  ret_on_margin 0.1%% 桶 Top8: " + ", ".join(f"{k/10:.1f}%x{n}" for k, n in top))
    print("[出场-亏损平仓笔]")
    text_hist([t["ret_on_margin"] for t in losses], "亏损笔 ret_on_margin")
    print(fmt_row("亏损笔 move*leverage(占保证金)", [t["move"] * t["leverage"] for t in losses], ""))
    print("[出场-清算笔]")
    print(fmt_row("清算笔 move*leverage", [t["move"] * t["leverage"] for t in liqs], ""))
    print(fmt_row("清算笔 1/杠杆-move(隐含缓冲)", [1.0 / t["leverage"] - t["move"] for t in liqs], ""))
    print("[出场-持仓时长按结局]")
    for label, group in (("盈利", wins), ("亏损平仓", losses), ("清算", liqs)):
        if group:
            print(fmt_row(f"持仓秒-{label}", [float(t["hold_sec"]) for t in group], "s"))


def fee_model_check(trades: list[dict[str, Any]]) -> None:
    """校验费率模型: (raw-deadband)*scale*0.98 与真实盈利笔 pnl 对比。"""
    print("=" * 90)
    print("[费率模型校验] modeled=(raw-deadband)*scale*0.98 vs 真实pnlUsd (盈利笔)")
    multiplier = {"BTC": 814.598, "ETH": 483.979}
    diffs: list[float] = []
    win_trades = [t for t in trades if t["pnlUsd"] > 0]
    for trade in win_trades:
        raw_gain = trade["marginUsd"] * trade["leverage"] * trade["move"]
        deadband = trade["marginUsd"] * trade["leverage"] / 50000
        move = trade["move"]
        scale = 0.9 / (1 + 1 / (move * 15000) + 100000 / (1e6 * move * multiplier[trade["market"]]))
        modeled = max(raw_gain - deadband, 0.0) * scale * 0.98
        diffs.append(modeled - trade["pnlUsd"])
    if diffs:
        print(fmt_row("模型-真实 差值USD", diffs, "$"))
        rel = [abs(d) / max(abs(t["pnlUsd"]), 1.0) for d, t in zip(diffs, win_trades)]
        print(fmt_row("相对误差", rel, ""))
        # 检查 feeUsd 是否等于 raw - pnl (隐含收费)
        implied = [t["marginUsd"] * t["leverage"] * t["move"] - t["pnlUsd"] - t["feeUsd"] for t in win_trades]
        print(fmt_row("raw-pnl-feeUsd(残差)", implied, "$"))


def daily_volatility(klines: dict[str, dict[int, tuple[float, float, float, float]]]) -> None:
    """按北京时间日统计 BTC 已实现波动与高低振幅 (用于 10-14 转亏归因)。"""
    print("=" * 90)
    print("[市场波动] BTC 按北京时间日: 1m已实现波动 与 全日高低振幅")
    bars = klines["BTC"]
    ordered_ts = sorted(bars)
    rets_by_day: dict[str, list[float]] = defaultdict(list)
    range_by_day: dict[str, list[float]] = defaultdict(list)
    for ts_ms in ordered_ts:
        day = datetime.fromtimestamp(ts_ms / 1000, CN_TZ).strftime("%m-%d")
        _, high, low, close = bars[ts_ms]
        range_by_day[day].extend([high, low])
        prev = bars.get(ts_ms - 60_000)
        if prev is not None:
            rets_by_day[day].append(close / prev[3] - 1)
    for day in sorted(rets_by_day):
        rets = rets_by_day[day]
        rms = (sum(r * r for r in rets) / len(rets)) ** 0.5
        realized = rms * (len(rets) ** 0.5)  # 日内已实现波动
        prices = range_by_day[day]
        day_range = (max(prices) - min(prices)) / min(prices)
        print(f"  {day}: 1m-rms={rms:.5%}  日内已实现波动={realized:.2%}  高低振幅={day_range:.2%}  分钟数={len(rets)}")


def direction_flow(trades: list[dict[str, Any]]) -> None:
    """方向切换节奏: 连续同向笔数 / 与前一笔同向比例。"""
    print("=" * 90)
    print("[方向流] 相邻开仓同向占比 (>=50% 说明有追势倾向)")
    ordered = sorted(trades, key=lambda item: item["open_dt"])
    same = sum(1 for prev, cur in zip(ordered, ordered[1:]) if prev["side"] == cur["side"])
    print(f"  与上一笔同向: {same}/{len(ordered)-1} = {same/(len(ordered)-1):.1%}")
    streak = 1
    streaks: list[int] = []
    for prev, cur in zip(ordered, ordered[1:]):
        if prev["side"] == cur["side"]:
            streak += 1
        else:
            streaks.append(streak)
            streak = 1
    streaks.append(streak)
    print(fmt_row("连续同向笔数", [float(s) for s in streaks], ""))


def main() -> None:
    """入口: 顺序执行全部画像步骤。"""
    trades = load_trades()
    klines = load_klines()
    profile_overall(trades)
    profile_by_day(trades)
    realized_by_close_day(trades)
    hour_distribution(trades)
    concurrency_and_interval(trades)
    direction_flow(trades)
    entry_alignment(trades, klines)
    exit_rules(trades)
    fee_model_check(trades)
    daily_volatility(klines)


if __name__ == "__main__":
    main()
