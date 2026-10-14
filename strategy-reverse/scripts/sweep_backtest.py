# 参数敏感度网格：止损宽度 × 动量阈值，检验结论是平台区还是单点运气。
from __future__ import annotations

from run_backtest import run

GRID_STOPS: list[float] = [-0.16, -0.25, -0.35]
GRID_MOMS: list[float] = [0.002, 0.0035]


def summarize(engine) -> str:
    """压成一行统计：笔数/胜率/净利/提款/期末总财富。"""
    records = engine.closed
    wins = sum(1 for r in records if r["pnl"] > 0)
    total = sum(r["pnl"] for r in records)
    wealth = engine.cash + engine.sizer.pocket
    return (f"{len(records)}笔 胜率{wins / max(len(records), 1) * 100:.0f}% "
            f"净利{total:+,.0f} 提款{engine.sizer.pocket:+,.0f} 期末{wealth:,.0f}")


def main() -> None:
    print(f"{'止损':>6} {'动量阈':>8} | 结果")
    for stop in GRID_STOPS:
        for mom in GRID_MOMS:
            engine = run(stop_loss_roi=stop, momentum_threshold=mom, quiet=True)
            print(f"{stop:>6.2f} {mom:>8.4f} | {summarize(engine)}")


if __name__ == "__main__":
    main()
