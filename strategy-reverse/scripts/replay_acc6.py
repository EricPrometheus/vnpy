# -*- coding: utf-8 -*-
"""账户 0x99460c6b 的候选规则 K 线重放验证。

候选：
  A1 快跑型（真实入场锚定）：止盈 +35% 保证金收益 / 止损 -10% / 最长 240 分钟。
  A2 吊灯趋势型（真实入场锚定）：盈利后从峰值回撤 25pp 止盈 / 止损 -10% / 最长 720 分钟。
  B  方向对照：同 A1 参数，但方向改为前 15 分钟动量跟随（验证"逆向抄底"是否为 alpha 来源）。
  D  全自动独立重放：机械均值回归信号（前 15 分钟跌幅 >=0.08% 做多），典型杠杆 250x、
     保证金 $25K，同币种单仓、总并发 3，验证规则能否独立复现盈利。

口径：所有成交按当根 1 分钟 close；清算条件 close 反向偏离 >= 1/杠杆 - 5bps；
盈利平仓按 deadband+不对称折减收费（feeUsd 在真实数据中未从 pnlUsd 扣除，故重放同口径）。
运行：python -I -X utf8 scripts/replay_acc6.py
"""
from __future__ import annotations

import json
import math
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

BASE_DIR = Path(__file__).resolve().parent.parent
TRADES_PATH = BASE_DIR / "data" / "trades_acc6_0x99460c6b.json"
KLINE_PATHS = {"BTC": BASE_DIR / "data" / "klines_BTC_1m.json",
               "ETH": BASE_DIR / "data" / "klines_ETH_1m.json"}

# ---- 平台费率/清算常量 ----
RATE_MULTIPLIER = 15000.0
REFERENCE_NOTIONAL = 100_000.0
POSITION_MULTIPLIER = {"BTC": 814.598, "ETH": 483.979}
DEADBAND_FRACTION = 1.0 / 50_000.0
LIQ_BUFFER = 5e-4  # 清算缓冲 5 bps

# ---- 候选规则参数（由出场分布分析反推） ----
TP_FAST = 0.35        # A1/B：+35% 保证金收益止盈（盈利簇 5% 桶峰值以上）
STOP_LOSS = 0.10      # 亏损簇 -5%~-15% 集中的代表值
MAX_HOLD_MIN_A1 = 240
TRAIL_TRIGGER = 0.35  # A2：峰值收益须先到 +35% 才武装吊灯
TRAIL_DRAWDOWN = 0.25  # A2：从峰值回撤 25pp 平仓
MAX_HOLD_MIN_A2 = 720
# D：全自动规则参数
SIGNAL_WINDOW_MIN = 15
SIGNAL_THRESHOLD = 0.0008   # 前 15 分钟 |涨跌| 阈值（真实入场前跌幅中位约 0.1%）
D_LEVERAGE = 250
D_MARGIN = 25_000.0
D_TP = 0.35
D_SL = 0.10
D_MAX_HOLD_MIN = 240
D_MAX_CONCURRENT = 3


@dataclass
class SimTrade:
    """一笔模拟交易的结果。"""

    opened_at: str
    market: str
    direction: int          # +1 多 / -1 空
    leverage: int
    margin: float
    entry_price: float
    exit_price: float
    outcome: str            # win / loss / liquidated
    pnl: float
    hold_min: float


@dataclass
class OpenPos:
    """重放过程中的在仓仓位。"""

    market: str
    direction: int
    leverage: int
    margin: float
    entry_price: float
    entry_idx: int
    peak_ret: float = 0.0
    notional: float = field(init=False)

    def __post_init__(self) -> None:
        self.notional = self.margin * self.leverage


def load_json(path: Path) -> Any:
    """读取 UTF-8 JSON，失败显式报错。"""
    try:
        with path.open(encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"[FATAL] 读取 {path} 失败: {exc}") from exc


def parse_iso(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def load_klines() -> tuple[dict[str, list[int]], dict[str, list[float]]]:
    """返回 {market: [时间戳ms]}, {market: [close]}，等长且按时间升序。"""
    times: dict[str, list[int]] = {}
    closes: dict[str, list[float]] = {}
    for market, path in KLINE_PATHS.items():
        raw = load_json(path)
        rows = sorted(raw, key=lambda r: int(r["t"]))
        times[market] = [int(r["t"]) for r in rows]
        closes[market] = [float(r["c"]) for r in rows]
    return times, closes


def find_bar_idx(ts_ms_list: list[int], ts_ms: int) -> int | None:
    """找 ts_ms 所在（或其后第一根）K 线下标。"""
    lo, hi = 0, len(ts_ms_list)
    while lo < hi:
        mid = (lo + hi) // 2
        if ts_ms_list[mid] < ts_ms:
            lo = mid + 1
        else:
            hi = mid
    return lo if lo < len(ts_ms_list) else None


def settle_win(pos: OpenPos, exit_price: float) -> float:
    """盈利平仓：减 deadband 后乘不对称折减（与真实记录同口径，2% 费另列）。"""
    move = abs(exit_price - pos.entry_price) / pos.entry_price
    gain = pos.notional * move - pos.notional * DEADBAND_FRACTION
    if gain <= 0:
        return 0.0
    scale = (1 - 0.1) / (
        1 + 1 / (move * RATE_MULTIPLIER)
        + REFERENCE_NOTIONAL / (1e6 * move * POSITION_MULTIPLIER[pos.market])
    )
    return gain * scale


def close_pos(pos: OpenPos, exit_price: float, exit_idx: int, outcome: str) -> SimTrade:
    """按结果类型结算一笔仓位。"""
    if outcome == "liquidated":
        pnl = -pos.margin
    else:
        move = (exit_price - pos.entry_price) / pos.entry_price * pos.direction
        pnl = settle_win(pos, exit_price) if move > 0 else pos.notional * move
    hold_min = (exit_idx - pos.entry_idx)  # 1 分钟根，根数即分钟数
    return SimTrade(
        opened_at=str(pos.entry_idx), market=pos.market, direction=pos.direction,
        leverage=pos.leverage, margin=pos.margin, entry_price=pos.entry_price,
        exit_price=exit_price, outcome=outcome, pnl=pnl, hold_min=float(hold_min),
    )


def bar_returns_back(closes: list[float], idx: int, window: int) -> float | None:
    """idx 根之前 window 根的 close→close 收益（不含当根）。"""
    if idx - window < 0:
        return None
    base = closes[idx - window]
    return closes[idx - 1] / base - 1 if base > 0 else None


def step_pos(pos: OpenPos, close_price: float, idx: int, cfg: dict[str, float]) -> SimTrade | None:
    """推进一根：先查清算，再查止盈/吊灯/止损/超时；返回 SimTrade 表示平仓。

    A3 混合型通过 cfg["switch_min"] 实现：持仓未满 switch_min 分钟用固定止盈，
    超过后切换为吊灯止盈（短波快跑、长波拿趋势）。
    """
    adverse = -pos.direction * (close_price - pos.entry_price) / pos.entry_price
    if adverse >= 1 / pos.leverage - LIQ_BUFFER:
        return close_pos(pos, close_price, idx, "liquidated")
    ret = pos.direction * (close_price - pos.entry_price) / pos.entry_price * pos.leverage
    pos.peak_ret = max(pos.peak_ret, ret)
    hold = idx - pos.entry_idx
    in_fast_phase = hold < cfg.get("switch_min", 1e18)
    hit_tp = in_fast_phase and ret >= cfg["tp"]
    hit_trail = pos.peak_ret >= cfg["trail_trigger"] and pos.peak_ret - ret >= cfg["trail_dd"]
    if hit_tp or hit_trail:
        return close_pos(pos, close_price, idx, "win")
    if ret <= -cfg["sl"]:
        return close_pos(pos, close_price, idx, "loss")
    if hold >= cfg["max_hold_min"]:
        return close_pos(pos, close_price, idx, "win" if ret > 0 else "loss")
    return None


def build_cfg(mode: str) -> dict[str, float]:
    """各候选的出场参数（1e9 表示关闭对应出场分支）。"""
    return {
        "A1": {"tp": TP_FAST, "sl": STOP_LOSS, "max_hold_min": MAX_HOLD_MIN_A1,
               "trail_trigger": 1e9, "trail_dd": 1e9, "switch_min": 1e18},
        "A2": {"tp": 1e9, "sl": STOP_LOSS, "max_hold_min": MAX_HOLD_MIN_A2,
               "trail_trigger": TRAIL_TRIGGER, "trail_dd": TRAIL_DRAWDOWN,
               "switch_min": 0.0},
        "A3": {"tp": TP_FAST, "sl": 0.16, "max_hold_min": 1440,
               "trail_trigger": 0.4, "trail_dd": 0.35, "switch_min": 30},
        "B": {"tp": TP_FAST, "sl": STOP_LOSS, "max_hold_min": MAX_HOLD_MIN_A1,
              "trail_trigger": 1e9, "trail_dd": 1e9, "switch_min": 1e18},
    }[mode]


def simulate_anchored(
    trades: list[dict[str, Any]],
    times: dict[str, list[int]],
    closes: dict[str, list[float]],
    mode: str,
) -> list[SimTrade]:
    """A1/A2/A3/B：以真实开仓时刻为信号源，按候选出场规则在 K 线上重放。"""
    cfg = build_cfg(mode)
    results: list[SimTrade] = []
    for trade in trades:
        market = trade["market"]
        idx = find_bar_idx(times[market], int(parse_iso(trade["openedAt"]).timestamp() * 1000))
        if idx is None:
            continue
        entry_price = closes[market][idx]
        if mode == "B":
            mom = bar_returns_back(closes[market], idx, SIGNAL_WINDOW_MIN)
            if mom is None:
                continue
            direction = 1 if mom > 0 else -1
        else:
            direction = 1 if trade["side"] == "long" else -1
        pos = OpenPos(market=market, direction=direction, leverage=trade["leverage"],
                      margin=trade["marginUsd"], entry_price=entry_price, entry_idx=idx)
        closed: SimTrade | None = None
        for cur in range(idx + 1, len(closes[market])):
            closed = step_pos(pos, closes[market][cur], cur, cfg)
            if closed is not None:
                break
        if closed is None:  # K 线尽头仍未触发：按最后收盘强平
            closed = close_pos(pos, closes[market][-1], len(closes[market]) - 1, "loss")
        results.append(closed)
    return results


def simulate_auto(times: dict[str, list[int]], closes: dict[str, list[float]],
                  market: str, t0_ms: int, t1_ms: int) -> list[SimTrade]:
    """D：全自动均值回归——前 15 分钟跌幅超阈值做多，典型杠杆/保证金，并发受限。"""
    cfg = {"tp": D_TP, "sl": D_SL, "max_hold_min": D_MAX_HOLD_MIN,
           "trail_trigger": 1e9, "trail_dd": 1e9}
    ts_list, cl_list = times[market], closes[market]
    results: list[SimTrade] = []
    active: list[OpenPos] = []
    start_idx = find_bar_idx(ts_list, t0_ms)
    end_idx = find_bar_idx(ts_list, t1_ms) or len(ts_list) - 1
    if start_idx is None:
        return results
    for idx in range(start_idx, end_idx + 1):
        still_active: list[OpenPos] = []
        for pos in active:
            closed = step_pos(pos, cl_list[idx], idx, cfg)
            if closed is None:
                still_active.append(pos)
            else:
                results.append(closed)
        active = still_active
        mom = bar_returns_back(cl_list, idx, SIGNAL_WINDOW_MIN)
        can_open = (
            mom is not None and mom <= -SIGNAL_THRESHOLD      # 只做"急跌买入"
            and len(active) < D_MAX_CONCURRENT
            and all(p.market != market for p in active)       # 同币种单仓
        )
        if can_open:
            active.append(OpenPos(market=market, direction=1, leverage=D_LEVERAGE,
                                  margin=D_MARGIN, entry_price=cl_list[idx], entry_idx=idx))
    for pos in active:  # 时段结束仍持仓：按最后收盘结算
        results.append(close_pos(pos, cl_list[end_idx], end_idx, "loss"))
    return results


def pearson(xs: list[float], ys: list[float]) -> float:
    """皮尔逊相关系数；样本不足或零方差时返回 nan。"""
    n = len(xs)
    if n < 3:
        return float("nan")
    mean_x, mean_y = sum(xs) / n, sum(ys) / n
    cov = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    var_x = sum((x - mean_x) ** 2 for x in xs)
    var_y = sum((y - mean_y) ** 2 for y in ys)
    if var_x <= 0 or var_y <= 0:
        return float("nan")
    return cov / math.sqrt(var_x * var_y)


def summarize(label: str, sims: list[SimTrade]) -> dict[str, Any]:
    """汇总一组模拟结果。"""
    wins = [s for s in sims if s.pnl > 0]
    losses = [s for s in sims if s.pnl <= 0]
    gross_win = sum(s.pnl for s in wins)
    gross_loss = sum(s.pnl for s in losses)
    return {
        "label": label,
        "n": len(sims),
        "totalPnl": round(sum(s.pnl for s in sims), 0),
        "winN": len(wins),
        "winRate": round(len(wins) / len(sims), 3) if sims else None,
        "liqN": sum(1 for s in sims if s.outcome == "liquidated"),
        "profitFactor": round(gross_win / -gross_loss, 2) if gross_loss else None,
        "medHoldMin": round(sorted(s.hold_min for s in sims)[len(sims) // 2], 1) if sims else None,
    }


def liq_move_check(trades: list[dict[str, Any]]) -> None:
    """真实清算笔的反向偏移 vs 理论清算线 1/杠杆-5bps，验证清算建模。"""
    print("\n===== 清算线验证（真实清算笔）=====")
    ratios: list[float] = []
    for trade in trades:
        if trade["outcome"] != "liquidated":
            continue
        adverse = abs(trade["moveSigned"])
        theoretical = 1 / trade["leverage"] - LIQ_BUFFER
        ratios.append(adverse / theoretical)
    ratios.sort()
    n = len(ratios)
    print(f"实际反向偏移/理论清算线: n={n} P25={ratios[n//4]:.2f} P50={ratios[n//2]:.2f} "
          f"P75={ratios[3*n//4]:.2f} (≈1 表示贴合)")


def print_compare(real: dict[str, Any], rows: list[dict[str, Any]]) -> None:
    """打印真实 vs 各候选的对比表。"""
    header = f"{'方案':<28}{'n':>5}{'总PnL':>12}{'胜率':>7}{'清算':>5}{'PF':>6}{'持仓min':>9}"
    print(header)
    def row_str(r: dict[str, Any]) -> str:
        pf = f"{r['profitFactor']:>6.2f}" if r["profitFactor"] is not None else " " * 6
        return (f"{r['label']:<28}{r['n']:>5}{r['totalPnl']:>12.0f}{r['winRate']:>7.3f}"
                f"{r['liqN']:>5}{pf}{r['medHoldMin']:>9}")
    print(row_str(real))
    for r in rows:
        print(row_str(r))


def grid_search(trades: list[dict[str, Any]], times: dict[str, list[int]],
                closes: dict[str, list[float]]) -> list[dict[str, Any]]:
    """A3 框架小网格扫描（5×3×3=45 组），返回按总 PnL 降序的前 5 组。

    用同一份真实数据调参存在过拟合风险，报告中须注明仅作规则选择的参考。
    """
    real_pnls = [t["pnlUsd"] for t in trades]
    scored: list[dict[str, Any]] = []
    for sl in (0.08, 0.10, 0.16):
        for trigger in (0.4, 0.5, 0.7):
            for drawdown in (0.25, 0.35, 0.5):
                for switch in (30, 60):
                    cfg = {"tp": TP_FAST, "sl": sl, "max_hold_min": 1440,
                           "trail_trigger": trigger, "trail_dd": drawdown,
                           "switch_min": float(switch)}
                    sims = run_with_cfg(trades, times, closes, cfg)
                    total = sum(s.pnl for s in sims)
                    corr = pearson([s.pnl for s in sims], real_pnls[: len(sims)])
                    scored.append({"sl": sl, "trigger": trigger, "dd": drawdown,
                                   "switch": switch, "totalPnl": round(total),
                                   "winRate": round(sum(1 for s in sims if s.pnl > 0)/len(sims), 3),
                                   "corr": round(corr, 3)})
    scored.sort(key=lambda r: -r["totalPnl"])
    return scored[:5]


def run_with_cfg(trades: list[dict[str, Any]], times: dict[str, list[int]],
                 closes: dict[str, list[float]], cfg: dict[str, float]) -> list[SimTrade]:
    """按给定出场参数重放全部真实入场（方向取真实方向）。"""
    results: list[SimTrade] = []
    for trade in trades:
        market = trade["market"]
        idx = find_bar_idx(times[market], int(parse_iso(trade["openedAt"]).timestamp() * 1000))
        if idx is None:
            continue
        pos = OpenPos(market=market, direction=1 if trade["side"] == "long" else -1,
                      leverage=trade["leverage"], margin=trade["marginUsd"],
                      entry_price=closes[market][idx], entry_idx=idx)
        closed: SimTrade | None = None
        for cur in range(idx + 1, len(closes[market])):
            closed = step_pos(pos, closes[market][cur], cur, cfg)
            if closed is not None:
                break
        if closed is None:
            closed = close_pos(pos, closes[market][-1], len(closes[market]) - 1, "loss")
        results.append(closed)
    return results


def main() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, OSError) as exc:
        raise SystemExit(f"[FATAL] stdout 重配置失败: {exc}") from exc
    raw_trades = load_json(TRADES_PATH)
    raw_trades.sort(key=lambda t: t["openedAt"])
    for trade in raw_trades:
        signed = (trade["exitPrice"] - trade["entryPrice"]) / trade["entryPrice"]
        trade["moveSigned"] = signed if trade["side"] == "long" else -signed
    times, closes = load_klines()
    liq_move_check(raw_trades)

    real_summary = {"label": "真实(161笔)", "n": len(raw_trades),
                    "totalPnl": round(sum(t["pnlUsd"] for t in raw_trades), 0),
                    "winRate": round(sum(1 for t in raw_trades if t["pnlUsd"] > 0) / len(raw_trades), 3),
                    "liqN": sum(1 for t in raw_trades if t["outcome"] == "liquidated"),
                    "profitFactor": None, "medHoldMin": 8.4}
    real_pnls = [t["pnlUsd"] for t in raw_trades]
    rows: list[dict[str, Any]] = []
    detail_lines: list[str] = []
    for mode, label in (("A1", "A1 快跑锚定(真实方向)"), ("A2", "A2 吊灯锚定(真实方向)"),
                        ("A3", "A3 混合锚定(真实方向)"), ("B", "B 动量跟随对照")):
        sims = simulate_anchored(raw_trades, times, closes, mode)
        rows.append(summarize(label, sims))
        if mode != "B":
            corr = pearson([s.pnl for s in sims], real_pnls[: len(sims)])
            hit = sum(1 for s, t in zip(sims, raw_trades) if (s.pnl > 0) == (t["pnlUsd"] > 0))
            detail_lines.append(f"{mode}: 逐笔PnL相关 r={corr:.3f}; 盈亏方向一致率 {hit}/{len(sims)}")
    print("\n--- A3 网格扫描 Top5（按总PnL） ---")
    for row in grid_search(raw_trades, times, closes):
        print(f"  sl={row['sl']} trigger={row['trigger']} dd={row['dd']} switch={row['switch']}min "
              f"→ PnL={row['totalPnl']} 胜率={row['winRate']} r={row['corr']}")
    t0_ms = int(parse_iso(raw_trades[0]["openedAt"]).timestamp() * 1000)
    t1_ms = int(parse_iso(raw_trades[-1]["closedAt"]).timestamp() * 1000)
    for market in ("ETH", "BTC"):
        sims = simulate_auto(times, closes, market, t0_ms, t1_ms)
        rows.append(summarize(f"D 全自动均值回归[{market}]", sims))
    print("\n===== 4. 重放验证对比 =====")
    print_compare(real_summary, rows)
    print("\n".join(detail_lines))
    out = {"real": real_summary, "candidates": rows, "detail": detail_lines}
    out_path = BASE_DIR / "reports" / "acc6_replay.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n重放结果已写入 {out_path}")


if __name__ == "__main__":
    main()
