# -*- coding: utf-8 -*-
"""账户 0x8d3ddfeb…9e8c 深度分析：公式修正 + 逐笔时间线 + 适应性对比。

内容：
  1. 修正折减公式（scale 项用扣除 deadband 后的 net_move）并重新验证
  2. 按杠杆分组（1000x vs 低杠杆）的保证金/名义/出场特征
  3. 亏损平仓 17 笔明细：是否存在固定止损线
  4. 逐笔时间线（北京时间）+ 累计净利曲线
  5. 北京 10-12 / 10-13 / 10-14 凌晨三段对比（频率/方向/杠杆/币种/胜率）
  6. 入场微观状态：入场前5分钟振幅 vs 全时段基线（是否专挑波动放大时出手）
  7. 重叠仓位方向：同向叠加 or 对冲

运行方式（quant/strategy_reverse/ 目录下）：python -I scripts/analysis_acc9_deep.py
"""
from __future__ import annotations

import json
from bisect import bisect_right
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import correlation
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
TRADES_FILE = DATA_DIR / "trades_acc9_0x8d3ddfeb.json"
KLINE_FILES: dict[str, Path] = {
    "BTC": DATA_DIR / "klines_BTC_1m.json",
    "ETH": DATA_DIR / "klines_ETH_1m.json",
}
BJ_TZ = timezone(timedelta(hours=8))
BPS = 1e4
DEADBAND = 0.2 / BPS
RATE_MULT = 15000.0
REF_NOTIONAL = 100_000.0
POS_MULT: dict[str, float] = {"BTC": 814.598, "ETH": 483.979}

Trade = dict[str, Any]


def load_json(path: Path) -> Any:
    """读取 UTF-8 JSON，失败抛异常。"""
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"读取 {path} 失败: {exc}") from exc


def parse_iso(text: str) -> datetime:
    """解析 ISO8601 UTC 时间。"""
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def quantile(values: list[float], q: float) -> float:
    """线性插值分位数。"""
    ordered = sorted(values)
    pos = (len(ordered) - 1) * q
    low = int(pos)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] * (1 - (pos - low)) + ordered[high] * (pos - low)


def brief(values: list[float], digits: int = 2) -> str:
    """一行输出主要分位数。"""
    if not values:
        return "（空）"
    keys = ("min", "p10", "p25", "p50", "p75", "p90", "max")
    qs = (0.0, 0.10, 0.25, 0.50, 0.75, 0.90, 1.0)
    return "  ".join(f"{k}={quantile(values, q):,.{digits}f}" for k, q in zip(keys, qs))


def mean(values: list[float]) -> float:
    """均值。"""
    return sum(values) / len(values)


def signed_move(trade: Trade) -> float:
    """方向化价格变动：多头为正代表盈利。"""
    move = (trade["exitPrice"] - trade["entryPrice"]) / trade["entryPrice"]
    return move if trade["side"] == "long" else -move


def net_move(trade: Trade) -> float:
    """扣除 0.2bps deadband 后的价格变动幅度（非负）。"""
    return max(0.0, abs(signed_move(trade)) - DEADBAND)


def predict_win_pnl_v2(trade: Trade) -> float:
    """修正后的盈利笔 pnl 预测：scale 公式中的 move 全部使用 net_move。"""
    move_frac = net_move(trade)
    if move_frac <= 0:
        return 0.0
    gain0 = trade["marginUsd"] * trade["leverage"] * move_frac
    term1 = 1.0 / (move_frac * RATE_MULT)
    term2 = REF_NOTIONAL / (1e6 * move_frac * POS_MULT[trade["market"]])
    return gain0 * 0.9 / (1.0 + term1 + term2)


def predict_pnl_v2(trade: Trade) -> float:
    """全类型 pnl 预测（清算/亏损/盈利）。"""
    if trade["outcome"] == "liquidated":
        return -trade["marginUsd"]
    raw = trade["marginUsd"] * trade["leverage"] * signed_move(trade)
    if raw <= 0:
        return raw
    return predict_win_pnl_v2(trade)


def verify_formula_v2(trades: list[Trade]) -> None:
    """用修正公式重验 pnl/fee 拟合度。"""
    print("=" * 78)
    print("0. 修正公式验证（scale 项用 net_move = |move| - 0.2bps）")
    errs = [predict_pnl_v2(t) - t["pnlUsd"] for t in trades]
    ratios = [predict_win_pnl_v2(t) / t["pnlUsd"] for t in trades
              if t["pnlUsd"] > 0 and t["outcome"] == "closed"]
    fee_err = max(abs(0.02 * t["pnlUsd"] - t["feeUsd"]) for t in trades if t["pnlUsd"] > 0)
    print(f"pnl 误差$: 均值={mean(errs):+.4f} 最大绝对={max(abs(e) for e in errs):.4f}")
    print(f"盈利笔 预测/实际: {brief(ratios, 5)}")
    print(f"fee 2%规则最大误差$={fee_err:.6f}")


def leverage_groups(trades: list[Trade]) -> None:
    """按杠杆分组对比：1000x vs 低杠杆组的仓位特征与成绩。"""
    print("=" * 78)
    print("1. 杠杆分组（低杠杆组的清算缓冲更宽：1/lev - 5bps）")
    hi = [t for t in trades if t["leverage"] == 1000]
    lo = [t for t in trades if t["leverage"] < 1000]
    for label, grp in (("1000x", hi), ("低杠杆(<1000x)", lo)):
        margins = [float(t["marginUsd"]) for t in grp]
        nots = [t["marginUsd"] * t["leverage"] / 1e6 for t in grp]
        wins = sum(1 for t in grp if t["pnlUsd"] > 0)
        net = sum(t["pnlUsd"] - t["feeUsd"] for t in grp)
        liq = sum(1 for t in grp if t["outcome"] == "liquidated")
        print(f"[{label}] n={len(grp)} 胜率={wins/len(grp):.1%} 清算={liq} 净利=${net:+,.0f}")
        print(f"   保证金$: {brief(margins, 0)}")
        print(f"   名义$M: {brief(nots, 3)}")
        print(f"   出场波动bps: {brief([signed_move(t)*BPS for t in grp])}")
        print(f"   持仓秒: {brief([ (parse_iso(t['closedAt'])-parse_iso(t['openedAt'])).total_seconds() for t in grp], 0)}")
    print("名义价值聚类（M$，四舍五入到0.1）Top10:",
          Counter(round(t["marginUsd"] * t["leverage"] / 1e5) / 10 for t in trades).most_common(10))


def loss_detail(trades: list[Trade]) -> None:
    """亏损平仓笔明细：检验是否存在固定止损线。"""
    print("=" * 78)
    print("2. 亏损平仓 17 笔明细（北京时间）")
    losses = [t for t in trades if t["outcome"] == "closed" and t["pnlUsd"] < 0]
    for t in sorted(losses, key=lambda x: x["openedAt"]):
        opent = parse_iso(t["openedAt"]).astimezone(BJ_TZ).strftime("%m-%d %H:%M:%S")
        roi = t["pnlUsd"] / t["marginUsd"] * 100
        lev_adjusted = signed_move(t) * BPS * t["leverage"] / 1000
        print(f"  {opent} {t['market']:3s} {t['side']:5s} lev={t['leverage']:4d} "
              f"margin=${t['marginUsd']:>6,.0f} move={signed_move(t)*BPS:+7.2f}bps "
              f"折算1000x当量={lev_adjusted:+7.2f} 保证金ROI={roi:+7.2f}% "
              f"hold={(parse_iso(t['closedAt'])-parse_iso(t['openedAt'])).total_seconds():>3.0f}s")
    rois = [t["pnlUsd"] / t["marginUsd"] for t in losses]
    print(f"亏损笔保证金ROI: {brief([r*100 for r in rois])}%")
    print("→ 若存在固定止损线，折算1000x当量bps应聚集在同一水平")


def timeline(trades: list[Trade]) -> None:
    """逐笔时间线与累计净利。"""
    print("=" * 78)
    print("3. 逐笔时间线（北京时间，净利=已扣手续费）")
    cum = 0.0
    for t in sorted(trades, key=lambda x: x["openedAt"]):
        opent = parse_iso(t["openedAt"]).astimezone(BJ_TZ)
        net = t["pnlUsd"] - t["feeUsd"]
        cum += net
        flag = "LIQ" if t["outcome"] == "liquidated" else ("WIN" if t["pnlUsd"] > 0 else "LOSS")
        print(f"  {opent.strftime('%m-%d %H:%M:%S')} {t['market']:3s} {t['side']:5s} "
              f"lev={t['leverage']:4d} m=${t['marginUsd']:>6,.0f} {flag:4s} "
              f"{signed_move(t)*BPS:+7.2f}bps net=${net:+9,.0f} cum=${cum:+10,.0f}")


def phase_compare(trades: list[Trade]) -> None:
    """北京 10-12 / 10-13 白天 vs 10-14 凌晨三段对比（适应性分析）。"""
    print("=" * 78)
    print("4. 阶段对比（按北京时间平仓日 + 10-14 凌晨单独切分）")
    phases: dict[str, list[Trade]] = {"10-12": [], "10-13白天": [], "10-14凌晨": []}
    for t in trades:
        bj = parse_iso(t["closedAt"]).astimezone(BJ_TZ)
        if bj.date().isoformat() == "2026-10-12":
            phases["10-12"].append(t)
        elif bj.date().isoformat() == "2026-10-13":
            phases["10-13白天"].append(t)
        else:
            phases["10-14凌晨"].append(t)
    for label, grp in phases.items():
        if not grp:
            print(f"[{label}] 无交易")
            continue
        wins = sum(1 for t in grp if t["pnlUsd"] > 0)
        net = sum(t["pnlUsd"] - t["feeUsd"] for t in grp)
        span = (max(parse_iso(t["closedAt"]) for t in grp)
                - min(parse_iso(t["openedAt"]) for t in grp)).total_seconds() / 3600
        longs = sum(1 for t in grp if t["side"] == "long")
        eth = sum(1 for t in grp if t["market"] == "ETH")
        lev1000 = sum(1 for t in grp if t["leverage"] == 1000)
        liq = sum(1 for t in grp if t["outcome"] == "liquidated")
        print(f"[{label}] n={len(grp)} 时段={span:.1f}h 频率={len(grp)/span:.2f}笔/h "
              f"胜率={wins/len(grp):.0%} 净利=${net:+,.0f} 均笔净利=${net/len(grp):+,.0f}")
        print(f"    long占比={longs/len(grp):.0%} ETH占比={eth/len(grp):.0%} "
              f"1000x占比={lev1000/len(grp):.0%} 清算={liq}")
        print(f"    保证金$: {brief([float(t['marginUsd']) for t in grp], 0)}")
        print(f"    出场bps: {brief([signed_move(t)*BPS for t in grp])}")
    grp14 = phases["10-14凌晨"]
    print("10-14凌晨逐笔:")
    for t in grp14:
        opent = parse_iso(t["openedAt"]).astimezone(BJ_TZ).strftime("%H:%M:%S")
        print(f"  {opent} {t['market']} {t['side']} lev={t['leverage']} m=${t['marginUsd']:,.0f} "
              f"{signed_move(t)*BPS:+.2f}bps net=${t['pnlUsd']-t['feeUsd']:+,.0f}")


def volatility_timing(trades: list[Trade]) -> None:
    """入场前5分钟振幅 vs 全时段基线：是否专挑波动放大时出手。"""
    print("=" * 78)
    print("5. 入场时机的波动状态（前5分钟高低振幅 bps）")
    entry_amps: list[float] = []
    for t in trades:
        bars = load_json(KLINE_FILES[t["market"]])
        bars.sort(key=lambda b: b["t"])
        times = [int(b["t"]) for b in bars]
        open_ms = int(parse_iso(t["openedAt"]).timestamp() * 1000)
        idx = bisect_right(times, open_ms) - 1
        window = bars[idx - 5:idx]
        hi = max(float(b["h"]) for b in window)
        lo = min(float(b["l"]) for b in window)
        mid = (hi + lo) / 2
        entry_amps.append((hi - lo) / mid * BPS)
    # 基线：ETH 全时段所有连续5分钟窗口的振幅（ETH 占 101/104 笔）
    eth_bars = load_json(KLINE_FILES["ETH"])
    base_amps: list[float] = []
    for i in range(5, len(eth_bars)):
        window = eth_bars[i - 5:i]
        hi = max(float(b["h"]) for b in window)
        lo = min(float(b["l"]) for b in window)
        mid = (hi + lo) / 2
        base_amps.append((hi - lo) / mid * BPS)
    print(f"入场前5分钟振幅bps: {brief(entry_amps)}  均值={mean(entry_amps):.2f} 中位={quantile(entry_amps, 0.5):.2f}")
    print(f"ETH全时段基线振幅bps: 均值={mean(base_amps):.2f} 中位={quantile(base_amps, 0.5):.2f} "
          f"p75={quantile(base_amps, 0.75):.2f} p90={quantile(base_amps, 0.90):.2f}")
    above = sum(1 for a in entry_amps if a > quantile(base_amps, 0.75))
    print(f"入场时刻处于基线p75以上的比例: {above/len(entry_amps):.1%}（随机应为25%）")


def overlap_direction(trades: list[Trade]) -> None:
    """重叠仓位方向：同向叠加 or 对冲。"""
    print("=" * 78)
    print("6. 重叠仓位方向分析")
    same = diff = 0
    for t in trades:
        for u in trades:
            if u is t:
                continue
            if (parse_iso(u["openedAt"]) < parse_iso(t["closedAt"])
                    and parse_iso(u["closedAt"]) > parse_iso(t["openedAt"])
                    and parse_iso(u["openedAt"]) >= parse_iso(t["openedAt"])):
                if u["side"] == t["side"]:
                    same += 1
                else:
                    diff += 1
    print(f"重叠对（按后开仓计）：同向={same} 反向={diff} → "
          f"{'同向叠加为主' if same > diff else '对冲为主'}")
    # 同一根K线内连续开仓（间隔<=60秒）的方向关系
    ordered = sorted(trades, key=lambda x: x["openedAt"])
    seq_same = seq_flip = 0
    for prev, cur in zip(ordered, ordered[1:]):
        gap = (parse_iso(cur["openedAt"]) - parse_iso(prev["openedAt"])).total_seconds()
        if gap <= 90:
            if prev["side"] == cur["side"]:
                seq_same += 1
            else:
                seq_flip += 1
    print(f"间隔<=90秒的相邻开仓：同向={seq_same} 反手={seq_flip}")


def run_stats(trades: list[Trade]) -> None:
    """连续盈亏 run 长度分布。"""
    print("=" * 78)
    print("7. 连续盈亏 run")
    ordered = sorted(trades, key=lambda x: x["openedAt"])
    results = ["W" if t["pnlUsd"] > 0 else "L" for t in ordered]
    runs: list[str] = []
    cur = results[0]
    for r in results[1:]:
        if r == cur[-1]:
            cur += r
        else:
            runs.append(cur)
            cur = r
    runs.append(cur)
    win_runs = [len(r) for r in runs if r[0] == "W"]
    loss_runs = [len(r) for r in runs if r[0] == "L"]
    print(f"最长连胜={max(win_runs)} 连胜run分布={Counter(win_runs).most_common()}")
    print(f"最长连亏={max(loss_runs)} 连亏run分布={Counter(loss_runs).most_common()}")


def main() -> None:
    """入口。"""
    trades: list[Trade] = load_json(TRADES_FILE)
    trades.sort(key=lambda t: parse_iso(t["openedAt"]))
    verify_formula_v2(trades)
    leverage_groups(trades)
    loss_detail(trades)
    timeline(trades)
    phase_compare(trades)
    volatility_timing(trades)
    overlap_direction(trades)
    run_stats(trades)


if __name__ == "__main__":
    main()
