# -*- coding: utf-8 -*-
"""papertrade 排行第 6（0x99460c6b44fd9d93528b3b6e3365793acb40bb46）画像分析。

三步：画像（含按天分层）→ 入场对齐 → 出场规则；另附费率公式残差验证。
结果打印到 stdout，并落盘 reports/acc6_stats.json 供重放脚本复用。
运行：python -I -X utf8 scripts/analysis_acc6.py
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

# ---- 路径常量（避免散落硬编码） ----
BASE_DIR = Path(__file__).resolve().parent.parent
TRADES_PATH = BASE_DIR / "data" / "trades_acc6_0x99460c6b.json"
KLINE_PATHS: dict[str, Path] = {
    "BTC": BASE_DIR / "data" / "klines_BTC_1m.json",
    "ETH": BASE_DIR / "data" / "klines_ETH_1m.json",
}
STATS_OUT_PATH = BASE_DIR / "reports" / "acc6_stats.json"
BEIJING_TZ = timezone(timedelta(hours=8))

# papertrade 盈利平仓折减参数（上线值，BTC/ETH 仅 positionMultiplier 不同）
RATE_MULTIPLIER = 15000.0
REFERENCE_NOTIONAL = 100_000.0
POSITION_MULTIPLIER = {"BTC": 814.598, "ETH": 483.979}
DEADBAND_PRICE_FRACTION = 1.0 / 50_000.0  # 0.2 bps 对应的价格比例

# 入场动量回看窗口（分钟）
MOMENTUM_WINDOWS_MIN = (5, 15, 60)


@dataclass
class Kline:
    """1 分钟 K 线最小字段集。"""

    ts_ms: int
    close: float


def load_json(path: Path) -> Any:
    """读取 UTF-8 JSON，失败显式报错，不吞异常。"""
    try:
        with path.open(encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"[FATAL] 读取 {path} 失败: {exc}") from exc


def parse_iso(text: str) -> datetime:
    """ISO 字符串（UTC）→ aware datetime。"""
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def percentile(sorted_values: list[float], q: float) -> float:
    """线性插值分位数；输入必须已升序排序，q ∈ [0,1]。"""
    if not sorted_values:
        return float("nan")
    pos = q * (len(sorted_values) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(sorted_values) - 1)
    frac = pos - lo
    return sorted_values[lo] * (1 - frac) + sorted_values[hi] * frac


def fmt_stats(values: list[float]) -> str:
    """一行输出 n/mean/P25/P50/P75/P90/P95，供画像复用。"""
    if not values:
        return "n=0"
    ordered = sorted(values)
    parts = [f"P{int(q*100)}={percentile(ordered, q):.4g}" for q in (0.25, 0.5, 0.75, 0.9, 0.95)]
    return f"n={len(values)} mean={sum(values)/len(values):.4g} " + " ".join(parts)


def enrich_trades(raw_trades: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """补派生字段：持仓秒、保证金收益率、名义价值、带符号价格变动、时间对象。"""
    enriched: list[dict[str, Any]] = []
    for item in raw_trades:
        trade = dict(item)
        opened = parse_iso(trade["openedAt"])
        closed = parse_iso(trade["closedAt"])
        trade["openedDt"] = opened
        trade["closedDt"] = closed
        trade["holdSec"] = (closed - opened).total_seconds()
        trade["retOnMargin"] = trade["pnlUsd"] / trade["marginUsd"]
        trade["notional"] = trade["marginUsd"] * trade["leverage"]
        signed = (trade["exitPrice"] - trade["entryPrice"]) / trade["entryPrice"]
        trade["moveSigned"] = signed if trade["side"] == "long" else -signed
        enriched.append(trade)
    enriched.sort(key=lambda t: t["openedDt"])
    return enriched


def theoretical_win_pnl(trade: dict[str, Any]) -> float:
    """平台盈利平仓模型：减 deadband → 乘不对称折减 scale（2% 费单列在 feeUsd）。"""
    move = abs(trade["moveSigned"])
    deadband_usd = trade["notional"] * DEADBAND_PRICE_FRACTION
    gain_usd = abs(trade["notional"] * trade["moveSigned"]) - deadband_usd
    if gain_usd <= 0:
        return 0.0
    scale = (1 - 0.1) / (
        1
        + 1 / (move * RATE_MULTIPLIER)
        + REFERENCE_NOTIONAL / (1e6 * move * POSITION_MULTIPLIER[trade["market"]])
    )
    return gain_usd * scale


def fee_model_check(trades: list[dict[str, Any]]) -> None:
    """验证 pnlUsd/feeUsd 与平台公式吻合度——重放建模的前提。"""
    wins = [t for t in trades if t["pnlUsd"] > 0]
    rel_errs = [theoretical_win_pnl(t) / t["pnlUsd"] - 1 for t in wins]
    fee_ratios = [t["feeUsd"] / t["pnlUsd"] for t in wins]
    losses = [t for t in trades if t["pnlUsd"] < 0 and t["outcome"] == "closed"]
    loss_errs = [t["notional"] * t["moveSigned"] / t["pnlUsd"] - 1 for t in losses]
    liq_ratio = [t["pnlUsd"] / t["marginUsd"] for t in trades if t["outcome"] == "liquidated"]
    print("\n===== 0. 费率口径验证 =====")
    print(f"盈利笔 公式pnl/记录pnl-1: {fmt_stats(rel_errs)}")
    print(f"盈利笔 feeUsd/pnlUsd: {fmt_stats(fee_ratios)}  (期望约 0.02)")
    print(f"亏损笔 名义pnl/记录pnl-1: {fmt_stats(loss_errs)}  (期望 0)")
    print(f"清算笔 pnl/margin: {fmt_stats(liq_ratio)}  (期望 -1)")


def profile_group(label: str, trades: list[dict[str, Any]]) -> dict[str, Any]:
    """单组画像：笔数/盈亏/胜率/清算率/杠杆/保证金/时长/方向/币种。"""
    total_pnl = sum(t["pnlUsd"] for t in trades)
    wins = [t for t in trades if t["pnlUsd"] > 0]
    losses = [t for t in trades if t["pnlUsd"] < 0]
    liqs = [t for t in trades if t["outcome"] == "liquidated"]
    gross_win = sum(t["pnlUsd"] for t in wins)
    gross_loss = sum(t["pnlUsd"] for t in losses)
    lev_sorted = sorted(t["leverage"] for t in trades)
    margin_sorted = sorted(t["marginUsd"] for t in trades)
    hold_sorted = sorted(t["holdSec"] for t in trades)
    return {
        "label": label,
        "n": len(trades),
        "pnlUsd": round(total_pnl, 2),
        "winN": len(wins),
        "lossN": len(losses),
        "winRate": round(len(wins) / len(trades), 3) if trades else None,
        "liqN": len(liqs),
        "liqRate": round(len(liqs) / len(trades), 3) if trades else None,
        "grossWin": round(gross_win, 0),
        "grossLoss": round(gross_loss, 0),
        "profitFactor": round(gross_win / -gross_loss, 2) if gross_loss else None,
        "medLev": percentile(lev_sorted, 0.5) if trades else None,
        "medMargin": round(percentile(margin_sorted, 0.5), 0) if trades else None,
        "medHoldSec": round(percentile(hold_sorted, 0.5), 0) if trades else None,
        "longN": sum(1 for t in trades if t["side"] == "long"),
        "ethN": sum(1 for t in trades if t["market"] == "ETH"),
    }


def print_stat_row(stat: dict[str, Any]) -> None:
    """画像行的人读格式。"""
    print(
        "{label:<12} n={n:<4} pnl={pnlUsd:>10.0f} 胜/负={winN}/{lossN} 胜率={winRate} "
        "清算{liqN}({liqRate}) PF={profitFactor} 杠杆med={medLev} 保证金med={medMargin} "
        "持仓med={medHoldSec}s 多空={longN}/{n} ETH={ethN}/{n}".format(**stat)
    )


def day_key_utc(trade: dict[str, Any]) -> str:
    return trade["openedDt"].strftime("%m-%d")


def day_key_beijing(trade: dict[str, Any]) -> str:
    return trade["openedDt"].astimezone(BEIJING_TZ).strftime("%m-%d")


def profile(trades: list[dict[str, Any]]) -> None:
    """总画像 + UTC 按天分层 + 北京时间按天分层 + 收益率明细。"""
    print("\n===== 1. 画像 =====")
    print_stat_row(profile_group("全部", trades))
    for key_fn, title in ((day_key_utc, "UTC 日"), (day_key_beijing, "北京时间日")):
        print(f"--- 按{title}分层 ---")
        groups: dict[str, list[dict[str, Any]]] = {}
        for trade in trades:
            groups.setdefault(key_fn(trade), []).append(trade)
        for day in sorted(groups):
            print_stat_row(profile_group(day, groups[day]))
    wins = [t for t in trades if t["pnlUsd"] > 0]
    losses = [t for t in trades if t["pnlUsd"] < 0 and t["outcome"] == "closed"]
    liqs = [t for t in trades if t["outcome"] == "liquidated"]
    print("--- 派生分布 ---")
    print("盈利笔收益率:", fmt_stats([t["retOnMargin"] for t in wins]))
    print("亏损笔收益率:", fmt_stats([t["retOnMargin"] for t in losses]))
    print("盈利笔持秒:", fmt_stats([t["holdSec"] for t in wins]))
    print("亏损笔持秒:", fmt_stats([t["holdSec"] for t in losses]))
    print("清算笔持秒:", fmt_stats([t["holdSec"] for t in liqs]))
    print("盈利笔名义价值:", fmt_stats([t["notional"] for t in wins]))
    print("杠杆分布 Top8:", dict(Counter(t["leverage"] for t in trades).most_common(8)))
    print("保证金分布 Top8:", dict(Counter(t["marginUsd"] for t in trades).most_common(8)))
    print("入场后按 PnL 排序的盈利大单(>+$5k)：")
    big_win = sorted((t for t in wins if t["pnlUsd"] > 5000), key=lambda x: -x["pnlUsd"])
    for t in big_win:
        print(
            f"  {t['openedAt']} {t['market']} {t['side']} lev={t['leverage']} "
            f"margin={t['marginUsd']} ret={t['retOnMargin']:.3f} hold={t['holdSec']:.0f}s "
            f"pnl={t['pnlUsd']:.0f}"
        )


def load_klines() -> dict[str, list[Kline]]:
    """加载两币种 1 分钟 K 线并按时间排序。"""
    klines: dict[str, list[Kline]] = {}
    for market, path in KLINE_PATHS.items():
        raw = load_json(path)
        rows = [Kline(ts_ms=int(r["t"]), close=float(r["c"])) for r in raw]
        rows.sort(key=lambda k: k.ts_ms)
        klines[market] = rows
    return klines


def bisect_kline(kline_list: list[Kline], ts_ms: int) -> int | None:
    """返回 ts_ms 所在（或其后第一根）K 线下标；越界返回 None。"""
    lo, hi = 0, len(kline_list)
    while lo < hi:
        mid = (lo + hi) // 2
        if kline_list[mid].ts_ms < ts_ms:
            lo = mid + 1
        else:
            hi = mid
    return lo if lo < len(kline_list) else None


def momentum_before(opened: datetime, kline_list: list[Kline], window_min: int) -> float | None:
    """入场前 window_min 分钟 close→close 涨跌幅（只用已收盘的根）。"""
    ts_ms = int(opened.timestamp() * 1000)
    idx = bisect_kline(kline_list, ts_ms)
    if idx is None or idx - window_min < 0:
        return None
    base = kline_list[idx - window_min].close
    if base <= 0:
        return None
    return kline_list[idx - 1].close / base - 1


def entry_alignment(trades: list[dict[str, Any]], klines: dict[str, list[Kline]]) -> dict[str, Any]:
    """入场前 5/15/60 分钟动量与方向一致率：动量跟随 or 均值回归。"""
    print("\n===== 2. 入场对齐 =====")
    result: dict[str, Any] = {}
    for window in MOMENTUM_WINDOWS_MIN:
        aligned = mean_rev = skipped = 0
        for trade in trades:
            ret = momentum_before(trade["openedDt"], klines[trade["market"]], window)
            if ret is None or abs(ret) < 1e-9:
                skipped += 1
                continue
            if (ret > 0) == (trade["side"] == "long"):
                aligned += 1
            else:
                mean_rev += 1
        total = aligned + mean_rev
        print(
            f"前{window:>3}min 动量一致={aligned} 逆向(均值回归)={mean_rev} "
            f"一致率={aligned/total:.3f} 跳过={skipped}"
        )
        result[f"w{window}"] = {"aligned": aligned, "meanRev": mean_rev}
    # 方向与前 15 分钟收益大小的联合分布（衡量"逆向开单的触发幅度"）
    pairs: list[tuple[float, int]] = []
    for trade in trades:
        ret = momentum_before(trade["openedDt"], klines[trade["market"]], 15)
        if ret is not None:
            direction = 1 if trade["side"] == "long" else -1
            pairs.append((ret, direction))
    ups = [r for r, d in pairs if r > 0]
    downs = [r for r, d in pairs if r < 0]
    short_after_up = sum(1 for r, d in pairs if r > 0 and d < 0)
    long_after_down = sum(1 for r, d in pairs if r < 0 and d > 0)
    print(
        f"前15min上涨 {len(ups)} 次其中做空 {short_after_up} 次"
        f"（涨幅中位 {percentile(sorted(ups), 0.5)*100:.3f}%，P75 {percentile(sorted(ups), 0.75)*100:.3f}%）"
        f"；下跌 {len(downs)} 次其中做多 {long_after_down} 次"
        f"（跌幅中位 {percentile(sorted(downs), 0.5)*100:.3f}%）"
    )
    hour_ct = Counter(trade["openedDt"].hour for trade in trades)
    bj_hour_ct = Counter(trade["openedDt"].astimezone(BEIJING_TZ).hour for trade in trades)
    print("UTC 小时分布:", dict(sorted(hour_ct.items())))
    print("北京时间小时分布:", dict(sorted(bj_hour_ct.items())))
    result["utcHours"] = dict(sorted(hour_ct.items()))
    return result


def concurrency_and_gaps(trades: list[dict[str, Any]]) -> dict[str, Any]:
    """同时持仓数分布、相邻开仓间隔、会话切分。"""
    print("\n===== 2b. 并发与节奏 =====")
    concurrencies = [
        float(sum(1 for o in trades if o["openedDt"] <= t["openedDt"] < o["closedDt"]))
        for t in trades
    ]
    print("开仓瞬间同时持仓数:", fmt_stats(concurrencies))
    gaps = [
        (trades[i]["openedDt"] - trades[i - 1]["openedDt"]).total_seconds()
        for i in range(1, len(trades))
    ]
    print("相邻开仓间隔(秒):", fmt_stats([float(g) for g in gaps]))
    burst = sum(1 for g in gaps if 0 <= g <= 60)
    print(f"间隔<=60s 连发占比: {burst}/{len(gaps)} = {burst/len(gaps):.3f}")
    # 间隔 > 30 分钟视为新会话（"一波"）
    sessions: list[list[dict[str, Any]]] = [[trades[0]]]
    for trade in trades[1:]:
        gap = (trade["openedDt"] - sessions[-1][-1]["openedDt"]).total_seconds()
        if gap > 1800:
            sessions.append([trade])
        else:
            sessions[-1].append(trade)
    session_pnls = [round(sum(t["pnlUsd"] for t in s), 0) for s in sessions]
    print(f"会话数(间隔>30min 切分): {len(sessions)}")
    print("每会话(笔数, PnL):", [(len(s), p) for s, p in zip(sessions, session_pnls)])
    return {"sessionCount": len(sessions), "sessionPnls": session_pnls}


def hist_buckets(values: list[float], step: float) -> dict[str, int]:
    """按固定步长分桶计数（5% 桶），键为百分数字符串。"""
    buckets: dict[str, int] = {}
    for value in values:
        key = f"{round(value/step)*step:.0%}"
        buckets[key] = buckets.get(key, 0) + 1
    return dict(sorted(buckets.items(), key=lambda kv: float(kv[0][:-1])))


def exit_analysis(trades: list[dict[str, Any]]) -> dict[str, Any]:
    """出场规则：盈利/亏损收益率分布聚集度、清算占比、持仓时长。"""
    print("\n===== 3. 出场规则 =====")
    win_rets = sorted(t["retOnMargin"] for t in trades if t["pnlUsd"] > 0)
    loss_rets = sorted(
        t["retOnMargin"] for t in trades if t["pnlUsd"] < 0 and t["outcome"] == "closed"
    )
    print("盈利笔收益率升序:", [round(v, 4) for v in win_rets])
    print("亏损笔收益率升序:", [round(v, 4) for v in loss_rets])
    print("盈利笔收益率直方(5%桶):", hist_buckets(win_rets, 0.05))
    print("亏损笔收益率直方(5%桶):", hist_buckets(loss_rets, 0.05))
    liqs = [t for t in trades if t["outcome"] == "liquidated"]
    print(f"清算 {len(liqs)} 笔占 {len(liqs)/len(trades):.1%}; 清算笔持秒:",
          fmt_stats([t["holdSec"] for t in liqs]))
    win_hold = sorted(t["holdSec"] for t in trades if t["pnlUsd"] > 0)
    loss_hold = sorted(
        t["holdSec"] for t in trades if t["pnlUsd"] < 0 and t["outcome"] == "closed"
    )
    print(f"持仓中位: 盈利 {percentile(win_hold,0.5):.0f}s vs 手动亏损 {percentile(loss_hold,0.5):.0f}s")
    # 价格变动幅度（bps）而非收益率：同杠杆下更可比
    win_move_bps = sorted(abs(t["moveSigned"]) * 10000 for t in trades if t["pnlUsd"] > 0)
    print("盈利笔 |价格变动| bps:", fmt_stats(win_move_bps),
          "直方(2bps桶):", {k: v for k, v in hist_buckets([v/2/100 for v in win_move_bps], 1).items()})
    return {
        "winRetSorted": [round(v, 4) for v in win_rets],
        "lossRetSorted": [round(v, 4) for v in loss_rets],
    }


def main() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, OSError) as exc:
        raise SystemExit(f"[FATAL] stdout 重配置失败: {exc}") from exc
    raw_trades = load_json(TRADES_PATH)
    trades = enrich_trades(raw_trades)
    print(f"交易笔数: {len(trades)}; 时间 {trades[0]['openedAt']} → {trades[-1]['closedAt']}")
    print(f"总 PnL: {sum(t['pnlUsd'] for t in trades):.2f} USD; 总 fee: {sum(t['feeUsd'] for t in trades):.2f}")
    fee_model_check(trades)
    profile(trades)
    klines = load_klines()
    entry_stats = entry_alignment(trades, klines)
    conc_stats = concurrency_and_gaps(trades)
    exit_stats = exit_analysis(trades)
    summary = {
        "n": len(trades),
        "totalPnl": round(sum(t["pnlUsd"] for t in trades), 2),
        "entry": entry_stats,
        "concurrency": conc_stats,
        "exit": exit_stats,
    }
    try:
        STATS_OUT_PATH.write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"\n统计摘要已写入 {STATS_OUT_PATH}")
    except OSError as exc:
        raise SystemExit(f"[FATAL] 写入 {STATS_OUT_PATH} 失败: {exc}") from exc


if __name__ == "__main__":
    main()
