# -*- coding: utf-8 -*-
"""账户 0x99460c6b 的补充证据：清算结构、行情背景、大单入场特征、分批建仓。

输出仅打印到 stdout（报告素材），不落盘。
运行：python -I -X utf8 scripts/evidence_acc6.py
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
TRADES_PATH = BASE_DIR / "data" / "trades_acc6_0x99460c6b.json"
KLINE_PATHS = {"BTC": BASE_DIR / "data" / "klines_BTC_1m.json",
               "ETH": BASE_DIR / "data" / "klines_ETH_1m.json"}


def load_json(path: Path) -> Any:
    try:
        with path.open(encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"[FATAL] 读取 {path} 失败: {exc}") from exc


def load_eth_closes() -> list[tuple[int, float]]:
    rows = sorted(load_json(KLINE_PATHS["ETH"]), key=lambda r: int(r["t"]))
    return [(int(r["t"]), float(r["c"])) for r in rows]


def eth_window_return(closes: list[tuple[int, float]], t0: str, t1: str) -> float:
    """ETH 在 [t0, t1] UTC 区间的 close→close 收益。"""
    lo = int(datetime.fromisoformat(t0).timestamp() * 1000)
    hi = int(datetime.fromisoformat(t1).timestamp() * 1000)
    first = last = None
    for ts, close in closes:
        if first is None and ts >= lo:
            first = close
        if ts <= hi:
            last = close
    if first is None or last in (None, 0):
        return float("nan")
    return last / first - 1


def liq_profile(trades: list[dict[str, Any]]) -> None:
    """清算笔与非清算笔的杠杆/保证金结构对比。"""
    liq = [t for t in trades if t["outcome"] == "liquidated"]
    rest = [t for t in trades if t["outcome"] != "liquidated"]
    print("清算笔杠杆分布:", dict(Counter(t["leverage"] for t in liq).most_common()))
    print("非清算笔杠杆分布:", dict(Counter(t["leverage"] for t in rest).most_common(6)))
    lev_1000 = [t for t in trades if t["leverage"] == 1000]
    lev_1000_liq = [t for t in lev_1000 if t["outcome"] == "liquidated"]
    print(f"1000x 杠杆单: {len(lev_1000)} 笔, 其中清算 {len(lev_1000_liq)} 笔 "
          f"({len(lev_1000_liq)/len(lev_1000):.0%}); 1000x 合计 PnL "
          f"{sum(t['pnlUsd'] for t in lev_1000):.0f}")
    for lev in (100, 200, 250):
        group = [t for t in trades if t["leverage"] == lev]
        print(f"lev={lev}: n={len(group)} PnL={sum(t['pnlUsd'] for t in group):.0f} "
              f"清算率={sum(1 for t in group if t['outcome']=='liquidated')/len(group):.2f}")


def big_trades_context(trades: list[dict[str, Any]], closes: list[tuple[int, float]]) -> None:
    """盈利大单（>10K）的入场背景：前 60 分钟动量 + 随后行情。"""
    print("\n盈利大单(>+$10K) 入场背景：")
    for trade in trades:
        if trade["pnlUsd"] <= 10_000:
            continue
        ts_ms = int(datetime.fromisoformat(trade["openedAt"]).timestamp() * 1000)
        prior = [c for t, c in closes if t <= ts_ms]
        ret60 = prior[-1] / prior[-61] - 1 if len(prior) > 61 else float("nan")
        print(f"  {trade['openedAt']} {trade['side']:<5} lev={trade['leverage']:<4} "
              f"margin={trade['marginUsd']:<8} ret={trade['pnlUsd']/trade['marginUsd']:+.2f} "
              f"持 {(datetime.fromisoformat(trade['closedAt']) - datetime.fromisoformat(trade['openedAt'])).total_seconds()/3600:.1f}h "
              f"前60min={ret60:+.3%}")


def batching_evidence(trades: list[dict[str, Any]]) -> None:
    """分批/重复建仓证据：120 秒内同方向、同杠杆、同保证金的重复开仓组。"""
    trades_sorted = sorted(trades, key=lambda t: t["openedAt"])
    groups: list[list[dict[str, Any]]] = []
    for trade in trades_sorted:
        placed = False
        for group in groups:
            last = group[-1]
            same_style = (trade["market"] == last["market"] and trade["side"] == last["side"]
                          and trade["leverage"] == last["leverage"]
                          and trade["marginUsd"] == last["marginUsd"])
            gap = (datetime.fromisoformat(trade["openedAt"])
                   - datetime.fromisoformat(last["openedAt"])).total_seconds()
            if same_style and 0 < gap <= 120:
                group.append(trade)
                placed = True
                break
        if not placed:
            groups.append([trade])
    multi = [g for g in groups if len(g) >= 2]
    print(f"\n分批建仓组(同币种同向同杠杆同保证金、间隔<=120s): {len(multi)} 组，"
          f"涉及 {sum(len(g) for g in multi)} 笔")
    for group in multi[:10]:
        print("  ", [t["openedAt"][11:19] for t in group], group[0]["market"], group[0]["side"],
              f"lev={group[0]['leverage']}", f"m={group[0]['marginUsd']}",
              f"PnL合计={sum(t['pnlUsd'] for t in group):.0f}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    trades = load_json(TRADES_PATH)
    closes = load_eth_closes()
    liq_profile(trades)
    print("\nETH 行情背景（UTC）:")
    print(f"  10-10 14:00→24:00: {eth_window_return(closes, '2026-10-10T14:00:00', '2026-10-11T00:00:00'):+.3%}")
    print(f"  10-10 20:00→10-11 04:11: {eth_window_return(closes, '2026-10-10T20:00:00', '2026-10-11T04:11:31'):+.3%}")
    print(f"  10-12 01:00→06:00: {eth_window_return(closes, '2026-10-12T01:00:00', '2026-10-12T06:00:00'):+.3%}")
    print(f"  10-13 00:00→05:00: {eth_window_return(closes, '2026-10-13T00:00:00', '2026-10-13T05:00:00'):+.3%}")
    print(f"  10-13 06:30→09:00: {eth_window_return(closes, '2026-10-13T06:30:00', '2026-10-13T09:00:00'):+.3%}")
    big_trades_context(trades, closes)
    batching_evidence(trades)


if __name__ == "__main__":
    main()
