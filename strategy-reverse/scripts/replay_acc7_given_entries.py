# -*- coding: utf-8 -*-
"""acc7 条件重放: 给定真实入场(时刻/方向/杠杆/保证金), 用K线模拟其后出场。

目的: 剥离入场择时差异, 单独验证出场规则假设能否复现真实 PnL。
三种出场假设:
  V1 止盈raw=1.0, 无止损, 清算线1/lev-5bps   [对应双峰收益证据]
  V2 止盈raw=1.0, 止损raw=0.4, 清算          [对应亏损笔raw~0.4证据]
  V3 止盈raw=1.0, 止损raw=0.4, 清算, 2分钟超时平 [对应持仓中位111s]
盘中用分钟 high/low 触发 (同根先查清算, 保守)。
运行: python -I scripts/replay_acc7_given_entries.py
"""
from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from analysis_acc7 import load_klines, load_trades, pct  # noqa: E402
from replay_acc7 import LIQ_BUFFER, POSITION_MULTIPLIER, win_fee_pnl  # noqa: E402


@dataclass
class GivenEntry:
    """真实入场的信息。"""
    market: str
    side: str
    leverage: float
    margin: float
    entry_price: float
    open_ms: int
    real_pnl: float
    real_outcome: str


@dataclass
class SimOutcome:
    """单笔条件重放结果。"""
    outcome: str  # take_profit / stop_loss / liquidated / open_end
    close_ms: int
    exit_price: float
    pnl: float


def load_given_entries() -> list[GivenEntry]:
    """把真实成交转成条件重放输入。"""
    entries: list[GivenEntry] = []
    for trade in load_trades():
        open_ms = int(trade["open_dt"].timestamp() * 1000)
        entries.append(GivenEntry(
            market=trade["market"], side=trade["side"], leverage=float(trade["leverage"]),
            margin=trade["marginUsd"], entry_price=trade["entryPrice"],
            open_ms=open_ms, real_pnl=trade["pnlUsd"], real_outcome=trade["outcome"],
        ))
    return entries


def simulate_exit(entry: GivenEntry, bars: dict[int, tuple[float, float, float, float]],
                  tp_raw: float, sl_raw: float | None, timeout_min: int) -> SimOutcome:
    """从开仓分钟起逐根用 high/low 模拟出场; 触不到线则持有到数据尾。"""
    sign = 1.0 if entry.side == "long" else -1.0
    liq_move = 1.0 / entry.leverage - LIQ_BUFFER
    liq_price = entry.entry_price * (1 - sign * liq_move)
    tp_price = entry.entry_price * (1 + sign * tp_raw / entry.leverage)
    sl_price = (entry.entry_price * (1 - sign * sl_raw / entry.leverage)
                if sl_raw is not None else None)
    minutes = sorted(ts for ts in bars if ts > entry.open_ms)
    for idx, ts in enumerate(minutes):
        _, high, low, close = bars[ts]
        hit_liq = (low <= liq_price) if sign > 0 else (high >= liq_price)
        if hit_liq:
            return SimOutcome("liquidated", ts, liq_price, -entry.margin)
        hit_tp = (high >= tp_price) if sign > 0 else (low <= tp_price)
        if hit_tp:
            pnl = win_fee_pnl(entry.margin, entry.leverage, tp_raw / entry.leverage, entry.market)
            return SimOutcome("take_profit", ts, tp_price, pnl)
        if sl_price is not None:
            hit_sl = (low <= sl_price) if sign > 0 else (high >= sl_price)
            if hit_sl:
                return SimOutcome("stop_loss", ts, sl_price,
                                  -entry.margin * entry.leverage * sl_raw / entry.leverage)
        if timeout_min and idx + 1 >= timeout_min:
            move = sign * (close / entry.entry_price - 1)
            if move >= 0:
                pnl = win_fee_pnl(entry.margin, entry.leverage, move, entry.market)
            else:
                pnl = entry.margin * entry.leverage * move
            outcome = "timeout" if abs(move) * entry.leverage < tp_raw * 0.5 else "timeout_win"
            return SimOutcome(outcome, ts, close, pnl)
    # 数据尾仍持仓: 按最后收盘估算浮动盈亏
    last_ts = minutes[-1]
    last_close = bars[last_ts][3]
    move = sign * (last_close / entry.entry_price - 1)
    pnl = win_fee_pnl(entry.margin, entry.leverage, move, entry.market) if move >= 0 \
        else entry.margin * entry.leverage * move
    return SimOutcome("open_end", last_ts, last_close, pnl)


def run_variant(
    entries: list[GivenEntry], bars_map: dict[str, dict[int, tuple[float, float, float, float]]],
    tp_raw: float, sl_raw: float | None, timeout_min: int, label: str,
) -> list[float]:
    """跑一个出场假设, 打印与真实的对比。"""
    sim_pnls: list[float] = []
    outcome_map = {"take_profit": 0, "stop_loss": 0, "liquidated": 0, "timeout": 0,
                   "timeout_win": 0, "open_end": 0}
    both = 0  # 与真实结局方向一致 (都盈或都亏)
    for entry in entries:
        result = simulate_exit(entry, bars_map[entry.market], tp_raw, sl_raw, timeout_min)
        sim_pnls.append(result.pnl)
        outcome_map[result.outcome] += 1
        sim_win = result.pnl > 0
        real_win = entry.real_pnl > 0
        both += int(sim_win == real_win)
    total = sum(sim_pnls)
    wins = sum(1 for p in sim_pnls if p > 0)
    real_wins = sum(1 for e in entries if e.real_pnl > 0)
    real_liq = sum(1 for e in entries if e.real_outcome == "liquidated")
    print(f"{label:<38} 模拟PnL={total:>+12,.0f}$ (真实 {sum(e.real_pnl for e in entries):>+10,.0f}$) "
          f"胜率={wins/len(entries):.1%} (真实 {real_wins/len(entries):.1%}) "
          f"清算={outcome_map['liquidated']/len(entries):.1%} (真实 {real_liq/len(entries):.1%}) "
          f"结局一致率={both/len(entries):.1%}")
    print(f"    结局分布: {outcome_map}")
    return sim_pnls


def correlation(xs: list[float], ys: list[float]) -> float:
    """Pearson 相关。"""
    n = len(xs)
    mean_x, mean_y = sum(xs) / n, sum(ys) / n
    cov = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    var_x = sum((x - mean_x) ** 2 for x in xs)
    var_y = sum((y - mean_y) ** 2 for y in ys)
    return cov / ((var_x * var_y) ** 0.5) if var_x and var_y else float("nan")


def main() -> None:
    """入口: 三种出场假设的条件重放与逐笔对比。"""
    entries = load_given_entries()
    bars_map = load_klines()
    real = [e.real_pnl for e in entries]
    print("=" * 108)
    print(f"[条件重放] n={len(entries)} 笔真实入场, 三种出场假设 (TP均为raw=1.0)")
    variants = [
        (1.0, None, 0, "V1: 无止损扛到清算/止盈"),
        (1.0, 0.40, 0, "V2: 止损raw0.4"),
        (1.0, 0.40, 2, "V3: 止损raw0.4+2分钟超时平"),
        (1.0, 0.25, 3, "V4: 止损raw0.25+3分钟超时平"),
    ]
    for tp_raw, sl_raw, timeout, label in variants:
        sim = run_variant(entries, bars_map, tp_raw, sl_raw, timeout, label)
        print(f"    逐笔PnL相关 r={correlation(sim, real):.3f} | "
              f"PnL差值 p50={pct([s - r for s, r in zip(sim, real)], 50):+,.0f}$")
    # 分方向: 跌->short 子集的条件重放 (V2)
    print("=" * 108)
    print("[条件重放-分结局混淆矩阵] V2 vs 真实 (盈/亏)")
    matrix = {"tp_tp": 0, "tp_tl": 0, "tl_tp": 0, "tl_tl": 0}
    for entry in entries:
        result = simulate_exit(entry, bars_map[entry.market], 1.0, 0.40, 0)
        sim_win = result.pnl > 0
        real_win = entry.real_pnl > 0
        key = ("tp_" if sim_win else "tl_") + ("tp" if real_win else "tl")
        matrix[key] += 1
    print(f"  双盈={matrix['tp_tp']} 模拟盈真实亏={matrix['tp_tl']} "
          f"模拟亏真实盈={matrix['tl_tp']} 双亏={matrix['tl_tl']}")


if __name__ == "__main__":
    main()
