# -*- coding: utf-8 -*-
"""补充分析：入场精度贡献分解 + 微观动量对齐 + 拆单事件合并。

  D. 变体重放：真实 entryPrice 入场 + 规则化出场（TP/SL/hold/清算），
     与候选一（当根 close 入场）对比 → 分离「入场精度」与「出场规则」各自贡献
  E. 入场前 1/2/3 分钟收益 vs 方向（比 5/15/60 分钟更微观的对齐检验）
  F. 拆单事件：同一分钟内同方向多笔、出场 bps 相同 → 合并为独立交易事件后重算胜率

运行：python -I -X utf8 scripts/analysis_acc9_extra.py
"""
from __future__ import annotations

import json
import sys
from bisect import bisect_right
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
TRADES_FILE = DATA_DIR / "trades_acc9_0x8d3ddfeb.json"
KLINE_FILES: dict[str, Path] = {
    "BTC": DATA_DIR / "klines_BTC_1m.json",
    "ETH": DATA_DIR / "klines_ETH_1m.json",
}
BPS = 1e4

Trade = dict[str, Any]
Bar = dict[str, Any]


def load_json(path: Path) -> Any:
    """读取 UTF-8 JSON。"""
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"读取 {path} 失败: {exc}") from exc


def parse_iso(text: str) -> datetime:
    """解析 ISO8601 UTC 时间。"""
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def load_bars(market: str) -> tuple[list[int], list[Bar]]:
    """加载某币种 K 线并转 float。"""
    raw: list[Bar] = load_json(KLINE_FILES[market])
    bars = [{"t": int(b["t"]), "o": float(b["o"]), "h": float(b["h"]),
             "l": float(b["l"]), "c": float(b["c"])} for b in raw]
    bars.sort(key=lambda b: b["t"])
    return [b["t"] for b in bars], bars


def signed_move(trade: Trade) -> float:
    """方向化波动。"""
    move = (trade["exitPrice"] - trade["entryPrice"]) / trade["entryPrice"]
    return move if trade["side"] == "long" else -move


def micro_momentum(trades: list[Trade]) -> None:
    """入场前 1/2/3 分钟收益 vs 方向对齐。"""
    print("=" * 78)
    print("E. 入场前 1/2/3 分钟收益 vs 方向（正=顺近期走势=动量）")
    for lag in (1, 2, 3):
        aligned: list[float] = []
        for t in trades:
            times, bars = load_bars(t["market"])
            idx = bisect_right(times, int(parse_iso(t["openedAt"]).timestamp() * 1000)) - 1
            base = bars[idx - lag]["c"]
            ret = (float(t["entryPrice"]) - base) / base
            aligned.append(ret * (1 if t["side"] == "long" else -1) * BPS)
        hit = sum(1 for a in aligned if a > 0)
        print(f"  lag={lag}分钟: 顺方向占比={hit/len(aligned):.1%} "
              f"顺方向均值={sum(aligned)/len(aligned):+.2f}bps "
              f"p25={sorted(aligned)[len(aligned)//4]:+.2f} "
              f"p75={sorted(aligned)[3*len(aligned)//4]:+.2f}")


def simulate_exit(bars: list[Bar], idx_entry: int, side: str, entry: float,
                  lev: float, tp_bps: float, sl_bps: float, max_hold: int) -> tuple[str, float]:
    """从入场根下一根起逐根检查清算/止盈/止损（与 replay_acc9 相同规则）。"""
    liq_offset = 1.0 / lev - 5e-4
    for step in range(1, max_hold + 1):
        pos = idx_entry + step
        if pos >= len(bars):
            break
        bar = bars[pos]
        if side == "long":
            liq_px, tp_px, sl_px = (entry * (1 - liq_offset), entry * (1 + tp_bps / BPS),
                                    entry * (1 - sl_bps / BPS))
            if bar["l"] <= liq_px:
                return "liq", -liq_offset * BPS
            if bar["h"] >= tp_px:
                return "win", tp_bps
            if bar["l"] <= sl_px:
                return "loss", -sl_bps
        else:
            liq_px, tp_px, sl_px = (entry * (1 + liq_offset), entry * (1 - tp_bps / BPS),
                                    entry * (1 + sl_bps / BPS))
            if bar["h"] >= liq_px:
                return "liq", -liq_offset * BPS
            if bar["l"] <= tp_px:
                return "win", tp_bps
            if bar["h"] >= sl_px:
                return "loss", sl_bps
    pos = min(idx_entry + max_hold, len(bars) - 1)
    move = (bars[pos]["c"] - entry) / entry * (1 if side == "long" else -1)
    return "time", move * BPS


def platform_net(entry: float, exit_px: float, side: str, margin: float,
                 lev: float, market: str, liquidated: bool) -> float:
    """平台费率下的净 PnL（含 2% 盈利费/清算没收）。"""
    if liquidated:
        return -margin
    move = (exit_px - entry) / entry * (1 if side == "long" else -1)
    notional = margin * lev
    if notional * move <= 0:
        return notional * move
    net_move = abs(move) - 0.2 / BPS
    if net_move <= 0:
        return 0.0
    term = (1.0 / (abs(move) * 15000.0)
            + 100000.0 / (1e6 * abs(move) * {"BTC": 814.598, "ETH": 483.979}[market]))
    return notional * net_move * 0.9 / (1 + term) * 0.98


def replay_real_entry(trades: list[Trade], tp: float, sl: float, hold: int) -> None:
    """候选一变体 D：真实 entryPrice 入场 + 规则化出场。"""
    print("=" * 78)
    print(f"D. 变体重放：真实 entryPrice 入场 + 规则化出场(TP={tp} SL={sl} hold={hold})")
    nets: list[float] = []
    labels: list[str] = []
    for t in sorted(trades, key=lambda x: x["openedAt"]):
        times, bars = load_bars(t["market"])
        idx = bisect_right(times, int(parse_iso(t["openedAt"]).timestamp() * 1000)) - 1
        label, bps = simulate_exit(bars, idx, t["side"], float(t["entryPrice"]),
                                   t["leverage"], tp, sl, hold)
        entry = float(t["entryPrice"])
        exit_px = entry * (1 + bps / BPS * (1 if t["side"] == "long" else -1))
        nets.append(platform_net(entry, exit_px, t["side"], t["marginUsd"],
                                 t["leverage"], t["market"], label == "liq"))
        labels.append(label)
    wins = labels.count("win")
    total = sum(nets)
    print(f"  n={len(nets)} 胜率={wins/len(nets):.1%} 清算={labels.count('liq')} "
          f"净利=${total:+,.0f} 均笔=${total/len(nets):+,.0f}")
    print(f"  （真实：胜率 73.1% 清算 7 净利 $+159,564）")


def merge_events(trades: list[Trade]) -> None:
    """拆单事件合并：同一分钟、同方向、同市场视为一个独立决策事件。"""
    print("=" * 78)
    print("F. 拆单事件合并（同分钟+同市场+同方向 = 1 个事件）")
    ordered = sorted(trades, key=lambda x: x["openedAt"])
    events: list[list[Trade]] = []
    for t in ordered:
        if events:
            last = events[-1][-1]
            same_minute = parse_iso(t["openedAt"]).replace(second=0) == \
                parse_iso(last["openedAt"]).replace(second=0)
            if same_minute and t["market"] == last["market"] and t["side"] == last["side"]:
                events[-1].append(t)
                continue
        events.append([t])
    print(f"104 笔合并为 {len(events)} 个独立事件（单事件最多 "
          f"{max(len(e) for e in events)} 笔拆单）")
    event_wins = sum(1 for e in events if sum(x["pnlUsd"] for x in e) > 0)
    event_liq = sum(1 for e in events if any(x["outcome"] == "liquidated" for x in e))
    event_net = sum(sum(x["pnlUsd"] - x["feeUsd"] for x in e) for e in events)
    print(f"事件胜率={event_wins/len(events):.1%} 含清算事件={event_liq} "
          f"事件总净利=${event_net:+,.0f} 均事件净利=${event_net/len(events):+,.0f}")
    sizes = Counter(len(e) for e in events)
    print(f"事件拆单数分布: {dict(sorted(sizes.items()))}")
    merged_bps = [abs(signed_move(e[0])) * BPS for e in events]
    same_bps = sum(1 for e in events if len({round(signed_move(x) * BPS, 2) for x in e}) == 1)
    print(f"事件内全部拆单出场bps完全一致的事件数: {same_bps}/{len(events)}")
    print(f"事件级 |bps| 分布: 均值={sum(merged_bps)/len(merged_bps):.2f} "
          f"中位={sorted(merged_bps)[len(merged_bps)//2]:.2f}")


def main() -> None:
    """入口。"""
    trades: list[Trade] = load_json(TRADES_FILE)
    micro_momentum(trades)
    replay_real_entry(trades, tp=5.0, sl=2.0, hold=5)
    merge_events(trades)


if __name__ == "__main__":
    main()
