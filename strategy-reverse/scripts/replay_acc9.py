# -*- coding: utf-8 -*-
"""重放验证：候选规则在 1 分钟 K 线上的模拟 vs 真实成交。

三部分：
  A. 出场规则网格搜索：固定止盈/止损/清算/最长持有，找与真实出场最一致的参数
  B. 候选一（跟随真实入场时点）：真实开仓根以 close 入场 + 规则化出场，
     重算总 PnL / 胜率 / 清算数 / 逐笔相关性
  C. 候选二（纯 K 线规则，不依赖真实时点）：上根大波动后反向/顺向开仓，
     检验 1 分钟级别规则能否独立复现收益

运行：python -I -X utf8 scripts/replay_acc9.py
"""
from __future__ import annotations

import json
import sys
from bisect import bisect_right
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
DEADBAND = 0.2 / BPS
LIQ_BUFFER = 5e-4  # 清算缓冲 5bps
POS_MULT: dict[str, float] = {"BTC": 814.598, "ETH": 483.979}

Trade = dict[str, Any]
Bar = dict[str, Any]
KIndex = dict[str, tuple[list[int], list[Bar]]]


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


def signed_move_px(entry: float, exit_px: float, side: str) -> float:
    """方向化波动。"""
    move = (exit_px - entry) / entry
    return move if side == "long" else -move


def platform_net_pnl(entry: float, exit_px: float, side: str,
                     margin: float, lev: float, market: str, liquidated: bool) -> float:
    """按平台费率公式计算净 PnL（已扣 2% 盈利费；清算没收保证金）。"""
    if liquidated:
        return -margin
    move = signed_move_px(entry, exit_px, side)
    notional = margin * lev
    raw = notional * move
    if raw <= 0:
        return raw
    net_move = abs(move) - DEADBAND
    if net_move <= 0:
        return 0.0
    term1 = 1.0 / (abs(move) * 15000.0)
    term2 = 100000.0 / (1e6 * abs(move) * POS_MULT[market])
    scale = 0.9 / (1.0 + term1 + term2)
    gain = notional * net_move * scale
    return gain * 0.98


def load_kindex() -> KIndex:
    """加载并排序两个币种的 K 线索引，OHLC 统一转 float。"""
    index: KIndex = {}
    for market, path in KLINE_FILES.items():
        raw_bars: list[Bar] = load_json(path)
        bars = [{
            "t": int(b["t"]),
            "o": float(b["o"]), "h": float(b["h"]),
            "l": float(b["l"]), "c": float(b["c"]),
        } for b in raw_bars]
        bars.sort(key=lambda b: b["t"])
        index[market] = ([b["t"] for b in bars], bars)
    return index


def simulate_exit(bars: list[Bar], idx_entry: int, side: str, entry: float,
                  lev: float, tp_bps: float, sl_bps: float, max_hold: int) -> tuple[str, float]:
    """从入场根下一根起逐根检查清算/止盈/止损，返回 (结果类别, 方向化bps)。

    同一根同时触发止盈与止损按保守处理记为止损；清算优先级最高。
    """
    liq_offset = 1.0 / lev - LIQ_BUFFER
    for step in range(1, max_hold + 1):
        pos = idx_entry + step
        if pos >= len(bars):
            break
        bar = bars[pos]
        if side == "long":
            liq_px = entry * (1 - liq_offset)
            tp_px = entry * (1 + tp_bps / BPS)
            sl_px = entry * (1 - sl_bps / BPS)
            if bar["l"] <= liq_px:
                return "liq", -liq_offset * BPS
            if bar["h"] >= tp_px:
                return "win", tp_bps
            if bar["l"] <= sl_px:
                return "loss", -sl_bps
        else:
            liq_px = entry * (1 + liq_offset)
            tp_px = entry * (1 - tp_bps / BPS)
            sl_px = entry * (1 + sl_bps / BPS)
            if bar["h"] >= liq_px:
                return "liq", -liq_offset * BPS
            if bar["l"] <= tp_px:
                return "win", tp_bps
            if bar["h"] >= sl_px:
                return "loss", sl_bps
    pos = min(idx_entry + max_hold, len(bars) - 1)
    return "time", signed_move_px(entry, bars[pos]["c"], side) * BPS


def real_label(trade: Trade) -> str:
    """真实结果归类：win / loss / liq。"""
    if trade["outcome"] == "liquidated":
        return "liq"
    return "win" if trade["pnlUsd"] > 0 else "loss"


def pearson(xs: list[float], ys: list[float]) -> float:
    """皮尔逊相关系数（不引第三方库）。"""
    if len(xs) != len(ys) or not xs:
        raise ValueError("pearson() 输入长度必须一致且非空")
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    cov = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    vx = sum((x - mx) ** 2 for x in xs)
    vy = sum((y - my) ** 2 for y in ys)
    if vx == 0 or vy == 0:
        return 0.0
    return cov / (vx * vy) ** 0.5


def grid_search_exits(trades: list[Trade], kindex: KIndex) -> list[tuple[tuple, float, float]]:
    """网格搜索出场参数，按一致率与 bps 相关性排序。"""
    results: list[tuple[tuple, float, float]] = []
    for tp in (5.0, 7.5, 10.0):
        for sl in (1.5, 2.0, 3.0):
            for hold in (2, 5):
                agree = 0
                sim_bps: list[float] = []
                real_bps: list[float] = []
                for t in trades:
                    times, bars = kindex[t["market"]]
                    idx = bisect_right(times, int(parse_iso(t["openedAt"]).timestamp() * 1000)) - 1
                    label, bps = simulate_exit(bars, idx, t["side"], float(t["entryPrice"]),
                                               t["leverage"], tp, sl, hold)
                    agree += label == real_label(t)
                    sim_bps.append(bps)
                    real_bps.append((float(t["exitPrice"]) - float(t["entryPrice"]))
                                    / float(t["entryPrice"]) * BPS
                                    * (1 if t["side"] == "long" else -1))
                results.append(((tp, sl, hold), agree / len(trades), pearson(sim_bps, real_bps)))
    results.sort(key=lambda r: (r[1], r[2]), reverse=True)
    return results


def summarize(label: str, nets: list[float], labels: list[str]) -> None:
    """打印一组模拟/真实的汇总指标。"""
    if not nets:
        print(f"  [{label}] 无交易")
        return
    wins = labels.count("win")
    liqs = labels.count("liq")
    total = sum(nets)
    print(f"  [{label}] n={len(nets)} 胜率={wins/len(nets):.1%} 清算={liqs} "
          f"净利=${total:+,.0f} 均笔=${total/len(nets):+,.0f} "
          f"最大单笔亏损=${min(nets):+,.0f}")


def replay_with_real_entries(trades: list[Trade], kindex: KIndex,
                             tp: float, sl: float, hold: int) -> tuple[list[float], list[float]]:
    """候选一：真实时点 + 真实方向/杠杆/保证金 + 当根 close 入场 + 规则化出场。

    返回 (模拟净利列表, 真实净利列表)。
    """
    sim_nets: list[float] = []
    real_nets: list[float] = []
    for t in sorted(trades, key=lambda x: x["openedAt"]):
        times, bars = kindex[t["market"]]
        idx = bisect_right(times, int(parse_iso(t["openedAt"]).timestamp() * 1000)) - 1
        entry = bars[idx]["c"]
        label, bps = simulate_exit(bars, idx, t["side"], entry, t["leverage"], tp, sl, hold)
        exit_px = entry * (1 + bps / BPS * (1 if t["side"] == "long" else -1))
        net = platform_net_pnl(entry, exit_px, t["side"], t["marginUsd"],
                               t["leverage"], t["market"], label == "liq")
        sim_nets.append(net)
        real_nets.append(t["pnlUsd"] - t["feeUsd"])
    return sim_nets, real_nets


def scan_pure_rule(bars: list[Bar], start_ms: int, end_ms: int, mode: str,
                   thresh_bps: float, tp: float, sl: float, hold: int) -> dict[str, Any]:
    """候选二：纯 K 线规则扫描（上根 1 分钟实体波动超过阈值后开仓）。

    mode=inverse（上根涨→做空）或 momentum（上根涨→做多）。
    固定保证金 $4,444、1000x、名义 $4.444M，与账户主力参数一致。
    """
    margin, lev = 4444.0, 1000
    nets: list[float] = []
    labels: list[str] = []
    i = 1
    while i < len(bars) - hold:
        if not (start_ms <= bars[i]["t"] <= end_ms):
            i += 1
            continue
        prev_body = (bars[i - 1]["c"] - bars[i - 1]["o"]) / bars[i - 1]["c"] * BPS
        if abs(prev_body) < thresh_bps:
            i += 1
            continue
        side = "short" if (prev_body > 0) == (mode == "inverse") else "long"
        entry = bars[i]["o"]
        label, bps = simulate_exit(bars, i, side, entry, lev, tp_bps=tp, sl_bps=sl, max_hold=hold)
        exit_px = entry * (1 + bps / BPS * (1 if side == "long" else -1))
        nets.append(platform_net_pnl(entry, exit_px, side, margin, lev, "ETH", label == "liq"))
        labels.append(label)
        i += hold + 1  # 持仓期间不重复开仓
    return {"nets": nets, "labels": labels}


def main() -> None:
    """入口：依次完成网格搜索、候选一重放、候选二扫描。"""
    trades: list[Trade] = load_json(TRADES_FILE)
    trades.sort(key=lambda t: t["openedAt"])
    kindex = load_kindex()

    print("=" * 78)
    print("A. 出场规则网格搜索（一致率=模拟结果类别与真实类别相同的比例）")
    ranked = grid_search_exits(trades, kindex)
    for (tp, sl, hold), agree, corr in ranked[:6]:
        print(f"  TP={tp}bps SL={sl}bps hold<={hold}根 → 一致率={agree:.1%} bps相关性={corr:+.3f}")
    best_tp, best_sl, best_hold = ranked[0][0]

    print("=" * 78)
    print(f"B. 候选一重放（真实时点+方向+杠杆+保证金，当根close入场，TP={best_tp} SL={best_sl} hold={best_hold}）")
    sim_nets, real_nets = replay_with_real_entries(trades, kindex, best_tp, best_sl, best_hold)
    ordered = sorted(trades, key=lambda x: x["openedAt"])
    sim_labels = ["liq" if net <= -t["marginUsd"] * 0.999 else ("win" if net > 0 else "loss")
                  for t, net in zip(ordered, sim_nets)]
    summarize("模拟", sim_nets, sim_labels)
    summarize("真实", real_nets, [real_label(t) for t in ordered])
    print(f"  逐笔净利相关性(模拟vs真实)={pearson(sim_nets, real_nets):+.3f}")

    print("=" * 78)
    print("C. 候选二扫描（纯K线规则：上根1分钟实体波动>=阈值后开仓，$4444/1000x）")
    _, eth_bars = kindex["ETH"]
    start_ms = int(parse_iso(trades[0]["openedAt"]).timestamp() * 1000)
    end_ms = int(parse_iso(trades[-1]["closedAt"]).timestamp() * 1000)
    for mode in ("inverse", "momentum"):
        for thresh in (10.0, 15.0, 20.0):
            res = scan_pure_rule(eth_bars, start_ms, end_ms, mode, thresh,
                                 best_tp, best_sl, best_hold)
            summarize(f"{mode} thresh={thresh}bps", res["nets"], res["labels"])


if __name__ == "__main__":
    main()
