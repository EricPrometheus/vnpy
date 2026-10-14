# -*- coding: utf-8 -*-
"""NBS（papertrade 排行榜第 3 名）账户的链上成交反推分析。

覆盖四步法中的第 1~3 步：画像 / 入场对齐 / 出场规则，另含费率公式数值验证。
第 4 步（候选规则 + K 线重放验证）见同目录 replay_nbs.py。
运行方式：python -I analysis_nbs.py（全部中间结论打印到 stdout）
"""
from __future__ import annotations

import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

# ---- 路径与费率常量（来源：papertrade-费率调研.md） ----
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
TRADES_FILE = DATA_DIR / "trades_NBS_3.json"
KLINE_FILES: dict[str, Path] = {
    "BTC": DATA_DIR / "klines_BTC_1m.json",
    "ETH": DATA_DIR / "klines_ETH_1m.json",
}

BASE_RATE = 0.10                 # 不对称影响 baseRate
RATE_MULTIPLIER = 15000.0        # term1 的 rateMultiplier
REFERENCE_NOTIONAL = 100_000.0   # term2 的 referenceNotional
POSITION_MULTIPLIER: dict[str, float] = {"BTC": 814.598, "ETH": 483.979}
WIN_FEE_RATE = 0.02              # 盈利费（对净盈利收 2%）
DEADBAND_DIVISOR = 50_000.0      # deadband 价差 = entryPrice / 50000（0.2bps）
LIQ_BUFFER = 0.0005              # 清算缓冲约 5bps
LOOKBACK_WINDOWS: tuple[int, ...] = (1, 5, 15, 60)  # 入场前回看窗口（分钟）
MIN_MS = 60_000


class Klines:
    """单币种 1m K 线序列（转 float，时间升序，t 对齐到分钟）。"""

    def __init__(self, coin: str, rows: list[dict[str, Any]]) -> None:
        self.coin: str = coin
        self.t: list[int] = [int(r["t"]) for r in rows]
        self.o: list[float] = [float(r["o"]) for r in rows]
        self.h: list[float] = [float(r["h"]) for r in rows]
        self.l: list[float] = [float(r["l"]) for r in rows]
        self.c: list[float] = [float(r["c"]) for r in rows]
        self.index: dict[int, int] = {ts: i for i, ts in enumerate(self.t)}


def load_json(path: Path) -> Any:
    """读取 JSON 文件，失败直接抛异常（不吞错误）。"""
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def load_klines() -> dict[str, Klines]:
    """加载两个币种的 1m K 线。"""
    return {coin: Klines(coin, load_json(path)) for coin, path in KLINE_FILES.items()}


def parse_iso(s: str) -> datetime:
    """解析 ISO 时间字符串（UTC）。"""
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def ms_floor_minute(iso_str: str) -> int:
    """ISO 时间 -> 对齐到分钟级的毫秒时间戳。"""
    dt = parse_iso(iso_str)
    return int(dt.timestamp() * 1000) // MIN_MS * MIN_MS


def sec_between(trade: dict[str, Any]) -> float:
    """单笔持仓秒数。"""
    return (parse_iso(trade["closedAt"]) - parse_iso(trade["openedAt"])).total_seconds()


def percentile(sorted_values: Sequence[float], q: float) -> float:
    """线性插值分位数（q ∈ [0,100]，输入需已升序）。"""
    if not sorted_values:
        raise ValueError("percentile: 空序列")
    pos = (len(sorted_values) - 1) * q / 100.0
    lo, hi = math.floor(pos), math.ceil(pos)
    if lo == hi:
        return sorted_values[int(pos)]
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo)


def describe(name: str, values: Sequence[float], unit: str = "") -> dict[str, float]:
    """打印并返回描述统计（中位数 + 分位数，不只均值）。"""
    if not values:
        print(f"  {name}: 无样本")
        return {}
    sv = sorted(values)
    stats = {
        "n": float(len(sv)), "mean": sum(sv) / len(sv), "min": sv[0],
        "p25": percentile(sv, 25), "median": percentile(sv, 50),
        "p75": percentile(sv, 75), "p90": percentile(sv, 90), "max": sv[-1],
    }
    text = "  ".join(f"{k}={v:.5g}{unit}" for k, v in stats.items())
    print(f"  {name}: {text}")
    return stats


def split_by_result(trades: list[dict[str, Any]]) -> tuple[list, list, list]:
    """按结果分成 盈利平仓 / 亏损平仓 / 清算 三组。"""
    wins = [t for t in trades if t["pnlUsd"] > 0]
    closed_losses = [t for t in trades if t["pnlUsd"] <= 0 and t["outcome"] == "closed"]
    liquidated = [t for t in trades if t["outcome"] == "liquidated"]
    return wins, closed_losses, liquidated


# ---------------------------------------------------------------- 第 1 步：画像
def profile(trades: list[dict[str, Any]]) -> None:
    """杠杆/保证金/仓位/时长/方向/胜率/盈亏比/清算率分布。"""
    print("=" * 78)
    print("【第 1 步】账户画像")
    n = len(trades)
    wins, closed_losses, liquidated = split_by_result(trades)
    print(f"  笔数={n}  盈利平仓={len(wins)}  亏损平仓={len(closed_losses)}  "
          f"清算={len(liquidated)}  胜率={len(wins) / n:.1%}  清算率={len(liquidated) / n:.1%}")
    print(f"  币种: {dict(Counter(t['market'] for t in trades))}  "
          f"方向: {dict(Counter(t['side'] for t in trades))}")
    print(f"  盈利笔方向: {dict(Counter(t['side'] for t in wins))}  "
          f"清算笔方向: {dict(Counter(t['side'] for t in liquidated))}")
    print(f"  总PnL={sum(t['pnlUsd'] for t in trades):+.0f}$  "
          f"总盈利费={sum(t['feeUsd'] for t in trades):.0f}$  "
          f"总保证金周转={sum(t['marginUsd'] for t in trades):.0f}$")
    describe("杠杆x", [float(t["leverage"]) for t in trades])
    describe("保证金$", [t["marginUsd"] for t in trades])
    describe("名义仓位$=margin*lev", [t["marginUsd"] * t["leverage"] for t in trades])
    describe("持仓秒(全)", [sec_between(t) for t in trades])
    day_hist = dict(sorted(Counter(t["openedAt"][:10] for t in trades).items()))
    print(f"  按开仓日(UTC)分布: {day_hist}")
    risk_profile(wins, closed_losses, liquidated)


def risk_profile(wins: list, closed_losses: list, liquidated: list) -> None:
    """盈亏比 / 期望值 / 分组杠杆与时长。"""
    all_trades = wins + closed_losses + liquidated
    win_rets = [t["pnlUsd"] / t["marginUsd"] for t in wins]
    loss_rets = [t["pnlUsd"] / t["marginUsd"] for t in closed_losses + liquidated]
    avg_win = sum(win_rets) / len(win_rets)
    avg_loss = sum(loss_rets) / len(loss_rets)
    wr = len(win_rets) / len(all_trades)
    print(f"  平均盈利收益率={avg_win:+.1%}  平均亏损收益率={avg_loss:+.1%}  "
          f"盈亏比={avg_win / abs(avg_loss):.2f}")
    print(f"  单笔期望收益率={wr * avg_win + (1 - wr) * avg_loss:+.1%}  "
          f"最大单笔盈利={max(t['pnlUsd'] for t in wins):.0f}$")
    describe("盈利笔 收益率pnl/margin", win_rets)
    describe("亏损笔 收益率pnl/margin", loss_rets)
    for label, group in (("盈利笔", wins), ("亏损平仓笔", closed_losses), ("清算笔", liquidated)):
        describe(f"杠杆x[{label}]", [float(t["leverage"]) for t in group])
    for label, group in (("盈利笔", wins), ("亏损平仓笔", closed_losses), ("清算笔", liquidated)):
        describe(f"持仓秒[{label}]", [sec_between(t) for t in group])


# ------------------------------------------------------------ 第 2 步：入场对齐
def bar_index(kl: Klines, iso_ts: str) -> int | None:
    """返回时间戳所在分钟的 K 线下标；越界返回 None。"""
    return kl.index.get(ms_floor_minute(iso_ts))


def lookback_rets(kl: Klines, iso_ts: str) -> dict[int, float] | None:
    """入场前 1/5/15/60 分钟涨跌幅（相对上一根已收盘 K 线）。"""
    i = bar_index(kl, iso_ts)
    if i is None or i < max(LOOKBACK_WINDOWS):
        return None
    ref = i - 1  # 上一根完整收盘的分钟线
    return {w: kl.c[ref] / kl.c[ref - w] - 1.0 for w in LOOKBACK_WINDOWS}


def entry_alignment(trades: list[dict[str, Any]], klines: dict[str, Klines]) -> list[dict]:
    """判断入场是动量（追涨杀跌）还是均值回归（抄底摸顶）。"""
    print("=" * 78)
    print("【第 2 步】入场对齐（1m K线回看）")
    recs: list[dict] = []
    skipped = 0
    for t in trades:
        rets = lookback_rets(klines[t["market"]], t["openedAt"])
        if rets is None:
            skipped += 1
            continue
        recs.append({"id": t["positionId"], "market": t["market"], "side": t["side"],
                     "lev": t["leverage"], "rets": rets})
    if skipped:
        print(f"  [警告] {skipped} 笔无法对齐 K 线（超出K线覆盖范围）")
    for w in LOOKBACK_WINDOWS:
        print(f"  -- 入场前 {w} 分钟涨跌幅 --")
        print("  " + window_stats(recs, w))
    per_trade_lines(recs)
    return recs


def window_stats(recs: list[dict], window: int) -> str:
    """单个回看窗口：动量对齐率 + 多空各自的中位涨跌幅。"""
    longs = [r["rets"][window] for r in recs if r["side"] == "long"]
    shorts = [r["rets"][window] for r in recs if r["side"] == "short"]
    aligned = sum(1 for r in recs if (r["side"] == "long") == (r["rets"][window] > 0))
    med_long = percentile(sorted(longs), 50) * 1e4 if longs else float("nan")
    med_short = percentile(sorted(shorts), 50) * 1e4 if shorts else float("nan")
    return (f"动量对齐率={aligned}/{len(recs)}={aligned / len(recs):.0%}  "
            f"做多n={len(longs)} 中位前{window}m涨跌={med_long:+.1f}bps  "
            f"做空n={len(shorts)} 中位前{window}m涨跌={med_short:+.1f}bps")


def per_trade_lines(recs: list[dict]) -> None:
    """逐笔打印回看涨跌幅（bps），便于人工核对。"""
    print("  逐笔: id 市场 方向 前1m 前5m 前15m 前60m (bps)")
    for r in recs:
        cells = "  ".join(f"{r['rets'][w] * 1e4:+8.1f}" for w in LOOKBACK_WINDOWS)
        print(f"    {r['id']:>7} {r['market']} {r['side']:<5} {cells}")


def timing_patterns(trades: list[dict[str, Any]]) -> None:
    """入场时刻的小时分布 / 同时持仓数 / 连续开仓间隔。"""
    print("  -- 时间规律 --")
    hour_hist = dict(sorted(Counter(parse_iso(t["openedAt"]).hour for t in trades).items()))
    print(f"  开仓 UTC 小时分布: {hour_hist}")
    overlaps = [concurrent_count(trades, t) for t in trades]
    describe("同时持仓数(开仓时刻)", [float(x) for x in overlaps])
    opens = sorted(trades, key=lambda t: parse_iso(t["openedAt"]))
    gaps = [(parse_iso(b["openedAt"]) - parse_iso(a["openedAt"])).total_seconds()
            for a, b in zip(opens, opens[1:])]
    describe("相邻开仓间隔秒", gaps)
    print(f"  间隔<=60s 的开仓对: {sum(1 for g in gaps if g <= 60)}/{len(gaps)}  "
          f"间隔<=300s: {sum(1 for g in gaps if g <= 300)}/{len(gaps)}")


def concurrent_count(trades: list[dict[str, Any]], target: dict[str, Any]) -> int:
    """target 开仓时刻的并发持仓数（含自身）。"""
    t0 = parse_iso(target["openedAt"])
    return sum(1 for u in trades
               if parse_iso(u["openedAt"]) <= t0 < parse_iso(u["closedAt"]))


# ------------------------------------------------------------ 第 3 步：出场规则
def exit_rules(trades: list[dict[str, Any]], klines: dict[str, Klines]) -> list[dict]:
    """止盈/止损线聚集检查、清算占比、持仓时长、最大浮盈是否够到更高档位。"""
    print("=" * 78)
    print("【第 3 步】出场规则")
    wins, closed_losses, liquidated = split_by_result(trades)
    rets_of = lambda g: [t["pnlUsd"] / t["marginUsd"] for t in g]
    describe("盈利笔收益率", rets_of(wins))
    print(f"  盈利笔收益率排序: {[round(v, 3) for v in sorted(rets_of(wins))]}")
    med_win = percentile(sorted(rets_of(wins)), 50)
    near_med = sum(1 for v in rets_of(wins) if abs(v - med_win) <= 0.15)
    print(f"  聚集中位={med_win:.2f}  ±0.15 内笔数={near_med}/{len(wins)}")
    describe("亏损平仓笔收益率", rets_of(closed_losses))
    print(f"  亏损平仓笔收益率排序: {[round(v, 3) for v in sorted(rets_of(closed_losses))]}")
    exact_bust = sum(1 for t in liquidated if abs(t["pnlUsd"] + t["marginUsd"]) < 0.01)
    print(f"  清算笔 pnl=-margin 精确成立: {exact_bust}/{len(liquidated)}")
    describe("清算笔收益率", rets_of(liquidated))
    enriched = excursion_table(trades, klines)
    excursion_report(enriched)
    return enriched


def excursion_table(trades: list[dict[str, Any]], klines: dict[str, Klines]) -> list[dict]:
    """逐笔计算持有期间 MFE/MAE（按保证金收益率），基于入场后完整分钟线。"""
    enriched: list[dict] = []
    skipped = 0
    for t in trades:
        kl = klines[t["market"]]
        i0, i1 = bar_index(kl, t["openedAt"]), bar_index(kl, t["closedAt"])
        if i0 is None or i1 is None or i1 <= i0:
            skipped += 1
            continue
        seg_h, seg_l = kl.h[i0 + 1:i1 + 1], kl.l[i0 + 1:i1 + 1]
        entry, lev = t["entryPrice"], t["leverage"]
        if t["side"] == "long":
            mfe = (max(seg_h) / entry - 1.0) * lev
            mae = (min(seg_l) / entry - 1.0) * lev
        else:
            mfe = (1.0 - min(seg_l) / entry) * lev
            mae = (1.0 - max(seg_h) / entry) * lev
        enriched.append({**t, "mfe_ret": mfe, "mae_ret": mae,
                         "ret": t["pnlUsd"] / t["marginUsd"]})
    if skipped:
        print(f"  [警告] {skipped} 笔无法计算 MFE/MAE")
    return enriched


def excursion_report(rows: list[dict]) -> None:
    """MFE 汇总：盈利笔是否够到过更高档位；清算笔生前是否有浮盈。"""
    wins = [r for r in rows if r["ret"] > 0]
    losers = [r for r in rows if r["ret"] <= 0]
    describe("盈利笔 实现收益率", [r["ret"] for r in wins])
    describe("盈利笔 持有期最大浮盈收益率(MFE)", [r["mfe_ret"] for r in wins])
    left_on_table = [r for r in wins if r["mfe_ret"] >= r["ret"] + 0.5]
    print(f"  盈利笔中 MFE 超实现 0.5(50%ROI) 以上的: {len(left_on_table)}/{len(wins)}")
    med_mfe = percentile(sorted(r["mfe_ret"] for r in wins), 50)
    med_ret = percentile(sorted(r["ret"] for r in wins), 50)
    print(f"  盈利笔 MFE中位={med_mfe:.2f} vs 实现中位={med_ret:.2f}  "
          f"差={med_mfe - med_ret:+.2f}")
    describe("亏损/清算笔 持有期最大浮盈(MFE)", [r["mfe_ret"] for r in losers])
    had_profit = sum(1 for r in losers if r["mfe_ret"] >= 0.1)
    print(f"  亏损/清算笔中生前浮盈曾>=10%ROI 的: {had_profit}/{len(losers)}")
    liq_rows = [r for r in losers if r["outcome"] == "liquidated"]
    if liq_rows:
        busts = [-(1.0 / r["leverage"] - LIQ_BUFFER) for r in liq_rows]
        describe("清算笔理论爆仓收益率(1/lev-5bps, 负值)", busts)
        hit = sum(1 for r, b in zip(liq_rows, busts) if r["mae_ret"] <= b * 1.3)
        print(f"  清算笔 MAE 触及理论爆仓线(1.3倍容差): {hit}/{len(liq_rows)}")


# ------------------------------------------------------------ 费率公式数值验证
def impact_scale(move: float, market: str) -> float:
    """不对称影响折减系数（盈利保留比例，上限 0.9）。"""
    term1 = 1.0 / (move * RATE_MULTIPLIER)
    term2 = REFERENCE_NOTIONAL / (1e6 * move * POSITION_MULTIPLIER[market])
    return (1.0 - BASE_RATE) / (1.0 + term1 + term2)


def fee_fit(trades: list[dict[str, Any]]) -> None:
    """用逐笔 entry/exit/margin/leverage 反推 pnl/fee 公式，验证平台规则理解。"""
    print("=" * 78)
    print("【附】费率公式数值验证（pnlUsd 与 feeUsd 的可复算性）")
    wins, closed_losses, liquidated = split_by_result(trades)
    err_db, err_raw = [], []
    fee_hits = 0
    for t in wins:
        entry, exitp = t["entryPrice"], t["exitPrice"]
        size = t["marginUsd"] * t["leverage"] / entry
        move = abs(exitp - entry) / entry
        scale = impact_scale(move, t["market"])
        gross_db = (abs(exitp - entry) - entry / DEADBAND_DIVISOR) * size
        gross_raw = abs(exitp - entry) * size
        err_db.append(t["pnlUsd"] / (gross_db * scale) - 1.0)
        err_raw.append(t["pnlUsd"] / (gross_raw * scale) - 1.0)
        if abs(t["feeUsd"] - WIN_FEE_RATE * t["pnlUsd"]) < 0.05:
            fee_hits += 1
    describe("盈利笔 pnl/(扣deadband后毛利*scale)-1 相对残差", err_db)
    describe("盈利笔 pnl/(不扣deadband毛利*scale)-1 相对残差", err_raw)
    print(f"  feeUsd == 2%*pnlUsd 的笔数: {fee_hits}/{len(wins)}")
    loss_err = []
    for t in closed_losses:
        sign = 1.0 if t["side"] == "long" else -1.0
        raw_ret = (t["exitPrice"] - t["entryPrice"]) / t["entryPrice"] * sign
        loss_err.append(t["pnlUsd"] / (raw_ret * t["marginUsd"] * t["leverage"]) - 1.0)
    describe("亏损平仓笔 pnl/(-方向收益)-1 相对残差", loss_err)
    bust_err = [t["pnlUsd"] / -t["marginUsd"] - 1.0 for t in liquidated]
    describe("清算笔 pnl/(-margin)-1 相对残差", bust_err)


def main() -> None:
    """入口：按第 1~3 步顺序执行。"""
    sys.stdout.reconfigure(encoding="utf-8")
    trades: list[dict[str, Any]] = load_json(TRADES_FILE)
    print(f"载入 {len(trades)} 笔成交，时间跨度 "
          f"{min(t['openedAt'] for t in trades)} ~ {max(t['closedAt'] for t in trades)}")
    klines = load_klines()
    for coin, kl in klines.items():
        print(f"K线 {coin}: {len(kl.t)} 根 1m，{datetime.fromtimestamp(kl.t[0] / 1e3, tz=timezone.utc):%Y-%m-%d %H:%M}"
              f" ~ {datetime.fromtimestamp(kl.t[-1] / 1e3, tz=timezone.utc):%Y-%m-%d %H:%M} UTC")
    profile(trades)
    entry_alignment(trades, klines)
    timing_patterns(trades)
    exit_rules(trades, klines)
    fee_fit(trades)


if __name__ == "__main__":
    main()
