# -*- coding: utf-8 -*-
"""papertrade 排行榜第 9 名账户（0x8d3ddfeb…9e8c）画像 / 入场 / 出场分析。

对 104 笔链上成交记录做四类统计：
  1. 画像：杠杆 / 保证金 / 持仓时长 / 频率 / 方向 / 币种 / 胜率 / 清算率
  2. 入场对齐：入场前 5/15/60 分钟涨跌幅 vs 方向（动量 or 回归）
  3. 出场规则：盈利笔收益率聚集度 / 亏损笔止损线 / 清算笔规律 / 持仓时长
  4. 平台费率公式验证（deadband + 不对称折减 + 2% 盈利费）

全部结果打印到 stdout，作为 report_acc9.md 的数据依据。
运行方式（quant/strategy_reverse/ 目录下）：python -I scripts/analysis_acc9.py
"""
from __future__ import annotations

import json
import math
from bisect import bisect_right
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
TRADES_FILE = DATA_DIR / "trades_acc9_0x8d3ddfeb.json"
KLINE_FILES: dict[str, Path] = {
    "BTC": DATA_DIR / "klines_BTC_1m.json",
    "ETH": DATA_DIR / "klines_ETH_1m.json",
}
BJ_TZ = timezone(timedelta(hours=8))  # 北京时间 UTC+8
BPS = 1e4
DEADBAND_BPS = 0.2  # 抖动保护死区 0.2 bps
RATE_MULTIPLIER = 15000.0  # 折减公式 rateMultiplier
REFERENCE_NOTIONAL = 100_000.0  # 折减公式 referenceNotional
POS_MULTIPLIER: dict[str, float] = {"BTC": 814.598, "ETH": 483.979}

Trade = dict[str, Any]
Bar = dict[str, Any]


def load_json(path: Path) -> Any:
    """读取 UTF-8 JSON 文件，失败时抛出带上下文的异常（不吞错）。"""
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"读取 {path} 失败: {exc}") from exc


def parse_iso(text: str) -> datetime:
    """解析 ISO8601 时间字符串（UTC）。"""
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def quantile(values: list[float], q: float) -> float:
    """线性插值分位数，空列表直接报错。"""
    if not values:
        raise ValueError("quantile() 需要非空列表")
    ordered = sorted(values)
    pos = (len(ordered) - 1) * q
    low = int(pos)
    high = min(low + 1, len(ordered) - 1)
    frac = pos - low
    return ordered[low] * (1 - frac) + ordered[high] * frac


def brief(values: list[float], digits: int = 2) -> str:
    """一行输出 min/p10/p25/中位/p75/p90/max。"""
    if not values:
        return "（空）"
    keys = ("min", "p10", "p25", "p50", "p75", "p90", "max")
    qs = (0.0, 0.10, 0.25, 0.50, 0.75, 0.90, 1.0)
    cells = [f"{k}={quantile(values, q):,.{digits}f}" for k, q in zip(keys, qs)]
    return "  ".join(cells)


def mean(values: list[float]) -> float:
    """算术均值，空列表报错。"""
    if not values:
        raise ValueError("mean() 需要非空列表")
    return sum(values) / len(values)


def stdev(values: list[float]) -> float:
    """总体标准差。"""
    mu = mean(values)
    return math.sqrt(sum((v - mu) ** 2 for v in values) / len(values))


def signed_move(trade: Trade) -> float:
    """方向化价格变动（小数）：多头为正代表盈利。"""
    move = (trade["exitPrice"] - trade["entryPrice"]) / trade["entryPrice"]
    return move if trade["side"] == "long" else -move


def hold_seconds(trade: Trade) -> float:
    """持仓秒数。"""
    return (parse_iso(trade["closedAt"]) - parse_iso(trade["openedAt"])).total_seconds()


def notional(trade: Trade) -> float:
    """名义价值 = 保证金 * 杠杆。"""
    return trade["marginUsd"] * trade["leverage"]


def predict_win_pnl(trade: Trade) -> float:
    """按平台文档公式预测一笔盈利平仓的 pnlUsd（未扣 2% 盈利费）。"""
    move = signed_move(trade)
    net_move = abs(move) - DEADBAND_BPS / BPS
    if net_move <= 0:
        return 0.0
    gain0 = notional(trade) * net_move
    term1 = 1.0 / (abs(move) * RATE_MULTIPLIER)
    term2 = REFERENCE_NOTIONAL / (1e6 * abs(move) * POS_MULTIPLIER[trade["market"]])
    scale = 0.9 / (1.0 + term1 + term2)
    return gain0 * scale


def predict_pnl(trade: Trade) -> float:
    """预测任意一笔的 pnlUsd：清算=-保证金，亏损=全额，盈利=折减后。"""
    if trade["outcome"] == "liquidated":
        return -trade["marginUsd"]
    raw = notional(trade) * signed_move(trade)
    if raw <= 0:
        return raw
    return predict_win_pnl(trade)


def group_stats(label: str, trades: list[Trade]) -> None:
    """打印一组交易的方向化波动 bps / 保证金收益率 / 持仓秒。"""
    moves = [signed_move(t) * BPS for t in trades]
    rois = [t["pnlUsd"] / t["marginUsd"] * 100 for t in trades]
    holds = [hold_seconds(t) for t in trades]
    print(f"  [{label}] n={len(trades)}")
    print(f"    方向化波动bps: {brief(moves)}")
    print(f"    保证金收益率%: {brief(rois)}")
    print(f"    持仓秒:      {brief(holds, 0)}")


# ---------------------------------------------------------------- 第 1 步：画像
def analyze_profile(trades: list[Trade]) -> None:
    """基础画像：杠杆、保证金、时长、频率、方向、币种、胜率、每日盈亏。"""
    print("=" * 78)
    print("1. 画像")
    total_net = sum(t["pnlUsd"] - t["feeUsd"] for t in trades)
    wins = [t for t in trades if t["pnlUsd"] > 0]
    closed_losses = [t for t in trades if t["outcome"] == "closed" and t["pnlUsd"] < 0]
    liqs = [t for t in trades if t["outcome"] == "liquidated"]
    print(f"笔数={len(trades)} 净利(扣费)=${total_net:,.0f} 胜率={len(wins)/len(trades):.1%}")
    gross_win = sum(t["pnlUsd"] for t in wins)
    gross_loss = -sum(t["pnlUsd"] for t in closed_losses + liqs)
    avg_win = gross_win / len(wins)
    avg_loss = gross_loss / (len(closed_losses) + len(liqs))
    print(f"盈利笔={len(wins)} 亏损平仓笔={len(closed_losses)} 清算笔={len(liqs)}")
    print(f"毛利=${gross_win:,.0f} 毛损=${gross_loss:,.0f} 盈亏比(均笔)={avg_win/avg_loss:.2f} "
          f"利润因子={gross_win/gross_loss:.2f} 总手续费=${sum(t['feeUsd'] for t in trades):,.0f}")
    print(f"杠杆: {brief([float(t['leverage']) for t in trades], 0)}")
    print(f"杠杆分布: {dict(Counter(t['leverage'] for t in trades).most_common(8))}")
    print(f"保证金$: {brief([float(t['marginUsd']) for t in trades], 0)}")
    print(f"名义价值$M: {brief([notional(t)/1e6 for t in trades], 3)}  (平台单仓上限 $10M)")
    print(f"方向: long={sum(1 for t in trades if t['side']=='long')} "
          f"short={sum(1 for t in trades if t['side']=='short')} "
          f"BTC={sum(1 for t in trades if t['market']=='BTC')} "
          f"ETH={sum(1 for t in trades if t['market']=='ETH')}")
    holds = [hold_seconds(t) for t in trades]
    print(f"持仓秒(全量): {brief(holds, 0)}")
    print(f"持仓秒众数Top8: {Counter(int(s) for s in holds).most_common(8)}")
    print(f"持仓<=120秒占比: {sum(1 for s in holds if s <= 120)/len(holds):.1%}")

    first_open = min(parse_iso(t["openedAt"]) for t in trades)
    last_close = max(parse_iso(t["closedAt"]) for t in trades)
    span_hours = (last_close - first_open).total_seconds() / 3600
    print(f"首笔开仓(UTC)={first_open.isoformat()} 末笔平仓(UTC)={last_close.isoformat()}")
    print(f"总活跃跨度={span_hours:.1f}小时 折合 {len(trades)/span_hours:.2f} 笔/小时")

    day_pnl: dict[str, float] = {}
    day_cnt: Counter[str] = Counter()
    for t in trades:
        key = parse_iso(t["closedAt"]).astimezone(BJ_TZ).date().isoformat()
        day_pnl[key] = day_pnl.get(key, 0.0) + t["pnlUsd"] - t["feeUsd"]
        day_cnt[key] += 1
    print("按北京日期（平仓日）盈亏:")
    for day in sorted(day_pnl):
        print(f"  {day}: ${day_pnl[day]:+,.0f}  ({day_cnt[day]} 笔)")


def analyze_concurrency_and_gaps(trades: list[Trade]) -> None:
    """同时持仓数与相邻开仓间隔、开仓小时分布。"""
    print("-" * 78)
    print("1b. 并发持仓 / 开仓节奏")
    events: list[tuple[datetime, int]] = []
    for t in trades:
        events.append((parse_iso(t["openedAt"]), 1))
        events.append((parse_iso(t["closedAt"]), -1))
    events.sort(key=lambda e: (e[0], e[1]))
    cur = peak = 0
    for _, delta in events:
        cur += delta
        peak = max(peak, cur)
    overlap_cnt = 0
    for t in trades:
        others = [u for u in trades if u is not t]
        if any(parse_iso(u["openedAt"]) < parse_iso(t["closedAt"])
               and parse_iso(u["closedAt"]) > parse_iso(t["openedAt"]) for u in others):
            overlap_cnt += 1
    print(f"最大同时持仓数={peak}  与其他仓位有重叠的交易笔数={overlap_cnt}")
    opens = sorted(parse_iso(t["openedAt"]) for t in trades)
    gaps = [(b - a).total_seconds() for a, b in zip(opens, opens[1:])]
    print(f"相邻开仓间隔秒: {brief(gaps, 0)}")
    print(f"间隔<=10分钟占比: {sum(1 for g in gaps if g <= 600)/len(gaps):.1%}  "
          f"间隔<=60秒: {sum(1 for g in gaps if g <= 60)/len(gaps):.1%}")
    bj_hours = Counter(parse_iso(t["openedAt"]).astimezone(BJ_TZ).hour for t in trades)
    utc_hours = Counter(parse_iso(t["openedAt"]).hour for t in trades)
    print(f"开仓小时分布(北京时间): {dict(sorted(bj_hours.items()))}")
    print(f"开仓小时分布(UTC):      {dict(sorted(utc_hours.items()))}")


# ---------------------------------------------------------------- 第 2 步：入场对齐
def build_kline_index() -> dict[str, tuple[list[int], list[Bar]]]:
    """按币种构建 (时间戳列表, K线列表) 索引，时间戳升序。"""
    index: dict[str, tuple[list[int], list[Bar]]] = {}
    for market, path in KLINE_FILES.items():
        bars: list[Bar] = load_json(path)
        bars.sort(key=lambda b: b["t"])
        index[market] = ([int(b["t"]) for b in bars], bars)
    return index


def make_past_ret(bars: list[Bar], idx: int, entry_px: float) -> Callable[[int], float]:
    """构造「入场价相对 idx 根之前收盘价」的收益函数。"""
    def past_ret(lag: int) -> float:
        base = float(bars[idx - lag]["c"])
        return (entry_px - base) / base
    return past_ret


def collect_entry_rows(trades: list[Trade]) -> list[dict[str, float]]:
    """逐笔计算入场前动量、入场后延续、成交价与K线偏差。"""
    index = build_kline_index()
    rows: list[dict[str, float]] = []
    for t in trades:
        times, bars = index[t["market"]]
        open_ms = int(parse_iso(t["openedAt"]).timestamp() * 1000)
        idx = bisect_right(times, open_ms) - 1
        if idx < 60:
            raise RuntimeError(f"交易 {t['positionId']} 缺少足够历史K线")
        entry_px = float(t["entryPrice"])
        past_ret = make_past_ret(bars, idx, entry_px)
        bar_close = float(bars[idx]["c"])
        bar_mid = (float(bars[idx]["h"]) + float(bars[idx]["l"])) / 2
        rows.append({
            "dir": 1.0 if t["side"] == "long" else -1.0,
            "r5": past_ret(5),
            "r15": past_ret(15),
            "r60": past_ret(60),
            "fwd": (bar_close - entry_px) / entry_px,   # 入场价到当根收盘的延续
            "dev": (entry_px - bar_mid) / bar_mid * BPS,  # 成交价与K线中价偏差
        })
    return rows


def entry_alignment(trades: list[Trade]) -> None:
    """入场前 5/15/60 分钟涨跌幅 vs 方向：动量还是回归。"""
    print("=" * 78)
    print("2. 入场对齐（aligned=方向 x 收益，>0 表示入场方向与近期走势同向=动量）")
    rows = collect_entry_rows(trades)
    for field, name in (("r5", "入场前5分钟"), ("r15", "入场前15分钟"), ("r60", "入场前60分钟")):
        raw = [r[field] * BPS for r in rows]
        aligned = [r["dir"] * r[field] * BPS for r in rows]
        hit = sum(1 for a in aligned if a > 0)
        print(f"{name}收益bps: {brief(raw)}")
        print(f"  顺方向占比(动量倾向)={hit/len(aligned):.1%}  顺方向均值={mean(aligned):+.3f}bps")
    fwd = [r["fwd"] * BPS for r in rows]
    print(f"入场价→当根收盘 延续bps: {brief(fwd)}")
    longs = [r for r, t in zip(rows, trades) if t["side"] == "long"]
    shorts = [r for r, t in zip(rows, trades) if t["side"] == "short"]
    for label, grp in (("做多笔", longs), ("做空笔", shorts)):
        vals = [g["r5"] * BPS for g in grp]
        up = sum(1 for v in vals if v > 0)
        style = "追涨/杀跌(动量)" if up / len(vals) > 0.5 else "抄底/摸顶(回归)"
        print(f"{label}(n={len(grp)}) 前5分钟bps: {brief(vals)}  上涨占比={up/len(vals):.1%} → {style}")
    win_rows = [r for r, t in zip(rows, trades) if t["pnlUsd"] > 0]
    loss_rows = [r for r, t in zip(rows, trades) if t["pnlUsd"] <= 0]
    for label, grp in (("盈利笔", win_rows), ("亏损/清算笔", loss_rows)):
        r5 = [g["r5"] * BPS for g in grp]
        r15 = [g["r15"] * BPS for g in grp]
        r60 = [g["r60"] * BPS for g in grp]
        print(f"{label}(n={len(grp)}) 前5/15/60分钟bps均值 = "
              f"{mean(r5):+.2f} / {mean(r15):+.2f} / {mean(r60):+.2f}")
    dev = [r["dev"] for r in rows]
    print(f"入场价相对当根K线中价偏差bps: {brief(dev)}")


# ---------------------------------------------------------------- 第 3 步：出场规则
def print_bps_histogram(label: str, values: list[float]) -> None:
    """按 0.5bps 桶打印直方图。"""
    buckets: Counter[int] = Counter(int(v / 0.5) for v in values)
    print(f"{label} 0.5bps桶直方图:")
    for key in sorted(buckets):
        print(f"  [{key*0.5:+.1f},{key*0.5+0.5:+.1f}): {'#' * buckets[key]} {buckets[key]}")


def analyze_exits(trades: list[Trade]) -> None:
    """出场规则：盈利笔聚集度、亏损笔止损线、清算规律、持仓时长。"""
    print("=" * 78)
    print("3. 出场规则")
    wins = [t for t in trades if t["pnlUsd"] > 0]
    closed_losses = [t for t in trades if t["outcome"] == "closed" and t["pnlUsd"] < 0]
    liqs = [t for t in trades if t["outcome"] == "liquidated"]
    group_stats("盈利平仓", wins)
    group_stats("亏损平仓", closed_losses)
    group_stats("清算", liqs)
    print("-" * 78)
    win_bps = [signed_move(t) * BPS for t in wins]
    print(f"盈利笔波动bps: 均值={mean(win_bps):.3f} 标准差={stdev(win_bps):.3f} "
          f"变异系数={stdev(win_bps)/mean(win_bps):.2f}")
    print_bps_histogram("盈利笔", win_bps)
    loss_bps = [signed_move(t) * BPS for t in closed_losses]
    print(f"亏损平仓笔波动bps: {brief(loss_bps)}  均值={mean(loss_bps):.3f} 标准差={stdev(loss_bps):.3f}")
    print_bps_histogram("亏损平仓笔", loss_bps)
    for t in liqs:
        lev_thresh = (1.0 / t["leverage"] - 0.0005) * BPS
        print(f"清算 positionId={t['positionId']} {t['market']} {t['side']} lev={t['leverage']} "
              f"move={signed_move(t)*BPS:.3f}bps 理论清算线≈-{lev_thresh:.2f}bps "
              f"hold={hold_seconds(t):.0f}s margin=${t['marginUsd']:,.0f}")
    if liq_bps := [signed_move(t) * BPS for t in liqs]:
        print(f"清算笔实际波动bps均值={mean(liq_bps):.3f}（1000x 理论≈-5.2bps）")
    slow = [t for t in trades if hold_seconds(t) > 120]
    fast = [t for t in trades if hold_seconds(t) <= 120]
    print(f"持仓>120秒共{len(slow)}笔 平均波动bps={mean([signed_move(t)*BPS for t in slow]):+.2f}；"
          f"<=120秒共{len(fast)}笔 平均={mean([signed_move(t)*BPS for t in fast]):+.2f}")
    holds = [hold_seconds(t) for t in trades]
    print(f"持仓秒在[60,90]区间占比: {sum(1 for s in holds if 60 <= s <= 90)/len(holds):.1%}；"
          f"[45,120]区间占比: {sum(1 for s in holds if 45 <= s <= 120)/len(holds):.1%}")


# ---------------------------------------------------------------- 第 4 步：公式验证
def verify_pnl_formula(trades: list[Trade]) -> None:
    """用文档公式重算每笔 pnlUsd/feeUsd，报告拟合误差。"""
    print("=" * 78)
    print("4. 平台费率公式验证（pnlUsd=折减后盈利(未扣2%盈利费), feeUsd=2%盈利费）")
    errs: list[float] = []
    fee_errs: list[float] = []
    worst_err = 0.0
    worst_id = ""
    for t in trades:
        err = predict_pnl(t) - t["pnlUsd"]
        errs.append(err)
        if abs(err) > abs(worst_err):
            worst_err, worst_id = err, str(t["positionId"])
        if t["pnlUsd"] > 0:
            fee_errs.append(0.02 * t["pnlUsd"] - t["feeUsd"])
    print(f"pnl 预测误差$: 均值={mean(errs):+.4f} 最大绝对值={max(abs(e) for e in errs):.4f} "
          f"(最大误差笔 positionId={worst_id})")
    if fee_errs:
        print(f"fee 预测误差(2%规则)$: 最大绝对值={max(abs(e) for e in fee_errs):.6f}")
    win_pred_ratio = [predict_win_pnl(t) / t["pnlUsd"] for t in trades
                      if t["pnlUsd"] > 0 and t["outcome"] == "closed"]
    print(f"盈利笔 预测/实际 比值: {brief(win_pred_ratio, 4)}")


def main() -> None:
    """入口：加载数据并按四步法依次输出统计。"""
    trades: list[Trade] = load_json(TRADES_FILE)
    if not trades:
        raise RuntimeError("成交记录为空，请检查数据文件")
    trades.sort(key=lambda t: parse_iso(t["openedAt"]))
    analyze_profile(trades)
    analyze_concurrency_and_gaps(trades)
    entry_alignment(trades)
    analyze_exits(trades)
    verify_pnl_formula(trades)


if __name__ == "__main__":
    main()
