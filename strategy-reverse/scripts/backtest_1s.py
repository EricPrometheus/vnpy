# 秒级回测：验证 HL 微结构入场规律能否扭亏。
# 策略腿（来自 report_hl_native.md 的原生数据证据）：
#   接刀腿(#9)：入场前5秒急跌 + 入场价贴60秒区间底部 -> 做多
#   杀反弹腿(#7)：入场前5秒冲高 + 入场价贴60秒区间顶部 -> 做空
# 出场(#9 风格)：秒级止损、到点止盈、持仓上限；仓位沿用 SizingManager 五条规则。
# 对照：同样的出场规则，入场改为随机秒（同频率）——分离「入场规律」与「出场纪律」的贡献。
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from papertrade_engine import ExitReason, PapertradeBacktester, Side

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
HL_DIR = DATA_DIR / "hl"
DAYS = ["2026-10-10", "2026-10-11", "2026-10-12"]
COINS = ["BTC", "ETH"]

# ---- 策略参数（忠实复刻 #9：1000x、贴底接刀、砍2.5bps、赚7.5bps走） ----
INITIAL_CAPITAL = 40_000.0
LEVERAGE = 1000.0
DIP_DROP_BPS = 2.0        # 接刀腿：入场前5秒急跌阈值
SPIKE_RISE_BPS = 2.0      # 杀反弹腿：入场前5秒冲高阈值
MICRO_BOTTOM = 0.30       # 接刀腿：60秒区间位置下限以下
MICRO_TOP = 0.70          # 杀反弹腿：60秒区间位置上限以上
AMP_FLOOR_BPS = 1.5       # 振幅过滤：60秒振幅低于此不开枪（保稀疏性，acc9 放量证据）
EXIT_RULES = {
    "stop_loss_roi": -0.25,      # 2.5bps 反向（#9 砍 1-3bps 原生量级，先于清算线4.5bps）
    "quick_take_roi": 0.75,      # 7.5bps 止盈（#9 标准档）
    "quick_hold_bars": 10**9,
    "chandelier_trigger": 10**9,
    "chandelier_drawdown": 10**9,
    "max_hold_bars": 180,        # 持仓上限 180 秒
}
MIN_ENTRY_GAP_SEC = 60      # 同币同向两次开仓最小间隔（保稀疏性）


def load_hl_1s(coin: str) -> pd.DataFrame:
    """合并三天的 HL 原生 1s K线，index=秒 epoch。"""
    frames = []
    for day in DAYS:
        tbl = pq.read_table(
            HL_DIR / f"candles1s_{day}.parquet",
            columns=["coin", "timestamp", "high", "low", "close", "volume"],
            filters=[("coin", "=", coin)],
        )
        df = tbl.to_pandas()
        df["sec"] = (df["timestamp"].astype("int64") // 1000).astype(np.int64)
        frames.append(df.set_index("sec"))
    out = pd.concat(frames).sort_index()
    out = out[~out.index.duplicated(keep="first")]
    for col in ["high", "low", "close", "volume"]:
        out[col] = out[col].astype(float)
    return out


class Trigger:
    """秒级入场触发器：维护滚动高低区间，每秒判定接刀/杀反弹信号。"""

    def __init__(self, closes: np.ndarray, highs: np.ndarray, lows: np.ndarray) -> None:
        self.closes = closes
        self.highs = highs
        self.lows = lows
        self.last_entry_sec = {Side.LONG: -10**18, Side.SHORT: -10**18}

    def signal(self, i: int, epoch: int) -> Side | None:
        if i < 60:
            return None
        ret5 = (self.closes[i] / self.closes[i - 5] - 1) * 10000  # bps
        lo = self.lows[i - 59 : i + 1].min()
        hi = self.highs[i - 59 : i + 1].max()
        span = hi - lo
        if span < self.closes[i] * 1e-4:
            return None
        pos = (self.closes[i] - lo) / span
        amp = span / self.closes[i] * 10000
        if amp < AMP_FLOOR_BPS:
            return None
        if ret5 <= -DIP_DROP_BPS and pos <= MICRO_BOTTOM:
            side = Side.LONG
        elif ret5 >= SPIKE_RISE_BPS and pos >= MICRO_TOP:
            side = Side.SHORT
        else:
            return None
        if epoch - self.last_entry_sec[side] < MIN_ENTRY_GAP_SEC:
            return None
        self.last_entry_sec[side] = epoch
        return side


class SeriesBar:
    """把 pandas 行适配成引擎认识的 bar（属性名对齐 vnpy BarData）。"""

    __slots__ = ("high_price", "low_price", "close_price")

    def __init__(self, row: pd.Series) -> None:
        self.high_price = float(row["high"])
        self.low_price = float(row["low"])
        self.close_price = float(row["close"])


def run(mode: str = "pattern", seed: int = 42) -> PapertradeBacktester:
    """主循环：逐秒驱动。mode='pattern' 用微结构规律入场，'random' 用随机入场对照。"""
    data = {c: load_hl_1s(c) for c in COINS}
    triggers = {}
    for c in COINS:
        arr = data[c]
        triggers[c] = Trigger(
            arr["close"].to_numpy(), arr["high"].to_numpy(), arr["low"].to_numpy())
    engine = PapertradeBacktester(INITIAL_CAPITAL, LEVERAGE)
    timeline = sorted(set().union(*(set(data[c].index) for c in COINS)))
    rng = np.random.default_rng(seed)
    last_open: dict[str, int] = {}

    for gi, ts in enumerate(timeline):
        bars = {}
        idxs = {}
        for c in COINS:
            df = data[c]
            pos = df.index.searchsorted(ts, side="right") - 1
            if pos >= 0 and df.index[pos] == ts:
                bars[c] = SeriesBar(df.iloc[pos])
                idxs[c] = pos
        if not bars:
            continue
        engine.update_prices(bars)
        engine.check_liquidations(gi, bars, pd.Timestamp(ts, unit="s", tz="UTC"))
        closed_before = len(engine.closed)
        engine.check_exits(gi, bars, pd.Timestamp(ts, unit="s", tz="UTC"), EXIT_RULES)
        if len(engine.closed) > closed_before:
            equity = engine.account_equity({c: bars[c].close_price for c in bars})
            engine.sizer.skim_profit(engine.cash + sum(p.margin for p in engine.positions))
        # 开仓判定
        for c in bars:
            arr = data[c]
            side: Side | None
            if mode == "pattern":
                side = triggers[c].signal(idxs[c], ts)
            else:
                side = rng.choice([Side.LONG, Side.SHORT, None], p=[0.005, 0.005, 0.99])
                if side is not None and ts - last_open.get(c, 0) < MIN_ENTRY_GAP_SEC:
                    side = None
            if side is None:
                continue
            if engine.positions:  # 1000x 下不并发：已有任何仓就不开新仓
                continue
            equity = engine.account_equity({c: bars[c].close_price for c in bars})
            open_notional = sum(p.notional for p in engine.positions)
            margin = engine.sizer.margin_for_trade(equity, open_notional)
            if margin is None:
                continue
            opened = engine.open_position(
                c, side, bars[c].close_price, margin, gi, pd.Timestamp(ts, unit="s", tz="UTC"))
            if opened:
                last_open[c] = ts
    # 收尾强平
    for c in COINS:
        last = float(data[c]["close"].iloc[-1])
        for pos_ in [p for p in engine.positions if p.coin == c]:
            engine.close_position(pos_, last, ExitReason.TIMEOUT, pd.Timestamp(timeline[-1], unit="s", tz="UTC"))
    return engine


def summarize(engine: PapertradeBacktester, label: str) -> str:
    records = engine.closed
    wins = sum(1 for r in records if r["pnl"] > 0)
    total = sum(r["pnl"] for r in records)
    wealth = engine.cash + engine.sizer.pocket
    liq = sum(1 for r in records if r["reason"] == "清算")
    return (f"{label}: {len(records)}笔 胜率{wins / max(len(records), 1) * 100:.0f}% "
            f"净利{total:+,.0f} 清算{liq} 提款{engine.sizer.pocket:+,.0f} "
            f"期末总财富{wealth:,.0f} ({wealth / INITIAL_CAPITAL:.2f}x)")


def main() -> None:
    print(summarize(run("pattern"), "秒级规律策略"))
    print(summarize(run("random"), "随机入场对照"))
    print(summarize(run("random", seed=7), "随机入场对照(种子7)"))


if __name__ == "__main__":
    main()
