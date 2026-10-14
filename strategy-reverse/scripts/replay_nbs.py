# -*- coding: utf-8 -*-
"""NBS 策略反推·第 4 步：候选规则 + 同时段 1m K 线重放验证。

候选（依据 analysis_nbs*.py 的画像/对齐/出场证据）：
  C1 趋势跟随：60 分钟动量 <=-0.2% 做空 / >=+0.2% 做多（对准 21:35 做空、01:36 做多两波赢单）。
  C2 抄底接飞刀：15 分钟急跌 <=-0.15% 做多（对准 20:00~21:35 反复抄底被清算的亏损流）。
两者都用账户典型参数：杠杆 876x、名义 $5M；时间止损 90 分钟；清算 = 反向偏离 1/lev-5bps。
运行：python -I replay_nbs.py
"""
from __future__ import annotations

import json
import math
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
TRADES_FILE = DATA_DIR / "trades_NBS_3.json"
KLINE_FILES: dict[str, Path] = {
    "BTC": DATA_DIR / "klines_BTC_1m.json",
    "ETH": DATA_DIR / "klines_ETH_1m.json",
}
MIN_MS = 60_000
BASE_RATE = 0.10
RATE_MULTIPLIER = 15000.0
REFERENCE_NOTIONAL = 100_000.0
POSITION_MULTIPLIER: dict[str, float] = {"BTC": 814.598, "ETH": 483.979}
WIN_FEE_RATE = 0.02
DEADBAND_DIVISOR = 50_000.0
LIQ_BUFFER = 0.0005


@dataclass
class Candidate:
    """候选策略参数。"""
    name: str
    rule: str              # trend60 / dipbuy15
    threshold: float       # 触发阈值（价格涨跌幅，正数）
    hold_minutes: int      # 时间止损/止盈（分钟）
    leverage: float
    notional_usd: float
    side: str | None = None  # None=双向


@dataclass
class SimTrade:
    """模拟成交记录。"""
    market: str
    side: str
    entry_ms: int
    exit_ms: int
    entry_price: float
    exit_price: float
    outcome: str           # closed / liquidated
    margin: float
    pnl: float
    fee: float


class Klines:
    """单币种 1m K 线。"""

    def __init__(self, coin: str, rows: list[dict[str, Any]]) -> None:
        self.coin: str = coin
        self.t: list[int] = [int(r["t"]) for r in rows]
        self.h = [float(r["h"]) for r in rows]
        self.l = [float(r["l"]) for r in rows]
        self.c = [float(r["c"]) for r in rows]
        self.index: dict[int, int] = {ts: i for i, ts in enumerate(self.t)}


def load_json(path: Path) -> Any:
    """读取 JSON，失败抛异常。"""
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def parse_iso(s: str) -> datetime:
    """ISO -> datetime(UTC)。"""
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def percentile(sorted_values: list[float], q: float) -> float:
    """线性插值分位数。"""
    pos = (len(sorted_values) - 1) * q / 100.0
    lo, hi = math.floor(pos), math.ceil(pos)
    if lo == hi:
        return sorted_values[int(pos)]
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo)


def impact_scale(move: float, market: str) -> float:
    """不对称影响折减系数（盈利保留比例，上限 0.9）。"""
    term1 = 1.0 / (move * RATE_MULTIPLIER)
    term2 = REFERENCE_NOTIONAL / (1e6 * move * POSITION_MULTIPLIER[market])
    return (1.0 - BASE_RATE) / (1.0 + term1 + term2)


def close_winning(market: str, side: str, entry: float, exit_price: float,
                  margin: float, lev: float) -> tuple[float, float]:
    """盈利平仓：deadband -> 折减 -> 2% 费。返回 (pnl, fee)。"""
    sign = 1.0 if side == "long" else -1.0
    diff = (exit_price - entry) * sign
    move = abs(diff) / entry
    size = margin * lev / entry
    gross = (abs(diff) - entry / DEADBAND_DIVISOR) * size
    if gross <= 0.0:
        return 0.0, 0.0
    net = gross * impact_scale(move, market)
    return net, WIN_FEE_RATE * net


def close_losing(side: str, entry: float, exit_price: float,
                 margin: float, lev: float) -> float:
    """亏损平仓（时间止损触发）：无额外费用。"""
    sign = 1.0 if side == "long" else -1.0
    return (exit_price - entry) * sign * margin * lev / entry


def is_busted(side: str, entry: float, lev: float, bar_high: float, bar_low: float) -> bool:
    """清算判定：反向偏离超过 1/杠杆 - 5bps。"""
    limit = 1.0 / lev - LIQ_BUFFER
    if side == "long":
        return (entry - bar_low) / entry > limit
    return (bar_high - entry) / entry > limit


def signal_of(cand: Candidate, kl: Klines, i: int) -> str | None:
    """bar i 收盘时评估入场信号，返回 long/short/None。"""
    if cand.rule == "trend60":
        ret = kl.c[i] / kl.c[i - 60] - 1.0
        if ret <= -cand.threshold:
            return "short"
        if ret >= cand.threshold:
            return "long"
        return None
    if cand.rule == "dipbuy15":
        ret = kl.c[i] / kl.c[i - 15] - 1.0
        return "long" if ret <= -cand.threshold else None
    if cand.rule == "trend60pull":
        ret60 = kl.c[i] / kl.c[i - 60] - 1.0
        ret5 = kl.c[i] / kl.c[i - 5] - 1.0
        pull = 0.0001  # 要求至少 1bp 的逆势回调，改善入场价
        if ret60 <= -cand.threshold and ret5 >= pull:
            return "short"
        if ret60 >= cand.threshold and ret5 <= -pull:
            return "long"
        return None
    raise ValueError(f"未知规则: {cand.rule}")


def advance_position(cand: Candidate, kl: Klines, trades: list[SimTrade],
                     pos: tuple[int, str], i: int, margin: float) -> tuple[int, str] | None:
    """推进一个持仓：先查盘中清算，再查收盘时间止损。"""
    entry_i, side = pos
    entry = kl.c[entry_i]
    if i > entry_i and is_busted(side, entry, cand.leverage, kl.h[i], kl.l[i]):
        limit = 1.0 / cand.leverage - LIQ_BUFFER
        bust = entry * (1.0 - limit) if side == "long" else entry * (1.0 + limit)
        trades.append(SimTrade(kl.coin, side, kl.t[entry_i], kl.t[i], entry, bust,
                               "liquidated", margin, -margin, 0.0))
        return None
    if i - entry_i >= cand.hold_minutes:
        exit_price = kl.c[i]
        raw = close_losing(side, entry, exit_price, margin, cand.leverage)
        if raw > 0.0:
            pnl, fee = close_winning(kl.coin, side, entry, exit_price, margin, cand.leverage)
        else:
            pnl, fee = raw, 0.0
        trades.append(SimTrade(kl.coin, side, kl.t[entry_i], kl.t[i], entry, exit_price,
                               "closed", margin, pnl, fee))
        return None
    return pos


def run_market(cand: Candidate, kl: Klines, start_ms: int, end_ms: int) -> list[SimTrade]:
    """单市场重放：每市场同时最多 1 个仓位，信号触发按当根 close 成交。"""
    trades: list[SimTrade] = []
    margin = cand.notional_usd / cand.leverage
    i0 = next((i for i, ts in enumerate(kl.t) if ts >= start_ms), None)
    if i0 is None:
        return trades
    open_pos: tuple[int, str] | None = None
    for i in range(i0, len(kl.t)):
        if kl.t[i] > end_ms:
            break
        if open_pos is None:
            sig = signal_of(cand, kl, i)
            if sig is not None and (cand.side is None or sig == cand.side):
                open_pos = (i, sig)
        else:
            open_pos = advance_position(cand, kl, trades, open_pos, i, margin)
    if open_pos is not None:
        force_close(cand, kl, trades, open_pos, margin, end_ms)
    return trades


def force_close(cand: Candidate, kl: Klines, trades: list[SimTrade],
                pos: tuple[int, str], margin: float, end_ms: int) -> None:
    """观测窗口结束强平（与真实账户的观测窗口对齐）。"""
    entry_i, side = pos
    exit_i = min(entry_i + cand.hold_minutes, len(kl.c) - 1)
    entry = kl.c[entry_i]
    raw = close_losing(side, entry, kl.c[exit_i], margin, cand.leverage)
    if raw > 0.0:
        pnl, fee = close_winning(kl.coin, side, entry, kl.c[exit_i], margin, cand.leverage)
    else:
        pnl, fee = raw, 0.0
    trades.append(SimTrade(kl.coin, side, kl.t[entry_i], min(kl.t[exit_i], end_ms),
                           entry, kl.c[exit_i], "closed", margin, pnl, fee))


def run_candidate(cand: Candidate, klines: dict[str, Klines],
                  start_ms: int, end_ms: int) -> list[SimTrade]:
    """全市场重放一个候选。"""
    out: list[SimTrade] = []
    for kl in klines.values():
        out.extend(run_market(cand, kl, start_ms, end_ms))
    out.sort(key=lambda t: t.entry_ms)
    return out


def cluster_real_entries(real: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """同市场同分钟同方向的拆单合并为逻辑入场簇。"""
    groups: dict[tuple[str, int, str], dict[str, Any]] = {}
    for t in real:
        ms = int(parse_iso(t["openedAt"]).timestamp() * 1000) // MIN_MS * MIN_MS
        key = (t["market"], ms, t["side"])
        g = groups.setdefault(key, {"market": t["market"], "ms": ms,
                                    "side": t["side"], "net": 0.0, "n": 0})
        g["net"] += t["pnlUsd"] - t["feeUsd"]
        g["n"] += 1
    return list(groups.values())


def match_pairs(sim: list[SimTrade], clusters: list[dict[str, Any]],
                tol_min: int = 10) -> list[tuple[float, float]]:
    """按 同市场 & 入场时刻差<=tol 配对（真实净PnL, 模拟净PnL）。"""
    pairs: list[tuple[float, float]] = []
    for g in clusters:
        best: SimTrade | None = None
        for s in sim:
            if s.market == g["market"] and abs(s.entry_ms - g["ms"]) <= tol_min * MIN_MS:
                if best is None or abs(s.entry_ms - g["ms"]) < abs(best.entry_ms - g["ms"]):
                    best = s
        if best is not None:
            pairs.append((g["net"], best.pnl - best.fee))
    return pairs


def pearson(pairs: list[tuple[float, float]]) -> float:
    """皮尔逊相关系数。"""
    n = len(pairs)
    if n < 2:
        return float("nan")
    xs = [p[0] for p in pairs]
    ys = [p[1] for p in pairs]
    mx, my = sum(xs) / n, sum(ys) / n
    cov = sum((x - mx) * (y - my) for x, y in pairs)
    vx = sum((x - mx) ** 2 for x in xs)
    vy = sum((y - my) ** 2 for y in ys)
    if vx <= 0.0 or vy <= 0.0:
        return float("nan")
    return cov / math.sqrt(vx * vy)


def sim_stats(sim: list[SimTrade]) -> dict[str, Any]:
    """模拟绩效汇总。"""
    n = len(sim)
    wins = [t for t in sim if t.pnl > 0]
    liq = [t for t in sim if t.outcome == "liquidated"]
    win_rets = sorted(t.pnl / t.margin for t in wins)
    return {
        "n": n, "wins": len(wins), "liq": len(liq),
        "total_net": sum(t.pnl - t.fee for t in sim),
        "win_rate": len(wins) / n if n else float("nan"),
        "liq_rate": len(liq) / n if n else float("nan"),
        "med_win_ret": percentile(win_rets, 50) if win_rets else float("nan"),
        "max_win": max((t.pnl for t in sim), default=0.0),
    }


def real_stats(real: list[dict[str, Any]]) -> dict[str, Any]:
    """真实账户基准汇总（净 PnL = pnlUsd - feeUsd）。"""
    wins = [t for t in real if t["pnlUsd"] > 0]
    liq = [t for t in real if t["outcome"] == "liquidated"]
    win_rets = sorted(t["pnlUsd"] / t["marginUsd"] for t in wins)
    durs = sorted((parse_iso(t["closedAt"]) - parse_iso(t["openedAt"])).total_seconds()
                  for t in real)
    return {
        "n": len(real), "wins": len(wins), "liq": len(liq),
        "total_net": sum(t["pnlUsd"] - t["feeUsd"] for t in real),
        "win_rate": len(wins) / len(real), "liq_rate": len(liq) / len(real),
        "med_win_ret": percentile(win_rets, 50),
        "max_win": max(t["pnlUsd"] for t in real),
        "med_dur": percentile(durs, 50),
    }


def audit_real_entries(real: list[dict[str, Any]], klines: dict[str, Klines],
                       c1: Candidate, c2: Candidate) -> None:
    """在真实入场簇时刻回看动量值，并标注两候选是否同向触发。"""
    print("-" * 78)
    print("【信号审计】真实入场簇时刻的动量与候选信号")
    print("  时间(UTC)        市场 方向   簇内笔数  ret60bps  ret15bps  C1信号  C2信号")
    for g in sorted(cluster_real_entries(real), key=lambda x: x["ms"]):
        kl = klines[g["market"]]
        i = kl.index.get(g["ms"])
        if i is None or i < 60:
            continue
        ret60 = (kl.c[i] / kl.c[i - 60] - 1.0) * 1e4
        ret15 = (kl.c[i] / kl.c[i - 15] - 1.0) * 1e4
        s1 = signal_of(c1, kl, i)
        s2 = signal_of(c2, kl, i)
        f1 = "Y" if s1 == g["side"] else ("反" if s1 else "-")
        f2 = "Y" if s2 == g["side"] else ("反" if s2 else "-")
        ts = datetime.fromtimestamp(g["ms"] / 1e3, tz=timezone.utc).strftime("%m-%d %H:%M")
        print(f"  {ts}      {g['market']} {g['side']:<5}   {g['n']:>2}    "
              f"{ret60:+8.1f}  {ret15:+8.1f}     {f1:^3}    {f2:^3}")


def print_row(label: str, st: dict[str, Any]) -> None:
    """打印对比表一行。"""
    print(f"  {label:<14} n={st['n']:>3}  胜率={st['win_rate']:>5.0%}  "
          f"清算率={st['liq_rate']:>5.0%}  净PnL={st['total_net']:>+12.0f}$  "
          f"盈利笔中位收益={st['med_win_ret']:>+7.0%}  最大单笔盈={st['max_win']:>+10.0f}$")


def print_grid(klines: dict[str, Klines], start_ms: int, end_ms: int) -> None:
    """阈值/持仓时长敏感性网格，检验规则是否依赖精调参数。"""
    print("-" * 78)
    print("【敏感性网格】净PnL$ / 笔数 / 胜率 / 清算率")
    for rule, side, ths in (("trend60", None, (0.001, 0.002, 0.003)),
                            ("trend60pull", None, (0.001, 0.002, 0.003)),
                            ("dipbuy15", "long", (0.0005, 0.001, 0.0015, 0.002))):
        for th in ths:
            for hold in (60, 90, 240):
                cand = Candidate(rule, rule, th, hold, 876.0, 5_000_000.0, side)
                st = sim_stats(run_candidate(cand, klines, start_ms, end_ms))
                print(f"  {rule:<9} th={th:.4f} hold={hold:>3}min -> "
                      f"{st['total_net']:>+11.0f}$  n={st['n']:>3}  "
                      f"胜率={st['win_rate']:>4.0%}  清算率={st['liq_rate']:>4.0%}")


def main() -> None:
    """入口：基准 -> 重放 -> 信号审计 -> 对比 -> 敏感性。"""
    sys.stdout.reconfigure(encoding="utf-8")
    real: list[dict[str, Any]] = load_json(TRADES_FILE)
    klines = {coin: Klines(coin, load_json(path)) for coin, path in KLINE_FILES.items()}
    start_ms = min(int(parse_iso(t["openedAt"]).timestamp() * 1000) // MIN_MS * MIN_MS
                   for t in real)
    end_ms = max(int(parse_iso(t["closedAt"]).timestamp() * 1000) // MIN_MS * MIN_MS
                 for t in real)
    print(f"重放窗口: {datetime.fromtimestamp(start_ms/1e3, tz=timezone.utc):%m-%d %H:%M} ~ "
          f"{datetime.fromtimestamp(end_ms/1e3, tz=timezone.utc):%m-%d %H:%M} UTC (真实账户活跃窗口)")
    c1 = Candidate("C1_趋势跟随", "trend60", 0.002, 90, 876.0, 5_000_000.0, None)
    c2 = Candidate("C2_抄底接飞刀", "dipbuy15", 0.0015, 90, 876.0, 5_000_000.0, "long")
    c3 = Candidate("C3_趋势+回调入场", "trend60pull", 0.002, 90, 876.0, 5_000_000.0, None)
    audit_real_entries(real, klines, c1, c2)
    print("=" * 78)
    print("【重放对比】杠杆876x 名义$5M 时间止损90min 清算=1/lev-5bps")
    print_row("真实NBS(笔)", real_stats(real))
    clusters = cluster_real_entries(real)
    real_cluster_stats = {**real_stats(real), "n": len(clusters),
                          "win_rate": sum(1 for g in clusters if g["net"] > 0) / len(clusters),
                          "med_win_ret": float("nan")}
    print_row("真实NBS(簇)", real_cluster_stats)
    for cand in (c1, c2, c3):
        sim = run_candidate(cand, klines, start_ms, end_ms)
        st = sim_stats(sim)
        print_row(cand.name, st)
        pairs = match_pairs(sim, clusters)
        sign_agree = sum(1 for a, b in pairs if (a > 0) == (b > 0)) / len(pairs) if pairs else float("nan")
        print(f"    配对簇数={len(pairs)}/{len(clusters)}  逐笔净PnL皮尔逊r={pearson(pairs):+.3f}  "
              f"符号一致率={sign_agree:.0%}")
    print_grid(klines, start_ms, end_ms)


if __name__ == "__main__":
    main()
