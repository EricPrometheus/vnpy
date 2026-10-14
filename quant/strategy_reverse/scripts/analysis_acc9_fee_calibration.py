# -*- coding: utf-8 -*-
"""费率公式标定：从 76 笔盈利反解折减公式中隐含的 move 口径。

假设实际结算满足：
    pnlUsd = notional * (|move| - db) * 0.9 / (1 + 1/(x*15000) + 1e5/(1e6*x*PM))
其中 x 是公式使用的"波动口径"。分别检验三种口径：
  A: x = |move|              （原始波动，deadband 只减收益金额）
  B: x = |move| - 0.2bps     （原始波动，deadband 既减金额又进公式）
并反解每笔隐含 x，看其分布与哪种口径吻合。
运行：python -I -X utf8 scripts/analysis_acc9_fee_calibration.py
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
TRADES_FILE = BASE_DIR / "data" / "trades_acc9_0x8d3ddfeb.json"
BPS = 1e4
DB = 0.2 / BPS
POS_MULT: dict[str, float] = {"BTC": 814.598, "ETH": 483.979}

Trade = dict[str, Any]


def load_trades() -> list[Trade]:
    """加载并按开仓时间排序。"""
    try:
        with TRADES_FILE.open("r", encoding="utf-8") as handle:
            trades: list[Trade] = json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"读取成交记录失败: {exc}") from exc
    trades.sort(key=lambda t: t["openedAt"])
    return trades


def parse_time(text: str) -> datetime:
    """解析 ISO 时间。"""
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def signed_move(trade: Trade) -> float:
    """方向化波动。"""
    move = (trade["exitPrice"] - trade["entryPrice"]) / trade["entryPrice"]
    return move if trade["side"] == "long" else -move


def implied_x(trade: Trade, gain_base: float) -> float:
    """由实际 pnl 反解公式中隐含的波动口径 x。

    scale = pnl / (notional * gain_base)；由 scale 解 x：
      x = (1/15000 + 0.1/PM) / (0.9/scale - 1)
    """
    notional = trade["marginUsd"] * trade["leverage"]
    scale = trade["pnlUsd"] / (notional * gain_base)
    if scale <= 0 or scale >= 0.9:
        raise ValueError(f"positionId={trade['positionId']} scale={scale} 超出可解范围")
    numerator = 1.0 / 15000.0 + 0.1 / POS_MULT[trade["market"]]
    return numerator / (0.9 / scale - 1.0)


def main() -> None:
    """对比隐含 x 与两种候选口径。"""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    trades = [t for t in load_trades() if t["pnlUsd"] > 0 and t["outcome"] == "closed"]
    print(f"盈利笔样本 n={len(trades)}")
    table: list[tuple[str, float, float, float, float, float]] = []
    for t in trades:
        move_abs = abs(signed_move(t))
        x_from_net = implied_x(t, move_abs - DB)  # 假设收益金额先扣 deadband
        x_from_raw = implied_x(t, move_abs)       # 假设收益金额不扣 deadband
        table.append((str(t["positionId"]), move_abs * BPS, x_from_net * BPS,
                      x_from_raw * BPS, (x_from_net - move_abs) * BPS,
                      (x_from_raw - (move_abs - DB)) * BPS))
    print(f"{'positionId':>10s} {'|move|bps':>10s} {'隐含x(扣db)':>12s} {'隐含x(不扣)':>12s} "
          f"{'x_net-|move|':>12s} {'x_raw-netmove':>13s}")
    for row in table:
        print(f"{row[0]:>10s} {row[1]:>10.3f} {row[2]:>12.4f} {row[3]:>12.4f} "
              f"{row[4]:>+12.4f} {row[5]:>+13.4f}")
    import statistics as st
    diff_net = [row[4] for row in table]
    diff_raw = [row[5] for row in table]
    print(f"假设A(金额扣db、公式用|move|) 残差 x_net-|move|: "
          f"均值={st.mean(diff_net):+.4f}bps 中位={st.median(diff_net):+.4f}bps")
    print(f"假设B(金额和公式都用net_move)   残差 x_raw-netmove: "
          f"均值={st.mean(diff_raw):+.4f}bps 中位={st.median(diff_raw):+.4f}bps")


if __name__ == "__main__":
    main()
