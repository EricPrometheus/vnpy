# -*- coding: utf-8 -*-
"""NBS 账户深挖：方向条件胜率、仓位构造、入场触发、burst 解剖、市场背景。

为 replay_nbs.py 的候选规则选择提供依据。运行：python -I analysis_nbs2.py
"""
from __future__ import annotations

import json
import math
import sys
from collections import Counter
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


class Klines:
    """单币种 1m K 线序列。"""

    def __init__(self, coin: str, rows: list[dict[str, Any]]) -> None:
        self.coin: str = coin
        self.t: list[int] = [int(r["t"]) for r in rows]
        self.o = [float(r["o"]) for r in rows]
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


def ret_before(kl: Klines, iso_ts: str, minutes: int) -> float | None:
    """入场前 minutes 分钟涨跌幅（相对上一根完整K线）。"""
    i = kl.index.get(int(parse_iso(iso_ts).timestamp() * 1000) // MIN_MS * MIN_MS)
    if i is None or i < minutes:
        return None
    return kl.c[i - 1] / kl.c[i - 1 - minutes] - 1.0


def market_context(klines: dict[str, Klines], trades: list[dict[str, Any]]) -> None:
    """活动窗口内 BTC/ETH 走势背景。"""
    print("=" * 78)
    print("【市场背景】")
    t0 = min(parse_iso(t["openedAt"]) for t in trades)
    t1 = max(parse_iso(t["closedAt"]) for t in trades)
    print(f"  账户活跃窗口: {t0:%m-%d %H:%M} ~ {t1:%m-%d %H:%M} UTC")
    for coin, kl in klines.items():
        w0 = int(t0.timestamp() * 1000) // MIN_MS * MIN_MS
        w1 = int(t1.timestamp() * 1000) // MIN_MS * MIN_MS
        i0, i1 = kl.index[w0], kl.index[w1]
        chg = (kl.c[i1] / kl.c[i0] - 1.0) * 100
        seg_low = min(kl.l[i0:i1 + 1])
        seg_high = max(kl.h[i0:i1 + 1])
        print(f"  {coin}: {kl.c[i0]:.1f} -> {kl.c[i1]:.1f}  区间涨跌={chg:+.2f}%  "
              f"区间低/高={seg_low:.1f}/{seg_high:.1f}")
        # 每 4 小时分段涨跌，看趋势结构
        marks = []
        cur = w0
        while cur + 240 * MIN_MS <= w1:
            nxt = cur + 240 * MIN_MS
            marks.append(f"{datetime.fromtimestamp(cur/1e3, tz=timezone.utc):%d日%H时}→"
                         f"{(kl.c[kl.index[nxt]]/kl.c[kl.index[cur]]-1)*100:+.2f}%")
            cur = nxt
        print(f"    4小时分段: {'  '.join(marks)}")


def side_pnl(trades: list[dict[str, Any]]) -> None:
    """多空分组的盈亏/胜率/清算率。"""
    print("=" * 78)
    print("【多空分组】")
    for side in ("long", "short"):
        g = [t for t in trades if t["side"] == side]
        wins = [t for t in g if t["pnlUsd"] > 0]
        liq = [t for t in g if t["outcome"] == "liquidated"]
        pnl = sum(t["pnlUsd"] for t in g)
        print(f"  {side:<5} n={len(g)}  胜率={len(wins)/len(g):.0%}  清算率={len(liq)/len(g):.0%}  "
              f"总PnL={pnl:+.0f}$  盈利笔PnL合计={sum(t['pnlUsd'] for t in wins):+.0f}$")
    for coin in ("BTC", "ETH"):
        g = [t for t in trades if t["market"] == coin]
        pnl = sum(t["pnlUsd"] for t in g)
        wins = [t for t in g if t["pnlUsd"] > 0]
        print(f"  {coin} n={len(g)}  总PnL={pnl:+.0f}$  胜率={len(wins)/len(g):.0%}")


def position_construction(trades: list[dict[str, Any]]) -> None:
    """名义仓位是否取整数 / 杠杆与保证金的关系。"""
    print("=" * 78)
    print("【仓位构造】")
    notionals = [t["marginUsd"] * t["leverage"] for t in trades]
    round_2m5 = [v / 2_500_000 for v in notionals]
    near_round = sum(1 for x in round_2m5 if abs(x - round(x)) < 0.01)
    print(f"  名义仓位为 $2.5M 整数倍的: {near_round}/{len(notionals)}")
    vals = Counter(round(v / 2_500_000) * 2.5 for v in notionals)
    print(f"  名义仓位分布($M): {dict(sorted(vals.items()))}")
    lev_1000 = sum(1 for t in trades if t["leverage"] == 1000)
    print(f"  杠杆恰好=1000(平台上限): {lev_1000}/{len(trades)}")
    margins_round = sum(1 for t in trades if abs(t["marginUsd"] / 100 - round(t["marginUsd"] / 100)) < 0.005)
    print(f"  保证金为 $100 整数倍的: {margins_round}/{len(trades)}")


def top_trades(trades: list[dict[str, Any]]) -> None:
    """盈利前 8 名与清算样本明细。"""
    print("=" * 78)
    print("【盈利前 8 名】")
    top = sorted(trades, key=lambda t: -t["pnlUsd"])[:8]
    for t in top:
        dur = (parse_iso(t["closedAt"]) - parse_iso(t["openedAt"])).total_seconds() / 60
        ret = t["pnlUsd"] / t["marginUsd"]
        print(f"  #{t['positionId']} {t['market']} {t['side']:<5} lev={t['leverage']:>4} "
              f"margin={t['marginUsd']:>8.0f} ret={ret:+7.1%} pnl={t['pnlUsd']:+9.0f}$ "
              f"{dur:6.0f}min  开仓 {t['openedAt'][:16]}")
    print("【全部清算笔(压缩视图)】")
    liq = [t for t in trades if t["outcome"] == "liquidated"]
    for t in sorted(liq, key=lambda x: x["openedAt"]):
        dur = (parse_iso(t["closedAt"]) - parse_iso(t["openedAt"])).total_seconds()
        print(f"  #{t['positionId']} {t['market']} {t['side']:<5} lev={t['leverage']:>4} "
              f"margin={t['marginUsd']:>8.0f} {dur:7.0f}s  开仓 {t['openedAt'][:16]}")


def burst_anatomy(trades: list[dict[str, Any]]) -> None:
    """21:00 UTC 大爆发的逐笔解剖。"""
    print("=" * 78)
    print("【burst 解剖】10-12 20:00~23:00 UTC 的全部交易")
    for t in sorted(trades, key=lambda x: x["openedAt"]):
        if not (t["openedAt"][5:16] >= "10-12T20" and t["openedAt"][5:16] < "10-12T23"):
            continue
        dur = (parse_iso(t["closedAt"]) - parse_iso(t["openedAt"])).total_seconds()
        ret = t["pnlUsd"] / t["marginUsd"]
        print(f"  开仓{t['openedAt'][11:19]} 平仓{t['closedAt'][11:19]} {t['market']} "
              f"{t['side']:<5} lev={t['leverage']:>4} margin={t['marginUsd']:>7.0f} "
              f"ret={ret:+7.1%} pnl={t['pnlUsd']:+9.0f}$  {t['outcome']}")


def entry_trigger(trades: list[dict[str, Any]], klines: dict[str, Klines]) -> None:
    """入场时刻的波动是否显著大于常态（事件驱动 vs 随机时机）。"""
    print("=" * 78)
    print("【入场触发检查】")
    entries = []
    for t in trades:
        r5 = ret_before(klines[t["market"]], t["openedAt"], 5)
        r1 = ret_before(klines[t["market"]], t["openedAt"], 1)
        if r5 is not None and r1 is not None:
            entries.append({"abs5": abs(r5), "abs1": abs(r1), "r5": r5,
                            "side": t["side"], "ret": t["pnlUsd"] / t["marginUsd"]})
    for key, label in (("abs1", "|前1m涨跌|"), ("abs5", "|前5m涨跌|")):
        vals = sorted(e[key] for e in entries)
        med = percentile(vals, 50) * 1e4
        print(f"  入场时{label}中位={med:.1f}bps")
    # 与全时段常态分布对比：入场时刻 |ret5| 处于全体分钟的第几百分位
    for coin, kl in klines.items():
        all_abs5 = sorted(abs(kl.c[i] / kl.c[i - 5] - 1.0) for i in range(5, len(kl.c)))
        pos = [percentile(all_abs5, 0) for _ in ()]
        ranks = []
        for t in trades:
            if t["market"] != coin:
                continue
            r5 = ret_before(kl, t["openedAt"], 5)
            if r5 is None:
                continue
            rank = sum(1 for v in all_abs5 if v < abs(r5)) / len(all_abs5)
            ranks.append(rank)
        if ranks:
            sr = sorted(ranks)
            print(f"  {coin}: 入场时刻 |ret5| 在全体分钟中的百分位 "
                  f"中位={percentile(sr, 50):.0%} p75={percentile(sr, 75):.0%}")
    # 条件胜率：按前 5m 涨跌方向 x 幅度分桶
    print("  条件胜率(按前5m涨跌分桶, 含全部53笔):")
    buckets = ((float("-inf"), -5e-4, "<-5bps"), (-5e-4, 0.0, "-5~0bps"),
               (0.0, 5e-4, "0~+5bps"), (5e-4, float("inf"), ">+5bps"))
    for lo, hi, label in buckets:
        g = [e for e in entries if lo <= e["r5"] < hi]
        if not g:
            continue
        wins = sum(1 for e in g if e["ret"] > 0)
        longs = sum(1 for e in g if e["side"] == "long")
        print(f"    前5m {label:<8} n={len(g)}  其中做多={longs}  胜率={wins/len(g):.0%}  "
              f"平均收益率={sum(e['ret'] for e in g)/len(g):+.1%}")


def main() -> None:
    """入口。"""
    sys.stdout.reconfigure(encoding="utf-8")
    trades: list[dict[str, Any]] = load_json(TRADES_FILE)
    klines = {coin: Klines(coin, load_json(path)) for coin, path in KLINE_FILES.items()}
    market_context(klines, trades)
    side_pnl(trades)
    position_construction(trades)
    top_trades(trades)
    burst_anatomy(trades)
    entry_trigger(trades, klines)


if __name__ == "__main__":
    main()
