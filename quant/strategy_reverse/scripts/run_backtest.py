# 合成策略"双尺度波动猎手"回测：策略信号 + 主循环 + 结果报告。
# 策略规则全部来自 quant/strategy_reverse/reports/ 的交叉印证结论，每个参数注明出处。
from __future__ import annotations

import json
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from papertrade_engine import ExitReason, PapertradeBacktester, Side
from vnpy.trader.constant import Exchange, Interval
from vnpy.trader.object import BarData

# ---- 数据路径 ----
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
REPORT_PATH = Path(__file__).resolve().parent.parent / "reports" / "report_backtest.md"
COINS: list[str] = ["BTC", "ETH"]

# ---- 策略参数（注释里的出处 = 交叉印证报告的证据编号） ----
INITIAL_CAPITAL = 40_000.0        # 对齐 acc6/acc9 的启动资金量级
LEVERAGE = 200.0                  # acc6：250x 盈利核心，取 100-250x 中值
MOMENTUM_BARS = 60                # NBS：60 分钟动量定方向
MOMENTUM_THRESHOLD = 0.002        # NBS：±0.2% 才开火
AMPLITUDE_BARS = 5                # acc9：5 分钟振幅
AMPLITUDE_PCTL = 75               # acc9：专挑振幅 p75 以上的放量时刻
AMPLITUDE_LOOKBACK = 720          # 振幅分位的滚动窗口（12 小时）
PULLBACK_BARS = 5                 # acc6：分钟级回撤处入场
VOL_BARS = 1440                   # acc7 教训：滚动 24h 已实现波动
VOL_FLOOR = 0.01                  # acc7：日内波动 <1% 停机（sum|r| 口径）
MAX_SAME_SIDE_PER_COIN = 1        # 等量加仓禁加倍：同币同向仅 1 仓
MAX_POS_PER_COIN = 2              # 并发上限（acc6 P90=6 仓的保守版）

# ---- 出场参数（acc6 A3 混合出场 + acc9 快砍铁律，对保证金收益率口径） ----
EXIT_RULES: dict[str, float] = {
    "stop_loss_roi": -0.16,        # acc6：手动亏损中位 -16%
    "quick_take_roi": 0.35,        # acc6：快跑簇止盈
    "quick_hold_bars": 30,         # acc6：30 分钟内算短持仓
    "chandelier_trigger": 0.40,    # acc6 A3：吊灯触发
    "chandelier_drawdown": 0.35,   # acc6 A3：峰值回撤离场
    "max_hold_bars": 1440,         # 最长持仓 24h
}


def load_bars(coin: str) -> list[BarData]:
    """把 K线 JSON 转成 vnpy BarData 列表（按时间升序）。"""
    raw = json.loads((DATA_DIR / f"klines_{coin}_1m.json").read_text(encoding="utf-8"))
    bars: list[BarData] = []
    for row in raw:
        bars.append(
            BarData(
                symbol=coin,
                exchange=Exchange.LOCAL,
                datetime=datetime.fromtimestamp(int(row["t"]) / 1000, tz=timezone.utc),
                interval=Interval.MINUTE,
                gateway_name="PAPERTRADE",
                open_price=float(row["o"]),
                high_price=float(row["h"]),
                low_price=float(row["l"]),
                close_price=float(row["c"]),
                volume=float(row["v"]),
            )
        )
    bars.sort(key=lambda b: b.datetime)
    return bars


class DualScaleHunter:
    """信号器：60 分钟动量定方向 + 分钟回撤入场 + 振幅过滤 + 波动率停机。

    每个币种维护独立的滚动统计（振幅分位、已实现波动）。
    """

    def __init__(self) -> None:
        # 每币种的滚动窗口（ collections.deque 有 O(1) 头尾操作）
        self._amp_windows: dict[str, deque] = {c: deque(maxlen=AMPLITUDE_LOOKBACK) for c in COINS}
        self._vol_windows: dict[str, deque] = {c: deque(maxlen=VOL_BARS) for c in COINS}

    def update(self, coin: str, i: int, closes: np.ndarray, highs: np.ndarray, lows: np.ndarray) -> None:
        """每根 bar 更新滚动统计（先于 signal 调用）。"""
        if i < 1:
            return
        ret = abs(closes[i] / closes[i - 1] - 1)
        self._vol_windows[coin].append(ret)
        if i >= AMPLITUDE_BARS - 1:
            amp = (highs[i - AMPLITUDE_BARS + 1 : i + 1].max()
                   - lows[i - AMPLITUDE_BARS + 1 : i + 1].min()) / closes[i]
            self._amp_windows[coin].append(amp)

    def signal(
        self, coin: str, i: int, closes: np.ndarray, highs: np.ndarray, lows: np.ndarray,
        momentum_threshold: float = MOMENTUM_THRESHOLD,
        momentum_only: bool = False,
    ) -> Side | None:
        """返回建议方向；不满足任何一环则 None。

        momentum_only=True 时跳过振幅/回撤过滤（NBS 纯动量腿模式）。
        """
        if i < max(MOMENTUM_BARS, PULLBACK_BARS) + 1 or len(self._amp_windows[coin]) < 100:
            return None
        momentum = closes[i] / closes[i - MOMENTUM_BARS] - 1
        if momentum >= momentum_threshold:
            side = Side.LONG
        elif momentum <= -momentum_threshold:
            side = Side.SHORT
        else:
            return None
        if momentum_only:
            return side
        # 振幅 p75：放量时刻才扣扳机（acc9 证据）
        amp_floor = float(np.percentile(np.fromiter(self._amp_windows[coin], dtype=float), AMPLITUDE_PCTL))
        amp_now = (highs[i - AMPLITUDE_BARS + 1 : i + 1].max() - lows[i - AMPLITUDE_BARS + 1 : i + 1].min()) / closes[i]
        if amp_now < amp_floor:
            return None
        # 分钟级回撤入场：多要等回落、空要等反弹（acc6 证据）
        recent = closes[i - PULLBACK_BARS : i]
        if side == Side.LONG and closes[i] >= recent.max():
            return None
        if side == Side.SHORT and closes[i] <= recent.min():
            return None
        # 波动率停机：24h 已实现波动不足 1% 不开新仓（acc7 熄火教训）
        if sum(self._vol_windows[coin]) < VOL_FLOOR:
            return None
        return side


def count_positions(engine: PapertradeBacktester, coin: str, side: Side) -> int:
    """统计某币种某方向的在仓数量。"""
    return sum(1 for p in engine.positions if p.coin == coin and p.side == side)


# ---- NBS 纯动量腿的出场参数（report_nbs.md：胜单中位 83 分钟/最长 7 小时，逆势单手动砍） ----
NBS_EXIT_RULES: dict[str, float] = {
    "stop_loss_roi": -0.60,        # 宽止损：顺动量单扛震荡，砍只砍明确的逆势
    "quick_take_roi": 99.0,        # 无固定止盈：拿趋势
    "quick_hold_bars": 1,
    "chandelier_trigger": 99.0,    # 无吊灯
    "chandelier_drawdown": 99.0,
    "max_hold_bars": 420,          # 7 小时超时（NBS 胜单最长 417 分钟）
}


def run(
    stop_loss_roi: float | None = None,
    momentum_threshold: float = MOMENTUM_THRESHOLD,
    quiet: bool = False,
    momentum_only: bool = False,
    leverage: float = LEVERAGE,
) -> PapertradeBacktester:
    """主循环：按统一时间轴逐 bar 驱动引擎（清算→出场→开仓→记账）。

    stop_loss_roi / momentum_threshold 用于参数敏感度网格，None 时用常量默认值。
    momentum_only=True 切换为 NBS 纯动量腿：跳过振幅/回撤过滤，按动量反转平仓。
    """
    rules = dict(NBS_EXIT_RULES if momentum_only else EXIT_RULES)
    if stop_loss_roi is not None:
        rules["stop_loss_roi"] = stop_loss_roi
    data = {c: load_bars(c) for c in COINS}
    arrays = {
        c: {
            "close": np.array([b.close_price for b in data[c]]),
            "high": np.array([b.high_price for b in data[c]]),
            "low": np.array([b.low_price for b in data[c]]),
        }
        for c in COINS
    }
    cursor = {c: 0 for c in COINS}          # 各币种已消费到的 bar 索引
    timeline = sorted({b.datetime for c in COINS for b in data[c]})
    engine = PapertradeBacktester(INITIAL_CAPITAL, leverage)
    hunter = DualScaleHunter()

    for gi, ts in enumerate(timeline):
        bars = {}
        idxs = {}
        for coin in COINS:
            seq = data[coin]
            # 消费所有时间 ≤ ts 的 bar（正常每步恰好一根，缺口时跳数根）
            while cursor[coin] < len(seq) and seq[cursor[coin]].datetime <= ts:
                bars[coin] = seq[cursor[coin]]
                idxs[coin] = cursor[coin]
                cursor[coin] += 1
        if not bars:
            continue
        for coin in bars:
            hunter.update(coin, idxs[coin], **{
                "closes": arrays[coin]["close"], "highs": arrays[coin]["high"], "lows": arrays[coin]["low"]})
        engine.check_liquidations(gi, bars, ts)
        closed_before = len(engine.closed)
        engine.check_exits(gi, bars, ts, rules)
        closed_this_bar = len(engine.closed) > closed_before
        # NBS 腿专属：持仓方向与 60 分钟动量相反时离场（趋势结束即走）
        if momentum_only:
            for pos in list(engine.positions):
                i_coin = idxs.get(pos.coin)
                if i_coin is None or i_coin < MOMENTUM_BARS:
                    continue
                mom = arrays[pos.coin]["close"][i_coin] / arrays[pos.coin]["close"][i_coin - MOMENTUM_BARS] - 1
                if (pos.side == Side.LONG and mom < 0) or (pos.side == Side.SHORT and mom > 0):
                    engine.close_position(pos, bars[pos.coin].close_price, ExitReason.MOMENTUM_FLIP, ts)
        # 提款只在发生平仓后用「已实现权益」评估：浮盈不能提（否则冲高提款→回落实亏）
        if closed_this_bar:
            realized_equity = engine.cash + sum(p.margin for p in engine.positions)
            engine.sizer.skim_profit(realized_equity)
        # 开仓：保证金基于当前总财富档位，现金与并发检查后成交
        equity = engine.account_equity({c: bars[c].close_price for c in bars})
        for coin in bars:
            side = hunter.signal(
                coin, idxs[coin], arrays[coin]["close"], arrays[coin]["high"], arrays[coin]["low"],
                momentum_threshold=momentum_threshold, momentum_only=momentum_only)
            if side is None:
                continue
            if count_positions(engine, coin, side) >= MAX_SAME_SIDE_PER_COIN:
                continue
            if sum(1 for p in engine.positions if p.coin == coin) >= MAX_POS_PER_COIN:
                continue
            open_notional = sum(p.notional for p in engine.positions)
            margin = engine.sizer.margin_for_trade(equity, open_notional)
            if margin is None:
                continue
            engine.open_position(coin, side, bars[coin].close_price, margin, gi, ts)
        engine.equity_curve.append((ts, equity, engine.sizer.pocket))

    # 收尾：按各币种最后价格强平剩余仓位，避免统计遗漏
    for coin in COINS:
        last = arrays[coin]["close"][-1]
        for pos in [p for p in engine.positions if p.coin == coin]:
            engine.close_position(pos, float(last), ExitReason.TIMEOUT, timeline[-1])
    return engine


def build_report(engine: PapertradeBacktester, label: str) -> str:
    """生成回测报告 markdown（含与真实四账户、买入持有基准的对比）。"""
    records = engine.closed
    wins = [r for r in records if r["pnl"] > 0]
    liq = [r for r in records if r["reason"] == ExitReason.LIQUIDATED.value]
    total_pnl = sum(r["pnl"] for r in records)
    total_wealth = engine.cash + engine.sizer.pocket
    wealthes = [c + p for _, c, p in engine.equity_curve]
    peak, max_dd = -1e18, 0.0
    for w in wealthes:
        peak = max(peak, w)
        max_dd = max(max_dd, (peak - w) / peak)
    fee_total = sum(r["fee"] for r in records)
    reasons: dict[str, int] = {}
    for r in records:
        reasons[r["reason"]] = reasons.get(r["reason"], 0) + 1

    btc = load_bars("BTC")
    eth = load_bars("ETH")
    btc_ret = (btc[-1].close_price / btc[0].close_price - 1) * 100
    eth_ret = (eth[-1].close_price / eth[0].close_price - 1) * 100

    lines = [
        f"# 回测报告：{label}",
        "",
        f"- 数据：BTC/ETH 1m K线（{btc[0].datetime:%m-%d %H:%M} → {btc[-1].datetime:%m-%d %H:%M} UTC）",
        f"- 初始资金 ${INITIAL_CAPITAL:,.0f}、杠杆 {engine.leverage:.0f}x、参数出处见 run_backtest.py 常量注释",
        "",
        "## 结果",
        "",
        f"| 指标 | 数值 |",
        f"|---|---|",
        f"| 平仓笔数 | {len(records)} |",
        f"| 胜率 | {len(wins) / len(records) * 100:.1f}% |",
        f"| 清算 | {len(liq)} 笔 |",
        f"| 净利（平仓合计） | ${total_pnl:,.0f} |",
        f"| 已提走利润（pocket） | ${engine.sizer.pocket:,.0f} |",
        f"| 期末总财富（现金+提款） | ${total_wealth:,.0f}（回报 {total_wealth / INITIAL_CAPITAL:.2f}x） |",
        f"| 总财富最大回撤 | {max_dd * 100:.1f}% |",
        f"| 累计费用（折减+2%盈利费） | ${fee_total:,.0f} |",
        f"| 平仓原因分布 | {reasons} |",
        "",
        "## 基准对比（同期）",
        "",
        f"- BTC 买入持有：{btc_ret:+.1f}%（${INITIAL_CAPITAL * (1 + btc_ret / 100):,.0f}）",
        f"- ETH 买入持有：{eth_ret:+.1f}%（${INITIAL_CAPITAL * (1 + eth_ret / 100):,.0f}）",
        f"- 真实四人（同期净利）：NBS +$502K / acc6 +$201K / acc7 +$189K / acc9 +$160K",
        "",
        "## 口径声明",
        "",
        "- 本回测是 1 分钟级机械规则；真实四人含秒级执行与人工盘感，数字不可直接对齐。",
        "- 权益曲线、参数与代码：scripts/run_backtest.py + papertrade_engine.py。",
    ]
    return "\n".join(lines)


def main() -> None:
    sections = []

    # 方案一：完整合成策略（四道过滤 + 混合出场）——已被网格证伪，保留作对照
    full = run(quiet=True)
    sections.append(build_report(full, "完整合成策略「双尺度波动猎手」"))

    # 方案二：NBS 纯动量腿（可机械化的唯一零件）
    nbs = run(momentum_only=True, leverage=200.0, quiet=True)
    sections.append(build_report(nbs, "NBS 纯动量腿（200x，动量反转出场）"))

    report = "\n\n---\n\n".join(sections)
    REPORT_PATH.write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
