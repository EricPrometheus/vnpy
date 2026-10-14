# -*- coding: utf-8 -*-
"""papertrade 四账户仓位管理（资金管理）专题分析。

六项指标：
1. 单笔风险占比：marginUsd / 开仓时点权益（权益序列线性插值，边界外 clamp）。
2. 加仓节奏：同币种同向、持仓重叠且相邻开仓间隔 <=5 分钟的加仓链，链内仓位比例。
3. 连亏/连赢后的仓位反应：下一笔保证金 vs 个人基准（中位数）。
4. 总敞口峰值：同时持仓的总保证金 / 总名义 ÷ 时点权益。
5. 回撤与危险时刻：权益最大回撤（账户口径 + 提款修复口径）。
6. 启动资金推断：由 equity-pnl 的跳变识别出入金，推算回报倍数。

关键口径说明：
- 隐含本金 = equity - pnl（经验证 stakingRewards 不计入 equity，单独记账；
  若误扣 staking 会在 acc6/acc9 产生数万美元的"假出入金"）。
- 权益 0 点多为"大额提款后的瞬时采样"而非爆仓，插值与回撤均需修复提款后使用。

运行：python -I -X utf8 scripts/analysis_sizing.py
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from typing import Sequence

BASE_DIR: Path = Path(__file__).resolve().parents[1]
DATA_DIR: Path = BASE_DIR / "data"

# 账户代号 -> 数据文件后缀
ACCOUNTS: dict[str, str] = {
    "NBS": "NBS_3",
    "acc6": "acc6_0x99460c6b",
    "acc7": "acc7_0x169d0806",
    "acc9": "acc9_0x8d3ddfeb",
}

# 权益低于该值视为"提款/清零瞬点"，插值分母不可信
MIN_TRUST_EQUITY: float = 1000.0
# 加仓链判定：相邻开仓间隔上限（毫秒）
CHAIN_GAP_MS: float = 5 * 60 * 1000.0
# 连亏/连赢 streak 的最小长度
STREAK_MIN: int = 2
# 出入金跳变检测阈值（USD）
DEPOSIT_JUMP_USD: float = 1000.0


def load_json(filename: str) -> list[dict]:
    """读取数据文件，失败时抛出异常（不吞错）。"""
    path: Path = DATA_DIR / filename
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def parse_ts(iso_str: str) -> float:
    """ISO 时间字符串 -> Unix 毫秒时间戳。"""
    clean: str = iso_str.replace("Z", "+00:00")
    return datetime.fromisoformat(clean).timestamp() * 1000.0


def fmt_ts(ts_ms: float) -> str:
    """毫秒时间戳 -> ISO 字符串（UTC）。"""
    return datetime.fromtimestamp(ts_ms / 1000.0, tz=timezone.utc).isoformat()


def percentile(sorted_vals: Sequence[float], q: float) -> float:
    """线性插值分位数，q∈[0,1]，空序列抛异常。"""
    if not sorted_vals:
        raise ValueError("percentile: 空序列")
    pos: float = q * (len(sorted_vals) - 1)
    low: int = int(pos)
    high: int = min(low + 1, len(sorted_vals) - 1)
    frac: float = pos - low
    return sorted_vals[low] * (1 - frac) + sorted_vals[high] * frac


def dist_summary(values: Sequence[float]) -> dict[str, float]:
    """给定数值序列，返回数量/中位数/P90/最大值。"""
    if not values:
        return {"count": 0, "median": float("nan"), "p90": float("nan"), "max": float("nan")}
    ordered = sorted(values)
    return {
        "count": len(values),
        "median": percentile(ordered, 0.5),
        "p90": percentile(ordered, 0.9),
        "max": ordered[-1],
    }


class EquityCurve:
    """权益曲线：流感知线性插值 + 出入金识别 + 交易净值回撤。

    关键口径：
    - 隐含本金 implied = equity - pnl（无出入金时段保持常数，经验证成立；
      stakingRewards 单独记账，不从 equity 扣除）。
    - 插值只在"两端本金相同的采样区间"内做线性插值；跨越出入金事件的区间
      退化为最近端点值（事件真实发生在端点时刻，插值会跨越资金流跳变）。
    - 交易净值 fixed = implied[0] + pnl（假设从不出入金的净值曲线），
      用于计算策略自身回撤，消除提款/入金跳变的干扰。
    """

    def __init__(self, raw_points: list[dict]) -> None:
        self.times: list[float] = [parse_ts(p["time"]) for p in raw_points]
        self.equities: list[float] = [float(p["equity"]) for p in raw_points]
        self.pnl: list[float] = [float(p["pnl"]) for p in raw_points]
        self.implied: list[float] = [e - p for e, p in zip(self.equities, self.pnl)]
        self.deposits: list[dict] = self._detect_flows()
        if self.implied[0] <= 0:
            raise ValueError("EquityCurve: 首个采样点隐含本金非正，无法构建交易净值")

    def _detect_flows(self) -> list[dict]:
        """由隐含本金跳变识别出入金事件。"""
        events: list[dict] = []
        for i in range(1, len(self.implied)):
            jump: float = self.implied[i] - self.implied[i - 1]
            if abs(jump) > DEPOSIT_JUMP_USD:
                events.append({"index": i, "time": self.times[i], "jump": jump})
        return events

    def _bisect(self, ts_ms: float) -> tuple[int, int]:
        """返回包围 ts 的采样点下标 (lo, hi)；越界时两端均指向最近端点。"""
        n: int = len(self.times)
        if ts_ms <= self.times[0]:
            return 0, 0
        if ts_ms >= self.times[-1]:
            return n - 1, n - 1
        lo, hi = 0, n - 1
        while hi - lo > 1:
            mid: int = (lo + hi) // 2
            if self.times[mid] <= ts_ms:
                lo = mid
            else:
                hi = mid
        return lo, hi

    def at(self, ts_ms: float) -> tuple[float, float, str]:
        """返回 (时点权益, 距采用采样点毫秒数, 模式)。

        模式：interp=同本金区间线性插值；nearest=跨资金流/无效点，取最近端点。
        """
        lo, hi = self._bisect(ts_ms)
        if lo == hi:  # 越界 clamp
            return self.equities[lo], abs(ts_ms - self.times[lo]), "clamp"
        ok_lo: bool = self.equities[lo] > MIN_TRUST_EQUITY
        ok_hi: bool = self.equities[hi] > MIN_TRUST_EQUITY
        same_flow: bool = abs(self.implied[lo] - self.implied[hi]) < 1e-6
        if ok_lo and ok_hi and same_flow:
            span: float = self.times[hi] - self.times[lo]
            frac: float = 0.0 if span <= 0 else (ts_ms - self.times[lo]) / span
            eq: float = self.equities[lo] * (1 - frac) + self.equities[hi] * frac
            return eq, min(ts_ms - self.times[lo], self.times[hi] - ts_ms), "interp"
        # 退化为更近的可信端点
        pick: int = lo if (ts_ms - self.times[lo]) <= (self.times[hi] - ts_ms) else hi
        if not (ok_lo if pick == lo else ok_hi):
            pick = hi if pick == lo else lo  # 最近端点不可信则取对侧
        return self.equities[pick], abs(ts_ms - self.times[pick]), "nearest"

    def net_curve(self) -> list[float]:
        """交易净值曲线：implied[0] + pnl（消除出入金跳变）。"""
        return [self.implied[0] + p for p in self.pnl]

    def drawdown(self, mode: str) -> dict[str, float | str]:
        """最大回撤。mode='raw' 用账户原始权益（含提款假 0）；'fixed' 用交易净值。"""
        curve: list[float] = self.equities if mode == "raw" else self.net_curve()
        run_peak: float = curve[0]
        max_dd: float = 0.0
        trough_idx: int = 0
        trough_peak: float = curve[0]
        for i, val in enumerate(curve):
            if val > run_peak:
                run_peak = val
            dd: float = (run_peak - val) / run_peak if run_peak > 0 else 0.0
            if dd > max_dd:
                max_dd, trough_idx, trough_peak = dd, i, run_peak
        trough: float = curve[trough_idx]
        capital_then: float = self.implied[trough_idx]
        return {
            "max_drawdown": max_dd,
            "trough_equity": trough,
            "trough_time": self.times[trough_idx],
            "peak_before_trough": trough_peak,
            "trough_vs_capital_then": trough / capital_then if capital_then > 0 else float("nan"),
        }

    def capital_summary(self) -> dict[str, float]:
        """启动资金推断：初始入金 / 累计入金 / 累计提款 / 期末权益。"""
        deposits: float = sum(e["jump"] for e in self.deposits if e["jump"] > 0)
        withdrawals: float = -sum(e["jump"] for e in self.deposits if e["jump"] < 0)
        return {
            "initial_implied": self.implied[0],
            "total_deposits": deposits,
            "total_withdrawals": withdrawals,
            "final_equity": self.equities[-1],
            "final_pnl": self.pnl[-1],
        }


# ---------------------------------------------------------------------------
# 指标 1：单笔风险占比
# ---------------------------------------------------------------------------

def risk_ratio_stats(trades: list[dict], curve: EquityCurve) -> dict:
    """每笔 marginUsd ÷ 开仓时点权益；统计插值模式与距离，声明误差来源。"""
    ratios: list[float] = []
    gaps_ms: list[float] = []
    mode_count: dict[str, int] = {"interp": 0, "nearest": 0, "clamp": 0}
    first_ts: float = curve.times[0]
    for trade in trades:
        ts: float = parse_ts(trade["openedAt"])
        eq, gap, mode = curve.at(ts)
        gaps_ms.append(gap)
        mode_count[mode] = mode_count.get(mode, 0) + 1
        if eq > MIN_TRUST_EQUITY:
            ratios.append(trade["marginUsd"] / eq)
    summary: dict[str, float] = dist_summary(ratios)
    summary["dropped_untrusted"] = len(trades) - len(ratios)
    summary["clamped_to_start"] = sum(1 for t in trades if parse_ts(t["openedAt"]) < first_ts)
    summary["interp_gap_median_min"] = median(gaps_ms) / 60000.0
    summary["interp_gap_max_min"] = max(gaps_ms) / 60000.0
    summary["mode_interp"] = mode_count["interp"]
    summary["mode_nearest"] = mode_count["nearest"]
    summary["mode_clamp"] = mode_count["clamp"]
    return summary


# ---------------------------------------------------------------------------
# 指标 2：加仓节奏
# ---------------------------------------------------------------------------

def build_events(trades: list[dict]) -> list[dict]:
    """同 market+side+同一秒的成交合并为一次"开仓事件"（识别拆单）。"""
    events: list[dict] = []
    keyed: dict[tuple, int] = {}
    for trade in sorted(trades, key=lambda t: parse_ts(t["openedAt"])):
        ts: float = parse_ts(trade["openedAt"])
        key: tuple = (trade["market"], trade["side"], round(ts / 1000.0))
        notional: float = trade["marginUsd"] * trade["leverage"]
        if key in keyed:
            evt: dict = events[keyed[key]]
            evt["margin"] += trade["marginUsd"]
            evt["notional"] += notional
            evt["legs"] += 1
        else:
            keyed[key] = len(events)
            events.append(
                {
                    "market": trade["market"],
                    "side": trade["side"],
                    "ts": ts,
                    "close_ts": parse_ts(trade["closedAt"]) if trade["closedAt"] else float("inf"),
                    "margin": trade["marginUsd"],
                    "notional": notional,
                    "legs": 1,
                    "leverage": trade["leverage"],
                }
            )
    return events


def pyramiding_chains(events: list[dict]) -> dict:
    """加仓链：同币种同向、前仓未平（持仓重叠）且间隔 <=5 分钟的连续开仓。

    要求持仓重叠是为了排除"平了再开"的高频连续交易被误判为加仓。
    """
    chains: list[list[dict]] = []
    current: list[dict] = []
    for evt in events:
        stacked: bool = (
            current
            and evt["market"] == current[-1]["market"]
            and evt["side"] == current[-1]["side"]
            and evt["ts"] - current[-1]["ts"] <= CHAIN_GAP_MS
            and evt["ts"] < current[-1]["close_ts"]  # 前仓未平才算叠加
        )
        if stacked:
            current.append(evt)
        else:
            if len(current) >= 2:
                chains.append(current)
            current = [evt]
    if len(current) >= 2:
        chains.append(current)
    margin_steps: list[float] = []
    notional_steps: list[float] = []
    for chain in chains:
        for prev, nxt in zip(chain, chain[1:]):
            if prev["margin"] > 0:
                margin_steps.append(nxt["margin"] / prev["margin"])
            if prev["notional"] > 0:
                notional_steps.append(nxt["notional"] / prev["notional"])
    multi_leg: int = sum(1 for e in events if e["legs"] > 1)
    return {
        "event_count": len(events),
        "multi_leg_events": multi_leg,
        "chain_count": len(chains),
        "chain_len_max": max((len(c) for c in chains), default=0),
        "chain_margin_ratio": dist_summary(margin_steps),
        "chain_notional_ratio": dist_summary(notional_steps),
        "top_chains": sorted(chains, key=len, reverse=True)[:3],
    }


# ---------------------------------------------------------------------------
# 指标 3：连亏/连赢后的仓位反应
# ---------------------------------------------------------------------------

def streak_reactions(trades: list[dict]) -> dict:
    """连亏 >=2 / 连赢 >=2 后的下一笔保证金 vs 个人基准（中位数）。"""
    ordered = sorted(trades, key=lambda t: parse_ts(t["openedAt"]))
    baseline: float = median(t["marginUsd"] for t in ordered)
    buckets: dict[str, list[float]] = {"after_loss": [], "after_win": []}
    streak_type: str = ""
    streak_len: int = 0
    for trade in ordered:
        pnl: float = trade["pnlUsd"]
        kind: str = "win" if pnl > 0 else ("loss" if pnl < 0 else "")
        if kind == "":
            continue  # pnl 为 0 不参与 streak
        if streak_len >= STREAK_MIN and kind != streak_type:
            key: str = "after_loss" if streak_type == "loss" else "after_win"
            buckets[key].append(trade["marginUsd"] / baseline)
        streak_len = streak_len + 1 if kind == streak_type else 1
        streak_type = kind
    return {
        "baseline_margin": baseline,
        "after_loss_ratio": dist_summary(buckets["after_loss"]),
        "after_win_ratio": dist_summary(buckets["after_win"]),
        "classify": classify_sizing_style(buckets["after_loss"], buckets["after_win"]),
    }


def classify_sizing_style(after_loss: list[float], after_win: list[float]) -> str:
    """按亏损/盈利后仓位比值（相对个人基准中位）给出风格判定。"""
    loss_r: float = median(after_loss) if after_loss else float("nan")
    win_r: float = median(after_win) if after_win else float("nan")
    if after_loss == [] and after_win == []:
        return "样本不足"
    if loss_r == loss_r and loss_r >= 1.3:
        return f"马丁格尔倾向（亏后 {loss_r:.2f}x）"
    if win_r == win_r and win_r >= 1.3:
        return f"赢后加码倾向（赢后 {win_r:.2f}x / 亏后 {loss_r:.2f}x）"
    if loss_r == loss_r and loss_r <= 0.8:
        return f"反马丁格尔倾向（亏后 {loss_r:.2f}x）"
    return f"近似固定仓位（亏后 {loss_r:.2f}x / 赢后 {win_r:.2f}x）"


# ---------------------------------------------------------------------------
# 指标 4：总敞口峰值
# ---------------------------------------------------------------------------

def exposure_peak(trades: list[dict], curve: EquityCurve) -> dict:
    """按时间轴重放同时持仓，计算总保证金峰值与总名义峰值（各自独立跟踪）。"""
    timeline: list[tuple[float, int, dict]] = []
    for trade in trades:
        ts_open: float = parse_ts(trade["openedAt"])
        ts_close: float = parse_ts(trade["closedAt"]) if trade["closedAt"] else float("inf")
        timeline.append((ts_open, 1, trade))
        timeline.append((ts_close, -1, trade))
    timeline.sort(key=lambda item: (item[0], item[1]))  # 先平后开
    open_set: dict[str, dict] = {}
    peak_m: dict = {"margin": 0.0, "ratio": 0.0, "time": 0.0, "positions": 0}
    peak_n: dict = {"notional": 0.0, "ratio": 0.0, "time": 0.0}
    for ts, direction, trade in timeline:
        if direction == -1:
            open_set.pop(trade["positionId"], None)
            continue
        open_set[trade["positionId"]] = trade
        peak_m, peak_n = _update_peaks(open_set, ts, curve, peak_m, peak_n)
    return {
        "peak_margin_usd": peak_m["margin"],
        "peak_margin_ratio": peak_m["ratio"],
        "peak_margin_time": fmt_ts(peak_m["time"]) if peak_m["time"] else "",
        "peak_positions": peak_m["positions"],
        "peak_notional_usd": peak_n["notional"],
        "peak_notional_ratio": peak_n["ratio"],
        "peak_notional_time": fmt_ts(peak_n["time"]) if peak_n["time"] else "",
    }


def _update_peaks(
    open_set: dict[str, dict], ts: float, curve: EquityCurve, peak_m: dict, peak_n: dict
) -> tuple[dict, dict]:
    """在某个开仓时刻分别更新保证金峰值与名义峰值。"""
    total_margin: float = sum(t["marginUsd"] for t in open_set.values())
    total_notional: float = sum(t["marginUsd"] * t["leverage"] for t in open_set.values())
    eq, _gap, _mode = curve.at(ts)
    if eq <= MIN_TRUST_EQUITY:
        return peak_m, peak_n  # 分母不可信（提款 0 点附近），不参与比较
    if total_margin > peak_m["margin"]:
        peak_m.update(margin=total_margin, ratio=total_margin / eq, time=ts,
                      positions=len(open_set))
    if total_notional > peak_n["notional"]:
        peak_n.update(notional=total_notional, ratio=total_notional / eq, time=ts)
    return peak_m, peak_n


# ---------------------------------------------------------------------------
# 指标 6：回报倍数
# ---------------------------------------------------------------------------

def return_multiple(curve: EquityCurve, trades: list[dict]) -> dict:
    """回报倍数 =（累计提款 + 期末权益）/（初始入金 + 累计入金）。"""
    cap: dict[str, float] = curve.capital_summary()
    invested: float = cap["initial_implied"] + cap["total_deposits"]
    recovered: float = cap["total_withdrawals"] + cap["final_equity"]
    return {
        **cap,
        "invested_total": invested,
        "recovered_total": recovered,
        "return_multiple": recovered / invested if invested > 0 else float("nan"),
        "trades_pnl_sum": sum(t["pnlUsd"] for t in trades),
        "trades_fee_sum": sum(t["feeUsd"] for t in trades),
    }


def print_account(name: str, res: dict) -> None:
    """打印单人六项指标摘要。"""
    print(f"\n{'=' * 72}\n## {name}\n{'=' * 72}")
    rr = res["risk_ratio"]
    print(
        f"[1] 单笔风险占比: n={rr['count']}(剔除 {rr['dropped_untrusted']}"
        f"|clamp {rr['mode_clamp']}|nearest {rr['mode_nearest']}) "
        f"中位={rr['median']:.1%} P90={rr['p90']:.1%} 最大={rr['max']:.1%} | "
        f"插值距离 中位{rr['interp_gap_median_min']:.0f}min/最大{rr['interp_gap_max_min']:.0f}min"
    )
    py = res["pyramiding"]
    cm, cn = py["chain_margin_ratio"], py["chain_notional_ratio"]
    print(
        f"[2] 加仓: 事件={py['event_count']}(拆单组 {py['multi_leg_events']}) "
        f"链={py['chain_count']} 最长={py['chain_len_max']}级 | "
        f"margin逐级比 中位={cm['median']:.2f} P90={cm['p90']:.2f} | notional 中位={cn['median']:.2f}"
    )
    st = res["streaks"]
    al, aw = st["after_loss_ratio"], st["after_win_ratio"]
    print(
        f"[3] 连亏后: n={al['count']} 中位={al['median']:.2f} | 连赢后: n={aw['count']} "
        f"中位={aw['median']:.2f} | 基准=${st['baseline_margin']:,.0f} | {st['classify']}"
    )
    ex = res["exposure"]
    print(
        f"[4] 敞口峰值: margin=${ex['peak_margin_usd']:,.0f}({ex['peak_margin_ratio']:.0%}权益) "
        f"@ {ex['peak_margin_time']} ({ex['peak_positions']}仓) | "
        f"名义=${ex['peak_notional_usd']:,.0f}({ex['peak_notional_ratio']:.1f}x权益) @ {ex['peak_notional_time']}"
    )
    print_drawdowns(res)
    cp = res["capital"]
    print(
        f"[6] 资金: 初始=${cp['initial_implied']:,.0f} 入金=${cp['total_deposits']:,.0f} "
        f"提款=${cp['total_withdrawals']:,.0f} 期末=${cp['final_equity']:,.0f} | "
        f"回报倍数={cp['return_multiple']:.2f}x | 逐笔净利=${cp['trades_pnl_sum']:,.0f}"
    )
    for rank, chain in enumerate(py["top_chains"], 1):
        seg: str = " -> ".join(f"{c['margin']:,.0f}(x{c['leverage']})" for c in chain)
        print(f"    链{rank}: {chain[0]['market']}{chain[0]['side']} {len(chain)}级: {seg}")
    for e in res["flows"]:
        arrow: str = "入金" if e["jump"] > 0 else "提款"
        print(f"    资金流: {fmt_ts(e['time'])} {arrow} ${abs(e['jump']):,.0f}")


def print_drawdowns(res: dict) -> None:
    """打印两种口径的回撤。"""
    for label, key in (("账户口径", "raw"), ("交易净值", "fixed")):
        dd = res[f"drawdown_{key}"]
        cap_ratio: float = dd["trough_vs_capital_then"]
        cap_txt: str = f"谷/当时本金={cap_ratio:.0%}" if cap_ratio == cap_ratio else "谷/当时本金=n/a"
        print(
            f"[5] 回撤-{label}: {dd['max_drawdown']:.1%} "
            f"峰${dd['peak_before_trough']:,.0f}->谷${dd['trough_equity']:,.0f} "
            f"@ {fmt_ts(dd['trough_time'])} | {cap_txt}"
        )


def print_details(name: str, trades: list[dict], curve: EquityCurve, report: dict) -> None:
    """打印报告所需的补充细节：首笔仓位、加仓链时间窗、资金流上下文。"""
    ordered = sorted(trades, key=lambda t: parse_ts(t["openedAt"]))
    first: dict = ordered[0]
    initial: float = curve.implied[0]
    print(
        f"    首笔: {first['openedAt']} {first['market']}{first['side']} "
        f"margin=${first['marginUsd']:,.0f}(x{first['leverage']}) "
        f"= 初始本金{first['marginUsd'] / initial:.1%}"
    )
    # 加仓链时间窗（最长两条）
    chains: list[list[dict]] = report["pyramiding"]["top_chains"][:2]
    for chain in chains:
        total_margin: float = sum(c["margin"] for c in chain)
        print(
            f"    链: {chain[0]['market']}{chain[0]['side']} {len(chain)}级 "
            f"{fmt_ts(chain[0]['ts'])[11:16]}~{fmt_ts(chain[-1]['ts'])[11:16]} UTC "
            f"累计margin=${total_margin:,.0f} 首级${chain[0]['margin']:,.0f}->末级${chain[-1]['margin']:,.0f}"
        )
    # 亏损后/盈利后比值的分布（P90 有无极端加码）
    st = report["streaks"]
    print(
        f"    亏损后比值 P90={st['after_loss_ratio']['p90']:.2f} "
        f"最大={st['after_loss_ratio']['max']:.2f} | "
        f"盈利后比值 P90={st['after_win_ratio']['p90']:.2f} 最大={st['after_win_ratio']['max']:.2f}"
    )


def main() -> None:
    """汇总输出四人六项指标。"""
    report: dict[str, dict] = {}
    raw: dict[str, tuple[list[dict], EquityCurve]] = {}
    for name, suffix in ACCOUNTS.items():
        try:
            trades: list[dict] = load_json(f"trades_{suffix}.json")
            curve = EquityCurve(load_json(f"equity_{suffix}.json"))
        except (OSError, ValueError, KeyError) as exc:
            print(f"[ERROR] {name} 数据加载失败: {exc}", file=sys.stderr)
            raise
        events: list[dict] = build_events(trades)
        report[name] = {
            "risk_ratio": risk_ratio_stats(trades, curve),
            "pyramiding": pyramiding_chains(events),
            "streaks": streak_reactions(trades),
            "exposure": exposure_peak(trades, curve),
            "drawdown_raw": curve.drawdown("raw"),
            "drawdown_fixed": curve.drawdown("fixed"),
            "capital": return_multiple(curve, trades),
            "flows": curve.deposits,
        }
        raw[name] = (trades, curve)
    for name, res in report.items():
        print_account(name, res)
        print_details(name, raw[name][0], raw[name][1], res)


if __name__ == "__main__":
    main()
