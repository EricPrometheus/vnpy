# -*- coding: utf-8 -*-
"""acc7 候选策略重放验证。

候选规则 (由 analysis_acc7*.py 证据导出):
  RS 追跌做空: 上一根close较5分钟前下跌 -> 开空  [主候选]
  RL 下跌抄底: 同信号 -> 开多                    [对照组, 预期亏损]
  RM 追涨做多: 上一根close较5分钟前上涨 -> 开多   [对照组]
出场: 清算(反向>=1/lev-5bps, 没收保证金) / 止损(raw反向>=SL) /
     止盈(raw顺向>=TP, 按费率公式) / 超时强平。
成交价 = 当根 close (与真实盘口中间价近似)。
运行: python -I scripts/replay_acc7.py
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from analysis_acc7 import load_klines, load_trades, pct  # noqa: E402

POSITION_MULTIPLIER = {"BTC": 814.598, "ETH": 483.979}
LIQ_BUFFER = 0.0005  # 清算缓冲 5bps
DEADBAND_FRACTION = 1.0 / 50000  # 0.2bps 盈利死区
BASE_RATE = 0.10
RATE_MULTIPLIER = 15000.0
REFERENCE_NOTIONAL = 100000.0
MAX_HOLD_MINUTES = 60  # 超时强平上限


@dataclass
class RuleParams:
    """一组候选规则的参数。"""
    name: str
    market: str
    side: str  # long / short
    signal: str  # fall(前5分钟跌) / rise(前5分钟涨)
    margin_usd: float
    leverage: float
    take_profit_raw: float  # 顺向 raw 收益止盈线
    stop_loss_raw: float | None  # 反向 raw 收益止损线 (None=无止损扛到清算)
    max_hold_minutes: int = MAX_HOLD_MINUTES  # 超时强平


@dataclass
class ReplayTrade:
    """模拟成交记录。"""
    open_ms: int
    close_ms: int
    side: str
    entry: float
    exit_price: float
    outcome: str  # take_profit / stop_loss / liquidated / timeout
    pnl: float
    ret_on_margin: float


@dataclass
class ReplayResult:
    """重放汇总。"""
    rule: str
    trades: list[ReplayTrade] = field(default_factory=list)

    @property
    def total_pnl(self) -> float:
        return sum(t.pnl for t in self.trades)

    @property
    def win_rate(self) -> float:
        wins = sum(1 for t in self.trades if t.pnl > 0)
        return wins / len(self.trades) if self.trades else float("nan")

    @property
    def liquidation_rate(self) -> float:
        liq = sum(1 for t in self.trades if t.outcome == "liquidated")
        return liq / len(self.trades) if self.trades else float("nan")


def load_bar_series(market: str) -> tuple[list[int], dict[int, tuple[float, float, float, float]]]:
    """K线 -> (升序时间列表, 索引)。"""
    mapping = load_klines()[market]
    return sorted(mapping), mapping


def signal_fall(closes: list[float]) -> bool:
    """前5分钟下跌信号。"""
    return closes[-1] < closes[0]


def signal_rise(closes: list[float]) -> bool:
    """前5分钟上涨信号。"""
    return closes[-1] > closes[0]


def signal_fall_fast(closes: list[float]) -> bool:
    """前5分钟跌 且 前1分钟也在跌 (下杀进行中)。"""
    return closes[-1] < closes[0] and closes[-1] < closes[-2]


SIGNALS: dict[str, Callable[[list[float]], bool]] = {
    "fall": signal_fall, "rise": signal_rise, "fall_fast": signal_fall_fast,
}


def win_fee_pnl(margin: float, leverage: float, move: float, market: str) -> float:
    """盈利平仓三层费率: deadband -> 不对称折减 -> 2% 盈利费; 无位移则归零。"""
    if move <= 0:
        return 0.0
    raw_gain = margin * leverage * move
    deadband = margin * leverage * DEADBAND_FRACTION
    scale = (1 - BASE_RATE) / (
        1 + 1 / (move * RATE_MULTIPLIER)
        + REFERENCE_NOTIONAL / (1e6 * move * POSITION_MULTIPLIER[market])
    )
    return max(raw_gain - deadband, 0.0) * scale * 0.98


def close_trade(
    open_ms: int, close_ms: int, side: str, entry: float, exit_price: float,
    outcome: str, params: RuleParams,
) -> ReplayTrade:
    """结算一笔模拟成交。"""
    move = abs(exit_price - entry) / entry
    favorable = (exit_price / entry - 1) if side == "long" else (1 - exit_price / entry)
    if outcome == "liquidated":
        pnl = -params.margin_usd
    elif favorable >= 0:
        pnl = win_fee_pnl(params.margin_usd, params.leverage, move, params.market)
    else:
        pnl = -params.margin_usd * params.leverage * move
    return ReplayTrade(open_ms, close_ms, side, entry, exit_price, outcome,
                       pnl, pnl / params.margin_usd)


def replay_rule(bars_ms: list[int], bars: dict[int, tuple[float, float, float, float]],
                params: RuleParams, per_minute_cap: int = 1) -> ReplayResult:
    """在 1m K线上重放一条规则 (信号分钟开仓, 每分钟最多 per_minute_cap 笔)。"""
    closes = [bars[ts][3] for ts in bars_ms]
    result = ReplayResult(rule=params.name)
    lookback = 6  # 信号窗: 上一根 vs 5分钟前
    for i in range(lookback, len(bars_ms) - 1):
        window = closes[i - lookback + 1: i]  # t-5..t-1 (不含当根, 避免未来函数)
        if not SIGNALS[params.signal](window):
            continue
        entry_close = closes[i]
        for _dup in range(per_minute_cap):
            trade = _ride_position(bars_ms, closes, i, entry_close, params,
                                   max_hold=params.max_hold_minutes)
            result.trades.append(trade)
            if trade.close_ms > bars_ms[i]:
                break  # 该仓延后出场, 同分钟剩余注额跳过 (保守)
    return result


def _ride_position(
    bars_ms: list[int], closes: list[float], open_idx: int, entry: float,
    params: RuleParams, max_hold: int = MAX_HOLD_MINUTES,
) -> ReplayTrade:
    """从 open_idx+1 根起逐根检查清算/止损/止盈/超时。"""
    sign = 1.0 if params.side == "long" else -1.0
    liq_move = 1.0 / params.leverage - LIQ_BUFFER
    last_idx = min(open_idx + max_hold, len(bars_ms) - 1)
    for j in range(open_idx + 1, last_idx + 1):
        move = sign * (closes[j] / entry - 1)  # >0 顺向
        raw = move * params.leverage
        if -move >= liq_move:
            return close_trade(bars_ms[open_idx], bars_ms[j], params.side, entry,
                               closes[j], "liquidated", params)
        if params.stop_loss_raw is not None and raw <= -params.stop_loss_raw:
            return close_trade(bars_ms[open_idx], bars_ms[j], params.side, entry,
                               closes[j], "stop_loss", params)
        if raw >= params.take_profit_raw:
            return close_trade(bars_ms[open_idx], bars_ms[j], params.side, entry,
                               closes[j], "take_profit", params)
    return close_trade(bars_ms[open_idx], bars_ms[last_idx], params.side, entry,
                       closes[last_idx], "timeout", params)


def summarize(result: ReplayResult, label: str) -> str:
    """重放结果一行摘要。"""
    if not result.trades:
        return f"{label:<36} 无成交"
    rets = [t.ret_on_margin for t in result.trades]
    holds = [(t.close_ms - t.open_ms) / 1000 for t in result.trades]
    counts = {
        oc: sum(1 for t in result.trades if t.outcome == oc)
        for oc in ("take_profit", "stop_loss", "liquidated", "timeout")
    }
    return (f"{label:<36} 笔数={len(result.trades):<4} 总PnL={result.total_pnl:>+12,.0f}$ "
            f"胜率={result.win_rate:.1%} 清算率={result.liquidation_rate:.1%} "
            f"ret-p50={pct(rets, 50):+.3f} 持仓p50={pct([float(h) for h in holds], 50):.0f}s "
            f"[TP{counts['take_profit']}/SL{counts['stop_loss']}"
            f"/LQ{counts['liquidated']}/TO{counts['timeout']}]")


def real_benchmark() -> None:
    """真实账户对应子集基准。"""
    print("=" * 108)
    print("[真实基准] (750笔截断数据)")
    trades = load_trades()
    klines = load_klines()
    from analysis_acc7 import bar_close_before
    groups: dict[str, list[dict]] = {"真实-全部": list(trades)}
    for trade in trades:
        bars = klines[trade["market"]]
        ts_ms = int(trade["open_dt"].timestamp() * 1000)
        base = bar_close_before(bars, ts_ms)
        past = bar_close_before(bars, ts_ms - 300_000)
        if base is None or past is None or base >= past:
            continue
        groups.setdefault(f"真实-{trade['market']}跌->{trade['side']}", []).append(trade)
    for label in ("真实-全部", "真实-ETH跌->short", "真实-ETH跌->long", "真实-BTC跌->short"):
        rows = groups.get(label, [])
        if not rows:
            print(f"{label:<36} 无样本")
            continue
        wins = sum(1 for t in rows if t["pnlUsd"] > 0)
        liq = sum(1 for t in rows if t["outcome"] == "liquidated")
        rets = [t["ret_on_margin"] for t in rows]
        holds = [t["hold_sec"] for t in rows]
        print(f"{label:<36} 笔数={len(rows):<4} 总PnL={sum(t['pnlUsd'] for t in rows):>+12,.0f}$ "
              f"胜率={wins/len(rows):.1%} 清算率={liq/len(rows):.1%} "
              f"ret-p50={pct(rets, 50):+.3f} 持仓p50={pct([float(h) for h in holds], 50):.0f}s")


def real_fall_short_subset() -> tuple[list[dict], dict[int, list[float]]]:
    """真实 ETH 跌->short 子集与按开仓分钟聚合的收益率。"""
    trades = load_trades()
    klines = load_klines()
    from analysis_acc7 import bar_close_before
    subset: list[dict] = []
    by_minute: dict[int, list[float]] = {}
    for trade in trades:
        if trade["market"] != "ETH" or trade["side"] != "short":
            continue
        ts_ms = int(trade["open_dt"].timestamp() * 1000)
        base = bar_close_before(klines["ETH"], ts_ms)
        past = bar_close_before(klines["ETH"], ts_ms - 300_000)
        if base is None or past is None or base >= past:
            continue
        subset.append(trade)
        by_minute.setdefault(ts_ms // 60_000, []).append(trade["ret_on_margin"])
    return subset, by_minute


def pearson(pairs: list[tuple[float, float]]) -> float:
    """Pearson 相关系数; 样本不足返回 NaN。"""
    if len(pairs) < 3:
        return float("nan")
    xs = [p[0] for p in pairs]
    ys = [p[1] for p in pairs]
    mean_x, mean_y = sum(xs) / len(xs), sum(ys) / len(ys)
    cov = sum((x - mean_x) * (y - mean_y) for x, y in pairs)
    var_x = sum((x - mean_x) ** 2 for x in xs)
    var_y = sum((y - mean_y) ** 2 for y in ys)
    denom = (var_x * var_y) ** 0.5
    return cov / denom if denom else float("nan")


def paired_correlation(
    real_by_minute: dict[int, list[float]], sim_trades: list[ReplayTrade],
) -> tuple[int, float]:
    """同分钟配对的真实/模拟 ret_on_margin 相关 (近似的逐笔相关性)。"""
    sim_by_minute: dict[int, list[float]] = {}
    for trade in sim_trades:
        sim_by_minute.setdefault(trade.open_ms // 60_000, []).append(trade.ret_on_margin)
    pairs = [
        (sum(rets) / len(rets), sum(sim_by_minute[m]) / len(sim_by_minute[m]))
        for m, rets in real_by_minute.items() if m in sim_by_minute
    ]
    return len(pairs), pearson(pairs)


def bucket_correlation(result: ReplayResult, real_trades: list[dict]) -> tuple[int, float]:
    """30分钟桶 PnL 相关 (真实子集 vs 模拟)。"""
    span = 30 * 60 * 1000
    real_bucket: dict[int, float] = {}
    for trade in real_trades:
        ms = int(trade["open_dt"].timestamp() * 1000)
        real_bucket[ms // span] = real_bucket.get(ms // span, 0.0) + trade["pnlUsd"]
    sim_bucket: dict[int, float] = {}
    for trade in result.trades:
        sim_bucket[trade.open_ms // span] = sim_bucket.get(trade.open_ms // span, 0.0) + trade.pnl
    pairs = [(real_bucket[k], sim_bucket[k]) for k in sorted(set(real_bucket) & set(sim_bucket))]
    return len(pairs), pearson(pairs)


def day_slice_summary(result: ReplayResult, label: str, lo_iso: str, hi_iso: str) -> None:
    """打印某时间段(UTC闭开区间)的模拟摘要。"""
    lo_ms = int(datetime.fromisoformat(lo_iso).timestamp() * 1000)
    hi_ms = int(datetime.fromisoformat(hi_iso).timestamp() * 1000)
    sub = ReplayResult(rule="slice")
    sub.trades = [t for t in result.trades if lo_ms <= t.open_ms < hi_ms]
    print(summarize(sub, label))


def real_fall_short_subset() -> tuple[list[dict], dict[int, list[float]]]:
    """真实 ETH 跌->short 子集与按开仓分钟聚合的收益率。"""
    trades = load_trades()
    klines = load_klines()
    from analysis_acc7 import bar_close_before
    subset: list[dict] = []
    by_minute: dict[int, list[float]] = {}
    for trade in trades:
        if trade["market"] != "ETH" or trade["side"] != "short":
            continue
        ts_ms = int(trade["open_dt"].timestamp() * 1000)
        base = bar_close_before(klines["ETH"], ts_ms)
        past = bar_close_before(klines["ETH"], ts_ms - 300_000)
        if base is None or past is None or base >= past:
            continue
        subset.append(trade)
        by_minute.setdefault(ts_ms // 60_000, []).append(trade["ret_on_margin"])
    return subset, by_minute


def pearson(pairs: list[tuple[float, float]]) -> float:
    """Pearson 相关系数; 样本不足返回 NaN。"""
    if len(pairs) < 3:
        return float("nan")
    xs = [p[0] for p in pairs]
    ys = [p[1] for p in pairs]
    mean_x, mean_y = sum(xs) / len(xs), sum(ys) / len(ys)
    cov = sum((x - mean_x) * (y - mean_y) for x, y in pairs)
    var_x = sum((x - mean_x) ** 2 for x in xs)
    var_y = sum((y - mean_y) ** 2 for y in ys)
    denom = (var_x * var_y) ** 0.5
    return cov / denom if denom else float("nan")


def paired_correlation(
    real_by_minute: dict[int, list[float]], sim_trades: list[ReplayTrade],
) -> tuple[int, float]:
    """同分钟配对的真实/模拟 ret_on_margin 相关 (近似的逐笔相关性)。"""
    sim_by_minute: dict[int, list[float]] = {}
    for trade in sim_trades:
        sim_by_minute.setdefault(trade.open_ms // 60_000, []).append(trade.ret_on_margin)
    pairs = [
        (sum(rets) / len(rets), sum(sim_by_minute[m]) / len(sim_by_minute[m]))
        for m, rets in real_by_minute.items() if m in sim_by_minute
    ]
    return len(pairs), pearson(pairs)


def bucket_correlation(result: ReplayResult, real_trades: list[dict]) -> tuple[int, float]:
    """30分钟桶 PnL 相关 (真实子集 vs 模拟)。"""
    span = 30 * 60 * 1000
    real_bucket: dict[int, float] = {}
    for trade in real_trades:
        ms = int(trade["open_dt"].timestamp() * 1000)
        real_bucket[ms // span] = real_bucket.get(ms // span, 0.0) + trade["pnlUsd"]
    sim_bucket: dict[int, float] = {}
    for trade in result.trades:
        sim_bucket[trade.open_ms // span] = sim_bucket.get(trade.open_ms // span, 0.0) + trade.pnl
    pairs = [(real_bucket[k], sim_bucket[k]) for k in sorted(set(real_bucket) & set(sim_bucket))]
    return len(pairs), pearson(pairs)


def day_slice_summary(result: ReplayResult, label: str, lo_iso: str, hi_iso: str) -> None:
    """打印某时间段(UTC闭开区间)的模拟摘要。"""
    lo_ms = int(datetime.fromisoformat(lo_iso).timestamp() * 1000)
    hi_ms = int(datetime.fromisoformat(hi_iso).timestamp() * 1000)
    sub = ReplayResult(rule="slice")
    sub.trades = [t for t in result.trades if lo_ms <= t.open_ms < hi_ms]
    print(summarize(sub, label))


def main() -> None:
    """入口: 真实基准 + 候选重放 + 对照组 + 相关性 + 分天切片。"""
    real_benchmark()
    eth_ms, eth_bars = load_bar_series("ETH")
    btc_ms, btc_bars = load_bar_series("BTC")
    scenarios = [
        RuleParams("A3_ETH_short_TP1.0_SL0.4", "ETH", "short", "fall", 2000, 650, 1.0, 0.40),
        RuleParams("A4_ETH_short_TP0.5_noSL", "ETH", "short", "fall", 2000, 650, 0.5, None),
        RuleParams("A5_ETH_short_TP0.5_noSL_to5m", "ETH", "short", "fall", 2000, 650, 0.5, None, max_hold_minutes=5),
        RuleParams("A6_ETH_short_TP1.0_noSL", "ETH", "short", "fall", 2000, 650, 1.0, None),
        RuleParams("A7_ETH_fallfast_TP0.5_noSL", "ETH", "short", "fall_fast", 2000, 650, 0.5, None),
        RuleParams("C_ctrl_ETH_long_TP0.5", "ETH", "long", "fall", 2000, 650, 0.5, None),
    ]
    print("=" * 108)
    print("[replay] 1 trade per signal minute, margin=$2000, fill at minute close")
    results: dict[str, ReplayResult] = {}
    for params in scenarios:
        result = replay_rule(eth_ms, eth_bars, params)
        results[params.name] = result
        print(summarize(result, params.name))
    btc_rule = RuleParams("B_BTC_short_TP1.0_noSL", "BTC", "short", "fall", 2800, 900, 1.0, None)
    result_b = replay_rule(btc_ms, btc_bars, btc_rule)
    print(summarize(result_b, btc_rule.name))
    dense = replay_rule(eth_ms, eth_bars, scenarios[1], per_minute_cap=3)
    print(summarize(dense, "A4_dense_3perMinute"))
    print("=" * 108)
    print("[correlation] sim A4 vs real ETH fall->short")
    real_subset, real_by_minute = real_fall_short_subset()
    main_result = results["A4_ETH_short_TP0.5_noSL"]
    main_result_6 = results["A6_ETH_short_TP1.0_noSL"]
    n_pairs, corr = paired_correlation(real_by_minute, main_result.trades)
    print(f"  same-minute pairs n={n_pairs}, ret_on_margin Pearson r={corr:.3f}")
    n_buckets, b_corr = bucket_correlation(main_result, real_subset)
    print(f"  30min bucket PnL corr n={n_buckets}, r={b_corr:.3f}")
    n_buckets_d, bd_corr = bucket_correlation(dense, real_subset)
    print(f"  dense 30min bucket PnL corr n={n_buckets_d}, r={bd_corr:.3f}")
    print("=" * 108)
    print("[day-slice] rule A4 / A6 by CN day")
    for name, res in (("A4", main_result), ("A6", main_result_6)):
        day_slice_summary(res, name + " 10-13", "2026-10-12T16:00:00+00:00", "2026-10-13T16:00:00+00:00")
        day_slice_summary(res, name + " 10-14", "2026-10-13T16:00:00+00:00", "2026-10-14T02:00:00+00:00")


if __name__ == "__main__":
    main()
